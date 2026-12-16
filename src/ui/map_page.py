"""Tab 1 (`PAGE_MAP`): Form tìm đường tránh ngập, bản đồ 2D/3D/ORS/DEM3D và timeline từng chặng.

Đây là nơi DUY NHẤT vẽ tab Bản đồ; `app.py` chỉ gọi `render_page_map` (trước đây `app.py` có một bản riêng
dài ~530 dòng và hai bản lệch nhau dần). Các hàm con được tách ra để kiểm thử có thể thay thế từng phần.
"""

import html
import inspect
import re
import urllib.parse
from typing import Any, Callable, List, Optional, Tuple

import streamlit as st

from src.deterministic.coordinate_input import parse_coordinates
from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, RouteBranch, VehicleType
from src.ui.address_autocomplete import AddressSuggestion, get_autocomplete_service
from src.ui.address_searchbox import HAS_SEARCHBOX, render_address_searchbox, reset_searchbox
from src.ui.charts import build_ors_elevation_chart
from src.ui.copy_button import copy_button
from src.ui.embed import embed_hidden_script
from src.ui.flood_data_explainer import render_flood_data_explainer
from src.ui.flood_overview import load_flood_overview
from src.ui.liquid_glass_theme import render_route_results_cards
from src.ui.maps import render_2d_route_map, render_3d_map, render_default_support_map
from src.ui.i18n import current_lang, t
from src.ui.my_location import ERROR_MESSAGES, accuracy_note, location_from_payload, render_my_location_button
from src.ui.rain_sensitivity_panel import render_rain_sensitivity
from src.ui.safe_render import ROUTE_ERROR_KEY, ROUTE_ERROR_MESSAGE, record_ui_error, render_safely
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.router_text import accent_router_text
from src.ui.route_warnings import snap_gap_warnings
from src.ui.session_actions import QUICK_DEMO_RETURN_KEY, handle_user_chat_submit, run_route_search_from_form
from src.ui.theme_mode import is_dark_mode, themed_plotly_chart
from src.ui.trip_plan_panel import (
    PLAN_SHOW_FORM_KEY,
    close_trip_plan,
    has_trip_plan,
    render_trip_plan_form,
    render_trip_plan_results,
)
from src.ui.vn_time import now_vn, tide_now

MAP_LAYERS = {
    "water": ("Vùng nước ngập", "Tô màu độ sâu nước dọc các đoạn đường"),
    "buildings": ("Nhà & công trình 3D", "Khối nhà cao tầng (chỉ ở bản đồ 3D)"),
    "routes": ("Tuyến đường gợi ý", "Tuyến an toàn và tuyến ngắn nhất"),
}

# (nhãn nút, mức mưa, kịch bản)
_DEMO_SCENARIOS = [
    ("☀️ Khô ráo", "none", SCENARIO_1_DRY_WEATHER),
    ("🌧️ Mưa lớn", "heavy", SCENARIO_2_HEAVY_RAIN),
    ("🌊 Mưa+Triều", "heavy", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE),
]

ROUTE_FIELD_STATE = {
    "ui_origin_field": "origin_input",
    "ui_dest_field": "dest_input",
    "ui_veh_segmented": "vehicle_select",
    "ui_rain_segmented": "rain_select",
}
_DEMO_TIDE_KEY = "_active_demo_tide_level"
_DEMO_DEP_TIME_KEY = "_active_demo_dep_time"
_DEMO_RAIN_KEY = "_active_demo_rain_key"


# ----------------------------------------------------------------------------- đồng bộ ô nhập
def _sync_route_field(widget_key: str, state: Optional[Any] = None) -> None:
    """Hẹn cập nhật ô Điểm đi/Điểm đến ở lượt chạy sau (ô đã vẽ thì không gán trực tiếp được).

    Trước đây code xóa khóa của ô rồi st.rerun(); nhưng trình duyệt gửi lại giá trị cũ của ô nên
    ô vẫn trống/cũ dù đã bấm "Đặt Điểm đến" trong danh bạ. Giờ đặt cờ, rồi
    `_apply_route_field_sync` ghi giá trị mới vào ô TRƯỚC khi ô được vẽ.
    `state`: kho trạng thái cần ghi (mặc định `st.session_state`; `app.py` truyền kho của chính nó).
    """
    state = st.session_state if state is None else state
    pending: set[str] = set(state.get("_route_field_sync", ()))
    pending.add(widget_key)
    state["_route_field_sync"] = sorted(pending)


def _apply_route_field_sync(state: Optional[Any] = None) -> None:
    """Gọi trước khi vẽ hai ô nhập: chép origin_input/dest_input vào ô đang được hẹn cập nhật."""
    state = st.session_state if state is None else state
    for widget_key in state.pop("_route_field_sync", []) or []:
        state_key = ROUTE_FIELD_STATE.get(widget_key)
        if state_key:
            state[widget_key] = state.get(state_key, "")
            reset_searchbox(widget_key)  # ô gợi ý (nếu dùng) cũng hiện giá trị mới
    for widget_key, state_key in ROUTE_FIELD_STATE.items():
        if widget_key not in state:
            state[widget_key] = state.get(state_key, "")


def _run_route_search(**kwargs: Any) -> None:
    """Gọi hàm tìm đường, tự truyền st_module nếu hàm đó nhận (bản thay thế trong test thì không)."""
    if "st_module" in inspect.signature(run_route_search_from_form).parameters:
        kwargs.setdefault("st_module", st)
    run_route_search_from_form(**kwargs)


# ----------------------------------------------------------------------------- tiện ích nhỏ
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


