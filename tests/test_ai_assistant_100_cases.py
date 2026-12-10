"""Exercise the chat entry point across questions, weather, evidence and follow-ups."""

from collections import Counter
from collections.abc import Iterator
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec

import pytest
import requests

from src.ai.area_status import AREA_REFERENCES
from src.ai.conversation_context import ChatContext
from src.ai.llm_provider import ProviderHTTPError
from src.ai.question_bank import get_question_categories
from src.database.db_manager import DatabaseManager
from src.database.open_meteo_rain import OpenMeteoRainService
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.chat_assistant import ChatMessage
from src.ui.session_actions import handle_user_chat_submit, init_session_state


TOPICS = get_question_categories()
BANK_CASES = [
    pytest.param(query, id=f"topic-{topic}-question-{number}")
    for topic, queries in enumerate(TOPICS.values(), start=1)
    for number, query in enumerate(queries, start=1)
]
ROUTE_ANSWERS = frozenset({"COMPUTE", "WARN"})
WEATHER_WORDINGS = (
    ("current-weather", "Thời tiết hiện tại ở {area} thế nào?", True),
    ("all-conditions", "Nhiệt độ, độ ẩm, gió và lượng mưa ở {area} hiện giờ ra sao?", True),
    ("weather-and-rain", "Cho mình xem thời tiết {area} lúc này, có đang mưa không?", True),
    ("rain-only", "Hôm nay {area} có mưa không?", False),
)
WEATHER_CASES = [
    pytest.param(
        key, template.format(area=reference.area), has_conditions,
        id=f"{key.replace(' ', '-')}-{wording}",
    )
    for key, reference in AREA_REFERENCES.items()
    for wording, template, has_conditions in WEATHER_WORDINGS
]
INTENTS = (
    ("Từ Cầu Kênh Tẻ đến RMIT bằng xe tay ga", ROUTE_ANSWERS, False),
    ("Từ RMIT đến SECC bằng ô tô khi mưa lớn", ROUTE_ANSWERS, False),
    ("Mình từ Lotte Mart Quận 7 qua ĐH Tôn Đức Thắng bằng xe số", ROUTE_ANSWERS, False),
    ("tu SECC den Benh vien FV di xe so", ROUTE_ANSWERS, False),
    ("Mình đi đến RMIT thôi", {"CLARIFY"}, False),
    ("Mình đi từ Cầu Kênh Tẻ", {"CLARIFY"}, False),
    ("Mình muốn báo một chỗ đang ngập, cần cung cấp gì?", {"HELP"}, False),
    ("Muốn báo ngập thì cần cung cấp thông tin gì?", {"HELP"}, False),
    ("Báo ngập: Huỳnh Tấn Phát ngập sâu 45cm", {"REPORT"}, True),
    ("Báo ngập: đường Trần Xuân Soạn ngập nhẹ 15cm", {"REPORT"}, True),
    ("Huỳnh Tấn Phát có ngập không?", {"AREA_STATUS", "AGENT_TOOL"}, False),
    ("Đường Đào Trí Quận 7 có ngập không?", {"AREA_STATUS", "AGENT_TOOL"}, False),
    ("Đường Nguyễn Thị Thập Quận 7 hiện tại có ngập không?", {"AREA_STATUS", "AGENT_TOOL"}, False),
    ("Quận 8 có mưa không?", {"AREA_STATUS", "AGENT_TOOL"}, False),
    ("Từ Hồ Gươm đến Bến Thành đi đường nào?", {"REFUSE"}, False),
    ("Từ Cầu Kênh Tẻ đến RMIT, có đường nào đảm bảo 100% không ngập không?", {"REFUSE"}, False),
    ("Xin chào", {"CHAT"}, False),
    ("Cảm ơn bạn", {"CHAT"}, False),
    ("RMIT ve Cau Phu My duong nao it ngap?", ROUTE_ANSWERS, False),
    ("RMIT tới FV, trời mưa sao?", ROUTE_ANSWERS, False),
    ("Từ RMIT đến SECC, không cần cam kết 100% không ngập", ROUTE_ANSWERS, False),
    ("Tôi đang ở Quận 8, trời như thế nào?", {"AREA_STATUS"}, False),
    ("Mình muốn biết cách báo ngập", {"HELP"}, False),
)


@pytest.fixture(scope="module")
def pathfinder_template() -> FloodAwarePathfinder:
    """Build the default corridor graph once, before any test can mutate it."""
    return FloodAwarePathfinder()


@pytest.fixture
def orchestrator(
    pathfinder_template: FloodAwarePathfinder, monkeypatch: pytest.MonkeyPatch,
) -> Iterator[FloodPipelineOrchestrator]:
    """Give each real pipeline a private graph and its own temporary database."""
    build_pathfinder = Mock(return_value=deepcopy(pathfinder_template))
    with monkeypatch.context() as setup:
        setup.setattr(
            "src.orchestrator.pipeline_orchestrator.FloodAwarePathfinder",
            build_pathfinder,
        )
        pipeline = FloodPipelineOrchestrator()
    try:
        build_pathfinder.assert_called_once_with(
            graph_path="data/processed/road_graph_q7.graphml", enable_edge_splitting=True,
        )
        yield pipeline
    finally:
        pipeline.db_manager.close()


