"""AI-only contracts for extraction, provider budget, and answer templates."""

import logging
from types import SimpleNamespace

import pytest
import requests

from src.ai import llm_provider
from src.ai.fallback_rules import generate_response_fallback
from src.ai.intent_extractor import GeminiIntentExtractor
from src.ai.response_generator import ResponseGenerator
from src.schemas.pipeline_schemas import (
    ComputationResult, ExtractedIntent, PathSegmentProfile, RainLevel,
    RouteBranch, RoutingDecision, VehicleType,
)


def _provider_intent(monkeypatch, data):
    monkeypatch.setattr(
        "src.ai.intent_extractor.execute_llm_request",
        lambda **kwargs: SimpleNamespace(is_fallback=False, json_data=data),
    )
    return GeminiIntentExtractor(api_key="test-gemini")


def test_ai_route_keeps_only_user_evidence(monkeypatch):
    extractor = _provider_intent(monkeypatch, {
        "origin": "Cầu Kênh Tẻ", "destination": "RMIT",
        "vehicle_type": "scooter", "rain_level": "none",
        "is_community_report": True,
    })
    intent = extractor.extract_intent("Mưa to, đi ô tô từ Cầu Kênh Tẻ đến RMIT có ngập không?")
    assert (intent.origin, intent.destination) == ("Cầu Kênh Tẻ", "RMIT")
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.rain_level == RainLevel.HEAVY
    assert intent.is_community_report is False


def test_ai_report_depth_and_location_need_user_evidence(monkeypatch):
    extractor = _provider_intent(monkeypatch, {
        "is_community_report": True, "report_location": "RMIT",
        "report_depth_cm": 90, "report_flood_status": "deep",
    })
    intent = extractor.extract_intent("Báo ngập: đường Huỳnh Tấn Phát ngập 30cm")
    assert intent.report_location == "Huỳnh Tấn Phát"
    assert intent.report_depth_cm == 30
    assert intent.report_depth_source == "user_numeric"


def test_followup_new_origin_replaces_pending_route():
    extractor = GeminiIntentExtractor(api_key=None)
    pending = ExtractedIntent(destination="RMIT", vehicle_type=VehicleType.CAR)
    intent = extractor.extract_with_pending_route("Từ Cầu Kênh Tẻ", pending, force_fallback=True)
    assert intent.destination is None
    assert intent.origin == "Cầu Kênh Tẻ"


def test_groq_is_auto_default_even_with_gemini_key(monkeypatch):
    calls = []
    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    monkeypatch.setattr(
        "src.ai.intent_extractor.execute_llm_request",
        lambda **kwargs: calls.append(kwargs) or SimpleNamespace(is_fallback=True),
    )
    GeminiIntentExtractor(api_key="test-gemini").extract_intent("Đến RMIT")
    assert calls[0]["model_choice"] == "auto"


@pytest.mark.parametrize("legacy,expected", [
    ("llama-3.3-70b-versatile", "openai/gpt-oss-120b"),
    ("llama-3.1-8b-instant", "openai/gpt-oss-20b"),
])
def test_legacy_groq_choice_uses_current_model(monkeypatch, legacy, expected):
    seen = []
    monkeypatch.setattr(llm_provider, "call_groq_rest", lambda **kwargs: (seen.append(kwargs) or ("ok", 1)))
    result = llm_provider.execute_llm_request("route", model_choice=legacy, groq_api_key="test-groq")
    assert result.model_name == expected
    assert seen[0]["model"] == expected
    assert legacy not in llm_provider.SUPPORTED_MODELS


def test_404_changes_model_once(monkeypatch):
    models = []
    def groq(**kwargs):
        models.append(kwargs["model"])
        if len(models) == 1:
            raise llm_provider.ProviderHTTPError(404)
        return "ok", 1
    monkeypatch.setattr(llm_provider, "call_groq_rest", groq)
    result = llm_provider.execute_llm_request("route", groq_api_key="test-groq")
    assert models == ["qwen/qwen3.8-27b", "openai/gpt-oss-120b"]
    assert result.is_fallback is False


def test_one_attempt_mode_does_not_retry_provider(monkeypatch):
    """Chat can own the two-model budget without nested provider retries."""
    calls = []
    def groq(**kwargs):
        calls.append(kwargs["model"])
        raise llm_provider.ProviderHTTPError(404)
    monkeypatch.setattr(llm_provider, "call_groq_rest", groq)
    result = llm_provider.execute_llm_request(
        "route", groq_api_key="test-groq", max_attempts=1,
    )
    assert calls == ["qwen/qwen3.8-27b"]
    assert result.is_fallback


def test_429_switches_provider_once_and_keeps_errors_private(monkeypatch, caplog):
    key = "gsk_test-secret-do-not-log"
    seen = []
    def groq(**kwargs):
        seen.append("groq")
        raise llm_provider.ProviderHTTPError(429)
    def gemini(**kwargs):
        seen.append("gemini")
        return "ok", 1
    monkeypatch.setattr(llm_provider, "call_groq_rest", groq)
    monkeypatch.setattr(llm_provider, "call_gemini_rest", gemini)
    with caplog.at_level(logging.WARNING):
        result = llm_provider.execute_llm_request(
            "route", groq_api_key=key, gemini_api_key="gemini-test",
        )
    assert seen == ["groq", "gemini"]
    assert result.provider == "Gemini"
    assert key not in caplog.text


