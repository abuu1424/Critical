"""
src/ui/maps.py
Module hiển thị bản đồ không gian 2D (Folium) và 3D (PyDeck Urban Digital Twin / Plotly DEM).
Giai đoạn 3:
- Chiều cao bản đồ lớn (`calc(100vh - header)` ~ 580-760px) kèm chế độ Toàn màn hình.
- Tuyến an toàn nét xanh lá dày nổi bật (`weight=9` / `width_min_pixels=9`), tuyến nguy hiểm đỏ `#C8382E`.
- Thanh chú giải độ sâu ngập gom gọn thành 1 thanh nhỏ nổi ở góc dưới bản đồ (`.map-floating-legend`).
"""

import math
from typing import List, Optional, Sequence, Tuple
import folium
from folium.plugins import Fullscreen
import streamlit as st

try:
    from streamlit_folium import st_folium
except ImportError:
    st_folium = None

from src.schemas.pipeline_schemas import ComputationResult
from src.ui.charts import _build_3d_terrain_surface_figure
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
        raw_html = m._repr_html_()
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



def _routes_identical(computation) -> bool:
    """Tuyến ngắn nhất trùng tuyến an toàn (cùng chuỗi nút hoặc chênh dưới 1 m)."""
    try:
        sp, fp = computation.shortest_path, computation.flood_aware_path
        return list(getattr(sp, "node_ids", None) or [None]) == list(getattr(fp, "node_ids", None) or []) or abs(sp.total_length_m - fp.total_length_m) < 1.0
    except Exception:
        return False


def _short_route_label(computation) -> str:
    """Nhãn tuyến ngắn nhất: độ trũng mặt đường (không phải độ sâu nước), chỉ ghi "Nguy hiểm" khi thật sự trũng."""
    sink_cm = computation.shortest_path.max_sink_depth_m * 100.0
    tag = " • Nguy hiểm" if sink_cm >= 30.0 else (" • Cần chú ý" if sink_cm >= 10.0 else "")
    return f"Trũng sâu nhất ~{sink_cm:.0f}cm (ước tính){tag}"


def _safe_route_label(computation) -> str:
    if _routes_identical(computation):
        return "Trùng tuyến ngắn nhất • Không cần đi vòng"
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


def render_flood_depth_scale_bar() -> None:
    """
    Hiển thị thanh chú giải Độ sâu ngập ước tính (cm) dạng thanh nhỏ gọn nằm góc dưới bản đồ (.map-floating-legend).
    """
    st.markdown(
        '<div class="map-floating-legend-wrap">'
        '<div class="map-floating-legend">'
        '<span class="map-legend-title" title="Ước tính từ địa hình, mưa và triều; không phải số đo cảm biến">📐 Độ sâu ngập (ước tính):</span>'
        '<span class="badge-risk-safe">🟦 &lt;10cm An toàn</span>'
        '<span class="badge-risk-low">🟨 10–30cm Nhẹ</span>'
        '<span class="badge-risk-mid">🟧 30–100cm Cảnh báo</span>'
        '<span class="badge-risk-high">🟥 &gt;100cm Nguy hiểm</span>'
        '</div>'
        '</div>',
        unsafe_allow_html=True,
    )


def render_2d_route_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
    show_routes: bool = True,
    selected_route: str = "both",
    map_height: int = 580,
) -> None:
    """
    Hiển thị Bản đồ Lộ trình 2D tương tác kèm nút Toàn màn hình.
    Đường vẽ lộ trình bám sát hình học tim đường từ `p_snap` đầu tiên đến `p_snap` cuối.
    """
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

    if show_routes:
        if selected_route in ("both", "shortest") and len(computation.shortest_path.coordinates) >= 2:
            folium.PolyLine(
                computation.shortest_path.coordinates,
                color="#C8382E",
                weight=5 if selected_route == "both" else 7,
                opacity=0.82 if selected_route == "both" else 0.95,
                dash_array="8, 8",
                tooltip=(
                    f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m - "
                    f"{_short_route_label(computation)})"
                ),
            ).add_to(m)

        if selected_route in ("both", "safe") and len(computation.flood_aware_path.coordinates) >= 2:
            folium.PolyLine(
                computation.flood_aware_path.coordinates,
                color="#2A7F52",
                weight=9 if selected_route == "both" else 10,
                opacity=0.98,
                tooltip=(
                    f"🟢 Tuyến an toàn ({computation.flood_aware_path.total_length_m:.0f}m - Khuyến nghị ★) • "
                    f"{_safe_route_label(computation)}"
                ),
            ).add_to(m)

    folium.Marker(
        orig_coords,
        tooltip=f"📍 Điểm đi: {origin_name}",
        popup=f"<b>Điểm đi:</b> {origin_name}",
        icon=folium.Icon(color="cadetblue", icon="record"),
    ).add_to(m)
    folium.Marker(
        dest_coords,
        tooltip=f"🏁 Điểm đến: {dest_name}",
        popup=f"<b>Điểm đến:</b> {dest_name}",
        icon=folium.Icon(color="red", icon="flag"),
    ).add_to(m)
    dynamic_key = (
        f"map2d_{orig_coords[0]:.5f}_{orig_coords[1]:.5f}_"
        f"{dest_coords[0]:.5f}_{dest_coords[1]:.5f}_"
        f"{computation.shortest_path.total_length_m:.0f}_"
        f"{computation.flood_aware_path.total_length_m:.0f}_"
        f"{show_routes}_{selected_route}_{map_height}"
    )
    _render_folium_component(m, height=map_height, map_key=dynamic_key)
    render_flood_depth_scale_bar()


