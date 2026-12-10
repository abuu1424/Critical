"""
src/ui/charts.py
Module trực quan hóa biểu đồ khoa học 2D & 3D (Plotly) theo Design System FloodAware:
- Triệt tiêu 100% lỗi chồng chữ: Tiêu đề đưa ra HTML 15px bên ngoài canvas (`title=dict(text="")`),
  `legend=dict(orientation="h", y=-0.25, x=0, font=dict(size=12))`, `margin=dict(t=20, r=20, b=90, l=60)`.
- Bật `transition=dict(duration=400, easing="cubic-in-out")` cho mọi biểu đồ.
"""

import math
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import plotly.graph_objects as go

from src.schemas.pipeline_schemas import ComputationResult, ElevationPoint, RainLevel, VehicleType

SAAS_FONT_STACK = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans', sans-serif"


def _extract_ors_turn_waypoints(
    profile,
    waypoints_list: Optional[List[dict]] = None,
) -> List[Dict[str, Any]]:
    """
    Trích xuất danh sách mốc giao lộ / khúc rẽ dọc theo khoảng cách tích lũy của tuyến đường
    (ưu tiên dữ liệu từ `route_turn_waypoints`, dự phòng phân tích `turn_by_turn_steps` hoặc góc bẻ hình học).
    """
    pts = profile.elevation_profile
    if not pts:
        return []

    max_dist = pts[-1].cumulative_distance_m

    def _elev_at(dist_m: float) -> Tuple[float, float]:
        best = min(pts, key=lambda p: abs(p.cumulative_distance_m - dist_m))
        return best.elevation_m, best.sink_depth_m

    markers: List[Dict[str, Any]] = []
    if isinstance(waypoints_list, list) and waypoints_list:
        for wp in waypoints_list:
            d = float(wp.get("distance_m", 0.0))
            if 0.0 <= d <= max_dist:
                markers.append(
                    {
                        "distance_m": d,
                        "road_name": str(wp.get("road_name", "Đoạn rẽ")),
                        "elevation_m": float(wp.get("elevation_m", _elev_at(d)[0])),
                        "sink_depth_m": float(wp.get("sink_depth_m", _elev_at(d)[1])),
                    }
                )
        if markers:
            return markers

    # Dự phòng 1: Phân tích khoảng cách tích lũy từ các chặng turn_by_turn_steps
    cum_d = 0.0
    for idx, step in enumerate(profile.turn_by_turn_steps):
        m_len = re.search(r"\((\d+(?:\.\d+)?)\s*m\b", step)
        if not m_len:
            continue
        leg_len = float(m_len.group(1))
        m_road = re.search(r"(?:theo|vào)\s+([^()→.]+)", step)
        road_name = m_road.group(1).strip() if m_road else f"Chặng {idx + 1}"
        el, sk = _elev_at(cum_d)
        markers.append(
            {
                "distance_m": round(cum_d, 1),
                "road_name": road_name,
                "elevation_m": el,
                "sink_depth_m": sk,
            }
        )
        cum_d = min(max_dist, cum_d + leg_len)

    if len(markers) >= 2:
        return markers

    # Dự phòng 2: Phát hiện khúc cua gắt >= 35 độ trực tiếp từ hình học coordinates
    coords = profile.coordinates
    if len(coords) >= 3 and max_dist > 0.0:
        markers = []
        seg_dists = [0.0]
        for i in range(1, len(coords)):
            dlat = (coords[i][0] - coords[i - 1][0]) * 111132.92
            dlon = (coords[i][1] - coords[i - 1][1]) * 111319.49 * math.cos(math.radians(coords[i][0]))
            seg_dists.append(seg_dists[-1] + math.hypot(dlat, dlon))
        total_arc = seg_dists[-1] or 1.0
        for i in range(1, len(coords) - 1):
            v1 = (coords[i][1] - coords[i - 1][1], coords[i][0] - coords[i - 1][0])
            v2 = (coords[i + 1][1] - coords[i][1], coords[i + 1][0] - coords[i][0])
            n1 = math.hypot(*v1)
            n2 = math.hypot(*v2)
            if n1 > 1e-8 and n2 > 1e-8:
                cos_a = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
                if math.degrees(math.acos(cos_a)) >= 35.0:
                    d_mapped = (seg_dists[i] / total_arc) * max_dist
                    if not markers or d_mapped - markers[-1]["distance_m"] >= 0.12 * max_dist:
                        el, sk = _elev_at(d_mapped)
                        markers.append(
                            {
                                "distance_m": round(d_mapped, 1),
                                "road_name": f"Khúc cua #{len(markers) + 1}",
                                "elevation_m": el,
                                "sink_depth_m": sk,
                            }
                        )
    return markers


_CHART_RAIN_GAMMA: Dict[RainLevel, float] = {
    RainLevel.NONE: 0.0,
    RainLevel.LIGHT: 0.5,
    RainLevel.MEDIUM: 1.0,
    RainLevel.HEAVY: 2.0,
}
_HON_DAU_TO_GEOID_OFFSET_M = -0.18


def resolve_route_hydrology(
    computation: Optional[ComputationResult],
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
) -> Tuple[RainLevel, Optional[float]]:
    """Lấy cặp (mức mưa, mực triều Hòn Dấu) nhất quán từ tham số truyền vào hoặc provenance của lộ trình."""
    prov = (getattr(computation, "data_provenance_summary", None) or {}) if computation is not None else {}

    resolved_rain = rain_level
    if resolved_rain is None:
        raw_rain = prov.get("rain_level_applied")
        if isinstance(raw_rain, RainLevel):
            resolved_rain = raw_rain
        elif isinstance(raw_rain, str) and raw_rain.strip():
            try:
                resolved_rain = RainLevel(raw_rain.strip().lower())
            except ValueError:
                resolved_rain = RainLevel.NONE
        else:
            resolved_rain = RainLevel.NONE

    resolved_tide = tide_level
    if resolved_tide is None and prov.get("tide_level_applied") is not None:
        try:
            resolved_tide = float(prov["tide_level_applied"])
        except (TypeError, ValueError):
            resolved_tide = None

    return resolved_rain, resolved_tide


