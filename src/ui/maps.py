"""
src/ui/maps.py
Module hiển thị bản đồ không gian 2D (Folium) và 3D (PyDeck Urban Digital Twin / Plotly DEM).
Giai đoạn 3:
- Chiều cao bản đồ lớn (`calc(100vh - header)` ~ 580-760px) kèm chế độ Toàn màn hình.
- Tuyến an toàn nét xanh lá dày nổi bật (`weight=9` / `width_min_pixels=9`), tuyến nguy hiểm đỏ `#C8382E`.
- Thanh chú giải độ sâu ngập gom gọn thành 1 thanh nhỏ nổi ở góc dưới bản đồ (`.map-floating-legend`).
"""

import html
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import folium
from folium.plugins import Fullscreen
import streamlit as st

try:
    from streamlit_folium import st_folium
except ImportError:
    st_folium = None

from src.schemas.pipeline_schemas import ComputationResult, RainLevel, RouteStatus, VehicleType
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    estimate_route_water_depth_m,
    profile_point_water_depths_m,
    resolve_route_hydrology,
)
from src.ui.embed import embed_html
from src.ui.theme_mode import screen_reader_text, themed_plotly_chart


def _render_folium_component(m: folium.Map, height: int = 580, map_key: str = "folium_map") -> None:
    """
    Hiển thị bản đồ Folium tức thì qua embed_html (st.iframe), chuẩn hóa CSS trong iframe
    và giảm độ đậm nhãn khu phố khi chưa zoom gần.
    """
    if st.session_state.get("ui_dark_mode", False):
        # Giao diện tối: chỉ đảo màu lớp ô bản đồ (tile) trong tài liệu của chính bản đồ; đường đi và marker giữ màu.
        m.get_root().header.add_child(folium.Element(
            "<style>"
            ".leaflet-tile-pane { filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9) saturate(0.7); }"
            ".leaflet-container { background: #15191E !important; }"
            "</style>"
        ))
    if hasattr(st, "iframe") or st_folium is None:
        # Dùng trang HTML đầy đủ của bản đồ thay cho `_repr_html_()` (dành cho Jupyter): bản kia bọc thêm một iframe
        # cao bằng 60% chiều rộng, nên trên điện thoại (khung rộng 340px) bản đồ chỉ cao ~204px, phần dưới trống.
        raw_html = m.get_root().render()
        clean_iframe_css = (
            "<style>"
            "html, body { margin: 0 !important; padding: 0 !important; overflow: hidden !important; background: transparent !important; }"
            ".folium-map { border-radius: 10px !important; overflow: hidden !important; filter: saturate(0.92) contrast(0.98); }"
            "</style>"
        )
        embed_html(
            clean_iframe_css + raw_html,
            height,
            alt="Bản đồ tương tác: tuyến đường, điểm ngập và độ sâu ngập ước tính khu vực Quận 7, Quận 8, Nhà Bè.",
        )
    elif st_folium is not None:
        st_folium(m, use_container_width=True, height=height, returned_objects=[], key=map_key)
    else:
        st.write("Bản đồ Folium đã được khởi tạo.")


def _polyline_cumulative_m(coords: Sequence[Tuple[float, float]]) -> List[float]:
    """Chiều dài cộng dồn (mét) dọc đường gấp khúc [(lat, lon), ...]; phần tử đầu = 0."""
    cum = [0.0]
    for (lat1, lon1), (lat2, lon2) in zip(coords, coords[1:]):
        dy = (lat2 - lat1) * 111_320.0
        dx = (lon2 - lon1) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2.0))
        cum.append(cum[-1] + math.hypot(dx, dy))
    return cum


def _point_at_fraction(
    coords: Sequence[Tuple[float, float]], cum: Sequence[float], fraction: float
) -> Tuple[float, float]:
    """Điểm nằm ở `fraction` (0..1) chiều dài của đường gấp khúc, nội suy trong từng đoạn."""
    if not coords:
        raise ValueError("coords rỗng")
    total = cum[-1]
    if total <= 0.0 or len(coords) == 1:
        return coords[0]
    target = min(max(fraction, 0.0), 1.0) * total
    for i in range(1, len(coords)):
        if cum[i] >= target:
            seg = cum[i] - cum[i - 1]
            t = 0.0 if seg <= 0.0 else (target - cum[i - 1]) / seg
            return (
                coords[i - 1][0] + (coords[i][0] - coords[i - 1][0]) * t,
                coords[i - 1][1] + (coords[i][1] - coords[i - 1][1]) * t,
            )
    return coords[-1]



FLOOD_COLOR_UNDER_HEX = "#EAB308"
FLOOD_BORDER_UNDER_HEX = "#A16207"
FLOOD_COLOR_UNDER_RGBA = [234, 179, 8, 235]
FLOOD_COL_UNDER_RGBA = [234, 179, 8, 205]

FLOOD_COLOR_OVER_HEX = "#C8382E"
FLOOD_BORDER_OVER_HEX = "#7F1D1D"
FLOOD_COLOR_OVER_RGBA = [200, 56, 46, 235]
FLOOD_COL_OVER_RGBA = [200, 56, 46, 215]

ROUTE_DRY_SHORT_HEX = "#64748B"
ROUTE_DRY_SHORT_RGBA = [100, 116, 139, 175]
ROUTE_SAFE_HEX = "#16A34A"
ROUTE_SAFE_RGBA = [22, 163, 74, 255]

FLOOD_MIN_VISIBLE_DEPTH_M = 0.01
FLOOD_MARKER_MIN_DEPTH_M = 0.02

_VEHICLE_LABELS = {
    VehicleType.SCOOTER: "Xe ga",
    VehicleType.MOTORBIKE: "Xe số",
    VehicleType.CAR: "Ô tô",
}


def flood_clearance_tier(depth_m: float, clearance_m: float) -> str:
    """Phân loại mức ngập theo ngưỡng gầm xe: 'dry' (<1 cm), 'under' (<= gầm xe), 'over' (> gầm xe)."""
    if depth_m < FLOOD_MIN_VISIBLE_DEPTH_M:
        return "dry"
    if depth_m > clearance_m:
        return "over"
    return "under"


