"""Cảnh báo hiển thị khi điểm người dùng nhập nằm xa mạng đường có trong dữ liệu.

Khi dữ liệu đường chưa phủ tới một địa điểm (VD: Bến phà Bình Khánh, KCN Hiệp Phước), tuyến được vẽ từ nút
đường gần nhất, có thể cách điểm nhập hàng trăm mét. Trước đây giao diện không báo gì cho người dùng.
"""

from typing import List, Optional, Sequence, Tuple

from src.deterministic.spatial_utils import SpatialService

SNAP_WARNING_THRESHOLD_M = 300.0


def _fmt_m(dist_m: float) -> str:
    if dist_m >= 1000.0:
        return f"{dist_m / 1000.0:.1f} km".replace(".", ",")
    return f"{dist_m:.0f} m"


def endpoint_gap_m(point: Optional[Tuple[float, float]], path_coords: Sequence[Tuple[float, float]], at_start: bool) -> Optional[float]:
    """Khoảng cách (m) từ điểm nhập tới đầu (hoặc cuối) tuyến; None nếu thiếu dữ liệu."""
    if not point or not path_coords:
        return None
    try:
        end = path_coords[0] if at_start else path_coords[-1]
        return float(SpatialService.haversine_distance_m((float(point[0]), float(point[1])), (float(end[0]), float(end[1]))))
    except Exception:
        return None


def snap_gap_warnings(
    computation,
    orig_coords: Optional[Tuple[float, float]],
    dest_coords: Optional[Tuple[float, float]],
    origin_name: str = "Điểm đi",
    dest_name: str = "Điểm đến",
    threshold_m: float = SNAP_WARNING_THRESHOLD_M,
) -> List[str]:
    """Danh sách câu cảnh báo cho điểm đi/đến cách tuyến vẽ được quá `threshold_m`."""
    if computation is None:
        return []
    coords = list(getattr(computation.shortest_path, "coordinates", []) or [])
    out: List[str] = []
    for label, name, point, at_start in (
        ("Điểm đi", origin_name, orig_coords, True),
        ("Điểm đến", dest_name, dest_coords, False),
    ):
        gap = endpoint_gap_m(point, coords, at_start)
        if gap is not None and gap > threshold_m:
            out.append(
                f"{label} \"{name}\" cách đoạn đường gần nhất có trong dữ liệu khoảng {_fmt_m(gap)}. "
                f"Tuyến được vẽ {'bắt đầu' if at_start else 'kết thúc'} ở đoạn đường đó, "
                "nên quãng đường và mức ngập đoạn còn lại chưa được tính."
            )
    return out
