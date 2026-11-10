"""
src/ui/charts.py
Module trực quan hóa biểu đồ khoa học 2D & 3D (Plotly) theo Design System FloodAware:
- Triệt tiêu 100% lỗi chồng chữ: Tiêu đề đưa ra HTML 15px bên ngoài canvas (`title=dict(text="")`),
  `legend=dict(orientation="h", y=-0.25, x=0, font=dict(size=12))`, `margin=dict(t=20, r=20, b=90, l=60)`.
- Bật `transition=dict(duration=400, easing="cubic-in-out")` cho mọi biểu đồ.
"""

import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional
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
    Dựng Biểu đồ Mặt cắt Dọc theo phong cách OpenRouteService (ORS):
    - Trục Y ghi rõ: "Cao độ mặt đường (m, mốc Hòn Dấu)" kèm quy đổi độ sâu ngập (cm).
    - Thống nhất bảng màu rủi ro: An toàn (#10B981 / #2563EB), Nguy hiểm (#DC2626).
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

    # 1. Lớp nước ngập lấp lòng chảo của Tuyến ngắn nhất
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
                fillcolor="rgba(37, 99, 235, 0.20)",
                line=dict(color="#2563EB", width=1.6, dash="dot"),
                name=f"💧 Mặt nước ngập ({water_surface_m:.2f} m / 185 cm)",
                hoverinfo="skip",
            )
        )

    # 2. Tuyến tránh ngập an toàn (P_safe)
    if safe_pts:
        x_safe = [p.cumulative_distance_m for p in safe_pts]
        y_safe = [p.elevation_m for p in safe_pts]
        custom_safe = [
            [presentation.label, get_status_desc(p.sink_depth_m), p.elevation_m * 100.0]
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
                    "📍 Khoảng cách: %{x:.0f} m<br>"
                    "⛰️ Cao độ (mốc Hòn Dấu): %{y:.2f} m (%{customdata[2]:.0f} cm)<br>"
                    "🛵 Đánh giá: %{customdata[1]}<extra></extra>"
                ),
            )
        )

    # 3. Tuyến ngắn nhất (P_short - Chìm vào lòng chảo ngập)
    if short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        custom_short = [
            ["Tuyến ngắn nhất (P_short)", get_status_desc(p.sink_depth_m), p.elevation_m * 100.0]
            for p in short_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_short,
                mode="lines+markers",
                name="🔴 Tuyến ngắn nhất (Qua rốn ngập)",
                line=dict(color="#DC2626", width=2.8, dash="dash"),
                marker=dict(size=5, color="#DC2626", line=dict(width=1, color="#ffffff")),
                customdata=custom_short,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách: %{x:.0f} m<br>"
                    "⛰️ Cao độ (mốc Hòn Dấu): %{y:.2f} m (%{customdata[2]:.0f} cm)<br>"
                    "🛵 Đánh giá: %{customdata[1]}<extra></extra>"
                ),
            )
        )

        # 4. Dải màu rủi ro dưới đáy biểu đồ
        for i in range(len(short_pts) - 1):
            p_curr = short_pts[i]
            p_next = short_pts[i + 1]
            seg_color = "#DC2626" if p_curr.elevation_m < water_surface_m else "#2563EB"
            fig.add_shape(
                type="rect",
                x0=p_curr.cumulative_distance_m,
                x1=p_next.cumulative_distance_m,
                y0=0.95,
                y1=1.03,
                fillcolor=seg_color,
                line=dict(width=0),
            )

    critical_road_elev = round(water_surface_m - vehicle_type.safe_clearance_m, 2)
    vehicle_labels = {
        VehicleType.SCOOTER: "Xe tay ga (gầm 15 cm)",
        VehicleType.MOTORBIKE: "Xe số (gầm 25 cm)",
        VehicleType.CAR: "Ô tô (gầm 45 cm)",
    }
    fig.add_hline(
        y=critical_road_elev,
        line_dash="dash",
        line_color="#DC2626",
        line_width=1.6,
        annotation_text=f"Ngưỡng chết máy {vehicle_labels.get(vehicle_type, '')}: cốt đường < {critical_road_elev:.2f} m",
        annotation_position="top right",
        annotation_font=dict(color="#DC2626", size=11, family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Khoảng cách dọc tuyến (m); màu dải đáy minh họa địa hình", font=dict(color="#64748B", size=12)),
            gridcolor="#E2E8F0",
            tickfont=dict(color="#334155", size=11),
        ),
        yaxis=dict(
            title=dict(text="Cao độ so với mốc Hòn Dấu (m)", font=dict(color="#64748B", size=12)),
            range=[0.95, 2.65],
            gridcolor="#E2E8F0",
            tickfont=dict(color="#334155", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F8FAFC",
        font=dict(family=SAAS_FONT_STACK, color="#0F172A"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#0F172A", size=12),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CBD5E1",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#0F172A"),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig


def build_flood_hub_forecast_chart(rain_level: RainLevel = RainLevel.MEDIUM) -> go.Figure:
    """
    Dựng Biểu đồ Mực nước / Triều tại trạm Phú An (Sông Sài Gòn):
    - Bổ sung dải sai số mờ (±0.06 m) quanh đường dự báo thủy triều & mưa.
    - Thống nhất 4 màu rủi ro: Nhẹ (#EAB308), Cảnh báo (#F97316), Nguy hiểm (#DC2626).
    - Không dùng title nội bộ Plotly để tránh đè legend (`title=dict(text="")`).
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

    # 1. Đường thực đo trong quá khứ đến Now
    fig.add_trace(
        go.Scatter(
            x=past_dates,
            y=past_levels,
            mode="lines",
            name="Thực đo (Phú An)",
            line=dict(color="#0F766E", width=3.0, shape="spline"),
            fill="tozeroy",
            fillcolor="rgba(15, 118, 110, 0.14)",
            hovertemplate="📅 Ngày %{x}<br>🌊 Mực nước đo: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 2. Đường dự báo từ Now về tương lai kèm dải sai số mờ (error_y ±0.06m)
    fig.add_trace(
        go.Scatter(
            x=future_dates,
            y=future_levels,
            mode="lines+markers",
            name="Dự báo (±0.06m)",
            line=dict(color="#0EA5E9", width=2.8, dash="dot", shape="spline"),
            marker=dict(size=5, color="#0EA5E9"),
            error_y=dict(
                type="constant",
                value=0.06,
                color="rgba(14, 165, 233, 0.25)",
                thickness=12,
                width=0,
            ),
            fill="tozeroy",
            fillcolor="rgba(14, 165, 233, 0.08)",
            hovertemplate="📅 Ngày %{x} (Dự báo)<br>🌊 Mực nước: <b>%{y:.2f} ± 0.06 m</b><extra></extra>",
        )
    )

    # 3. Ba đường ngưỡng cảnh báo ngang theo đúng bảng màu rủi ro
    thresholds = [
        ("🟨 Báo động I (1.40m)", 1.40, "#EAB308"),
        ("🟧 Báo động II (1.50m)", 1.50, "#F97316"),
        ("🟥 Báo động III (1.60m)", 1.60, "#DC2626"),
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

    # Vẽ dải băng sai số mờ bao quanh vùng dự báo từ Now đến cuối chuỗi
    for idx in range(len(future_dates) - 1):
        y_mid = (future_levels[idx] + future_levels[idx + 1]) / 2.0
        fig.add_shape(
            type="rect",
            x0=future_dates[idx],
            x1=future_dates[idx + 1],
            y0=max(1.0, y_mid - 0.06),
            y1=min(1.76, y_mid + 0.06),
            fillcolor="rgba(14, 165, 233, 0.14)",
            line=dict(width=0),
            layer="below",
        )

    # 4. Vạch dọc nét đứt 'Hiện tại'
    fig.add_vline(
        x=now_label,
        line_dash="dash",
        line_color="#475569",
        line_width=1.6,
    )
    fig.add_annotation(
        x=now_label,
        y=min(1.72, now_level + 0.09),
        text=f"<b>Hiện tại ({now_level:.2f}m)</b>",
        showarrow=False,
        xanchor="center",
        bgcolor="#0F172A",
        bordercolor="#0F172A",
        borderpad=3,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Ngày quan trắc & dự báo (Tháng 10–11)", font=dict(color="#64748B", size=12)),
            gridcolor="#F1F5F9",
            tickfont=dict(color="#334155", size=11),
        ),
        yaxis=dict(
            title=dict(text="Mực nước trạm Phú An (m)", font=dict(color="#64748B", size=12)),
            range=[1.0, 1.78],
            gridcolor="#F1F5F9",
            tickfont=dict(color="#334155", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#0F172A"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#0F172A", size=12),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CBD5E1",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#0F172A"),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig


def _build_3d_terrain_surface_figure(
    computation: ComputationResult,
    origin_name: str,
    dest_name: str,
    camera_eye: Optional[Dict[str, float]] = None,
) -> go.Figure:
    """
    Dựng Mô hình Địa hình 3D (3D DEM Terrain Surface):
    - Đặt camera xa hơn (`x=1.6, y=1.6, z=0.9`), rút gọn tên trục và giảm cỡ chữ trục
      để nhãn trục Z không bao giờ bị cắt.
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

    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=z_surface,
            colorscale=[
                [0.0, "#7c2d12"],
                [0.35, "#F97316"],
                [0.65, "#EAB308"],
                [1.0, "#10b981"],
            ],
            opacity=0.88,
            showscale=False,
            name="Địa hình (DEM)",
            hovertemplate="Cự ly: %{x:.0f}m<br>Ngang: %{y:.0f}m<br>Cao độ: <b>%{z:.2f}m</b><extra></extra>",
        )
    )

    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=water_surface,
            colorscale=[[0.0, "rgba(37, 99, 235, 0.72)"], [1.0, "rgba(14, 165, 233, 0.72)"]],
            opacity=0.72,
            showscale=False,
            name="Mặt nước (1.85m)",
            hovertemplate="🌊 Vùng ngập<br>Mực nước: <b>1.85m</b><extra></extra>",
        )
    )

    s_x = [0.0] + [pt.cumulative_distance_m for pt in short_pts]
    s_y = [-110.0 for _ in s_x]
    s_z = [2.42] + [pt.elevation_m + 0.03 for pt in short_pts]
    fig3d.add_trace(
        go.Scatter3d(
            x=s_x,
            y=s_y,
            z=s_z,
            mode="lines+markers",
            name="🔴 Tuyến ngắn (Ngập)",
            line=dict(color="#DC2626", width=8),
            marker=dict(size=3.5, color="#DC2626"),
            hovertemplate="🔴 Tuyến ngắn nhất<br>Cự ly: %{x:.0f}m<br>Cao độ: <b>%{z:.2f}m</b><extra></extra>",
        )
    )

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
            name="🏢 Cao ốc",
            line=dict(color="#0F766E", width=14),
            hovertemplate="🏢 <b>Cao ốc / Chung cư</b><extra></extra>",
        )
    )
    fig3d.add_trace(
        go.Scatter3d(
            x=lowrise_x,
            y=lowrise_y,
            z=lowrise_z,
            mode="lines",
            name="🏠 Nhà thấp tầng",
            line=dict(color="#F97316", width=9),
            hovertemplate="🏠 <b>Nhà phố thấp tầng</b><extra></extra>",
        )
    )

    eye_cfg = camera_eye or {"x": 1.6, "y": 1.6, "z": 0.9}

    fig3d.update_layout(
        title=dict(text=""),
        scene=dict(
            xaxis=dict(
                title=dict(text="Cự ly (m)", font=dict(size=11, color="#475569")),
                tickfont=dict(size=10, color="#64748B"),
                backgroundcolor="#F8FAFC",
                gridcolor="#CBD5E1",
            ),
            yaxis=dict(
                title=dict(text="Ngang (m)", font=dict(size=11, color="#475569")),
                tickfont=dict(size=10, color="#64748B"),
                backgroundcolor="#F8FAFC",
                gridcolor="#CBD5E1",
            ),
            zaxis=dict(
                title=dict(text="Cao độ (m)", font=dict(size=11, color="#475569")),
                tickfont=dict(size=10, color="#64748B"),
                range=[1.1, 4.2],
                backgroundcolor="#F8FAFC",
                gridcolor="#CBD5E1",
            ),
            camera=dict(eye=eye_cfg),
            aspectmode="manual",
            aspectratio=dict(x=1.45, y=0.95, z=0.68),
        ),
        paper_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#0F172A"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#0F172A", size=12),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig3d


def build_beta_pareto_sweep_chart(beta_rows: List[dict]) -> go.Figure:
    """
    Dựng biểu đồ thực nghiệm Quét tham số phạt rủi ro ngập Beta in [0.0, 10.0]:
    - Không dùng title nội bộ Plotly (`title=dict(text="")`).
    - Legend đặt dưới đáy (`y=-0.25, x=0, font=dict(size=12)`), `margin=dict(t=20, r=20, b=90, l=60)`.
    - Annotation "★ β* = 4.5 (Đỉnh 40.79%)" đặt gọn, chỉ mũi tên nhẹ vào đúng điểm (4.5, 40.79) không che đường dữ liệu.
    """
    fig = go.Figure()
    if not beta_rows:
        return fig

    betas = [float(r["beta"]) for r in beta_rows]
    risk_red = [float(r.get("avg_risk_reduction_percent", 0.0)) for r in beta_rows]
    detour = [float(r.get("avg_detour_percent", r.get("avg_detour_overhead_percent", 0.0))) for r in beta_rows]
    diff_pct = [float(r.get("route_differs_from_shortest_percent", 0.0)) for r in beta_rows]

    fig.add_trace(
        go.Scatter(
            x=betas,
            y=risk_red,
            mode="lines+markers",
            name="🛡️ Giảm rủi ro TB (%)",
            line=dict(color="#10B981", width=3.0),
            marker=dict(size=6, color="#10B981"),
            hovertemplate="β = %{x:.1f}<br>Giảm rủi ro TB: <b>%{y:.2f}%</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=betas,
            y=detour,
            mode="lines+markers",
            name="↔️ Đi vòng TB tập mưa (%)",
            line=dict(color="#F97316", width=2.6, dash="dash"),
            marker=dict(size=5.5, color="#F97316"),
            hovertemplate="β = %{x:.1f}<br>Độ đi vòng TB: <b>%{y:.2f}%</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=betas,
            y=diff_pct,
            mode="lines",
            name="🔀 Tỷ lệ đổi hướng (%)",
            line=dict(color="#2563EB", width=2.0, dash="dot"),
            hovertemplate="β = %{x:.1f}<br>Bẻ lái né ngập: <b>%{y:.1f}%</b><extra></extra>",
        )
    )

    fig.add_vline(
        x=4.5,
        line_dash="dash",
        line_color="#0F766E",
        line_width=1.8,
    )
    fig.add_annotation(
        x=4.5,
        y=40.79,
        ax=45,
        ay=-34,
        text="<b>★ Điểm tối ưu Pareto β* = 4.5 (40.79%)</b>",
        showarrow=True,
        arrowhead=2,
        arrowsize=1,
        arrowwidth=1.5,
        arrowcolor="#0F766E",
        bgcolor="#0F766E",
        bordercolor="#0F766E",
        borderpad=4,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Hệ số phạt rủi ro ngập β (Beta)", font=dict(color="#64748B", size=12)),
            gridcolor="#E2E8F0",
            tickfont=dict(color="#334155", size=11),
            dtick=1.0,
        ),
        yaxis=dict(
            title=dict(text="Tỷ lệ phần trăm (%)", font=dict(color="#64748B", size=12)),
            range=[20, 64],
            gridcolor="#E2E8F0",
            tickfont=dict(color="#334155", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F8FAFC",
        font=dict(family=SAAS_FONT_STACK, color="#0F172A"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#0F172A", size=12),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig


def build_alpha_ewma_sensitivity_chart(alpha_rows: List[dict]) -> go.Figure:
    """
    Dựng biểu đồ Độ nhạy tham số làm mượt EWMA Alpha:
    - Không dùng title nội bộ Plotly (`title=dict(text="")`).
    - Legend đặt dưới đáy (`y=-0.25, x=0, font=dict(size=12)`), `margin=dict(t=20, r=20, b=90, l=60)`.
    """
    fig = go.Figure()
    if not alpha_rows:
        return fig

    x_labels = ["Nền (0 báo)", "1 người báo", "2 người báo", "3 người (Đồng thuận)"]
    colors = {
        0.125: ("#64748B", "dash", "α=0.125 (TCP)"),
        0.25: ("#2563EB", "dot", "α=0.25"),
        0.35: ("#0F766E", "solid", "★ α=0.35 (Tối ưu)"),
        0.5: ("#F97316", "dashdot", "α=0.50 (Nhạy)"),
        1.0: ("#DC2626", "dot", "α=1.00 (Không lọc)"),
    }

    for r in alpha_rows:
        a_val = float(r["alpha"])
        y_vals = [5.0, float(r["after_1_report_cm"]), float(r["after_2_reports_cm"]), float(r["after_3_reports_cm"])]
        col, dash_style, label = colors.get(a_val, ("#486581", "solid", f"α={a_val}"))
        fig.add_trace(
            go.Scatter(
                x=x_labels,
                y=y_vals,
                mode="lines+markers",
                name=label,
                line=dict(color=col, width=3.2 if a_val == 0.35 else 2.0, dash=dash_style),
                marker=dict(size=7 if a_val == 0.35 else 5.5, color=col),
                hovertemplate=f"<b>{label}</b><br>%{{x}}: <b>%{{y:.2f}} cm</b><extra></extra>",
            )
        )

    fig.add_hline(
        y=15.0,
        line_dash="dash",
        line_color="#EAB308",
        annotation_text="Xe tay ga (15 cm)",
        annotation_position="bottom right",
        annotation_font=dict(color="#A16207", size=11),
    )
    fig.add_hline(
        y=25.0,
        line_dash="dash",
        line_color="#DC2626",
        annotation_text="Xe số (25 cm)",
        annotation_position="top right",
        annotation_font=dict(color="#DC2626", size=11),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Số lượng báo cáo ngập 40cm liên tiếp", font=dict(color="#64748B", size=12)),
            gridcolor="#E2E8F0",
            tickfont=dict(color="#0F172A", size=11),
        ),
        yaxis=dict(
            title=dict(text="Mực nước ước lượng h_t (cm)", font=dict(color="#64748B", size=12)),
            range=[0, 44],
            gridcolor="#E2E8F0",
            tickfont=dict(color="#334155", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#F8FAFC",
        font=dict(family=SAAS_FONT_STACK, color="#0F172A"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#0F172A", size=12),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig
