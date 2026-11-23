"""Offline tests for area-status intent, weather evidence, and route isolation."""

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import requests

from src.ai.area_status import area_status_reference, render_area_status
from src.ai.conversation_context import ChatContext, ChatKind, ChatTurnResult
from src.database.open_meteo_rain import OpenMeteoRainService, RainSnapshot, WeatherSnapshot
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch
from src.ui.chat_assistant import generate_conversational_reply_with_badge, process_user_chat_turn


class FakeRainService:
    """Return one validated Open-Meteo snapshot without network access."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[float, float]] = []

    def fetch(self, latitude: float, longitude: float) -> RainSnapshot:
        self.calls.append((latitude, longitude))
        if self.fail:
            raise TimeoutError("provider detail must not be shown")
        zone = ZoneInfo("Asia/Ho_Chi_Minh")
        return RainSnapshot(
            kind="current", mm_per_hour=1.2, rain_level=RainLevel.LIGHT,
            latitude=latitude, longitude=longitude,
            valid_at=datetime(2026, 11, 11, 9, 0, tzinfo=zone),
            fetched_at=datetime(2026, 11, 11, 9, 5, tzinfo=zone),
        )


@pytest.mark.parametrize("query,expected", [
    ("Xin chào, hôm nay tình hình thời tiết và ngập ở Quận 7 thế nào?", "Quận 7"),
    ("Q8 bây giờ mưa không?", "Quận 8"),
    ("Tình hình Nhà Bè hôm nay ra sao?", "Nhà Bè"),
    ("Xin chào, từ Lotte Mart Q7 đến RMIT đi đường nào?", None),
    ("Báo ngập đường Phạm Thế Hiển Quận 8", None),
])
def test_area_status_does_not_capture_routes_or_reports(query: str, expected: str | None) -> None:
    """Classify the screenshot prompt while leaving route/report messages untouched."""
    reference = area_status_reference(query)
    assert (reference.area if reference else None) == expected


def test_online_without_llm_key_uses_validated_rain(monkeypatch: pytest.MonkeyPatch) -> None:
    """The weather endpoint needs no Gemini/Groq key; label its point and time."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("src.ai.area_status.execute_llm_request", lambda **_: pytest.fail("LLM called without a key"))
    service = FakeRainService()
    orchestrator = SimpleNamespace(rain_service=service, run=lambda **_: pytest.fail("route pipeline called"))
    message, trace = process_user_chat_turn(
        "Xin chào, hôm nay tình hình thời tiết và ngập ở Quận 7 thế nào?", orchestrator,
    )
    assert trace is None and message.branch_code == "AREA_STATUS"
    assert service.calls == [(10.740447, 106.700887)]
    assert "1.2 mm/giờ" in message.content
    assert "Lotte Mart Quận 7" in message.content
    assert "11/11/2026 09:00" in message.content
    assert "chưa xác minh" in message.content.lower()
    assert "Open-Meteo" in message.badge
    assert "Mẫu cố định" in message.badge
    assert "toàn Quận 7" in message.content


def test_weather_chat_uses_ai_after_live_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    """AI may choose phrasing only after the weather value is fetched."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "test-server-key")
    service = FakeRainService()
    calls: list[str] = []

    def fake_provider(**kwargs):
        assert service.calls == [(10.740447, 106.700887)]
        assert kwargs["timeout"] == 8.0 and kwargs["json_mode"] is True
        calls.append(kwargs["prompt"])
        return SimpleNamespace(
            text='{"focus":"both"}', json_data={"focus": "both"},
            is_fallback=False, provider="Groq",
        )

    monkeypatch.setattr("src.ai.area_status.execute_llm_request", fake_provider)
    orchestrator = SimpleNamespace(rain_service=service, run=lambda **_: pytest.fail("route pipeline called"))
    message, trace = process_user_chat_turn(
        "Hôm nay thời tiết và ngập Quận 7 thế nào?", orchestrator,
    )
    assert trace is None and len(calls) == 1
    assert "Open-Meteo + Groq" in message.badge
    assert "1.2 mm/giờ" in message.content
    assert "09:00" in message.content and "09:05" in message.content
    assert "không thể suy ra ngập đường từ lượng mưa" in message.content


@pytest.mark.parametrize("data", [
    {"focus": "safe_route"}, {"focus": "rain", "depth_cm": 45},
])
def test_weather_ai_rejects_untrusted_output(
    monkeypatch: pytest.MonkeyPatch, data: dict[str, object],
) -> None:
    """Only a single allowed focus can affect the phrasing; facts remain fixed."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "test-server-key")
    monkeypatch.setattr("src.ai.area_status.execute_llm_request", lambda **_: SimpleNamespace(
        text=str(data), json_data=data, is_fallback=False, provider="Groq",
    ))
    reference = area_status_reference("Mưa Quận 7 thế nào?")
    assert reference is not None
    text, badge = render_area_status(
        reference, offline=False, rain_service=FakeRainService(),
        user_query="Mưa Quận 7 thế nào?",
    )
    assert "1.2 mm/giờ" in text and "chưa xác minh" in text
    assert "Mẫu cố định" in badge and "Groq" not in badge