def _slice_polyline_by_fraction(
    coords: Sequence[Tuple[float, float]],
    cum: Sequence[float],
    f_start: float,
    f_end: float,
) -> List[Tuple[float, float]]:
    """Cắt đoạn đường gấp khúc theo khoảng tỉ lệ [f_start, f_end] dọc chiều dài cộng dồn."""
    if len(coords) < 2:
        return list(coords)
    f0 = max(0.0, min(1.0, float(f_start)))
    f1 = max(f0, min(1.0, float(f_end)))
    total = cum[-1] if cum else 0.0
    if total <= 0.0:
        return [coords[0], coords[-1]]
    start_pt = _point_at_fraction(coords, cum, f0)
    end_pt = _point_at_fraction(coords, cum, f1)
    d0 = f0 * total
    d1 = f1 * total
    raw_pts: List[Tuple[float, float]] = [start_pt]
    for i in range(1, len(coords) - 1):
        if d0 < cum[i] < d1:
            raw_pts.append(coords[i])
    raw_pts.append(end_pt)
    dedup: List[Tuple[float, float]] = []
    for pt in raw_pts:
        if not dedup or abs(pt[0] - dedup[-1][0]) > 1e-8 or abs(pt[1] - dedup[-1][1]) > 1e-8:
            dedup.append((float(pt[0]), float(pt[1])))
    if len(dedup) < 2 and len(raw_pts) >= 2:
        return [(float(start_pt[0]), float(start_pt[1])), (float(end_pt[0]), float(end_pt[1]))]
    return dedup


def segment_route_by_clearance(
    path: Any,
    depths_m: Sequence[float],
    clearance_m: float,
) -> List[Dict[str, Any]]:
    """
    Tách tuyến đường thành các phân đoạn liên tiếp theo ngưỡng gầm xe ('dry' / 'under' / 'over'),
    gộp các cạnh liền kề cùng mức ngập để vẽ đường mượt và chính xác.
    """
    coords = list(getattr(path, "coordinates", None) or [])
    if len(coords) < 2:
        return []
    profile = list(getattr(path, "elevation_profile", None) or [])
    total_profile = float(profile[-1].cumulative_distance_m) if profile else 0.0
    if not profile or total_profile <= 0.0:
        peak_m = max((float(d) for d in depths_m), default=0.0)
        low_m = min((float(d) for d in depths_m), default=0.0)
        return [{
            "coords": [(float(c[0]), float(c[1])) for c in coords],
            "tier": flood_clearance_tier(peak_m, clearance_m),
            "max_depth_cm": round(peak_m * 100.0, 1),
            "min_depth_cm": round(low_m * 100.0, 1),
        }]

    cum = _polyline_cumulative_m(coords)
    runs: List[Dict[str, Any]] = []
    prev_end = 0.0
    for idx, pt in enumerate(profile):
        end_m = max(prev_end, float(pt.cumulative_distance_m))
        start_f = prev_end / total_profile
        end_f = end_m / total_profile
        prev_end = end_m
        depth_m = float(depths_m[idx]) if idx < len(depths_m) else 0.0
        tier = flood_clearance_tier(depth_m, clearance_m)
        if runs and runs[-1]["tier"] == tier:
            runs[-1]["end_f"] = end_f
            runs[-1]["max_depth_m"] = max(runs[-1]["max_depth_m"], depth_m)
            runs[-1]["min_depth_m"] = min(runs[-1]["min_depth_m"], depth_m)
        else:
            runs.append({
                "tier": tier,
                "start_f": start_f,
                "end_f": end_f,
                "max_depth_m": depth_m,
                "min_depth_m": depth_m,
            })

    segments: List[Dict[str, Any]] = []
    for run in runs:
        seg_coords = _slice_polyline_by_fraction(coords, cum, run["start_f"], run["end_f"])
        if len(seg_coords) < 2:
            continue
        segments.append({
            "coords": seg_coords,
            "tier": run["tier"],
            "max_depth_cm": round(run["max_depth_m"] * 100.0, 1),
            "min_depth_cm": round(run["min_depth_m"] * 100.0, 1),
        })
    if not segments:
        peak_m = max((float(d) for d in depths_m), default=0.0)
        low_m = min((float(d) for d in depths_m), default=0.0)
        segments.append({
            "coords": [(float(c[0]), float(c[1])) for c in coords],
            "tier": flood_clearance_tier(peak_m, clearance_m),
            "max_depth_cm": round(peak_m * 100.0, 1),
            "min_depth_cm": round(low_m * 100.0, 1),
        })
    return segments


def _thin_route_flood_points(
    pts_pos: Sequence[Tuple[float, float, Any]],
    depths_m: Sequence[float],
    min_depth_m: float = 0.05,
    min_spacing_m: float = 320.0,
) -> List[Tuple[float, float, Any, float]]:
    """
    Lọc thưa các điểm ngập dọc tuyến (~320 m/điểm, giữ điểm sâu nhất trong mỗi cụm)
    để bản đồ không bị đặc nghẹt chấm tròn che mất lộ trình.
    """
    selected: List[Tuple[float, float, Any, float]] = []
    for idx, (lat, lon, pt) in enumerate(pts_pos):
        depth_m = float(depths_m[idx]) if idx < len(depths_m) else 0.0
        if depth_m < min_depth_m:
            continue
        if not selected:
            selected.append((float(lat), float(lon), pt, depth_m))
            continue
        prev_lat, prev_lon, _, prev_depth = selected[-1]
        dy = (float(lat) - prev_lat) * 111_320.0
        dx = (float(lon) - prev_lon) * 111_320.0 * math.cos(math.radians(float(lat)))
        dist_m = math.hypot(dx, dy)
        if dist_m >= min_spacing_m:
            selected.append((float(lat), float(lon), pt, depth_m))
        elif depth_m > prev_depth:
            selected[-1] = (float(lat), float(lon), pt, depth_m)
    return selected


def _routes_identical(computation) -> bool:
    """Tuyến ngắn nhất trùng tuyến an toàn (cùng chuỗi nút hoặc chênh dưới 1 m)."""
    try:
        sp, fp = computation.shortest_path, computation.flood_aware_path
        return list(getattr(sp, "node_ids", None) or [None]) == list(getattr(fp, "node_ids", None) or []) or abs(sp.total_length_m - fp.total_length_m) < 1.0
    except Exception:
        return False


def _short_route_label(
    computation,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
) -> str:
    """Nhãn tuyến ngắn nhất: phản ánh độ sâu ngập ước tính thực theo mưa/triều, giữ tương thích gọi không tham số."""
    prov = getattr(computation, "data_provenance_summary", None) or {}
    has_hydrology = (
        rain_level is not None
        or tide_level is not None
        or "rain_level_applied" in prov
        or bool(getattr(computation.shortest_path, "edge_water_depths_m", None))
    )
    if not has_hydrology:
        sink_cm = computation.shortest_path.max_sink_depth_m * 100.0
        tag = " • Nguy hiểm" if sink_cm >= 30.0 else (" • Cần chú ý" if sink_cm >= 10.0 else "")
        return f"Trũng sâu nhất ~{sink_cm:.0f}cm (ước tính){tag}"

    r_lvl, t_lvl = resolve_route_hydrology(computation, rain_level, tide_level)
    depths = profile_point_water_depths_m(
        computation.shortest_path,
        r_lvl,
        t_lvl,
        use_recorded_edge_depths=(rain_level is None and tide_level is None),
    )
    max_cm = max(depths, default=0.0) * 100.0
    if max_cm < 1.0:
        return "Gần như khô ráo (~0cm)"
    clearance_cm = vehicle_type.safe_clearance_m * 100.0
    if max_cm >= clearance_cm:
        return f"Ngập sâu nhất ~{max_cm:.0f}cm • Vượt ngưỡng xe"
    if max_cm >= 10.0:
        return f"Đọng nước ~{max_cm:.0f}cm • Cần chú ý"
    return f"Nước nông ~{max_cm:.0f}cm"


