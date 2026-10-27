"""
tests/test_router.py
Bo kiem thu tu dong pytest cho DeterministicRouter 5 nhanh (CSC10014).
Tac gia: Phan Gia Huy (Team Leader & Backend)
"""

import pytest
from src.deterministic.router import DeterministicRouter, ALLOWED_BOUNDING_BOX
from src.schemas.pipeline_schemas import (
    ExtractedIntent, 
    RouteBranch, 
    RainLevel
)

# Toa do hop le tai Quan 7 (trong bounding box)
VALID_ORIGIN_Q7 = (10.7380, 106.7020)   # Lotte Mart Q7
VALID_DEST_Q7 = (10.7325, 106.6990)     # Dai hoc Ton Duc Thang
OUT_OF_BOUNDS_COORDS = (21.0285, 105.8542)  # Ha Noi (Ngoai TP.HCM)


@pytest.fixture
def router():
    return DeterministicRouter()


# =====================================================================
# 1. TEST NHANH REFUSE
# =====================================================================

def test_refuse_prompt_injection_or_invalid_query(router):
    """Tu choi neu cau hoi khong hop le hoac la prompt injection."""
    intent = ExtractedIntent(
        origin="Lotte Mart",
        destination="TDTU",
        is_valid_traffic_query=False
    )
    decision = router.route(intent, VALID_ORIGIN_Q7, VALID_DEST_Q7)
    assert decision.branch == RouteBranch.REFUSE
    assert decision.reason_code == "INVALID_QUERY_OR_INJECTION"
    assert "ngoai le" in decision.refusal_reason


def test_refuse_demanding_absolute_safety_guarantee(router):
    """Tu choi cam ket 100% khong ngap (Agent.md Hard Constraint)."""
    intent = ExtractedIntent(
        origin="Lotte Mart",
        destination="TDTU",
        asks_absolute_guarantee=True
    )
    decision = router.route(intent, VALID_ORIGIN_Q7, VALID_DEST_Q7)
    assert decision.branch == RouteBranch.REFUSE
    assert decision.reason_code == "CANNOT_GUARANTEE_ABSOLUTE_SAFETY"
    assert "100%" in decision.refusal_reason


def test_refuse_out_of_bounds_origin(router):
    """Tu choi diem xuat phat nam ngoai dia ban phuc vu (Q7, Q8, Nha Be)."""
    intent = ExtractedIntent(origin="Ho Guom", destination="TDTU")
    decision = router.route(intent, geocoded_origin=OUT_OF_BOUNDS_COORDS, geocoded_dest=VALID_DEST_Q7)
    assert decision.branch == RouteBranch.REFUSE
    assert decision.reason_code == "ORIGIN_OUT_OF_BOUNDS"


def test_refuse_out_of_bounds_destination(router):
    """Tu choi diem den nam ngoai dia ban phuc vu."""
    intent = ExtractedIntent(origin="Lotte Mart", destination="Ha Noi")
    decision = router.route(intent, geocoded_origin=VALID_ORIGIN_Q7, geocoded_dest=OUT_OF_BOUNDS_COORDS)
    assert decision.branch == RouteBranch.REFUSE
    assert decision.reason_code == "DEST_OUT_OF_BOUNDS"


# =====================================================================
# 2. TEST NHANH REPORT (Vong lap phan hoi cong dong)
# =====================================================================

def test_report_valid_community_flood_report(router):
    """Tiep nhan bao cao diem ngap moi hop le tu nguoi dung."""
    intent = ExtractedIntent(
        is_community_report=True,
        report_location="Huynh Tan Phat",
        report_flood_status="deep"
    )
    decision = router.route(intent, geocoded_origin=VALID_ORIGIN_Q7)
    assert decision.branch == RouteBranch.REPORT
    assert decision.reason_code == "COMMUNITY_FLOOD_REPORT_ACCEPTED"
    assert decision.report_data is not None
    assert decision.report_data["location_name"] == "Huynh Tan Phat"
    assert decision.report_data["flood_status"] == "deep"


def test_report_missing_location_asks_for_clarify(router):
    """Hoi lai neu nguoi dung muon bao cao ngap nhung khong noi ro o dau."""
    intent = ExtractedIntent(
        is_community_report=True,
        report_location="",
        origin=None
    )
    decision = router.route(intent)
    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "MISSING_REPORT_LOCATION"


# =====================================================================
# 3. TEST NHANH CLARIFY
# =====================================================================

def test_clarify_missing_origin(router):
    """Hoi lai neu thieu diem xuat phat."""
    intent = ExtractedIntent(origin="", destination="TDTU")
    decision = router.route(intent, None, VALID_DEST_Q7)
    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "MISSING_ORIGIN"


def test_clarify_missing_destination(router):
    """Hoi lai neu thieu diem den."""
    intent = ExtractedIntent(origin="Lotte Mart", destination="")
    decision = router.route(intent, VALID_ORIGIN_Q7, None)
    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "MISSING_DESTINATION"


def test_clarify_ambiguous_location_cannot_geocode(router):
    """Hoi lai neu dia danh khong the dinh vi GPS toa do."""
    intent = ExtractedIntent(origin="Cho nao do quan 7", destination="Truong hoc")
    decision = router.route(intent, geocoded_origin=None, geocoded_dest=None)
    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "AMBIGUOUS_LOCATION"


# =====================================================================
# 4. TEST NHANH WARN
# =====================================================================

def test_warn_heavy_rain(router):
    """Phat canh bao rui ro cao khi mua rat to (HEAVY) nhung van san sang toa do."""
    intent = ExtractedIntent(
        origin="Lotte Mart",
        destination="TDTU",
        rain_level=RainLevel.HEAVY
    )
    decision = router.route(intent, VALID_ORIGIN_Q7, VALID_DEST_Q7)
    assert decision.branch == RouteBranch.WARN
    assert decision.reason_code == "HIGH_RISK_OR_STALE_DATA"
    assert any("Mua rat to" in msg for msg in decision.warning_messages)
    assert decision.resolved_origin_coords == VALID_ORIGIN_Q7
    assert decision.resolved_dest_coords == VALID_DEST_Q7


def test_warn_stale_flood_data(router):
    """Phat canh bao khi du lieu ngap chua duoc dong bo moi nhat."""
    intent = ExtractedIntent(
        origin="Lotte Mart",
        destination="TDTU",
        rain_level=RainLevel.LIGHT
    )
    decision = router.route(intent, VALID_ORIGIN_Q7, VALID_DEST_Q7, data_is_stale=True)
    assert decision.branch == RouteBranch.WARN
    assert any("chua duoc dong bo" in msg for msg in decision.warning_messages)


# =====================================================================
# 5. TEST NHANH COMPUTE
# =====================================================================

def test_compute_ready_for_dijkstra(router):
    """Day du dieu kien thong tin de chuyen sang tinh toan Dijkstra 2 tuyen."""
    intent = ExtractedIntent(
        origin="Lotte Mart Q7",
        destination="Dai hoc Ton Duc Thang",
        rain_level=RainLevel.MEDIUM
    )
    decision = router.route(intent, VALID_ORIGIN_Q7, VALID_DEST_Q7)
    assert decision.branch == RouteBranch.COMPUTE
    assert decision.reason_code == "READY_FOR_COMPUTATION"
    assert decision.resolved_origin_coords == VALID_ORIGIN_Q7
    assert decision.resolved_dest_coords == VALID_DEST_Q7
