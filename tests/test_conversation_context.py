"""Natural chat context must use user evidence and keep route state separate from UI defaults."""

from datetime import datetime, timedelta, timezone
from itertools import product
from types import SimpleNamespace

import pytest

from src.ai.conversation_context import ChatContext, ChatKind, PendingTask, understand_chat_turn
from src.ai.guardrails import normalize_for_security
from src.ai.place_resolution import _distance, resolve_place
from src.schemas.pipeline_schemas import FloodReportStatus, RainLevel, VehicleType
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store


def _model(monkeypatch: pytest.MonkeyPatch, *responses: dict[str, object]) -> list[str]:
    """Return controlled model JSON while recording which model was chosen."""
    choices: list[str] = []
    replies = iter(responses)

    def fake_provider(**kwargs: object) -> SimpleNamespace:
        choices.append(str(kwargs["model_choice"]))
        return SimpleNamespace(is_fallback=False, json_data=next(replies))

    monkeypatch.setenv("GROQ_API_KEY", "test-only-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", fake_provider)
    return choices


def test_context_has_one_pending_task() -> None:
    context = ChatContext(pending_task=PendingTask.REPORT, area="quan 7")
    assert context.pending_report and not context.pending_weather and not context.pending


@pytest.mark.parametrize(("query", "destination"), (
    ("RMIT ve Cau Phu My duong nao it ngap?", "Cầu Phú Mỹ"),
    ("RMIT tới FV, trời mưa sao?", "Bệnh viện FV"),
    ("Từ RMIT đến SECC, không cần cam kết 100%", "SECC"),
    ("Từ RMIT đến SECC, không cần cam kết 100% không ngập", "SECC"),
))
def test_offline_grounded_shorthand_route_preserves_the_named_pair(query: str, destination: str) -> None:
    """Two grounded places and a direction marker support a route request."""
    result = understand_chat_turn(query, ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert result.intent.origin == "RMIT"
    assert normalize_for_security(result.intent.destination or "") == normalize_for_security(destination)
    assert not result.intent.asks_absolute_guarantee


def test_offline_explicit_guarantee_request_still_reaches_the_pipeline_as_a_guarantee() -> None:
    result = understand_chat_turn(
        "Từ RMIT đến SECC, tìm đường chắc chắn không ngập", ChatContext(), force_fallback=True,
    )
    assert result.intent is not None and result.intent.asks_absolute_guarantee


def test_offline_vehicle_correction_accepts_a_conversational_intro() -> None:
    result = understand_chat_turn(
        "Khoan, đổi sang xe Vision",
        ChatContext(origin="RMIT", destination="SECC", vehicle_type=VehicleType.CAR),
        force_fallback=True,
    )
    assert result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("RMIT", "SECC")
    assert result.intent.vehicle_type is VehicleType.SCOOTER


@pytest.mark.parametrize("query", ("Muốn báo ngập ở đâu?", "Mình muốn biết cách báo ngập"))
def test_offline_report_instructions_are_read_only(query: str) -> None:
    result = understand_chat_turn(query, ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.HELP and result.intent is None


def test_offline_weather_question_can_omit_the_word_weather() -> None:
    result = understand_chat_turn("Tôi đang ở Quận 8, trời như thế nào?", ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.WEATHER and result.area == "quan 8"


def test_offline_point_flood_question_without_an_area_asks_where() -> None:
    result = understand_chat_turn("RMIT có ngập tới gối không?", ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.WEATHER and result.intent is None
    assert result.context.pending_weather and result.clarification


def test_bounded_place_distance_preserves_all_matches_inside_the_typo_limit() -> None:
    """Keep the exact edit score inside the band, including adjacent swaps."""
    words = ["".join(chars) for size in range(5) for chars in product("ab", repeat=size)]
    words.extend(("rmit", "rmti", "cau ken te", "cau kenh te", "nguyen thi thap", "quan may tim"))
    assert _distance("rmit", "rmti", limit=1) == 1
    for left, right in product(words, repeat=2):
        distance = _distance(left, right)
        for limit in (1, 2):
            assert _distance(left, right, limit=limit) == min(distance, limit + 1)


def test_previous_streamlit_chat_state_migrates_on_next_turn() -> None:
    previous = SimpleNamespace(
        origin=None, destination=None, vehicle_type=None, rain_level=None,
        area="quan 7", pending=False, pending_report=True, pending_weather=False,
        report_location="RMIT",
    )
    result = understand_chat_turn("ngập tới gối", previous, force_fallback=True)
    assert result.kind is ChatKind.REPORT
    assert result.intent is not None and result.intent.report_location == "RMIT"


def test_conflicting_model_labels_are_retried_without_online_rules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    choices: list[str] = []

    def fake_provider(**kwargs: object) -> SimpleNamespace:
        choices.append(str(kwargs["model_choice"]))
        if len(choices) == 1:
            return SimpleNamespace(is_fallback=False, json_data={
                "kind": "weather", "operation": "new", "confidence": 0.95,
                "area": "quan 7", "evidence": {"area": "Quận 7"},
            })
        return SimpleNamespace(is_fallback=False, json_data={
            "kind": "route", "operation": "new", "confidence": 0.9,
            "origin": "RMIT", "destination": "SECC",
            "evidence": {"origin": "RMIT", "destination": "SECC"},
        })

    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", fake_provider)
    result = understand_chat_turn("Từ RMIT đến SECC; Quận 7 có mưa không?", ChatContext())
    assert choices == ["openai/gpt-oss-20b", "gemini-3.5-flash-lite"]
    assert result.kind is ChatKind.ROUTE and result.source == "llm"
    assert result.intent is not None


def test_conflicting_online_models_ask_again_without_static_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, *([{
        "kind": "weather", "operation": "new", "confidence": 0.95,
    }] * 2))
    previous = ChatContext()
    result = understand_chat_turn("Từ RMIT đến SECC", previous)
    assert result.source == "ai_uncertain" and result.context is previous
    assert result.intent is None and result.clarification


@pytest.mark.parametrize(("context", "expected"), [
    (ChatContext(destination="RMIT", pending_task=PendingTask.ROUTE), "điểm đi"),
    (ChatContext(pending_task=PendingTask.REPORT, report_location="RMIT"), "mức ngập"),
    (ChatContext(pending_task=PendingTask.WEATHER), "khu vực"),
])
def test_uncertain_ai_asks_only_the_missing_fact(
    monkeypatch: pytest.MonkeyPatch, context: ChatContext, expected: str,
) -> None:
    _model(monkeypatch, *([{"kind": "unsupported"}] * 2))
    result = understand_chat_turn("...", context)
    assert result.source == "ai_uncertain"
    assert expected in (result.clarification or "").lower()


def test_explicit_route_question_with_flood_word_keeps_model_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "route", "operation": "new", "confidence": 0.9,
                         "origin": "RMIT", "destination": "SECC",
                         "evidence": {"origin": "RMIT", "destination": "SECC"}})
    result = understand_chat_turn("RMIT tới SECC đường nào ít ngập?", ChatContext())
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert result.source == "llm"


def test_flood_depth_question_rejects_model_route_guess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "route", "operation": "new", "confidence": 0.9,
                         "destination": "RMIT", "evidence": {"destination": "RMIT"}},
           {"kind": "weather", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("RMIT có ngập tới gối không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.intent is None


def test_negated_depth_never_creates_a_report_from_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "report", "operation": "new", "confidence": 0.9,
                         "report_location": "RMIT", "report_flood_status": "shallow",
                         "evidence": {"report_location": "RMIT",
                                      "report_flood_status": "không ngập tới gối"}})
    result = understand_chat_turn("RMIT không ngập tới gối", ChatContext())
    assert result.kind is ChatKind.REPORT and result.intent is None
    assert result.context.pending_task is PendingTask.REPORT
    assert result.clarification