_STEP_EMOJI = re.compile(r"^(\d+\.\s*)(?:[^\w\s.,:;()\-–→]\ufe0f?\s*)+")


def strip_step_emoji(step_text: str) -> str:
    """Bỏ emoji ngay sau số thứ tự ("1. 🏁 Chặng 1…" → "1. Chặng 1…").

    Timeline đã có cột biểu tượng riêng (`infer_turn_step_icon`), nên emoji trong chữ làm mỗi bước có hai biểu
    tượng chồng nhau (🚩 cạnh 🏁). Chỉ sửa phần hiển thị, chuỗi chỉ đường gốc giữ nguyên.
    """
    return _STEP_EMOJI.sub(lambda m: m.group(1), step_text, count=1)


def render_address_autocomplete_suggestions(
    current_val: str,
    state_key: str,
    widget_key: str,
    prefix_id: str,
) -> None:
    """Gợi ý địa chỉ kiểu Google Maps ngay dưới ô nhập (VD: '15 trần xuân' -> '15 Đường Trần Xuân Soạn, Quận 7').

    Khi có ô gợi ý (searchbox) thì gợi ý đã hiện ngay trong ô, không vẽ thêm.
    """
    if HAS_SEARCHBOX:
        return
    query_txt = (current_val or "").strip()
    if len(query_txt) < 2:
        return
    suggestions: List[AddressSuggestion] = get_autocomplete_service().suggest(query_txt, limit=4)
    if not suggestions or any(query_txt.lower() == s.display_text.lower() for s in suggestions):
        return
    st.markdown(
        '<div class="ac-header-caption">Gợi ý địa chỉ:</div>',
        unsafe_allow_html=True,
    )
    for idx, sug in enumerate(suggestions[:3]):
        if st.button(
            f"{sug.category_icon} {sug.display_text}",
            key=f"ac_btn_{prefix_id}_{idx}_{sug.display_text}",
            help=f"{sug.primary_label} — {sug.secondary_label} (GPS: {sug.lat:.5f}, {sug.lon:.5f})",
            width="stretch",
        ):
            st.session_state[state_key] = sug.display_text
            _sync_route_field(widget_key)
            st.rerun()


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
        if map_mode == "DEM3D":
            st.caption("Địa hình 3D dùng lớp Vùng nước ngập và Tuyến đường.")
        elif map_mode == "ORS":
            st.caption("Mặt cắt cao độ dùng lớp Vùng nước ngập và Tuyến đường.")
        elif map_mode == "2D":
            st.caption("Bản đồ 2D dùng lớp Vùng nước ngập và Tuyến đường.")
    return tuple(bool(v) for v in states)


def render_map_ai_fab(
    orchestrator: FloodPipelineOrchestrator,
    *,
    handle_chat_submit_fn: Callable[..., None] = handle_user_chat_submit,
) -> None:
    """Nút "Hỏi AI" nổi ở góc phải dưới bản đồ.

    Khung mở ra là một cột dọc hẹp (~344px, CSS `.fab-marker` trong assets/ui_v2.css) để không che bản đồ:
    câu hỏi/câu trả lời gần nhất ở trên, ô soạn ở dưới, hai nút xếp dọc.
    - "Hỏi ngay": trả lời ngay trong khung nhỏ (cùng bộ xử lý với tab Trợ lý AI, cùng lịch sử chat).
    - "Mở trong Trợ lý AI": chuyển sang tab Trợ lý AI và gửi câu đang soạn ở đó.
    """
    if st.session_state.pop("map_ai_clear", False):
        st.session_state["map_ai_draft"] = ""
    force_offline = bool(st.session_state.get("force_offline_mode", False))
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
            open_tab = st.button("Mở trong tab Trợ lý", key="btn_map_ai_open", width="stretch",
                                 icon=":material/open_in_new:")
            if open_tab:
                if len(draft.strip()) >= 2:
                    st.session_state["chat_pending_prompt"] = draft.strip()
                st.session_state["map_ai_clear"] = True
                st.session_state["page_pending"] = "PAGE_AI_REPORT"
                st.rerun()
            if ask_now:
                before = st.session_state.get("last_trace")
                st.session_state["chat_ui_surface"] = "map_fab"
                handle_chat_submit_fn(user_text=draft, orchestrator=orchestrator, force_offline=force_offline)
                st.session_state["map_ai_clear"] = True
                if st.session_state.get("last_trace") is not before:
                    st.rerun()  # có tuyến mới → vẽ lại bản đồ; câu trả lời vẫn nằm trong khung này

            messages = st.session_state.get("chat_messages", [])
            last_answer = next((m for m in reversed(messages) if m.role == "assistant"), None)
            last_question = next((m for m in reversed(messages) if m.role == "user"), None)
            if last_answer is None:
                return
            with answer_slot:
                if last_question is not None:
                    st.markdown(
                        f'<div class="fab-question">{html.escape(last_question.content)}</div>',
                        unsafe_allow_html=True,
                    )
                text = html.escape(accent_router_text(last_answer.content)).replace("\n", "<br>").replace("**", "")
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
                                user_text=f_prompt, orchestrator=orchestrator, force_offline=force_offline
                            )
                            st.rerun()