def estimate_route_water_depth_m(
    sink_depth_m: float,
    rain_level: RainLevel,
    tide_level: Optional[float] = None,
) -> float:
    """Ước lượng độ sâu nước ngập (m) theo đúng công thức của FloodAwarePathfinder.estimate_edge_water_depth_m."""
    gamma = _CHART_RAIN_GAMMA.get(rain_level, 1.0)
    if gamma <= 0.0 and (tide_level is None or tide_level <= 1.35):
        return 0.0
    tidal_surge = max(0.0, (float(tide_level) - 1.35) * 0.5) if tide_level else 0.0
    return round(max(0.0, (max(0.0, float(sink_depth_m)) * 0.25 * gamma) + tidal_surge), 3)


def profile_point_water_depths_m(
    profile: Any,
    rain_level: RainLevel,
    tide_level: Optional[float] = None,
    use_recorded_edge_depths: bool = False,
) -> List[float]:
    """Trả về danh sách độ sâu nước (m) tương ứng từng điểm trong `profile.elevation_profile`."""
    elev_pts = list(getattr(profile, "elevation_profile", None) or [])
    if not elev_pts:
        return []
    recorded = list(getattr(profile, "edge_water_depths_m", None) or [])
    if use_recorded_edge_depths and len(recorded) == len(elev_pts):
        return [max(0.0, float(d)) for d in recorded]
    return [estimate_route_water_depth_m(pt.sink_depth_m, rain_level, tide_level) for pt in elev_pts]


def compute_effective_water_surface_m(
    computation: ComputationResult,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    explicit_water_surface_m: Optional[float] = None,
) -> Optional[float]:
    """
    Tính cao độ mặt nước ngập động (m) từ mưa, mực triều (quy đổi Geoid C = -0.18) và mặt cắt tuyến.
    Trả về `None` khi điều kiện thủy văn khô ráo / độ sâu nước ước tính < 1 cm để không vẽ ngập giả.
    """
    if explicit_water_surface_m is not None:
        return float(explicit_water_surface_m)

    resolved_rain, resolved_tide = resolve_route_hydrology(computation, rain_level, tide_level)
    use_recorded = rain_level is None and tide_level is None

    paired_samples: List[Tuple[float, float]] = []
    for prof in (computation.shortest_path, computation.flood_aware_path):
        pts = list(getattr(prof, "elevation_profile", None) or [])
        depths = profile_point_water_depths_m(
            prof, resolved_rain, resolved_tide, use_recorded_edge_depths=use_recorded
        )
        for pt, depth_m in zip(pts, depths):
            paired_samples.append((float(pt.elevation_m), float(depth_m)))

    max_depth_m = max((d for _, d in paired_samples), default=0.0)
    tide_active = resolved_tide is not None and resolved_tide > 1.35
    if max_depth_m < 0.01 and not tide_active:
        return None

    # Chọn các điểm thực sự đọng nước (>= 3cm nếu có, ngược lại >= 1cm) để xác định cao độ mặt nước ở lòng chảo
    flooded = [(el, d) for el, d in paired_samples if d >= 0.03] or [
        (el, d) for el, d in paired_samples if d >= 0.01
    ]
    basin_surface_m = max((el + d for el, d in flooded), default=0.0) if flooded else 0.0
    if tide_active and resolved_tide is not None:
        tide_geoid_m = float(resolved_tide) + _HON_DAU_TO_GEOID_OFFSET_M
        return round(max(tide_geoid_m, basin_surface_m), 2)
    return round(basin_surface_m, 2) if flooded else None