def test_bare_tan_thuan_is_ambiguous_even_if_a_street_has_that_name() -> None:
    result = understand_chat_turn("Đi đến Tan Thuan", ChatContext(), force_fallback=True)
    assert result.intent is None and result.clarification
    assert result.context.destination is None


def test_exact_road_name_does_not_hide_multiple_landmark_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.ai.place_resolution._candidates", lambda: (
        ("Tân Thuận", "tan thuan", (0.0, 0.0)),
        ("Cầu Tân Thuận", "cau tan thuan", (1.0, 1.0)),
        ("Chợ Tân Thuận", "cho tan thuan", (2.0, 2.0)),
    ))
    assert resolve_place("Tan Thuan", "Tan Thuan").ambiguous


@pytest.mark.parametrize("area", ["Quận 7", "Quận 8", "Nhà Bè"])
def test_supported_area_name_is_still_a_valid_place(area: str) -> None:
    assert resolve_place(area, area).value is not None


def test_model_may_repeat_confirmed_destination_without_new_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    choices = _model(monkeypatch, {
        "kind": "route", "operation": "continue", "confidence": 0.9,
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT",
        "evidence": {"origin": "Cầu Kênh Tẻ"},
    })
    prior = ChatContext(destination="RMIT", pending_task=PendingTask.ROUTE)
    result = understand_chat_turn("Tôi ở Cầu Kênh Tẻ", prior)
    assert len(choices) == 1
    assert result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")


def test_destination_with_polite_suffix_completes_pending_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "route", "operation": "continue", "confidence": 0.9,
                         "destination": "Bệnh viện FV nha",
                         "evidence": {"destination": "Bệnh viện FV nha"}})
    result = understand_chat_turn("Đích là Bệnh viện FV nha",
                                  ChatContext(origin="SECC", pending_task=PendingTask.ROUTE))
    assert result.intent is not None
    assert result.intent.destination == "Bệnh viện FV"


def test_destination_can_be_a_substring_of_quoted_user_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "route", "operation": "continue", "confidence": 0.9,
                         "destination": "Bệnh viện FV",
                         "evidence": {"destination": "Đích là Bệnh viện FV nha"}})
    result = understand_chat_turn("Đích là Bệnh viện FV nha",
                                  ChatContext(origin="SECC", pending_task=PendingTask.ROUTE))
    assert result.intent is not None and result.intent.destination == "Bệnh viện FV"


