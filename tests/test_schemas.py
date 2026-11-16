"""
tests/test_schemas.py
Bo kiem thu tu dong pytest cho Pydantic v2 Schemas cua Pipeline 7 buoc.
Tac gia: Phan Dinh Quoc (AI, Schemas & QA)
"""

import pytest
from pydantic import ValidationError
from src.schemas.pipeline_schemas import (
    RainLevel,
    VehicleType,
    RouteBranch,
    UserRequest,
    ExtractedIntent,
)


# =====================================================================
# 1. KIEM TRA CAC ENUM VA SAFE CLEARANCE CUA PHUONG TIEN
# =====================================================================

def test_rain_level_enum_values():
    """Kiem tra cac gia tri hop le cua muc do mua."""
    assert RainLevel.NONE.value == "none"
    assert RainLevel.LIGHT.value == "light"
    assert RainLevel.MEDIUM.value == "medium"
    assert RainLevel.HEAVY.value == "heavy"


def test_vehicle_type_safe_clearance():
    """Kiem tra nguong ngap an toan cua tung loai xe theo de cuong do an."""
    assert VehicleType.SCOOTER.safe_clearance_m == 0.15
    assert VehicleType.MOTORBIKE.safe_clearance_m == 0.25
    assert VehicleType.CAR.safe_clearance_m == 0.45


def test_route_branch_enum_five_branches():
    """Kiem tra du 5 nhanh re deterministic bat buoc cua he thong."""
    branches = {b.value for b in RouteBranch}
    assert branches == {"compute", "clarify", "warn", "refuse", "report"}


# =====================================================================
# 2. KIEM TRA USER REQUEST VALIDATION
# =====================================================================

def test_user_request_valid():
    """Dau vao hop le tu nguoi dung."""
    req = UserRequest(raw_query="Tu Lotte Mart qua RMIT co ngap khong?")
    assert req.raw_query == "Tu Lotte Mart qua RMIT co ngap khong?"
    assert req.session_id is None


def test_user_request_too_short():
    """Kiem tra bat loi khi cau hoi qua ngan duoi 2 ky tu."""
    with pytest.raises(ValidationError):
        UserRequest(raw_query="a")


# =====================================================================
# 3. KIEM TRA EXTRACTED INTENT
# =====================================================================

def test_extracted_intent_defaults():
    """Kiem tra gia tri mac dinh hop ly cua ExtractedIntent."""
    intent = ExtractedIntent()
    assert intent.origin is None
    assert intent.destination is None
    assert intent.rain_level == RainLevel.MEDIUM
    assert intent.vehicle_type == VehicleType.SCOOTER
    assert intent.asks_absolute_guarantee is False
    assert intent.is_valid_traffic_query is True
    assert intent.extraction_source == "llm"


def test_extracted_intent_custom_values():
    """Kiem tra gan gia tri tuy chinh day du."""
    intent = ExtractedIntent(
        origin="Lotte Mart Q7",
        destination="Dai hoc Ton Duc Thang",
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.CAR,
        asks_absolute_guarantee=True,
        extraction_source="rule_based_fallback"
    )
    assert intent.origin == "Lotte Mart Q7"
    assert intent.destination == "Dai hoc Ton Duc Thang"
    assert intent.rain_level == RainLevel.HEAVY
    assert intent.vehicle_type == VehicleType.CAR
    assert intent.vehicle_type.safe_clearance_m == 0.45
    assert intent.asks_absolute_guarantee is True
    assert intent.extraction_source == "rule_based_fallback"


def test_routing_status_enum_values():
    """Kiem tra cac trang thai toi uu hoa Pareto theo Slide 33."""
    from src.schemas.pipeline_schemas import RoutingStatus
    assert RoutingStatus.OPTIMAL_WITHIN_BOUND.value == "OPTIMAL_WITHIN_BOUND"
    assert RoutingStatus.CALIBRATED_WITHIN_BOUND.value == "CALIBRATED_WITHIN_BOUND"
    assert RoutingStatus.SAFETY_PRIORITIZED_OVER_BOUND.value == "SAFETY_PRIORITIZED_OVER_BOUND"
    assert RoutingStatus.RELAXED_FALLBACK.value == "RELAXED_FALLBACK"

