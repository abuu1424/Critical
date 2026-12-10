"""Tab 3 (`PAGE_HYDROLOGY`): Chỉ số thủy văn γ / C_v, biểu đồ triều Phú An, mặt cắt ORS & DEM 3D."""

import html
from datetime import datetime, timedelta
from typing import Any, Optional

import streamlit as st

from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_tide_schedule_chart,
    build_ors_elevation_chart,
)
from src.ui.liquid_glass_theme import render_flood_risk_legend_card
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.session_actions import QUICK_DEMO_RETURN_KEY
from src.ui.theme_mode import themed_plotly_chart
from src.ui.flood_data_explainer import flood_data_summary
from src.ui.vn_time import now_vn, tide_now

# (hệ số mưa γ của mô hình, tên mức mưa, câu giải thích cho người dùng)
_RAIN_GAMMA_MAP = {
    RainLevel.NONE: ("0", "Không mưa", "Chỗ trũng không đọng nước mưa"),
    RainLevel.LIGHT: ("0,5", "Mưa nhỏ", "Nước đọng bằng nửa mức mưa vừa"),
    RainLevel.MEDIUM: ("1", "Mưa vừa", "Mức chuẩn để so sánh"),
    RainLevel.HEAVY: ("2", "Mưa lớn", "Nước đọng gấp đôi mưa vừa"),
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


def _tide_schedule_figure(orchestrator: Any, now: Optional[datetime] = None) -> Any:
    """Biểu đồ triều 24 giờ qua + 48 giờ tới từ bảng tide_schedule; None nếu không đọc được."""
    now = now or now_vn()
    fmt = "%Y-%m-%d %H:%M:%S"
    try:
        rows = orchestrator.db_manager.get_tide_forecast_window(
            (now - timedelta(hours=24)).strftime(fmt), (now + timedelta(hours=48)).strftime(fmt)
        )
    except Exception:
        return None
    return build_tide_schedule_chart(rows, now)


def _render_hydrology_kpis(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    c: Any,
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
) -> None:
    """Render 4 Stat-Card đầu Tab Thủy văn & Địa hình (Triều Phú An, γ, C_v, Nước sâu nhất)."""
    k1, k2, k3, k4 = st.columns(4, gap="small")
    gamma_str, rain_name, rain_desc = _RAIN_GAMMA_MAP.get(current_rain_enum, _RAIN_GAMMA_MAP[RainLevel.HEAVY])
    clearance_cm = current_vehicle_enum.safe_clearance_m * 100.0
    # Cam chỉ dùng khi mưa thật sự làm tăng ngập; "Không mưa" mà tô cam thì đọc như một cảnh báo.
    rain_color = "#A84F18" if current_rain_enum in (RainLevel.MEDIUM, RainLevel.HEAVY) else "var(--risk-safe)"

    with k1:
        tide_val = getattr(trace.intent, "tide_level", None) if trace else None
        if tide_val is None:
            # Giờ Việt Nam; không dùng số của ngày khác khi bảng triều không có giờ này (trước đây hiện 1,32 m).
            t_row = tide_now(orchestrator.db_manager)
            if t_row is not None:
                tide_val = float(t_row["muc_nuoc_hon_dau"])
                tide_warn_str = f"Cấp báo động: {t_row.get('canh_bao_muc', 'Bình thường')}"
            else:
                tide_warn_str = _tide_missing_text()
        else:
            tide_warn_str = "Mực triều đã dùng khi tìm đường"
            # Kịch bản demo (VD: Mưa + Triều 1,78 m) khác lịch triều lúc này mà biểu đồ ngay dưới đánh dấu "Bây giờ":
            # ghi rõ cả hai số để người xem không tưởng thẻ và biểu đồ mâu thuẫn nhau.
            t_row = tide_now(orchestrator.db_manager)
            if t_row is not None and abs(float(t_row["muc_nuoc_hon_dau"]) - float(tide_val)) >= 0.05:
                tide_warn_str = f"Đã dùng khi tìm đường; lịch triều lúc này {float(t_row['muc_nuoc_hon_dau']):.2f} m"
        tide_value_html = (
            f'<span class="count-up-num" data-target="{tide_val:.2f}" data-decimals="2" data-suffix=" m">{tide_val:.2f} m</span>'
            if tide_val is not None
            else "—"
        )
        st.markdown(
            f"""
            <div class="stat-card stagger-1">
                <div class="stat-card-label">Mực triều trạm Phú An</div>
                <div class="stat-card-value" style="color:var(--primary);">
                    {tide_value_html}
                </div>
                <div class="stat-card-sub">{html.escape(tide_warn_str)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with k2:
        st.markdown(
            f"""
            <div class="stat-card stagger-2">
                <div class="stat-card-label">
                    Mức mưa đang tính
                    <span class="info-tooltip-icon" title="Mô hình nhân độ trũng mặt đường với hệ số mưa γ: không mưa 0, mưa nhỏ 0,5, mưa vừa 1, mưa lớn 2. Hiện γ = {gamma_str}.">i</span>
                </div>
                <div class="stat-card-value" style="color:{rain_color};">{rain_name}</div>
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
                    Xe chịu được nước tới
                    <span class="info-tooltip-icon" title="Theo chiều cao ống pô và cổ hút gió: xe tay ga 15 cm, xe số 25 cm, ô tô 45 cm. Nước sâu hơn mức này xe dễ chết máy.">i</span>
                </div>
                <div class="stat-card-value" style="color:var(--risk-safe);">
                    <span class="count-up-num" data-target="{clearance_cm:.0f}" data-decimals="0" data-suffix=" cm">{clearance_cm:.0f} cm</span>
                </div>
                <div class="stat-card-sub">Tuyến an toàn tránh mọi đoạn sâu hơn mức này</div>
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
            depth_sub = f"{'Vượt' if over else 'Dưới'} ngưỡng xe {clearance_cm:.0f} cm · {safe_txt}"
        st.markdown(
            f"""
            <div class="stat-card stagger-4">
                <div class="stat-card-label">Nước sâu nhất trên tuyến ngắn nhất</div>
                <div class="stat-card-value" style="color:{depth_color};">
                    {depth_value_html}
                </div>
                <div class="stat-card-sub">{html.escape(depth_sub)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _render_no_route_hint() -> None:
    """Chưa có tuyến: nói rõ phần nào sẽ hiện và cho chạy tuyến mẫu ngay tại đây, thay vì để trống nửa trang."""
    with st.container(border=True, key="hydro_no_route"):
        txt_col, btn_col = st.columns([2.4, 1.0], vertical_alignment="center")
        with txt_col:
            st.markdown(
                '<h3 class="chart-card-title">Độ cao mặt đường và địa hình 3D</h3>'
                '<p class="hydro-empty-text">Hai biểu đồ này vẽ theo một tuyến cụ thể. '
                "Tìm đường ở tab Bản đồ, hoặc xem ngay với tuyến mẫu Lotte Mart Q7 → ĐH Tôn Đức Thắng "
                "khi mưa lớn, triều cường.</p>",
                unsafe_allow_html=True,
            )
        with btn_col:
            if st.button("Xem với tuyến mẫu", icon=":material/bolt:", type="primary",
                         key="btn_hydro_quick_demo", width="stretch"):
                # Tab Bản đồ chạy kịch bản (dùng chung code với nút "Thử ngay") rồi quay lại tab này.
                st.session_state[QUICK_DEMO_RETURN_KEY] = "PAGE_HYDROLOGY"
                st.session_state["page_pending"] = "PAGE_MAP"
                st.rerun()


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
                    <h3 class="chart-card-title">Mực triều trạm Phú An</h3>
                    <span class="chip">Lịch triều mô phỏng · cùng số dùng khi tìm đường</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            tide_fig = _tide_schedule_figure(active_orchestrator)
            if tide_fig is None:
                st.caption("Chưa có lịch triều cho khoảng thời gian này.")
            else:
                themed_plotly_chart(
                    tide_fig,
                    alt="Biểu đồ đường: mực triều trạm Phú An theo giờ, 24 giờ qua và 48 giờ tới, so với ba mức báo động.",
                    width="stretch",
                    config={"displayModeBar": False},
                )
    with r1_col2:
        with st.container(border=True):
            render_flood_risk_legend_card()

    # Hàng 2: Mặt cắt dọc ORS & Địa hình 3D Lòng chảo DEM
    if c is None:
        _render_no_route_hint()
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
                    <h3 class="chart-card-title">Độ cao mặt đường dọc tuyến</h3>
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
                    '<h3 class="chart-card-title">Địa hình 3D quanh tuyến</h3>',
                    unsafe_allow_html=True,
                )
            with hdr_r:
                if st.button("Đặt lại góc nhìn", icon=":material/restart_alt:", key="btn_reset_3d_cam", width="stretch"):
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