# Điện thoại: cột tìm đường xếp trên bản đồ nên sau khi tìm đường phải cuộn ~1.500px mới thấy bản đồ.
# Sau mỗi lần tính tuyến, màn hình hẹp (< 768px) tự cuộn tới khung bản đồ; máy tính không cuộn.
SCROLL_TO_MAP_FLAG = "scroll_to_map_pending"
_SCROLL_TO_MAP_JS = """
<script>
(function () {
  const w = window.parent;
  if (!w || w.innerWidth >= 768) return;
  const reduce = w.matchMedia && w.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let tries = 0;
  const go = () => {
    const el = w.document.querySelector('.st-key-map_panel');
    if (el) {
      // Đầu trang (.fa-header) được ghim ở đỉnh màn hình: chừa đúng chiều cao của nó để không che nút bản đồ.
      const head = w.document.querySelector('.fa-header');
      const offset = head ? Math.max(0, Math.round(head.getBoundingClientRect().bottom)) + 8 : 8;
      el.style.scrollMarginTop = offset + 'px';
      el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
    }
    else if (tries++ < 30) setTimeout(go, 100);
  };
  setTimeout(go, 200);
})();
</script>
"""


# ----------------------------------------------------------------------------- cột trái: các khối của form
def _render_my_location() -> None:
    """Nút "Dùng vị trí của tôi": điền GPS vào Điểm xuất phát; đã có Điểm đến thì tự tính lại tuyến."""
    payload = render_my_location_button()
    if payload is None:
        return
    label, error = location_from_payload(payload)
    if error is not None:
        st.warning(t(ERROR_MESSAGES[error], current_lang()), icon=":material/location_off:")
        return
    st.session_state["origin_input"] = label
    _sync_route_field("ui_origin_field")
    st.session_state["ui_directory_notice"] = (
        t("Đã đặt Điểm xuất phát theo vị trí của bạn", current_lang()) + accuracy_note(payload)
    )
    if st.session_state.get("dest_input", "").strip():
        st.session_state["dir_route_refresh_pending"] = True  # đủ hai điểm: tính lại tuyến
    st.rerun()


def _render_route_inputs() -> None:
    """Khối nhập Điểm xuất phát / Điểm đến kèm nút đổi chiều, xóa nhanh và gợi ý địa chỉ."""
    # Khung có key (CSS .st-key-route_inputs vẽ đường nối dọc). Trước đây khung mở/đóng bằng hai st.markdown
    # riêng nên Streamlit vẽ một thanh rỗng phía trên.
    _apply_route_field_sync()
    with st.container(key="route_inputs"):
        align = "top" if HAS_SEARCHBOX else "bottom"
        if HAS_SEARCHBOX:
            st.markdown('<div class="route-field-label">Điểm xuất phát</div>', unsafe_allow_html=True)
        orig_col, orig_clr_col = st.columns([5.6, 1.0], vertical_alignment=align)
        with orig_col:
            if HAS_SEARCHBOX:
                origin_val = render_address_searchbox(
                    "Điểm xuất phát", "Số nhà, tên đường hoặc địa điểm", "ui_origin_field",
                    st.session_state.get("origin_input", ""), "origin_input", dark=is_dark_mode(),
                )
            else:
                origin_val = st.text_input(
                    "Điểm xuất phát", placeholder="Số nhà, tên đường hoặc địa điểm", key="ui_origin_field",
                )
            st.session_state["origin_input"] = origin_val
        with orig_clr_col:
            if st.button("✕", key="btn_clear_orig", help="Xóa điểm đi", width="stretch"):
                st.session_state["origin_input"] = ""
                _sync_route_field("ui_origin_field")
                st.rerun()

        _render_my_location()

        render_address_autocomplete_suggestions(
            st.session_state["origin_input"], "origin_input", "ui_origin_field", "orig"
        )

        if HAS_SEARCHBOX:
            st.markdown('<div class="route-field-label">Điểm đến</div>', unsafe_allow_html=True)
        dest_col, swap_col, dest_clr_col = st.columns([4.5, 1.05, 1.05], vertical_alignment=align)
        with dest_col:
            if HAS_SEARCHBOX:
                dest_val = render_address_searchbox(
                    "Điểm đến", "VD: ĐH Tôn Đức Thắng", "ui_dest_field",
                    st.session_state.get("dest_input", ""), "dest_input", dark=is_dark_mode(),
                )
            else:
                dest_val = st.text_input("Điểm đến", placeholder="VD: ĐH Tôn Đức Thắng", key="ui_dest_field")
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

        render_address_autocomplete_suggestions(st.session_state["dest_input"], "dest_input", "ui_dest_field", "dest")


def _on_directory_picker_change() -> None:
    """Tự điền Điểm đến (hoặc Điểm đi) và hẹn tính lại tuyến ngay khi đổi mục trong danh bạ."""
    picked_entry = str(st.session_state.get("ui_directory_picker") or "").strip()
    if not picked_entry:
        return
    clean_picked = picked_entry.split(" (")[0].split(" — ")[0].strip()
    if not clean_picked:
        return

    target_mode = st.session_state.get("ui_directory_target", "dest")
    if not st.session_state.get("origin_input", "").strip() and not st.session_state.get("dest_input", "").strip():
        target_mode = "orig"

    if target_mode == "orig":
        state_key, widget_key, other_key, notice_lbl = "origin_input", "ui_origin_field", "dest_input", "Điểm đi"
    else:
        state_key, widget_key, other_key, notice_lbl = "dest_input", "ui_dest_field", "origin_input", "Điểm đến"

    st.session_state["_dir_auto_assigned"] = (
        state_key, widget_key, st.session_state.get(state_key, ""), clean_picked,
    )
    st.session_state[state_key] = clean_picked
    _sync_route_field(widget_key)
    st.session_state["ui_directory_just_used"] = True
    st.session_state["ui_directory_notice"] = f"Đã tự điền {notice_lbl}: {clean_picked}"
    if st.session_state.get(other_key, "").strip():
        st.session_state["dir_route_refresh_pending"] = True


