"""
src/ui/maps.py
Module hiển thị bản đồ không gian 2D (Folium Google Maps) và 3D (PyDeck Urban Digital Twin / Plotly DEM).
Hỗ trợ đầy đủ bộ điều khiển Lớp bản đồ (Hiển thị mực nước, Hiển thị tòa nhà, Hiển thị tuyến đường)
và Thang màu Độ sâu ngập ước tính (cm) chuẩn thiết kế Modern GIS SaaS.
"""

from typing import List, Tuple
import folium
import streamlit as st

try:
    from streamlit_folium import st_folium
except ImportError:
    st_folium = None

try:
    import streamlit.components.v1 as st_components
except ImportError:
    st_components = None

from src.schemas.pipeline_schemas import ComputationResult
from src.ui.charts import _build_3d_terrain_surface_figure
from src.ui.route_presentation import route_presentation


def _render_folium_component(m: folium.Map, height: int = 430, map_key: str = "folium_map") -> None:
    """
    Hiển thị bản đồ Folium tức thì qua st_components.html để luôn cập nhật ngay lập tức
    khi người dùng đang ở tab Bản đồ 2D và bấm Tìm đường mới (không bị kẹt cache của st_folium).
    """
    if st_components is not None:
        st_components.html(m._repr_html_(), height=height, scrolling=False)
    elif st_folium is not None:
        st_folium(m, use_container_width=True, height=height, returned_objects=[], key=map_key)
    else:
        st.write("Bản đồ Folium đã được khởi tạo.")


def _make_rect_polygon(lat: float, lon: float, dlat: float, dlon: float) -> List[List[float]]:
    """Tạo đa giác 4 đỉnh [lon, lat] cho khối tòa nhà 3D hoặc đoạn đường 3D."""
    return [
        [lon - dlon, lat - dlat],
        [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat],
        [lon - dlon, lat + dlat],
    ]


def render_flood_depth_scale_bar() -> None:
    """Hiển thị thanh chú giải Độ sâu ngập ước tính (cm) bên dưới khu vực bản đồ."""
    st.markdown(
        """
        <div class="depth-scale-bar">
            <div style="font-weight:700; color:#102A43;">
                📐 Độ sâu ngập ước tính (cm):
            </div>
            <div class="depth-swatches">
                <span class="depth-chip" style="background:#E0F2FE; color:#0369A1; border:1px solid #BAE6FD;">0 – 10 cm (Ngập nông)</span>
                <span class="depth-chip" style="background:#BAE6FD; color:#075985; border:1px solid #7DD3FC;">10 – 30 cm (Ngập nhẹ)</span>
                <span class="depth-chip" style="background:#FEF08A; color:#854D0E; border:1px solid #FDE047;">30 – 50 cm (Cảnh báo)</span>
                <span class="depth-chip" style="background:#FED7AA; color:#9A3412; border:1px solid #FDBA74;">50 – 100 cm (Ngập gầm)</span>
                <span class="depth-chip" style="background:#FECACA; color:#991B1B; border:1px solid #FCA5A5;">&gt; 100 cm (Ngập sâu nguy hiểm)</span>
            </div>
        </div>
        """,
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
) -> None:
    """Hiển thị Bản đồ Lộ trình 2D tương tác trên nền Google Maps."""
    presentation = route_presentation(computation)
    if not presentation.can_navigate:
        st.warning(presentation.message)
    m = folium.Map(
        location=[(orig_coords[0] + dest_coords[0]) / 2.0, (orig_coords[1] + dest_coords[1]) / 2.0],
        zoom_start=14,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )

    if show_routes:
        if selected_route in ("both", "shortest"):
            folium.PolyLine(
                computation.shortest_path.coordinates,
                color="#EF4444",
                weight=6 if selected_route == "both" else 8,
                opacity=0.85 if selected_route == "both" else 1.0,
                dash_array="8, 8",
                tooltip=(
                    f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m - "
                    f"Độ trũng mô hình ~{computation.shortest_path.max_sink_depth_m*100:.0f}cm)"
                ),
            ).add_to(m)

        if selected_route in ("both", "safe"):
            folium.PolyLine(
                computation.flood_aware_path.coordinates,
                color=presentation.color,
                weight=7 if selected_route == "both" else 9,
                opacity=0.95,
                tooltip=f"{presentation.label} ({computation.flood_aware_path.total_length_m:.0f}m)",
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
        f"{show_routes}_{selected_route}_{presentation.color}"
    )
    _render_folium_component(m, height=440, map_key=dynamic_key)
    render_flood_depth_scale_bar()