def test_unique_short_acronym_can_resolve_to_one_locatable_place() -> None:
    match = resolve_place("FV", "Bệnh viện FV")
    assert match.value == "Bệnh viện FV"
    assert resolve_place("FV", "FV").value == "Bệnh viện FV"


def test_valid_evidence_outweighs_uncalibrated_model_confidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {
        "kind": "weather", "operation": "new", "confidence": 0.4,
        "area": "quan 7", "evidence": {"area": "Quận 7"},
    })
    result = understand_chat_turn("Thời tiết Quận 7", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.source == "llm"


def test_named_weather_area_survives_model_omission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "weather", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("Q7 có mưa không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area == "quan 7"


def test_weather_question_without_supported_area_asks_one_area_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "weather", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("RMIT có ngập tới gối không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area is None
    assert result.context.pending_task is PendingTask.WEATHER
    assert "khu vực" in (result.clarification or "")


def test_report_clarification_asks_only_first_missing_fact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _model(monkeypatch, {"kind": "report", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("Tôi muốn báo ngập", ChatContext())
    assert result.kind is ChatKind.REPORT
    assert result.context.pending_task is PendingTask.REPORT
    assert "ở đường hoặc điểm nào" in (result.clarification or "")
    assert "Mức ngập" not in (result.clarification or "")


def test_auto_tries_gemini_when_groq_semantics_are_unusable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A live Gemini key gets a chance before any rule-based answer."""
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    choices = []
    def fake_provider(**kwargs):
        choices.append(kwargs["model_choice"])
        if len(choices) == 1:
            return SimpleNamespace(is_fallback=False, json_data={"kind": "weather", "confidence": 0.2})
        return SimpleNamespace(is_fallback=False, json_data={
            "kind": "weather", "operation": "new", "confidence": 0.92,
            "area": "quan 7", "evidence": {"area": "Quận 7"},
        })
    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", fake_provider)
    result = understand_chat_turn("Thời tiết Quận 7", ChatContext())
    assert choices == ["openai/gpt-oss-20b", "gemini-3.5-flash-lite"]
    assert result.source == "llm" and result.kind is ChatKind.WEATHER
    assert result.provider == "gemini-3.5-flash-lite"


def test_online_provider_failure_keeps_report_pending_for_missing_location(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    choices = []
    def fake_provider(**kwargs):
        choices.append(kwargs["model_choice"])
        return SimpleNamespace(is_fallback=True, json_data=None, error="provider_request_failed")
    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", fake_provider)
    previous = ChatContext(pending_task=PendingTask.REPORT, area="quan 7")
    result = understand_chat_turn("ở đường này", previous)
    assert choices == ["openai/gpt-oss-20b", "gemini-3.5-flash-lite"]
    assert result.source == "rule_based_fallback" and result.reason_code == "provider_request_failed"
    assert result.context.pending_report and result.context.area == previous.area
    assert result.intent is None and "Quận 7" in (result.clarification or "")


def test_missing_ai_configuration_is_explicit_not_static(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    result = understand_chat_turn("Mưa ở Quận 7 sao rồi?", ChatContext())
    assert result.source == "ai_unavailable"
    assert result.intent is None and result.clarification


def test_natural_route_vehicle_and_rain_have_literal_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    """Accept semantic categories beyond the old vehicle and rain keyword lists."""
    query = "Mình lái xe bốn bánh từ Cầu Kênh Tẻ qua RMIT, trời đổ mưa như trút"
    choices = _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.94,
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT", "vehicle_type": "car",
        "rain_level": "heavy", "evidence": {
            "origin": "Cầu Kênh Tẻ", "destination": "RMIT",
            "vehicle_type": "xe bốn bánh", "rain_level": "mưa như trút",
        },
    })
    result = understand_chat_turn(query, ChatContext())
    assert choices == ["openai/gpt-oss-20b"]
    assert result.kind is ChatKind.ROUTE and result.source == "llm"
    assert result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")
    assert result.intent.vehicle_type is VehicleType.CAR
    assert result.explicit_rain is RainLevel.HEAVY


def test_missing_place_then_followup_completes_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Carry only the stated destination into the next turn."""
    _model(monkeypatch,
           {"kind": "route", "operation": "new", "confidence": 0.9,
            "destination": "RMIT", "evidence": {"destination": "RMIT"}},
           {"kind": "route", "operation": "continue", "confidence": 0.9,
            "origin": "Cầu Kênh Tẻ", "evidence": {"origin": "Cầu Kênh Tẻ"}})
    first = understand_chat_turn("Đi tới RMIT", ChatContext())
    assert first.intent is None and first.context.destination == "RMIT"
    assert "điểm đi" in (first.clarification or "")
    second = understand_chat_turn("Mình đang ở Cầu Kênh Tẻ", first.context)
    assert second.intent is not None
    assert (second.intent.origin, second.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")


def test_new_request_replaces_context_and_vehicle_update_keeps_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Distinguish a route correction from a separate journey."""
    _model(monkeypatch,
           {"kind": "route", "operation": "update", "confidence": 0.9,
            "vehicle_type": "scooter", "evidence": {"vehicle_type": "Vision"}},
           {"kind": "route", "operation": "new", "confidence": 0.9,
            "origin": "SECC", "destination": "Bệnh viện FV",
            "evidence": {"origin": "SECC", "destination": "Bệnh viện FV"}})
    old = ChatContext(origin="Cầu Kênh Tẻ", destination="RMIT", vehicle_type=VehicleType.CAR)
    updated = understand_chat_turn("Đổi sang xe Vision nhé", old)
    assert updated.intent is not None and updated.intent.vehicle_type is VehicleType.SCOOTER
    assert updated.intent.origin == "Cầu Kênh Tẻ"
    new = understand_chat_turn("Tuyến mới: từ SECC đến Bệnh viện FV", updated.context)
    assert new.intent is not None
    assert (new.intent.origin, new.intent.destination) == ("SECC", "Bệnh viện FV")
    assert new.intent.vehicle_type is VehicleType.SCOOTER


def test_invented_place_is_not_used_and_model_escalates(monkeypatch: pytest.MonkeyPatch) -> None:
    """A place without a quote in the user message cannot become a route endpoint."""
    choices = _model(monkeypatch, *([{
        "kind": "route", "operation": "new", "confidence": 0.95,
        "origin": "Lotte Mart", "destination": "RMIT",
        "evidence": {"destination": "RMIT"},
    }] * 2))
    result = understand_chat_turn("Đi đến RMIT", ChatContext())
    assert choices == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    assert result.intent is None and result.context.origin is None


def test_ambiguous_reference_asks_instead_of_reusing_wrong_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not resolve 'there' when both prior endpoints could be meant."""
    _model(monkeypatch, {"kind": "route", "operation": "update", "confidence": 0.9,
                         "origin": "ở đó", "evidence": {"origin": "ở đó"}})
    prior = ChatContext(origin="Cầu Kênh Tẻ", destination="RMIT")
    result = understand_chat_turn("Vậy ở đó sang chỗ kia?", prior)
    assert result.intent is None and "địa điểm nào" in (result.clarification or "")


def test_weather_followup_and_report_without_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A district follow-up remains weather, while vague reporting cannot write."""
    _model(monkeypatch,
           {"kind": "weather", "operation": "continue", "confidence": 0.9,
            "area": "Quận 8", "evidence": {"area": "Q8"}},
           {"kind": "report", "operation": "new", "confidence": 0.9})
    weather = understand_chat_turn("Vậy Q8 thì sao?", ChatContext(area="quan 7"))
    assert weather.kind is ChatKind.WEATHER and weather.area == "quan 8"
    report = understand_chat_turn("Tôi muốn báo một chỗ ngập", weather.context)
    assert report.kind is ChatKind.REPORT and report.intent is None
    assert report.clarification


def test_offline_report_help_never_creates_report() -> None:
    """The third quick prompt must request guidance, not create database input."""
    result = understand_chat_turn(
        "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?",
        ChatContext(), force_fallback=True,
    )
    assert result.kind is ChatKind.HELP and result.intent is None


def test_offline_knee_depth_is_report_not_missing_route_origin() -> None:
    """A natural flood observation after the report prompt must not ask for a route origin."""
    result = understand_chat_turn("rmit, ngập tới đầu gối", ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.REPORT
    assert result.clarification is None
    assert result.intent is not None
    assert result.intent.report_location == "RMIT"
    assert result.intent.report_flood_status is FloodReportStatus.DEEP
    assert result.intent.report_depth_source == "representative"


def test_offline_rain_plus_knee_depth_is_one_report() -> None:
    """Rain in the same observation must not turn a flood report into a route or weather query."""
    result = understand_chat_turn("rmit, mưa lớn ngập tới gối", ChatContext(),
                                  force_fallback=True)
    assert result.kind is ChatKind.REPORT
    assert result.clarification is None
    assert result.intent is not None
    assert result.intent.report_location == "RMIT"
    assert result.intent.report_flood_status is FloodReportStatus.DEEP


def test_negated_depth_observation_asks_one_depth_question() -> None:
    """A bound like 'below knee' is not an exact flood depth or a weather question."""
    result = understand_chat_turn("RMIT không ngập tới gối", ChatContext(),
                                  force_fallback=True)
    assert result.kind is ChatKind.REPORT
    assert result.intent is None
    assert result.clarification is not None
    assert "mức nào" in result.clarification


def test_pending_report_keeps_location_across_two_short_replies() -> None:
    """The report button's question supplies intent while the user supplies facts in turns."""
    first = understand_chat_turn("RMIT", ChatContext(pending_task=PendingTask.REPORT), force_fallback=True)
    assert first.kind is ChatKind.REPORT
    assert first.clarification is not None
    assert first.context.report_location == "RMIT"
    second = understand_chat_turn("ngập tới gối", first.context, force_fallback=True)
    assert second.kind is ChatKind.REPORT
    assert second.clarification is None
    assert second.intent is not None
    assert second.intent.report_location == "RMIT"
    assert second.intent.report_flood_status is FloodReportStatus.DEEP
    assert second.context.pending_report is False


def test_online_pending_report_calls_model_and_remembers_district(monkeypatch: pytest.MonkeyPatch) -> None:
    choices = _model(monkeypatch, {
        "kind": "report", "operation": "continue", "confidence": 0.94,
        "area": "quan 7", "evidence": {"area": "q7"},
    })
    result = understand_chat_turn("q7", ChatContext(pending_task=PendingTask.REPORT), groq_api_key="test-only-key")
    assert choices == ["openai/gpt-oss-20b"]
    assert result.kind is ChatKind.REPORT and result.source == "llm"
    assert result.context.area == "quan 7" and result.context.pending_report
    assert "Quận 7" in (result.clarification or "")


def test_online_pending_weather_calls_model_for_short_district(monkeypatch: pytest.MonkeyPatch) -> None:
    choices = _model(monkeypatch, {
        "kind": "weather", "operation": "continue", "confidence": 0.94,
        "area": "quan 7", "evidence": {"area": "q7"},
    })
    result = understand_chat_turn("q7", ChatContext(pending_task=PendingTask.WEATHER), groq_api_key="test-only-key")
    assert choices == ["openai/gpt-oss-20b"]
    assert result.kind is ChatKind.WEATHER and result.area == "quan 7"
    assert result.context.pending_weather is False


def test_online_report_follows_up_location_then_observed_depth(monkeypatch: pytest.MonkeyPatch) -> None:
    choices = _model(monkeypatch,
        {"kind": "report", "operation": "continue", "confidence": 0.9,
         "report_location": "RMIT", "evidence": {"report_location": "RMIT"}},
        {"kind": "report", "operation": "continue", "confidence": 0.9,
         "report_flood_status": "deep", "evidence": {"report_flood_status": "ngập tới gối"}},
    )
    first = understand_chat_turn("RMIT", ChatContext(pending_task=PendingTask.REPORT), groq_api_key="test-only-key")
    assert first.context.report_location == "RMIT" and first.context.pending_report
    second = understand_chat_turn("ngập tới gối", first.context, groq_api_key="test-only-key")
    assert choices == ["openai/gpt-oss-20b", "openai/gpt-oss-20b"]
    assert second.intent is not None and second.intent.report_location == "RMIT"
    assert second.intent.report_flood_status is FloodReportStatus.DEEP


def test_pending_report_allows_an_explicit_route_request() -> None:
    result = understand_chat_turn("Từ RMIT đến SECC", ChatContext(pending_task=PendingTask.REPORT),
                                  force_fallback=True)
    assert result.kind is ChatKind.ROUTE
    assert result.intent is not None
    assert result.context.pending_report is False


def test_pending_report_does_not_choose_between_two_report_places() -> None:
    result = understand_chat_turn("RMIT và SECC ngập tới gối",
                                  ChatContext(pending_task=PendingTask.REPORT), force_fallback=True)
    assert result.kind is ChatKind.REPORT
    assert result.intent is None
    assert result.clarification is not None


def test_pending_report_can_be_dismissed_by_social_turn() -> None:
    result = understand_chat_turn("Cảm ơn", ChatContext(pending_task=PendingTask.REPORT),
                                  force_fallback=True)
    assert result.kind is ChatKind.SOCIAL
    assert result.context.pending_report is False


@pytest.mark.parametrize("query", [
    "RMIT, ngập tới đầu gối",
    "rmit, mưa lớn ngập tới gối",
])
def test_clear_depth_report_uses_same_interpretation_with_model_available(
    monkeypatch: pytest.MonkeyPatch,
    query: str,
) -> None:
    """The model reads clear observations while the app validates the reported facts."""
    phrase = "ngập tới đầu gối" if "đầu gối" in query else "ngập tới gối"
    choices = _model(monkeypatch, {
        "kind": "report", "operation": "new", "confidence": 0.95,
        "report_location": "RMIT", "report_flood_status": "deep",
        "evidence": {"report_location": query.split(",")[0],
                     "report_flood_status": phrase},
    })
    result = understand_chat_turn(query, ChatContext(), groq_api_key="test-only-key")
    assert choices == ["openai/gpt-oss-20b"]
    assert result.kind is ChatKind.REPORT
    assert result.source == "llm"
    assert result.intent is not None
    assert result.intent.report_depth_cm == 40.0


def test_offline_route_with_rain_is_not_weather() -> None:
    """A route phrased with 'qua' and heavy rain still uses the route branch."""
    result = understand_chat_turn(
        "Mình đi từ Cầu Kênh Tẻ qua RMIT, trời đổ mưa như trút",
        ChatContext(), force_fallback=True,
    )
    assert result.kind is ChatKind.ROUTE
    assert result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")


def test_browser_memory_keeps_only_recent_route() -> None:
    """Restore one week-old browser route without chat text or weather."""
    now = datetime(2026, 11, 17, tzinfo=timezone.utc)
    saved = {"origin": "Cầu Kênh Tẻ", "destination": "RMIT", "vehicle_type": "car",
             "saved_at": (now - timedelta(days=6)).timestamp() * 1000,
             "raw_chat": "do not persist"}
    restored = parse_saved_route(saved, now)
    assert restored is not None and restored.vehicle_type is VehicleType.CAR
    assert route_to_store(restored) == {
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT", "vehicle_type": "car",
    }
    saved["saved_at"] = (now - timedelta(days=8)).timestamp() * 1000
    assert parse_saved_route(saved, now) is None


def test_browser_bridge_reads_flat_streamlit_component_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """Streamlit v2 exposes state keys directly on the result mapping."""
    snapshot = {"request_id": 3, "route": None, "available": True}
    monkeypatch.setattr("src.ui.browser_route_memory._component",
                        lambda: lambda **kwargs: {"snapshot": snapshot})
    assert browser_route_memory(3) == snapshot


def test_pending_route_overrides_unsupported_report_classification(monkeypatch: pytest.MonkeyPatch) -> None:
    """A place follow-up without any flood observation must complete the pending route."""
    _model(monkeypatch, {"kind": "report", "operation": "continue", "confidence": 0.9,
                         "report_location": "Cầu Kênh Tẻ",
                         "evidence": {"report_location": "Cầu Kênh Tẻ"}},
           {"kind": "route", "operation": "continue", "confidence": 0.9,
            "origin": "Cầu Kênh Tẻ", "evidence": {"origin": "Cầu Kênh Tẻ"}})
    prior = ChatContext(destination="RMIT", pending_task=PendingTask.ROUTE)
    result = understand_chat_turn("Tôi ở Cầu Kênh Tẻ", prior)
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")


def test_offline_vehicle_correction_and_help_use_context() -> None:
    """Common follow-ups remain useful when Groq has hit a quota."""
    prior = ChatContext(origin="Lotte Mart Q7", destination="RMIT", vehicle_type=VehicleType.CAR)
    changed = understand_chat_turn("Đổi sang xe Vision", prior, force_fallback=True)
    assert changed.intent is not None
    assert changed.intent.origin == "Lotte Mart Q7"
    assert changed.intent.vehicle_type is VehicleType.SCOOTER
    help_turn = understand_chat_turn("Bạn giúp được gì?", changed.context, force_fallback=True)
    assert help_turn.kind is ChatKind.HELP and help_turn.intent is None


def test_weather_model_cannot_steal_explicit_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """A rain phrase inside a clear origin-to-destination request remains a route."""
    _model(monkeypatch, {"kind": "weather", "operation": "new", "confidence": 0.9},
           {"kind": "route", "operation": "new", "confidence": 0.9,
            "origin": "RMIT", "destination": "Crescent Mall",
            "evidence": {"origin": "RMIT", "destination": "Crescent Mall"}})
    result = understand_chat_turn("Mưa như trút, đi từ RMIT tới Crescent Mall", ChatContext())
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("RMIT", "Crescent Mall")


def test_flood_question_is_not_a_user_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """A question about flooding supplies no observation to store."""
    _model(monkeypatch, {"kind": "report", "operation": "new", "confidence": 0.9},
           {"kind": "weather", "operation": "new", "confidence": 0.9,
            "area": "quan 8", "evidence": {"area": "Q8"}})
    result = understand_chat_turn("Hôm nay Q8 có ngập không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area == "quan 8"
    assert result.intent is None


def test_offline_thanks_is_social() -> None:
    """A polite close should not start a new incomplete route."""
    result = understand_chat_turn("Cảm ơn bạn", ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.SOCIAL and result.intent is None


def test_model_corrects_unique_misspelled_places_with_visible_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    """A quoted typo may resolve to one known, locatable place."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.91,
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT",
        "evidence": {"origin": "Cầu Kên Tẻ", "destination": "RMTI"},
    })
    result = understand_chat_turn("Từ Cầu Kên Tẻ đến RMTI", ChatContext())
    assert result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("Cầu Kênh Tẻ", "RMIT")
    assert ("RMTI", "RMIT") in result.corrections


def test_ambiguous_place_typo_asks_instead_of_guessing(monkeypatch: pytest.MonkeyPatch) -> None:
    """A short place shared by a bridge and market cannot start a route."""
    _model(monkeypatch, *([{
        "kind": "route", "operation": "new", "confidence": 0.93,
        "destination": "Cầu Tân Thuận", "evidence": {"destination": "Tan Thuan"},
    }] * 2))
    result = understand_chat_turn("Đi đến Tan Thuan", ChatContext())
    assert result.intent is None
    assert result.clarification


def test_unlocatable_place_asks_instead_of_entering_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Literal evidence still needs a location that the app can resolve."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.93,
        "origin": "RMIT", "destination": "Quán Mây Tím",
        "evidence": {"origin": "RMIT", "destination": "Quán Mây Tím"},
    })
    result = understand_chat_turn("Từ RMIT đến Quán Mây Tím", ChatContext())
    assert result.intent is None
    assert "địa điểm nào" in (result.clarification or "")


def test_route_and_weather_are_both_retained(monkeypatch: pytest.MonkeyPatch) -> None:
    """A second weather question must not displace an explicit route."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.92,
        "origin": "RMIT", "destination": "SECC", "weather_area": "Quận 7",
        "evidence": {"origin": "RMIT", "destination": "SECC", "weather_area": "Quận 7"},
    })
    result = understand_chat_turn(
        "Từ RMIT đến SECC đường nào ít ngập, giờ Quận 7 có mưa không?", ChatContext()
    )
    assert result.intent is not None
    assert result.secondary_weather_area == "quan 7"


def test_weather_question_is_not_manual_rain_for_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking whether it rains does not assert a rain level for routing."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.93,
        "origin": "RMIT", "destination": "SECC", "rain_level": "medium",
        "weather_area": "Quận 7",
        "evidence": {"origin": "RMIT", "destination": "SECC",
                     "rain_level": "mưa", "weather_area": "Quận 7"},
    })
    result = understand_chat_turn("Từ RMIT đến SECC; Quận 7 có mưa không?", ChatContext())
    assert result.intent is not None and result.secondary_weather_area == "quan 7"
    assert result.explicit_rain is None


def test_offline_weather_question_is_not_manual_rain_for_route() -> None:
    """Fallback keeps the area question without claiming user-observed rain."""
    result = understand_chat_turn(
        "Từ RMIT đến SECC; Q7 có mưa không?", ChatContext(), force_fallback=True,
    )
    assert result.intent is not None and result.secondary_weather_area == "quan 7"
    assert result.explicit_rain is None
    assert result.context.rain_level is None


@pytest.mark.parametrize("suffix, expected_rain", [
    ("", None),
    (", đường nào ít ngập khi mưa lớn?", RainLevel.HEAVY),
    ("; hiện có mưa không?", None),
])
def test_offline_new_route_uses_only_current_turn_facts(
    suffix: str, expected_rain: RainLevel | None,
) -> None:
    """A complete new pair replaces the saved endpoints, vehicle and rain."""
    saved = ChatContext("Cầu Kênh Tẻ", "RMIT", VehicleType.CAR, RainLevel.LIGHT)
    result = understand_chat_turn(
        f"Từ SECC đến Bệnh viện FV{suffix}", saved, force_fallback=True,
    )
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("SECC", "Bệnh viện FV")
    assert result.intent.vehicle_type is VehicleType.SCOOTER
    assert result.context.rain_level is result.explicit_rain is expected_rain


def test_offline_rain_provenance_survives_only_updates_to_the_same_route() -> None:
    """Retain an explicit dry observation and keep weather lookups read-only."""
    pending = understand_chat_turn("Đi đến RMIT, trời không mưa", ChatContext(), force_fallback=True)
    assert pending.context.pending and pending.context.rain_level is RainLevel.NONE
    completed = understand_chat_turn("Mình ở Cầu Kênh Tẻ", pending.context, force_fallback=True)
    assert completed.intent is not None and completed.explicit_rain is RainLevel.NONE

    weather = understand_chat_turn("Tuyến này có mưa không?", completed.context, force_fallback=True)
    assert weather.kind is ChatKind.WEATHER and weather.intent is None
    assert weather.context.rain_level is RainLevel.NONE

    revised = understand_chat_turn("Đổi điểm đến sang SECC", weather.context, force_fallback=True)
    assert revised.intent is not None and revised.explicit_rain is RainLevel.NONE
    assert (revised.intent.origin, revised.intent.destination) == ("Cầu Kênh Tẻ", "SECC")


@pytest.mark.parametrize("address, suffix", [
    ("6 Nguyễn Lương Bằng", ""),
    ("6 Nguyễn Lương Bằng", " bằng Vision"),
    ("6 Nguyen Luong Bang", " bang Vision"),
])
@pytest.mark.parametrize("offline", [False, True], ids=["provider-json", "offline-rules"])
def test_route_keeps_bang_in_the_destination_address(
    monkeypatch: pytest.MonkeyPatch, address: str, suffix: str, offline: bool,
) -> None:
    """Keep the complete numbered address when stripping a transport clause."""
    if not offline:
        _model(monkeypatch, {
            "kind": "route", "operation": "new", "confidence": 0.95,
            "origin": "RMIT", "destination": address,
            "vehicle_type": "scooter",
            "evidence": {"origin": "RMIT", "destination": f"{address}{suffix}"},
        })
    result = understand_chat_turn(
        f"Từ RMIT đến {address}{suffix}", ChatContext(), force_fallback=offline,
    )
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert result.intent.origin == "RMIT"
    assert normalize_for_security(result.intent.destination or "") == "6 nguyen luong bang"
    assert result.intent.vehicle_type is VehicleType.SCOOTER


def test_negated_rain_is_not_inferred_as_heavy(monkeypatch: pytest.MonkeyPatch) -> None:
    """Evidence alone cannot turn 'no heavy rain' into heavy rain."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.91,
        "origin": "RMIT", "destination": "SECC", "rain_level": "heavy",
        "evidence": {"origin": "RMIT", "destination": "SECC", "rain_level": "mưa to"},
    })
    result = understand_chat_turn("Từ RMIT đến SECC, không mưa to", ChatContext())
    assert result.intent is not None
    assert result.explicit_rain is not RainLevel.HEAVY


def test_slang_flood_question_cannot_create_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """'Ngập ko?' is a question even if the model labels it as a report."""
    _model(monkeypatch, {
        "kind": "report", "operation": "new", "confidence": 0.97,
        "report_location": "Quận 7", "report_flood_status": "shallow",
        "evidence": {"report_location": "Q7", "report_flood_status": "ngập"},
    }, {"kind": "weather", "operation": "new", "confidence": 0.9,
        "area": "quan 7", "evidence": {"area": "Q7"}})
    result = understand_chat_turn("Q7 ngập ko?", ChatContext())
    assert result.kind is ChatKind.WEATHER
    assert result.intent is None


def test_model_can_understand_misspelled_route_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keyword typos still permit an evidenced origin and destination."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.91,
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT", "rain_level": "none",
        "evidence": {"origin": "Cau Kenh Te", "destination": "RMIT", "rain_level": "khong mua"},
    })
    result = understand_chat_turn("Tu Cau Kenh Te den RMIT, troi khong mua", ChatContext())
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert result.explicit_rain is RainLevel.NONE


def test_offline_route_with_explicit_weather_question_keeps_both() -> None:
    """The limited offline parser can retain a clearly named second area question."""
    result = understand_chat_turn(
        "Từ RMIT đến SECC; Q7 có mưa không?", ChatContext(), force_fallback=True,
    )
    assert result.kind is ChatKind.ROUTE
    assert result.secondary_weather_area == "quan 7"


def test_model_corrects_unique_area_typo(monkeypatch: pytest.MonkeyPatch) -> None:
    """A misspelled district may still select one supported weather reference."""
    _model(monkeypatch, {
        "kind": "weather", "operation": "new", "confidence": 0.9,
        "area": "Quận 7", "evidence": {"area": "Qun 7"},
    })
    result = understand_chat_turn("Qun 7 có mưa không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area == "quan 7"


@pytest.mark.parametrize("query,origin,destination", [
    ("Từ Cầu Kên Tẻ đến RMTI", "Cầu Kênh Tẻ", "RMIT"),
    ("Từ RMIT tới SECC bằng ô tô", "RMIT", "SECC"),
    ("Đi tới RMIT nhưng chưa biết đường", None, "RMIT"),
])
def test_offline_route_trims_chat_words_and_corrects_unique_typos(
    query: str, origin: str | None, destination: str,
) -> None:
    """Fallback retains real endpoints when punctuation or model access fails."""
    result = understand_chat_turn(query, ChatContext(), force_fallback=True)
    assert result.context.origin == origin
    assert result.context.destination == destination


def test_offline_ambiguous_place_asks_and_flood_question_is_not_report() -> None:
    """Fallback must remain conservative around similar places and questions."""
    ambiguous = understand_chat_turn("Đi đến Tan Thuan", ChatContext(), force_fallback=True)
    assert ambiguous.intent is None and ambiguous.clarification
    question = understand_chat_turn("Quận 7 đang ngập hay chỉ mưa vậy?", ChatContext(), force_fallback=True)
    assert question.kind is ChatKind.WEATHER and question.intent is None


def test_model_evidence_can_include_route_preposition(monkeypatch: pytest.MonkeyPatch) -> None:
    """A quoted 'from' marker is not part of the origin's name."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.91,
        "origin": "Chợ Tân Mỹ", "destination": "Cầu Ánh Sao",
        "evidence": {"origin": "Tu Cho Tan My", "destination": "Cau Anh Sao"},
    })
    result = understand_chat_turn("Tu Cho Tan My sang Cau Anh Sao", ChatContext())
    assert result.intent is not None
    assert normalize_for_security(result.intent.origin) == "cho tan my"


def test_model_route_label_cannot_steal_short_weather_question(monkeypatch: pytest.MonkeyPatch) -> None:
    """A district rain question is not an incomplete route."""
    _model(monkeypatch, {"kind": "route", "operation": "new", "confidence": 0.9},
           {"kind": "weather", "operation": "new", "confidence": 0.9,
            "area": "quan 7", "evidence": {"area": "Q7"}})
    result = understand_chat_turn("Q7 co mua ko?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area == "quan 7"


def test_named_wave_overrides_wrong_model_vehicle_category(monkeypatch: pytest.MonkeyPatch) -> None:
    """A literal Wave is a motorbike even if the model returns scooter."""
    _model(monkeypatch, {
        "kind": "route", "operation": "new", "confidence": 0.94,
        "origin": "Lotte Mart Q7", "destination": "RMIT", "vehicle_type": "scooter",
        "evidence": {"origin": "Lotte Mart Q7", "destination": "RMIT", "vehicle_type": "Wave"},
    })
    result = understand_chat_turn("Lotte Mart Q7 tới RMIT, xe Wave qua được chứ?", ChatContext())
    assert result.intent is not None and result.intent.vehicle_type is VehicleType.MOTORBIKE


def test_model_report_label_cannot_steal_flood_or_rain_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A choice question about current conditions supplies no observation."""
    _model(monkeypatch, {"kind": "report", "operation": "new", "confidence": 0.91},
           {"kind": "weather", "operation": "new", "confidence": 0.9,
            "area": "quan 7", "evidence": {"area": "Quận 7"}})
    result = understand_chat_turn("Quận 7 đang ngập hay chỉ mưa vậy?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.intent is None