def _clear_demo_tide(state: Optional[Any] = None) -> None:
    """Xóa mực triều kịch bản mẫu khỏi session_state để quay về triều thực tế."""
    state = st.session_state if state is None else state
    for k in (_DEMO_TIDE_KEY, _DEMO_DEP_TIME_KEY, _DEMO_RAIN_KEY):
        if k in state:
            del state[k]


def _resolve_active_tide(
    preset_tide_level: Optional[float],
    preset_dep_time: Optional[str],
    state: Any,
    db_manager: Any,
) -> Tuple[Optional[float], Optional[str]]:
    """Giữ triều kịch bản mẫu đang bật khi đổi xe; nếu không có thì đọc triều thực tế."""
    if preset_tide_level is not None or preset_dep_time:
        return preset_tide_level, preset_dep_time
    if state.get(_DEMO_TIDE_KEY) is not None:
        return float(state[_DEMO_TIDE_KEY]), state.get(_DEMO_DEP_TIME_KEY)
    tide_row = tide_now(db_manager)
    if tide_row is not None:
        return float(tide_row["muc_nuoc_hon_dau"]), now_vn().strftime("%Y-%m-%d %H:%M")
    return None, None


def _apply_demo_scenario(
    rain_key: str, scenario: Any, *, keep_existing_route: bool = False
) -> Tuple[Optional[float], Optional[str], Optional[VehicleType]]:
    """Điền form theo kịch bản mẫu; giữ tuyến/xe hiện tại nếu đang chọn sẵn và lưu triều cường giả lập."""
    has_route = bool(
        str(st.session_state.get("origin_input", "")).strip()
        and str(st.session_state.get("dest_input", "")).strip()
    )
    ret_vehicle: Optional[VehicleType] = None
    if not (keep_existing_route and has_route):
        st.session_state["origin_input"] = scenario.origin
        st.session_state["dest_input"] = scenario.destination
        st.session_state["vehicle_select"] = "scooter"
        _sync_route_field("ui_veh_segmented")
        ret_vehicle = scenario.vehicle_type

    st.session_state["rain_select"] = rain_key
    st.session_state["rain_preset_pending"] = rain_key
    _sync_route_field("ui_rain_segmented")

    tide_val = getattr(scenario, "tide_hon_dau_m", None)
    if tide_val is not None and float(tide_val) > 1.35:
        st.session_state[_DEMO_TIDE_KEY] = float(tide_val)
        st.session_state[_DEMO_DEP_TIME_KEY] = scenario.departure_time
        st.session_state[_DEMO_RAIN_KEY] = rain_key
    else:
        _clear_demo_tide(st.session_state)
    return scenario.tide_hon_dau_m, scenario.departure_time, ret_vehicle


def _render_presets_and_directory() -> Tuple[bool, Optional[float], Optional[str], Optional[VehicleType]]:
    """Mục thu gọn "Tuyến mẫu & danh bạ": tuyến mẫu, kịch bản demo và danh bạ đường.

    Trả về (cần tìm đường, mực triều kịch bản, giờ đi kịch bản, loại xe kịch bản).
    Đặt điểm từ danh bạ mà điểm còn lại đã có thì tự tính lại tuyến ở lượt sau.
    """
    preset_triggered = bool(st.session_state.pop("dir_route_refresh_pending", False))
    preset_tide_level: Optional[float] = None
    preset_dep_time: Optional[str] = None
    override_vehicle: Optional[VehicleType] = None

    ac_svc = get_autocomplete_service()
    dir_just_used = bool(st.session_state.pop("ui_directory_just_used", False))
    dir_notice = st.session_state.pop("ui_directory_notice", None)
    if dir_notice:
        st.toast(dir_notice, icon=":material/check_circle:")
    with st.expander(
        f"Tuyến mẫu & danh bạ {ac_svc.street_count_label()} đường", icon=":material/bolt:", expanded=dir_just_used,
    ):
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            if st.button("Lotte Q7 ➔ ĐH TĐT", width="stretch", key="btn_preset_lotte"):
                st.session_state["origin_input"] = "Lotte Mart Quận 7"
                st.session_state["dest_input"] = "ĐH Tôn Đức Thắng"
                preset_triggered = True
        with p_col2:
            if st.button("Cầu Kênh Tẻ ➔ RMIT", width="stretch", key="btn_preset_kenhte"):
                st.session_state["origin_input"] = "Cầu Kênh Tẻ"
                st.session_state["dest_input"] = "ĐH RMIT"
                preset_triggered = True

        for idx, (col, (label, rain_key, scenario)) in enumerate(zip(st.columns(3), _DEMO_SCENARIOS)):
            with col:
                if st.button(label, help=scenario.description, width="stretch", key=f"btn_preset_scenario_{idx}"):
                    preset_tide_level, preset_dep_time, override_vehicle = _apply_demo_scenario(
                        rain_key, scenario, keep_existing_route=True
                    )
                    preset_triggered = True

        picked_entry = st.selectbox(
            "Tra cứu danh bạ đường:",
            options=ac_svc.directory_labels(),
            key="ui_directory_picker",
            on_change=_on_directory_picker_change,
            help="Chọn xong sẽ tự điền & tính lại tuyến ngay (hoặc bấm nút dưới để đổi sang Điểm đi / Điểm đến).",
        )
        clean_picked = picked_entry.split(" (")[0].split(" — ")[0].strip()
        d_col1, d_col2 = st.columns(2)
        for col, (btn_label, btn_key, state_key, widget_key, other_key, notice) in zip(
            (d_col1, d_col2),
            (
                ("🟢 Đặt Điểm đi", "btn_dir_set_orig", "origin_input", "ui_origin_field", "dest_input",
                 "Đã đặt Điểm đi"),
                ("🔴 Đặt Điểm đến", "btn_dir_set_dest", "dest_input", "ui_dest_field", "origin_input",
                 "Đã đặt Điểm đến"),
            ),
        ):
            with col:
                if st.button(btn_label, width="stretch", key=btn_key):
                    auto_info = st.session_state.pop("_dir_auto_assigned", None)
                    if auto_info and auto_info[3] == clean_picked and auto_info[0] != state_key:
                        st.session_state[auto_info[0]] = auto_info[2]
                        _sync_route_field(auto_info[1])
                    st.session_state[state_key] = clean_picked
                    _sync_route_field(widget_key)
                    st.session_state["ui_directory_just_used"] = True
                    st.session_state["ui_directory_notice"] = f"{notice}: {clean_picked}"
                    if st.session_state.get(other_key, "").strip():
                        st.session_state["dir_route_refresh_pending"] = True  # đủ hai điểm: tính lại tuyến
                    st.rerun()

    return preset_triggered, preset_tide_level, preset_dep_time, override_vehicle