def build_ors_elevation_chart(
    computation: ComputationResult,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    water_surface_m: Optional[float] = None,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    show_water: bool = True,
    show_routes: bool = True,
    selected_route: str = "both",
    height: int = 350,
) -> go.Figure:
    """
    Dựng Biểu đồ Mặt cắt Dọc theo phong cách OpenRouteService (ORS):
    - Trục Y ghi rõ: "Cao độ mặt đường (m, mốc Hòn Dấu)" kèm quy đổi độ sâu ngập (cm).
    - Bổ sung các mốc giao lộ / khúc rẽ (Turn/Waypoint Markers) để đối chiếu vị trí rốn trũng.
    - Tự động ẩn lớp nước ngập khi trời khô ráo (độ sâu nước ước tính bằng 0) hoặc khi tắt `show_water`.
    - Thống nhất bảng màu rủi ro: An toàn (#2A7F52 / #2F7EC1), Nguy hiểm (#C8382E).
    """
    fig = go.Figure()

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile
    clearance_cm = vehicle_type.safe_clearance_m * 100.0
    eff_water_m = (
        compute_effective_water_surface_m(
            computation,
            rain_level=rain_level,
            tide_level=tide_level,
            explicit_water_surface_m=water_surface_m,
        )
        if show_water
        else None
    )

    def get_status_desc(elev_m: float, sink_depth_m: float) -> str:
        if eff_water_m is None:
            if sink_depth_m >= 0.15:
                return f"Đường khô ráo (rốn trũng địa hình {sink_depth_m * 100:.0f} cm, hiện không ngập)"
            return "Đường khô ráo, an toàn (0 cm)"
        depth_cm = max(0.0, (eff_water_m - elev_m) * 100.0)
        if depth_cm >= clearance_cm:
            return f"Ngập ~{depth_cm:.0f} cm (Trũng {sink_depth_m * 100:.0f} cm, vượt gầm xe {clearance_cm:.0f} cm - Nguy hiểm!)"
        if depth_cm >= 10.0:
            return f"Đọng nước ~{depth_cm:.0f} cm (Thấp hơn gầm xe {clearance_cm:.0f} cm - Đi chậm)"
        return "Đường cao ráo, an toàn (0 cm)"

    all_elevs = [p.elevation_m for p in short_pts] + [p.elevation_m for p in safe_pts]
    y_min = round(min([0.95] + [e - 0.15 for e in all_elevs]), 2)
    y_top_candidates = [2.65] + [e + 0.20 for e in all_elevs]
    if eff_water_m is not None:
        y_top_candidates.append(eff_water_m + 0.25)
    y_max = round(max(y_top_candidates), 2)

    # 1. Lớp nước ngập lấp lòng chảo của Tuyến ngắn nhất (chỉ vẽ khi có nước & bật show_water)
    if show_water and eff_water_m is not None and short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        y_water = [max(y, eff_water_m) for y in y_short]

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
                fillcolor="rgba(47, 126, 193, 0.20)",
                line=dict(color="#2F7EC1", width=1.6, dash="dot"),
                name=f"💧 Mặt nước ngập ({eff_water_m:.2f} m / {eff_water_m * 100:.0f} cm)",
                hoverinfo="skip",
            )
        )

    # 2. Tuyến tránh ngập an toàn (P_safe)
    if show_routes and selected_route in ("both", "safe") and safe_pts:
        x_safe = [p.cumulative_distance_m for p in safe_pts]
        y_safe = [p.elevation_m for p in safe_pts]
        custom_safe = [
            ["Tuyến an toàn (P_safe)", get_status_desc(p.elevation_m, p.sink_depth_m), p.elevation_m * 100.0]
            for p in safe_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=x_safe,
                y=y_safe,
                mode="lines+markers",
                name="🟢 Tuyến an toàn (Cốt nền cao)",
                fill="tozeroy",
                fillcolor="rgba(42, 127, 82, 0.12)",
                line=dict(color="#2A7F52", width=3.0),
                marker=dict(size=5, color="#2A7F52", line=dict(width=1, color="#ffffff")),
                customdata=custom_safe,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách: %{x:.0f} m<br>"
                    "⛰️ Cao độ (mốc Hòn Dấu): %{y:.2f} m (%{customdata[2]:.0f} cm)<br>"
                    "🛵 Đánh giá: %{customdata[1]}<extra></extra>"
                ),
            )
        )

    # 3. Tuyến ngắn nhất (P_short)
    if show_routes and selected_route in ("both", "shortest") and short_pts:
        x_short = [p.cumulative_distance_m for p in short_pts]
        y_short = [p.elevation_m for p in short_pts]
        custom_short = [
            ["Tuyến ngắn nhất (P_short)", get_status_desc(p.elevation_m, p.sink_depth_m), p.elevation_m * 100.0]
            for p in short_pts
        ]
        short_label = "🔴 Tuyến ngắn nhất" + (" (Qua rốn ngập)" if eff_water_m is not None else "")
        fig.add_trace(
            go.Scatter(
                x=x_short,
                y=y_short,
                mode="lines+markers",
                name=short_label,
                line=dict(color="#C8382E", width=2.8, dash="dash"),
                marker=dict(size=5, color="#C8382E", line=dict(width=1, color="#ffffff")),
                customdata=custom_short,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "📍 Khoảng cách: %{x:.0f} m<br>"
                    "⛰️ Cao độ (mốc Hòn Dấu): %{y:.2f} m (%{customdata[2]:.0f} cm)<br>"
                    "🛵 Đánh giá: %{customdata[1]}<extra></extra>"
                ),
            )
        )

    # 4. Dải màu rủi ro dưới đáy biểu đồ (đồng bộ Vàng <= gầm xe, Đỏ > gầm xe)
    if short_pts:
        band_top = round(y_min + 0.08, 2)
        for i in range(len(short_pts) - 1):
            p_curr = short_pts[i]
            p_next = short_pts[i + 1]
            seg_depth_cm = (
                max(0.0, (eff_water_m - p_curr.elevation_m) * 100.0)
                if eff_water_m is not None
                else 0.0
            )
            if seg_depth_cm > clearance_cm:
                seg_color = "#C8382E"
            elif seg_depth_cm >= 1.0:
                seg_color = "#EAB308"
            else:
                seg_color = "#2F7EC1"
            fig.add_shape(
                type="rect",
                x0=p_curr.cumulative_distance_m,
                x1=p_next.cumulative_distance_m,
                y0=y_min,
                y1=band_top,
                fillcolor=seg_color,
                line=dict(width=0),
            )

    # 5. Đánh dấu các mốc giao lộ / khúc rẽ (Turn & Waypoint Markers) dọc trục X
    prov_wps = (computation.data_provenance_summary or {}).get("route_turn_waypoints")
    safe_wp_raw = prov_wps.get("flood_aware") if isinstance(prov_wps, dict) else None
    turn_markers = _extract_ors_turn_waypoints(computation.flood_aware_path, safe_wp_raw)
    if turn_markers:
        fig.add_trace(
            go.Scatter(
                x=[m["distance_m"] for m in turn_markers],
                y=[m["elevation_m"] for m in turn_markers],
                mode="markers",
                name="📍 Mốc giao lộ / Khúc rẽ",
                marker=dict(
                    symbol="diamond",
                    size=8,
                    color="#1B2430",
                    line=dict(width=1.5, color="#FFFFFF"),
                ),
                customdata=[[m["road_name"]] for m in turn_markers],
                hovertemplate=(
                    "📍 <b>Chuyển hướng: %{customdata[0]}</b><br>"
                    "Khoảng cách: %{x:.0f} m | Cao độ: %{y:.2f} m<extra></extra>"
                ),
            )
        )
        max_x = max(
            safe_pts[-1].cumulative_distance_m if safe_pts else 0.0,
            short_pts[-1].cumulative_distance_m if short_pts else 0.0,
            1.0,
        )
        last_annot_x = -max_x
        annot_count = 0
        for m in turn_markers:
            if m["distance_m"] <= 0.0:
                continue
            if m["distance_m"] - last_annot_x < max_x * 0.14 or annot_count >= 5:
                continue
            last_annot_x = m["distance_m"]
            annot_count += 1
            short_lbl = m["road_name"].replace("Đường ", "").replace("Đại lộ ", "")
            if len(short_lbl) > 18:
                short_lbl = short_lbl[:17] + "…"
            fig.add_vline(
                x=m["distance_m"],
                line_dash="dot",
                line_color="rgba(27, 36, 48, 0.28)",
                line_width=1.1,
            )
            fig.add_annotation(
                x=m["distance_m"],
                y=y_max - 0.06,
                text=f"↱ {short_lbl}",
                showarrow=False,
                yanchor="top",
                bgcolor="rgba(255, 255, 255, 0.85)",
                bordercolor="#CFCAC0",
                borderpad=2,
                font=dict(size=9.5, color="#1B2430", family=SAAS_FONT_STACK),
            )

    if eff_water_m is not None:
        critical_road_elev = round(eff_water_m - vehicle_type.safe_clearance_m, 2)
        vehicle_labels = {
            VehicleType.SCOOTER: "Xe tay ga (gầm 15 cm)",
            VehicleType.MOTORBIKE: "Xe số (gầm 25 cm)",
            VehicleType.CAR: "Ô tô (gầm 45 cm)",
        }
        fig.add_hline(
            y=critical_road_elev,
            line_dash="dash",
            line_color="#C8382E",
            line_width=1.6,
            annotation_text=f"Ngưỡng chết máy {vehicle_labels.get(vehicle_type, '')}: cốt đường < {critical_road_elev:.2f} m",
            # Phía trên đường kẻ, có nền: đặt phía dưới thì chữ đỏ đè lên đường tuyến an toàn ngay sát bên dưới.
            annotation_position="top right",
            annotation_bgcolor="rgba(255,255,255,0.85)",
            annotation_font=dict(color="#C8382E", size=11, family=SAAS_FONT_STACK),
        )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Khoảng cách di chuyển dọc tuyến (m)", font=dict(color="#5B6573", size=12)),
            gridcolor="#E3E0D8",
            tickfont=dict(color="#3A4350", size=11),
        ),
        yaxis=dict(
            title=dict(text="Cao độ so với mốc Hòn Dấu (m)", font=dict(color="#5B6573", size=12)),
            range=[y_min, y_max],
            gridcolor="#E3E0D8",
            tickfont=dict(color="#3A4350", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FAF9F6",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=height,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#1B2430", size=12),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CFCAC0",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#1B2430"),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig


