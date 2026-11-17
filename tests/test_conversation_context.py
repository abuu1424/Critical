"""Natural chat context must use user evidence and keep route state separate from UI defaults."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from src.ai.conversation_context import ChatContext, ChatKind, understand_chat_turn
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store


def _model(monkeypatch: pytest.MonkeyPatch, *responses: dict[str, object]) -> list[str]:
    """Return controlled model JSON while recording which model was chosen."""
    choices: list[str] = []
    replies = iter(responses)

    def fake_provider(**kwargs: object) -> SimpleNamespace:
        choices.append(str(kwargs["model_choice"]))
        return SimpleNamespace(is_fallback=False, json_data=next(replies))

    monkeypatch.setenv("GROQ_API_KEY", "test-only-key")
    monkeypatch.setattr("src.ai.conversation_context.execute_llm_request", fake_provider)
    return choices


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
                         "evidence": {"report_location": "Cầu Kênh Tẻ"}})
    prior = ChatContext(destination="RMIT", pending=True)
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
    _model(monkeypatch, {"kind": "weather", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("Mưa như trút, đi từ RMIT tới Crescent Mall", ChatContext())
    assert result.kind is ChatKind.ROUTE and result.intent is not None
    assert (result.intent.origin, result.intent.destination) == ("RMIT", "Crescent Mall")


def test_flood_question_is_not_a_user_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """A question about flooding supplies no observation to store."""
    _model(monkeypatch, {"kind": "report", "operation": "new", "confidence": 0.9})
    result = understand_chat_turn("Hôm nay Q8 có ngập không?", ChatContext())
    assert result.kind is ChatKind.WEATHER and result.area == "quan 8"
    assert result.intent is None


def test_offline_thanks_is_social() -> None:
    """A polite close should not start a new incomplete route."""
    result = understand_chat_turn("Cảm ơn bạn", ChatContext(), force_fallback=True)
    assert result.kind is ChatKind.SOCIAL and result.intent is None