def _rain_caption(rain_info: dict) -> None:
    """Một dòng nguồn mưa: giờ:phút thay cho chuỗi ISO; tọa độ và đường dẫn nguồn để trong dấu (?)."""
    if rain_info.get("source") != "Open-Meteo":
        st.caption("🌧️ " + rain_info.get("label", "Mức mưa mặc định của mô hình"))
        return

    def _hhmm(stamp: object) -> str:
        text = str(stamp or "")
        return text[11:16] if len(text) >= 16 and text[10] in "T " else text

    st.caption(
        f"🌧️ {rain_info['label']}: {rain_info['mm_per_hour']:.1f} mm/giờ · "
        f"hiệu lực {_hhmm(rain_info.get('valid_at'))} · lấy lúc {_hhmm(rain_info.get('fetched_at'))}",
        help=f"Tọa độ {rain_info['latitude']:.3f}, {rain_info['longitude']:.3f} · {rain_info['source_url']}",
    )


def _render_route_comparison_and_rain_caption(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    current_vehicle_enum: VehicleType,
    max_detour_val: int,
) -> None:
    """Thẻ so sánh tuyến ngắn nhất vs an toàn, cảnh báo, giải thích số liệu, nguồn mưa và chọn tuyến tô sáng."""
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
            branch = getattr(getattr(trace, "decision", None), "branch", None)
            if branch == RouteBranch.REFUSE:
                st.error(f"🚫 {msg_txt}")
            else:
                st.warning(f"ℹ️ {msg_txt}")
    if trace is not None and getattr(trace, "rain_context", None):
        _rain_caption(trace.rain_context)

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


def _fmt_len(meters: float) -> str:
    """850 m / 1,25 km (dấu phẩy thập phân kiểu Việt Nam)."""
    if meters < 1000:
        return f"{meters:.0f} m"
    return f"{meters / 1000:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " km"


_SUMMARY_WORDS = {
    "vi": {"water": "nước", "same": "Tuyến ngắn nhất cũng là tuyến ít ngập nhất:", "reduce": "rủi ro giảm",
           "safe": "Tuyến ít ngập:", "detour": "đi vòng", "short": "Tuyến ngắn nhất:", "limit": "xe chịu được"},
    "en": {"water": "water", "same": "The shortest route is also the least flooded:", "reduce": "risk down",
           "safe": "Least-flooded route:", "detour": "detour", "short": "Shortest route:", "limit": "vehicle limit"},
}


def route_summary_html(trace: Any, orchestrator: Any, vehicle: VehicleType) -> str:
    """Một dòng kết quả đặt ngay trên bản đồ, để màn hình 1366×768 thấy kết quả mà không phải cuộn cột trái."""
    c = getattr(trace, "computation", None)
    if c is None:
        return ""
    intent = getattr(trace, "intent", None)
    rain, tide = getattr(intent, "rain_level", None), getattr(intent, "tide_level", None)
    pathfinder = getattr(orchestrator, "pathfinder", None)
    try:
        short_cm = path_max_water_depth_cm(pathfinder, c.shortest_path, rain, tide)
        safe_cm = path_max_water_depth_cm(pathfinder, c.flood_aware_path, rain, tide)
    except Exception:
        short_cm = safe_cm = None
    limit_cm = vehicle.safe_clearance_m * 100.0
    # Câu có số xen giữa chữ nên bộ dịch tự động không khớp được: viết sẵn cả hai ngôn ngữ ở đây.
    w = _SUMMARY_WORDS["en" if current_lang() == "en" else "vi"]

    def water(cm: Optional[float]) -> str:
        if cm is None:
            return ""
        cls = "over" if cm > limit_cm else "ok"
        return f' · <span class="rs-water {cls}">{w["water"]} ~{cm:.0f} cm</span>'

    short_len, safe_len = c.shortest_path.total_length_m, c.flood_aware_path.total_length_m
    if abs(safe_len - short_len) < 1.0:
        body = f'<b>{w["same"]}</b> {_fmt_len(short_len)}{water(short_cm)}'
    else:
        detour = max(0.0, safe_len - short_len)
        reduce_pct = getattr(c, "risk_reduction_percent", None)
        reduce_txt = f' · {w["reduce"]} {reduce_pct:.0f}%' if reduce_pct else ""
        body = (
            f'<span class="rs-safe"><b>{w["safe"]}</b> {_fmt_len(safe_len)} ({w["detour"]} +{_fmt_len(detour)})'
            f"{water(safe_cm)}{reduce_txt}</span>"
            f'<span class="rs-short"><b>{w["short"]}</b> {_fmt_len(short_len)}{water(short_cm)}</span>'
        )
    return (f'<div class="route-summary-strip" role="status">{body}'
            f'<span class="rs-limit">{w["limit"]} ~{limit_cm:.0f} cm</span></div>')


