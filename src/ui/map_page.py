"""Tab 1 (`PAGE_MAP`): Form tìm đường tránh ngập, bản đồ 2D/3D/ORS/DEM3D và timeline từng chặng."""

import html
import urllib.parse
from typing import Any, Callable, Optional, Tuple

import streamlit as st

from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.address_autocomplete import get_autocomplete_service
from src.ui.charts import build_ors_elevation_chart
from src.ui.liquid_glass_theme import render_route_results_cards
from src.ui.maps import render_2d_route_map, render_3d_map, render_default_support_map
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.trip_plan_panel import render_trip_plan_form, render_trip_plan_results
from src.ui.session_actions import (
    handle_user_chat_submit,
    render_address_autocomplete_suggestions,
    run_route_search_from_form,
)
from src.ui.theme_mode import themed_plotly_chart
from src.ui.translate_service import tr, translate_bulk
from src.ui.vn_time import now_vn, tide_now

MAP_LAYERS = {
    "water": ("Vùng nước ngập", "Tô màu độ sâu nước dọc các đoạn đường"),
    "buildings": ("Nhà & công trình 3D", "Khối nhà cao tầng (chỉ ở bản đồ 3D)"),
    "routes": ("Tuyến đường gợi ý", "Tuyến an toàn và tuyến ngắn nhất"),
}

_DEMO_SCENARIOS = [
    ("☀️ Khô ráo", "none", SCENARIO_1_DRY_WEATHER),
    ("🌧️ Mưa lớn", "heavy", SCENARIO_2_HEAVY_RAIN),
    ("🌊 Mưa+Triều", "heavy", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE),
]


def infer_turn_step_icon(step_text: str, idx: int, total: int) -> str:
    """Chọn icon điều hướng trực quan cho từng bước trong Timeline lộ trình."""
    low = step_text.lower()
    if idx == 0:
        return "🚩"
    if idx == total - 1 or "đích" in low or "đến " in low:
        return "🏁"
    if "rẽ trái" in low or "quẹo trái" in low:
        return "↰"
    if "rẽ phải" in low or "quẹo phải" in low:
        return "↱"
    return "↑"


def render_map_layer_picker(map_mode: str) -> tuple:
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


