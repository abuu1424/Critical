"""Độ sâu nước dọc tuyến để hiển thị trên thẻ kết quả (phần việc giao diện của Lâm).

Thẻ so sánh tuyến trước đây ghi "Ngập ~X cm" bằng độ trũng mặt đường (`max_sink_depth_m`), còn kẹp
cứng tuyến ngắn nhất >= 15 cm và tuyến an toàn <= 9 cm. Hai số đó không đến từ mô hình: ngày khô vẫn
hiện "Ngập ~120 cm". Module này không tự đặt công thức mà gọi đúng hàm của lõi tất định
`FloodAwarePathfinder.estimate_edge_water_depth_m` trên từng cạnh của tuyến, với mức mưa và mực triều
mà pipeline đã dùng để tìm đường, rồi lấy giá trị lớn nhất.
"""

from typing import Any, Iterable, Optional, Sequence

from src.schemas.pipeline_schemas import RainLevel


def _edge_data(graph: Any, u: Any, v: Any) -> Optional[dict]:
    """Dữ liệu cạnh u→v (đồ thị có hướng hoặc đa cạnh). Đa cạnh: lấy cạnh ngắn nhất, như khi tìm đường."""
    for a, b in ((u, v), (str(u), str(v))):
        try:
            data = graph.get_edge_data(a, b)
        except Exception:
            data = None
        if data:
            if graph.is_multigraph():
                return min(data.values(), key=lambda d: float(d.get("length_m", d.get("length", 1e9))))
            return data
    if not graph.is_directed():
        return None
    try:
        data = graph.get_edge_data(v, u) or graph.get_edge_data(str(v), str(u))
    except Exception:
        data = None
    if data and graph.is_multigraph():
        return min(data.values(), key=lambda d: float(d.get("length_m", d.get("length", 1e9))))
    return data


def path_max_water_depth_cm(
    pathfinder: Any,
    profile: Any,
    rain_level: Optional[RainLevel],
    tide_level: Optional[float],
) -> Optional[float]:
    """Độ sâu nước lớn nhất (cm) dọc tuyến theo mô hình của lõi tất định; None nếu không tính được.

    1. Tuyến đi trên đồ thị của pathfinder: tính trên từng cạnh (có cả độ sâu do người dùng báo ngập).
    2. Tuyến lấy từ đồ thị chi tiết SQLite (mã nút không có trong pathfinder.graph): tính trên từng điểm
       của mặt cắt dọc, đưa độ trũng của điểm vào cùng hàm ước lượng.
    """
    estimate = getattr(pathfinder, "estimate_edge_water_depth_m", None)
    if estimate is None or profile is None:
        return None
    rain = rain_level if rain_level is not None else RainLevel.MEDIUM
    depths = []
    graph = getattr(pathfinder, "graph", None)
    node_ids = list(getattr(profile, "node_ids", None) or [])
    if graph is not None and len(node_ids) >= 2:
        for u, v in _pairs(node_ids):
            data = _edge_data(graph, u, v)
            if data is None:
                continue
            try:
                depths.append(float(estimate(data, rain, tide_level)))
            except Exception:
                continue
    if not depths:
        for point in getattr(profile, "elevation_profile", None) or []:
            try:
                depths.append(float(estimate({"sink_depth_m": float(point.sink_depth_m)}, rain, tide_level)))
            except Exception:
                continue
    if not depths:
        return None
    return round(max(depths) * 100.0, 1)


def _pairs(items: Sequence[Any]) -> Iterable:
    return zip(items[:-1], items[1:])


def depth_badge(depth_cm: Optional[float], clearance_cm: float, sink_cm: float) -> tuple:
    """(mức, chữ) cho huy hiệu độ sâu: 'high' vượt ngưỡng xe, 'mid' có nước, 'safe' gần như khô.

    Không tính được độ sâu nước thì nói thật đó là độ trũng mặt đường, không gọi là "ngập".
    """
    if depth_cm is None:
        return "mid", f"Rốn trũng sâu nhất ~{sink_cm:.0f} cm"
    if depth_cm >= clearance_cm:
        return "high", f"⚠️ Nước ~{depth_cm:.0f} cm, vượt ngưỡng xe {clearance_cm:.0f} cm"
    if depth_cm >= 1.0:
        return "mid", f"Nước sâu nhất ~{depth_cm:.0f} cm"
    return "safe", "Gần như khô ráo"
