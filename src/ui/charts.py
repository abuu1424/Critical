"""
src/ui/charts.py
Module trực quan hóa biểu đồ khoa học 2D & 3D (Plotly) theo phong cách Modern GIS SaaS (Light Theme):
1. build_ors_elevation_chart: Mặt cắt dọc 3D kiểu OpenRouteService (Khối địa hình + Túi nước ngập + Dải màu rủi ro).
2. build_flood_hub_forecast_chart: Dự báo Thủy văn & Triều cường Trạm Phú An (Sông Sài Gòn).
3. _build_3d_terrain_surface_figure: Mô hình Địa hình 3D Lòng chảo DEM + Tòa cao ốc + Nhà mặt đất.
"""

import math
from datetime import datetime, timedelta
from typing import List
import plotly.graph_objects as go

from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType
from src.ui.route_presentation import route_presentation

SAAS_FONT_STACK = "'Be Vietnam Pro', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif"


def build_ors_elevation_chart(
    computation: ComputationResult,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    water_surface_m: float = 1.85,
) -> go.Figure:
    """
    Dựng Biểu đồ Mặt cắt Dọc 3D theo phong cách OpenRouteService (ORS) kết hợp giao diện Modern GIS SaaS:
    - Lớp 1 (Terrain Silhouette): Tô đặc khối đất địa hình bên dưới tuyến đường để thấy rõ hình dạng lòng chảo.
    - Lớp 2 (Flood Water Pocket): Tô lớp nước ngập màu xanh dương trong suốt lấp đầy các khúc trũng thấp hơn mực nước.
    - Lớp 3 (ORS Risk Color Strip): Thanh dải màu Xanh - Đỏ dưới đáy biểu đồ thể hiện rủi ro từng đoạn 75m.
    """
    fig = go.Figure()
    presentation = route_presentation(computation)

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile
    clearance_cm = vehicle_type.safe_clearance_m * 100.0

    def get_status_desc(sink_depth_m: float) -> str:
        """Describe illustrative depth without turning terrain into route clearance."""
        if not presentation.can_navigate:
            return presentation.message
        depth_cm = max(0.0, (water_surface_m - (2.5 - sink_depth_m)) * 100.0)
        if depth_cm >= clearance_cm:
            return f"Ngập ~{depth_cm:.0f}cm (Vượt ngưỡng gầm xe {clearance_cm:.0f}cm - Dễ chết máy!)"
        elif depth_cm >= 8.0:
            return f"Ngập nhẹ ước tính ~{depth_cm:.0f}cm"
        return "Độ sâu minh họa ~0cm; không bảo đảm không ngập"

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
                fillcolor="rgba(59, 130, 246, 0.22)",
                line=dict(color="#3B82F6", width=1.8, dash="dot"),
                name=f"💧 Lớp nước ngập lấp lòng chảo (Mực nước {water_surface_m:.2f}m)",
                hoverinfo="skip",
            )
        )

    # 2. Khối địa hình đặc (OpenRouteService Terrain Silhouette) cho Tuyến tránh ngập P_safe
    if safe_pts:
        x_safe = [p.cumulative_distance_m for p in safe_pts]
        y_safe = [p.elevation_m for p in safe_pts]
        custom_safe = [
            [presentation.label, get_status_desc(p.sink_depth_m)]
            for p in safe_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=x_safe,
                y=y_safe,
                mode="lines+markers",
                name=presentation.label,
                fill="tozeroy",
                fillcolor=presentation.fill,
                line=dict(color=presentation.color, width=3.2),
                marker=dict(size=6, color=presentation.color, line=dict(width=1, color="#ffffff")),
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
                line=dict(color="#EF4444", width=3.0, dash="dash"),
                marker=dict(size=6, color="#EF4444", line=dict(width=1, color="#ffffff")),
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
            seg_color = "#EF4444" if p_curr.elevation_m < water_surface_m else "#D97706"
            fig.add_shape(
                type="rect",
                x0=p_curr.cumulative_distance_m,
                x1=p_next.cumulative_distance_m,
                y0=0.95,
                y1=1.05,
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
        line_color="#EF4444",
        line_width=1.8,
        annotation_text=f"Ngưỡng ngập gầm {vehicle_labels.get(vehicle_type, '')}: mặt đường < {critical_road_elev}m",
        annotation_position="bottom right",
        annotation_font=dict(color="#B91C1C", size=11, family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(
            text="<b>⛰️ Mặt cắt Địa hình & Độ sâu Ngập nước dọc Tuyến (OpenRouteService Profile)</b>",
            font=dict(size=14, color="#102A43", family=SAAS_FONT_STACK),
            x=0.0,
        ),
        xaxis=dict(
            title="Khoảng cách dọc tuyến (m) — Màu dải đáy chỉ minh họa địa hình",
            gridcolor="#E2E8F0",
            tickfont=dict(color="#486581"),
            title_font=dict(color="#486581", size=11),
        ),
        yaxis=dict(
            title="Cao độ mặt đường & Mực nước (m)",
            range=[0.95, 2.62],
            gridcolor="#E2E8F0",
            tickfont=dict(color="#486581"),
            title_font=dict(color="#486581", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F8FAFC",
        font=dict(family=SAAS_FONT_STACK, color="#102A43"),
        height=320,
        margin=dict(l=45, r=20, t=42, b=35),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(color="#102A43", size=11),
            bgcolor="rgba(255,255,255,0.85)",
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CBD5E1",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#102A43"),
        ),
    )
    return fig


def build_flood_hub_forecast_chart(rain_level: RainLevel = RainLevel.MEDIUM) -> go.Figure:
    """
    Dựng Biểu đồ Mực nước / Triều tại trạm Phú An (Sông Sài Gòn) theo thiết kế Modern GIS SaaS:
    - Đường teal/xanh nét liền (Quá khứ -> Now) + tô nền xanh ngọc nhạt.
    - Đường xanh chấm đứt (Now -> Tương lai dự báo) + tô nền mờ.
    - Vạch dọc nét đứt 'Now' kèm điểm đánh dấu và 3 ngưỡng cảnh báo: Warning (1.40m), Danger (1.50m), Extreme (1.60m).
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
    now_level = past_levels[-1] if past_levels else 1.48
    fig = go.Figure()

    # 1. Đường thực đo trong quá khứ đến Now (màu Teal chủ đạo #0F766E / #10B981)
    fig.add_trace(
        go.Scatter(
            x=past_dates,
            y=past_levels,
            mode="lines",
            name="Mực nước đã đo (Trạm Phú An)",
            line=dict(color="#0F766E", width=3.2, shape="spline"),
            fill="tozeroy",
            fillcolor="rgba(15, 118, 110, 0.16)",
            hovertemplate="📅 Ngày %{x}<br>🌊 Mực nước đo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 2. Đường dự báo từ Now về tương lai
    fig.add_trace(
        go.Scatter(
            x=future_dates,
            y=future_levels,
            mode="lines+markers",
            name="Dự báo thủy triều & mưa",
            line=dict(color="#0D9488", width=3.0, dash="dot", shape="spline"),
            marker=dict(size=5, color="#0F766E"),
            fill="tozeroy",
            fillcolor="rgba(20, 184, 166, 0.10)",
            hovertemplate="📅 Ngày %{x} (Dự báo)<br>🌊 Mực nước dự báo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 3. Ba đường ngưỡng cảnh báo ngang (Warning / Danger / Extreme)
    thresholds = [
        ("🟡 Nguy cơ thấp (Báo động I - 1.40m)", 1.40, "#EAB308"),
        ("🟠 Nguy cơ TB (Báo động II - 1.50m)", 1.50, "#F59E0B"),
        ("🔴 Nguy cơ cao (Báo động III - 1.60m)", 1.60, "#EF4444"),
    ]
    all_x = past_dates + future_dates[1:]
    for name, y_val, color in thresholds:
        fig.add_trace(
            go.Scatter(
                x=[all_x[0], all_x[-1]],
                y=[y_val, y_val],
                mode="lines",
                name=name,
                line=dict(color=color, width=1.6, dash="dash"),
                hovertemplate=f"<b>{name}</b><extra></extra>",
            )
        )

    # 4. Vạch dọc nét đứt 'Now'
    fig.add_vline(
        x=now_label,
        line_dash="dash",
        line_color="#486581",
        line_width=1.8,
    )
    fig.add_annotation(
        x=now_label,
        y=max(1.66, now_level + 0.08),
        text=f"<b>Now ({now_level:.2f}m)</b>",
        showarrow=False,
        xanchor="center",
        bgcolor="#102A43",
        bordercolor="#102A43",
        borderpad=3,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(
            text="<b>🌊 Mực nước / Triều tại trạm Phú An (Sông Sài Gòn)</b>",
            font=dict(size=14, color="#102A43", family=SAAS_FONT_STACK),
            x=0.0,
            xanchor="left",
            y=0.96,
            yanchor="top",
        ),
        xaxis=dict(
            title="",
            gridcolor="#F1F5F9",
            tickfont=dict(color="#486581", size=11),
        ),
        yaxis=dict(
            title="Mực nước (m)",
            range=[1.0, 1.76],
            gridcolor="#F1F5F9",
            tickfont=dict(color="#486581", size=11),
            title_font=dict(color="#486581", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#102A43"),
        height=230,
        margin=dict(l=48, r=16, t=36, b=28),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.18,
            xanchor="center",
            x=0.5,
            font=dict(color="#486581", size=10),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CBD5E1",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#102A43"),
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
    presentation = route_presentation(computation)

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
    f_z = [safe_pts[0].elevation_m if safe_pts else 2.5] + [pt.elevation_m for pt in safe_pts]
    fig3d.add_trace(
        go.Scatter3d(
            x=f_x,
            y=f_y,
            z=f_z,
            mode="lines+markers",
            name=presentation.label,
            line=dict(color=presentation.color, width=10),
            marker=dict(size=4, color=presentation.color),
            hovertemplate=presentation.label + "<br>Cự ly: %{x:.0f}m<br>Cao độ ước tính: %{z:.2f}m<extra></extra>",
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
            line=dict(color="#0F766E", width=16),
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
            font=dict(size=14, color="#102A43", family=SAAS_FONT_STACK),
            x=0.0,
            xanchor="left",
        ),
        scene=dict(
            xaxis=dict(title="Khoảng cách dọc tuyến (m)", backgroundcolor="#F8FAFC", gridcolor="#CBD5E1"),
            yaxis=dict(title="Mặt cắt ngang đô thị (m)", backgroundcolor="#F8FAFC", gridcolor="#CBD5E1"),
            zaxis=dict(title="Cao độ địa hình & Công trình (m)", range=[1.1, 4.2], backgroundcolor="#F8FAFC", gridcolor="#CBD5E1"),
            camera=dict(eye=dict(x=-1.55, y=-1.35, z=0.85)),
            aspectmode="manual",
            aspectratio=dict(x=1.6, y=1.0, z=0.75),
        ),
        paper_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#102A43"),
        height=440,
        margin=dict(l=10, r=10, t=42, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=0.96, xanchor="left", x=0.0, font=dict(color="#102A43")),
    )
    return fig3d