def render_map_ai_fab(
    orchestrator: FloodPipelineOrchestrator,
    *,
    handle_chat_submit_fn: Callable[..., None] = handle_user_chat_submit,
) -> None:
    """Nút "Hỏi AI" nổi ở góc phải dưới bản đồ."""
    if st.session_state.pop("map_ai_clear", False):
        st.session_state["map_ai_draft"] = ""
    with st.container(key="map_ai_fab"):
        with st.popover(tr("Hỏi trợ lý"), icon=":material/chat_bubble:"):
            st.markdown(
                '<div class="fab-marker"></div>'
                '<div class="popover-title">Hỏi trợ lý</div>',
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
            ask_now = st.button(
                "Hỏi ngay",
                key="btn_map_ai_ask",
                type="primary",
                width="stretch",
                disabled=len(draft.strip()) < 2,
            )
            open_tab = st.button(
                "Mở trong Trợ lý AI",
                key="btn_map_ai_open",
                width="stretch",
                icon=":material/open_in_new:",
            )
            if open_tab:
                if len(draft.strip()) >= 2:
                    st.session_state["chat_pending_prompt"] = draft.strip()
                st.session_state["map_ai_clear"] = True
                st.session_state["page_pending"] = "PAGE_AI_REPORT"
                st.rerun()
            if ask_now:
                before = st.session_state.get("last_trace")
                st.session_state["chat_ui_surface"] = "map_fab"
                handle_chat_submit_fn(
                    user_text=draft,
                    orchestrator=orchestrator,
                    force_offline=False,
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
                        '<div class="fab-answer" tabindex="0" role="region" aria-label="Câu trả lời gần nhất">'
                        f'<div class="fab-answer-meta">Trả lời gần nhất · {last_answer.timestamp}</div>'
                        f"{text}</div>",
                        unsafe_allow_html=True,
                    )
                    fab_followups = (getattr(last_answer, "follow_up_prompts", None) or [])[:2]
                    if fab_followups:
                        st.caption("Gợi ý hỏi tiếp:")
                        for f_idx, f_prompt in enumerate(fab_followups):
                            if st.button(f"💡 {f_prompt}", key=f"btn_fab_followup_{f_idx}", width="stretch"):
                                st.session_state["chat_ui_surface"] = "map_fab"
                                handle_chat_submit_fn(
                                    user_text=f_prompt,
                                    orchestrator=orchestrator,
                                    force_offline=False,
                                )
                                st.rerun()


def _render_route_inputs() -> None:
    """Khối nhập Điểm xuất phát / Điểm đến kèm nút đổi chiều, xóa nhanh và Autocomplete."""
    # Trước đây khung mở/đóng bằng hai st.markdown riêng nên Streamlit vẽ một thanh rỗng phía trên.
    with st.container(key="route_inputs"):
        orig_col, orig_clr_col = st.columns([5.6, 1.0], vertical_alignment="bottom")
        with orig_col:
            origin_val = st.text_input(
                tr("Điểm xuất phát"),
                value=st.session_state["origin_input"],
                placeholder="Số nhà, tên đường hoặc địa điểm",
                key="ui_origin_field",
            )
            st.session_state["origin_input"] = origin_val
        with orig_clr_col:
            if st.button("✕", key="btn_clear_orig", help="Xóa điểm đi", width="stretch"):
                st.session_state["origin_input"] = ""
                st.session_state.pop("ui_origin_field", None)
                st.rerun()

        render_address_autocomplete_suggestions(
            current_val=st.session_state["origin_input"],
            state_key="origin_input",
            widget_key="ui_origin_field",
            prefix_id="orig",
        )

        dest_col, swap_col, dest_clr_col = st.columns([4.5, 1.05, 1.05], vertical_alignment="bottom")
        with dest_col:
            dest_val = st.text_input(
                tr("Điểm đến"),
                value=st.session_state["dest_input"],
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
                st.session_state.pop("ui_origin_field", None)
                st.session_state.pop("ui_dest_field", None)
                st.rerun()
        with dest_clr_col:
            if st.button("✕", key="btn_clear_dest", help="Xóa điểm đến", width="stretch"):
                st.session_state["dest_input"] = ""
                st.session_state.pop("ui_dest_field", None)
                st.rerun()

        render_address_autocomplete_suggestions(
            current_val=st.session_state["dest_input"],
            state_key="dest_input",
            widget_key="ui_dest_field",
            prefix_id="dest",
        )


def _render_presets_and_directory() -> Tuple[bool, Optional[float], Optional[str], Optional[VehicleType]]:
    """Expander Tuyến mẫu, kịch bản demo và danh bạ 2.256 đường."""
    preset_triggered = bool(st.session_state.pop("dir_route_refresh_pending", False))
    preset_tide_level: Optional[float] = None
    preset_dep_time: Optional[str] = None
    override_vehicle_enum: Optional[VehicleType] = None

    with st.expander(tr("Tuyến mẫu & danh bạ 2.256 đường"), icon=":material/bolt:", expanded=False):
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

        sc_cols = st.columns(3)
        for col, (label, rain_key, scenario) in zip(sc_cols, _DEMO_SCENARIOS):
            with col:
                if st.button(label, help=scenario.description, width="stretch"):
                    st.session_state["origin_input"] = scenario.origin
                    st.session_state["dest_input"] = scenario.destination
                    st.session_state["rain_select"] = rain_key
                    st.session_state["rain_preset_pending"] = rain_key
                    st.session_state["vehicle_select"] = "scooter"
                    override_vehicle_enum = scenario.vehicle_type
                    preset_tide_level = scenario.tide_hon_dau_m
                    preset_dep_time = scenario.departure_time
                    preset_triggered = True

        ac_svc = get_autocomplete_service()
        all_catalog_labels = [
            f"{name} ({sub})" for name, sub, _, _, _, _ in ac_svc._landmark_catalog
        ] + [
            f"{rd} — {dist}" for rd, dist, _, _, _, _ in ac_svc._street_catalog[:300]
        ]
        picked_entry = st.selectbox(
            "Tra cứu danh bạ đường:",
            options=all_catalog_labels,
            key="ui_directory_picker",
        )
        clean_picked = picked_entry.split(" (")[0].split(" — ")[0].strip()
        d_col1, d_col2 = st.columns(2)
        with d_col1:
            if st.button("🟢 Đặt Điểm đi", width="stretch", key="btn_dir_set_orig"):
                st.session_state["origin_input"] = clean_picked
                st.session_state.pop("ui_origin_field", None)
                if st.session_state.get("dest_input", "").strip():
                    st.session_state["dir_route_refresh_pending"] = True
                st.rerun()
        with d_col2:
            if st.button("🔴 Đặt Điểm đến", width="stretch", key="btn_dir_set_dest"):
                st.session_state["dest_input"] = clean_picked
                st.session_state.pop("ui_dest_field", None)
                if st.session_state.get("origin_input", "").strip():
                    st.session_state["dir_route_refresh_pending"] = True
                st.rerun()

    return preset_triggered, preset_tide_level, preset_dep_time, override_vehicle_enum


def _render_route_comparison_and_rain_caption(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    current_vehicle_enum: VehicleType,
    max_detour_val: int,
) -> None:
    """Hiển thị thẻ so sánh tuyến ngắn nhất vs an toàn, nguồn mưa và chọn tuyến tô sáng."""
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
    if trace is not None and active_computation is None and getattr(trace, "final_response", None):
        msg_txt = getattr(trace.final_response, "natural_language_answer", "")
        if msg_txt:
            st.warning(f"ℹ️ {msg_txt}")
    if trace is not None and getattr(trace, "rain_context", None):
        rain_info = trace.rain_context
        if rain_info.get("source") == "Open-Meteo":
            st.caption(
                f"🌧️ {rain_info['label']}: {rain_info['mm_per_hour']:.1f} mm/giờ "
                f"({rain_info['rain_level']}); hiệu lực {rain_info['valid_at']}; "
                f"truy xuất {rain_info['fetched_at']}; "
                f"tọa độ {rain_info['latitude']:.3f}, {rain_info['longitude']:.3f}. "
                f"Nguồn: {rain_info['source_url']}"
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


def _render_map_viewport(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    current_vehicle_enum: VehicleType,
    is_full: bool,
    handle_chat_submit_fn: Callable[..., None],
) -> None:
    """Khung điều khiển chế độ bản đồ 3D/2D/ORS/DEM3D, lớp hiển thị và nút Hỏi AI nổi."""
    with st.container(border=True, key="map_panel"):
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
            show_water, show_buildings, show_routes = render_map_layer_picker(map_mode)
        with ctrl_right:
            fs_label = "Thu gọn" if is_full else "Toàn màn hình"
            if st.button(
                fs_label,
                key="btn_toggle_map_fs",
                width="stretch",
                icon=":material/close_fullscreen:" if is_full else ":material/open_in_full:",
            ):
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
                st.markdown(
                    '<div class="chart-card-title">⛰️ Mặt cắt Địa hình & Độ sâu Ngập dọc Tuyến (Mốc Hòn Dấu)</div>',
                    unsafe_allow_html=True,
                )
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

        render_map_ai_fab(orchestrator, handle_chat_submit_fn=handle_chat_submit_fn)


def _render_turn_by_turn_timeline(trace: Any) -> None:
    """Timeline chỉ đường từng chặng và nút mở/sao chép liên kết Google Maps."""
    if not (trace and trace.computation):
        return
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
                    <span>{html.escape(tr("Chỉ đường từng chặng"))}</span>
                    <span class="chat-badge-pill">{sum(trace.final_response.execution_time_ms.values()):.1f} ms</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with head_r1:
            st.link_button(tr("Mở trong Google Maps"), url=gmaps_url, icon=":material/open_in_new:", width="stretch")
        with head_r2:
            if st.button(tr("Sao chép link"), key="btn_copy_gmaps_link", icon=":material/link:", width="stretch"):
                st.toast(f"Đã tạo link lộ trình: {gmaps_url}", icon="🔗")
                st.code(gmaps_url, language=None)

        steps = c.flood_aware_path.turn_by_turn_steps or [trace.final_response.natural_language_answer]
        active_lang = st.session_state.get("ui_lang", "vi")
        if active_lang != "vi" and steps:
            steps = translate_bulk(list(steps), dest_lang=active_lang)
        timeline_items = []
        for idx, s_txt in enumerate(steps):
            icon_str = infer_turn_step_icon(s_txt, idx, len(steps))
            timeline_items.append(
                f'<div class="turn-step-item">'
                f'<span class="turn-step-icon">{icon_str}</span>'
                f"<div>{html.escape(s_txt)}</div>"
                f"</div>"
            )
        st.markdown(
            f'<div class="turn-timeline">{"".join(timeline_items)}</div>',
            unsafe_allow_html=True,
        )


def render_page_map(
    orchestrator: FloodPipelineOrchestrator,
    rain_options: dict,
    vehicle_options: dict,
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
    *,
    handle_chat_submit_fn: Callable[..., None] = handle_user_chat_submit,
) -> None:
    """Render Tab 1: Cột trái tìm đường + bản đồ 2D/3D/ORS/DEM3D + timeline chặng."""
    del current_rain_enum  # Cập nhật theo lựa chọn widget bên dưới.
    trace = st.session_state.get("last_trace")
    is_full = st.session_state.get("map_fullscreen", False)

    col_sidebar, col_main = st.columns([0.85, 2.85] if is_full else [1.0, 2.35], gap="medium")

    with col_sidebar:
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="saas-section-title">
                    <span>{html.escape(tr("Tìm đường tránh ngập"))}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            _render_route_inputs()

            veh_keys = list(vehicle_options.keys())
            rain_keys = list(rain_options.keys())
            with st.container(key="route_selects"):
                sel_veh_col, sel_rain_col = st.columns(2, gap="small")
                with sel_veh_col:
                    selected_veh_key = st.selectbox(
                        tr("Phương tiện"),
                        options=veh_keys,
                        index=veh_keys.index(st.session_state["vehicle_select"]),
                        format_func=lambda k: tr(vehicle_options[k][0]),
                        key="ui_veh_segmented",
                        help="Số trong ngoặc là mực nước tối đa xe đi qua an toàn.",
                    )
                with sel_rain_col:
                    selected_rain_key = st.selectbox(
                        tr("Thời tiết"),
                        options=rain_keys,
                        index=rain_keys.index(st.session_state["rain_select"]),
                        format_func=lambda k: tr(rain_options[k][0]),
                        key="ui_rain_segmented",
                        help="“Tự động” lấy mưa hiện tại từ Open-Meteo. Xem chi tiết ở trang Dự báo thời tiết.",
                    )
            st.session_state["vehicle_select"] = selected_veh_key
            current_vehicle_enum = vehicle_options[selected_veh_key][1]
            st.session_state["rain_select"] = selected_rain_key

            max_detour_val = st.slider(
                tr("Chấp nhận đi vòng tối đa (%)"),
                min_value=10,
                max_value=100,
                value=int(st.session_state.get("max_detour_pct", 50)),
                step=5,
                help="Ngưỡng tâm lý chấp nhận đi vòng để tránh vùng ngập chết máy (mặc định ≤ 50%).",
                key="ui_max_detour_slider",
            )
            st.session_state["max_detour_pct"] = max_detour_val

            is_invalid_input = not (st.session_state["origin_input"].strip() and st.session_state["dest_input"].strip())
            cta_status_slot = st.empty()
            search_clicked = cta_status_slot.button(
                tr("Tìm đường an toàn"),
                icon=":material/alt_route:",
                type="primary",
                width="stretch",
                disabled=is_invalid_input,
                key="btn_main_route_cta",
            )

            preset_triggered, preset_tide_level, preset_dep_time, override_veh = _render_presets_and_directory()
            if override_veh is not None:
                current_vehicle_enum = override_veh

            if search_clicked or preset_triggered:
                if preset_triggered:
                    st.session_state.pop("ui_origin_field", None)
                    st.session_state.pop("ui_dest_field", None)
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
                    tide_row = tide_now(orchestrator.db_manager)
                    if tide_row is not None:
                        preset_tide_level = float(tide_row["muc_nuoc_hon_dau"])
                        preset_dep_time = now_vn().strftime("%Y-%m-%d %H:%M")
                run_route_search_from_form(
                    orchestrator=orchestrator,
                    origin_text=st.session_state["origin_input"],
                    dest_text=st.session_state["dest_input"],
                    rain_level=rain_options[st.session_state["rain_select"]][1],
                    vehicle_type=current_vehicle_enum,
                    force_offline=False,
                    tide_level=preset_tide_level,
                    departure_time=preset_dep_time,
                )
                st.rerun()

            render_trip_plan_form(
                orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
            )

            _render_route_comparison_and_rain_caption(orchestrator, trace, current_vehicle_enum, max_detour_val)

    with col_main:
        render_trip_plan_results(
            orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
        )
        _render_map_viewport(orchestrator, trace, current_vehicle_enum, is_full, handle_chat_submit_fn)
        _render_turn_by_turn_timeline(trace)
