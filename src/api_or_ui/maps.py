"""
src/api_or_ui/maps.py
Module hiển thị bản đồ không gian 2D (Folium Google Maps) và 3D (PyDeck Urban Digital Twin / Plotly DEM).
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
from src.api_or_ui.charts import _build_3d_terrain_surface_figure


def _render_folium_component(m: folium.Map, height: int = 400) -> None:
    """Hiển thị bản đồ Folium qua streamlit_folium hoặc fallback sang st.components.html nếu chưa cài package."""
    if st_folium is not None:
        st_folium(m, use_container_width=True, height=height, returned_objects=[])
    elif st_components is not None:
        st_components.html(m._repr_html_(), height=height, scrolling=False)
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


def render_2d_route_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
) -> None:
    """Hiển thị Bản đồ Lộ trình 2D tương tác trên nền Google Maps."""
    m = folium.Map(
        location=[(orig_coords[0] + dest_coords[0]) / 2.0, (orig_coords[1] + dest_coords[1]) / 2.0],
        zoom_start=14,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )
    folium.PolyLine(
        computation.shortest_path.coordinates,
        color="#ef4444",
        weight=6,
        opacity=0.85,
        dash_array="8, 8",
        tooltip=f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m - Rủi ro cao)",
    ).add_to(m)
    folium.PolyLine(
        computation.flood_aware_path.coordinates,
        color="#10b981",
        weight=7,
        opacity=0.95,
        tooltip=f"🟢 Tuyến tránh ngập ({computation.flood_aware_path.total_length_m:.0f}m - Khuyến nghị ⭐)",
    ).add_to(m)
    folium.Marker(
        orig_coords,
        popup=f"<b>Xuất phát:</b> {origin_name}",
        icon=folium.Icon(color="blue", icon="play"),
    ).add_to(m)
    folium.Marker(
        dest_coords,
        popup=f"<b>Đích đến:</b> {dest_name}",
        icon=folium.Icon(color="green", icon="flag"),
    ).add_to(m)
    _render_folium_component(m, height=390)


def render_default_support_map() -> None:
    """Hiển thị Bản đồ Khu vực Hỗ trợ mặc định (Quận 7, Quận 8, Nhà Bè) kèm các điểm mốc chính."""
    m_default = folium.Map(
        location=[10.7365, 106.7025],
        zoom_start=13,
        tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        attr="Google Maps",
    )
    landmarks = [
        ("Lotte Mart Quận 7", (10.7420, 106.7012), "blue"),
        ("ĐH Tôn Đức Thắng (TDTU)", (10.7325, 106.6992), "green"),
        ("ĐH RMIT Việt Nam", (10.7295, 106.6945), "purple"),
        ("Crescent Mall (Phú Mỹ Hưng)", (10.7290, 106.7215), "orange"),
        ("Cầu Kênh Tẻ", (10.7485, 106.7018), "red"),
        ("Cầu Phú Mỹ", (10.7412, 106.7425), "cadetblue"),
    ]
    for name, coords, color in landmarks:
        folium.Marker(
            coords,
            tooltip=f"📍 {name}",
            popup=f"<b>{name}</b>",
            icon=folium.Icon(color=color, icon="info-sign"),
        ).add_to(m_default)
    _render_folium_component(m_default, height=430)


def render_3d_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
) -> None:
    """
    Hiển thị Không gian 3D Đa Tầng:
    - Chế độ 1 (PyDeck 3D Urban Digital Twin): Bản đồ thành phố 3D có Tòa cao ốc, Nhà mặt đất, Khối nước ngập 3D.
    - Chế độ 2 (Plotly 3D Topographic Terrain Surface): Bề mặt địa hình DEM 3D uốn lượn.
    """
    view_mode = st.radio(
        "Chọn góc nhìn không gian 3D:",
        options=[
            "🏙️ Bản đồ Đô thị 3D (Tòa cao ốc, Nhà mặt đất, Đường trũng & Nước ngập)",
            "⛰️ Mô hình Địa hình 3D Lòng chảo (Mặt đất 3D, Thung lũng ngập & Đường bằng phẳng)",
        ],
        horizontal=True,
    )

    if view_mode.startswith("⛰️"):
        st.plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            use_container_width=True,
        )
        st.caption(
            "⛰️ **Cách đọc Địa hình 3D:** Kéo chuột trái để xoay 360°. "
            "Bên trái (vùng lõm xuống màu nâu vàng) là **đường trũng lòng chảo** bị lớp nước xanh dương nhấn chìm (tuyến Đỏ đi chìm bên dưới). "
            "Bên phải (mặt phẳng màu xanh lá) là **đường bằng phẳng cốt nền cao** giúp xe đi an toàn."
        )
        return

    try:
        import pydeck as pdk
    except ImportError:
        st.plotly_chart(
            _build_3d_terrain_surface_figure(computation, origin_name, dest_name),
            use_container_width=True,
        )
        return

    short_coords = computation.shortest_path.coordinates
    safe_coords = computation.flood_aware_path.coordinates
    short_profiles = computation.shortest_path.elevation_profile
    safe_profiles = computation.flood_aware_path.elevation_profile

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
                "color": [245, 158, 11, 185],
            }
        )

    road_terrain_blocks = []
    for i, pt in enumerate(safe_profiles):
        if i + 1 < len(safe_coords):
            lat, lon = safe_coords[i + 1]
            road_terrain_blocks.append(
                {
                    "name": "🟢 Mặt đường bằng phẳng & cốt nền cao (P_safe)",
                    "label": f"Cao độ mặt đường: {pt.elevation_m:.2f}m (Bằng phẳng, Không ngập)",
                    "lon": lon,
                    "lat": lat,
                    "height": 18.0,
                    "color": [16, 185, 129, 230],
                }
            )

    flood_water_columns = []
    for i, pt in enumerate(short_profiles):
        if i + 1 < len(short_coords):
            lat, lon = short_coords[i + 1]
            depth_cm = round(pt.sink_depth_m * 100.0, 0)
            if pt.sink_depth_m >= 0.4:
                flood_water_columns.append(
                    {
                        "name": "🌊 Đoạn đường trũng lòng chảo bị ngập sâu (P_short)",
                        "label": f"Cao độ mặt đường: {pt.elevation_m:.2f}m (Trũng sâu -{depth_cm:.0f}cm dưới nước)",
                        "lon": lon,
                        "lat": lat,
                        "height": max(24.0, pt.sink_depth_m * 42.0),
                        "color": [26, 115, 232, 185],
                    }
                )

    short_path_lonlat = [[lon, lat] for lat, lon in short_coords]
    safe_path_lonlat = [[lon, lat] for lat, lon in safe_coords]
    paths_data = [
        {
            "name": f"🔴 Tuyến ngắn nhất ({computation.shortest_path.total_length_m:.0f}m - Đi vào đường trũng ngập)",
            "label": f"Độ trũng lớn nhất: {computation.shortest_path.max_sink_depth_m*100:.0f}cm",
            "path": short_path_lonlat,
            "color": [239, 68, 68, 240],
        },
        {
            "name": f"🟢 Tuyến tránh ngập ({computation.flood_aware_path.total_length_m:.0f}m - Đi đường bằng phẳng cao ráo)",
            "label": f"Giảm {computation.risk_reduction_percent:.0f}% rủi ro ngập",
            "path": safe_path_lonlat,
            "color": [16, 185, 129, 255],
        },
    ]

    beacons = [
        {"name": f"🚩 Xuất phát: {origin_name}", "label": "Điểm bắt đầu lộ trình", "lon": orig_coords[1], "lat": orig_coords[0], "height": 130, "color": [59, 130, 246, 255]},
        {"name": f"🏁 Đích đến: {dest_name}", "label": "Điểm kết thúc lộ trình", "lon": dest_coords[1], "lat": dest_coords[0], "height": 130, "color": [16, 185, 129, 255]},
    ]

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
    safe_roadbed_layer = pdk.Layer(
        "ColumnLayer",
        data=road_terrain_blocks,
        get_position=["lon", "lat"],
        get_elevation="height",
        elevation_scale=1,
        radius=18,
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
    path_layer = pdk.Layer(
        "PathLayer",
        data=paths_data,
        get_path="path",
        get_color="color",
        width_scale=9,
        width_min_pixels=5,
        pickable=True,
    )
    beacon_layer = pdk.Layer(
        "ColumnLayer",
        data=beacons,
        get_position=["lon", "lat"],
        get_elevation="height",
        elevation_scale=1,
        radius=32,
        get_fill_color="color",
        pickable=True,
        extruded=True,
    )

    view_state = pdk.ViewState(
        latitude=(orig_coords[0] + dest_coords[0]) / 2.0,
        longitude=(orig_coords[1] + dest_coords[1]) / 2.0,
        zoom=14.3,
        pitch=58,
        bearing=-20,
    )

    deck = pdk.Deck(
        layers=[buildings_layer, safe_roadbed_layer, flood_col_layer, path_layer, beacon_layer],
        initial_view_state=view_state,
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip={"text": "{name}\n{label}"},
    )
    st.pydeck_chart(deck, use_container_width=True)
    st.caption(
        "🏙️ **Chú giải Bản đồ Đô thị 3D:** "
        "🏢 **Khối Xanh Kính cao (50–95m):** Tòa cao ốc / Chung cư / Trường ĐH | "
        "🏠 **Khối Vàng Cam thấp (9–14m):** Nhà mặt đất / Nhà phố dân cư | "
        "🟢 **Dải trụ Xanh Lá nổi:** Mặt đường bằng phẳng cốt nền cao ($P_{safe}$) | "
        "🌊 **Khối Xanh Dương phủ lên đường Đỏ:** Vùng đường trũng lòng chảo bị nước ngập ($P_{short}$)."
    )