def test_429_without_second_key_falls_back(monkeypatch):
    monkeypatch.setattr(llm_provider, "call_groq_rest", lambda **kwargs: (_ for _ in ()).throw(
        llm_provider.ProviderHTTPError(429)))
    result = llm_provider.execute_llm_request("route", groq_api_key="test-groq")
    assert result.is_fallback and result.error == "rate_limited"
    assert result.badge_text == llm_provider.format_badge("offline", 0)


def test_timeout_is_total_budget(monkeypatch):
    now = [0.0]
    calls = []
    monkeypatch.setattr(llm_provider.time, "perf_counter", lambda: now[0])
    def groq(**kwargs):
        calls.append(kwargs["timeout"])
        now[0] += 5.0
        raise TimeoutError("private provider details")
    monkeypatch.setattr(llm_provider, "call_groq_rest", groq)
    result = llm_provider.execute_llm_request("route", timeout=4, groq_api_key="test-groq")
    assert calls == [pytest.approx(2.0)]
    assert result.is_fallback and result.error == "request_timeout"


def test_http_timeout_has_safe_fallback_label(monkeypatch):
    def post(*args, **kwargs):
        raise requests.Timeout("private transport details")
    monkeypatch.setattr(llm_provider._SESSION, "post", post)
    result = llm_provider.execute_llm_request("route", groq_api_key="test-groq")
    assert result.is_fallback and result.error == "request_timeout"


def test_http_status_ignores_untrusted_response_body(monkeypatch):
    key = "gsk_test-secret-do-not-log"
    monkeypatch.setattr(
        llm_provider._SESSION, "post",
        lambda *args, **kwargs: SimpleNamespace(status_code=404, text=key),
    )
    with pytest.raises(llm_provider.ProviderHTTPError) as exc:
        llm_provider.call_groq_rest("route", api_key=key)
    assert exc.value.status_code == 404
    assert key not in str(exc.value)


def test_missing_key_and_offline_do_not_call_provider(monkeypatch):
    monkeypatch.setattr(llm_provider, "call_groq_rest", lambda **kwargs: pytest.fail("called"))
    assert llm_provider.execute_llm_request("route", model_choice="offline").is_fallback
    assert llm_provider.execute_llm_request("route").error == "missing_api_key"


def _route_result(status):
    short = PathSegmentProfile(
        path_type="shortest", node_ids=[1], total_length_m=100,
        average_risk_score=.4, max_sink_depth_m=0,
    )
    safe = PathSegmentProfile(
        path_type="flood_aware", node_ids=[1], total_length_m=120,
        average_risk_score=.2, max_sink_depth_m=0,
        turn_by_turn_steps=["Đi thẳng 50m"],
    )
    return ComputationResult(
        shortest_path=short, flood_aware_path=safe, route_status=status,
        distance_overhead_m=20, distance_overhead_percent=20,
        risk_reduction_percent=50,
    )


@pytest.mark.parametrize("status,label,has_directions", [
    ("meets_threshold", "Tuyến đạt ngưỡng mô hình", True),
    ("reference_only", "Chỉ để tham khảo", False),
])
def test_route_answer_preserves_risk_and_warning(status, label, has_directions):
    answer = generate_response_fallback(
        RoutingDecision(branch=RouteBranch.WARN, reason_code="TEST", warning_messages=["Mưa lớn."]),
        _route_result(status), "RMIT", "Crescent Mall",
    )
    for fact in ("RMIT", "Crescent Mall", "100m", "120m", "40.0/100", "20.0/100",
                 "20m", "20.0%", "50.0%", "không cam kết", "Mưa lớn.", label):
        assert fact in answer
    assert ("Đi thẳng 50m" in answer) is has_directions


def test_clarify_and_report_answers():
    clarify = generate_response_fallback(RoutingDecision(
        branch=RouteBranch.CLARIFY, reason_code="MISSING_ORIGIN",
        clarification_prompt="Bạn xuất phát từ đâu?",
    ))
    report = generate_response_fallback(RoutingDecision(
        branch=RouteBranch.REPORT, reason_code="REPORT", report_data={
            "location_name": "RMIT", "flood_status": "deep", "water_depth_cm": 30,
            "depth_source": "user_numeric", "save_status": "saved",
        },
    ))
    assert "Bạn xuất phát từ đâu?" in clarify
    assert "30 cm" in report and "chưa xác minh" in report and "Đã lưu" in report


def test_narration_disabled_by_default(monkeypatch):
    monkeypatch.delenv("AI_NARRATION_ENABLED", raising=False)
    monkeypatch.setattr("src.ai.response_generator.call_gemini_rest", lambda **kwargs: pytest.fail("called"))
    answer = ResponseGenerator(api_key="test-gemini").generate(
        RoutingDecision(branch=RouteBranch.COMPUTE, reason_code="TEST"),
        _route_result("meets_threshold"),
    )
    assert "Tuyến đạt ngưỡng mô hình" in answer
