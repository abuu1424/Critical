"""Biểu đồ mặt cắt dọc 2D (Elevation Profile) bằng Plotly.

Trục X: quãng đường từ điểm xuất phát (m). Trục Y: cao độ (m).
Mỗi tuyến có một đường mặt đất; phần nước đọng được tô xanh giữa mặt đất
và mặt nước. Vạch đỏ: mực nước dự báo. Vạch chấm: cao độ mà dưới đó độ sâu
nước vượt ngưỡng của phương tiện. Rê chuột để xem cao độ, độ sâu và tên đường.
"""

from __future__ import annotations

from typing import Optional

import plotly.graph_objects as go

from . import theme
from .map_view import flood_hotspots
from .view_models import RouteResult, RouteView

# Ẩn thanh công cụ Plotly cho giao diện gọn; dùng: st.plotly_chart(fig, config=PLOTLY_CONFIG)
PLOTLY_CONFIG = {"displayModeBar": False, "scrollZoom": False}

ROUTE_STYLE = {
    "short": dict(name="Tuyến ngắn nhất", color=theme.SHORT, dash="dash"),
    "safe": dict(name="Tuyến an toàn", color=theme.SAFE, dash="solid"),
}


def water_level_m(route: RouteView) -> Optional[float]:
    """Mực nước đọng cao nhất trên tuyến (None nếu khô)."""
    levels = [p.water_z_m for p in route.profile if p.depth_cm > 0]
    return max(levels) if levels else None


def _add_route_traces(fig: go.Figure, route: RouteView) -> None:
    style = ROUTE_STYLE[route.kind]
    xs = [p.distance_m for p in route.profile]
    ground = [p.ground_z_m for p in route.profile]
    water = [p.water_z_m for p in route.profile]
    custom = [[round(p.depth_cm, 1), p.road_name, p.water_z_m] for p in route.profile]

    fig.add_trace(
        go.Scatter(
            x=xs,
            y=ground,
            mode="lines",
            name=style["name"],
            legendgroup=route.kind,
            line=dict(color=style["color"], width=2.5, dash=style["dash"]),
            customdata=custom,
            hovertemplate=(
                f"<b>{style['name']}</b> · %{{customdata[1]}}<br>"
                "Mét thứ %{x:,.0f}<br>"
                "Cao độ mặt đất: %{y:.2f} m<br>"
                "Độ sâu nước: %{customdata[0]:.0f} cm<extra></extra>"
            ),
        )
    )
    if any(p.depth_cm > 0 for p in route.profile):
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=water,
                mode="lines",
                line=dict(width=0, color=theme.WATER),
                fill="tonexty",
                fillcolor=theme.WATER_FILL,
                name=f"Nước đọng – {style['name'].lower()}",
                legendgroup=route.kind,
                showlegend=False,
                hoverinfo="skip",
            )
        )
    # Nhãn trực tiếp ở cuối tuyến (mã hóa phụ, không chỉ dựa vào màu)
    fig.add_annotation(
        x=xs[-1],
        y=ground[-1],
        text=style["name"],
        showarrow=False,
        xanchor="left",
        xshift=6,
        font=dict(color=theme.INK, size=12),
    )


def build_elevation_figure(result: RouteResult, height: int = 340) -> go.Figure:
    if not result.has_routes:
        raise ValueError("Kết quả không có tuyến đường để vẽ mặt cắt")

    fig = go.Figure()
    for route in (result.p_short, result.p_safe):
        _add_route_traces(fig, route)

    limit_cm = result.vehicle.max_depth_cm
    level = max(filter(None, [water_level_m(result.p_short), water_level_m(result.p_safe)]), default=None)
    max_x = max(result.p_short.length_m, result.p_safe.length_m)

    if level is not None:
        fig.add_hline(
            y=level,
            line=dict(color=theme.DANGER, width=1.5, dash="solid"),
            annotation_text=f"Mực nước dự báo {level:.2f} m",
            annotation_position="top right",
            annotation_font=dict(color=theme.DANGER, size=11),
            annotation_bgcolor="rgba(255,255,255,0.85)",
        )
        danger_z = level - limit_cm / 100
        fig.add_hline(
            y=danger_z,
            line=dict(color=theme.DANGER, width=1, dash="dot"),
            annotation_text=f"Mặt đất thấp hơn mức này: ngập quá {limit_cm:.0f} cm ({result.vehicle.label.lower()})",
            annotation_position="bottom right",
            annotation_font=dict(color=theme.INK_MUTED, size=11),
            annotation_bgcolor="rgba(255,255,255,0.85)",
        )
        # Đánh dấu các rốn ngập (điểm sâu nhất của từng vùng nước)
        for route in (result.p_short, result.p_safe):
            route_level = water_level_m(route)
            for spot in flood_hotspots(route):
                if spot["depth_cm"] < 3 or route_level is None:
                    continue
                ground_z = route_level - spot["depth_cm"] / 100
                fig.add_trace(
                    go.Scatter(
                        x=[spot["distance_m"]],
                        y=[ground_z],
                        mode="markers",
                        marker=dict(
                            size=10,
                            color=theme.depth_color(spot["depth_cm"], limit_cm),
                            line=dict(color="#FFFFFF", width=2),
                            symbol="triangle-down",
                        ),
                        showlegend=False,
                        hovertemplate=(
                            f"<b>Rốn ngập · {spot['road_name']}</b><br>"
                            f"Sâu khoảng {spot['depth_cm']:.0f} cm<extra></extra>"
                        ),
                    )
                )
    else:
        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=0.01,
            y=0.03,
            text="Không có nước đọng trên cả hai tuyến",
            showarrow=False,
            xanchor="left",
            yanchor="bottom",
            bgcolor="rgba(255,255,255,0.85)",
            font=dict(color=theme.SAFE, size=12),
        )

    fig.update_layout(
        height=height,
        margin=dict(l=8, r=110, t=36, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=theme.SURFACE,
        font=dict(family=theme.FONT_FAMILY, color=theme.INK, size=12),
        hovermode="closest",
        hoverlabel=dict(bgcolor=theme.SURFACE, bordercolor=theme.RULE, font=dict(color=theme.INK)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0, bgcolor="rgba(0,0,0,0)"),
    )
    fig.update_xaxes(
        title_text="Quãng đường từ điểm xuất phát (m)",
        range=[0, max_x * 1.01],
        showgrid=False,
        zeroline=False,
        linecolor=theme.RULE,
        ticks="outside",
        tickcolor=theme.RULE,
        tickformat=",d",
    )
    fig.update_yaxes(
        title_text="Cao độ (m)",
        gridcolor="#E4ECF0",
        zeroline=False,
        linecolor=theme.RULE,
        tickformat=".1f",
    )
    return fig