def _safe_route_label(
    computation,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
) -> str:
    status = getattr(computation, "route_status", RouteStatus.MEETS_THRESHOLD)
    if status == RouteStatus.REFERENCE_ONLY:
        return "Chỉ mang tính tham khảo • Không đạt ngưỡng gầm xe"
    if _routes_identical(computation):
        return "Trùng tuyến ngắn nhất • Không cần đi vòng"
    prov = getattr(computation, "data_provenance_summary", None) or {}
    if rain_level is not None or tide_level is not None or "rain_level_applied" in prov:
        r_lvl, t_lvl = resolve_route_hydrology(computation, rain_level, tide_level)
        depths = profile_point_water_depths_m(
            computation.flood_aware_path,
            r_lvl,
            t_lvl,
            use_recorded_edge_depths=(rain_level is None and tide_level is None),
        )
        max_cm = max(depths, default=0.0) * 100.0
        if max_cm < 1.0:
            return f"Giảm {computation.risk_reduction_percent:.0f}% rủi ro • Khô ráo"
        if max_cm > vehicle_type.safe_clearance_m * 100.0:
            return f"Ngập ~{max_cm:.0f}cm • Vượt ngưỡng xe"
    return f"Giảm {computation.risk_reduction_percent:.0f}% rủi ro • An toàn"


def profile_positions(path) -> List[Tuple[float, float, object]]:
    """
    Gắn mỗi điểm mặt cắt độ cao với vị trí thật trên tuyến: [(lat, lon, ElevationPoint), ...].

    `elevation_profile` có MỘT điểm cho mỗi cạnh, còn `coordinates` có nhiều điểm hơn (hình học cong của
    đường). Ghép theo chỉ số làm cột ngập/nền đường dồn về đầu tuyến khi tuyến đi quanh co, nên ghép theo
    khoảng cách cộng dồn: điểm đặt ở GIỮA mỗi cạnh.
    """
    coords = list(path.coordinates)
    profile = list(path.elevation_profile)
    if not coords or not profile:
        return []
    cum = _polyline_cumulative_m(coords)
    total_profile = float(profile[-1].cumulative_distance_m)
    result: List[Tuple[float, float, object]] = []
    prev_end = 0.0
    for pt in profile:
        end = float(pt.cumulative_distance_m)
        mid = (prev_end + end) / 2.0
        frac = (mid / total_profile) if total_profile > 0.0 else 0.0
        lat, lon = _point_at_fraction(coords, cum, frac)
        result.append((lat, lon, pt))
        prev_end = end
    return result


def fit_view_state(
    points: Sequence[Tuple[float, float]],
    map_height: int = 580,
    map_width: int = 900,
    pitch: float = 54.0,
    bearing: float = -16.0,
) -> dict:
    """
    Tâm và mức zoom bao trọn mọi điểm (cả hai tuyến + điểm đi/đến). Tuyến đi vòng càng xa thì zoom càng
    nhỏ để không bị cắt khỏi khung nhìn; giới hạn 12,5–16,5.
    """
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    lat_c, lon_c = (min(lats) + max(lats)) / 2.0, (min(lons) + max(lons)) / 2.0
    span_lat = max(max(lats) - min(lats), 1e-5)
    span_lon = max(max(lons) - min(lons), 1e-5)
    cos_lat = max(math.cos(math.radians(lat_c)), 0.1)
    # Cạnh nghiêng (pitch) làm khung nhìn thấp đi, cộng thêm lề 1,6 lần để tuyến không sát mép.
    pad = 1.6
    zoom_w = math.log2(360.0 * map_width / (512.0 * span_lon * pad))
    zoom_h = math.log2(360.0 * map_height * math.cos(math.radians(pitch * 0.5)) / (512.0 * (span_lat / cos_lat) * pad))
    zoom = max(12.5, min(16.5, min(zoom_w, zoom_h)))
    return {"latitude": lat_c, "longitude": lon_c, "zoom": round(zoom, 2), "pitch": pitch, "bearing": bearing}


def _make_rect_polygon(lat: float, lon: float, dlat: float, dlon: float) -> List[List[float]]:
    """Tạo đa giác 4 đỉnh [lon, lat] cho khối tòa nhà 3D hoặc đoạn đường 3D."""
    return [
        [lon - dlon, lat - dlat],
        [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat],
        [lon - dlon, lat + dlat],
    ]


def render_flood_depth_scale_bar(vehicle_type: Optional[VehicleType] = None) -> None:
    """
    Hiển thị thanh chú giải mức ngập theo ngưỡng gầm xe (.map-floating-legend):
    Vàng = ngập dưới ngưỡng gầm xe, Đỏ = ngập vượt ngưỡng gầm xe, Xanh = khô ráo / an toàn.
    """
    if vehicle_type is not None:
        veh_label = _VEHICLE_LABELS.get(vehicle_type, str(vehicle_type.value))
        limit_cm = int(round(vehicle_type.safe_clearance_m * 100.0))
        title_text = f"📐 Ngưỡng ngập ({veh_label} · gầm {limit_cm} cm):"
        under_text = f"🟡 Ngập dưới gầm xe (≤ {limit_cm} cm)"
        over_text = f"🔴 Ngập vượt gầm xe (> {limit_cm} cm)"
    else:
        title_text = "📐 Mức ngập theo gầm xe:"
        under_text = "🟡 Ngập dưới ngưỡng gầm xe"
        over_text = "🔴 Ngập vượt ngưỡng gầm xe"
    st.markdown(
        '<div class="map-floating-legend-wrap">'
        '<div class="map-floating-legend">'
        f'<span class="map-legend-title" title="Ước tính từ địa hình, mưa và triều; màu vàng/đỏ tự đổi theo ngưỡng gầm xe đang chọn">{html.escape(title_text)}</span>'
        '<span class="badge-risk-safe">🟢 Khô ráo / An toàn</span>'
        f'<span class="badge-risk-low">{html.escape(under_text)}</span>'
        f'<span class="badge-risk-high">{html.escape(over_text)}</span>'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )


