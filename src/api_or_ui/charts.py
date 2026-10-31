"""
src/api_or_ui/charts.py
Module trực quan hóa biểu đồ khoa học 2D & 3D (Plotly) theo phong cách Apple Liquid Glass:
1. build_ors_elevation_chart: Mặt cắt dọc 3D kiểu OpenRouteService (Khối địa hình + Túi nước ngập + Dải màu rủi ro).
2. build_flood_hub_forecast_chart: Dự báo Thủy văn & Triều cường Trạm Phú An kiểu Google Flood Hub.
3. build_3d_terrain_surface_figure: Mô hình Địa hình 3D Lòng chảo DEM + Tòa cao ốc + Nhà mặt đất.
"""

import math
from datetime import datetime, timedelta
from typing import List
import plotly.graph_objects as go

from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType

APPLE_FONT_STACK = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Inter', sans-serif"


def build_ors_elevation_chart(
    computation: ComputationResult,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    water_surface_m: float = 1.85,
) -> go.Figure:
    """
    Dựng Biểu đồ Mặt cắt Dọc 3D theo phong cách OpenRouteService (ORS) kết hợp giao diện Liquid Glass:
    - Lớp 1 (Terrain Silhouette): Tô đặc khối đất địa hình bên dưới tuyến đường để thấy rõ hình dạng lòng chảo.
    - Lớp 2 (Flood Water Pocket): Tô lớp nước ngập màu xanh dương trong suốt lấp đầy các khúc trũng thấp hơn mực nước.
    - Lớp 3 (ORS Risk Color Strip): Thanh dải màu Xanh - Đỏ dưới đáy biểu đồ thể hiện rủi ro từng đoạn 75m.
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

    # 1. Vẽ lớp nước ngập (Water Level Fill) tại các vùng lòng chảo của Tuyến ngắn nhất
    if short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        y_water = [max(y, water_surface_m) for y in y_short]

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
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_water,
                mode="lines",
                fill="tonexty",
                fillcolor="rgba(56, 189, 248, 0.28)",
                line=dict(color="rgba(56, 189, 248, 0.75)", width=1.8, dash="dot"),
                name=f"💧 Lớp nước ngập lấp lòng chảo (Mực nước {water_surface_m:.2f}m)",
                hoverinfo="skip",
            )
        )

    # 2. Khối địa hình đặc (OpenRouteService Terrain Silhouette) cho Tuyến tránh ngập P_safe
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
                fillcolor="rgba(16, 185, 129, 0.20)",
                line=dict(color="#34d399", width=3.8),
                marker=dict(size=6, color="#10b981", line=dict(width=1, color="#ffffff")),
                customdata=custom_safe,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách từ điểm đi: %{x:.0f}m<br>"
                    "⛰️ Cao độ mặt đường: %{y:.2f}m<br>"
                    "🛵 Đánh giá theo xe: %{customdata[1]}<extra></extra>"
                ),
            )
        )

    # 3. Đường mặt cắt Tuyến ngắn nhất P_short (Rơi xuống lòng chảo ngập)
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
                line=dict(color="#f87171", width=3.2, dash="dash"),
                marker=dict(size=6, color="#ef4444", line=dict(width=1, color="#ffffff")),
                customdata=custom_short,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách từ điểm đi: %{x:.0f}m<br>"
                    "⛰️ Cao độ mặt đường: %{y:.2f}m<br>"
                    "🛵 Đánh giá theo xe: %{customdata[1]}<extra></extra>"
                ),
            )
        )

        # 4. Thanh dải màu rủi ro dưới chân biểu đồ kiểu OpenRouteService (ORS Steepness/Risk Bar)
        for i in range(len(short_pts) - 1):
            p_curr = short_pts[i]
            p_next = short_pts[i + 1]
            seg_color = "#ef4444" if p_curr.elevation_m < water_surface_m else "#10b981"
            fig.add_shape(
                type="rect",
                x0=p_curr.cumulative_distance_m,
                x1=p_next.cumulative_distance_m,
                y0=0.95,
                y1=1.06,
                fillcolor=seg_color,
                line=dict(width=0),
            )

    critical_road_elev = round(water_surface_m - vehicle_type.safe_clearance_m, 2)
    vehicle_labels = {
        VehicleType.SCOOTER: "Xe tay ga (15cm)",
        VehicleType.MOTORBIKE: "Xe số (25cm)",
        VehicleType.CAR: "Ô tô con (45cm)",
    }
    fig.add_hline(
        y=critical_road_elev,
        line_dash="dash",
        line_color="#fb7185",
        line_width=2,
        annotation_text=f"Ngưỡng chết máy {vehicle_labels.get(vehicle_type, '')}: mặt đường < {critical_road_elev}m",
        annotation_position="bottom right",
        annotation_font=dict(color="#fda4af", size=11, family=APPLE_FONT_STACK),
    )

    fig.update_layout(
        title=dict(
            text="<b>⛰️ Mặt cắt Địa hình 3D & Lòng chảo Ngập nước (OpenRouteService Profile)</b>",
            font=dict(size=15, color="#f8fafc", family=APPLE_FONT_STACK),
            x=0.0,
        ),
        xaxis=dict(
            title="Khoảng cách di chuyển dọc tuyến (m) — [Dải màu đáy: Đỏ = Ngập sâu | Xanh = Khô ráo]",
            gridcolor="rgba(255,255,255,0.07)",
            tickfont=dict(color="#cbd5e1"),
            title_font=dict(color="#94a3b8", size=12),
        ),
        yaxis=dict(
            title="Cao độ mặt đường & Mực nước (m)",
            range=[0.95, 2.62],
            gridcolor="rgba(255,255,255,0.07)",
            tickfont=dict(color="#cbd5e1"),
            title_font=dict(color="#94a3b8", size=12),
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15, 23, 42, 0.35)",
        font=dict(family=APPLE_FONT_STACK, color="#e2e8f0"),
        height=385,
        margin=dict(l=25, r=25, t=52, b=25),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(color="#e2e8f0", size=11),
            bgcolor="rgba(15, 23, 42, 0.45)",
        ),
        hoverlabel=dict(
            bgcolor="rgba(15, 23, 42, 0.92)",
            bordercolor="rgba(255, 255, 255, 0.25)",
            font=dict(family=APPLE_FONT_STACK, size=12, color="#f8fafc"),
        ),
    )
    return fig


def build_flood_hub_forecast_chart(rain_level: RainLevel = RainLevel.MEDIUM) -> go.Figure:
    """
    Dựng Biểu đồ Dự báo Thủy văn & Triều cường Trạm Phú An (Sông Sài Gòn):
    - Đường xanh dương nét liền (Quá khứ -> Now) + tô nền xanh nhạt.
    - Đường xanh dương chấm đứt (Now -> Tương lai dự báo) + tô nền xanh mờ.
    - Vạch dọc nét đứt 'Now' và 3 ngưỡng cảnh báo: Warning (1.40m), Danger (1.50m), Extreme (1.60m).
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

    # 1. Đường thực đo trong quá khứ đến Now
    fig.add_trace(
        go.Scatter(
            x=past_dates,
            y=past_levels,
            mode="lines",
            name="Mực nước đã đo (Trạm Phú An)",
            line=dict(color="#38bdf8", width=3.8),
            fill="tozeroy",
            fillcolor="rgba(56, 189, 248, 0.20)",
            hovertemplate="📅 Ngày %{x}<br>🌊 Mực nước đo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 2. Đường dự báo từ Now về tương lai
    fig.add_trace(
        go.Scatter(
            x=future_dates,
            y=future_levels,
            mode="lines",
            name="Dự báo thủy triều & mưa",
            line=dict(color="#60a5fa", width=3.8, dash="dot"),
            fill="tozeroy",
            fillcolor="rgba(96, 165, 250, 0.10)",
            hovertemplate="📅 Ngày %{x} (Dự báo)<br>🌊 Mực nước dự báo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 3. Ba đường ngưỡng cảnh báo ngang (Warning / Danger / Extreme)
    thresholds = [
        ("🟠 Warning (Báo động I - 1.40m)", 1.40, "#fbbf24"),
        ("🔴 Danger (Báo động II - 1.50m)", 1.50, "#f87171"),
        ("🟤 Extreme (Báo động III - 1.60m)", 1.60, "#c084fc"),
    ]
    all_x = past_dates + future_dates[1:]
    for name, y_val, color in thresholds:
        fig.add_trace(
            go.Scatter(
                x=[all_x[0], all_x[-1]],
                y=[y_val, y_val],
                mode="lines",
                name=name,
                line=dict(color=color, width=2.2),
                hovertemplate=f"<b>{name}</b><extra></extra>",
            )
        )

    # 4. Vạch dọc nét đứt 'Now'
    fig.add_vline(
        x=now_label,
        line_dash="dash",
        line_color="#94a3b8",
        line_width=2.2,
    )
    fig.add_annotation(
        x=now_label,
        y=1.72,
        text="<b>Now</b>",
        showarrow=False,
        xanchor="left",
        xshift=6,
        font=dict(size=13, color="#e2e8f0", family=APPLE_FONT_STACK),
    )

    fig.update_layout(
        title=dict(
            text="<b>🌊 Dự báo Thủy triều & Mực nước Ngập — Trạm Phú An (Sông Sài Gòn)</b>",
            font=dict(size=15, color="#f8fafc", family=APPLE_FONT_STACK),
            x=0.0,
            xanchor="left",
            y=0.95,
            yanchor="top",
        ),
        xaxis=dict(
            title="Thời gian (Tháng/Ngày)",
            gridcolor="rgba(255,255,255,0.07)",
            tickfont=dict(color="#cbd5e1"),
            title_font=dict(color="#94a3b8", size=12),
        ),
        yaxis=dict(
            title="Mực nước (m - Hòn Dấu)",
            range=[1.0, 1.78],
            gridcolor="rgba(255,255,255,0.07)",
            tickfont=dict(color="#cbd5e1"),
            title_font=dict(color="#94a3b8", size=12),
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15, 23, 42, 0.35)",
        font=dict(family=APPLE_FONT_STACK, color="#e2e8f0"),
        height=350,
        margin=dict(l=55, r=25, t=60, b=45),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.22,
            xanchor="center",
            x=0.5,
            font=dict(color="#e2e8f0", size=11),
        ),
        hoverlabel=dict(
            bgcolor="rgba(15, 23, 42, 0.92)",
            bordercolor="rgba(255, 255, 255, 0.25)",
            font=dict(family=APPLE_FONT_STACK, size=12, color="#f8fafc"),
        ),
    )
    return fig


def _build_3d_terrain_surface_figure(
    computation: ComputationResult,
    origin_name: str,
    dest_name: str,
) -> go.Figure:
    """
    Dựng Mô hình Địa hình 3D (3D DEM Terrain Surface + Tòa cao ốc + Nhà mặt đất + Hồ nước ngập).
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

    # 1. Bề mặt Địa hình 3D
    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=z_surface,
            colorscale=[
                [0.0, "#7c2d12"],
                [0.35, "#d97706"],
                [0.65, "#65a30d"],
                [1.0, "#10b981"],
            ],
            opacity=0.88,
            showscale=False,
            name="Địa hình mặt đất (DEM)",
            hovertemplate="Khoảng cách: %{x:.0f}m<br>Phương ngang: %{y:.0f}m<br>Cao độ nền đất: <b>%{z:.2f}m</b><extra>Địa hình</extra>",
        )
    )

    # 2. Mặt nước ngập 3D bán trong suốt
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

    # 3. Tuyến đường ngắn nhất P_short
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

    # 4. Tuyến đường tránh ngập P_safe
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

    # 5. Các Tòa Cao Ốc & Nhà Mặt Đất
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
            font=dict(size=15, color="#f8fafc", family=APPLE_FONT_STACK),
            x=0.0,
            xanchor="left",
        ),
        scene=dict(
            xaxis=dict(title="Khoảng cách dọc tuyến (m)", backgroundcolor="rgba(15,23,42,0.5)", gridcolor="rgba(255,255,255,0.1)"),
            yaxis=dict(title="Mặt cắt ngang đô thị (m)", backgroundcolor="rgba(15,23,42,0.5)", gridcolor="rgba(255,255,255,0.1)"),
            zaxis=dict(title="Cao độ địa hình & Công trình (m)", range=[1.1, 4.2], backgroundcolor="rgba(15,23,42,0.5)", gridcolor="rgba(255,255,255,0.1)"),
            camera=dict(eye=dict(x=-1.55, y=-1.35, z=0.85)),
            aspectmode="manual",
            aspectratio=dict(x=1.6, y=1.0, z=0.75),
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family=APPLE_FONT_STACK, color="#e2e8f0"),
        height=470,
        margin=dict(l=10, r=10, t=50, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=0.96, xanchor="left", x=0.0, font=dict(color="#e2e8f0")),
    )
    return fig3d

