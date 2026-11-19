"""Chat presentation keeps verified facts while removing internal labels."""

from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from src.ai.conversation_context import ChatContext, ChatKind, ChatTurnResult, PendingTask
from src.ai.area_status import AREA_REFERENCES, render_area_status
from src.database.open_meteo_rain import RainSnapshot
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch, RouteStatus, VehicleType
from src.ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.ui.liquid_glass_theme import render_chat_history


def test_route_chat_warns_once_and_keeps_full_details() -> None:
    """The short answer must preserve the route tradeoff and detailed original output."""
    intent = ExtractedIntent(origin="Cầu Kênh Tẻ", destination="RMIT", vehicle_type=VehicleType.CAR)
    computation = SimpleNamespace(
        route_status=RouteStatus.REFERENCE_ONLY,
        shortest_path=SimpleNamespace(total_length_m=850.0, average_risk_score=0.8),
        flood_aware_path=SimpleNamespace(total_length_m=3500.0, average_risk_score=0.1),
        distance_overhead_m=2650.0,
    )
    trace = SimpleNamespace(
        intent=intent,
        decision=SimpleNamespace(branch=RouteBranch.WARN),
        computation=computation,
        final_response=SimpleNamespace(natural_language_answer="Chi tiết đầy đủ đã kiểm chứng"),
        rain_context={"source": "user"},
    )
    seen: list[dict[str, object]] = []
    orchestrator = SimpleNamespace(run=lambda **kwargs: seen.append(kwargs) or trace)
    understood = ChatTurnResult(ChatKind.ROUTE, ChatContext(), intent=intent, source="llm",
                                explicit_rain=RainLevel.HEAVY)
    message, result = process_user_chat_turn(
        "Từ Cầu Kênh Tẻ đến RMIT đi ô tô, mưa to", orchestrator,
        override_vehicle=VehicleType.SCOOTER, understanding=understood,
    )
    assert result is trace
    assert seen[0]["known_intent"] is intent
    assert seen[0]["override_vehicle_type"] is None
    assert seen[0]["override_rain_level"] is RainLevel.HEAVY
    assert message.content.count("Chỉ để tham khảo") == 1
    assert "850 m" in message.content and "3500 m" in message.content
    assert message.details == "Chi tiết đầy đủ đã kiểm chứng"
    assert message.route_summary is None


def test_help_prompt_does_not_touch_database_or_pipeline() -> None:
    """Asking how to report is guidance, never a fabricated report."""
    orchestrator = SimpleNamespace(run=lambda **_: pytest.fail("pipeline must not run"))
    understood = ChatTurnResult(ChatKind.HELP, ChatContext(), source="rule_based_fallback")
    message, trace = process_user_chat_turn(
        "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?", orchestrator,
        understanding=understood,
    )
    assert trace is None and message.branch_code == "HELP"
    assert "chỉ ghi báo cáo" in message.content.lower()


def test_ai_failure_does_not_use_static_street_weather_reply() -> None:
    """An unavailable online AI leaves the street question for a retry."""
    unavailable = ChatTurnResult(
        ChatKind.UNSUPPORTED, ChatContext(), source="ai_unavailable",
        clarification="Trợ lý AI tạm chưa phản hồi. Bạn thử lại sau ít phút nhé.",
    )
    orchestrator = SimpleNamespace(
        db_manager=SimpleNamespace(get_connection=lambda: pytest.fail("database should not be read")),
        run=lambda **_: pytest.fail("route pipeline should not run"),
    )
    message, trace = process_user_chat_turn(
        "Thời tiết đường Nguyễn Thị Thập", orchestrator, understanding=unavailable,
    )
    assert trace is None and message.content == unavailable.clarification


def test_chat_html_hides_badge_and_keeps_expandable_details(monkeypatch: pytest.MonkeyPatch) -> None:
    """Internal metadata is not displayed as a bubble label or repeated risk pill."""
    rendered: list[str] = []
    monkeypatch.setattr("src.ui.liquid_glass_theme.st.markdown",
                        lambda body, **kwargs: rendered.append(body))
    render_chat_history([
        ChatMessage(role="assistant", content="Tuyến chỉ để tham khảo.", timestamp="12:00",
                    badge="WARN • Ý định: AI • Trả lời: mẫu cố định",
                    route_summary="Cảnh báo lặp lại", details="Số liệu 850 m"),
    ], show_typing_indicator=False)
    markup = rendered[0]
    assert "Ý định: AI" not in markup and "Mẫu cố định" not in markup
    assert "Cảnh báo lặp lại" not in markup and "AI trực tuyến" not in markup
    assert "<details" in markup and "Số liệu 850 m" in markup


