"""So sánh cùng một tuyến dưới 4 mức mưa: "Nếu mưa to hơn thì sao?" (phần việc của Lâm).

Giữ nguyên điểm đi, điểm đến, loại xe và mực triều của lần tìm đường gần nhất, chỉ đổi mức mưa
(không mưa → mưa nhỏ → mưa vừa → mưa lớn) rồi gọi lại `pathfinder.compute_routes` (lõi tất định, không sửa).
Kết quả cho thấy từ mức mưa nào tuyến ngắn nhất bắt đầu vượt ngưỡng an toàn của xe và tuyến an toàn phải đi vòng
bao xa. Đây là ước lượng của mô hình, không phải số đo thực tế.
Phần tính toán không phụ thuộc giao diện nên kiểm thử được mà không cần Streamlit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

from src.schemas.pipeline_schemas import RainLevel, RouteStatus, VehicleType
from src.ui.route_depth import path_max_water_depth_cm

RAIN_LEVELS: Tuple[RainLevel, ...] = (RainLevel.NONE, RainLevel.LIGHT, RainLevel.MEDIUM, RainLevel.HEAVY)


@dataclass
class RainRow:
    """Kết quả của một mức mưa."""

    rain_level: RainLevel
    short_length_m: Optional[float]
    safe_length_m: Optional[float]
    detour_pct: Optional[float]
    short_depth_cm: Optional[float]
    safe_depth_cm: Optional[float]
    short_passable: bool
    safe_passable: bool
    verified: bool
    is_current: bool = False

    @property
    def found(self) -> bool:
        """Lõi tìm đường có trả về tuyến cho mức mưa này không."""
        return self.safe_length_m is not None


def _passable(depth_cm: Optional[float], clearance_cm: float) -> bool:
    """Qua được khi nước lớn nhất dọc tuyến thấp hơn ngưỡng an toàn của xe (không tính được thì coi là qua)."""
    return depth_cm is None or depth_cm < clearance_cm


def compare_rain_levels(
    pathfinder: Any,
    origin: Tuple[float, float],
    dest: Tuple[float, float],
    vehicle: VehicleType,
    tide_level: Optional[float],
    current_level: Optional[RainLevel] = None,
    levels: Sequence[RainLevel] = RAIN_LEVELS,
) -> List[RainRow]:
    """Chạy lại tìm đường cho từng mức mưa; một mức lỗi chỉ làm dòng đó trống, không dừng cả bảng."""
    clearance_cm = vehicle.safe_clearance_m * 100.0
    rows: List[RainRow] = []
    for level in levels:
        try:
            comp = pathfinder.compute_routes(origin, dest, level, vehicle, tide_level)
        except Exception:
            comp = None
        if comp is None:
            rows.append(RainRow(level, None, None, None, None, None, False, False, False, level == current_level))
            continue
        short_cm = path_max_water_depth_cm(pathfinder, comp.shortest_path, level, tide_level)
        safe_cm = path_max_water_depth_cm(pathfinder, comp.flood_aware_path, level, tide_level)
        verified = comp.route_status == RouteStatus.MEETS_THRESHOLD
        rows.append(RainRow(
            rain_level=level,
            short_length_m=getattr(comp.shortest_path, "total_length_m", None),
            safe_length_m=getattr(comp.flood_aware_path, "total_length_m", None),
            detour_pct=round(float(comp.distance_overhead_percent), 1),
            short_depth_cm=short_cm,
            safe_depth_cm=safe_cm,
            short_passable=_passable(short_cm, clearance_cm),
            safe_passable=verified and _passable(safe_cm, clearance_cm),
            verified=verified,
            is_current=level == current_level,
        ))
    return rows


def first_level(rows: Sequence[RainRow], *, short: bool) -> Optional[RainLevel]:
    """Mức mưa nhẹ nhất mà tuyến (ngắn nhất nếu `short`, ngược lại là tuyến an toàn) không còn qua được."""
    for row in rows:
        if not row.found:
            continue
        if not (row.short_passable if short else row.safe_passable):
            return row.rain_level
    return None
