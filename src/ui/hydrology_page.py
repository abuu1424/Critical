"""Tab 3 (`PAGE_HYDROLOGY`): Chỉ số thủy văn γ / C_v, biểu đồ triều Phú An, mặt cắt ORS & DEM 3D."""

import html
from datetime import datetime
from typing import Any, Optional

import streamlit as st

from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.liquid_glass_theme import render_flood_risk_legend_card
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.theme_mode import themed_plotly_chart
from src.ui.flood_data_explainer import flood_data_summary
from src.ui.vn_time import now_vn, tide_now

_RAIN_GAMMA_MAP = {
    RainLevel.NONE: ("0.0", "Trời khô ráo, không phạt mưa"),
    RainLevel.LIGHT: ("0.5", "Mưa nhỏ, nhân nhẹ hệ số ngập"),
    RainLevel.MEDIUM: ("1.0", "Mưa vừa, mức chuẩn"),
    RainLevel.HEAVY: ("2.0", "Mưa rất to, nhân đôi phạt ngập"),
}


def _tide_missing_text(now: Optional[datetime] = None) -> str:
    """Chữ dưới ô triều khi bảng không có số cho giờ này: nói rõ bảng có số liệu đến khi nào.

    Không lấy số của ngày khác để lấp ô (cố ý, tránh hiện mực nước sai); chỉ giải thích vì sao ô trống.
    """
    try:
        end_raw = flood_data_summary().get("tide_end")
        end = datetime.strptime(str(end_raw)[:19], "%Y-%m-%d %H:%M:%S") if end_raw else None
    except (TypeError, ValueError):
        end = None
    if end is not None and (now or now_vn()) > end:
        return f"Bảng triều chỉ có số liệu đến {end:%H:%M} ngày {end:%d/%m/%Y}"
    return "Bảng triều chưa có số liệu cho giờ này"


