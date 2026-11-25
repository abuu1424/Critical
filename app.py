"""app.py — Entry-point router điều phối 4 tab FloodAware (Bản đồ, Trợ lý & Báo ngập, Thủy văn, Thời tiết)."""

import html
import os
import subprocess
import sys
import urllib.parse
from typing import List, Optional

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
from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.address_autocomplete import AddressSuggestion, get_autocomplete_service
from src.ui.ai_report_page import format_relative_time_vn, resolve_display_road_name
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import process_user_chat_turn
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store
from src.ui.flood_data_explainer import render_flood_data_explainer
from src.ui.route_warnings import snap_gap_warnings
from src.ui.address_searchbox import HAS_SEARCHBOX, render_address_searchbox, reset_searchbox
from src.ui.theme_mode import is_dark_mode as _is_dark_mode_for_inputs, themed_plotly_chart
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.vn_time import now_vn, tide_now
from src.ui.hydrology_page import render_page_hydrology_and_terrain
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_hero_header,
    render_route_results_cards,
)
from src.ui.map_page import infer_turn_step_icon
from src.ui.trip_plan_panel import (
    PLAN_SHOW_FORM_KEY,
    close_trip_plan,
    has_trip_plan,
    render_trip_plan_form,
    render_trip_plan_results,
)
from src.ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)
from src.ui.session_actions import (
    PAGE_KEYS, PAGE_LABELS, handle_user_chat_submit, init_session_state, run_route_search_from_form, start_quick_chat,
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


ROUTE_FIELD_STATE = {
    "ui_origin_field": "origin_input",
    "ui_dest_field": "dest_input",
    "ui_veh_segmented": "vehicle_select",
    "ui_rain_segmented": "rain_select",
}


def _sync_route_field(widget_key: str) -> None:
    """Hẹn cập nhật ô Điểm đi/Điểm đến ở lượt chạy sau (ô đã vẽ thì không gán trực tiếp được).

    Trước đây code xóa khóa của ô rồi st.rerun(); nhưng trình duyệt gửi lại giá trị cũ của ô nên
    ô vẫn trống/cũ dù đã bấm "Đặt Điểm đến" trong danh bạ. Giờ đặt cờ, rồi
    `_apply_route_field_sync` ghi giá trị mới vào ô TRƯỚC khi ô được vẽ.
    """
    pending: set[str] = set(st.session_state.get("_route_field_sync", ()))
    pending.add(widget_key)
    st.session_state["_route_field_sync"] = sorted(pending)


def _apply_route_field_sync() -> None:
    """Gọi trước khi vẽ hai ô nhập: chép origin_input/dest_input vào ô đang được hẹn cập nhật."""
    for widget_key in st.session_state.pop("_route_field_sync", []) or []:
        state_key = ROUTE_FIELD_STATE.get(widget_key)
        if state_key:
            st.session_state[widget_key] = st.session_state.get(state_key, "")
            reset_searchbox(widget_key)  # ô gợi ý (nếu dùng) cũng hiện giá trị mới
    for widget_key, state_key in ROUTE_FIELD_STATE.items():
        if widget_key not in st.session_state:
            st.session_state[widget_key] = st.session_state.get(state_key, "")


def _render_address_autocomplete_suggestions(
    current_val: str,
    state_key: str,
    widget_key: str,
    prefix_id: str,
) -> None:
    """
    Hiển thị hộp gợi ý địa chỉ tự động kiểu Google Maps ngay dưới ô nhập liệu
    khi người dùng gõ từ khóa hoặc số nhà (VD: '15 trần xuân' -> '15 Đường Trần Xuân Soạn, Quận 7').
    """
    if HAS_SEARCHBOX:
        return  # gợi ý đã hiện ngay trong ô (searchbox)
    query_txt = (current_val or "").strip()
    if len(query_txt) < 2:
        return

    ac_service = get_autocomplete_service()
    suggestions: List[AddressSuggestion] = ac_service.suggest(query_txt, limit=4)
    if not suggestions:
        return

    if any(query_txt.lower() == s.display_text.lower() for s in suggestions):
        return

    st.markdown(
        '<div class="ac-header-caption">✨ Gợi ý địa chỉ thông minh (nhấn để điền nhanh):</div>',
        unsafe_allow_html=True,
    )
    for idx, sug in enumerate(suggestions[:3]):
        btn_label = f"{sug.category_icon} {sug.display_text}"
        if st.button(
            btn_label,
            key=f"ac_btn_{prefix_id}_{idx}_{sug.display_text}",
            help=f"{sug.primary_label} — {sug.secondary_label} (GPS: {sug.lat:.5f}, {sug.lon:.5f})",
            width="stretch",
        ):
            st.session_state[state_key] = sug.display_text
            _sync_route_field(widget_key)
            st.rerun()


MAP_LAYERS = {
    "water": ("Vùng nước ngập", "Tô màu độ sâu nước dọc các đoạn đường"),
    "buildings": ("Nhà & công trình 3D", "Khối nhà cao tầng (chỉ ở bản đồ 3D)"),
    "routes": ("Tuyến đường gợi ý", "Tuyến an toàn và tuyến ngắn nhất"),
}


def _render_map_layer_picker(map_mode: str) -> tuple:
    """Lớp hiển thị dạng danh sách sổ xuống (popover) thay 3 ô tick bị cắt chữ "N…", "Đ…".

    Trả về (nước, nhà, tuyến). Ở chế độ không dùng lớp (mặt cắt, địa hình 3D) vẫn hiện để người dùng thấy
    lựa chọn của mình được giữ, nhưng ghi rõ là không áp dụng.
    """
    # Không gán sẵn giá trị qua session_state: nội dung popover chỉ được dựng khi mở lần đầu, công tắc khi đó lấy
    # giá trị mặc định của widget (value=True) chứ không lấy giá trị gán sẵn → từng hiện "3/3" mà công tắc tắt.
    on_count = sum(1 for k in MAP_LAYERS if st.session_state.get(f"ui_layer_{k}", True))
    states = []
    with st.popover(f"Lớp hiển thị · {on_count}/{len(MAP_LAYERS)}", icon=":material/layers:", width="stretch"):
        st.markdown('<div class="popover-title">Lớp trên bản đồ</div>', unsafe_allow_html=True)
        for k, (label, hint) in MAP_LAYERS.items():
            states.append(st.toggle(label, value=True, key=f"ui_layer_{k}"))
            st.markdown(f'<div class="layer-hint">{html.escape(hint)}</div>', unsafe_allow_html=True)
        if map_mode in ("ORS", "DEM3D"):
            st.caption("Chế độ mặt cắt / địa hình 3D không dùng các lớp này.")
        elif map_mode == "2D":
            st.caption("Bản đồ 2D chỉ dùng lớp tuyến đường.")
    return tuple(bool(v) for v in states)

_format_relative_time_vn = format_relative_time_vn
_resolve_display_road_name = resolve_display_road_name
_infer_turn_step_icon = infer_turn_step_icon


def _run_route_search_from_form(**kwargs):
    """Gọi hàm tìm đường của main, tự truyền st_module nếu hàm đó yêu cầu."""
    import inspect

    if "st_module" in inspect.signature(run_route_search_from_form).parameters:
        kwargs.setdefault("st_module", st)
    return run_route_search_from_form(**kwargs)


def _render_map_ai_fab(orchestrator: FloodPipelineOrchestrator) -> None:
    """Nút "Hỏi AI" nổi ở góc phải dưới bản đồ.

    Khung mở ra là một cột dọc hẹp (~344px, CSS `.fab-marker` trong assets/ui_v2.css) để không che bản đồ:
    câu hỏi/câu trả lời gần nhất ở trên, ô soạn ở dưới, hai nút xếp dọc.
    - "Hỏi ngay": trả lời ngay trong khung nhỏ (cùng bộ xử lý với tab Trợ lý AI, cùng lịch sử chat).
    - "Mở trong Trợ lý AI": chuyển sang tab Trợ lý AI và gửi câu đang soạn ở đó.
    """
    if st.session_state.pop("map_ai_clear", False):
        st.session_state["map_ai_draft"] = ""
    with st.container(key="map_ai_fab"):
        with st.popover("Hỏi trợ lý", icon=":material/chat_bubble:"):
            st.markdown(
                '<div class="fab-marker"></div>'
                '<div class="popover-title">Hỏi trợ lý FloodAware</div>'
                '<div class="popover-sub">Hỏi đường tránh ngập, mưa hiện tại hoặc cách báo ngập.</div>',
                unsafe_allow_html=True,
            )
            # Khung trả lời nằm trên ô soạn (như một cuộc chat); điền sau khi xử lý nút bấm bên dưới.
            answer_slot = st.container()
            draft = st.text_area(
                "Câu hỏi",
                key="map_ai_draft",
                placeholder="VD: Từ Lotte Mart Q7 về ĐH Tôn Đức Thắng, mưa lớn đi đường nào?",
                height=76,
                label_visibility="collapsed",
            )
            ask_now = st.button("Hỏi ngay", key="btn_map_ai_ask", type="primary", width="stretch",
                                disabled=len(draft.strip()) < 2)
            open_tab = st.button("Mở trong Trợ lý AI", key="btn_map_ai_open", width="stretch",
                                 icon=":material/open_in_new:")
            if open_tab:
                if len(draft.strip()) >= 2:
                    st.session_state["chat_pending_prompt"] = draft.strip()
                st.session_state["map_ai_clear"] = True
                st.session_state["page_pending"] = "PAGE_AI_REPORT"
                st.rerun()
            if ask_now:
                before = st.session_state.get("last_trace")
                _handle_user_chat_submit(
                    user_text=draft,
                    orchestrator=orchestrator,
                    force_offline=st.session_state.get("force_offline_mode", False),
                )
                st.session_state["map_ai_clear"] = True
                if st.session_state.get("last_trace") is not before:
                    st.rerun()  # có tuyến mới → vẽ lại bản đồ; câu trả lời vẫn nằm trong khung này
            messages = st.session_state.get("chat_messages", [])
            last_answer = next((m for m in reversed(messages) if m.role == "assistant"), None)
            last_question = next((m for m in reversed(messages) if m.role == "user"), None)
            if last_answer is not None:
                with answer_slot:
                    if last_question is not None:
                        st.markdown(
                            f'<div class="fab-question">{html.escape(last_question.content)}</div>',
                            unsafe_allow_html=True,
                        )
                    text = html.escape(last_answer.content).replace("\n", "<br>").replace("**", "")
                    st.markdown(
                        f'<div class="fab-answer" tabindex="0" role="region" aria-label="Câu trả lời gần nhất">'
                        f'<div class="fab-answer-meta">Trả lời gần nhất · {last_answer.timestamp}</div>'
                        f"{text}</div>",
                        unsafe_allow_html=True,
                    )


# =============================================================================
# TAB 1: BẢN ĐỒ & TÌM ĐƯỜNG (CỘT TRÁI ~380PX GỌN 3 KHỐI + BẢN ĐỒ CAO SÁT MÀN HÌNH)
# =============================================================================
def _render_page_map(
    orchestrator: FloodPipelineOrchestrator,
    rain_options: dict,
    vehicle_options: dict,
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
    handle_chat_submit_fn=None,
) -> None:
    trace = st.session_state.get("last_trace")
    is_full = st.session_state.get("map_fullscreen", False)

    # Đang có kế hoạch theo dự báo: thu gọn bảng tìm đường và đặt kết quả kế hoạch CẠNH bản đồ, để người dùng
    # so sánh các mốc giờ mà không phải cuộn lên xuống giữa bảng và bản đồ. Bảng tìm đường vẫn được vẽ (ẩn bằng
    # CSS) để giữ nguyên giá trị các ô; bấm "Sửa điểm đi, điểm đến" thì hiện lại.
    plan_slot = None
    if has_trip_plan() and not is_full:
        col_left, col_main = st.columns([1.4, 2.0], gap="medium")
        show_form = bool(st.session_state.get(PLAN_SHOW_FORM_KEY, False))
        with col_left:
            bar_edit, bar_close = st.columns(2, gap="small")
            with bar_edit:
                if st.button(
                    "Ẩn bảng tìm đường" if show_form else "Sửa điểm đi, điểm đến",
                    icon=":material/expand_less:" if show_form else ":material/edit_location_alt:",
                    width="stretch", key="btn_plan_toggle_form",
                ):
                    st.session_state[PLAN_SHOW_FORM_KEY] = not show_form
                    st.rerun()
            with bar_close:
                if st.button("Đóng kế hoạch", icon=":material/close:", width="stretch", key="btn_plan_close"):
                    close_trip_plan()
                    st.session_state[PLAN_SHOW_FORM_KEY] = False
                    st.rerun()
            col_sidebar = st.container(key="plan_form_box")
            plan_slot = st.container(key="plan_results_box")
        if not show_form:
            st.markdown("<style>.st-key-plan_form_box{display:none !important;}</style>", unsafe_allow_html=True)
    elif is_full:
        col_sidebar, col_main = st.columns([0.85, 2.85], gap="medium")
    else:
        col_sidebar, col_main = st.columns([1.0, 2.35], gap="medium")

    with col_sidebar:
        with st.container(border=True):
            st.markdown(
                """
                <div class="saas-section-title">
                    <span>Tìm đường tránh ngập</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # KHỐI (1): Điểm đi / Điểm đến trong một khung có key (CSS .st-key-route_inputs vẽ đường nối dọc).
            # Trước đây khung mở/đóng bằng hai st.markdown riêng nên Streamlit vẽ một thanh rỗng phía trên.
            _apply_route_field_sync()
            with st.container(key="route_inputs"):
                if HAS_SEARCHBOX:
                    st.markdown('<div class="route-field-label">Điểm xuất phát</div>', unsafe_allow_html=True)
                orig_col, orig_clr_col = st.columns([5.6, 1.0], vertical_alignment="bottom" if not HAS_SEARCHBOX else "top")
                with orig_col:
                    if HAS_SEARCHBOX:
                        origin_val = render_address_searchbox(
                            "Điểm xuất phát",
                            "Số nhà, tên đường hoặc địa điểm",
                            "ui_origin_field",
                            st.session_state.get("origin_input", ""),
                            "origin_input",
                            dark=_is_dark_mode_for_inputs(),
                        )
                    else:
                        origin_val = st.text_input(
                            "Điểm xuất phát",
                            placeholder="Số nhà, tên đường hoặc địa điểm",
                            key="ui_origin_field",
                        )
                    st.session_state["origin_input"] = origin_val
                with orig_clr_col:
                    if st.button("✕", key="btn_clear_orig", help="Xóa điểm đi", width="stretch"):
                        st.session_state["origin_input"] = ""
                        _sync_route_field("ui_origin_field")
                        st.rerun()

                _render_address_autocomplete_suggestions(
                    current_val=st.session_state["origin_input"],
                    state_key="origin_input",
                    widget_key="ui_origin_field",
                    prefix_id="orig",
                )

                if HAS_SEARCHBOX:
                    st.markdown('<div class="route-field-label">Điểm đến</div>', unsafe_allow_html=True)
                dest_col, swap_col, dest_clr_col = st.columns([4.5, 1.05, 1.05], vertical_alignment="bottom" if not HAS_SEARCHBOX else "top")
                with dest_col:
                    if HAS_SEARCHBOX:
                        dest_val = render_address_searchbox(
                            "Điểm đến",
                            "VD: ĐH Tôn Đức Thắng",
                            "ui_dest_field",
                            st.session_state.get("dest_input", ""),
                            "dest_input",
                            dark=_is_dark_mode_for_inputs(),
                        )
                    else:
                        dest_val = st.text_input(
                            "Điểm đến",
                            placeholder="VD: ĐH Tôn Đức Thắng",
                            key="ui_dest_field",
                        )
                    st.session_state["dest_input"] = dest_val
                with swap_col:
                    if st.button("⇅", key="btn_swap_route", help="Đổi chiều Điểm đi và Điểm đến", width="stretch"):
                        st.session_state["origin_input"], st.session_state["dest_input"] = (
                            st.session_state["dest_input"],
                            st.session_state["origin_input"],
                        )
                        _sync_route_field("ui_origin_field")
                        _sync_route_field("ui_dest_field")
                        st.rerun()
                with dest_clr_col:
                    if st.button("✕", key="btn_clear_dest", help="Xóa điểm đến", width="stretch"):
                        st.session_state["dest_input"] = ""
                        _sync_route_field("ui_dest_field")
                        st.rerun()

                _render_address_autocomplete_suggestions(
                    current_val=st.session_state["dest_input"],
                    state_key="dest_input",
                    widget_key="ui_dest_field",
                    prefix_id="dest",
                )

            # KHỐI (2): Phương tiện + Thời tiết dạng danh sách sổ xuống (giao diện v2, theo góp ý người dùng)
            veh_keys = list(vehicle_options.keys())
            rain_keys = list(rain_options.keys())
            with st.container(key="route_selects"):
                sel_veh_col, sel_rain_col = st.columns(2, gap="small")
                with sel_veh_col:
                    selected_veh_key = st.selectbox(
                        "Phương tiện",
                        options=veh_keys,
                        format_func=lambda k: vehicle_options[k][0],
                        key="ui_veh_segmented",
                        help="Số trong ngoặc là mực nước tối đa xe đi qua an toàn.",
                    )
                with sel_rain_col:
                    selected_rain_key = st.selectbox(
                        "Thời tiết",
                        options=rain_keys,
                        format_func=lambda k: rain_options[k][0],
                        key="ui_rain_segmented",
                        help="“Tự động” lấy mưa hiện tại từ Open-Meteo. Xem chi tiết ở trang Dự báo thời tiết.",
                    )
            st.session_state["vehicle_select"] = selected_veh_key
            current_vehicle_enum = vehicle_options[selected_veh_key][1]
            st.session_state["rain_select"] = selected_rain_key

            # Thanh trượt "Chấp nhận đi vòng tối đa: X%"
            max_detour_val = st.slider(
                "Chấp nhận đi vòng tối đa (%)",
                min_value=10,
                max_value=100,
                value=int(st.session_state.get("max_detour_pct", 50)),
                step=5,
                help="Ngưỡng tâm lý chấp nhận đi vòng để tránh vùng ngập chết máy (mặc định ≤ 50%).",
                key="ui_max_detour_slider",
            )
            st.session_state["max_detour_pct"] = max_detour_val

            # KHỐI (3): Nút CTA lớn "Tìm đường an toàn"
            is_invalid_input = not (st.session_state["origin_input"].strip() and st.session_state["dest_input"].strip())
            cta_status_slot = st.empty()
            search_clicked = cta_status_slot.button(
                "Tìm đường an toàn",
                icon=":material/alt_route:",
                type="primary",
                width="stretch",
                disabled=is_invalid_input,
                key="btn_main_route_cta",
            )
            if is_invalid_input:
                st.caption("Nhập đủ Điểm xuất phát và Điểm đến để bật nút tìm đường.")

            # Mục thu gọn "Thử nhanh" (lộ trình mẫu & kịch bản mẫu không chiếm chỗ)
            preset_triggered = False
            preset_tide_level: Optional[float] = None
            preset_dep_time: Optional[str] = None
            ac_svc = get_autocomplete_service()
            dir_just_used = bool(st.session_state.pop("ui_directory_just_used", False))
            dir_notice = st.session_state.pop("ui_directory_notice", None)
            if dir_notice:
                st.toast(dir_notice, icon=":material/check_circle:")
            with st.expander(
                f"Tuyến mẫu & danh bạ {ac_svc.street_count_label()} đường",
                icon=":material/bolt:",
                expanded=dir_just_used,
            ):
                p_col1, p_col2 = st.columns(2)
                with p_col1:
                    if st.button("Lotte Q7 ➔ ĐH TĐT", width="stretch"):
                        st.session_state["origin_input"] = "Lotte Mart Quận 7"
                        st.session_state["dest_input"] = "ĐH Tôn Đức Thắng"
                        preset_triggered = True
                with p_col2:
                    if st.button("Cầu Kênh Tẻ ➔ RMIT", width="stretch"):
                        st.session_state["origin_input"] = "Cầu Kênh Tẻ"
                        st.session_state["dest_input"] = "ĐH RMIT"
                        preset_triggered = True

                sc_col1, sc_col2, sc_col3 = st.columns(3)
                with sc_col1:
                    if st.button("☀️ Khô ráo", help=SCENARIO_1_DRY_WEATHER.description, width="stretch"):
                        st.session_state["origin_input"] = SCENARIO_1_DRY_WEATHER.origin
                        st.session_state["dest_input"] = SCENARIO_1_DRY_WEATHER.destination
                        st.session_state["rain_select"] = "none"
                        st.session_state["rain_preset_pending"] = "none"
                        st.session_state["vehicle_select"] = "scooter"
                        _sync_route_field("ui_veh_segmented")
                        _sync_route_field("ui_rain_segmented")
                        current_vehicle_enum = SCENARIO_1_DRY_WEATHER.vehicle_type
                        preset_tide_level = SCENARIO_1_DRY_WEATHER.tide_hon_dau_m
                        preset_dep_time = SCENARIO_1_DRY_WEATHER.departure_time
                        preset_triggered = True
                with sc_col2:
                    if st.button("🌧️ Mưa lớn", help=SCENARIO_2_HEAVY_RAIN.description, width="stretch"):
                        st.session_state["origin_input"] = SCENARIO_2_HEAVY_RAIN.origin
                        st.session_state["dest_input"] = SCENARIO_2_HEAVY_RAIN.destination
                        st.session_state["rain_select"] = "heavy"
                        st.session_state["rain_preset_pending"] = "heavy"
                        st.session_state["vehicle_select"] = "scooter"
                        _sync_route_field("ui_veh_segmented")
                        _sync_route_field("ui_rain_segmented")
                        current_vehicle_enum = SCENARIO_2_HEAVY_RAIN.vehicle_type
                        preset_tide_level = SCENARIO_2_HEAVY_RAIN.tide_hon_dau_m
                        preset_dep_time = SCENARIO_2_HEAVY_RAIN.departure_time
                        preset_triggered = True
                with sc_col3:
                    if st.button("🌊 Mưa+Triều", help=SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.description, width="stretch"):
                        st.session_state["origin_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.origin
                        st.session_state["dest_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.destination
                        st.session_state["rain_select"] = "heavy"
                        st.session_state["rain_preset_pending"] = "heavy"
                        st.session_state["vehicle_select"] = "scooter"
                        _sync_route_field("ui_veh_segmented")
                        _sync_route_field("ui_rain_segmented")
                        current_vehicle_enum = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.vehicle_type
                        preset_tide_level = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.tide_hon_dau_m
                        preset_dep_time = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.departure_time
                        preset_triggered = True

                picked_entry = st.selectbox(
                    "Tra cứu danh bạ đường:",
                    options=ac_svc.directory_labels(),
                    key="ui_directory_picker",
                    help="Gõ để lọc trong toàn bộ danh bạ rồi bấm Đặt Điểm đi / Điểm đến.",
                )
                clean_picked = picked_entry.split(" (")[0].split(" — ")[0].strip()
                d_col1, d_col2 = st.columns(2)
                with d_col1:
                    if st.button("🟢 Đặt Điểm đi", width="stretch", key="btn_dir_set_orig"):
                        st.session_state["origin_input"] = clean_picked
                        _sync_route_field("ui_origin_field")
                        st.session_state["ui_directory_just_used"] = True
                        st.session_state["ui_directory_notice"] = f"Đã đặt Điểm đi: {clean_picked}"
                        st.rerun()
                with d_col2:
                    if st.button("🔴 Đặt Điểm đến", width="stretch", key="btn_dir_set_dest"):
                        st.session_state["dest_input"] = clean_picked
                        _sync_route_field("ui_dest_field")
                        st.session_state["ui_directory_just_used"] = True
                        st.session_state["ui_directory_notice"] = f"Đã đặt Điểm đến: {clean_picked}"
                        st.rerun()

            if search_clicked or preset_triggered:
                if preset_triggered:
                    _sync_route_field("ui_origin_field")
                    _sync_route_field("ui_dest_field")
                cta_status_slot.markdown(
                    """
                    <div class="btn-primary" style="width:100%; min-height:40px; opacity:0.92;">
                        <span class="btn-inline-spinner"></span>
                        <span>Đang tính lộ trình an toàn...</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if preset_tide_level is None and not preset_dep_time:
                    # Tìm đường thường (không phải kịch bản mẫu): tính mực triều lúc này (giờ Việt Nam).
                    # Trước đây truyền None nên pipeline bỏ qua triều, kể cả lúc triều cường.
                    tide_row = tide_now(orchestrator.db_manager)
                    if tide_row is not None:
                        preset_tide_level = float(tide_row["muc_nuoc_hon_dau"])
                        preset_dep_time = now_vn().strftime("%Y-%m-%d %H:%M")
                _run_route_search_from_form(
                    orchestrator=orchestrator,
                    origin_text=st.session_state["origin_input"],
                    dest_text=st.session_state["dest_input"],
                    rain_level=rain_options[st.session_state["rain_select"]][1],
                    vehicle_type=current_vehicle_enum,
                    force_offline=st.session_state.get("force_offline_mode", False),
                    tide_level=preset_tide_level,
                    departure_time=preset_dep_time,
                )
                st.rerun()

            # Lên kế hoạch theo dự báo mưa/triều (khối thu gọn; kết quả hiện phía trên bản đồ)
            render_trip_plan_form(
                orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
            )

            # KẾT QUẢ HIỆN NGAY DƯỚI CTA (Bảng so sánh gọn Ngắn nhất vs An toàn)
            active_computation = trace.computation if trace else None
            short_water_cm = safe_water_cm = None
            if active_computation is not None and trace is not None:
                intent_obj = getattr(trace, "intent", None)
                rain_used = getattr(intent_obj, "rain_level", None)
                tide_used = getattr(intent_obj, "tide_level", None)
                short_water_cm = path_max_water_depth_cm(
                    orchestrator.pathfinder, active_computation.shortest_path, rain_used, tide_used
                )
                safe_water_cm = path_max_water_depth_cm(
                    orchestrator.pathfinder, active_computation.flood_aware_path, rain_used, tide_used
                )
            render_route_results_cards(
                computation=active_computation,
                active_vehicle=current_vehicle_enum,
                selected_route=st.session_state.get("selected_route_highlight", "both"),
                max_detour_pct=max_detour_val,
                short_water_cm=short_water_cm,
                safe_water_cm=safe_water_cm,
            )
            if active_computation is not None and trace is not None:
                for gap_msg in snap_gap_warnings(
                    active_computation,
                    getattr(trace.decision, "resolved_origin_coords", None),
                    getattr(trace.decision, "resolved_dest_coords", None),
                    origin_name=getattr(trace.intent, "origin", None) or "Điểm đi",
                    dest_name=getattr(trace.intent, "destination", None) or "Điểm đến",
                ):
                    st.warning(gap_msg, icon=":material/wrong_location:")
                intent_for_info = getattr(trace, "intent", None)
                rain_for_info = getattr(intent_for_info, "rain_level", None)
                render_flood_data_explainer(
                    rain_key=getattr(rain_for_info, "value", None) or "medium",
                    tide_level=getattr(intent_for_info, "tide_level", None),
                    clearance_cm=current_vehicle_enum.safe_clearance_m * 100.0,
                    short_water_cm=short_water_cm,
                    safe_water_cm=safe_water_cm,
                    departure_time=getattr(intent_for_info, "departure_time", None),
                )
            if trace is not None and active_computation is None and getattr(trace, "final_response", None):
                msg_txt = getattr(trace.final_response, "natural_language_answer", "")
                if msg_txt:
                    st.warning(f"ℹ️ {msg_txt}")
            if trace is not None and getattr(trace, "rain_context", None):
                rain_info = trace.rain_context
                if rain_info.get("source") == "Open-Meteo":
                    # Chỉ giữ giờ:phút (trước đây in nguyên chuỗi ISO "2026-11-25T14:15+07:00" và mã "(none)");
                    # tọa độ và đường dẫn nguồn để trong dấu (?) cho gọn.
                    def _hhmm(stamp: object) -> str:
                        text = str(stamp or "")
                        return text[11:16] if len(text) >= 16 and text[10] in "T " else text

                    st.caption(
                        f"🌧️ {rain_info['label']}: {rain_info['mm_per_hour']:.1f} mm/giờ · "
                        f"hiệu lực {_hhmm(rain_info.get('valid_at'))} · lấy lúc {_hhmm(rain_info.get('fetched_at'))}",
                        help=(
                            f"Tọa độ {rain_info['latitude']:.3f}, {rain_info['longitude']:.3f} · "
                            f"{rain_info['source_url']}"
                        ),
                    )
                else:
                    st.caption("🌧️ " + rain_info.get("label", "Mức mưa mặc định của mô hình"))

            if active_computation is not None:
                hl_options = ["both", "safe", "shortest"]
                hl_choice = st.selectbox(
                    "Tuyến hiển thị trên bản đồ",
                    options=hl_options,
                    index=hl_options.index(st.session_state.get("selected_route_highlight", "both")),
                    format_func=lambda x: {
                        "both": "Cả 2 tuyến",
                        "safe": "🟢 Chỉ tuyến an toàn",
                        "shortest": "🔴 Chỉ tuyến ngắn nhất",
                    }[x],
                    key="ui_route_highlight_radio",
                )
                st.session_state["selected_route_highlight"] = hl_choice

    if plan_slot is not None:
        with plan_slot:
            render_trip_plan_results(
                orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
            )

    with col_main:
        if plan_slot is None:
            render_trip_plan_results(
                orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
            )
        with st.container(border=True, key="map_panel"):
            # Thanh điều khiển bản đồ: chế độ (sổ xuống) · lớp hiển thị (sổ xuống) · toàn màn hình
            ctrl_left, ctrl_mid, ctrl_right = st.columns([1.35, 1.0, 0.75], vertical_alignment="bottom")
            with ctrl_left:
                map_mode_options = ["3D", "2D", "ORS", "DEM3D"]
                map_mode = st.selectbox(
                    "Chế độ bản đồ",
                    options=map_mode_options,
                    index=map_mode_options.index(st.session_state.get("active_map_mode", "3D")),
                    format_func=lambda m: {
                        "3D": "Bản đồ 3D đô thị",
                        "2D": "Bản đồ 2D lộ trình",
                        "ORS": "Mặt cắt cao độ",
                        "DEM3D": "Địa hình 3D",
                    }[m],
                    label_visibility="collapsed",
                    key="ui_map_mode_radio",
                )
                st.session_state["active_map_mode"] = map_mode
            with ctrl_mid:
                show_water, show_buildings, show_routes = _render_map_layer_picker(map_mode)
            with ctrl_right:
                fs_label = "Thu gọn" if is_full else "Toàn màn hình"
                if st.button(fs_label, key="btn_toggle_map_fs", width="stretch",
                             icon=":material/close_fullscreen:" if is_full else ":material/open_in_full:"):
                    st.session_state["map_fullscreen"] = not is_full
                    st.rerun()

            target_map_h = 740 if is_full else 580

            if trace and trace.computation:
                c = trace.computation
                orig_coords = trace.decision.resolved_origin_coords
                dest_coords = trace.decision.resolved_dest_coords
                orig_name = trace.intent.origin or st.session_state["origin_input"] or "Điểm đi"
                dest_name = trace.intent.destination or st.session_state["dest_input"] or "Điểm đến"
                hl_mode = st.session_state.get("selected_route_highlight", "both")

                if map_mode == "3D":
                    render_3d_map(
                        computation=c,
                        orig_coords=orig_coords,
                        dest_coords=dest_coords,
                        origin_name=orig_name,
                        dest_name=dest_name,
                        show_water=show_water,
                        show_buildings=show_buildings,
                        show_routes=show_routes,
                        selected_route=hl_mode,
                        terrain_mode=False,
                        map_height=target_map_h,
                    )
                elif map_mode == "2D":
                    render_2d_route_map(
                        computation=c,
                        orig_coords=orig_coords,
                        dest_coords=dest_coords,
                        origin_name=orig_name,
                        dest_name=dest_name,
                        show_routes=show_routes,
                        selected_route=hl_mode,
                        map_height=target_map_h,
                    )
                elif map_mode == "ORS":
                    st.markdown('<div class="chart-card-title">⛰️ Mặt cắt Địa hình & Độ sâu Ngập dọc Tuyến (Mốc Hòn Dấu)</div>', unsafe_allow_html=True)
                    themed_plotly_chart(
                        build_ors_elevation_chart(c, vehicle_type=current_vehicle_enum),
                        alt="Biểu đồ mặt cắt: cao độ mặt đường và độ sâu ngập ước tính dọc tuyến đã chọn.",
                        width="stretch",
                        config={"displayModeBar": False},
                    )
                else:
                    render_3d_map(
                        computation=c,
                        orig_coords=orig_coords,
                        dest_coords=dest_coords,
                        origin_name=orig_name,
                        dest_name=dest_name,
                        terrain_mode=True,
                        map_height=target_map_h,
                    )
            else:
                render_default_support_map(map_height=target_map_h)

            _render_map_ai_fab(orchestrator)

        # Khuyến nghị lộ trình AI dạng Timeline từng chặng + Mở trong Google Maps & Sao chép link
        if trace and trace.computation:
            c = trace.computation
            orig_q = urllib.parse.quote_plus(f"{st.session_state['origin_input']}, TP. Hồ Chí Minh")
            dest_q = urllib.parse.quote_plus(f"{st.session_state['dest_input']}, TP. Hồ Chí Minh")
            gmaps_url = f"https://www.google.com/maps/dir/?api=1&origin={orig_q}&destination={dest_q}&travelmode=two-wheeler"

            with st.container(border=True):
                head_l, head_r1, head_r2 = st.columns([1.8, 0.85, 0.75], vertical_alignment="center")
                with head_l:
                    st.markdown(
                        f"""
                        <div class="saas-section-title" style="margin:0;">
                            <span>Chỉ đường từng chặng</span>
                            <span class="chat-badge-pill">{sum(trace.final_response.execution_time_ms.values()):.1f} ms</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with head_r1:
                    st.link_button("Mở trong Google Maps", url=gmaps_url, icon=":material/open_in_new:", width="stretch")
                with head_r2:
                    if st.button("Sao chép link", key="btn_copy_gmaps_link", icon=":material/link:", width="stretch"):
                        st.toast(f"Đã tạo link lộ trình: {gmaps_url}", icon="🔗")
                        st.code(gmaps_url, language=None)

                steps = c.flood_aware_path.turn_by_turn_steps or [trace.final_response.natural_language_answer]
                timeline_items = []
                for idx, s_txt in enumerate(steps):
                    icon_str = _infer_turn_step_icon(s_txt, idx, len(steps))
                    timeline_items.append(
                        f'<div class="turn-step-item">'
                        f'<span class="turn-step-icon">{icon_str}</span>'
                        f'<div>{html.escape(s_txt)}</div>'
                        f"</div>"
                    )
                st.markdown(
                    f'<div class="turn-timeline">{"".join(timeline_items)}</div>',
                    unsafe_allow_html=True,
                )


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
        _render_page_map(
            orchestrator=orchestrator,
            rain_options=rain_options,
            vehicle_options=vehicle_options,
            current_rain_enum=current_rain_enum,
            current_vehicle_enum=current_vehicle_enum,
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