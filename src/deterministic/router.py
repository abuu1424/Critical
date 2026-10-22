"""
src/deterministic/router.py
Bo dieu phoi re nhanh 100% Deterministic (R5).
Phan loai cau hoi thanh 4 nhanh: COMPUTE, CLARIFY, WARN, REFUSE.
"""

from typing import Tuple, Optional
from src.schemas.pipeline_schemas import (
    ExtractedIntent, 
    RoutingDecision, 
    RouteBranch, 
    RainLevel
)

# Pham vi dia ly: Quan 7, Quan 8, Nha Be (TP.HCM)
ALLOWED_BOUNDING_BOX = {
    "min_lat": 10.6500,
    "max_lat": 10.7600,
    "min_lon": 106.6600,
    "max_lon": 106.7700
}


class DeterministicRouter:
    """
    Kiem tra logic deterministic, khong dung LLM de re nhanh.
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
        """Quyet dinh re nhanh tuan theo nguyen tac R5."""
        
        # 1. NHANH REFUSE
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

        # 2. NHANH CLARIFY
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
                clarification_prompt="Dia danh ban cung cap chua du cu the de dinh vi. Ban co the neu ro ten duong hoac dia diem gan do khong?"
            )

        # 3. NHANH WARN
        warnings = []
        if data_is_stale:
            warnings.append("Du lieu ngap chua duoc cap nhat moi nhat. Ket qua dua tren uoc luong lich su.")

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

        # 4. NHANH COMPUTE
        return RoutingDecision(
            branch=RouteBranch.COMPUTE,
            reason_code="READY_FOR_COMPUTATION",
            resolved_origin_coords=geocoded_origin,
            resolved_dest_coords=geocoded_dest
        )