# ----------------------------------------------------------------------------- cột phải: bản đồ + chỉ đường
def _render_map_viewport(
    orchestrator: FloodPipelineOrchestrator,
    trace: Any,
    current_vehicle_enum: VehicleType,
    is_full: bool,
    handle_chat_submit_fn: Callable[..., None],
) -> None:
    """Khung điều khiển chế độ bản đồ 3D/2D/ORS/DEM3D, lớp hiển thị và nút Hỏi AI nổi."""
    has_route = bool(trace and getattr(trace, "computation", None))
    with st.container(border=True, key="map_panel"):
        if has_route:
            summary = route_summary_html(trace, orchestrator, current_vehicle_enum)
            if summary:
                st.markdown(summary, unsafe_allow_html=True)
        ctrl_left, ctrl_mid, ctrl_right = st.columns([1.35, 1.0, 0.75], vertical_alignment="bottom")
        if not has_route:
            # Chưa có tuyến: bản đồ luôn là bản đồ tình hình ngập 2D. Trước đây vẫn hiện ô "Bản đồ 3D đô thị" và
            # "Lớp hiển thị", người xem tưởng đang xem 3D và bấm đổi chế độ mà không có tác dụng.
            with ctrl_left:
                st.markdown(
                    '<div class="map-empty-title"><b>Bản đồ tình hình ngập</b></div>', unsafe_allow_html=True,
                )
            with ctrl_mid:
                st.caption("Tìm đường để xem 3D, mặt cắt và địa hình dọc tuyến.")
        else:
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
            if st.button(
                "Thu gọn" if is_full else "Toàn màn hình",
                key="btn_toggle_map_fs",
                width="stretch",
                icon=":material/close_fullscreen:" if is_full else ":material/open_in_full:",
            ):
                st.session_state["map_fullscreen"] = not is_full
                st.rerun()

        # 520: ở 1366×768 cả dải kết quả lẫn chú thích độ sâu dưới bản đồ đều nằm trong màn hình đầu tiên
        target_map_h = 740 if is_full else 520
        if trace and trace.computation:
            c = trace.computation
            orig_coords = trace.decision.resolved_origin_coords
            dest_coords = trace.decision.resolved_dest_coords
            orig_name = trace.intent.origin or st.session_state["origin_input"] or "Điểm đi"
            dest_name = trace.intent.destination or st.session_state["dest_input"] or "Điểm đến"
            hl_mode = st.session_state.get("selected_route_highlight", "both")
            rain_for_map = getattr(trace.intent, "rain_level", None)
            tide_for_map = getattr(trace.intent, "tide_level", None)

            if map_mode == "3D":
                render_3d_map(
                    computation=c, orig_coords=orig_coords, dest_coords=dest_coords,
                    origin_name=orig_name, dest_name=dest_name,
                    show_water=show_water, show_buildings=show_buildings, show_routes=show_routes,
                    selected_route=hl_mode, terrain_mode=False, map_height=target_map_h,
                    rain_level=rain_for_map, tide_level=tide_for_map, vehicle_type=current_vehicle_enum,
                )
            elif map_mode == "2D":
                flood_obs = None
                if show_water and getattr(orchestrator, "db_manager", None) is not None:
                    try:
                        flood_obs = orchestrator.db_manager.get_flood_observations(limit=80)
                    except Exception:
                        flood_obs = None
                render_2d_route_map(
                    computation=c, orig_coords=orig_coords, dest_coords=dest_coords,
                    origin_name=orig_name, dest_name=dest_name,
                    show_routes=show_routes, selected_route=hl_mode, map_height=target_map_h,
                    show_water=show_water, rain_level=rain_for_map, tide_level=tide_for_map,
                    vehicle_type=current_vehicle_enum, flood_observations=flood_obs,
                )
            elif map_mode == "ORS":
                st.markdown(
                    '<div class="chart-card-title">⛰️ Mặt cắt Địa hình & Độ sâu Ngập dọc Tuyến (Mốc Hòn Dấu)</div>',
                    unsafe_allow_html=True,
                )
                ors_height = max(350, target_map_h - 80) if is_full else 350
                themed_plotly_chart(
                    build_ors_elevation_chart(
                        c,
                        vehicle_type=current_vehicle_enum,
                        rain_level=rain_for_map,
                        tide_level=tide_for_map,
                        show_water=show_water,
                        show_routes=show_routes,
                        selected_route=hl_mode,
                        height=ors_height,
                    ),
                    alt="Biểu đồ mặt cắt: cao độ mặt đường và độ sâu ngập ước tính dọc tuyến đã chọn.",
                    width="stretch",
                    config={"displayModeBar": False},
                )
            else:
                render_3d_map(
                    computation=c, orig_coords=orig_coords, dest_coords=dest_coords,
                    origin_name=orig_name, dest_name=dest_name,
                    show_water=show_water, show_routes=show_routes, selected_route=hl_mode,
                    terrain_mode=True, map_height=target_map_h,
                    rain_level=rain_for_map, tide_level=tide_for_map, vehicle_type=current_vehicle_enum,
                )
        else:
            if trace is not None and getattr(getattr(trace, "decision", None), "branch", None) == RouteBranch.REFUSE:
                refusal_msg = (
                    getattr(getattr(trace, "final_response", None), "natural_language_answer", "")
                    or getattr(getattr(trace, "decision", None), "refusal_reason", "")
                    or "Địa điểm nằm ngoài khu vực hỗ trợ (Quận 7, Quận 8, Huyện Nhà Bè)."
                )
                st.error(
                    f"🚫 **Không hỗ trợ tìm đường:** {refusal_msg}",
                    icon=":material/block:",
                )
            render_default_support_map(
                map_height=target_map_h,
                overview=load_flood_overview(
                    orchestrator,
                    clearance_cm=current_vehicle_enum.safe_clearance_m * 100.0,
                ),
                vehicle_type=current_vehicle_enum,
            )

        render_map_ai_fab(orchestrator, handle_chat_submit_fn=handle_chat_submit_fn)