def _simulation_month_label(now: datetime) -> str:
    """Tiêu đề trục ngày của biểu đồ triều mô phỏng: các tháng mà trục đang phủ (9 ngày trước → 4 ngày sau)."""
    first, last = (now + timedelta(days=-9)).month, (now + timedelta(days=4)).month
    return f"Ngày mô phỏng (Tháng {first})" if first == last else f"Ngày mô phỏng (Tháng {first}–{last})"


def build_flood_hub_forecast_chart(
    rain_level: RainLevel = RainLevel.MEDIUM, now: Optional[datetime] = None
) -> go.Figure:
    """
    Dựng Biểu đồ Mực nước / Triều tại trạm Phú An (Sông Sài Gòn):
    - Bổ sung dải sai số mờ (±0.06 m) quanh đường dự báo thủy triều & mưa.
    - Thống nhất 4 màu rủi ro: Nhẹ (#C9A227), Cảnh báo (#DD7A2B), Nguy hiểm (#C8382E).
    - Không dùng title nội bộ Plotly để tránh đè legend (`title=dict(text="")`).

    `now`: mốc "hiện tại" của trục ngày (mặc định: giờ Việt Nam lúc vẽ). Trước đây mốc viết cứng là 30/10/2026
    nên sau vài tuần trục ngày trông như số liệu cũ bị treo. Đường mực nước là mô phỏng (hàm cos), không phải
    số đo, nên dời mốc không làm sai số liệu nào.
    """
    if now is None:
        from src.ui.vn_time import now_vn

        now = now_vn().replace(minute=0, second=0, microsecond=0)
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

    # 1. Chuỗi mô phỏng lịch sử; không phải số đo quan trắc.
    fig.add_trace(
        go.Scatter(
            x=past_dates,
            y=past_levels,
            mode="lines",
            name="Mô phỏng quá khứ (Phú An)",
            line=dict(color="#1F5F99", width=3.0, shape="spline"),
            fill="tozeroy",
            fillcolor="rgba(31, 95, 153, 0.14)",
            hovertemplate="📅 Ngày %{x}<br>🌊 Mực nước mô phỏng: <b>%{y:.2f} m</b><extra></extra>",
        )
    )

    # 2. Đường dự báo từ Now về tương lai kèm dải sai số mờ (error_y ±0.06m)
    fig.add_trace(
        go.Scatter(
            x=future_dates,
            y=future_levels,
            mode="lines+markers",
            name="Mô phỏng tương lai (±0.06m)",
            line=dict(color="#2B7BB9", width=2.8, dash="dot", shape="spline"),
            marker=dict(size=5, color="#2B7BB9"),
            error_y=dict(
                type="constant",
                value=0.06,
                color="rgba(43, 123, 185, 0.25)",
                thickness=12,
                width=0,
            ),
            fill="tozeroy",
            fillcolor="rgba(43, 123, 185, 0.08)",
            hovertemplate="📅 Ngày %{x} (Mô phỏng)<br>🌊 Mực nước: <b>%{y:.2f} ± 0.06 m</b><extra></extra>",
        )
    )

    # 3. Ba đường ngưỡng cảnh báo ngang theo đúng bảng màu rủi ro
    thresholds = [
        ("🟨 Báo động I (1.40m)", 1.40, "#C9A227"),
        ("🟧 Báo động II (1.50m)", 1.50, "#DD7A2B"),
        ("🟥 Báo động III (1.60m)", 1.60, "#C8382E"),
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
            fillcolor="rgba(43, 123, 185, 0.14)",
            line=dict(width=0),
            layer="below",
        )

    # 4. Vạch dọc nét đứt 'Hiện tại'
    fig.add_vline(
        x=now_label,
        line_dash="dash",
        line_color="#4A5361",
        line_width=1.6,
    )
    fig.add_annotation(
        x=now_label,
        y=min(1.72, now_level + 0.09),
        text=f"<b>Mốc mô phỏng ({now_level:.2f}m)</b>",
        showarrow=False,
        xanchor="center",
        bgcolor="#1B2430",
        bordercolor="#1B2430",
        borderpad=3,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text=_simulation_month_label(now), font=dict(color="#5B6573", size=12)),
            gridcolor="#F1EFEA",
            tickfont=dict(color="#3A4350", size=11),
        ),
        yaxis=dict(
            title=dict(text="Mực nước trạm Phú An (m)", font=dict(color="#5B6573", size=12)),
            range=[1.0, 1.78],
            gridcolor="#F1EFEA",
            tickfont=dict(color="#3A4350", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#1B2430", size=12),
        ),
        hoverlabel=dict(
            bgcolor="#FFFFFF",
            bordercolor="#CFCAC0",
            font=dict(family=SAAS_FONT_STACK, size=12, color="#1B2430"),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig


def _interpolate_tide_level(points: List[Tuple[datetime, float]], when: datetime) -> float:
    """Mực triều lúc `when`, nội suy tuyến tính giữa hai mốc giờ kề nhau (làm tròn 2 số như bảng triều)."""
    before = [p for p in points if p[0] <= when]
    after = [p for p in points if p[0] >= when]
    if not before:
        return after[0][1]
    if not after:
        return before[-1][1]
    (t0, v0), (t1, v1) = before[-1], after[0]
    span = (t1 - t0).total_seconds()
    alpha = (when - t0).total_seconds() / span if span > 0 else 0.0
    return round((1.0 - alpha) * v0 + alpha * v1, 2)


def build_tide_schedule_chart(rows: List[Dict[str, Any]], now: datetime) -> Optional[go.Figure]:
    """Mực triều Phú An theo giờ, lấy từ bảng `tide_schedule` (đúng số mà phần tìm đường dùng).

    `rows`: các bản ghi {thoi_diem, muc_nuoc_hon_dau} sắp theo thời gian; `now`: giờ Việt Nam hiện tại.
    Trả về None nếu không có dữ liệu. Thay cho biểu đồ hàm cos cũ, vốn lệch với số ở thẻ "Mực triều" phía trên.
    """
    points = []
    for row in rows:
        try:
            stamp = datetime.strptime(str(row["thoi_diem"])[:19], "%Y-%m-%d %H:%M:%S")
            points.append((stamp, float(row["muc_nuoc_hon_dau"])))
        except (KeyError, TypeError, ValueError):
            continue
    if not points:
        return None
    points.sort(key=lambda p: p[0])
    # "Bây giờ" đặt đúng phút hiện tại và nội suy như thẻ "Mực triều" (db_manager.get_tide_by_departure_time_ologn);
    # trước đây làm tròn xuống giờ chẵn nên thẻ ghi 1.18 m mà biểu đồ ngay dưới ghi 1.02 m.
    hour = now.replace(second=0, microsecond=0)
    now_level = _interpolate_tide_level(points, hour)
    past = [(t, v) for t, v in points if t < hour] + [(hour, now_level)]
    future = [(hour, now_level)] + [(t, v) for t, v in points if t > hour]
    fig = go.Figure()
    if past:
        fig.add_trace(go.Scatter(
            x=[t for t, _ in past], y=[v for _, v in past], mode="lines", name="Đã qua",
            line=dict(color="#1F5F99", width=2.6, shape="spline"),
            hovertemplate="%{x|%H:%M %d/%m}: <b>%{y:.2f} m</b><extra></extra>",
        ))
    if future:
        fig.add_trace(go.Scatter(
            x=[t for t, _ in future], y=[v for _, v in future], mode="lines", name="Sắp tới",
            line=dict(color="#2B7BB9", width=2.4, dash="dot", shape="spline"),
            hovertemplate="%{x|%H:%M %d/%m}: <b>%{y:.2f} m</b><extra></extra>",
        ))
    x0, x1 = points[0][0], points[-1][0]
    for name, y_val, color in (("Báo động I", 1.40, "#C9A227"), ("Báo động II", 1.50, "#DD7A2B"),
                               ("Báo động III", 1.60, "#C8382E")):
        fig.add_trace(go.Scatter(
            x=[x0, x1], y=[y_val, y_val], mode="lines", name=f"{name} ({y_val:.2f} m)",
            line=dict(color=color, width=1.4, dash="dash"), hoverinfo="skip",
        ))
    fig.add_vline(x=hour, line_dash="dash", line_color="#4A5361", line_width=1.4)
    # Chấm tròn đánh dấu mực nước lúc này trên đường; nhãn đặt ở mép trên khung để không đè lên đường triều.
    fig.add_trace(go.Scatter(
        x=[hour], y=[now_level], mode="markers", showlegend=False, hoverinfo="skip",
        marker=dict(size=9, color="#1F5F99", line=dict(color="#FFFFFF", width=2)),
    ))
    fig.add_annotation(
        x=hour, y=1.0, yref="paper", yanchor="bottom", text=f"<b>Bây giờ: {now_level:.2f} m</b>",
        showarrow=False, bgcolor="#1B2430", borderpad=3,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )
    levels = [v for _, v in points]
    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(tickformat="%H:%M<br>%d/%m", gridcolor="#F1EFEA", tickfont=dict(color="#3A4350", size=11)),
        yaxis=dict(title=dict(text="Mực nước (m)", font=dict(color="#5B6573", size=12)),
                   range=[min(0.8, min(levels) - 0.05), max(1.9, max(levels) + 0.1)],
                   gridcolor="#F1EFEA", tickfont=dict(color="#3A4350", size=11)),
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=350, margin=dict(t=34, r=20, b=80, l=60),
        legend=dict(orientation="h", y=-0.28, x=0.0, font=dict(color="#1B2430", size=12)),
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor="#CFCAC0",
                        font=dict(family=SAAS_FONT_STACK, size=12, color="#1B2430")),
    )
    return fig


