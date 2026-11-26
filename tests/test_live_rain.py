"""Offline contract tests for model rainfall and grounded route narration."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import requests
from pydantic import ValidationError

from src.ai.response_generator import ResponseGenerator
from src.database.open_meteo_rain import OpenMeteoRainService, RainSnapshot
from src.deterministic.rain_mapping import explicit_rain_level, rain_level_for_mm_h
from src.deterministic.router import DeterministicRouter
from src.deterministic.spatial_utils import SpatialService
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import (
    ComputationResult, ExtractedIntent, PathSegmentProfile, RainLevel,
    RouteBranch, RouteStatus, RoutingDecision,
)


NOW = datetime(2026, 11, 11, 4, 30, tzinfo=timezone.utc)


def test_rain_snapshot_rejects_invalid_provenance():
    with pytest.raises(ValidationError):
        RainSnapshot(kind="current", mm_per_hour=-1, rain_level=RainLevel.LIGHT,
                     latitude=200, longitude=106.7, valid_at=NOW, fetched_at=NOW)


@pytest.mark.parametrize(("rate", "expected"), [
    (0, RainLevel.NONE), (0.1, RainLevel.LIGHT), (2.49, RainLevel.LIGHT),
    (2.5, RainLevel.MEDIUM), (7.49, RainLevel.MEDIUM), (7.5, RainLevel.HEAVY),
])
def test_rain_bands(rate, expected):
    assert rain_level_for_mm_h(rate) == expected


def test_configured_band_limits():
    assert rain_level_for_mm_h(3.0, light_limit=4.0, heavy_limit=9.0) == RainLevel.LIGHT


@pytest.mark.parametrize("rate", [-1, float("nan"), float("inf")])
def test_invalid_rain_rate(rate):
    with pytest.raises(ValueError):
        rain_level_for_mm_h(rate)


@pytest.mark.parametrize(("query", "expected"), [
    ("Từ Lotte đến RMIT", None), ("Mưa lớn từ Lotte đến RMIT", RainLevel.HEAVY),
    ("Trời mưa nhỏ", RainLevel.LIGHT), ("Trời không mưa", RainLevel.NONE),
    ("Mưa vừa", RainLevel.MEDIUM), ("Đường ngập nặng", None),
    ("Mưa bão lớn từ Nhà Bè đến Huỳnh Tấn Phát", RainLevel.HEAVY),
    ("Mưa 5mm từ Lotte đến RMIT", None),
])
def test_explicit_weather_words(query, expected):
    assert explicit_rain_level(query) == expected


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def current_payload(rate=1.0, interval=900, valid_at=NOW):
    return {
        "current_units": {"precipitation": "mm", "temperature_2m": "°C",
                          "apparent_temperature": "°C", "relative_humidity_2m": "%",
                          "wind_speed_10m": "km/h", "weather_code": "wmo code"},
        "current": {"precipitation": rate, "interval": interval,
                    "time": int(valid_at.timestamp()), "temperature_2m": 30.2,
                    "apparent_temperature": 35.1, "relative_humidity_2m": 78,
                    "wind_speed_10m": 12.4, "weather_code": 3},
        "hourly_units": {"precipitation": "mm"},
        "hourly": {"time": [], "precipitation": []},
    }


def test_current_weather_converts_interval_and_caches(monkeypatch):
    calls = []
    tick = [1000.0]
    monkeypatch.setattr("src.database.open_meteo_rain.time.monotonic", lambda: tick[0])

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse(current_payload())

    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", fake_get)
    service = OpenMeteoRainService()
    first = service.fetch(10.73, 106.71, now=NOW)
    second = service.fetch(10.73, 106.71, now=NOW + timedelta(minutes=2))
    assert first is second
    assert first.mm_per_hour == 4.0
    assert first.rain_level == RainLevel.MEDIUM
    assert first.source_url.startswith("https://open-meteo.com/")
    assert calls[0][2] == 3.0
    assert "precipitation" in calls[0][1]["current"]
    assert "rain" not in calls[0][1]["current"].split(",")
    assert len(calls) == 1
    tick[0] += 901.0
    service.fetch(10.73, 106.71, now=NOW + timedelta(minutes=16))
    assert len(calls) == 2


def test_future_departure_uses_hourly_forecast(monkeypatch):
    slot = datetime(2026, 11, 11, 6, 0, tzinfo=timezone.utc)
    payload = current_payload()
    payload["hourly"] = {"time": [int(slot.timestamp())], "precipitation": [8.0]}
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", lambda *a, **k: FakeResponse(payload))
    snap = OpenMeteoRainService().fetch(10.73, 106.71, departure_time="12:40", now=NOW)
    assert snap.kind == "forecast"
    assert snap.rain_level == RainLevel.HEAVY
    assert snap.valid_at == slot


def test_departure_uses_next_local_day_and_rejects_bad_time():
    target = OpenMeteoRainService._target("10:00", NOW)
    assert target.date().isoformat() == "2026-11-12"
    with pytest.raises(ValueError):
        OpenMeteoRainService._target("tomorrow evening", NOW)


@pytest.mark.parametrize("payload", [
    current_payload(valid_at=NOW - timedelta(hours=2)),
    current_payload(interval=0),
    current_payload(rate=-1),
    current_payload(rate=None),
    current_payload(rate=True),
    {"error": True},
])
def test_stale_or_invalid_provider_data_is_rejected(monkeypatch, payload):
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", lambda *a, **k: FakeResponse(payload))
    with pytest.raises((ValueError, KeyError)):
        OpenMeteoRainService().fetch(10.73, 106.71, now=NOW)


def test_provider_timeout_is_bounded(monkeypatch):
    def timeout(*args, **kwargs):
        assert kwargs["timeout"] == 3.0
        raise requests.Timeout()

    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", timeout)
    with pytest.raises(requests.Timeout):
        OpenMeteoRainService().fetch(10.73, 106.71, now=NOW)


def computation():
    shortest = PathSegmentProfile(path_type="shortest", node_ids=[1, 2], total_length_m=100,
                                  average_risk_score=0.4, max_sink_depth_m=0.1)
    safe = PathSegmentProfile(path_type="flood_aware", node_ids=[1, 3, 2], total_length_m=120,
                              average_risk_score=0.2, max_sink_depth_m=0.05)
    return ComputationResult(route_status=RouteStatus.MEETS_THRESHOLD, shortest_path=shortest,
                             flood_aware_path=safe, distance_overhead_m=20,
                             distance_overhead_percent=20, risk_reduction_percent=50)


def test_pipeline_uses_external_rain_and_manual_wins(monkeypatch):
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    monkeypatch.setattr(SpatialService, "geocode", classmethod(lambda cls, name: (10.7, 106.7) if name else None))
    calls = []
    snapshot = RainSnapshot(kind="current", mm_per_hour=8, rain_level=RainLevel.HEAVY,
                            latitude=10.7, longitude=106.7, valid_at=NOW, fetched_at=NOW)
    service = SimpleNamespace(fetch=lambda *a, **k: calls.append((a, k)) or snapshot)
    pathfinder = SimpleNamespace(compute_routes=lambda **kw: calls.append(kw) or computation())
    app = FloodPipelineOrchestrator.__new__(FloodPipelineOrchestrator)
    app.intent_extractor = SimpleNamespace(extract=lambda *a, **k: ExtractedIntent(origin="A", destination="B"))
    app.router = DeterministicRouter()
    app.pathfinder = pathfinder
    app.response_generator = ResponseGenerator(api_key=None)
    app.rain_service = service
    trace = app.run("Từ A đến B", out_map_path=None)
    assert trace.intent.rain_level == RainLevel.HEAVY
    assert trace.computation.data_provenance_summary["rain"]["source"] == "Open-Meteo"
    assert any(isinstance(item, dict) and item["rain_level"] == RainLevel.HEAVY for item in calls)
    count = len([item for item in calls if isinstance(item, tuple)])
    manual = app.run("Từ A đến B", override_rain_level=RainLevel.LIGHT, out_map_path=None)
    assert manual.intent.rain_level == RainLevel.LIGHT
    assert manual.rain_context["source"] == "user"
    assert len([item for item in calls if isinstance(item, tuple)]) == count
    spoken = app.run("Mưa lớn từ A đến B", out_map_path=None)
    assert spoken.intent.rain_level == RainLevel.HEAVY
    assert spoken.rain_context["source"] == "user"
    assert len([item for item in calls if isinstance(item, tuple)]) == count
    spoken_over_select = app.run("Mưa lớn từ A đến B", override_rain_level=RainLevel.NONE, out_map_path=None)
    assert spoken_over_select.intent.rain_level == RainLevel.HEAVY
    assert spoken_over_select.rain_context["label"] == "Mức mưa do người dùng mô tả"
    app.rain_service = SimpleNamespace(fetch=lambda *a, **k: (_ for _ in ()).throw(requests.Timeout()))
    outage = app.run("Từ A đến B", out_map_path=None)
    assert outage.intent.rain_level == RainLevel.MEDIUM
    assert outage.rain_context["source"] == "default"
    assert "Không lấy được" in outage.final_response.natural_language_answer
    offline = app.run("Từ A đến B", force_fallback=True, out_map_path=None)
    assert offline.rain_context["source"] == "default"
    offline_choice = app.run("Từ A đến B", model_choice="offline", out_map_path=None)
    assert offline_choice.rain_context["source"] == "default"


def test_gemini_sentence_is_checked_and_falls_back(monkeypatch):
    monkeypatch.setenv("AI_NARRATION_ENABLED", "1")
    generator = ResponseGenerator(api_key="fake")
    decision = RoutingDecision(branch=RouteBranch.COMPUTE, reason_code="TEST")
    monkeypatch.setattr("src.ai.response_generator.call_gemini_rest",
                        lambda **kw: ('{"sentence":"Rủi ro ước lượng có thể giảm trên tuyến gợi ý."}', 1.0))
    valid = generator.generate(decision, computation())
    assert "💬 Gemini:" in valid
    for bad in (
        "Tuyến này chắc chắn không ngập 100%.",
        "Rủi ro ước lượng tại RMIT thấp hơn.",
        "Rủi ro ước lượng giảm 80%.",
    ):
        monkeypatch.setattr("src.ai.response_generator.call_gemini_rest",
                            lambda **kw: (json.dumps({"sentence": bad}), 1.0))
        rejected = generator.generate(decision, computation())
        assert "💬 Gemini:" not in rejected
        assert "100m" in rejected


def test_provider_timestamp_cannot_validate_itself(monkeypatch):
    """A stale provider clock cannot make old observations appear current."""
    real_server_time = datetime(2025, 5, 15, 10, 0, tzinfo=timezone.utc)
    slot_1730 = datetime(2025, 5, 15, 10, 30, tzinfo=timezone.utc)  # 17:30 Asia/Ho_Chi_Minh
    payload = current_payload(rate=0.0, interval=900, valid_at=real_server_time)
    payload["hourly"] = {"time": [int(slot_1730.timestamp())], "precipitation": [3.2]}

    calls = []

    def fake_get(url, params, timeout):
        calls.append(params)
        return FakeResponse(payload)

    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", fake_get)
    service = OpenMeteoRainService()

    with pytest.raises(ValueError, match="Weather data is stale"):
        service.fetch(10.74, 106.70)
    assert len(calls) == 1

    stale_payload = current_payload(valid_at=NOW - timedelta(hours=2))
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get", lambda *a, **k: FakeResponse(stale_payload))
    with pytest.raises(ValueError, match="Weather data is stale"):
        OpenMeteoRainService().fetch(10.74, 106.70, now=NOW)


def test_weather_snapshot_uses_same_request_as_rain(monkeypatch):
    calls = []
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get",
                        lambda *a, **k: calls.append(k) or FakeResponse(current_payload()))
    service = OpenMeteoRainService()
    weather = service.fetch_weather(10.73, 106.71, now=NOW)
    rain = service.fetch(10.73, 106.71, now=NOW)
    assert len(calls) == 1
    assert weather.rain is rain
    assert weather.temperature_c == 30.2
    assert weather.feels_like_c == 35.1
    assert weather.humidity_percent == 78
    assert weather.wind_kmh == 12.4
    assert weather.weather_code == 3


def test_weather_snapshot_omits_invalid_optional_metrics(monkeypatch):
    payload = current_payload()
    payload["current"]["temperature_2m"] = True
    payload["current"]["relative_humidity_2m"] = 150
    payload["current"]["wind_speed_10m"] = None
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get",
                        lambda *a, **k: FakeResponse(payload))
    weather = OpenMeteoRainService().fetch_weather(10.73, 106.71, now=NOW)
    assert weather.rain.mm_per_hour == 4.0
    assert weather.temperature_c is None
    assert weather.humidity_percent is None
    assert weather.wind_kmh is None


def test_showers_are_included_in_precipitation_used_for_routing(monkeypatch):
    payload = current_payload(rate=1.0)
    payload["current"].update({"rain": 0.0, "showers": 1.0})
    monkeypatch.setattr("src.database.open_meteo_rain.requests.get",
                        lambda *a, **k: FakeResponse(payload))
    snapshot = OpenMeteoRainService().fetch(10.73, 106.71, now=NOW)
    assert snapshot.mm_per_hour == 4.0
    assert snapshot.rain_level == RainLevel.MEDIUM


def test_target_accepts_full_datetime_and_uses_current_near_now():
    # NOW trong test_live_rain la 2026-11-11 04:30Z = 11:30+07:00
    assert OpenMeteoRainService._target("2026-11-11 11:38", NOW) is None
    assert OpenMeteoRainService._target("2026-11-11 11:20:00", NOW) is None
    assert OpenMeteoRainService._target("bây giờ", NOW) is None

    fut = OpenMeteoRainService._target("2026-11-11 18:24", NOW)
    assert fut is not None and fut.hour == 18 and fut.minute == 24
    fut_iso = OpenMeteoRainService._target("2026-11-11T15:00:00", NOW)
    assert fut_iso is not None and fut_iso.hour == 15