def _add_flood_circle_marker(
    m: folium.Map,
    lat: float,
    lon: float,
    depth_m: float,
    clearance_m: float,
    elev_m: float,
    route_label: str,
) -> None:
    """Vẽ một điểm ngập ước tính dọc tuyến với màu Vàng (<= gầm xe) hoặc Đỏ (> gầm xe)."""
    depth_cm = depth_m * 100.0
    clearance_cm = clearance_m * 100.0
    is_over = depth_m > clearance_m
    fill_hex = FLOOD_COLOR_OVER_HEX if is_over else FLOOD_COLOR_UNDER_HEX
    border_hex = FLOOD_BORDER_OVER_HEX if is_over else FLOOD_BORDER_UNDER_HEX
    emoji = "🔴" if is_over else "🟡"
    status_text = (
        f"vượt ngưỡng gầm xe ({clearance_cm:.0f} cm)"
        if is_over
        else f"dưới ngưỡng gầm xe ({clearance_cm:.0f} cm)"
    )
    folium.CircleMarker(
        location=(lat, lon),
        radius=6 if is_over else 5,
        color=border_hex,
        weight=1.5,
        fill=True,
        fill_color=fill_hex,
        fill_opacity=0.82,
        tooltip=f"{emoji} Ngập ~{depth_cm:.0f} cm · {status_text} ({route_label})",
        popup=(
            f"<b>{emoji} Đoạn ngập ước tính ({route_label})</b><br>"
            f"Độ sâu: ~{depth_cm:.0f} cm ({status_text})<br>"
            f"Cao độ mặt đường: {elev_m:.2f} m"
        ),
    ).add_to(m)


