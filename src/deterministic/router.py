"""
src/deterministic/router.py
Bo dieu phoi re nhanh 100% Deterministic (R5 + Cai tien 6).
Phan loai cau hoi thanh 5 nhanh bat buoc:
1. REFUSE  : Ngoai khu vuc ho tro, prompt injection, doi cam ket 100%.
2. REPORT  : Vong lap phan hoi cong dong (Crowdsourcing) bao cao diem ngap moi.
3. CLARIFY : Thieu diem di, diem den hoac khong the dinh vi dia danh.
4. WARN    : Mua rat to (HEAVY) hoac du lieu ngap cu / chua cap nhat.
5. COMPUTE : Day du thong tin hop le de thuc hien Dijkstra 2 tuyen.

Tuyet doi khong goi LLM tai day (Agent.md Hard Constraint).
"""

from typing import Tuple, Optional, Dict, Any
from src.schemas.pipeline_schemas import (
    ExtractedIntent, 
    RoutingDecision, 
    RouteBranch, 
    RainLevel
)

# Pham vi dia ly thu nghiem: Quan 7, Quan 8, Nha Be (TP.HCM)
ALLOWED_BOUNDING_BOX = {
    "min_lat": 10.6500,
    "max_lat": 10.7600,
    "min_lon": 106.6600,
    "max_lon": 106.7700
}


class DeterministicRouter:
    """
    Kiem tra logic deterministic, khong dung LLM de re nhanh.
    Phu trach boi: Phan Gia Huy (Team Leader & Backend)
    """

    def __init__(self, bounding_box: dict = ALLOWED_BOUNDING_BOX):
        self.bbox = bounding_box

    def _is_within_bounds(self, coords: Optional[Tuple[float, float]]) -> bool:
        """Kiem tra toa do (lat, lon) co nam trong khu vuc ho tro khong."""
        if not coords:
            return False
        lat, lon = coords
        return (self.bbox["min_lat"] <= lat <= self.bbox["max_lat"] and
                self.bbox["min_lon"] <= lon <= self.bbox["max_lon"])

    def route(
        self, 
        intent: ExtractedIntent, 
        geocoded_origin: Optional[Tuple[float, float]] = None,
        geocoded_dest: Optional[Tuple[float, float]] = None,
        data_is_stale: bool = False
    ) -> RoutingDecision:
        """
        Quyet dinh re 1 trong 5 nhanh theo luat tat dinh R5.
        """
        
        # =====================================================================
        # 1. NHANH REFUSE (Tu choi yeu cau khong hop le / vi pham nguyen tac an toan)
        # =====================================================================
        if not intent.is_valid_traffic_query:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="INVALID_QUERY_OR_INJECTION",
                refusal_reason="He thong chi ho tro tim duong tranh ngap tai TP.HCM. Vui long khong gui noi dung ngoai le."
            )

        if intent.asks_absolute_guarantee:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="CANNOT_GUARANTEE_ABSOLUTE_SAFETY",
                refusal_reason="He thong tu choi cam ket 100% khong ngap tuyet doi. Muc do ngap con phu thuoc luong mua thuc te va he thong thoat nuoc tai thoi diem di chuyen."
            )

        # Kiem tra pham vi toa do ngoai bounds
        if geocoded_origin and not self._is_within_bounds(geocoded_origin):
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="ORIGIN_OUT_OF_BOUNDS",
                refusal_reason=f"Diem xuat phat '{intent.origin}' nam ngoai khu vuc ho tro (Quan 7, Quan 8, Nha Be)."
            )

        if geocoded_dest and not self._is_within_bounds(geocoded_dest):
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="DEST_OUT_OF_BOUNDS",
                refusal_reason=f"Diem den '{intent.destination}' nam ngoai khu vuc ho tro (Quan 7, Quan 8, Nha Be)."
            )

        # =====================================================================
        # 2. NHANH REPORT (Vong lap phan hoi cong dong - Cai tien so 6 cua GV)
        # =====================================================================
        if intent.is_community_report:
            report_loc = intent.report_location or intent.origin
            if not report_loc or not report_loc.strip():
                return RoutingDecision(
                    branch=RouteBranch.CLARIFY,
                    reason_code="MISSING_REPORT_LOCATION",
                    clarification_prompt="Cam on ban muon chia se tinh trang ngap. Ban co the cho biet cu the doan duong hoac khu vuc nao dang ngap khong?"
                )
            
            status = intent.report_flood_status or "shallow"
            return RoutingDecision(
                branch=RouteBranch.REPORT,
                reason_code="COMMUNITY_FLOOD_REPORT_ACCEPTED",
                report_ack_message="Cam on ban da chia se tinh trang ngap! Thong tin da duoc ghi nhan de ho tro cap nhat ban do cho cong dong.",
                report_data={
                    "location_name": report_loc,
                    "flood_status": status,
                    "coords": geocoded_origin
                }
            )

        # =====================================================================
        # 3. NHANH CLARIFY (Hoi lai khi thieu thong tin de tim duong)
        # =====================================================================
        if not intent.origin or not intent.origin.strip():
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="MISSING_ORIGIN",
                clarification_prompt="Ban muon xuat phat tu dia diem nao tai khu vuc Quan 7, Quan 8 hoac Nha Be?"
            )

        if not intent.destination or not intent.destination.strip():
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="MISSING_DESTINATION",
                clarification_prompt=f"Ban muon di chuyen tu '{intent.origin}' den dau?"
            )

        if not geocoded_origin or not geocoded_dest:
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="AMBIGUOUS_LOCATION",
                clarification_prompt="Dia danh ban cung cap chua du cu the de dinh vi tren ban do. Ban co the neu ro so nha, ten duong hoac dia diem lan can khong?"
            )

        # =====================================================================
        # 4. NHANH WARN (Canh bao truoc khi tinh toan neu rui ro cuc cao hoac data cu)
        # =====================================================================
        warnings = []
        if data_is_stale:
            warnings.append("Du lieu ngap chua duoc dong bo moi nhat. Ket qua dinh tuyen dua tren uoc luong lich su.")

        if intent.rain_level == RainLevel.HEAVY:
            warnings.append("Mua rat to co the gay ngap cuc bo tren hau het cac tuyen duong.")

        if warnings:
            return RoutingDecision(
                branch=RouteBranch.WARN,
                reason_code="HIGH_RISK_OR_STALE_DATA",
                warning_messages=warnings,
                resolved_origin_coords=geocoded_origin,
                resolved_dest_coords=geocoded_dest
            )

        # =====================================================================
        # 5. NHANH COMPUTE (Day du dieu kien de thuc hien Dijkstra tim 2 tuyen)
        # =====================================================================
        return RoutingDecision(
            branch=RouteBranch.COMPUTE,
            reason_code="READY_FOR_COMPUTATION",
            resolved_origin_coords=geocoded_origin,
            resolved_dest_coords=geocoded_dest
        )