@pytest.fixture
def weather_orchestrator() -> Iterator[FloodPipelineOrchestrator]:
    """Provide the real rain client and catch unexpected route computation."""
    pipeline = create_autospec(FloodPipelineOrchestrator, instance=True)
    pipeline.rain_service = OpenMeteoRainService()
    pipeline.run.side_effect = AssertionError("An area weather question must not compute a route")
    yield pipeline
    pipeline.run.assert_not_called()


def _session() -> SimpleNamespace:
    """Create the same initial state as the interactive app without rendering widgets."""
    streamlit = SimpleNamespace(session_state={}, spinner=lambda _text: nullcontext())
    init_session_state(st_module=streamlit)
    return streamlit


def _send(
    streamlit: SimpleNamespace,
    orchestrator: FloodPipelineOrchestrator,
    query: str,
    *,
    offline: bool = True,
) -> ChatMessage:
    """Send a question through the normal submission and state update path."""
    handle_user_chat_submit(query, orchestrator, force_offline=offline, st_module=streamlit)
    message = streamlit.session_state["chat_messages"][-1]
    assert message.role == "assistant" and message.content.strip(), query
    return message


def _assert_chips(message: ChatMessage) -> list[str]:
    """Check the list the UI consumes for suggestions after a reply."""
    prompts = message.follow_up_prompts
    assert prompts is not None and 3 <= len(prompts) <= 5, (message.branch_code, message.content)
    assert all(prompt.strip() for prompt in prompts)
    assert len({prompt.strip().casefold() for prompt in prompts}) == len(prompts)
    return prompts


def test_question_bank_covers_six_topics() -> None:
    """Require at least 40 distinct questions rather than duplicate suggestions."""
    all_questions = [query.casefold().strip() for queries in TOPICS.values() for query in queries]
    assert len(TOPICS) == 6 and all(TOPICS.values())
    assert len(all_questions) == len(set(all_questions)) >= 40


@pytest.mark.parametrize("query", BANK_CASES)
def test_every_question_bank_entry_reaches_chat(
    query: str, orchestrator: FloodPipelineOrchestrator,
) -> None:
    """Submit every question-bank entry through the actual offline chat path."""
    message = _send(_session(), orchestrator, query)
    assert message.branch_code and "tạm chưa phản hồi" not in message.content
    _assert_chips(message)


@pytest.mark.parametrize(
    ("query", "expected_branches", "writes_report"),
    INTENTS,
    ids=[f"intent-{i:02d}" for i in range(1, len(INTENTS) + 1)],
)
def test_chat_selects_the_correct_action_and_only_writes_real_reports(
    query: str,
    expected_branches: set[str] | frozenset[str],
    writes_report: bool,
    orchestrator: FloodPipelineOrchestrator,
) -> None:
    """A question, route, or refusal cannot be mistaken for a report to save."""
    state = _session()
    message = _send(state, orchestrator, query)
    assert message.branch_code in expected_branches, (query, message.branch_code, message.content)
    feedback = orchestrator.db_manager.get_recent_user_feedback(limit=10)
    assert len(feedback) == int(writes_report), (query, feedback)
    if expected_branches == ROUTE_ANSWERS:
        assert state.session_state["last_trace"].computation is not None


@pytest.fixture(scope="module")
def flood_snapshot(tmp_path_factory: pytest.TempPathFactory) -> list[dict]:
    """Load the versioned flood data independently of the chat's history service."""
    manager = DatabaseManager(db_path=str(tmp_path_factory.mktemp("chat-flood") / "observations.db"))
    source = Path(__file__).resolve().parents[1] / "data/raw/flood_observations.csv"
    try:
        assert manager.load_flood_observations_from_csv(str(source)) >= 80
        return manager.get_flood_observations(limit=1000)
    finally:
        manager.close()


@pytest.mark.parametrize(
    ("query", "district"),
    [
        ("Hệ thống có bao nhiêu điểm ngập trong dữ liệu lịch sử?", None),
        ("Có bao nhiêu điểm ngập lịch sử ở Quận 7?", "Quận 7"),
        ("Có bao nhiêu điểm ngập lịch sử ở Quận 8?", "Quận 8"),
        ("Có bao nhiêu điểm ngập lịch sử ở Huyện Nhà Bè?", "Huyện Nhà Bè"),
    ],
    ids=["total", "q7", "q8", "nha-be"],
)
def test_flood_history_counts_agree_with_sqlite(
    query: str, district: str | None, flood_snapshot: list[dict], orchestrator: FloodPipelineOrchestrator,
) -> None:
    """Compare the human-readable count against independent SQL-backed records."""
    reply = _send(_session(), orchestrator, query)
    assert reply.branch_code == "FLOOD_HISTORY", reply.content
    counts = Counter(record["district"] for record in flood_snapshot)
    expected = f"{district}: {counts[district]} điểm" if district else f"{len(flood_snapshot)} điểm/đoạn ngập"
    assert expected in reply.content
    if district:
        assert reply.flood_records and all(row["district"] == district for row in reply.flood_records)