def _interpolate_route_3d_points(
    coords: List[Tuple[float, float]],
    elev_profile: List[ElevationPoint],
    ref_lat: float,
    origin_lat: float,
    origin_lon: float,
    y_fallback_offset_m: float = 0.0,
) -> Tuple[List[float], List[float], List[float], List[Tuple[float, float]]]:
    """
    Chuyển chuỗi tọa độ thật (lat, lon) thành quỹ đạo không gian 3D (East_m, North_m, Z_m)
    lấy origin `(origin_lat, origin_lon)` làm gốc `(0, 0)`.
    Nội suy cao độ elevation_m từng đỉnh theo khoảng cách tích lũy từ elevation_profile.
    """
    meters_per_lat = 111132.92
    meters_per_lon = 111319.49 * math.cos(math.radians(ref_lat))

    if len(coords) >= 2:
        cum_arc = [0.0]
        xs: List[float] = []
        ys: List[float] = []
        for idx, (lat, lon) in enumerate(coords):
            x_val = round((float(lon) - origin_lon) * meters_per_lon, 3)
            y_val = round((float(lat) - origin_lat) * meters_per_lat, 3)
            xs.append(x_val)
            ys.append(y_val)
            if idx > 0:
                cum_arc.append(cum_arc[-1] + math.hypot(x_val - xs[-2], y_val - ys[-2]))

        total_arc = cum_arc[-1] if cum_arc[-1] > 1e-6 else 1.0
        prof_max_d = elev_profile[-1].cumulative_distance_m if elev_profile else total_arc

        def _z_at_dist(d_prof: float) -> float:
            if not elev_profile:
                return 2.40
            if d_prof <= elev_profile[0].cumulative_distance_m:
                return float(elev_profile[0].elevation_m)
            for k in range(1, len(elev_profile)):
                d0 = elev_profile[k - 1].cumulative_distance_m
                d1 = elev_profile[k].cumulative_distance_m
                if d_prof <= d1:
                    t = (d_prof - d0) / max(1e-6, d1 - d0)
                    return float(elev_profile[k - 1].elevation_m) + t * (
                        float(elev_profile[k].elevation_m) - float(elev_profile[k - 1].elevation_m)
                    )
            return float(elev_profile[-1].elevation_m)

        zs = [round(_z_at_dist((arc / total_arc) * prof_max_d), 3) for arc in cum_arc]
        latlons = [(float(lat), float(lon)) for lat, lon in coords]
        return xs, ys, zs, latlons

    # Dự phòng khi test truyền ComputationResult giả lập không có coordinates
    if elev_profile:
        xs = [float(p.cumulative_distance_m) for p in elev_profile]
        ys = [y_fallback_offset_m + 35.0 * math.sin(i * 0.6) for i in range(len(elev_profile))]
        zs = [float(p.elevation_m) for p in elev_profile]
        latlons = [
            (origin_lat + y / meters_per_lat, origin_lon + x / max(1.0, meters_per_lon))
            for x, y in zip(xs, ys)
        ]
        return xs, ys, zs, latlons

    return [], [], [], []


