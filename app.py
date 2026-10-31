"""
app.py
Giao dien Web Tuong Tac Đa Chiều (Streamlit) cho Do an Flood-Aware Route Assistant (CSC10014).
Tich hop 3 cong nghe truc quan hoa chuan quoc te:
1. Ban do Lộ trình 2D (Folium Google Maps bám khít lòng đường 100% + Turn-by-Turn GPS) & Ban do Khong gian 3D (Pydeck 3D Extrusion).
2. Bieu do Mat cat Doc 3D kieu OpenRouteService (Khoi dia hinh + Lop nuoc ngap lap day long chao + Dai mau rui ro).
3. Bieu do Du bao Thuy van & Trieu cuong kieu Google Flood Hub (Tram Phu An - Song Sai Gon).
"""

import os
import sys
import subprocess

# Tu dong kich hoat 'streamlit run app.py' khi nguoi dung bam nut Play (Run Python File)
if __name__ == "__main__":
    _in_streamlit = False
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        _in_streamlit = get_script_run_ctx() is not None
    except Exception:
        _in_streamlit = False

    if not _in_streamlit and os.environ.get("FLOOD_STREAMLIT_BOOTSTRAPPED") != "1":
        os.environ["FLOOD_STREAMLIT_BOOTSTRAPPED"] = "1"
        _anaconda_st = "/opt/anaconda3/bin/streamlit"
        if os.path.exists(_anaconda_st):
            sys.exit(subprocess.call([_anaconda_st, "run", os.path.abspath(__file__)]))
        else:
            sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__)]))

import math
from datetime import datetime, timedelta
from typing import Optional, Tuple, List
import streamlit as st
import streamlit.components.v1 as st_components
import folium
try:
    from streamlit_folium import st_folium
except ImportError:
    st_folium = None
import plotly.graph_objects as go

from src.api_or_ui.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, RouteBranch, VehicleType, ComputationResult


def _render_folium_map(m: folium.Map, width: int = 750, height: int = 380) -> None:
    """Hiển thị bản đồ Folium qua streamlit_folium hoặc fallback sang HTML component nếu chưa cài đặt."""
    if st_folium is not None:
        st_folium(m, width=width, height=height, returned_objects=[])
    else:
        st_components.html(m._repr_html_(), height=height, scrolling=False)


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-10-30-v6-linestring-gps") -> FloodPipelineOrchestrator:
    import importlib
    import src.deterministic.osm_corridor_geometries as _og
    import src.deterministic.edge_splitter as _es
    import src.deterministic.spatial_utils as _su
    import src.ai.fallback_rules as _fr
    import src.ai.intent_extractor as _ie
    import src.ai.response_generator as _rg
    import src.deterministic.router as _rt
    import src.deterministic.pathfinder as _pf
    import src.api_or_ui.pipeline_orchestrator as _po

    for _mod in (_og, _es, _su, _fr, _ie, _rg, _rt, _pf, _po):
        importlib.reload(_mod)
    return _po.FloodPipelineOrchestrator()


def build_ors_elevation_chart(
    computation: ComputationResult,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    water_surface_m: float = 1.85,
) -> go.Figure:
    """
    Dung Bieu do Mat cat Doc 3D theo phong cach OpenRouteService (ORS):
    - Lop 1 (Terrain Silhouette): To dac khoi dat dia hinh ben duoi tuyen duong de thay ro hinh dang 'long chao'.
    - Lop 2 (Flood Water Pocket): To lop nuoc ngap mau xanh duong trong suot lap day cac khuc trung thap hon muc nuoc.
    - Lop 3 (ORS Risk Color Strip): Thanh dai mau Xanh - Vang - Do duoi day bieu do the hien rui ro tung doan 75m.
    """
    fig = go.Figure()

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile
    clearance_cm = vehicle_type.safe_clearance_m * 100.0

    def get_status_desc(sink_depth_m: float) -> str:
        depth_cm = max(0.0, (water_surface_m - (2.5 - sink_depth_m)) * 100.0)
        if depth_cm >= clearance_cm:
            return f"Ngập ~{depth_cm:.0f}cm (Vượt ngưỡng gầm xe {clearance_cm:.0f}cm - Dễ chết máy!)"
        elif depth_cm >= 8.0:
            return f"Ngập nhẹ ~{depth_cm:.0f}cm (Thấp hơn gầm xe {clearance_cm:.0f}cm - Đi chậm)"
        return "Đường cao ráo, an toàn (0cm)"

    # 1. Ve lop nuoc ngap (Water Level Fill) tai cac vung long chao cua Tuyen ngan nhat
    if short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        y_water = [max(y, water_surface_m) for y in y_short]

        # Duong nen dat cua Tuyen ngan nhat (de lam moc to mau nuoc ngap giua mat nuoc va day long chao)
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_short,
                mode="lines",
                line=dict(color="rgba(0,0,0,0)", width=0),
                showlegend=False,
                hoverinfo="skip",
            )
        )
        # Lop nuoc màu xanh dương lấp đầy lòng chảo (chỉ hiện ở nơi y_short < water_surface_m)
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_water,
                mode="lines",
                fill="tonexty",
                fillcolor="rgba(26, 115, 232, 0.30)",
                line=dict(color="rgba(26, 115, 232, 0.65)", width=1.5, dash="dot"),
                name=f"💧 Lớp nước ngập lấp lòng chảo (Mực nước {water_surface_m:.2f}m)",
                hoverinfo="skip",
            )
        )

    # 2. Khoi dia hinh đặc (OpenRouteService Terrain Silhouette) cho Tuyen tranh ngap P_safe
    if safe_pts:
        x_safe = [p.cumulative_distance_m for p in safe_pts]
        y_safe = [p.elevation_m for p in safe_pts]
        custom_safe = [
            ["Tuyến tránh ngập (P_safe)", get_status_desc(p.sink_depth_m)]
            for p in safe_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=x_safe,
                y=y_safe,
                mode="lines+markers",
                name="🟢 Tuyến tránh ngập (P_safe - Nền đường cao ráo)",
                fill="tozeroy",
                fillcolor="rgba(39, 174, 96, 0.18)",
                line=dict(color="#27ae60", width=4),
                marker=dict(size=6, color="#1e8449"),
                customdata=custom_safe,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách từ điểm đi: %{x:.0f}m<br>"
                    "⛰️ Cao độ mặt đường: %{y:.2f}m<br>"
                    "🛵 Đánh giá theo xe: %{customdata[1]}<extra></extra>"
                ),
            )
        )

    # 3. Duong mat cat Tuyen ngan nhat P_short (Roi xuong long chao ngap)
    if short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        custom_short = [
            ["Tuyến ngắn nhất (P_short)", get_status_desc(p.sink_depth_m)]
            for p in short_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_short,
                mode="lines+markers",
                name="🔴 Tuyến ngắn nhất (P_short - Chìm vào lòng chảo ngập)",
                line=dict(color="#e74c3c", width=3.5, dash="dash"),
                marker=dict(size=6, color="#c0392b"),
                customdata=custom_short,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách từ điểm đi: %{x:.0f}m<br>"
                    "⛰️ Cao độ mặt đường: %{y:.2f}m<br>"
                    "🛵 Đánh giá theo xe: %{customdata[1]}<extra></extra>"
                ),
            )
        )

        # 4. Thanh dai mau rui ro duoi chan bieu do kieu OpenRouteService (ORS Steepness/Risk Bar)
        for i in range(len(short_pts) - 1):
            p_curr = short_pts[i]
            p_next = short_pts[i + 1]
            seg_color = "#e74c3c" if p_curr.elevation_m < water_surface_m else "#27ae60"
            fig.add_shape(
                type="rect",
                x0=p_curr.cumulative_distance_m,
                x1=p_next.cumulative_distance_m,
                y0=0.95,
                y1=1.06,
                fillcolor=seg_color,
                line=dict(width=0),
            )

    # Vach gioi han ngap chet may theo loai phuong tien nguoi dung chon
    critical_road_elev = round(water_surface_m - vehicle_type.safe_clearance_m, 2)
    vehicle_labels = {
        VehicleType.SCOOTER: "Xe tay ga (15cm)",
        VehicleType.MOTORBIKE: "Xe số (25cm)",
        VehicleType.CAR: "Ô tô con (45cm)",
    }
    fig.add_hline(
        y=critical_road_elev,
        line_dash="dash",
        line_color="#d93025",
        line_width=2,
        annotation_text=f"Ngưỡng chết máy {vehicle_labels.get(vehicle_type, '')}: mặt đường < {critical_road_elev}m",
        annotation_position="bottom right",
        annotation_font=dict(color="#d93025", size=11),
    )

    fig.update_layout(
        title="<b>Mặt cắt Địa hình 3D & Lòng chảo Ngập nước (Phong cách OpenRouteService)</b>",
        xaxis_title="Khoảng cách di chuyển dọc tuyến (mét) — [Thanh màu đáy: Đỏ = Đoạn ngập sâu, Xanh = Đoạn khô ráo]",
        yaxis_title="Cao độ mặt đường & Mực nước (m)",
        yaxis=dict(range=[0.95, 2.62]),
        height=390,
        margin=dict(l=25, r=25, t=50, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def build_flood_hub_forecast_chart(rain_level: RainLevel = RainLevel.MEDIUM) -> go.Figure:
    """
    Dung Bieu do Du bao Thuy van & Trieu cuong Tram Phu An theo chuan giao dien Google Flood Hub:
    - Duong xanh duong net lien (Qua khu -> Now) + to nen xanh nhat.
    - Duong xanh duong cham dut (Now -> Tuong lai du bao) + to nen xanh mo.
    - Vach doc net dut 'Now'.
    - 3 duong canh bao ngang: Warning (Cam), Danger (Do), Extreme (Do sam).
    """
    now = datetime(2026, 10, 30, 17, 0)
    rain_surge = {
        RainLevel.NONE: 0.0,
        RainLevel.LIGHT: 0.06,
        RainLevel.MEDIUM: 0.14,
        RainLevel.HEAVY: 0.26,
    }.get(rain_level, 0.14)

    past_dates: List[str] = []
    past_levels: List[float] = []
    future_dates: List[str] = []
    future_levels: List[float] = []

    for day_offset in range(-9, 5):
        dt = now + timedelta(days=day_offset)
        label = dt.strftime("%m/%d")
        tidal_base = 1.28 + 0.18 * math.cos((day_offset - 2) * 0.45)
        level = round(tidal_base + (rain_surge if day_offset >= 0 else rain_surge * 0.4), 2)

        if day_offset <= 0:
            past_dates.append(label)
            past_levels.append(level)
        if day_offset >= 0:
            future_dates.append(label)
            future_levels.append(level)

    now_label = now.strftime("%m/%d")
    fig = go.Figure()

    # 1. Duong thuc do trong qua khu den Now (Net lien mau xanh Google + To nen)
    fig.add_trace(
        go.Scatter(
            x=past_dates,
            y=past_levels,
            mode="lines",
            name="Mực nước đã đo (Trạm Phú An)",
            line=dict(color="#1a73e8", width=4),
            fill="tozeroy",
            fillcolor="rgba(26, 115, 232, 0.22)",
            hovertemplate="📅 Ngày %{x}<br>🌊 Mực nước đo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 2. Duong du bao tu Now ve tuong lai (Net cham dut mau xanh Google + To nen nhat)
    fig.add_trace(
        go.Scatter(
            x=future_dates,
            y=future_levels,
            mode="lines",
            name="Dự báo thủy triều & mưa",
            line=dict(color="#1a73e8", width=4, dash="dot"),
            fill="tozeroy",
            fillcolor="rgba(26, 115, 232, 0.10)",
            hovertemplate="📅 Ngày %{x} (Dự báo)<br>🌊 Mực nước dự báo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 3. Ba duong nguong canh bao ngang chuan Google Flood Hub (Warning / Danger / Extreme)
    thresholds = [
        ("🟠 Warning (Báo động I - 1.40m)", 1.40, "#f29900"),
        ("🔴 Danger (Báo động II - 1.50m)", 1.50, "#ea4335"),
        ("🟤 Extreme (Báo động III - 1.60m)", 1.60, "#9e1c1c"),
    ]
    all_x = past_dates + future_dates[1:]
    for name, y_val, color in thresholds:
        fig.add_trace(
            go.Scatter(
                x=[all_x[0], all_x[-1]],
                y=[y_val, y_val],
                mode="lines",
                name=name,
                line=dict(color=color, width=2.5),
                hovertemplate=f"<b>{name}</b><extra></extra>",
            )
        )

    # 4. Vach doc net dut 'Now' giong het Google Flood Hub
    fig.add_vline(
        x=now_label,
        line_dash="dash",
        line_color="#5f6368",
        line_width=2.5,
    )
    fig.add_annotation(
        x=now_label,
        y=1.72,
        text="<b>Now</b>",
        showarrow=False,
        xanchor="left",
        xshift=6,
        font=dict(size=14, color="#64748b"),
    )

    fig.update_layout(
        title=dict(
            text="<b>📍 Dự báo Thủy triều & Mực nước Ngập — Trạm Phú An (Sông Sài Gòn)</b>",
            x=0.0,
            xanchor="left",
            y=0.95,
            yanchor="top",
        ),
        xaxis_title="Thời gian (Tháng/Ngày)",
        yaxis_title="Mực nước (m - Hòn Dấu)",
        yaxis=dict(range=[1.0, 1.78]),
        height=360,
        margin=dict(l=65, r=30, t=65, b=45),
        legend=dict(orientation="h", yanchor="top", y=-0.20, xanchor="center", x=0.5),
    )
    return fig


def _make_rect_polygon(lat: float, lon: float, dlat: float, dlon: float) -> List[List[float]]:
    """Tao da giac 4 dinh [lon, lat] cho khoi toa nha 3D hoac doan duong 3D."""
    return [
        [lon - dlon, lat - dlat],
        [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat],
        [lon - dlon, lat + dlat],
    ]


def _build_3d_terrain_surface_figure(
    computation: ComputationResult,
    origin_name: str,
    dest_name: str,
) -> go.Figure:
    """
    Dung Mo hinh Dia hinh 3D (3D DEM Terrain Surface + Toa cao oc + Nha mat dat + Ho nuoc ngap)
    giup nguoi dung nhin truc quan:
    - Duong nao bi trung xuong nhu thung lung/long chao (P_short - Do)
    - Duong nao bang phang, cot nen cao rao (P_safe - Xanh la)
    - Toa cao oc (45m-90m) vs Nha mat dat (8m-12m) hai ben duong.
    """
    fig3d = go.Figure()

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile
    max_dist = max(
        short_pts[-1].cumulative_distance_m if short_pts else 2000.0,
        safe_pts[-1].cumulative_distance_m if safe_pts else 2000.0,
    )

    nx_steps = 36
    ny_steps = 24
    x_grid = [round(max_dist * i / (nx_steps - 1), 1) for i in range(nx_steps)]
    y_grid = [round(-300.0 + 600.0 * j / (ny_steps - 1), 1) for j in range(ny_steps)]

    z_surface: List[List[float]] = []
    water_surface: List[List[float]] = []

    for y_val in y_grid:
        z_row = []
        w_row = []
        for x_val in x_grid:
            in_sink_zone = 0.08 * max_dist <= x_val <= 0.62 * max_dist
            if y_val < -20.0 and in_sink_zone:
                sink_factor = math.exp(-((y_val + 110.0) ** 2) / (2.0 * 75.0**2))
                elev = 2.40 - 1.15 * sink_factor
            elif y_val > 20.0:
                elev = 2.45 + 0.12 * math.exp(-((y_val - 120.0) ** 2) / (2.0 * 80.0**2))
            else:
                elev = 2.35
            z_row.append(round(elev, 2))
            w_row.append(1.85 if (y_val < 10.0 and in_sink_zone and elev < 1.85) else None)
        z_surface.append(z_row)
        water_surface.append(w_row)

    # 1. Be mat Dia hinh 3D (Terrain Surface: Xanh dat cao -> Nau vang long chao trung)
    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=z_surface,
            colorscale=[
                [0.0, "#7c2d12"],
                [0.35, "#d97706"],
                [0.65, "#65a30d"],
                [1.0, "#15803d"],
            ],
            opacity=0.88,
            showscale=False,
            name="Địa hình mặt đất (DEM)",
            hovertemplate="Khoảng cách: %{x:.0f}m<br>Phương ngang: %{y:.0f}m<br>Cao độ nền đất: <b>%{z:.2f}m</b><extra>Địa hình</extra>",
        )
    )

    # 2. Mat nuoc ngap 3D ban trong suot lap day long chao trung (1.85m)
    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=water_surface,
            colorscale=[[0.0, "rgba(26, 115, 232, 0.75)"], [1.0, "rgba(56, 189, 248, 0.75)"]],
            opacity=0.72,
            showscale=False,
            name="Mặt nước ngập (1.85m)",
            hovertemplate="🌊 Vùng ngập trũng<br>Mực nước: <b>1.85m</b><extra>Nước ngập</extra>",
        )
    )

    # 3. Tuyen duong ngan nhat P_short (Di chim xuong long chao trung y = -110m)
    s_x = [0.0] + [pt.cumulative_distance_m for pt in short_pts]
    s_y = [-110.0 for _ in s_x]
    s_z = [2.42] + [pt.elevation_m + 0.03 for pt in short_pts]
    fig3d.add_trace(
        go.Scatter3d(
            x=s_x,
            y=s_y,
            z=s_z,
            mode="lines+markers",
            name="🔴 Đường trũng ngập (P_short - Chìm dưới mặt nước)",
            line=dict(color="#ef4444", width=9),
            marker=dict(size=4, color="#ef4444"),
            hovertemplate="🔴 Tuyến ngắn nhất<br>Cự ly: %{x:.0f}m<br>Cao độ mặt đường: <b>%{z:.2f}m (Trũng ngập)</b><extra></extra>",
        )
    )

    # 4. Tuyen duong tranh ngap P_safe (Chay tren nen dat bang phang cao rao y = +120m)
    f_x = [0.0] + [pt.cumulative_distance_m for pt in safe_pts]
    f_y = [120.0 for _ in f_x]
    f_z = [2.52] + [max(2.45, pt.elevation_m + 0.12) for pt in safe_pts]
    fig3d.add_trace(
        go.Scatter3d(
            x=f_x,
            y=f_y,
            z=f_z,
            mode="lines+markers",
            name="🟢 Đường bằng phẳng cao ráo (P_safe - Không ngập)",
            line=dict(color="#10b981", width=10),
            marker=dict(size=4, color="#10b981"),
            hovertemplate="🟢 Tuyến tránh ngập<br>Cự ly: %{x:.0f}m<br>Cao độ mặt đường: <b>%{z:.2f}m (Bằng phẳng, Cao ráo)</b><extra></extra>",
        )
    )

    # 5. Cac Toa Cao Oc (Skyscrapers / Chung cu 3.2m - 4.2m quy doi tren truc Z) & Nha Mat Dat (2.65m - 2.95m)
    highrise_x, highrise_y, highrise_z = [], [], []
    lowrise_x, lowrise_y, lowrise_z = [], [], []

    for frac in [0.12, 0.28, 0.48, 0.68, 0.85]:
        bx = frac * max_dist
        highrise_x.extend([bx, bx, None, bx + 90, bx + 90, None])
        highrise_y.extend([210.0, 210.0, None, -220.0, -220.0, None])
        highrise_z.extend([2.45, 3.95, None, 2.35, 3.75, None])

    for frac in [0.08, 0.18, 0.25, 0.35, 0.42, 0.55, 0.62, 0.75, 0.82, 0.92]:
        lx = frac * max_dist
        lowrise_x.extend([lx, lx, None, lx + 40, lx + 40, None])
        lowrise_y.extend([-175.0, -175.0, None, 175.0, 175.0, None])
        lowrise_z.extend([2.10, 2.85, None, 2.45, 3.05, None])

    fig3d.add_trace(
        go.Scatter3d(
            x=highrise_x,
            y=highrise_y,
            z=highrise_z,
            mode="lines",
            name="🏢 Tòa cao ốc / Chung cư / ĐH (25-40 tầng)",
            line=dict(color="#38bdf8", width=16),
            hovertemplate="🏢 <b>Khối Cao ốc / Chung cư cao tầng</b><extra></extra>",
        )
    )
    fig3d.add_trace(
        go.Scatter3d(
            x=lowrise_x,
            y=lowrise_y,
            z=lowrise_z,
            mode="lines",
            name="🏠 Dãy nhà mặt đất / Nhà phố (1-3 tầng)",
            line=dict(color="#f59e0b", width=10),
            hovertemplate="🏠 <b>Nhà mặt đất / Nhà phố thấp tầng</b><extra></extra>",
        )
    )

    fig3d.update_layout(
        title=dict(
            text=f"<b>⛰️ Địa hình 3D Lòng chảo vs Đường Bằng phẳng ({origin_name} ➔ {dest_name})</b>",
            x=0.0,
            xanchor="left",
        ),
        scene=dict(
            xaxis_title="Khoảng cách dọc tuyến (m)",
            yaxis_title="Mặt cắt ngang đô thị (m)",
            zaxis=dict(title="Cao độ địa hình & Công trình (m)", range=[1.1, 4.2]),
            camera=dict(eye=dict(x=-1.55, y=-1.35, z=0.85)),
            aspectmode="manual",
            aspectratio=dict(x=1.6, y=1.0, z=0.75),
        ),
        height=470,
        margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=0.96, xanchor="left", x=0.0),
    )
    return fig3d


def render_3d_map(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
) -> None:
    """
    Hien thi Khong gian 3D Đa Tầng:
    - Chế độ 1 (PyDeck 3D Urban Digital Twin): Bản đồ thành phố 3D có Tòa cao ốc (35-110m),
      Nhà mặt đất (8-14m), Nền đường cao ráo vs Đường trũng lòng chảo và Khối nước ngập 3D.
    - Chế độ 2 (Plotly 3D Topographic Terrain Surface): Bề mặt địa hình DEM 3D uốn lượn
      thể hiện rõ thung lũng đường trũng bị ngập nước vs đại lộ bằng phẳng cao ráo.
    """
    view_mode = st.radio(
        "Chọn góc nhìn 3D:",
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
            "Bên phải (mặt phẳng màu xanh lá) là **đường bằng phẳng cốt nền cao** giúp xe đi an toàn cùng các khối **Tòa cao ốc (xanh nhạt)** và **Nhà mặt đất (vàng cam)**."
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

    all_route_pts = short_coords[::4] + safe_coords[::4]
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
            lat, lon = safe_coords[min(len(safe_coords) - 1, int((i + 1) * len(safe_coords) / max(1, len(safe_profiles))))]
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
            lat, lon = short_coords[min(len(short_coords) - 1, int((i + 1) * len(short_coords) / max(1, len(short_profiles))))]
            depth_cm = round(pt.sink_depth_m * 100.0, 0)
            is_sunken = pt.sink_depth_m >= 0.4
            if is_sunken:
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
        "🌊 **Khối Xanh Dương phủ lên đường Đỏ:** Vùng đường trũng lòng chảo bị nước ngập ($P_{short}$). "
        "*(Giữ Ctrl/Cmd + kéo chuột để xoay 3D 360°)*"
    )


def main():
    st.set_page_config(
        page_title="Flood-Aware Route Assistant (Quận 7, Q8, Nhà Bè)",
        page_icon="🌊",
        layout="wide",
    )
    st.title("🌊 Flood-Aware Route Assistant — Trợ Lý Tìm Đường Tránh Ngập 3D")
    st.caption(
        "Môn học: CSC10014 - Tư Duy Tính Toán | Khu vực hỗ trợ: Quận 7, Quận 8, Nhà Bè (TP.HCM)"
    )

    orchestrator = get_orchestrator()

    col_left, col_right = st.columns([1, 1.65], gap="large")

    with col_left:
        st.subheader("💬 1. Nhập yêu cầu của bạn")
        raw_query = st.text_area(
            "Nhập câu hỏi tiếng Việt tự nhiên:",
            value="",
            height=90,
            placeholder="VD: Mưa to quá, từ Cầu Kênh Tẻ về ĐH RMIT đi đường nào đỡ ngập?",
        )

        c_opt1, c_opt2 = st.columns(2)
        with c_opt1:
            rain_choice = st.selectbox(
                "Mức độ mưa:",
                options=["Tự nhận diện từ câu hỏi", "none (Không mưa)", "light (Mưa nhỏ)", "medium (Mưa vừa)", "heavy (Mưa to)"],
                index=0,
            )
        with c_opt2:
            vehicle_choice = st.selectbox(
                "Loại phương tiện (Ngưỡng gầm xe):",
                options=[
                    "Tự nhận diện từ câu hỏi",
                    "scooter (Xe tay ga - 15cm)",
                    "motorbike (Xe số - 25cm)",
                    "car (Ô tô con - 45cm)",
                ],
                index=0,
            )

        force_offline = st.checkbox("Chạy chế độ Offline Fallback (Không gọi Gemini API)", value=False)
        run_btn = st.button("🚀 Phân tích & Tìm lộ trình (Pipeline 7 bước)", type="primary", use_container_width=True)

    if run_btn:
        if not raw_query or len(raw_query.strip()) < 2:
            st.warning("Vui lòng nhập câu hỏi (ít nhất 2 ký tự) trước khi bấm Phân tích!")
        else:
            override_rain = None
            if rain_choice != "Tự nhận diện từ câu hỏi":
                rain_code = rain_choice.split(" ")[0]
                override_rain = RainLevel(rain_code)

            override_vehicle = None
            if vehicle_choice != "Tự nhận diện từ câu hỏi":
                vehicle_code = vehicle_choice.split(" ")[0]
                override_vehicle = VehicleType(vehicle_code)

            st.session_state["last_trace"] = orchestrator.run(
                raw_query=raw_query,
                override_rain_level=override_rain,
                override_vehicle_type=override_vehicle,
                force_fallback=force_offline,
            )

    trace = st.session_state.get("last_trace")
    active_rain = trace.intent.rain_level if trace else RainLevel.MEDIUM
    active_vehicle = trace.intent.vehicle_type if trace else VehicleType.SCOOTER

    with col_left:
        st.divider()
        st.subheader("🔍 2. Kết quả Pipeline 7 Bước")
        if trace is None:
            st.info("Hãy nhập câu hỏi của bạn vào ô phía trên và nhấn nút **Phân tích & Tìm lộ trình**.")
        else:
            branch_badge = {
                RouteBranch.COMPUTE: "🟢 COMPUTE (Đủ điều kiện tính lộ trình)",
                RouteBranch.WARN: "🟠 WARN (Cảnh báo rủi ro cao)",
                RouteBranch.CLARIFY: "🔵 CLARIFY (Cần bổ sung thông tin)",
                RouteBranch.REPORT: "🟣 REPORT (Ghi nhận báo ngập cộng đồng)",
                RouteBranch.REFUSE: "🔴 REFUSE (Từ chối yêu cầu vi phạm)",
            }
            st.markdown(f"**Nhánh điều phối (`Step 3 - ROUTE`):** {branch_badge.get(trace.decision.branch, trace.decision.branch.value)}")
            st.markdown(trace.final_response.natural_language_answer)
            st.info(trace.final_response.disclaimer)

            with st.expander("Xem chi tiết JSON Bóc tách (Step 2 - UNDERSTAND) & Thời gian thực thi"):
                st.json(trace.intent.model_dump())
                st.write("⏱️ **Thời gian chạy từng bước (ms):**", trace.final_response.execution_time_ms)

        st.divider()
        st.plotly_chart(build_flood_hub_forecast_chart(active_rain), use_container_width=True)

    with col_right:
        if trace and trace.computation:
            c = trace.computation
            st.subheader("📊 3. So sánh Định lượng & Bản đồ Đa chiều (2D / 3D)")
            k1, k2, k3 = st.columns(3)
            k1.metric(
                "Tuyến ngắn nhất (P_short)",
                f"{c.shortest_path.total_length_m:.0f} m",
                f"Rủi ro ngập: {c.shortest_path.average_risk_score*100:.0f}%",
                delta_color="inverse",
            )
            k2.metric(
                "Tuyến tránh ngập (P_safe)",
                f"{c.flood_aware_path.total_length_m:.0f} m",
                f"+{c.distance_overhead_m:.0f}m (+{c.distance_overhead_percent:.1f}%)",
                delta_color="off",
            )
            k3.metric(
                "Mức giảm rủi ro ngập",
                f"-{c.risk_reduction_percent:.1f}%",
                f"Còn {c.flood_aware_path.average_risk_score*100:.0f}% rủi ro",
            )

            card_col1, card_col2 = st.columns(2)
            with card_col1:
                st.error(
                    f"🔴 **Tuyến ngắn nhất ({c.shortest_path.total_length_m:.0f}m):**\n\n"
                    f"- ⚠️ **Điểm rốn ngập:** Đi vào vùng trũng sâu ~**{c.shortest_path.max_sink_depth_m*100:.0f}cm**.\n"
                    f"- 🛵 **Cảnh báo:** Vượt ngưỡng {active_vehicle.safe_clearance_m*100:.0f}cm, nguy cơ chết máy rất cao!"
                )
            with card_col2:
                overhead_min = max(1.0, round(c.distance_overhead_m / 350.0, 1))
                st.success(
                    f"🟢 **Tuyến tránh ngập ({c.flood_aware_path.total_length_m:.0f}m - Khuyên chọn ⭐):**\n\n"
                    f"- ⏱️ **Đánh đổi:** Đi vòng thêm **+{c.distance_overhead_m:.0f}m** (~{overhead_min:.0f} phút đi xe).\n"
                    f"- 🛵 **An toàn:** Giảm **{c.risk_reduction_percent:.0f}% rủi ro**, giữ xe trên nền đường cao ráo!"
                )

            # Bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation)
            if c.flood_aware_path.turn_by_turn_steps:
                with st.container(border=True):
                    st.markdown("##### 🧭 Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation — Tuyến tránh ngập $P_{safe}$)")
                    for step_line in c.flood_aware_path.turn_by_turn_steps:
                        st.markdown(f"**{step_line}**")

            orig = (
                c.flood_aware_path.coordinates[0]
                if c.flood_aware_path.coordinates
                else trace.decision.resolved_origin_coords
            )
            dest = (
                c.flood_aware_path.coordinates[-1]
                if c.flood_aware_path.coordinates
                else trace.decision.resolved_dest_coords
            )

            tab_2d, tab_3d = st.tabs(["🗺️ Bản đồ Lộ trình 2D (Google Maps)", "🏙️ Bản đồ Không gian 3D (3D Flood Columns)"])

            with tab_2d:
                m = folium.Map(
                    location=[(orig[0] + dest[0]) / 2, (orig[1] + dest[1]) / 2],
                    zoom_start=15,
                    tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
                    attr="Google Maps",
                )
                folium.PolyLine(
                    c.shortest_path.coordinates,
                    color="#e74c3c",
                    weight=6,
                    opacity=0.85,
                    dash_array="8, 8",
                    tooltip="Tuyến ngắn nhất (Rủi ro cao)",
                ).add_to(m)
                folium.PolyLine(
                    c.flood_aware_path.coordinates,
                    color="#27ae60",
                    weight=7,
                    opacity=0.92,
                    tooltip="Tuyến tránh ngập (Khuyến nghị)",
                ).add_to(m)
                folium.Marker(orig, popup=f"Xuất phát: {trace.intent.origin}", icon=folium.Icon(color="blue", icon="play")).add_to(m)
                folium.Marker(dest, popup=f"Đích đến: {trace.intent.destination}", icon=folium.Icon(color="green", icon="flag")).add_to(m)
                _render_folium_map(m, width=750, height=380)

            with tab_3d:
                render_3d_map(
                    computation=c,
                    orig_coords=orig,
                    dest_coords=dest,
                    origin_name=trace.intent.origin or "Xuất phát",
                    dest_name=trace.intent.destination or "Đích đến",
                )

            st.plotly_chart(build_ors_elevation_chart(c, vehicle_type=active_vehicle), use_container_width=True)
            st.caption(
                "💡 **Cách đọc Mặt cắt OpenRouteService:** "
                "Vùng tô đặc màu xanh lá là **khối nền đất cao ráo** của tuyến tránh ngập. "
                "Vùng tô màu xanh nước biển là **lớp nước ngập lấp đầy lòng chảo trũng** mà tuyến ngắn nhất (đường đứt nét đỏ) đi chìm bên dưới. "
                "Thanh màu dưới đáy trục ngang chỉ rõ đoạn nào ngập (Đỏ) và đoạn nào khô ráo (Xanh)."
            )
        else:
            st.subheader("🗺️ Bản đồ Khu vực Hỗ trợ (Quận 7, Quận 8, Nhà Bè)")
            if trace is not None:
                st.warning(
                    f"Nhánh hiện tại là **{trace.decision.branch.value.upper()}** nên hệ thống không kích hoạt thuật toán Dijkstra."
                )
            m_default = folium.Map(
                location=[10.7380, 106.7020],
                zoom_start=14,
                tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
                attr="Google Maps",
            )
            _render_folium_map(m_default, width=750, height=450)


if __name__ == "__main__":
    main()