def test_route_details_render_as_sections_and_escape_html(monkeypatch: pytest.MonkeyPatch) -> None:
    """The expanded route should show readable facts, steps and source without raw Markdown."""
    rendered: list[str] = []
    monkeypatch.setattr("src.ui.liquid_glass_theme.st.markdown",
                        lambda body, **kwargs: rendered.append(body))
    render_chat_history([
        ChatMessage(
            role="assistant", content="Tuyến tham khảo.", timestamp="19:11",
            details=(
                "Từ **Lotte Mart Quận 7** đến **RMIT**:\n"
                "- Tuyến ngắn nhất: **1850m**, điểm rủi ro mô hình 42.0/100.\n"
                "Số liệu là ước lượng theo mô hình, không cam kết 100% không ngập.\n"
                "Chỉ dẫn từng chặng:\n"
                "1. ⬆️ Chặng 1: Đi thẳng 1200m.\n"
                "🌧️ Mưa 0.0 mm/giờ. Nguồn: https://open-meteo.com/en/docs\n"
                "💬 Gemini: Chỉ để tham khảo. <script>alert(1)</script>"
            ),
        ),
    ])
    markup = rendered[0]
    assert "<strong>Lotte Mart Quận 7</strong>" in markup
    assert 'class="chat-detail-metric"' in markup
    assert 'class="chat-detail-step"' in markup
    assert 'class="chat-detail-source"' in markup
    assert "**1850m**" not in markup
    assert "<script>" not in markup and "&lt;script&gt;" in markup


def test_chat_html_separates_weather_facts_note_and_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """Weather facts stay readable and user supplied text remains escaped."""
    rendered: list[str] = []
    monkeypatch.setattr("src.ui.liquid_glass_theme.st.markdown",
                        lambda body, **kwargs: rendered.append(body))
    render_chat_history([
        ChatMessage(role="assistant", branch_code="AREA_STATUS", timestamp="17:30",
                    content="Quận 7: không ghi nhận mưa.\n"
                            "Lượng mưa: 0.0 mm/giờ tại Lotte Mart.\n"
                            "Lưu ý: chưa xác nhận ngập mặt đường.\n"
                            "Nguồn: Open-Meteo. <script>alert(1)</script>"),
    ])
    markup = rendered[0]
    assert 'chat-answer-line lead' in markup
    assert 'chat-answer-line note' in markup
    assert 'chat-answer-line source' in markup
    assert "<script>" not in markup and "&lt;script&gt;" in markup


