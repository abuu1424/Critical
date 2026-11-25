"""app.py — Entry-point router điều phối 4 tab FloodAware (Bản đồ, Trợ lý & Báo ngập, Thủy văn, Thời tiết)."""

import html
import os
import subprocess
import sys
from typing import Optional

# Tự động khởi chạy qua Streamlit runtime nếu người dùng chạy `python app.py`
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
        cmd = [_anaconda_st, "run", os.path.abspath(__file__)] if os.path.exists(_anaconda_st) else [
            sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__)
        ]
        sys.exit(subprocess.call(cmd))

import streamlit as st

from src.ai.conversation_context import understand_chat_turn
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.ai.llm_provider import SUPPORTED_MODELS
from src.ai.conversation_context import ChatContext
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.ai_report_page import format_relative_time_vn, resolve_display_road_name
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import process_user_chat_turn
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store
from src.ui.hydrology_page import render_page_hydrology_and_terrain
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_hero_header,
)
from src.ui import map_page
from src.ui.maps import render_3d_map  # noqa: F401  (xuất lại cho `from app import ...`)
from src.ui.session_actions import (
    PAGE_KEYS, PAGE_LABELS, handle_user_chat_submit, init_session_state, start_quick_chat,
)
from src.ui.theme_mode import init_theme_state, render_theme_toggle
from src.ui.i18n import finish_run as _finish_i18n_run, install_ui_translation
from src.ui.translate_service import SUPPORTED_LANGUAGES
from src.ui.weather_page import render_weather_page

__all__ = [
    "build_ors_elevation_chart", "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure", "render_3d_map", "get_orchestrator", "main",
]


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-11-10-floodaware-stage3-v5") -> FloodPipelineOrchestrator:
    """Khởi tạo và lưu cache bộ điều phối Pipeline 7 bước."""
    del cache_version
    return FloodPipelineOrchestrator()


# --- Facade tương thích ngược cho bộ test gọi/monkeypatch trực tiếp trên `app` ---
def _init_session_state() -> None:
    init_session_state(st_module=st)


def _start_quick_chat(topic: str) -> None:
    start_quick_chat(topic, st_module=st)


def _handle_user_chat_submit(user_text: str, orchestrator: FloodPipelineOrchestrator, force_offline: bool) -> None:
    before = st.session_state.get("last_trace")
    handle_user_chat_submit(
        user_text=user_text,
        orchestrator=orchestrator,
        force_offline=force_offline,
        st_module=st,
        understand_fn=understand_chat_turn,
        process_chat_fn=process_user_chat_turn,
    )
    trace = st.session_state.get("last_trace")
    if trace is not None and trace is not before:
        # Đồng bộ điểm đi/đến mà trợ lý vừa hiểu vào hai ô nhập
        if trace.intent.origin:
            st.session_state["origin_input"] = trace.intent.origin
            _sync_route_field("ui_origin_field")
        if trace.intent.destination:
            st.session_state["dest_input"] = trace.intent.destination
            _sync_route_field("ui_dest_field")


# Tab Bản đồ nằm ở src/ui/map_page.py (trước đây app.py có một bản riêng ~530 dòng, lệch dần với bản kia).
# Giữ các tên cũ dưới đây cho bộ test và các tab khác đang gọi trên `app`.
ROUTE_FIELD_STATE = map_page.ROUTE_FIELD_STATE


def _sync_route_field(widget_key: str) -> None:
    """Hẹn cập nhật một ô của form tìm đường ở lượt sau (xem `map_page._sync_route_field`)."""
    map_page._sync_route_field(widget_key, state=st.session_state)


def _apply_route_field_sync() -> None:
    """Chép giá trị đã hẹn vào các ô trước khi vẽ (xem `map_page._apply_route_field_sync`)."""
    map_page._apply_route_field_sync(state=st.session_state)


_render_address_autocomplete_suggestions = map_page.render_address_autocomplete_suggestions
_render_map_layer_picker = map_page.render_map_layer_picker
_format_relative_time_vn = format_relative_time_vn
_resolve_display_road_name = resolve_display_road_name
_infer_turn_step_icon = map_page.infer_turn_step_icon