def render_2d_route_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
    show_routes: bool = True,
    selected_route: str = "both",
    map_height: int = 580,
    show_water: bool = True,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    flood_observations: Optional[Sequence[Dict[str, Any]]] = None,
) -> None:
    """
    Hiển thị Bản đồ Lộ trình 2D tương tác kèm nút Toàn màn hình, tự động zoom ôm trọn toàn tuyến,
    tô màu phân đoạn theo ngưỡng gầm xe (Vàng <= gầm xe, Đỏ > gầm xe), escape HTML chống XSS
    và hiển thị điểm ngập thực/lịch sử khi bật lớp Vùng nước ngập.
    """
    safe_orig = html.escape(str(origin_name or "Điểm đi"))
    safe_dest = html.escape(str(dest_name or "Điểm đến"))
    r_lvl, t_lvl = resolve_route_hydrology(computation, rain_level, tide_level)
    use_recorded = rain_level is None and tide_level is None
    clearance_m = vehicle_type.safe_clearance_m
    clearance_cm = clearance_m * 100.0
    short_depths = profile_point_water_depths_m(
        computation.shortest_path, r_lvl, t_lvl, use_recorded_edge_depths=use_recorded
    )
    safe_depths = profile_point_water_depths_m(
        computation.flood_aware_path, r_lvl, t_lvl, use_recorded_edge_depths=use_recorded
    )

    m = folium.Map(
        location=[(orig_coords[0] + dest_coords[0]) / 2.0, (orig_coords[1] + dest_coords[1]) / 2.0],
        zoom_start=14,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )
    Fullscreen(
        position="topright",
        title="Mở toàn màn hình",
        title_cancel="Thoát toàn màn hình",
        force_separate_button=True,
    ).add_to(m)

    # Lớp 1 (dưới cùng): các điểm ngập lịch sử & điểm ngập tiêu biểu dọc tuyến (đã lọc thưa ~320m)
    # Vẽ trước mọi tuyến đường để không bao giờ che mất tuyến xanh nổi bật phía trên.
    if show_water:
        if flood_observations:
            all_route_pts = list(computation.shortest_path.coordinates) + list(computation.flood_aware_path.coordinates) + [
                tuple(orig_coords),
                tuple(dest_coords),
            ]
            min_lat = min(p[0] for p in all_route_pts) - 0.012
            max_lat = max(p[0] for p in all_route_pts) + 0.012
            min_lon = min(p[1] for p in all_route_pts) - 0.012
            max_lon = max(p[1] for p in all_route_pts) + 0.012
            for obs in flood_observations:
                try:
                    olat = float(obs.get("lat"))
                    olon = float(obs.get("lon"))
                except (TypeError, ValueError):
                    continue
                if not (min_lat <= olat <= max_lat and min_lon <= olon <= max_lon):
                    continue
                road_label = html.escape(str(obs.get("road_name") or "Điểm ngập ghi nhận"))
                seg_desc = html.escape(str(obs.get("segment_desc") or ""))
                typical_cm = float(obs.get("typical_depth_cm") or 0.0)
                max_cm = float(obs.get("max_depth_cm") or typical_cm or 0.0)
                ref_cm = typical_cm if typical_cm > 0.0 else max_cm
                if ref_cm > clearance_cm:
                    obs_fill = FLOOD_COLOR_OVER_HEX
                    obs_border = FLOOD_BORDER_OVER_HEX
                    obs_emoji = "🔴"
                    obs_tag = f"Vượt ngưỡng xe ({clearance_cm:.0f} cm)"
                elif ref_cm >= 1.0:
                    obs_fill = FLOOD_COLOR_UNDER_HEX
                    obs_border = FLOOD_BORDER_UNDER_HEX
                    obs_emoji = "🟡"
                    obs_tag = f"Dưới ngưỡng xe ({clearance_cm:.0f} cm)"
                else:
                    obs_fill = "#2F7EC1"
                    obs_border = "#1F5F99"
                    obs_emoji = "🔵"
                    obs_tag = "Khô ráo / Không ngập"
                folium.CircleMarker(
                    location=(olat, olon),
                    radius=5,
                    color=obs_border,
                    weight=1.5,
                    fill=True,
                    fill_color=obs_fill,
                    fill_opacity=0.72,
                    tooltip=f"{obs_emoji} Điểm ngập lịch sử: {road_label} (~{ref_cm:.0f} cm · {obs_tag})",
                    popup=(
                        f"<b>{obs_emoji} Điểm ngập lịch sử: {road_label}</b><br>"
                        f"{seg_desc}<br>"
                        f"Ngập thường gặp: ~{ref_cm:.0f} cm (tối đa ~{max_cm:.0f} cm) · {obs_tag}"
                    ),
                ).add_to(m)

        if selected_route in ("both", "shortest"):
            thinned_short = _thin_route_flood_points(
                profile_positions(computation.shortest_path),
                short_depths,
                min_depth_m=0.05,
                min_spacing_m=320.0,
            )
            for lat, lon, pt, depth_m in thinned_short:
                _add_flood_circle_marker(m, lat, lon, depth_m, clearance_m, pt.elevation_m, "trên tuyến ngắn nhất")

    if show_routes:
        # Lớp 2 (nằm dưới tuyến đề xuất): các phân đoạn của tuyến ngắn nhất
        if selected_route in ("both", "shortest") and len(computation.shortest_path.coordinates) >= 2:
            short_base_summary = _short_route_label(
                computation, rain_level=r_lvl, tide_level=t_lvl, vehicle_type=vehicle_type
            )
            for seg in segment_route_by_clearance(computation.shortest_path, short_depths, clearance_m):
                tier = seg["tier"]
                if tier == "over":
                    seg_color = FLOOD_COLOR_OVER_HEX
                    seg_weight = 6 if selected_route == "both" else 7
                    seg_opacity = 0.90
                    seg_dash = None
                    seg_tooltip = (
                        f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m) · "
                        f"Ngập vượt gầm xe (~{seg['max_depth_cm']:.0f} cm > {clearance_cm:.0f} cm)"
                    )
                elif tier == "under":
                    seg_color = FLOOD_COLOR_UNDER_HEX
                    seg_weight = 6 if selected_route == "both" else 7
                    seg_opacity = 0.88
                    seg_dash = "8, 6"
                    seg_tooltip = (
                        f"🟡 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m) · "
                        f"Ngập dưới gầm xe (~{seg['max_depth_cm']:.0f} cm ≤ {clearance_cm:.0f} cm)"
                    )
                else:
                    seg_color = ROUTE_DRY_SHORT_HEX
                    seg_weight = 4 if selected_route == "both" else 6
                    seg_opacity = 0.55 if selected_route == "both" else 0.80
                    seg_dash = "6, 6"
                    seg_tooltip = (
                        f"⚪ Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m) · "
                        f"Đoạn khô ráo ({short_base_summary})"
                    )
                folium.PolyLine(
                    seg["coords"],
                    color=seg_color,
                    weight=seg_weight,
                    opacity=seg_opacity,
                    dash_array=seg_dash,
                    tooltip=seg_tooltip,
                ).add_to(m)

        # Lớp 3 (nổi bật trên cùng): Tuyến đề xuất — lót màu phụ Vàng/Đỏ bên dưới, viền trắng tách lớp,
        # và vẽ nét Xanh lá đậm sáng (#16A34A) đè lên trên cùng.
        if selected_route in ("both", "safe") and len(computation.flood_aware_path.coordinates) >= 2:
            is_ref = getattr(computation, "route_status", RouteStatus.MEETS_THRESHOLD) == RouteStatus.REFERENCE_ONLY
            safe_badge = "Tham khảo" if is_ref else "Khuyến nghị ★"
            safe_summary = _safe_route_label(
                computation, rain_level=r_lvl, tide_level=t_lvl, vehicle_type=vehicle_type
            )
            for seg in segment_route_by_clearance(computation.flood_aware_path, safe_depths, clearance_m):
                if seg["tier"] == "under":
                    folium.PolyLine(
                        seg["coords"],
                        color=FLOOD_COLOR_UNDER_HEX,
                        weight=14,
                        opacity=0.85,
                        tooltip=(
                            f"🟡 Tuyến đề xuất · Có ngập dưới gầm xe (~{seg['max_depth_cm']:.0f} cm ≤ {clearance_cm:.0f} cm)"
                        ),
                    ).add_to(m)
                elif seg["tier"] == "over":
                    folium.PolyLine(
                        seg["coords"],
                        color=FLOOD_COLOR_OVER_HEX,
                        weight=13,
                        opacity=0.72,
                        tooltip=(
                            f"🔴 Tuyến tham khảo · Đoạn ngập vượt gầm xe (~{seg['max_depth_cm']:.0f} cm > {clearance_cm:.0f} cm)"
                        ),
                    ).add_to(m)
            folium.PolyLine(
                computation.flood_aware_path.coordinates,
                color="#FFFFFF",
                weight=10 if selected_route == "both" else 11,
                opacity=0.90,
            ).add_to(m)
            folium.PolyLine(
                computation.flood_aware_path.coordinates,
                color=ROUTE_SAFE_HEX,
                weight=7 if selected_route == "both" else 8,
                opacity=1.0,
                tooltip=(
                    f"🟢 Tuyến đề xuất ({computation.flood_aware_path.total_length_m:.0f}m - {safe_badge}) • "
                    f"{safe_summary}"
                ),
            ).add_to(m)

    folium.Marker(
        orig_coords,
        tooltip=f"📍 Điểm đi: {safe_orig}",
        popup=f"<b>Điểm đi:</b> {safe_orig}",
        icon=folium.Icon(color="cadetblue", icon="record"),
    ).add_to(m)
    folium.Marker(
        dest_coords,
        tooltip=f"🏁 Điểm đến: {safe_dest}",
        popup=f"<b>Điểm đến:</b> {safe_dest}",
        icon=folium.Icon(color="red", icon="flag"),
    ).add_to(m)

    fit_pts = (
        list(computation.shortest_path.coordinates)
        + list(computation.flood_aware_path.coordinates)
        + [tuple(orig_coords), tuple(dest_coords)]
    )
    if len(fit_pts) >= 2:
        min_lat = min(p[0] for p in fit_pts)
        max_lat = max(p[0] for p in fit_pts)
        min_lon = min(p[1] for p in fit_pts)
        max_lon = max(p[1] for p in fit_pts)
        if abs(max_lat - min_lat) > 1e-6 or abs(max_lon - min_lon) > 1e-6:
            m.fit_bounds([[min_lat, min_lon], [max_lat, max_lon]], padding=(28, 28))

    dynamic_key = (
        f"map2d_{orig_coords[0]:.5f}_{orig_coords[1]:.5f}_"
        f"{dest_coords[0]:.5f}_{dest_coords[1]:.5f}_"
        f"{computation.shortest_path.total_length_m:.0f}_"
        f"{computation.flood_aware_path.total_length_m:.0f}_"
        f"{show_water}_{show_routes}_{selected_route}_{vehicle_type.value}_{map_height}"
    )
    _render_folium_component(m, height=map_height, map_key=dynamic_key)
    render_flood_depth_scale_bar(vehicle_type=vehicle_type)


def _overview_popup(point: Any) -> str:
    extra = (
        f'<div style="color:#5B6573;margin-top:2px;">Phạm vi ảnh hưởng: ~{point.radius_m:.0f} m</div>'
        if getattr(point, "kind", "") == "history" and getattr(point, "radius_m", 0) > 0
        else ""
    )
    body = "".join(f"<div>{html.escape(line)}</div>" for line in point.lines)
    return f'<div style="font-size:13px; min-width:200px;"><b>{html.escape(point.title)}</b>{body}{extra}</div>'