def _render_hydrology_kpis(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    c: Any,
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
) -> None:
    """Render 4 Stat-Card đầu Tab Thủy văn & Địa hình (Triều Phú An, γ, C_v, Nước sâu nhất)."""
    k1, k2, k3, k4 = st.columns(4, gap="small")
    gamma_str, rain_desc = _RAIN_GAMMA_MAP.get(current_rain_enum, ("2.0", "Mưa rất to"))
    clearance_cm = current_vehicle_enum.safe_clearance_m * 100.0

    with k1:
        tide_val = getattr(trace.intent, "tide_level", None) if trace else None
        if tide_val is None:
            # Giờ Việt Nam; không dùng số của ngày khác khi bảng triều không có giờ này (trước đây hiện 1,32 m).
            t_row = tide_now(orchestrator.db_manager)
            if t_row is not None:
                tide_val = float(t_row["muc_nuoc_hon_dau"])
                geoid = float(t_row.get("muc_nuoc_egm2008", tide_val - 0.18))
                tide_warn_str = f"Cấp: {t_row.get('canh_bao_muc', 'Bình thường')} (Geoid: {geoid:.2f}m)"
            else:
                tide_warn_str = _tide_missing_text()
        else:
            tide_warn_str = f"Mực triều đã dùng để tìm đường ({tide_val:.2f}m Hòn Dấu)"
        tide_value_html = (
            f'<span class="count-up-num" data-target="{tide_val:.2f}" data-decimals="2" data-suffix=" m">{tide_val:.2f} m</span>'
            if tide_val is not None
            else "—"
        )
        st.markdown(
            f"""
            <div class="stat-card stagger-1">
                <div class="stat-card-label">🌊 Phú An • Mực nước Thủy triều</div>
                <div class="stat-card-value" style="color:var(--primary);">
                    {tide_value_html}
                </div>
                <div class="stat-card-sub">🟦 {html.escape(tide_warn_str)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with k2:
        st.markdown(
            f"""
            <div class="stat-card stagger-2">
                <div class="stat-card-label">
                    🌧️ Hệ số mưa (γ)
                    <span class="info-tooltip-icon" title="Hệ số γ (Gamma) đo mức độ mưa khuếch đại ngập: γ=0 (Không mưa), γ=1 (Mưa vừa), γ=2 (Mưa rất to làm nước dâng nhanh gấp đôi).">i</span>
                </div>
                <div class="stat-card-value" style="color:#A84F18;">
                    γ = <span class="count-up-num" data-target="{gamma_str}" data-decimals="1">{gamma_str}</span>
                </div>
                <div class="stat-card-sub">{rain_desc}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with k3:
        st.markdown(
            f"""
            <div class="stat-card stagger-3">
                <div class="stat-card-label">
                    🛵 Khoảng Sáng Gầm Xe (C_v)
                    <span class="info-tooltip-icon" title="C_v là chiều cao ống pô / cổ hút gió an toàn của xe: Xe tay ga 15cm, Xe số 25cm, Ô tô 45cm. Nước ngập quá mức này xe sẽ chết máy.">i</span>
                </div>
                <div class="stat-card-value" style="color:var(--risk-safe);">
                    <span class="count-up-num" data-target="{clearance_cm:.0f}" data-decimals="0" data-suffix=" cm">{clearance_cm:.0f} cm</span>
                </div>
                <div class="stat-card-sub">🟦 Cắt bỏ mọi đoạn ngập &gt; {clearance_cm:.0f} cm</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with k4:
        # Độ sâu nước theo mô hình (src/ui/route_depth.py), không phải độ trũng mặt đường như trước (~120 cm).
        short_cm = safe_cm = None
        if c is not None:
            pf = orchestrator.pathfinder
            tide_used = getattr(trace.intent, "tide_level", None)
            short_cm = path_max_water_depth_cm(pf, c.shortest_path, current_rain_enum, tide_used)
            safe_cm = path_max_water_depth_cm(pf, c.flood_aware_path, current_rain_enum, tide_used)
        if short_cm is None:
            depth_value_html = "—"
            depth_sub = "Tìm một tuyến ở trang Bản đồ để xem độ sâu nước dọc tuyến"
            depth_color = "var(--muted-text-on-page)"
        else:
            depth_value_html = (
                f'<span class="count-up-num" data-target="{short_cm:.0f}" data-decimals="0" data-prefix="~" '
                f'data-suffix=" cm">~{short_cm:.0f} cm</span>'
            )
            over = short_cm > clearance_cm
            depth_color = "var(--risk-high)" if over else ("#9C5A17" if short_cm >= 10 else "var(--risk-safe)")
            safe_txt = f"tuyến an toàn ~{safe_cm:.0f} cm" if safe_cm is not None else "tuyến an toàn: —"
            depth_sub = f"{'🟥 Vượt' if over else '🟦 Dưới'} ngưỡng xe {clearance_cm:.0f} cm • {safe_txt}"
        st.markdown(
            f"""
            <div class="stat-card stagger-4">
                <div class="stat-card-label">⚠️ Nước sâu nhất trên tuyến ngắn nhất</div>
                <div class="stat-card-value" style="color:{depth_color};">
                    {depth_value_html}
                </div>
                <div class="stat-card-sub">{html.escape(depth_sub)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_page_hydrology_and_terrain(
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
    orchestrator: Optional[FloodPipelineOrchestrator] = None,
) -> None:
    """Render Tab 3: KPI thủy văn, biểu đồ triều Phú An, mặt cắt ORS & DEM 3D."""
    active_orchestrator = orchestrator or FloodPipelineOrchestrator()
    trace = st.session_state.get("last_trace")
    c = trace.computation if trace else None
    if trace is not None:
        current_rain_enum = trace.intent.rain_level

    _render_hydrology_kpis(active_orchestrator, trace, c, current_rain_enum, current_vehicle_enum)
    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # Hàng 1: Biểu đồ Triều Phú An & Thang Mức độ Rủi ro
    r1_col1, r1_col2 = st.columns(2, gap="medium")
    with r1_col1:
        with st.container(border=True):
            st.markdown(
                """
                <div class="chart-card-header">
                    <h3 class="chart-card-title">🌊 Mực nước &amp; Dự báo Thủy triều Trạm Phú An (Mô phỏng)</h3>
                    <span class="chip">Mô phỏng • không phải số đo hiện tại</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            themed_plotly_chart(
                build_flood_hub_forecast_chart(current_rain_enum),
                alt="Biểu đồ đường: mực nước thủy triều trạm Phú An, mô phỏng quá khứ và dự báo, so với ba mức báo động.",
                width="stretch",
                config={"displayModeBar": False},
            )
    with r1_col2:
        with st.container(border=True):
            render_flood_risk_legend_card()

    # Hàng 2: Mặt cắt dọc ORS & Địa hình 3D Lòng chảo DEM
    if c is None:
        return
    tide_used = getattr(trace.intent, "tide_level", None) if trace else None
    if tide_used is None:
        t_row = tide_now(active_orchestrator.db_manager)
        if t_row is not None:
            tide_used = float(t_row["muc_nuoc_hon_dau"])
    r2_col1, r2_col2 = st.columns(2, gap="medium")
    with r2_col1:
        with st.container(border=True):
            st.markdown(
                """
                <div class="chart-card-header">
                    <h3 class="chart-card-title">⛰️ Mặt cắt Cao độ Mặt đường (m, mốc Hòn Dấu) &amp; Ngập (cm)</h3>
                    <span class="badge-risk-safe">OpenRouteService</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            themed_plotly_chart(
                build_ors_elevation_chart(
                    c,
                    vehicle_type=current_vehicle_enum,
                    rain_level=current_rain_enum,
                    tide_level=tide_used,
                ),
                alt="Biểu đồ mặt cắt: cao độ mặt đường và độ sâu ngập ước tính dọc tuyến đã chọn.",
                width="stretch",
                config={"displayModeBar": False},
            )
    with r2_col2:
        with st.container(border=True):
            hdr_l, hdr_r = st.columns([2.2, 0.9], vertical_alignment="center")
            with hdr_l:
                st.markdown(
                    '<h3 class="chart-card-title">🏔️ Mô hình Địa hình 3D Lòng chảo (DEM 3D)</h3>',
                    unsafe_allow_html=True,
                )
            with hdr_r:
                if st.button("🔄 Đặt lại góc nhìn", key="btn_reset_3d_cam", width="stretch"):
                    st.session_state["camera_reset_counter"] = st.session_state.get("camera_reset_counter", 0) + 1
                    st.rerun()

            orig_name = trace.intent.origin or st.session_state["origin_input"] or "Điểm đi"
            dest_name = trace.intent.destination or st.session_state["dest_input"] or "Điểm đến"
            fig3d = _build_3d_terrain_surface_figure(
                c,
                orig_name,
                dest_name,
                camera_eye={"x": 1.6, "y": 1.6, "z": 0.9},
                rain_level=current_rain_enum,
                tide_level=tide_used,
            )
            themed_plotly_chart(
                fig3d,
                alt="Mô hình địa hình 3D dọc tuyến đường đã chọn.",
                width="stretch",
                config={"displayModeBar": False},
                key=f"dem3d_chart_{st.session_state.get('camera_reset_counter', 0)}",
            )