def test_app_chat_submit_does_not_use_form_vehicle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chat integration passes semantic intent without the selected form vehicle."""
    import app

    state = {
        "chat_messages": [], "chat_context": ChatContext(),
        "ai_model_choice": "offline", "chat_memory_request_id": 0,
    }
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state, spinner=lambda _: nullcontext()))
    monkeypatch.setattr(app, "understand_chat_turn", lambda *args, **kwargs: ChatTurnResult(
        ChatKind.HELP, ChatContext(), source="rule_based_fallback"))
    received: list[dict[str, object]] = []

    def fake_chat(**kwargs: object) -> tuple[ChatMessage, None]:
        received.append(kwargs)
        return ChatMessage(role="assistant", content="Hướng dẫn", timestamp="12:00"), None

    monkeypatch.setattr(app, "process_user_chat_turn", fake_chat)
    app._handle_user_chat_submit("Cách báo ngập?", SimpleNamespace(), True)
    assert received[0].get("override_vehicle") is None
    assert "understanding" in received[0]


@pytest.mark.parametrize(("topic", "expected"), [
    ("route", "đi từ đâu đến đâu"),
    ("weather", "kiểm tra mưa ở quận 7 vừa nhắc"),
    ("report", "ngập ở đường hoặc điểm nào"),
])
def test_quick_button_asks_before_using_locations(monkeypatch: pytest.MonkeyPatch,
                                                  topic: str, expected: str) -> None:
    """A quick action must start with an assistant question, not fabricated user input."""
    import app

    state = {"chat_messages": [], "chat_context": ChatContext(
        origin="Cầu Kênh Tẻ", destination="RMIT", area="quan 7")}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))
    app._start_quick_chat(topic)
    assert len(state["chat_messages"]) == 1
    assert state["chat_messages"][0].role == "assistant"
    assert expected in state["chat_messages"][0].content.lower()
    assert "Cầu Kênh Tẻ" not in state["chat_messages"][0].content
    assert state["chat_context"] == ChatContext(
        area="quan 7",
        pending_task={"route": PendingTask.ROUTE, "weather": PendingTask.WEATHER,
                      "report": PendingTask.REPORT}[topic],
    )
    assert state["chat_memory_loaded"] is True
    assert state["chat_quick_topic"] == topic


def test_quick_weather_uses_only_area_user_selected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A district-only follow-up selects that district without an invented user prompt."""
    import app

    state = {"chat_messages": [], "chat_context": ChatContext(pending_task=PendingTask.WEATHER),
             "chat_quick_topic": "weather", "ai_model_choice": "offline"}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state,
                                                    spinner=lambda _: nullcontext()))
    received: list[dict[str, object]] = []

    def fake_chat(**kwargs: object) -> tuple[ChatMessage, None]:
        received.append(kwargs)
        return ChatMessage(role="assistant", content="Đã chọn Quận 8", timestamp="12:00"), None

    monkeypatch.setattr(app, "process_user_chat_turn", fake_chat)
    app._handle_user_chat_submit("Quận 8", SimpleNamespace(), True)
    assert state["chat_messages"][0].content == "Quận 8"
    assert received[0]["understanding"].area == "quan 8"
    assert received[0]["raw_query"] == "Quận 8"
    assert "Quận 7" not in received[0]["raw_query"]
    assert "chat_quick_topic" not in state


def test_quick_weather_does_not_force_offline_when_model_is_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app

    state = {"chat_messages": [], "chat_context": ChatContext(pending_task=PendingTask.WEATHER),
             "chat_quick_topic": "weather", "ai_model_choice": "auto"}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state,
                                                    spinner=lambda _: nullcontext()))
    calls = []
    def fake_understand(query, context, **kwargs):
        calls.append((query, context, kwargs))
        return ChatTurnResult(ChatKind.WEATHER, ChatContext(area="quan 7"),
                              area="quan 7", source="llm")
    monkeypatch.setattr(app, "understand_chat_turn", fake_understand)
    monkeypatch.setattr(app, "process_user_chat_turn", lambda **kwargs: (
        ChatMessage(role="assistant", content="Quận 7", timestamp="12:00"), None))
    app._handle_user_chat_submit("q7", SimpleNamespace(), False)
    assert calls[0][0] == "q7"
    assert calls[0][2]["force_fallback"] is False


def test_hidden_legacy_model_settings_cannot_force_chat_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app

    state = {"chat_messages": [], "chat_context": ChatContext(),
             "ai_model_choice": "offline", "force_offline_mode": True}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state,
                                                    spinner=lambda _: nullcontext()))
    observed = []
    def fake_understand(query, context, **kwargs):
        observed.append(kwargs)
        return ChatTurnResult(ChatKind.HELP, context, source="llm")
    monkeypatch.setattr(app, "understand_chat_turn", fake_understand)
    monkeypatch.setattr(app, "process_user_chat_turn", lambda **kwargs: (
        ChatMessage(role="assistant", content="Đã hiểu", timestamp="12:00"), None))
    app._handle_user_chat_submit("Cách báo ngập?", SimpleNamespace(), False)
    assert observed[0]["model_choice"] == "auto"
    assert observed[0]["force_fallback"] is False


