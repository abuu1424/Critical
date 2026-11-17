"""Real user text must determine AI route locations and follow-up context."""

from types import SimpleNamespace

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.intent_extractor import GeminiIntentExtractor
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, VehicleType


def test_ai_extracts_user_places_and_vehicle(monkeypatch):
    calls = []

    def provider(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            is_fallback=False,
            json_data={"origin": "Cau Kenh Te", "destination": "RMIT", "vehicle_type": "car"},
        )

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Từ Cầu Kênh Tẻ đến RMIT đi ô tô")

    assert len(calls) == 1
    assert intent.origin == "Cau Kenh Te"
    assert intent.destination == "RMIT"
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.extraction_source == "llm"


def test_ai_invented_places_are_replaced_only_by_places_in_user_text(monkeypatch):
    def provider(**kwargs):
        return SimpleNamespace(
            is_fallback=False,
            json_data={"origin": "Cầu Kênh Tẻ", "destination": "ĐH Tôn Đức Thắng"},
        )

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Từ RMIT đến Lotte Mart Q7")

    assert intent.origin == "RMIT"
    assert intent.destination == "Lotte Mart Q7"
    assert intent.extraction_source == "rule_based_fallback"


def test_missing_origin_stays_missing_even_if_ai_invents_one(monkeypatch):
    def provider(**kwargs):
        return SimpleNamespace(
            is_fallback=False,
            json_data={"origin": "Lotte Mart Q7", "destination": "RMIT"},
        )

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Đến RMIT")

    assert intent.origin is None
    assert intent.destination == "RMIT"


def test_ai_cannot_add_weather_vehicle_tide_or_departure_time(monkeypatch):
    def provider(**kwargs):
        return SimpleNamespace(
            is_fallback=False,
            json_data={
                "origin": "RMIT", "destination": "Lotte Mart Q7",
                "vehicle_type": "car", "rain_level": "heavy",
                "tide_level": 1.75, "departure_time": "18:00",
            },
        )

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Từ RMIT đến Lotte Mart Q7")

    assert intent.vehicle_type == VehicleType.SCOOTER
    assert intent.rain_level == RainLevel.MEDIUM
    assert intent.tide_level is None
    assert intent.departure_time is None


def test_fallback_does_not_treat_vehicle_phrase_as_origin():
    intent = StaticFallbackExtractor.extract("Tôi đi ô tô đến RMIT")

    assert intent.origin is None
    assert intent.destination == "RMIT"
    assert intent.vehicle_type == VehicleType.CAR


def test_fallback_excludes_vehicle_phrase_from_destination():
    intent = StaticFallbackExtractor.extract("Từ Cầu Kênh Tẻ đến RMIT đi ô tô, mưa to")

    assert intent.origin == "Cầu Kênh Tẻ"
    assert intent.destination == "RMIT"
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.rain_level == RainLevel.HEAVY


def test_no_key_extracts_only_real_user_places():
    intent = GeminiIntentExtractor(api_key=None).extract("Tôi đi ô tô đến RMIT", force_fallback=True)

    assert intent.origin is None
    assert intent.destination == "RMIT"
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.extraction_source == "rule_based_fallback"


def test_no_key_never_calls_model(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(
        "src.ai.intent_extractor.execute_llm_request",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("model was called")),
    )

    intent = GeminiIntentExtractor(api_key=None).extract("Từ RMIT đến Lotte Mart Q7")

    assert (intent.origin, intent.destination) == ("RMIT", "Lotte Mart Q7")
    assert intent.extraction_source == "rule_based_fallback"


def test_followup_fills_missing_origin_and_keeps_previous_vehicle():
    extractor = GeminiIntentExtractor(api_key=None)
    pending = ExtractedIntent(
        destination="RMIT", vehicle_type=VehicleType.CAR,
        rain_level=RainLevel.HEAVY, extraction_source="rule_based_fallback",
    )

    intent = extractor.extract_with_pending_route("Lotte Mart Q7", pending, force_fallback=True)

    assert intent.origin == "Lotte Mart Q7"
    assert intent.destination == "RMIT"
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.rain_level == RainLevel.HEAVY
    assert intent.extraction_source == "rule_based_fallback"


def test_followup_fills_missing_destination_and_new_request_replaces_context():
    extractor = GeminiIntentExtractor(api_key=None)
    pending = ExtractedIntent(origin="Lotte Mart Q7")

    completed = extractor.extract_with_pending_route("RMIT", pending, force_fallback=True)
    replaced = extractor.extract_with_pending_route(
        "Từ Cầu Kênh Tẻ đến Crescent Mall", pending, force_fallback=True,
    )

    assert (completed.origin, completed.destination) == ("Lotte Mart Q7", "RMIT")
    assert (replaced.origin, replaced.destination) == ("Cầu Kênh Tẻ", "Crescent Mall")


def test_new_one_sided_request_does_not_complete_unrelated_pending_route():
    extractor = GeminiIntentExtractor(api_key=None)
    pending = ExtractedIntent(destination="RMIT")

    intent = extractor.extract_with_pending_route("Đến Crescent Mall", pending, force_fallback=True)

    assert intent.origin is None
    assert intent.destination == "Crescent Mall"


def test_provider_error_uses_static_places(monkeypatch):
    def provider(**kwargs):
        raise TimeoutError("provider timed out")

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Từ RMIT đến Lotte Mart Q7")

    assert (intent.origin, intent.destination) == ("RMIT", "Lotte Mart Q7")
    assert intent.extraction_source == "rule_based_fallback"


def test_ai_abbreviation_expansion_keeps_valid_llm_places(monkeypatch):
    def provider(**kwargs):
        return SimpleNamespace(
            is_fallback=False,
            json_data={"origin": "Đại học Tôn Đức Thắng", "destination": "Bệnh viện FV"},
        )

    monkeypatch.setattr("src.ai.intent_extractor.execute_llm_request", provider)
    intent = GeminiIntentExtractor(api_key="fake").extract_intent("Từ ĐH TĐT đến BV FV")

    assert intent.origin == "Đại học Tôn Đức Thắng"
    assert intent.destination == "Bệnh viện FV"
    assert intent.extraction_source == "llm"