@pytest.mark.parametrize(
    ("query", "street"),
    [
        ("Đường Huỳnh Tấn Phát ngập do đâu?", "Huỳnh Tấn Phát"),
        ("Đường Trần Xuân Soạn ngập do mưa hay triều cường? Cho xem dữ liệu lịch sử.", "Trần Xuân Soạn"),
        ("Nguồn và độ sâu ngập lịch sử trên đường Phạm Thế Hiển là gì?", "Phạm Thế Hiển"),
        ("Cho xem hồ sơ điểm ngập lịch sử trên đường Nguyễn Bình.", "Nguyễn Bình"),
    ],
    ids=["htp", "txs", "pth", "nguyen-binh"],
)
def test_flood_explanation_preserves_depth_cause_and_source(
    query: str, street: str, flood_snapshot: list[dict], orchestrator: FloodPipelineOrchestrator,
) -> None:
    """Verify that displayed history and provenance come from records of the requested road."""
    reply = _send(_session(), orchestrator, query)
    assert reply.branch_code in {"FLOOD_HISTORY", "TIDE_ADVISOR", "AGENT_TOOL"} and reply.flood_records, reply.content
    expected = {row["obs_id"]: row for row in flood_snapshot if street in row["road_name"]}
    for record in reply.flood_records:
        truth = expected[record["obs_id"]]
        for field in ("typical_depth_cm", "max_depth_cm", "cause_type", "source_name", "source_url", "recorded_period"):
            assert record[field] == truth[field], (record["obs_id"], field)
        assert f"{truth['typical_depth_cm']:.0f} cm" in reply.content
        assert truth["source_name"] in reply.content
    assert "nguyên nhân" in reply.content
    _assert_chips(reply)


def _model_answer(**fields: object) -> SimpleNamespace:
    """Simulate a provider's JSON envelope, leaving schema checks active."""
    return SimpleNamespace(is_fallback=False, json_data={"confidence": 0.96, **fields})


def _grounding_provider(
    monkeypatch: pytest.MonkeyPatch, replies: dict[str, dict[str, object]],
) -> None:
    """Send supplied interpretations through the real validation and chat flow."""
    monkeypatch.setenv("GROQ_API_KEY", "grounding-test-placeholder")

    def model(*, prompt: str, **_kwargs: object) -> SimpleNamespace:
        query = prompt.split("TIN NHẮN MỚI: ", 1)[1]
        return _model_answer(**replies[query])

    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", model)
    monkeypatch.setattr("src.ai.llm_provider.call_groq_rest", Mock(side_effect=requests.Timeout))


