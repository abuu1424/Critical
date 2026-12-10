"""
src/deterministic/router.py
Bộ điều phối rẽ nhánh 100% Tất định (Deterministic Router — 5 Nhánh):
1. REFUSE  : Ngoài khu vực hỗ trợ (Quận 7, Quận 8, Nhà Bè), prompt injection, đòi cam kết 100% không ngập.
2. REPORT  : Vòng lặp phản hồi cộng đồng (Crowdsourcing) báo cáo điểm ngập mới.
3. CLARIFY : Thiếu điểm đi, điểm đến hoặc chưa thể định vị tọa độ địa danh.
4. WARN    : Mưa rất to (HEAVY), triều cường cao hoặc dữ liệu ngập chưa đồng bộ mới nhất.
5. COMPUTE : Đầy đủ thông tin hợp lệ để thực hiện thuật toán Dijkstra đa mục tiêu.

Tuyệt đối không gọi LLM tại đây (Agent.md Hard Constraint).
"""

from typing import Optional, Tuple
from src.deterministic.boundary import detect_explicit_outside_district, is_within_south_saigon
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    FloodReport,
    FloodReportStatus,
    RainLevel,
    RouteBranch,
    RoutingDecision,
)

# Phạm vi địa lý hỗ trợ: Quận 7, Quận 8, Nhà Bè và các cầu/đường giáp ranh trực tiếp
ALLOWED_BOUNDING_BOX = {
    "min_lat": 10.6400,
    "max_lat": 10.7700,
    "min_lon": 106.6100,
    "max_lon": 106.7700,
}