def test_quick_report_keeps_goal_and_location_through_chat_submissions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The button, app session and interpreter must share the same report flow."""
    import app

    state = {"chat_messages": [], "chat_context": ChatContext(),
             "ai_model_choice": "offline", "chat_memory_request_id": 0}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state,
                                                   spinner=lambda _: nullcontext()))
    understood = []

    def fake_chat(**kwargs: object) -> tuple[ChatMessage, None]:
        understood.append(kwargs["understanding"])
        return ChatMessage(role="assistant", content="Đã hiểu", timestamp="12:00"), None

    monkeypatch.setattr(app, "process_user_chat_turn", fake_chat)
    app._start_quick_chat("report")
    app._handle_user_chat_submit("RMIT", SimpleNamespace(), True)
    assert state["chat_context"].report_location == "RMIT"
    app._handle_user_chat_submit("ngập tới gối", SimpleNamespace(), True)
    assert understood[-1].kind is ChatKind.REPORT
    assert understood[-1].intent.report_location == "RMIT"
    assert state["chat_context"].pending_report is False


def test_initial_screen_has_no_computed_demo_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Restoring a browser route must not compute a route on page load."""
    import app

    state: dict[str, object] = {"ai_model_choice": "offline", "force_offline_mode": True}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))
    app._init_session_state()
    assert state["last_trace"] is None
    assert state["origin_input"] == state["dest_input"] == ""
    assert "ai_model_choice" not in state and "force_offline_mode" not in state


def test_compact_weather_uses_one_point_time_and_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """The short weather answer has verified measurements without retrieval chatter."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    zone = ZoneInfo("Asia/Ho_Chi_Minh")
    snapshot = RainSnapshot(
        kind="current", mm_per_hour=1.2, rain_level=RainLevel.LIGHT,
        latitude=10.740447, longitude=106.700887,
        valid_at=datetime(2026, 11, 17, 11, 45, tzinfo=zone),
        fetched_at=datetime(2026, 11, 17, 11, 57, tzinfo=zone),
    )
    service = SimpleNamespace(fetch=lambda *args, **kwargs: snapshot)
    answer, _ = render_area_status(AREA_REFERENCES["quan 7"], offline=False,
                                   rain_service=service, compact=True)
    assert "1.2 mm/giờ" in answer and "11:45" in answer
    assert "Nguồn: Open-Meteo" in answer
    assert "\nLượng mưa:" in answer and "\nLưu ý:" in answer
    assert "chưa xác nhận ngập mặt đường" in answer
    assert "truy xuất" not in answer


def test_compact_weather_offline_is_clear_without_live_claim() -> None:
    """Offline weather must not claim that the current rain is known."""
    answer, _ = render_area_status(AREA_REFERENCES["quan 7"], offline=True, compact=True)
    assert "Chưa có dữ liệu mưa hiện tại" in answer
    assert "Chế độ dự phòng" in answer
    assert "Nguồn: Open-Meteo" not in answer


def test_route_with_weather_question_answers_both_and_discloses_correction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One chat bubble includes route, point weather, and the corrected name."""
    intent = ExtractedIntent(origin="RMIT", destination="SECC")
    trace = SimpleNamespace(
        intent=intent, decision=SimpleNamespace(branch=RouteBranch.WARN),
        computation=SimpleNamespace(
            route_status=RouteStatus.REFERENCE_ONLY,
            shortest_path=SimpleNamespace(total_length_m=850.0, average_risk_score=0.8),
            flood_aware_path=SimpleNamespace(total_length_m=1100.0, average_risk_score=0.4),
            distance_overhead_m=250.0,
        ),
        final_response=SimpleNamespace(natural_language_answer="Chi tiết tuyến"),
        rain_context={"source": "default"},
    )
    orchestrator = SimpleNamespace(run=lambda **_: trace, rain_service=object())
    monkeypatch.setattr("src.ui.chat_assistant.render_area_status", lambda *a, **k: (
        "Quận 7: mưa nhỏ lúc 12:00. Nguồn: Open-Meteo. Chưa xác nhận ngập mặt đường.",
        "AREA_STATUS • Open-Meteo",
    ))
    understood = ChatTurnResult(
        ChatKind.ROUTE, ChatContext(), intent=intent, source="llm",
        secondary_weather_area="quan 7", corrections=(("RMTI", "RMIT"),),
    )
    message, result = process_user_chat_turn(
        "Từ RMTI đến SECC, Quận 7 có mưa không?", orchestrator,
        understanding=understood,
    )
    assert result is trace
    assert "850 m" in message.content and "Nguồn: Open-Meteo" in message.content
    assert "RMTI" in message.content and "RMIT" in message.content
    assert message.content.count("Chỉ để tham khảo") == 1