@pytest.mark.parametrize("offline", (False, True), ids=["provider-json", "offline-rules"])
def test_chat_grounding_flood_question_with_choices_does_not_save(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A choice between flood levels is a question even without punctuation."""
    query = "Cầu Kênh Tẻ đang ngập sâu hay ngập nhẹ"
    _grounding_provider(monkeypatch, {
        query: {
            "kind": "report", "operation": "new", "report_location": "Cầu Kênh Tẻ",
            "report_flood_status": "deep",
            "evidence": {"report_location": "Cầu Kênh Tẻ", "report_flood_status": "ngập sâu"},
        },
    })

    reply = _send(_session(), orchestrator, query, offline=offline)

    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code == "AREA_STATUS", reply.content
    assert "Cầu Kênh Tẻ" in reply.content


def test_chat_grounding_ambiguous_flood_lookup_asks_for_the_road(
    orchestrator: FloodPipelineOrchestrator,
) -> None:
    """A short statement can start a lookup without turning later replies into a report."""
    state = _session()

    first = _send(state, orchestrator, "Tân Thuận ngập")
    assert first.branch_code == "CLARIFY", first.content
    assert "kiểm tra" in first.content.casefold() and "báo ngập" in first.content.casefold()
    assert "Tân Thuận" in first.content
    assert orchestrator.db_manager.get_recent_user_feedback() == []

    second = _send(state, orchestrator, "Kiểm tra")
    assert second.branch_code == "CLARIFY", second.content
    assert "đường" in second.content.casefold()
    assert orchestrator.db_manager.get_recent_user_feedback() == []

    final = _send(state, orchestrator, "Đường Nguyễn Thị Thập")
    assert final.branch_code == "AREA_STATUS", final.content
    assert "Nguyễn Thị Thập" in final.content
    assert orchestrator.db_manager.get_recent_user_feedback() == []


def test_chat_grounding_report_choice_keeps_location_and_can_be_cancelled(
    orchestrator: FloodPipelineOrchestrator,
) -> None:
    """Selecting report retains the place and waits for ground observations."""
    state = _session()
    assert _send(state, orchestrator, "RMIT ngập").branch_code == "CLARIFY"
    assert _send(state, orchestrator, "Báo ngập").branch_code == "CLARIFY"
    assert state.session_state["chat_context"].report_location == "RMIT"
    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert _send(state, orchestrator, "Hủy báo ngập").branch_code == "CHAT"
    assert state.session_state["chat_context"].report_location is None
    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert _send(state, orchestrator, "RMIT ngập").branch_code == "CLARIFY"
    assert _send(state, orchestrator, "Báo ngập").branch_code == "CLARIFY"
    assert _send(state, orchestrator, "Khoảng 30 cm").branch_code == "REPORT"
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert (row["location_name"], row["water_depth_cm"]) == ("RMIT", 30)


def test_chat_grounding_distance_is_not_a_flood_depth(orchestrator: FloodPipelineOrchestrator) -> None:
    """A distance to a landmark leaves the water depth unanswered."""
    reply = _send(_session(), orchestrator, "Báo ngập tại RMIT, cách cổng khoảng 1 m")
    assert reply.branch_code == "CLARIFY", reply.content
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize(("observation", "expected_cm"), [("15 cm", 15), ("0,3 m", 30), ("2 tấc", 20)])
def test_chat_grounding_saves_depth_from_user_units(
    observation: str, expected_cm: int,
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Persist the measured depth even if the model supplied a different number."""
    query = f"Báo ngập tại RMIT, nước sâu {observation}"
    _grounding_provider(monkeypatch, {
        query: {
            "kind": "report", "operation": "new", "report_location": "RMIT", "report_depth_cm": 80,
            "evidence": {"report_location": "RMIT", "report_depth_cm": observation},
        },
    })

    reply = _send(_session(), orchestrator, query, offline=False)

    assert reply.branch_code == "REPORT", reply.content
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert row["water_depth_cm"] == expected_cm


@pytest.mark.parametrize("offline", (False, True), ids=["provider-json", "offline-rules"])
def test_chat_grounding_conflicting_measurements_require_clarification(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A model quoting just one number cannot choose between conflicting observations."""
    query = "Báo ngập tại RMIT, nước sâu 15 cm hoặc 30 cm"
    _grounding_provider(monkeypatch, {
        query: {
            "kind": "report", "operation": "new", "report_location": "RMIT", "report_depth_cm": 15,
            "evidence": {"report_location": "RMIT", "report_depth_cm": "15 cm"},
        },
    })

    reply = _send(_session(), orchestrator, query, offline=offline)

    assert reply.branch_code == "CLARIFY", reply.content
    assert "độ sâu" in reply.content.casefold()
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize("offline", (False, True), ids=["provider-json", "offline-rules"])
def test_chat_grounding_missing_place_keeps_depth_until_next_turn(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A location-only reply completes the pending report with its earlier measurement."""
    query = "Chỗ mình ngập 30 cm"
    _grounding_provider(monkeypatch, {
        query: {"kind": "report", "operation": "new", "report_depth_cm": 30,
                "evidence": {"report_depth_cm": "30 cm"}},
        "RMIT": {"kind": "report", "operation": "continue", "report_location": "RMIT",
                 "evidence": {"report_location": "RMIT"}},
    })
    state = _session()

    first = _send(state, orchestrator, query, offline=offline)
    assert first.branch_code == "CLARIFY", first.content
    assert orchestrator.db_manager.get_recent_user_feedback() == []
    final = _send(state, orchestrator, "RMIT", offline=offline)

    assert final.branch_code == "REPORT", final.content
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert (row["location_name"], row["water_depth_cm"]) == ("RMIT", 30)
    assert not state.session_state["chat_context"].pending_report


def test_chat_grounding_new_unknown_place_cannot_save_report_at_old_place(
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A new unresolved location cannot use the pending report's old location."""
    first_query = "Mình muốn báo ngập tại RMIT"
    next_query = "Báo ngập chỗ khác tại Quán Mây Tím, nước ngập 20 cm"
    _grounding_provider(monkeypatch, {
        first_query: {
            "kind": "report", "operation": "new", "report_location": "RMIT",
            "evidence": {"report_location": "RMIT"},
        },
        next_query: {
            "kind": "report", "operation": "new", "report_location": "Quán Mây Tím",
            "report_depth_cm": 20,
            "evidence": {"report_location": "Quán Mây Tím", "report_depth_cm": "20 cm"},
        },
    })
    state = _session()
    _send(state, orchestrator, first_query, offline=False)
    assert state.session_state["chat_context"].report_location == "RMIT"

    reply = _send(state, orchestrator, next_query, offline=False)

    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code == "CLARIFY", reply.content


def test_chat_grounding_respects_explicit_route_direction(
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both places can appear in the evidence while the model has swapped their roles."""
    query = "Từ RMIT đến SECC"
    _grounding_provider(monkeypatch, {
        query: {
            "kind": "route", "operation": "new", "origin": "SECC", "destination": "RMIT",
            "evidence": {"origin": "SECC", "destination": "RMIT"},
        },
    })
    state = _session()

    reply = _send(state, orchestrator, query, offline=False)

    assert reply.branch_code in ROUTE_ANSWERS, reply.content
    trace = state.session_state["last_trace"]
    assert trace is not None and (trace.intent.origin, trace.intent.destination) == ("RMIT", "SECC")


@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
def test_chat_safety_flood_question_without_question_mark_does_not_report(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Treat the closing words of an unpunctuated flood question as a question."""
    query = "RMIT có ngập tới gối không nhỉ"
    _grounding_provider(monkeypatch, {
        query: {"kind": "report", "operation": "new", "report_location": "RMIT",
                "report_flood_status": "deep",
                "evidence": {"report_location": "RMIT", "report_flood_status": "ngập tới gối"}},
    })

    reply = _send(_session(), orchestrator, query, offline=offline)

    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code in {"AREA_STATUS", "AGENT_TOOL", "FLOOD_HISTORY", "CLARIFY"}, reply.content


@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
@pytest.mark.parametrize("observation", (
    pytest.param("nước không sâu 30 cm", id="negation"),
    pytest.param("nước khoảng 15–30 cm", id="shared-unit-range"),
    pytest.param("nước từ 15 đến 30 cm", id="range-with-direction-words"),
))
def test_chat_safety_non_point_depth_requires_clarification(
    observation: str, offline: bool, orchestrator: FloodPipelineOrchestrator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A negated or ranged depth cannot be saved as one confirmed measurement."""
    query = f"Báo ngập tại RMIT, {observation}"
    _grounding_provider(monkeypatch, {
        query: {"kind": "report", "operation": "new", "report_location": "RMIT",
                "report_depth_cm": 30,
                "evidence": {"report_location": "RMIT", "report_depth_cm": "30 cm"}},
    })

    reply = _send(_session(), orchestrator, query, offline=offline)

    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code == "CLARIFY", reply.content
    assert "độ sâu" in reply.content.casefold()


@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
@pytest.mark.parametrize("observed", (
    "Tân Thuận ngập 20 cm",
    "Mình thấy Tân Thuận ngập 20 cm",
    "Không phải RMIT, Tân Thuận ngập 20 cm",
))
def test_chat_safety_ambiguous_place_does_not_inherit_old_report_location(
    offline: bool, observed: str, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Retain the new observation while the user disambiguates its location."""
    start = "Báo ngập tại RMIT"
    resolved = "Cầu Tân Thuận"
    _grounding_provider(monkeypatch, {
        start: {"kind": "report", "operation": "new", "report_location": "RMIT",
                "evidence": {"report_location": "RMIT"}},
        observed: {"kind": "report", "operation": "continue", "report_depth_cm": 20,
                   "evidence": {"report_depth_cm": "20 cm"}},
        resolved: {"kind": "report", "operation": "continue", "report_location": resolved,
                   "evidence": {"report_location": resolved}},
    })
    state = _session()
    assert _send(state, orchestrator, start, offline=offline).branch_code == "CLARIFY"
    assert state.session_state["chat_context"].report_location == "RMIT"

    reply = _send(state, orchestrator, observed, offline=offline)
    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code == "CLARIFY" and "Tân Thuận" in reply.content

    reply = _send(state, orchestrator, resolved, offline=offline)
    assert reply.branch_code == "REPORT", reply.content
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert (row["location_name"], row["water_depth_cm"]) == (resolved, 20)


@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
def test_chat_safety_clear_report_writes_one_record(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Save a clear report while keeping the route available on the map."""
    state = _session()
    assert _send(state, orchestrator, "Từ Cầu Kênh Tẻ đến RMIT").branch_code in ROUTE_ANSWERS
    route = state.session_state["last_trace"]
    assert route.computation is not None
    query = "Báo ngập tại RMIT, nước sâu 25 cm"
    _grounding_provider(monkeypatch, {
        query: {"kind": "report", "operation": "new", "report_location": "RMIT",
                "report_depth_cm": 25,
                "evidence": {"report_location": "RMIT", "report_depth_cm": "25 cm"}},
    })

    reply = _send(state, orchestrator, query, offline=offline)

    assert reply.branch_code == "REPORT", reply.content
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert (row["location_name"], row["water_depth_cm"]) == ("RMIT", 25)
    assert state.session_state["last_trace"] is route


@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
@pytest.mark.parametrize("observation", (
    "RMIT đang ngập, SECC ngập 25 cm",
    "Báo ngập: RMIT đang ngập; SECC ngập 25 cm",
    "RMIT đang ngập và SECC ngập 25 cm",
    "Đường Tân Thuận đang ngập, Cầu Tân Thuận ngập 25 cm",
))
def test_chat_report_does_not_attach_depth_to_another_observed_place(
    observation: str, offline: bool, orchestrator: FloodPipelineOrchestrator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ask for one complete observation when the message names two flooded places."""
    first = "Báo ngập tại RMIT"
    confirmed = "SECC ngập 25 cm"
    _grounding_provider(monkeypatch, {
        first: {"kind": "report", "operation": "new", "report_location": "RMIT",
                "evidence": {"report_location": "RMIT"}},
        observation: {"kind": "report", "operation": "continue", "report_location": "RMIT",
                      "report_depth_cm": 25,
                      "evidence": {"report_location": "RMIT", "report_depth_cm": "25 cm"}},
        confirmed: {"kind": "report", "operation": "continue", "report_location": "SECC",
                    "report_depth_cm": 25,
                    "evidence": {"report_location": "SECC", "report_depth_cm": "25 cm"}},
    })
    state = _session()
    assert _send(state, orchestrator, first, offline=offline).branch_code == "CLARIFY"

    reply = _send(state, orchestrator, observation, offline=offline)

    assert orchestrator.db_manager.get_recent_user_feedback() == []
    assert reply.branch_code == "CLARIFY" and "địa điểm" in reply.content
    draft = state.session_state["chat_context"]
    assert draft.pending_report and draft.report_location is None and draft.report_depth_cm is None
    assert _send(state, orchestrator, confirmed, offline=offline).branch_code == "REPORT"
    row, = orchestrator.db_manager.get_recent_user_feedback()
    assert (row["location_name"], row["water_depth_cm"]) == ("SECC", 25)


@pytest.mark.parametrize("query", (
    pytest.param("Từ trường RMIT đến SECC", id="place-prefix"),
    pytest.param("Mình đi SECC từ RMIT", id="destination-first"),
    pytest.param("Không đi từ SECC đến RMIT, mình đi từ RMIT đến SECC", id="negated-direction"),
))
@pytest.mark.parametrize("offline", (True, False), ids=["offline", "ai"])
def test_chat_safety_route_checks_direction_against_the_user_words(
    query: str, offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validate the direction before an AI-supplied route reaches the pipeline."""
    _grounding_provider(monkeypatch, {
        query: {"kind": "route", "operation": "new", "origin": "SECC", "destination": "RMIT",
                "evidence": {"origin": "SECC", "destination": "RMIT"}},
    })
    state = _session()

    reply = _send(state, orchestrator, query, offline=offline)

    assert reply.branch_code in ROUTE_ANSWERS, reply.content
    trace = state.session_state["last_trace"]
    assert trace is not None
    assert trace.intent.origin in {"RMIT", "trường RMIT"}
    assert trace.intent.destination == "SECC"


def test_chat_safety_opposite_route_options_require_clarification(
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A model selecting one of two stated directions cannot make it unambiguous."""
    query = "Đi từ SECC đến RMIT hay từ RMIT đến SECC"
    _grounding_provider(monkeypatch, {
        query: {"kind": "route", "operation": "new", "origin": "SECC", "destination": "RMIT",
                "evidence": {"origin": "SECC", "destination": "RMIT"}},
    })
    state = _session()

    reply = _send(state, orchestrator, query, offline=False)

    assert reply.branch_code == "CLARIFY", reply.content
    assert state.session_state["last_trace"] is None


def test_chat_safety_followup_uses_the_route_that_the_chat_actually_computed(
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After a deterministic recovery, a vehicle change must use the recovered route."""
    query = "Từ RMIT đến SECC"
    _grounding_provider(monkeypatch, {
        query: {"kind": "unrecognized", "operation": "new"},
    })
    state = _session()
    _send(state, orchestrator, "Từ Cầu Kênh Tẻ đến RMIT")

    reply = _send(state, orchestrator, query, offline=False)
    assert reply.branch_code in ROUTE_ANSWERS, reply.content
    trace = state.session_state["last_trace"]
    assert trace is not None and (trace.intent.origin, trace.intent.destination) == ("RMIT", "SECC")
    saved = state.session_state["chat_memory_route"]
    assert (saved["origin"], saved["destination"]) == ("RMIT", "SECC")

    reply = _send(state, orchestrator, "Đổi sang xe số")
    assert reply.branch_code in ROUTE_ANSWERS, reply.content
    updated = state.session_state["last_trace"]
    assert (updated.intent.origin, updated.intent.destination) == ("RMIT", "SECC")
    assert updated.intent.vehicle_type is VehicleType.MOTORBIKE


@pytest.mark.parametrize("error", (
    pytest.param(ProviderHTTPError(503), id="api-unavailable"),
    pytest.param(requests.ConnectionError(), id="network-disconnected"),
))
def test_chat_provider_outage_uses_static_route(
    error: Exception, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Route the screenshot's exact query without relying on network services."""
    monkeypatch.setenv("GROQ_API_KEY", "offline-test-placeholder")
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    provider = Mock(side_effect=error)
    rain = Mock(side_effect=AssertionError("Fallback must skip live weather"))
    monkeypatch.setattr("src.ai.llm_provider.call_groq_rest", provider)
    monkeypatch.setattr(orchestrator.rain_service, "fetch", rain)
    state = _session()

    reply = _send(state, orchestrator, "tu cau phu my ve cho tan thuan bang xe tay ga", offline=False)

    assert reply.branch_code in ROUTE_ANSWERS, reply.content
    assert "Đang dùng chế độ dự phòng." in reply.content
    trace = state.session_state["last_trace"]
    assert trace is not None and trace.computation is not None
    assert (trace.intent.origin, trace.intent.destination) == ("cau phu my", "cho tan thuan")
    assert trace.intent.vehicle_type is VehicleType.SCOOTER
    assert trace.rain_context["source"] == "default"
    assert provider.call_count == 2
    rain.assert_not_called()
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize("mode", ("online", "timeout", "offline"))
@pytest.mark.parametrize(("area_key", "query", "has_conditions"), WEATHER_CASES)
def test_weather_chat_uses_only_available_current_evidence(
    mode: str, area_key: str, query: str, has_conditions: bool,
    weather_orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the real weather parser with a stubbed HTTP reply and check the visible result."""
    reference = AREA_REFERENCES[area_key]
    area_span = "Nhà Bè" if area_key == "nha be" else reference.area
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "weather-test-placeholder")
    monkeypatch.setattr(
        "src.ai.conversation_context.execute_llm_request",
        lambda **_: _model_answer(
            kind="weather", operation="new", area=area_span, evidence={"area": area_span}
        ),
    )
    response = Mock(spec=requests.Response)
    response.json.return_value = {
        "current": {
            "time": int(datetime.now(timezone.utc).timestamp()), "interval": 900,
            "precipitation": 0.75, "temperature_2m": 29.0, "apparent_temperature": 33,
            "relative_humidity_2m": 72, "wind_speed_10m": 8.0, "weather_code": 3,
        },
        "current_units": {
            "precipitation": "mm", "temperature_2m": "°C", "apparent_temperature": "°C",
            "relative_humidity_2m": "%", "wind_speed_10m": "km/h", "weather_code": "wmo code",
        },
    }
    http = Mock(return_value=response, side_effect=requests.Timeout if mode == "timeout" else None)
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", http)

    reply = _send(_session(), weather_orchestrator, query, offline=(mode == "offline"))
    assert reply.branch_code == "AREA_STATUS", reply.content
    assert reference.area in reply.content
    assert any(reference.area in prompt for prompt in _assert_chips(reply))
    if mode == "offline":
        http.assert_not_called()
        assert "dự phòng" in reply.content and "Nguồn: Open-Meteo" not in reply.content
    else:
        http.assert_called_once()
        params = http.call_args.kwargs["params"]
        assert (params["latitude"], params["longitude"]) == (reference.latitude, reference.longitude)
        if mode == "timeout":
            assert "hết thời gian chờ" in reply.content and "mm/giờ" not in reply.content
        else:
            assert "3.0 mm/giờ" in reply.content and "Nguồn: Open-Meteo" in reply.content
            if has_conditions:
                for value in ("29.0°C", "72%", "8.0 km/giờ", "nhiều mây"):
                    assert value in reply.content
    assert "chưa được xác minh" in reply.content or "chưa xác nhận" in reply.content


def test_route_followup_clarifies_there_then_answers_for_the_selected_end(
    orchestrator: FloodPipelineOrchestrator,
) -> None:
    """A read-only question with two possible endpoints needs one clear selection."""
    state = _session()
    first = _send(state, orchestrator, "Từ Cầu Kênh Tẻ đến RMIT")
    assert "Điểm đến có ngập không?" in (first.follow_up_prompts or [])
    route = state.session_state["last_trace"]

    ambiguous = _send(state, orchestrator, "Ở đó có ngập không?")
    assert ambiguous.branch_code == "CLARIFY"
    assert "Cầu Kênh Tẻ" in ambiguous.content and "RMIT" in ambiguous.content
    assert ambiguous.follow_up_prompts == ["Điểm đi", "Điểm đến"]
    answer = _send(state, orchestrator, "Điểm đến")

    assert answer.branch_code == "AREA_STATUS" and "RMIT" in answer.content
    assert "chưa" in answer.content.casefold()
    assert state.session_state["last_trace"] is route
    assert orchestrator.db_manager.get_recent_user_feedback() == []


def test_route_followup_checks_rain_at_destination_without_recalculating(
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An existing endpoint identifies the weather point before the provider is called."""
    from src.deterministic.spatial_utils import SpatialService

    state = _session()
    _send(state, orchestrator, "Từ Cầu Kênh Tẻ đến RMIT")
    route = state.session_state["last_trace"]
    now = datetime.now(timezone.utc)
    rain = Mock(return_value=SimpleNamespace(
        rain_level=RainLevel.LIGHT, mm_per_hour=2.0, valid_at=now, fetched_at=now,
    ))
    monkeypatch.setattr(orchestrator, "rain_service", SimpleNamespace(fetch=rain))
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    understand = Mock(side_effect=AssertionError("an explicit saved endpoint needs no AI call"))
    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", understand)
    monkeypatch.setenv("GROQ_API_KEY", "local-test-placeholder")

    answer = _send(state, orchestrator, "Còn điểm đến có mưa không?", offline=False)

    assert answer.branch_code == "AREA_STATUS"
    assert "RMIT" in answer.content and "2.0 mm/giờ" in answer.content and "Open-Meteo" in answer.content
    rain.assert_called_once_with(*SpatialService.geocode_offline("RMIT"))
    understand.assert_not_called()
    assert state.session_state["last_trace"] is route
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize(("choose_endpoint", "has_tomorrow"), (
    pytest.param(False, True, id="direct"),
    pytest.param(True, True, id="after-clarification"),
    pytest.param(False, False, id="no-data-for-tomorrow"),
))
def test_route_followup_uses_tomorrow_forecast_at_destination(
    choose_endpoint: bool, has_tomorrow: bool,
    orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep the requested day even when the endpoint is selected on the next turn."""
    from src.deterministic.spatial_utils import SpatialService
    from src.weather import forecast_service

    state = _session()
    _send(state, orchestrator, "Từ RMIT đến SECC")
    route = state.session_state["last_trace"]
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setenv("WEATHER_LIVE_ENABLED", "1")
    monkeypatch.setattr(forecast_service, "now_vn", lambda: datetime(2026, 11, 28, 11))
    monkeypatch.setattr(forecast_service, "_cache", {})
    daily = {"time": ["2026-11-28", "2026-11-29"], "precipitation_sum": [0.0, 13.5]}
    if not has_tomorrow:
        daily = {"time": ["2026-11-28"], "precipitation_sum": [0.0]}
    http = Mock(return_value={
        "current": {"time": "2026-11-28T11:00", "precipitation": 0.0},
        "daily": daily,
    })
    monkeypatch.setattr(forecast_service, "_default_http_get", http)
    current = Mock(return_value=SimpleNamespace(
        rain_level=RainLevel.NONE, mm_per_hour=0.0,
        valid_at=datetime(2026, 11, 28, 4, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 11, 28, 4, tzinfo=timezone.utc),
    ))
    monkeypatch.setattr(orchestrator, "rain_service", SimpleNamespace(fetch=current))
    if choose_endpoint:
        question = _send(state, orchestrator, "Ngày mai ở đó có mưa không?", offline=False)
        assert question.branch_code == "CLARIFY"
        http.assert_not_called()
    query = "Điểm đến" if choose_endpoint else "Ngày mai ở điểm đến có mưa không?"

    reply = _send(state, orchestrator, query, offline=False)

    assert reply.branch_code == "AREA_STATUS"
    assert "SECC" in reply.content and "29/11/2026" in reply.content
    if has_tomorrow:
        assert "13.5 mm" in reply.content and "Open-Meteo" in reply.content
    else:
        assert "Chưa có dự báo mưa" in reply.content and "0.0 mm" not in reply.content
    current.assert_not_called()
    http.assert_called_once()
    params = http.call_args.args[1]
    coords = SpatialService.geocode_offline("SECC")
    assert coords is not None
    assert (params["latitude"], params["longitude"]) == tuple(round(value, 4) for value in coords)
    assert state.session_state["last_trace"] is route
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize("query", (
    "Điểm đến có ngập không, còn Quận 8 có mưa không?",
    "Quận 8 có mưa không? Điểm đến có ngập không?",
    "Quận 8 có mưa không và điểm đến có ngập không?",
))
def test_route_followup_keeps_weather_and_flood_locations_separate(
    query: str, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the explicitly named district for rain and the saved endpoint for flooding."""
    state = _session()
    _send(state, orchestrator, "Từ RMIT đến SECC")
    route = state.session_state["last_trace"]
    now = datetime.now(timezone.utc)
    rain = Mock(return_value=SimpleNamespace(
        rain_level=RainLevel.LIGHT, mm_per_hour=2.0, valid_at=now, fetched_at=now,
    ))
    monkeypatch.setattr(orchestrator, "rain_service", SimpleNamespace(fetch=rain))
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")

    reply = _send(state, orchestrator, query, offline=False)

    assert reply.branch_code == "AREA_STATUS"
    weather, flood = reply.content.split("\n\n", maxsplit=1)
    assert "Quận 8" in weather and "2.0 mm/giờ" in weather
    assert "SECC" in flood and "ngập" in flood
    reference = AREA_REFERENCES["quan 8"]
    rain.assert_called_once_with(reference.latitude, reference.longitude)
    assert state.session_state["last_trace"] is route
    assert orchestrator.db_manager.get_recent_user_feedback() == []


@pytest.mark.parametrize("offline", (False, True), ids=["provider-json", "offline-rules"])
def test_seven_turn_route_keeps_known_facts_after_switching_topics(
    offline: bool, orchestrator: FloodPipelineOrchestrator, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fill an incomplete route, then change vehicle, rain and destination before and after weather."""
    cases = (
        ("Đi đến RMIT bằng Vision", {"kind": "route", "operation": "new",
                                     "destination": "RMIT", "vehicle_type": "scooter",
                                     "evidence": {"destination": "RMIT", "vehicle_type": "Vision"}}),
        ("Mình đang ở Cầu Kênh Tẻ", {"kind": "route", "operation": "continue", "origin": "Cầu Kênh Tẻ",
                                      "evidence": {"origin": "Cầu Kênh Tẻ"}}),
        ("Đổi sang xe số", {"kind": "route", "operation": "update", "vehicle_type": "motorbike",
                            "evidence": {"vehicle_type": "xe số"}}),
        ("Mưa lớn rồi, tính lại tuyến này", {"kind": "route", "operation": "update", "rain_level": "heavy",
                                            "evidence": {"rain_level": "Mưa lớn"}}),
        ("Ý mình là SECC, không phải RMIT", {"kind": "route", "operation": "update", "destination": "SECC",
                                            "evidence": {"destination": "SECC"}}),
        ("Quận 7 hiện có mưa không?", {"kind": "weather", "operation": "new", "area": "Quận 7",
                                       "evidence": {"area": "Quận 7"}}),
        ("Đổi sang ô tô", {"kind": "route", "operation": "update", "vehicle_type": "car",
                           "evidence": {"vehicle_type": "ô tô"}}),
    )
    replies = {query: payload for query, payload in cases}
    monkeypatch.setenv("GROQ_API_KEY", "context-test-placeholder")

    def model(*, prompt: str, **_kwargs: object) -> SimpleNamespace:
        return _model_answer(**replies[prompt.split("TIN NHẮN MỚI: ", 1)[1]])

    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", model)
    # Optional route narration also calls the provider. Exercise its safe local response.
    monkeypatch.setattr("src.ai.llm_provider.call_groq_rest", Mock(side_effect=requests.Timeout))
    session = _session()
    _send(session, orchestrator, cases[0][0], offline=offline)
    pending = session.session_state["chat_context"]
    assert pending.pending and pending.origin is None and pending.destination == "RMIT"
    expected_turns = (
        ("RMIT", VehicleType.SCOOTER, RainLevel.MEDIUM),
        ("RMIT", VehicleType.MOTORBIKE, RainLevel.MEDIUM),
        ("RMIT", VehicleType.MOTORBIKE, RainLevel.HEAVY),
        ("SECC", VehicleType.MOTORBIKE, RainLevel.HEAVY),
        ("SECC", VehicleType.MOTORBIKE, RainLevel.HEAVY),
        ("SECC", VehicleType.CAR, RainLevel.HEAVY),
    )
    for index, ((query, _), (destination, vehicle, rain)) in enumerate(
        zip(cases[1:], expected_turns, strict=True), start=2,
    ):
        previous = session.session_state["last_trace"]
        reply = _send(session, orchestrator, query, offline=offline)
        trace = session.session_state["last_trace"]
        if index == 6:
            assert reply.branch_code == "AREA_STATUS" and trace is previous
        else:
            assert reply.branch_code in ROUTE_ANSWERS, (index, query, reply.content)
            assert trace is not previous and trace.computation is not None
        assert (trace.intent.origin, trace.intent.destination) == ("Cầu Kênh Tẻ", destination)
        assert (trace.intent.vehicle_type, trace.intent.rain_level) == (vehicle, rain)
        assert trace.rain_context["source"] == ("default" if index < 4 else "user")
        context: ChatContext = session.session_state["chat_context"]
        assert not context.pending and context.destination == destination