def test_weather_without_area_asks_for_area_not_route() -> None:
    """Weather questions without one of the three areas need an area, not A to B."""
    orchestrator = SimpleNamespace(run=lambda **_: pytest.fail("route pipeline called"))
    message, trace = process_user_chat_turn("Hôm nay thời tiết thế nào?", orchestrator)
    assert trace is None and message.branch_code == "AREA_STATUS"
    assert "Quận 7, Quận 8 hay Nhà Bè" in message.content
    assert "điểm đi" not in message.content


def test_offline_weather_does_not_call_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline mode stops before both the weather source and the AI provider."""
    monkeypatch.setenv("GROQ_API_KEY", "test-server-key")
    monkeypatch.setattr("src.ai.area_status.execute_llm_request", lambda **_: pytest.fail("LLM called offline"))
    service = FakeRainService()
    orchestrator = SimpleNamespace(rain_service=service, run=lambda **_: pytest.fail("route pipeline called"))
    message, trace = process_user_chat_turn("Hôm nay mưa ở Quận 7 không?", orchestrator, force_fallback=True)
    assert trace is None and service.calls == []
    assert "chưa có dữ liệu mưa hiện tại" in message.content
    assert "Offline" in message.badge


@pytest.mark.parametrize("offline,fail", [(True, False), (False, True)])
def test_no_current_weather_never_invents_flood_data(
    monkeypatch: pytest.MonkeyPatch, offline: bool, fail: bool,
) -> None:
    """Offline and provider failure both disclose absence of current evidence."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    service = FakeRainService(fail=fail)
    reference = area_status_reference("Hôm nay Quận 7 ngập không?")
    assert reference is not None
    text, badge = render_area_status(reference, offline=offline, rain_service=service)
    assert "chưa có dữ liệu" in text.lower()
    assert "chưa xác minh" in text.lower()
    assert "provider detail" not in text
    assert len(service.calls) == (0 if offline else 1)
    assert "Mẫu cố định" in badge