def render_default_support_map(map_height: int = 580) -> None:
    """Hiển thị Bản đồ Khu vực Hỗ trợ mặc định (Quận 7, Quận 8, Nhà Bè) kèm nút Toàn màn hình."""
    m_default = folium.Map(
        location=[10.7365, 106.7025],
        zoom_start=13,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )
    Fullscreen(
        position="topright",
        title="Mở toàn màn hình",
        title_cancel="Thoát toàn màn hình",
        force_separate_button=True,
    ).add_to(m_default)
    landmarks = [
        ("Lotte Mart Quận 7", (10.7420, 106.7012), "cadetblue"),
        ("ĐH Tôn Đức Thắng (TDTU)", (10.7325, 106.6992), "green"),
        ("ĐH RMIT Việt Nam", (10.7295, 106.6945), "purple"),
        ("Crescent Mall (Phú Mỹ Hưng)", (10.7290, 106.7215), "orange"),
        ("Cầu Kênh Tẻ", (10.7485, 106.7018), "red"),
        ("Cầu Phú Mỹ", (10.7412, 106.7425), "blue"),
    ]
    for name, coords, color in landmarks:
        folium.Marker(
            coords,
            tooltip=f"📍 {name}",
            popup=f"<b>{name}</b>",
            icon=folium.Icon(color=color, icon="info-sign"),
        ).add_to(m_default)
    _render_folium_component(m_default, height=map_height)
    render_flood_depth_scale_bar()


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
) -> None:
    """
    Hiển thị Bản đồ 3D Đa Tầng:
    - Tuyến an toàn nét xanh lá dày (`width_min_pixels=9`), tuyến nguy hiểm đỏ `#C8382E` (`width_min_pixels=5`).
    - Nhãn công trình/khu phố chỉ hiển thị gọn qua tooltip khi trỏ chuột hoặc zoom gần.
    """
    if terrain_mode:
        themed_plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            alt="Mô hình địa hình 3D dọc tuyến đường đã chọn.",
            width="stretch",
            config={"displayModeBar": False},
        )
        render_flood_depth_scale_bar()
        return

    try:
        import pydeck as pdk
    except ImportError:
        themed_plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            alt="Mô hình địa hình 3D dọc tuyến đường đã chọn.",
            width="stretch",
            config={"displayModeBar": False},
        )
        render_flood_depth_scale_bar()
        return

    short_coords = computation.shortest_path.coordinates
    safe_coords = computation.flood_aware_path.coordinates
    short_profiles = computation.shortest_path.elevation_profile
    safe_profiles = computation.flood_aware_path.elevation_profile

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
        for lat, lon, pt in profile_positions(computation.flood_aware_path):
            road_terrain_blocks.append(
                {
                    "name": "🟢 Cốt nền cao an toàn (P_safe)",
                    "label": f"Cao độ: {pt.elevation_m:.2f}m (< 10cm)",
                    "lon": lon,
                    "lat": lat,
                    "height": 12.0,
                    "color": [47, 126, 193, 195],
                }
            )

        flood_water_columns = []
        for lat, lon, pt in profile_positions(computation.shortest_path):
            depth_cm = round(pt.sink_depth_m * 100.0, 0)
            if pt.sink_depth_m >= 0.3:
                col_color = [200, 56, 46, 215] if depth_cm >= 100 else [221, 122, 43, 205]
                flood_water_columns.append(
                    {
                        "name": f"🟥 Ngập sâu ~{depth_cm:.0f} cm (P_short)",
                        "label": f"Cao độ: {pt.elevation_m:.2f}m • Nguy hiểm",
                        "lon": lon,
                        "lat": lat,
                        "height": max(24.0, pt.sink_depth_m * 42.0),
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
        short_path_lonlat = [[lon, lat] for lat, lon in short_coords]
        safe_path_lonlat = [[lon, lat] for lat, lon in safe_coords]

        if selected_route in ("both", "shortest"):
            short_layer = pdk.Layer(
                "PathLayer",
                data=[
                    {
                        "name": f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m)",
                        "label": _short_route_label(computation),
                        "path": short_path_lonlat,
                        "color": [200, 56, 46, 235],
                    }
                ],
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
            safe_layer = pdk.Layer(
                "PathLayer",
                data=[
                    {
                        "name": f"🟢 Tuyến an toàn ({computation.flood_aware_path.total_length_m:.0f}m - Khuyến nghị ★)",
                        "label": _safe_route_label(computation),
                        "path": safe_path_lonlat,
                        "color": [42, 127, 82, 255],
                    }
                ],
                get_path="path",
                get_color="color",
                width_scale=12,
                width_min_pixels=9,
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
    render_flood_depth_scale_bar()