# =============================================================================
# TAB 2: TRỢ LÝ AI (≥70VH) & TRUNG TÂM BÁO NGẬP CỘNG ĐỒNG (TIMELINE SỬA LỖI)
# =============================================================================
def _render_page_ai_and_crowdsourcing(
    orchestrator: FloodPipelineOrchestrator,
    start_quick_chat_fn=None,
    handle_chat_submit_fn=None,
) -> None:
    col_chat, col_crowd = st.columns([1.35, 1.05], gap="medium")

    with col_chat:
        with st.container(border=True):
            snapshot = browser_route_memory(
                st.session_state["chat_memory_request_id"],
                st.session_state["chat_memory_command"],
                st.session_state["chat_memory_route"],
            )
            if snapshot and snapshot.get("request_id") == st.session_state["chat_memory_request_id"]:
                if not st.session_state["chat_memory_loaded"]:
                    restored = parse_saved_route(snapshot.get("route"))
                    if restored is not None and not route_to_store(st.session_state["chat_context"]):
                        st.session_state["chat_context"] = restored
                    st.session_state["chat_memory_loaded"] = True
                if st.session_state["chat_memory_command"] != "read":
                    st.session_state["chat_memory_command"] = "read"
                    st.session_state["chat_memory_route"] = None
                    st.session_state["chat_memory_request_id"] += 1
            active_m = st.session_state.get("ai_model_choice", "auto")
            st.markdown(
                """
                <div class="ai-panel-header">
                    <div class="ai-title-left">
                        <span class="ai-icon-badge">💬</span>
                        <span>Trợ lý AI Hội thoại Đa Lượt</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            with st.expander("⚙️ Chế độ trợ lý", expanded=False):
                model_keys = list(SUPPORTED_MODELS.keys())
                c_idx = model_keys.index(active_m) if active_m in model_keys else 0
                chosen_model = st.selectbox(
                    "Mô hình AI:",
                    options=model_keys,
                    index=c_idx,
                    format_func=lambda k: SUPPORTED_MODELS[k],
                    key="ui_ai_model_selector",
                )
                if chosen_model != active_m:
                    st.session_state["ai_model_choice"] = chosen_model
                    st.rerun()

                st.caption(
                    "AI được cấu hình trên máy chủ. Khi không kết nối được, trợ lý dùng chế độ dự phòng."
                )

                force_offline_val = st.checkbox(
                    "Dùng chế độ offline",
                    value=st.session_state.get("force_offline_mode", False),
                )
                st.session_state["force_offline_mode"] = force_offline_val

                remembered = route_to_store(st.session_state["chat_context"])
                if remembered is not None:
                    st.caption(
                        f"Tuyến gần nhất trên trình duyệt này (tối đa 7 ngày): "
                        f"{remembered['origin']} → {remembered['destination']}."
                    )
                if st.button("Xóa tuyến đã nhớ", key="clear_chat_route_memory"):
                    st.session_state["chat_context"] = ChatContext()
                    st.session_state["chat_memory_loaded"] = True
                    st.session_state["chat_memory_request_id"] += 1
                    st.session_state["chat_memory_command"] = "clear"
                    st.session_state["chat_memory_route"] = None
                    st.rerun()

            # Khung chat cao ≥ 70vh.
            render_chat_history(
                st.session_state["chat_messages"],
                tall_mode=True,
                show_typing_indicator=False,
            )

            # Gợi ý nhanh đồng bộ kích thước, không lệch dòng
            qa1, qa2, qa3 = st.columns(3, vertical_alignment="center")
            quick_chat_prompt: Optional[str] = None
            with qa1:
                if st.button("🧭 Tìm đường", width="stretch"):
                    quick_chat_prompt = "Mình đi từ Cầu Kênh Tẻ đến RMIT, đường nào ít ngập?"
            with qa2:
                if st.button("🌦️ Kiểm tra mưa", width="stretch"):
                    quick_chat_prompt = "Quận 7 hiện có mưa không?"
            with qa3:
                if st.button("📍 Cách báo ngập", width="stretch"):
                    quick_chat_prompt = "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?"

            chat_text = st.chat_input("Hỏi thời tiết Quận 7/8/Nhà Bè, tìm đường hoặc báo ngập...")

        # Câu soạn từ nút "Hỏi AI" trên bản đồ → gửi ngay khi mở tab này.
        pending_prompt = st.session_state.pop("chat_pending_prompt", None)
        if quick_chat_prompt or chat_text or pending_prompt:
            _handle_user_chat_submit(
                user_text=quick_chat_prompt or chat_text or pending_prompt,
                orchestrator=orchestrator,
                force_offline=st.session_state.get("force_offline_mode", False),
            )
            st.rerun()

    with col_crowd:
        with st.container(border=True):
            st.markdown(
                """
                <div class="saas-section-title">
                    <span>📡 Báo ngập Cộng đồng (Crowdsourcing)</span>
                </div>
                <div class="saas-section-subtitle" title="Mô hình EWMA (α = 0.35) kết hợp chốt chặn Đồng thuận ≥ 3 báo cáo trong 60 phút">
                    Một đoạn đường chỉ được xác nhận ngập khi có từ 3 báo cáo trong 60 phút; báo cáo mới được tính nặng hơn báo cáo cũ.
                </div>
                """,
                unsafe_allow_html=True,
            )

            rep_road = st.text_input(
                "🛣️ Tuyến đường hoặc địa điểm ghi nhận (hỗ trợ Autocomplete):",
                value=st.session_state.get("report_road_input", "Đường Huỳnh Tấn Phát, Quận 7"),
                placeholder="Gõ số nhà, tên đường (VD: 15 trần xuân, Huỳnh Tấn Phát)...",
                key="ui_report_road_field",
            )
            st.session_state["report_road_input"] = rep_road

            _render_address_autocomplete_suggestions(
                current_val=st.session_state["report_road_input"],
                state_key="report_road_input",
                widget_key="ui_report_road_field",
                prefix_id="report",
            )

            # Mức ngập quan sát được: danh sách sổ xuống (giao diện v2) thay cho 3 thẻ + 3 nút "Chọn ...".
            report_levels = {
                "dry": "🟦 Khô ráo · 0 cm (an toàn)",
                "shallow": "🟨 Ngập nhẹ · khoảng 20 cm (đi chậm)",
                "deep": "🟥 Ngập sâu · trên 50 cm (nguy hiểm)",
            }
            level_keys = list(report_levels.keys())
            sel_status = st.selectbox(
                "Mức ngập bạn thấy",
                options=level_keys,
                index=level_keys.index(st.session_state.get("selected_report_status", "deep")),
                format_func=lambda k: report_levels[k],
                key="ui_report_level",
            )
            st.session_state["selected_report_status"] = sel_status

            depth_map = {"dry": 0.0, "shallow": 20.0, "deep": 55.0}
            label_map = {"dry": "Khô ráo (0cm)", "shallow": "Ngập nhẹ (20cm)", "deep": "Ngập sâu (55cm)"}
            fb_target_road = st.session_state["report_road_input"].strip() or "Đường Huỳnh Tấn Phát, Quận 7"

            if st.button(
                f"📤 Gửi báo cáo: {label_map[sel_status]} tại {fb_target_road}",
                type="primary",
                width="stretch",
                key="btn_submit_flood_report",
            ):
                res_fb = orchestrator.record_community_feedback(
                    edge_or_road_name=fb_target_road,
                    reported_status=sel_status,
                    water_depth_cm=depth_map[sel_status],
                )
                cons_ok = res_fb.get("consensus_reached", False)
                cnt = res_fb.get("recent_matching_reports", 1)
                st.toast(
                    f"Đã lưu báo cáo #{res_fb.get('feedback_id')} ({fb_target_road}) — "
                    f"Tiến độ đồng thuận: {cnt}/3 ({'Đã cập nhật đồ thị!' if cons_ok else 'Chờ đủ 3 báo cáo'}).",
                    icon="✅" if cons_ok else "📡",
                )
                st.rerun()

            # SỬA LỖI NHẬT KÝ BÁO CÁO CỘNG ĐỒNG: Lấy đúng `edge_sub_id` & `timestamp`, hiển thị "x phút trước" dạng Timeline
            st.markdown(
                """
                <div class="saas-section-title" style="font-size:14.5px; margin-top:12px; margin-bottom:4px;">
                    <span>📋 Nhật ký Báo cáo Cộng đồng (Timeline Mới nhất)</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            recent_logs = orchestrator.db_manager.get_recent_user_feedback(limit=6)
            if recent_logs:
                tl_html = []
                for row in recent_logs:
                    status_code = str(row.get("reported_status") or "shallow").lower()
                    road_display = _resolve_display_road_name(row)
                    rel_time = _format_relative_time_vn(row.get("timestamp") or row.get("created_at"))
                    depth_cm_val = float(row.get("water_depth_cm") or 0.0)

                    if status_code == "deep":
                        dot_color = "var(--risk-high)"
                        badge_html = f'<span class="badge-risk-high">🟥 Ngập sâu ({depth_cm_val:.0f} cm)</span>'
                    elif status_code == "shallow":
                        dot_color = "var(--risk-low)"
                        badge_html = f'<span class="badge-risk-low">🟨 Ngập nhẹ ({depth_cm_val:.0f} cm)</span>'
                    else:
                        dot_color = "var(--risk-safe)"
                        badge_html = '<span class="badge-risk-safe">🟦 Khô ráo (0 cm)</span>'

                    tl_html.append(
                        f'<div class="feedback-timeline-item">'
                        f'<span class="feedback-timeline-dot" style="background:{dot_color};"></span>'
                        f'<div>'
                        f'<div style="font-weight:700; font-size:13px; color:var(--heading);">'
                        f'#{row.get("feedback_id")} • {html.escape(road_display)}'
                        f"</div>"
                        f'<div style="font-size:12px; color:var(--muted-text); margin-top:2px;">'
                        f'🕒 {html.escape(rel_time)}'
                        f"</div>"
                        f"</div>"
                        f"{badge_html}"
                        f"</div>"
                    )
                st.markdown(f'<div class="feedback-timeline">{"".join(tl_html)}</div>', unsafe_allow_html=True)
            else:
                st.markdown(
                    """
                    <div class="empty-state-box">
                        <div style="font-size:22px; margin-bottom:4px;">🌤️</div>
                        <b>Chưa có báo cáo ngập nào gần đây</b><br>
                        Hãy là người đầu tiên gửi cập nhật tình trạng mặt đường để hỗ trợ cộng đồng!
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


# =============================================================================
# TAB 3: DỰ BÁO THỦY VĂN & ĐỊA HÌNH 3D (SỬA LỖI CHỒNG CHỮ PLOTLY + TOOLTIP γ, C_v)
# =============================================================================
def _render_page_hydrology_and_terrain(
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
    orchestrator: Optional[FloodPipelineOrchestrator] = None,
) -> None:
    render_page_hydrology_and_terrain(
        current_rain_enum=current_rain_enum,
        current_vehicle_enum=current_vehicle_enum,
        orchestrator=orchestrator or get_orchestrator(),
    )


def main() -> None:
    """Khung điều phối chính của ứng dụng Streamlit FloodAware (4 tab)."""
    st.set_page_config(page_title="FloodAware — Trợ lý AI Tìm Đường Tránh Ngập 3D", page_icon="🌊", layout="wide")
    install_ui_translation(st)  # dịch mọi nhãn theo ngôn ngữ đang chọn (Tiếng Việt: không đổi gì)
    init_theme_state()
    inject_liquid_glass_css()
    orchestrator = get_orchestrator()
    _init_session_state()

    rain_options = {
        "auto": ("📡 Tự động", None),
        "heavy": ("🌧️ Mưa lớn", RainLevel.HEAVY),
        "medium": ("🌦️ Mưa vừa", RainLevel.MEDIUM),
        "light": ("🌤️ Mưa nhỏ", RainLevel.LIGHT),
        "none": ("☀️ Khô ráo", RainLevel.NONE),
    }
    vehicle_options = {
        "scooter": ("🛵 Xe ga", VehicleType.SCOOTER),
        "motorbike": ("🏍️ Xe số", VehicleType.MOTORBIKE),
        "car": ("🚗 Ô tô", VehicleType.CAR),
    }

    current_rain_enum = rain_options.get(st.session_state["rain_select"], ("", None))[1]
    if current_rain_enum is None:
        current_rain_enum = (
            st.session_state["last_trace"].intent.rain_level
            if st.session_state.get("last_trace")
            else RainLevel.MEDIUM
        )
    current_vehicle_enum = vehicle_options.get(st.session_state["vehicle_select"], ("", VehicleType.SCOOTER))[1]

    render_hero_header(active_rain=current_rain_enum, active_page=st.session_state.get("active_page", "PAGE_MAP"))

    # Thanh điều hướng 4 trang (radio được CSS vẽ thành thanh tab; giữ st.radio vì test của nhóm khóa CSS này)
    nav_col, lang_col, theme_col = st.columns([4.6, 1.15, 0.95], vertical_alignment="center")
    with nav_col:
        selected_page = st.radio(
            "Điều hướng trang chức năng:",
            options=PAGE_KEYS,
            index=PAGE_KEYS.index(st.session_state.get("active_page", "PAGE_MAP")),
            format_func=lambda k: PAGE_LABELS[k],
            horizontal=True,
            label_visibility="collapsed",
            key="ui_top_page_nav",
        )
    with lang_col:
        # Chỉ cho chọn Việt + Anh; bản dịch 4 ngôn ngữ còn lại vẫn nằm trong code (src/ui/i18n.py) nếu sau này cần bật lại.
        lang_keys = [k for k in ("vi", "en") if k in SUPPORTED_LANGUAGES]
        cur_lang = st.session_state.get("ui_lang", "vi")
        if cur_lang not in lang_keys:
            cur_lang = "vi"
            st.session_state["ui_lang"] = "vi"
        st.selectbox(
            "Language / Ngôn ngữ",
            options=lang_keys,
            index=lang_keys.index(cur_lang),
            format_func=lambda k: SUPPORTED_LANGUAGES[k],
            label_visibility="collapsed",
            key="ui_lang",
        )
    with theme_col:
        render_theme_toggle()
    st.session_state["active_page"] = selected_page

    st.markdown('<div class="tab-view-enter">', unsafe_allow_html=True)
    if selected_page == "PAGE_MAP":
        map_page.render_page_map(
            orchestrator,
            rain_options,
            vehicle_options,
            current_rain_enum,
            current_vehicle_enum,
            handle_chat_submit_fn=_handle_user_chat_submit,
        )
    elif selected_page == "PAGE_AI_REPORT":
        _render_page_ai_and_crowdsourcing(
            orchestrator=orchestrator,
            start_quick_chat_fn=_start_quick_chat,
            handle_chat_submit_fn=_handle_user_chat_submit,
        )
    elif selected_page == "PAGE_HYDROLOGY":
        _render_page_hydrology_and_terrain(
            current_rain_enum=current_rain_enum,
            current_vehicle_enum=current_vehicle_enum,
            orchestrator=orchestrator,
        )
    elif selected_page == "PAGE_WEATHER":
        render_weather_page()
    st.markdown("</div>", unsafe_allow_html=True)
    # Lời nhắc rủi ro cố định ở mọi tab (Agent.md: không bao giờ khẳng định "đảm bảo 100% không ngập")
    st.markdown(
        '<div class="fa-disclaimer" role="note">'
        "<b>Lưu ý:</b> Kết quả chỉ là ước lượng rủi ro ngập từ địa hình, mưa và triều, "
        "không đảm bảo 100% không ngập. Luôn quan sát thực tế trước khi di chuyển."
        "</div>",
        unsafe_allow_html=True,
    )
    _finish_i18n_run(st)


if __name__ == "__main__":
    main()