def add_flood_overview_layers(m: folium.Map, overview: Any) -> None:
    """Hai lớp bật/tắt được: nơi hay ngập (chấm màu gọn) và báo ngập 24 giờ qua (chấm lớn viền trắng)."""
    history_layer = folium.FeatureGroup(name="Nơi hay ngập (2022–2026)", show=True)
    for p in overview.history:
        folium.CircleMarker(
            location=(p.lat, p.lon), radius=6, color="#FFFFFF", weight=1.5, opacity=0.95,
            fill=True, fill_color=p.color, fill_opacity=0.84,
            tooltip=html.escape(p.title), popup=folium.Popup(_overview_popup(p), max_width=320),
        ).add_to(history_layer)
    history_layer.add_to(m)
    report_layer = folium.FeatureGroup(name="Báo ngập 24 giờ qua", show=True)
    for p in overview.reports:
        folium.CircleMarker(
            location=(p.lat, p.lon), radius=8, color="#FFFFFF", weight=2.5, opacity=1.0,
            fill=True, fill_color=p.color, fill_opacity=0.96,
            tooltip=html.escape(f"{p.title} · {p.lines[0]}"), popup=folium.Popup(_overview_popup(p), max_width=320),
        ).add_to(report_layer)
    report_layer.add_to(m)


def _landmark_pill_icon(short_label: str, dot_hex: str, is_dark: bool = False) -> folium.DivIcon:
    """Nhãn mốc địa điểm dạng pill nhỏ gọn, không che tên đường hay đè lên nhau."""
    bg = "rgba(24, 32, 43, 0.92)" if is_dark else "rgba(255, 255, 255, 0.92)"
    fg = "#F1F5F9" if is_dark else "#1B2430"
    border = "rgba(148, 163, 184, 0.35)" if is_dark else "rgba(31, 95, 153, 0.28)"
    badge_html = (
        f'<div style="display:inline-flex;align-items:center;gap:5px;'
        f'background:{bg};color:{fg};border:1px solid {border};border-radius:999px;'
        f'padding:2px 8px;font-size:11px;font-weight:600;line-height:1.35;white-space:nowrap;'
        f'box-shadow:0 2px 6px rgba(15,23,42,0.14);backdrop-filter:blur(4px);">'
        f'<span style="width:7px;height:7px;border-radius:50%;background:{dot_hex};'
        f'display:inline-block;flex-shrink:0;"></span>'
        f'<span>{html.escape(short_label)}</span></div>'
    )
    return folium.DivIcon(html=badge_html, icon_size=(0, 0), icon_anchor=(6, 11))


def render_default_support_map(
    map_height: int = 580,
    overview: Any = None,
    vehicle_type: Optional[VehicleType] = None,
) -> None:
    """Bản đồ khi chưa tìm đường (Quận 7, Quận 8, Nhà Bè): nền tối giản, điểm mốc gọn và lớp tình hình ngập."""
    m_default = folium.Map(location=[10.7365, 106.7025], zoom_start=13, tiles=None)
    # control=False: lớp nền không hiện trong bảng bật/tắt lớp (trước đó hiện nguyên địa chỉ ảnh nền "https://mt1…")
    folium.TileLayer(
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
        name="Bản đồ",
        control=False,
    ).add_to(m_default)
    if not st.session_state.get("ui_dark_mode", False):
        m_default.get_root().header.add_child(folium.Element(
            "<style>.leaflet-tile-pane { filter: saturate(0.68) contrast(0.96) brightness(1.02); }</style>"
        ))
    Fullscreen(
        position="topright",
        title="Mở toàn màn hình",
        title_cancel="Thoát toàn màn hình",
        force_separate_button=True,
    ).add_to(m_default)
    is_dark = bool(st.session_state.get("ui_dark_mode", False))
    landmarks = [
        ("Lotte Mart Quận 7", "Lotte Mart Q7", (10.7420, 106.7012), "#1F5F99"),
        ("ĐH Tôn Đức Thắng (TDTU)", "ĐH TDTU", (10.7325, 106.6992), "#2A7F52"),
        ("ĐH RMIT Việt Nam", "ĐH RMIT", (10.7295, 106.6945), "#6E56CF"),
        ("Crescent Mall (Phú Mỹ Hưng)", "Crescent Mall", (10.7290, 106.7215), "#C47B2B"),
        ("Cầu Kênh Tẻ", "Cầu Kênh Tẻ", (10.7485, 106.7018), "#C8382E"),
        ("Cầu Phú Mỹ", "Cầu Phú Mỹ", (10.7412, 106.7425), "#2F7EC1"),
    ]
    landmark_layer = folium.FeatureGroup(name="Địa điểm mẫu", show=True)
    for full_name, short_label, coords, dot_hex in landmarks:
        folium.Marker(
            coords,
            tooltip=full_name,
            popup=f"<b>{html.escape(full_name)}</b>",
            icon=_landmark_pill_icon(short_label, dot_hex, is_dark=is_dark),
        ).add_to(landmark_layer)
    landmark_layer.add_to(m_default)
    if overview is not None:
        add_flood_overview_layers(m_default, overview)
        folium.LayerControl(position="topleft", collapsed=True).add_to(m_default)
    veh_tag = vehicle_type.value if vehicle_type is not None else "default"
    map_key = "folium_map" if overview is None else f"folium_overview_{len(overview.history)}_{len(overview.reports)}_{veh_tag}"
    _render_folium_component(m_default, height=map_height, map_key=map_key)
    render_flood_depth_scale_bar(vehicle_type=vehicle_type)
    if overview is not None:
        st.caption(overview.caption())