def render_default_support_map() -> None:
    """Hiển thị Bản đồ Khu vực Hỗ trợ mặc định (Quận 7, Quận 8, Nhà Bè) kèm các điểm mốc chính."""
    m_default = folium.Map(
        location=[10.7365, 106.7025],
        zoom_start=13,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )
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
    _render_folium_component(m_default, height=440)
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
) -> None:
    """
    Hiển thị Bản đồ 3D Đa Tầng:
    - Chế độ mặc định (PyDeck 3D Urban Digital Twin): Tòa nhà, Cột độ sâu ngập theo thang màu, Tuyến ngắn nhất (Đỏ) & Tuyến an toàn (Xanh lá).
    - Chế độ Địa hình DEM 3D (Plotly 3D Topographic Terrain Surface): Bề mặt địa hình lòng chảo.
    """
    presentation = route_presentation(computation)
    if not presentation.can_navigate:
        st.warning(presentation.message)
    if terrain_mode:
        st.plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            use_container_width=True,
        )
        render_flood_depth_scale_bar()
        return

    try:
        import pydeck as pdk
    except ImportError:
        st.plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            use_container_width=True,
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
            ("🏢 Lotte Mart & Sunrise City Towers (Cao ốc 35 tầng)", 10.7422, 106.7018, 95, [56, 189, 248, 215], 0.00055),
            ("🏢 Khu phức hợp Cao ốc Him Lam", 10.7448, 106.7008, 75, [56, 189, 248, 205], 0.00050),
            ("🏢 ĐH Tôn Đức Thắng (Tòa nhà trung tâm)", 10.7328, 106.6986, 55, [96, 165, 250, 215], 0.00055),
            ("🏢 Khu ĐH RMIT Việt Nam", 10.7292, 106.6940, 48, [96, 165, 250, 210], 0.00055),
            ("🏢 SC VivoCity & Sky Garden Towers", 10.7302, 106.7038, 88, [56, 189, 248, 215], 0.00060),
            ("🏢 Crescent Mall & Phú Mỹ Hưng Midtown", 10.7294, 106.7210, 92, [56, 189, 248, 215], 0.00060),
            ("🏢 Chung cư Cao tầng Tạ Quang Bửu (Q8)", 10.7396, 106.6752, 82, [56, 189, 248, 210], 0.00055),
            ("🏢 Cao ốc Hoàng Anh Gia Lai (Lê Văn Lương)", 10.7362, 106.6952, 85, [56, 189, 248, 210], 0.00050),
        ]
        for b_name, blat, blon, b_height, b_color, b_size in highrise_landmarks:
            urban_buildings.append(
                {
                    "name": b_name,
                    "label": f"Chiều cao công trình: ~{b_height}m (Cao ốc)",
                    "polygon": _make_rect_polygon(blat, blon, b_size, b_size),
                    "height": b_height,
                    "color": b_color,
                }
            )

        all_route_pts = short_coords[::2] + safe_coords[::2]
        for idx, (rlat, rlon) in enumerate(all_route_pts):
            offset_lat = 0.00065 if idx % 2 == 0 else -0.00065
            offset_lon = 0.00065 if idx % 3 == 0 else -0.00065
            house_h = 9 + (idx % 3) * 3
            urban_buildings.append(
                {
                    "name": "🏠 Khu nhà mặt đất / Nhà phố dân cư (1-3 tầng)",
                    "label": f"Chiều cao nhà dân: ~{house_h}m | Cốt nền ổn định",
                    "polygon": _make_rect_polygon(rlat + offset_lat, rlon + offset_lon, 0.00028, 0.00028),
                    "height": house_h,
                    "color": [245, 158, 11, 175],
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
            get_line_color=[255, 255, 255, 90],
            pickable=True,
        )
        active_layers.append(buildings_layer)

    if show_water:
        road_terrain_blocks = []
        for i, pt in enumerate(safe_profiles):
            if i + 1 < len(safe_coords):
                lat, lon = safe_coords[i + 1]
                road_terrain_blocks.append(
                    {
                        "name": presentation.label,
                        "label": f"Cao độ mặt đường ước tính: {pt.elevation_m:.2f}m",
                        "lon": lon,
                        "lat": lat,
                        "height": 14.0,
                        "color": list(presentation.rgba),
                    }
                )

        flood_water_columns = []
        for i, pt in enumerate(short_profiles):
            if i + 1 < len(short_coords):
                lat, lon = short_coords[i + 1]
                depth_cm = round(pt.sink_depth_m * 100.0, 0)
                if pt.sink_depth_m >= 0.3:
                    col_color = [239, 68, 68, 205] if depth_cm >= 80 else [245, 158, 11, 195]
                    flood_water_columns.append(
                        {
                            "name": f"⚠️ Khu vực ngập sâu ~{depth_cm:.0f} cm (P_short)",
                            "label": f"Cao độ mặt đường: {pt.elevation_m:.2f}m (Độ sâu ngập ước tính ~{depth_cm:.0f}cm)",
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
            radius=16,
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
        paths_data = []

        if selected_route in ("both", "shortest"):
            paths_data.append(
                {
                    "name": f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m)",
                    "label": f"Ngập sâu ~{computation.shortest_path.max_sink_depth_m*100:.0f}cm • Rủi ro cao",
                    "path": short_path_lonlat,
                    "color": [239, 68, 68, 240],
                }
            )
        if selected_route in ("both", "safe"):
            paths_data.append(
                {
                    "name": f"{presentation.label} ({computation.flood_aware_path.total_length_m:.0f}m)",
                    "label": presentation.message,
                    "path": safe_path_lonlat,
                    "color": list(presentation.rgba),
                }
            )

        path_layer = pdk.Layer(
            "PathLayer",
            data=paths_data,
            get_path="path",
            get_color="color",
            width_scale=10,
            width_min_pixels=6,
            pickable=True,
        )
        active_layers.append(path_layer)

    beacons = [
        {"name": f"📍 Điểm đi: {origin_name}", "label": "Điểm bắt đầu lộ trình", "lon": orig_coords[1], "lat": orig_coords[0], "height": 125, "color": [15, 118, 110, 255]},
        {"name": f"🏁 Điểm đến: {dest_name}", "label": "Điểm kết thúc lộ trình", "lon": dest_coords[1], "lat": dest_coords[0], "height": 125, "color": [239, 68, 68, 255]},
    ]
    beacon_layer = pdk.Layer(
        "ColumnLayer",
        data=beacons,
        get_position=["lon", "lat"],
        get_elevation="height",
        elevation_scale=1,
        radius=30,
        get_fill_color="color",
        pickable=True,
        extruded=True,
    )
    active_layers.append(beacon_layer)

    view_state = pdk.ViewState(
        latitude=(orig_coords[0] + dest_coords[0]) / 2.0,
        longitude=(orig_coords[1] + dest_coords[1]) / 2.0,
        zoom=14.3,
        pitch=56,
        bearing=-18,
    )

    deck = pdk.Deck(
        layers=active_layers,
        initial_view_state=view_state,
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip={"text": "{name}\n{label}"},
    )
    st.pydeck_chart(deck, use_container_width=True, height=430)
    render_flood_depth_scale_bar()