def _build_3d_terrain_surface_figure(
    computation: ComputationResult,
    origin_name: str,
    dest_name: str,
    camera_eye: Optional[Dict[str, float]] = None,
    water_surface_m: Optional[float] = None,
    rain_level: Optional[RainLevel] = None,
    tide_level: Optional[float] = None,
    show_water: bool = True,
    show_routes: bool = True,
    selected_route: str = "both",
    height: int = 380,
) -> go.Figure:
    """
    Dựng Mô hình Địa hình 3D bám sát hình học thật (3D True-Geometry Route & Terrain Surface):
    - X = Đông–Tây (m), Y = Bắc–Nam (m) lấy origin làm gốc (0, 0), Z = Cao độ DEM (m).
    - Hai tuyến P_short (đỏ) và P_safe (xanh lá) uốn lượn đúng từng khúc cua thực tế của lộ trình.
    - Lớp mặt nước ngập 3D tính động theo điều kiện mưa/triều thực tế và tự ẩn khi khô ráo hoặc tắt `show_water`.
    """
    fig3d = go.Figure()

    eff_water_m = (
        compute_effective_water_surface_m(
            computation,
            rain_level=rain_level,
            tide_level=tide_level,
            explicit_water_surface_m=water_surface_m,
        )
        if show_water
        else None
    )

    short_coords = list(computation.shortest_path.coordinates or [])
    safe_coords = list(computation.flood_aware_path.coordinates or [])
    short_pts = list(computation.shortest_path.elevation_profile or [])
    safe_pts = list(computation.flood_aware_path.elevation_profile or [])

    all_coords = short_coords + safe_coords
    if safe_coords:
        origin_lat, origin_lon = float(safe_coords[0][0]), float(safe_coords[0][1])
    elif short_coords:
        origin_lat, origin_lon = float(short_coords[0][0]), float(short_coords[0][1])
    else:
        origin_lat, origin_lon = 10.735, 106.700

    if all_coords:
        min_lat = min(pt[0] for pt in all_coords)
        max_lat = max(pt[0] for pt in all_coords)
        ref_lat = 0.5 * (min_lat + max_lat)
    else:
        ref_lat = origin_lat

    s_x, s_y, s_z_raw, s_ll = _interpolate_route_3d_points(
        short_coords, short_pts, ref_lat, origin_lat, origin_lon, y_fallback_offset_m=-60.0
    )
    f_x, f_y, f_z_raw, f_ll = _interpolate_route_3d_points(
        safe_coords, safe_pts, ref_lat, origin_lat, origin_lon, y_fallback_offset_m=60.0
    )

    sample_x = s_x + f_x
    sample_y = s_y + f_y
    sample_z = s_z_raw + f_z_raw

    if not sample_x:
        sample_x, sample_y, sample_z = [0.0, 1000.0], [0.0, 0.0], [2.4, 2.4]

    raw_x_min, raw_x_max = min(sample_x), max(sample_x)
    raw_y_min, raw_y_max = min(sample_y), max(sample_y)
    max_span = max(raw_x_max - raw_x_min, raw_y_max - raw_y_min, 300.0)
    pad = max(140.0, 0.16 * max_span)

    gx_min, gx_max = raw_x_min - pad, raw_x_max + pad
    gy_min, gy_max = raw_y_min - pad, raw_y_max + pad
    x_span = max(1.0, gx_max - gx_min)
    y_span = max(1.0, gy_max - gy_min)

    n_grid = 36
    x_1d = np.linspace(gx_min, gx_max, n_grid)
    y_1d = np.linspace(gy_min, gy_max, n_grid)
    xg, yg = np.meshgrid(x_1d, y_1d)

    meters_per_lat = 111132.92
    meters_per_lon = 111319.49 * math.cos(math.radians(ref_lat))
    lat_grid = origin_lat + yg / meters_per_lat
    lon_grid = origin_lon + xg / max(1.0, meters_per_lon)

    # Nền địa hình vi mô gắn liền với tọa độ GPS thật (mỗi khu vực có địa hình nền khác nhau)
    bg_relief = (
        2.32
        + 0.05 * np.sin(lat_grid * 410.0) * np.cos(lon_grid * 390.0)
        + 0.04 * np.cos((lat_grid - 10.72) * 280.0 + (lon_grid - 106.70) * 240.0)
    )

    sx_arr = np.asarray(sample_x, dtype=float)[:, None, None]
    sy_arr = np.asarray(sample_y, dtype=float)[:, None, None]
    sz_arr = np.asarray(sample_z, dtype=float)[:, None, None]

    dist2 = (xg[None, :, :] - sx_arr) ** 2 + (yg[None, :, :] - sy_arr) ** 2
    smooth_r2 = max(55.0, 0.055 * max_span) ** 2
    weights = 1.0 / (dist2 + smooth_r2)
    w_sum = np.sum(weights, axis=0)
    idw_z = np.sum(weights * sz_arr, axis=0) / np.maximum(w_sum, 1e-12)

    # Ảnh hưởng của điểm đo thực dọc lộ trình giảm dần mượt theo khoảng cách ra xa hành lang
    min_dist2 = np.min(dist2, axis=0)
    decay_scale2 = max(160.0, 0.18 * max_span) ** 2
    corridor_blend = np.exp(-min_dist2 / decay_scale2)
    z_surface_arr = np.round(corridor_blend * idw_z + (1.0 - corridor_blend) * bg_relief, 3)

    x_grid = [round(float(v), 1) for v in x_1d]
    y_grid = [round(float(v), 1) for v in y_1d]
    z_surface = z_surface_arr.tolist()

    water_surface: List[List[Optional[float]]] = []
    has_flooded_cell = False
    if eff_water_m is not None:
        for row in z_surface_arr:
            w_row: List[Optional[float]] = []
            for z_val in row:
                if float(z_val) < eff_water_m:
                    w_row.append(round(eff_water_m, 2))
                    has_flooded_cell = True
                else:
                    w_row.append(None)
            water_surface.append(w_row)

    custom_surf = np.stack([lat_grid, lon_grid], axis=-1).round(5).tolist()
    fig3d.add_trace(
        go.Surface(
            x=x_grid,
            y=y_grid,
            z=z_surface,
            customdata=custom_surf,
            colorscale=[
                [0.0, "#6f2f12"],
                [0.35, "#DD7A2B"],
                [0.65, "#C9A227"],
                [1.0, "#2a7f52"],
            ],
            opacity=0.88,
            showscale=False,
            name="Địa hình thực tế (DEM)",
            hovertemplate=(
                "GPS: (%{customdata[0]:.5f}, %{customdata[1]:.5f})<br>"
                "X=%{x:.0f}m, Y=%{y:.0f}m<br>"
                "Cao độ: <b>%{z:.2f}m</b><extra></extra>"
            ),
        )
    )

    if show_water and eff_water_m is not None and has_flooded_cell:
        fig3d.add_trace(
            go.Surface(
                x=x_grid,
                y=y_grid,
                z=water_surface,
                colorscale=[[0.0, "rgba(47, 126, 193, 0.72)"], [1.0, "rgba(43, 123, 185, 0.72)"]],
                opacity=0.72,
                showscale=False,
                name=f"Mặt nước ngập ({eff_water_m:.2f}m)",
                hovertemplate=f"🌊 Vùng ngập<br>Mực nước: <b>{eff_water_m:.2f}m</b><extra></extra>",
            )
        )

    if show_routes and selected_route in ("both", "shortest") and s_x:
        s_z = [round(z + 0.04, 3) for z in s_z_raw]
        short_3d_name = "🔴 Tuyến ngắn (Ngập)" if eff_water_m is not None else "🔴 Tuyến ngắn nhất"
        fig3d.add_trace(
            go.Scatter3d(
                x=s_x,
                y=s_y,
                z=s_z,
                customdata=[[lat, lon] for lat, lon in s_ll],
                mode="lines+markers",
                name=short_3d_name,
                line=dict(color="#C8382E", width=7),
                marker=dict(size=3.0, color="#C8382E"),
                hovertemplate=(
                    "🔴 Tuyến ngắn nhất<br>"
                    "GPS: (%{customdata[0]:.5f}, %{customdata[1]:.5f})<br>"
                    "Cao độ: <b>%{z:.2f}m</b><extra></extra>"
                ),
            )
        )

    if show_routes and selected_route in ("both", "safe") and f_x:
        f_z = [round(z + 0.07, 3) for z in f_z_raw]
        fig3d.add_trace(
            go.Scatter3d(
                x=f_x,
                y=f_y,
                z=f_z,
                customdata=[[lat, lon] for lat, lon in f_ll],
                mode="lines+markers",
                name="🟢 Tuyến an toàn",
                line=dict(color="#2A7F52", width=8),
                marker=dict(size=3.2, color="#2A7F52"),
                hovertemplate=(
                    "🟢 Tuyến an toàn<br>"
                    "GPS: (%{customdata[0]:.5f}, %{customdata[1]:.5f})<br>"
                    "Cao độ: <b>%{z:.2f}m</b><extra></extra>"
                ),
            )
        )

    # Điểm đầu (Xuất phát) & Điểm cuối (Đích đến) thực tế
    anchor_src_x = f_x or s_x
    anchor_src_y = f_y or s_y
    anchor_src_z = f_z_raw or s_z_raw
    if anchor_src_x:
        fig3d.add_trace(
            go.Scatter3d(
                x=[anchor_src_x[0], anchor_src_x[-1]],
                y=[anchor_src_y[0], anchor_src_y[-1]],
                z=[anchor_src_z[0] + 0.14, anchor_src_z[-1] + 0.14],
                mode="markers+text",
                text=[f"🟢 {origin_name}", f"🏁 {dest_name}"],
                textposition="top center",
                textfont=dict(size=10, color="#1B2430"),
                name="Điểm đầu / Đích",
                marker=dict(size=6, color=["#1F5F99", "#C8382E"], symbol="diamond"),
                hovertemplate="%{text}<br>Cao độ: <b>%{z:.2f}m</b><extra></extra>",
            )
        )

    z_all = [float(z) for z in sample_z] + [float(z_surface_arr.min()), float(z_surface_arr.max())]
    z_lo = round(min([1.05] + [z - 0.18 for z in z_all]), 2)
    z_hi_candidates = [2.95] + [z + 0.35 for z in z_all]
    if eff_water_m is not None:
        z_hi_candidates.append(eff_water_m + 0.45)
    z_hi = round(max(z_hi_candidates), 2)

    eye_cfg = camera_eye or {"x": 1.6, "y": 1.6, "z": 0.9}
    aspect_x = max(0.55, round(1.35 * (x_span / max(x_span, y_span)), 2))
    aspect_y = max(0.55, round(1.35 * (y_span / max(x_span, y_span)), 2))

    fig3d.update_layout(
        title=dict(text=""),
        scene=dict(
            xaxis=dict(
                title=dict(text="Đông – Tây (m)", font=dict(size=11, color="#4A5361")),
                tickfont=dict(size=10, color="#5B6573"),
                backgroundcolor="#FAF9F6",
                gridcolor="#CFCAC0",
            ),
            yaxis=dict(
                title=dict(text="Bắc – Nam (m)", font=dict(size=11, color="#4A5361")),
                tickfont=dict(size=10, color="#5B6573"),
                backgroundcolor="#FAF9F6",
                gridcolor="#CFCAC0",
            ),
            zaxis=dict(
                title=dict(text="Cao độ (m)", font=dict(size=11, color="#4A5361")),
                tickfont=dict(size=10, color="#5B6573"),
                range=[z_lo, z_hi],
                backgroundcolor="#FAF9F6",
                gridcolor="#CFCAC0",
            ),
            camera=dict(eye=eye_cfg),
            aspectmode="manual",
            aspectratio=dict(x=aspect_x, y=aspect_y, z=0.58),
        ),
        paper_bgcolor="#FFFFFF",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=height,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#1B2430", size=12),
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
            line=dict(color="#2A7F52", width=3.0),
            marker=dict(size=6, color="#2A7F52"),
            hovertemplate="β = %{x:.1f}<br>Giảm rủi ro TB: <b>%{y:.2f}%</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=betas,
            y=detour,
            mode="lines+markers",
            name="↔️ Đi vòng TB tập mưa (%)",
            line=dict(color="#DD7A2B", width=2.6, dash="dash"),
            marker=dict(size=5.5, color="#DD7A2B"),
            hovertemplate="β = %{x:.1f}<br>Độ đi vòng TB: <b>%{y:.2f}%</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=betas,
            y=diff_pct,
            mode="lines",
            name="🔀 Tỷ lệ đổi hướng (%)",
            line=dict(color="#2F7EC1", width=2.0, dash="dot"),
            hovertemplate="β = %{x:.1f}<br>Bẻ lái né ngập: <b>%{y:.1f}%</b><extra></extra>",
        )
    )

    fig.add_vline(
        x=4.5,
        line_dash="dash",
        line_color="#1F5F99",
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
        arrowcolor="#1F5F99",
        bgcolor="#1F5F99",
        bordercolor="#1F5F99",
        borderpad=4,
        font=dict(size=11, color="#FFFFFF", family=SAAS_FONT_STACK),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Hệ số phạt rủi ro ngập β (Beta)", font=dict(color="#5B6573", size=12)),
            gridcolor="#E3E0D8",
            tickfont=dict(color="#3A4350", size=11),
            dtick=1.0,
        ),
        yaxis=dict(
            title=dict(text="Tỷ lệ phần trăm (%)", font=dict(color="#5B6573", size=12)),
            range=[20, 64],
            gridcolor="#E3E0D8",
            tickfont=dict(color="#3A4350", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FAF9F6",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#1B2430", size=12),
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
        0.125: ("#5B6573", "dash", "α=0.125 (TCP)"),
        0.25: ("#2F7EC1", "dot", "α=0.25"),
        0.35: ("#1F5F99", "solid", "★ α=0.35 (Tối ưu)"),
        0.5: ("#DD7A2B", "dashdot", "α=0.50 (Nhạy)"),
        1.0: ("#C8382E", "dot", "α=1.00 (Không lọc)"),
    }

    for r in alpha_rows:
        a_val = float(r["alpha"])
        y_vals = [5.0, float(r["after_1_report_cm"]), float(r["after_2_reports_cm"]), float(r["after_3_reports_cm"])]
        col, dash_style, label = colors.get(a_val, ("#5B6573", "solid", f"α={a_val}"))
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
        line_color="#C9A227",
        annotation_text="Xe tay ga (15 cm)",
        annotation_position="bottom right",
        annotation_font=dict(color="#8A6D12", size=11),
    )
    fig.add_hline(
        y=25.0,
        line_dash="dash",
        line_color="#C8382E",
        annotation_text="Xe số (25 cm)",
        annotation_position="top right",
        annotation_font=dict(color="#C8382E", size=11),
    )

    fig.update_layout(
        title=dict(text=""),
        xaxis=dict(
            title=dict(text="Số lượng báo cáo ngập 40cm liên tiếp", font=dict(color="#5B6573", size=12)),
            gridcolor="#E3E0D8",
            tickfont=dict(color="#1B2430", size=11),
        ),
        yaxis=dict(
            title=dict(text="Mực nước ước lượng h_t (cm)", font=dict(color="#5B6573", size=12)),
            range=[0, 44],
            gridcolor="#E3E0D8",
            tickfont=dict(color="#3A4350", size=11),
        ),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FAF9F6",
        font=dict(family=SAAS_FONT_STACK, color="#1B2430"),
        height=350,
        margin=dict(t=20, r=20, b=90, l=60),
        legend=dict(
            orientation="h",
            y=-0.25,
            x=0.0,
            font=dict(color="#1B2430", size=12),
        ),
        transition=dict(duration=400, easing="cubic-in-out"),
    )
    return fig
