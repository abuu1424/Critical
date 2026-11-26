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


def _candidate_graphs(pathfinder: Any) -> list:
    """Thu thập đồ thị chính và các đồ thị SQLite chi tiết đã cache trên pathfinder."""
    graphs = []
    seen = set()
    main_graph = getattr(pathfinder, "graph", None)
    if main_graph is not None:
        graphs.append(main_graph)
        seen.add(id(main_graph))
    detail_cache = getattr(type(pathfinder), "_SQLITE_DETAIL_PATHFINDER_CACHE", None)
    if not isinstance(detail_cache, dict):
        detail_cache = getattr(pathfinder, "_SQLITE_DETAIL_PATHFINDER_CACHE", None)
    if isinstance(detail_cache, dict):
        for cached_pf in detail_cache.values():
            g = getattr(cached_pf, "graph", None)
            if g is not None and id(g) not in seen:
                graphs.append(g)
                seen.add(id(g))
    return graphs


def path_max_water_depth_cm(
    pathfinder: Any,
    profile: Any,
    rain_level: Optional[RainLevel],
    tide_level: Optional[float],
) -> Optional[float]:
    """Độ sâu nước lớn nhất (cm) dọc tuyến theo mô hình của lõi tất định; None nếu không tính được.

    1. Ưu tiên dùng `raw_node_ids` để tra cứu đúng cạnh trên đồ thị hành lang lẫn các đồ thị
       chi tiết SQLite (giữ nguyên độ sâu `water_depth_m` vừa cập nhật từ EWMA cộng đồng).
    2. Nếu cạnh là nút tách ảo (`__v_...`), dùng độ sâu đã tính lúc định tuyến (`edge_water_depths_m`,
       nếu khớp tham số hoặc dùng `elevation_profile.sink_depth_m` làm fallback).
    """
    estimate = getattr(pathfinder, "estimate_edge_water_depth_m", None)
    if estimate is None or profile is None:
        return None
    rain = rain_level if rain_level is not None else RainLevel.MEDIUM
    depths = []
    graphs = _candidate_graphs(pathfinder)
    raw_ids = list(getattr(profile, "raw_node_ids", None) or [])
    node_ids = raw_ids or list(getattr(profile, "node_ids", None) or [])
    elev_points = list(getattr(profile, "elevation_profile", None) or [])
    if graphs and len(node_ids) >= 2:
        for idx, (u, v) in enumerate(_pairs(node_ids)):
            data = None
            for g in graphs:
                data = _edge_data(g, u, v)
                if data is not None:
                    break
            if data is None and idx < len(elev_points):
                data = {"sink_depth_m": float(elev_points[idx].sink_depth_m)}
            if data is None:
                continue
            try:
                depths.append(float(estimate(data, rain, tide_level)))
            except Exception:
                continue
    if not depths:
        edge_depths = list(getattr(profile, "edge_water_depths_m", None) or [])
        if edge_depths and rain_level is None and tide_level is None:
            depths.extend(float(d) for d in edge_depths)
    if not depths:
        for point in elev_points:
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