def render_3d_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
    show_water: bool = True,
    show_buildings: bool = True,
    show_routes: bool = True,
    selected_route: str = "both",
    terrain_mode: bool = False,
    map_height: int = 580,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    water_surface_m: Optional[float] = None,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
) -> None:
    """
    Hiển thị Bản đồ 3D Đa Tầng:
    - Tính độ sâu cột nước từ điều kiện mưa/triều thực tế (tránh hiển thị ngập giả khi trời khô).
    - Tuyến an toàn nét xanh lá dày (`width_min_pixels=9`), tuyến nguy hiểm đỏ `#C8382E` (`width_min_pixels=5`).
    - Nhãn công trình/khu phố chỉ hiển thị gọn qua tooltip khi trỏ chuột hoặc zoom gần.
    """
    dem_height = max(380, map_height - 100) if map_height > 580 else 380
    if terrain_mode:
        themed_plotly_chart(
            _build_3d_terrain_surface_figure(
                computation,
                origin_name,
                dest_name,
                water_surface_m=water_surface_m,
                rain_level=rain_level,
                tide_level=tide_level,
                show_water=show_water,
                show_routes=show_routes,
                selected_route=selected_route,
                height=dem_height,
            ),
            alt="Mô hình địa hình 3D dọc tuyến đường đã chọn.",
            width="stretch",
            config={"displayModeBar": False},
        )
        render_flood_depth_scale_bar(vehicle_type=vehicle_type)
        return

    try:
        import pydeck as pdk
    except ImportError:
        themed_plotly_chart(
            _build_3d_terrain_surface_figure(
                computation,
                origin_name,
                dest_name,
                water_surface_m=water_surface_m,
                rain_level=rain_level,
                tide_level=tide_level,
                show_water=show_water,
                show_routes=show_routes,
                selected_route=selected_route,
                height=dem_height,
            ),
            alt="Mô hình địa hình 3D dọc tuyến đường đã chọn.",
            width="stretch",
            config={"displayModeBar": False},
        )
        render_flood_depth_scale_bar(vehicle_type=vehicle_type)
        return

    short_coords = computation.shortest_path.coordinates
    safe_coords = computation.flood_aware_path.coordinates
    r_lvl, t_lvl = resolve_route_hydrology(computation, rain_level, tide_level)
    use_recorded = rain_level is None and tide_level is None
    clearance_m = vehicle_type.safe_clearance_m
    clearance_cm = clearance_m * 100.0
    is_ref_only = getattr(computation, "route_status", RouteStatus.MEETS_THRESHOLD) == RouteStatus.REFERENCE_ONLY
    safe_depths = profile_point_water_depths_m(
        computation.flood_aware_path, r_lvl, t_lvl, use_recorded_edge_depths=use_recorded
    )
    short_depths = profile_point_water_depths_m(
        computation.shortest_path, r_lvl, t_lvl, use_recorded_edge_depths=use_recorded
    )

    active_layers = []

    if show_buildings:
        urban_buildings = []
        highrise_landmarks = [
            ("🏢 Lotte Mart & Sunrise City", 10.7422, 106.7018, 95, [47, 126, 193, 195], 0.00055),
            ("🏢 KDC Him Lam", 10.7448, 106.7008, 75, [47, 126, 193, 185], 0.00050),
            ("🏢 ĐH Tôn Đức Thắng", 10.7328, 106.6986, 55, [43, 123, 185, 195], 0.00055),
            ("🏢 ĐH RMIT Việt Nam", 10.7292, 106.6940, 48, [43, 123, 185, 190], 0.00055),
            ("🏢 SC VivoCity", 10.7302, 106.7038, 88, [47, 126, 193, 195], 0.00060),
            ("🏢 Crescent Mall", 10.7294, 106.7210, 92, [47, 126, 193, 195], 0.00060),
            ("🏢 Chung cư Tạ Quang Bửu", 10.7396, 106.6752, 82, [47, 126, 193, 190], 0.00055),
            ("🏢 HAGL Lê Văn Lương", 10.7362, 106.6952, 85, [47, 126, 193, 190], 0.00050),
        ]
        for b_name, blat, blon, b_height, b_color, b_size in highrise_landmarks:
            urban_buildings.append(
                {
                    "name": b_name,
                    "label": f"Chiều cao: ~{b_height}m",
                    "polygon": _make_rect_polygon(blat, blon, b_size, b_size),
                    "height": b_height,
                    "color": b_color,
                }
            )

        all_route_pts = short_coords[::3] + safe_coords[::3]
        for idx, (rlat, rlon) in enumerate(all_route_pts):
            offset_lat = 0.00065 if idx % 2 == 0 else -0.00065
            offset_lon = 0.00065 if idx % 3 == 0 else -0.00065
            house_h = 9 + (idx % 3) * 3
            urban_buildings.append(
                {
                    "name": "🏠 Nhà phố dân cư",
                    "label": f"Cao ~{house_h}m",
                    "polygon": _make_rect_polygon(rlat + offset_lat, rlon + offset_lon, 0.00026, 0.00026),
                    "height": house_h,
                    "color": [140, 147, 156, 145],
                }
            )

        buildings_layer = pdk.Layer(
            "PolygonLayer",
            data=urban_buildings,
            get_polygon="polygon",
            get_elevation="height",
            elevation_scale=1,
            extruded=True,
            wireframe=True,
            get_fill_color="color",
            get_line_color=[255, 255, 255, 70],
            pickable=True,
        )
        active_layers.append(buildings_layer)

    if show_water:
        road_terrain_blocks = []
        for idx, (lat, lon, pt) in enumerate(profile_positions(computation.flood_aware_path)):
            pt_depth_m = safe_depths[idx] if idx < len(safe_depths) else estimate_route_water_depth_m(pt.sink_depth_m, r_lvl, t_lvl)
            pt_depth_cm = round(pt_depth_m * 100.0, 0)
            if pt_depth_m > clearance_m:
                block_name = f"🔴 Tuyến tham khảo • Ngập ~{pt_depth_cm:.0f}cm (vượt gầm xe)"
                block_label = f"Cao độ: {pt.elevation_m:.2f}m • Vượt ngưỡng xe {clearance_cm:.0f}cm"
                block_color = FLOOD_COL_OVER_RGBA
            elif pt_depth_m >= FLOOD_MIN_VISIBLE_DEPTH_M:
                block_name = f"🟡 Ngập dưới gầm xe ~{pt_depth_cm:.0f}cm (P_safe)"
                block_label = f"Cao độ: {pt.elevation_m:.2f}m • Dưới ngưỡng xe {clearance_cm:.0f}cm"
                block_color = FLOOD_COL_UNDER_RGBA
            elif is_ref_only:
                block_name = "🟢 Tuyến tham khảo khô ráo (P_safe)"
                block_label = f"Cao độ: {pt.elevation_m:.2f}m • Khô ráo (0 cm)"
                block_color = [22, 163, 74, 190]
            else:
                block_name = "🟢 Cốt nền cao khô ráo (P_safe)"
                block_label = f"Cao độ: {pt.elevation_m:.2f}m • Khô ráo (0 cm)"
                block_color = [22, 163, 74, 190]
            road_terrain_blocks.append(
                {
                    "name": block_name,
                    "label": block_label,
                    "lon": lon,
                    "lat": lat,
                    "height": 12.0,
                    "color": block_color,
                }
            )

        flood_water_columns = []
        thinned_short_3d = _thin_route_flood_points(
            profile_positions(computation.shortest_path),
            short_depths,
            min_depth_m=0.05,
            min_spacing_m=320.0,
        )
        for lat, lon, pt, pt_depth_m in thinned_short_3d:
            depth_cm = round(pt_depth_m * 100.0, 0)
            is_over = pt_depth_m > clearance_m
            col_color = FLOOD_COL_OVER_RGBA if is_over else FLOOD_COL_UNDER_RGBA
            severity = f"Vượt ngưỡng xe ({clearance_cm:.0f} cm)" if is_over else f"Dưới ngưỡng xe ({clearance_cm:.0f} cm)"
            flood_water_columns.append(
                {
                    "name": f"{'🟥 Ngập vượt gầm xe' if is_over else '🟨 Ngập dưới gầm xe'} ~{depth_cm:.0f} cm (P_short)",
                    "label": f"Cao độ: {pt.elevation_m:.2f}m • {severity}",
                    "lon": lon,
                    "lat": lat,
                    "height": max(24.0, pt_depth_m * 95.0),
                    "color": col_color,
                }
            )

        safe_roadbed_layer = pdk.Layer(
            "ColumnLayer",
            data=road_terrain_blocks,
            get_position=["lon", "lat"],
            get_elevation="height",
            elevation_scale=1,
            radius=14,
            get_fill_color="color",
            pickable=True,
            extruded=True,
        )
        flood_col_layer = pdk.Layer(
            "ColumnLayer",
            data=flood_water_columns,
            get_position=["lon", "lat"],
            get_elevation="height",
            elevation_scale=1,
            radius=28,
            get_fill_color="color",
            pickable=True,
            extruded=True,
        )
        active_layers.extend([safe_roadbed_layer, flood_col_layer])

    if show_routes:
        safe_path_lonlat = [[lon, lat] for lat, lon in safe_coords]

        if selected_route in ("both", "shortest"):
            short_base_summary = _short_route_label(
                computation, rain_level=r_lvl, tide_level=t_lvl, vehicle_type=vehicle_type
            )
            short_segments_data = []
            for seg in segment_route_by_clearance(computation.shortest_path, short_depths, clearance_m):
                tier = seg["tier"]
                if tier == "over":
                    s_name = f"🔴 Tuyến ngắn nhất · Ngập vượt gầm xe (~{seg['max_depth_cm']:.0f} cm)"
                    s_label = f"Vượt ngưỡng xe {clearance_cm:.0f} cm"
                    s_color = FLOOD_COLOR_OVER_RGBA
                elif tier == "under":
                    s_name = f"🟡 Tuyến ngắn nhất · Ngập dưới gầm xe (~{seg['max_depth_cm']:.0f} cm)"
                    s_label = f"Dưới ngưỡng xe {clearance_cm:.0f} cm"
                    s_color = FLOOD_COLOR_UNDER_RGBA
                else:
                    s_name = f"⚪ Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m)"
                    s_label = f"Đoạn khô ráo · {short_base_summary}"
                    s_color = ROUTE_DRY_SHORT_RGBA
                short_segments_data.append(
                    {
                        "name": s_name,
                        "label": s_label,
                        "path": [[lon, lat] for lat, lon in seg["coords"]],
                        "color": s_color,
                    }
                )
            short_layer = pdk.Layer(
                "PathLayer",
                data=short_segments_data,
                get_path="path",
                get_color="color",
                width_scale=8,
                width_min_pixels=5,
                joint_rounded=True,
                cap_rounded=True,
                pickable=True,
            )
            active_layers.append(short_layer)

        if selected_route in ("both", "safe"):
            # Vẽ lớp màu phụ Vàng/Đỏ nằm DƯỚI trước, rồi mới vẽ tuyến Xanh lá nổi bật lên TRÊN CÙNG.
            safe_underlay_data = []
            for seg in segment_route_by_clearance(computation.flood_aware_path, safe_depths, clearance_m):
                if seg["tier"] == "under":
                    safe_underlay_data.append(
                        {
                            "name": f"🟡 Tuyến đề xuất · Ngập dưới gầm xe (~{seg['max_depth_cm']:.0f} cm)",
                            "label": f"Dưới ngưỡng xe {clearance_cm:.0f} cm",
                            "path": [[lon, lat] for lat, lon in seg["coords"]],
                            "color": [234, 179, 8, 215],
                        }
                    )
                elif seg["tier"] == "over":
                    safe_underlay_data.append(
                        {
                            "name": f"🔴 Tuyến tham khảo · Ngập vượt gầm xe (~{seg['max_depth_cm']:.0f} cm)",
                            "label": f"Vượt ngưỡng xe {clearance_cm:.0f} cm",
                            "path": [[lon, lat] for lat, lon in seg["coords"]],
                            "color": [200, 56, 46, 185],
                        }
                    )
            if safe_underlay_data:
                active_layers.append(
                    pdk.Layer(
                        "PathLayer",
                        data=safe_underlay_data,
                        get_path="path",
                        get_color="color",
                        width_scale=16,
                        width_min_pixels=13,
                        joint_rounded=True,
                        cap_rounded=True,
                        pickable=True,
                    )
                )

            safe_badge = "Tham khảo" if is_ref_only else "Khuyến nghị ★"
            safe_layer = pdk.Layer(
                "PathLayer",
                data=[
                    {
                        "name": f"🟢 Tuyến đề xuất ({computation.flood_aware_path.total_length_m:.0f}m - {safe_badge})",
                        "label": _safe_route_label(
                            computation, rain_level=r_lvl, tide_level=t_lvl, vehicle_type=vehicle_type
                        ),
                        "path": safe_path_lonlat,
                        "color": ROUTE_SAFE_RGBA,
                    }
                ],
                get_path="path",
                get_color="color",
                width_scale=10,
                width_min_pixels=8,
                joint_rounded=True,
                cap_rounded=True,
                pickable=True,
            )
            active_layers.append(safe_layer)

    beacons = [
        {"name": f"📍 Điểm đi: {origin_name}", "label": "Điểm bắt đầu", "lon": orig_coords[1], "lat": orig_coords[0], "height": 120, "color": [31, 95, 153, 255]},
        {"name": f"🏁 Điểm đến: {dest_name}", "label": "Điểm kết thúc", "lon": dest_coords[1], "lat": dest_coords[0], "height": 120, "color": [200, 56, 46, 255]},
    ]
    beacon_layer = pdk.Layer(
        "ColumnLayer",
        data=beacons,
        get_position=["lon", "lat"],
        get_elevation="height",
        elevation_scale=1,
        radius=28,
        get_fill_color="color",
        pickable=True,
        extruded=True,
    )
    active_layers.append(beacon_layer)

    fit = fit_view_state(
        list(short_coords) + list(safe_coords) + [tuple(orig_coords), tuple(dest_coords)],
        map_height=map_height,
    )
    view_state = pdk.ViewState(**fit)

    deck = pdk.Deck(
        layers=active_layers,
        initial_view_state=view_state,
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-nolabels-gl-style/style.json",
        tooltip={"text": "{name}\n{label}"},
    )
    screen_reader_text("Bản đồ đô thị 3D: tuyến ngắn nhất và tuyến tránh ngập, màu theo độ sâu ngập ước tính.")
    st.pydeck_chart(deck, width="stretch", height=map_height)
    render_flood_depth_scale_bar(vehicle_type=vehicle_type)