class DeterministicRouter:
    """
    Bộ điều phối rẽ nhánh tất định dựa trên tập luật rõ ràng, minh bạch.
    Phụ trách bởi: Phan Gia Huy (Team Leader & Backend)
    """

    def __init__(self, bounding_box: Optional[dict] = None):
        self.bbox = bounding_box or ALLOWED_BOUNDING_BOX
        self._use_polygon = bounding_box is None

    def _is_within_bounds(self, coords: Optional[Tuple[float, float]]) -> bool:
        """Kiểm tra tọa độ (lat, lon) có nằm trong bounding box cấu hình không."""
        if not coords:
            return False
        lat, lon = coords
        return (
            self.bbox["min_lat"] <= lat <= self.bbox["max_lat"]
            and self.bbox["min_lon"] <= lon <= self.bbox["max_lon"]
        )

    def _is_within_supported_region(self, coords: Optional[Tuple[float, float]]) -> bool:
        """Kiểm tra tọa độ (lat, lon) có nằm trong địa giới hỗ trợ thực tế (Quận 7, Quận 8, Nhà Bè) không."""
        if not self._is_within_bounds(coords):
            return False
        if self._use_polygon and coords is not None:
            return is_within_south_saigon(coords[0], coords[1])
        return True

    def route(
        self,
        intent: ExtractedIntent,
        geocoded_origin: Optional[Tuple[float, float]] = None,
        geocoded_dest: Optional[Tuple[float, float]] = None,
        data_is_stale: bool = False,
    ) -> RoutingDecision:
        """
        Quyết định rẽ vào 1 trong 5 nhánh theo thứ tự ưu tiên an toàn tất định.
        """

        # =====================================================================
        # 1. NHÁNH REFUSE (Từ chối yêu cầu không hợp lệ / vi phạm nguyên tắc an toàn)
        # =====================================================================
        if not intent.is_valid_traffic_query:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="INVALID_QUERY_OR_INJECTION",
                refusal_reason="He thong chi ho tro tim duong tranh ngap tai TP.HCM. Vui long khong gui noi dung ngoai le.",
            )

        if intent.asks_absolute_guarantee:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="CANNOT_GUARANTEE_ABSOLUTE_SAFETY",
                refusal_reason="He thong tu choi cam ket 100% khong ngap tuyet doi. Muc do ngap con phu thuoc luong mua thuc te va he thong thoat nuoc tai thoi diem di chuyen.",
            )

        outside_origin = detect_explicit_outside_district(intent.origin)
        if outside_origin:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="ORIGIN_OUT_OF_BOUNDS",
                refusal_reason=(
                    f"Diem xuat phat '{intent.origin}' ({outside_origin}) nam ngoai khu vuc ho tro "
                    "(Quan 7, Quan 8, Nha Be)."
                ),
            )

        outside_dest = detect_explicit_outside_district(intent.destination)
        if outside_dest:
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="DEST_OUT_OF_BOUNDS",
                refusal_reason=(
                    f"Diem den '{intent.destination}' ({outside_dest}) nam ngoai khu vuc ho tro "
                    "(Quan 7, Quan 8, Nha Be)."
                ),
            )

        if geocoded_origin and not self._is_within_supported_region(geocoded_origin):
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="ORIGIN_OUT_OF_BOUNDS",
                refusal_reason=f"Diem xuat phat '{intent.origin}' nam ngoai khu vuc ho tro (Quan 7, Quan 8, Nha Be).",
            )

        if geocoded_dest and not self._is_within_supported_region(geocoded_dest):
            return RoutingDecision(
                branch=RouteBranch.REFUSE,
                reason_code="DEST_OUT_OF_BOUNDS",
                refusal_reason=f"Diem den '{intent.destination}' nam ngoai khu vuc ho tro (Quan 7, Quan 8, Nha Be).",
            )

        # =====================================================================
        # 2. NHÁNH REPORT (Vòng lặp phản hồi cộng đồng - Chỉ kích hoạt khi KHÔNG phải hỏi đường A -> B)
        # =====================================================================
        has_both_endpoints = bool(
            intent.origin and intent.origin.strip() and intent.destination and intent.destination.strip()
        )
        if intent.is_community_report and not has_both_endpoints:
            report_loc = (intent.report_location or intent.origin or "").strip()
            outside_rep = detect_explicit_outside_district(report_loc)
            if outside_rep or (geocoded_origin and not self._is_within_supported_region(geocoded_origin)):
                return RoutingDecision(
                    branch=RouteBranch.REFUSE,
                    reason_code="ORIGIN_OUT_OF_BOUNDS",
                    refusal_reason=(
                        f"Khu vuc '{report_loc}' nam ngoai pham vi ho tro (Quan 7, Quan 8, Nha Be)."
                    ),
                )
            if len(report_loc) < 2:
                return RoutingDecision(
                    branch=RouteBranch.CLARIFY,
                    reason_code="MISSING_REPORT_LOCATION",
                    clarification_prompt="Cam on ban muon chia se tinh trang ngap. Ban co the cho biet cu the doan duong hoac khu vuc nao dang ngap khong?",
                )

            # Chuan hoa bao cao qua hop dong FloodReport (mot nguon su that duy nhat)
            report = FloodReport(
                location_name=report_loc,
                status=intent.report_flood_status or FloodReportStatus.SHALLOW,
                water_depth_cm=intent.report_depth_cm,
                source=intent.extraction_source,
            )
            return RoutingDecision(
                branch=RouteBranch.REPORT,
                reason_code="COMMUNITY_FLOOD_REPORT_ACCEPTED",
                report_ack_message="Cam on ban da chia se tinh trang ngap! Thong tin da duoc ghi nhan de ho tro cap nhat ban do cho cong dong.",
                report_data={
                    "location_name": report.location_name,
                    "flood_status": report.status.value,
                    "water_depth_cm": report.water_depth_cm,
                    "coords": geocoded_origin,
                },
            )

        # =====================================================================
        # 3. NHÁNH CLARIFY (Hỏi lại khi thiếu thông tin điểm đi / điểm đến / tọa độ)
        # =====================================================================
        if not intent.origin or not intent.origin.strip():
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="MISSING_ORIGIN",
                clarification_prompt="Ban muon xuat phat tu dia diem nao tai khu vuc Quan 7, Quan 8 hoac Nha Be?",
            )

        if not intent.destination or not intent.destination.strip():
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="MISSING_DESTINATION",
                clarification_prompt=f"Ban muon di chuyen tu '{intent.origin}' den dau?",
            )

        if not geocoded_origin or not geocoded_dest:
            return RoutingDecision(
                branch=RouteBranch.CLARIFY,
                reason_code="AMBIGUOUS_LOCATION",
                clarification_prompt="Dia danh ban cung cap chua du cu the de dinh vi tren ban do. Ban co the neu ro so nha, ten duong hoac dia diem lan can khong?",
            )

        # =====================================================================
        # 4. NHÁNH WARN (Cảnh báo rủi ro cao khi mưa rất to / triều cường cao / dữ liệu cũ)
        # =====================================================================
        warnings = []
        if data_is_stale:
            warnings.append("Du lieu ngap chua duoc dong bo moi nhat. Ket qua dinh tuyen dua tren uoc luong lich su.")

        if intent.rain_level == RainLevel.HEAVY:
            warnings.append("Mua rat to co the gay ngap cuc bo tren hau het cac tuyen duong.")

        if intent.tide_level is not None and intent.tide_level >= 1.50:
            warnings.append(
                f"Trieu cuong dang o muc cao ({intent.tide_level:.2f}m >= Bao dong II), nguy co ngap sau tai cac doan duong ven kenh."
            )

        if warnings:
            return RoutingDecision(
                branch=RouteBranch.WARN,
                reason_code="HIGH_RISK_OR_STALE_DATA",
                warning_messages=warnings,
                resolved_origin_coords=geocoded_origin,
                resolved_dest_coords=geocoded_dest,
            )

        # =====================================================================
        # 5. NHÁNH COMPUTE (Đầy đủ điều kiện an toàn để thực thi Dijkstra 2 tuyến)
        # =====================================================================
        return RoutingDecision(
            branch=RouteBranch.COMPUTE,
            reason_code="READY_FOR_COMPUTATION",
            resolved_origin_coords=geocoded_origin,
            resolved_dest_coords=geocoded_dest,
        )
