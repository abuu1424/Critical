"""app.py — Entry-point router điều phối 4 tab FloodAware (Bản đồ, Trợ lý & Báo ngập, Thủy văn, Thời tiết)."""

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
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.auth_panel import render_top_auth_control
from src.ui.ai_report_page import (
    format_relative_time_vn,
    render_page_ai_and_crowdsourcing,
    resolve_display_road_name,
)
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import process_user_chat_turn
from src.ui.hydrology_page import render_page_hydrology_and_terrain
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_hero_header,
)
from src.ui import map_page
from src.ui.maps import render_3d_map  # noqa: F401  (xuất lại cho `from app import ...`)
from src.ui.safe_render import record_ui_error, render_safely
from src.ui.session_actions import (
    PAGE_KEYS, PAGE_LABELS, handle_user_chat_submit, init_session_state, resolve_auto_rain_level, start_quick_chat,
)
from src.ui.theme_mode import init_theme_state, render_theme_toggle
from src.ui.i18n import finish_run as _finish_i18n_run, install_ui_translation
from src.ui.translate_service import SUPPORTED_LANGUAGES
from src.ui.weather_page import render_weather_page

__all__ = [
    "build_ors_elevation_chart", "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure", "render_3d_map", "get_orchestrator", "main",
]


@st.cache_resource(show_spinner="Đang nạp bản đồ và dữ liệu ngập (chỉ lâu ở lần mở đầu tiên)...")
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
    """Ủy quyền Tab 2 sang module `src.ui.ai_report_page`."""
    render_page_ai_and_crowdsourcing(
        orchestrator=orchestrator,
        start_quick_chat_fn=start_quick_chat_fn or _start_quick_chat,
        handle_chat_submit_fn=handle_chat_submit_fn or _handle_user_chat_submit,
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
    st.set_page_config(page_title="FloodAware — Tìm đường tránh ngập", page_icon="🌊", layout="wide")
    install_ui_translation(st)  # dịch mọi nhãn theo ngôn ngữ đang chọn (Tiếng Việt: không đổi gì)
    init_theme_state()
    inject_liquid_glass_css()
    try:
        orchestrator = get_orchestrator()
    except Exception as exc:  # thiếu/hỏng file dữ liệu: báo rõ thay vì traceback, không thể chạy tiếp
        record_ui_error("Khởi tạo dữ liệu", exc)
        st.error(
            "Không nạp được dữ liệu bản đồ (đồ thị đường hoặc CSDL trong data/processed). "
            "Kiểm tra lại thư mục dữ liệu rồi tải lại trang.",
            icon=":material/database:",
        )
        st.stop()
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
            else resolve_auto_rain_level(orchestrator, st_module=st)
        )
    current_vehicle_enum = vehicle_options.get(st.session_state["vehicle_select"], ("", VehicleType.SCOOTER))[1]

    render_hero_header(active_rain=current_rain_enum, active_page=st.session_state.get("active_page", "PAGE_MAP"))

    # Thanh điều hướng 4 trang + ngôn ngữ + giao diện + nút tài khoản Sign in | Log in ở góc trên phải
    nav_col, lang_col, theme_col, auth_col = st.columns([4.05, 1.00, 0.80, 1.45], vertical_alignment="center")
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
    with auth_col:
        render_safely("Tài khoản", render_top_auth_control)
    st.session_state["active_page"] = selected_page

    st.markdown('<div class="tab-view-enter">', unsafe_allow_html=True)
    # Mỗi tab được bọc riêng: lỗi bất ngờ chỉ hiện một thông báo thân thiện, không ra traceback đỏ khi demo.
    if selected_page == "PAGE_MAP":
        render_safely(
            "Bản đồ",
            map_page.render_page_map,
            orchestrator,
            rain_options,
            vehicle_options,
            current_rain_enum,
            current_vehicle_enum,
            handle_chat_submit_fn=_handle_user_chat_submit,
        )
    elif selected_page == "PAGE_AI_REPORT":
        render_safely(
            "Trợ lý & Báo ngập",
            _render_page_ai_and_crowdsourcing,
            orchestrator=orchestrator,
            start_quick_chat_fn=_start_quick_chat,
            handle_chat_submit_fn=_handle_user_chat_submit,
        )
    elif selected_page == "PAGE_HYDROLOGY":
        render_safely(
            "Thủy văn",
            _render_page_hydrology_and_terrain,
            current_rain_enum=current_rain_enum,
            current_vehicle_enum=current_vehicle_enum,
            orchestrator=orchestrator,
        )
    elif selected_page == "PAGE_WEATHER":
        render_safely("Thời tiết", render_weather_page)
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