def test_route_stays_in_deterministic_pipeline() -> None:
    """A greeting prefix cannot turn a route request into area status."""
    seen = []
    def fake_run(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(
            intent=ExtractedIntent(origin="Lotte Mart Q7", destination="RMIT", extraction_source="rule_based_fallback"),
            decision=SimpleNamespace(branch=RouteBranch.CLARIFY),
            computation=None,
            final_response=SimpleNamespace(natural_language_answer="Cần làm rõ địa điểm"),
        )
    orchestrator = SimpleNamespace(run=fake_run)
    message, trace = process_user_chat_turn(
        "Xin chào, từ Lotte Mart Q7 đến RMIT đi đường nào?", orchestrator, force_fallback=True,
    )
    assert len(seen) == 1 and trace is not None
    assert message.branch_code == "CLARIFY"
    assert "quy tắc" in message.badge


def test_social_badge_names_actual_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """A selected model is not evidence that it answered the message."""
    def fake_provider(**kwargs):
        return SimpleNamespace(
            text='{"reply_id":"greeting"}',
            json_data={"reply_id": "greeting"},
            is_fallback=False, provider="Groq",
        )
    monkeypatch.setattr("src.ui.chat_assistant.execute_llm_request", fake_provider)
    _, badge = generate_conversational_reply_with_badge("xin chào", model_choice="auto")
    assert "Groq chọn mẫu" in badge
    monkeypatch.setattr("src.ui.chat_assistant.execute_llm_request", lambda **kwargs: SimpleNamespace(
        text="", json_data=None, is_fallback=True, provider="Offline",
    ))
    _, badge = generate_conversational_reply_with_badge("xin chào", model_choice="auto")
    assert "Quy tắc" in badge and "Groq" not in badge


def test_online_status_query_fetches_live_rain_when_service_available(monkeypatch: pytest.MonkeyPatch) -> None:
    """Asking 'hôm nay ntn' in online mode fetches live weather instead of static refusal."""
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    for key in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    service = FakeRainService()
    orchestrator = SimpleNamespace(rain_service=service, run=lambda **_: pytest.fail("route pipeline called"))
    message, trace = process_user_chat_turn("hôm nay ntn", orchestrator, force_fallback=False)
    assert trace is None and message.branch_code == "AREA_STATUS"
    assert service.calls == [(10.740447, 106.700887)]
    assert "1.2 mm/giờ" in message.content


def test_weather_question_includes_available_conditions_without_extra_fetch(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    rain_service = FakeRainService()
    calls = []

    def fetch_weather(latitude, longitude):
        calls.append((latitude, longitude))
        return WeatherSnapshot(
            rain=rain_service.fetch(latitude, longitude), temperature_c=30.2,
            feels_like_c=35.1, humidity_percent=78, wind_kmh=12.4,
            weather_code=3,
        )

    rain_service.fetch_weather = fetch_weather
    text, _ = render_area_status(
        area_status_reference("Thời tiết Quận 7 thế nào?"), offline=False,
        rain_service=rain_service, compact=True, user_query="Thời tiết Quận 7 thế nào?",
    )
    assert calls == [(10.740447, 106.700887)]
    assert len(rain_service.calls) == 1
    assert "30.2°C" in text and "cảm giác 35.1°C" in text
    assert "78%" in text and "12.4 km/giờ" in text
    assert "nhiều mây" in text.lower()
    assert "1.2 mm/giờ" in text and "Open-Meteo" in text
    assert "giờ Việt Nam" in text


def test_combined_weather_and_flood_question_covers_both(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    service = FakeRainService()
    service.fetch_weather = lambda lat, lon: WeatherSnapshot(
        rain=service.fetch(lat, lon), temperature_c=30.2,
    )
    text, _ = render_area_status(
        area_status_reference("Thời tiết và ngập Quận 7 thế nào?"), offline=False,
        rain_service=service, compact=True,
        user_query="Thời tiết và ngập Quận 7 thế nào?",
    )
    assert "30.2°C" in text
    assert "chưa có quan trắc ngập mặt đường" in text.lower()


def test_direct_weather_path_also_shows_conditions(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    service = FakeRainService()
    service.fetch_weather = lambda lat, lon: WeatherSnapshot(
        rain=service.fetch(lat, lon), temperature_c=30.2,
    )
    text, _ = render_area_status(
        area_status_reference("Thời tiết Quận 7 thế nào?"), offline=False,
        rain_service=service, compact=False,
        user_query="Thời tiết Quận 7 thế nào?",
    )
    assert "30.2°C" in text


def test_rain_question_does_not_claim_sunshine_from_zero_precipitation(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    rain = FakeRainService().fetch(10.740447, 106.700887)
    rain = rain.model_copy(update={"mm_per_hour": 0, "rain_level": RainLevel.NONE})
    service = SimpleNamespace(fetch_weather=lambda *a: WeatherSnapshot(rain=rain, weather_code=3))
    text, _ = render_area_status(
        area_status_reference("Quận 7 có mưa không?"), offline=False,
        rain_service=service, compact=True, user_query="Quận 7 có mưa không?",
    )
    assert "không ghi nhận mưa" in text.lower()
    assert "☀️" not in text and "trời khô ráo" not in text.lower()
    assert "nhiệt độ" not in text.lower()


def test_flood_question_does_not_infer_road_flooding(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    text, _ = render_area_status(
        area_status_reference("Quận 7 có ngập không?"), offline=False,
        rain_service=FakeRainService(), compact=True,
        user_query="Quận 7 có ngập không?",
    )
    assert "chưa có quan trắc ngập mặt đường" in text.lower()
    assert "1.2 mm/giờ" in text


@pytest.mark.parametrize(("error", "reason"), [
    (requests.Timeout("secret-url"), "hết thời gian chờ"),
    (requests.ConnectionError("secret-url"), "không kết nối được"),
    (ValueError("Weather data is stale"), "dữ liệu quá cũ"),
    (ValueError("secret-value"), "dữ liệu không hợp lệ"),
])
def test_weather_source_error_is_classified_without_leaking_details(monkeypatch, error, reason):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")

    def fail(*args):
        raise error

    service = SimpleNamespace(fetch=fail)
    text, badge = render_area_status(
        area_status_reference("Thời tiết Quận 7 thế nào?"), offline=False,
        rain_service=service, compact=True, user_query="Thời tiết Quận 7 thế nào?",
    )
    assert reason in text
    assert "chưa" in text.lower() and "ngập" in text.lower()
    assert "secret" not in text and "secret" not in badge


def test_normal_weather_chat_does_not_call_second_llm(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr("src.ai.area_status.execute_llm_request",
                        lambda **kwargs: pytest.fail("second LLM call"))
    service = FakeRainService()
    orchestrator = SimpleNamespace(rain_service=service)
    understood = ChatTurnResult(ChatKind.WEATHER, ChatContext(), area="quan 7")
    message, trace = process_user_chat_turn(
        "Quận 7 có mưa không?", orchestrator, understanding=understood,
    )
    assert trace is None and "1.2 mm/giờ" in message.content
    assert len(service.calls) == 1


def test_stale_provider_reply_is_not_retried_with_its_own_clock(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    calls = []

    class StaleResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "current_units": {"precipitation": "mm"},
                "current": {"precipitation": 0, "interval": 900, "time": 1},
            }

    monkeypatch.setattr("src.database.open_meteo_rain.requests.get",
                        lambda *a, **k: calls.append(k) or StaleResponse())
    text, _ = render_area_status(
        area_status_reference("Quận 7 có mưa không?"), offline=False,
        rain_service=OpenMeteoRainService(), compact=True,
        user_query="Quận 7 có mưa không?",
    )
    assert len(calls) == 1
    assert "dữ liệu quá cũ" in text
    assert "0.0 mm/giờ" not in text