def _gmaps_place(text: str) -> str:
    """Tham số điểm cho Google Maps: tọa độ GPS thì gửi "lat,lon", tên địa điểm thì kèm ", TP. Hồ Chí Minh"."""
    coords = parse_coordinates(text)
    if coords is not None:
        return f"{coords[0]:.5f},{coords[1]:.5f}"
    return f"{text}, TP. Hồ Chí Minh"


def google_maps_dir_url(origin: str, dest: str) -> str:
    """Liên kết chỉ đường Google Maps (xe hai bánh) cho cặp điểm đang xem."""
    orig_q = urllib.parse.quote_plus(_gmaps_place(origin))
    dest_q = urllib.parse.quote_plus(_gmaps_place(dest))
    return f"https://www.google.com/maps/dir/?api=1&origin={orig_q}&destination={dest_q}&travelmode=two-wheeler"


def _render_turn_by_turn_timeline(trace: Any) -> None:
    """Timeline chỉ đường từng chặng và nút mở/sao chép liên kết Google Maps."""
    if not (trace and trace.computation):
        return
    c = trace.computation
    gmaps_url = google_maps_dir_url(st.session_state["origin_input"], st.session_state["dest_input"])

    with st.container(border=True):
        head_l, head_r1, head_r2 = st.columns([1.8, 0.85, 0.75], vertical_alignment="center")
        with head_l:
            st.markdown(
                """
                <div class="saas-section-title" style="margin:0;">
                    <span>Chỉ đường từng chặng</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with head_r1:
            st.link_button("Mở trong Google Maps", url=gmaps_url, icon=":material/open_in_new:", width="stretch")
        with head_r2:
            copy_button(gmaps_url, "Sao chép link", key="btn_copy_gmaps_link")

        steps = [accent_router_text(s) for s in (c.flood_aware_path.turn_by_turn_steps or [])]
        if not steps:
            # Tuyến chỉ để tham khảo (có đoạn vượt ngưỡng xe): router không sinh chỉ dẫn. Trước đây cả đoạn trả lời
            # dài bị dồn vào "chặng 1" kèm icon lá cờ, trông như lỗi.
            warnings = [accent_router_text(w) for w in (getattr(trace.decision, "warning_messages", None) or [])]
            notes = "".join(f"<li>{html.escape(w)}</li>" for w in warnings)
            st.markdown(
                '<div class="turn-no-steps" role="note">'
                "<b>Chưa có chỉ dẫn từng chặng.</b> Tuyến ít ngập nhất vẫn có đoạn nước có thể sâu hơn mức xe "
                "chịu được, nên chỉ để tham khảo. So sánh hai tuyến ở cột bên trái."
                + (f"<ul>{notes}</ul>" if notes else "")
                + "</div>",
                unsafe_allow_html=True,
            )
            return
        timeline_items = [
            f'<div class="turn-step-item"><span class="turn-step-icon">{infer_turn_step_icon(s, i, len(steps))}</span>'
            f"<div>{html.escape(strip_step_emoji(s))}</div></div>"
            for i, s in enumerate(steps)
        ]
        st.markdown(f'<div class="turn-timeline">{"".join(timeline_items)}</div>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------- bố cục trang
def _layout_columns(is_full: bool) -> Tuple[Any, Any, Any]:
    """Chọn bố cục: (khung form bên trái, cột bản đồ, khung kết quả kế hoạch hoặc None).

    Đang có kế hoạch theo dự báo: thu gọn bảng tìm đường và đặt kết quả kế hoạch CẠNH bản đồ, để người dùng
    so sánh các mốc giờ mà không phải cuộn lên xuống giữa bảng và bản đồ. Bảng tìm đường vẫn được vẽ (ẩn bằng
    CSS) để giữ nguyên giá trị các ô; bấm "Sửa điểm đi, điểm đến" thì hiện lại.
    """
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
            form_box = st.container(key="plan_form_box")
            plan_box = st.container(key="plan_results_box")
        if not show_form:
            st.markdown("<style>.st-key-plan_form_box{display:none !important;}</style>", unsafe_allow_html=True)
        return form_box, col_main, plan_box
    col_sidebar, col_main = st.columns([0.85, 2.85] if is_full else [1.0, 2.35], gap="medium")
    return col_sidebar, col_main, None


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
    del current_rain_enum  # mức mưa lấy theo ô "Thời tiết" bên dưới
    trace = st.session_state.get("last_trace")
    is_full = st.session_state.get("map_fullscreen", False)
    col_sidebar, col_main, plan_slot = _layout_columns(is_full)

    with col_sidebar:
        with st.container(border=True):
            st.markdown(
                '<div class="saas-section-title"><span>Tìm đường tránh ngập</span></div>', unsafe_allow_html=True
            )
            _render_route_inputs()

            # Phương tiện + Thời tiết dạng danh sách sổ xuống
            veh_keys = list(vehicle_options.keys())
            rain_keys = list(rain_options.keys())
            with st.container(key="route_selects"):
                sel_veh_col, sel_rain_col = st.columns(2, gap="small")
                with sel_veh_col:
                    selected_veh_key = st.selectbox(
                        "Phương tiện", options=veh_keys, format_func=lambda k: vehicle_options[k][0],
                        key="ui_veh_segmented", help="Số trong ngoặc là mực nước tối đa xe đi qua an toàn.",
                    )
                with sel_rain_col:
                    selected_rain_key = st.selectbox(
                        "Thời tiết", options=rain_keys, format_func=lambda k: rain_options[k][0],
                        key="ui_rain_segmented",
                        help="“Tự động” lấy mưa hiện tại từ Open-Meteo. Xem chi tiết ở trang Dự báo thời tiết.",
                    )
            st.session_state["vehicle_select"] = selected_veh_key
            current_vehicle_enum = vehicle_options[selected_veh_key][1]
            st.session_state["rain_select"] = selected_rain_key
            if (
                st.session_state.get(_DEMO_TIDE_KEY) is not None
                and selected_rain_key != st.session_state.get(_DEMO_RAIN_KEY)
            ):
                _clear_demo_tide(st.session_state)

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

            # Nút chính "Tìm đường an toàn"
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
            quick_demo = False
            if is_invalid_input:
                st.caption("Nhập đủ Điểm xuất phát và Điểm đến để bật nút tìm đường.")
                if trace is None:
                    # Người mới vào (chưa tìm tuyến nào): một nút thử ngay. Dùng kịch bản mưa lớn + triều cường
                    # (ghi rõ trên nút) vì ngày khô hai tuyến thường trùng nhau, không thấy app tránh ngập ra sao.
                    quick_demo = st.button(
                        "Thử ngay: Lotte Mart Q7 → ĐH Tôn Đức Thắng khi mưa lớn, triều cường",
                        icon=":material/bolt:", type="tertiary", key="btn_quick_demo",
                    )

            # Nút "Xem với tuyến mẫu" ở tab khác (VD: Thủy văn) nhờ trang này chạy kịch bản rồi quay lại trang đó.
            demo_return_page = st.session_state.pop(QUICK_DEMO_RETURN_KEY, None)
            quick_demo = quick_demo or bool(demo_return_page)

            preset_triggered, preset_tide_level, preset_dep_time, override_vehicle = _render_presets_and_directory()
            if quick_demo:
                preset_tide_level, preset_dep_time, override_vehicle = _apply_demo_scenario(
                    "heavy", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE
                )
            preset_triggered = preset_triggered or quick_demo
            if override_vehicle is not None:
                current_vehicle_enum = override_vehicle
            if st.session_state.get(_DEMO_TIDE_KEY) is not None:
                demo_tide_m = float(st.session_state[_DEMO_TIDE_KEY])
                # Xếp dọc: cột hẹp bên trái làm nút "Dùng lại triều thực tế" bị cắt chữ.
                st.caption(f"🌊 Đang giữ triều giả lập {demo_tide_m:.2f} m khi đổi xe.")
                if st.button("Dùng lại triều thực tế", key="btn_clear_demo_tide", width="stretch"):
                    _clear_demo_tide(st.session_state)
                    if not is_invalid_input:
                        search_clicked = True
                    else:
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
                st.session_state.pop(ROUTE_ERROR_KEY, None)
                try:
                    preset_tide_level, preset_dep_time = _resolve_active_tide(
                        preset_tide_level, preset_dep_time, st.session_state, orchestrator.db_manager
                    )
                    _run_route_search(
                        orchestrator=orchestrator,
                        origin_text=st.session_state["origin_input"],
                        dest_text=st.session_state["dest_input"],
                        rain_level=rain_options[st.session_state["rain_select"]][1],
                        vehicle_type=current_vehicle_enum,
                        force_offline=st.session_state.get("force_offline_mode", False),
                        tide_level=preset_tide_level,
                        departure_time=preset_dep_time,
                    )
                    if demo_return_page:
                        st.session_state["page_pending"] = demo_return_page
                    else:
                        st.session_state[SCROLL_TO_MAP_FLAG] = True
                except Exception as exc:  # lỗi pipeline: báo dưới nút, giữ nguyên tuyến cũ và form
                    record_ui_error("Tìm đường", exc)
                    st.session_state[ROUTE_ERROR_KEY] = True
                st.rerun()
            if st.session_state.get(ROUTE_ERROR_KEY):
                st.warning(ROUTE_ERROR_MESSAGE, icon=":material/error:")

            # Lên kế hoạch theo dự báo mưa/triều (khối thu gọn; kết quả hiện cạnh hoặc phía trên bản đồ)
            render_trip_plan_form(
                orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"]
            )

            _render_route_comparison_and_rain_caption(orchestrator, trace, current_vehicle_enum, max_detour_val)
            render_rain_sensitivity(orchestrator, trace, current_vehicle_enum)

    plan_args = (orchestrator, current_vehicle_enum, st.session_state["origin_input"], st.session_state["dest_input"])
    if plan_slot is not None:
        with plan_slot:
            render_trip_plan_results(*plan_args)

    with col_main:
        if plan_slot is None:
            render_trip_plan_results(*plan_args)
        # Bản đồ (tile mạng, PyDeck/WebGL, Folium) là phần dễ lỗi nhất: bọc riêng để form bên trái vẫn dùng được.
        render_safely(
            "Khung bản đồ", _render_map_viewport,
            orchestrator, trace, current_vehicle_enum, is_full, handle_chat_submit_fn,
        )
        render_safely("Chỉ dẫn từng chặng", _render_turn_by_turn_timeline, trace)
    if st.session_state.pop(SCROLL_TO_MAP_FLAG, False):
        embed_hidden_script(_SCROLL_TO_MAP_JS, key="fa_hidden_js_scroll_map")
