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
from src.ui.ai_report_page import format_relative_time_vn, render_page_ai_and_crowdsourcing, resolve_display_road_name
from src.ui.charts import _build_3d_terrain_surface_figure, build_flood_hub_forecast_chart, build_ors_elevation_chart
from src.ui.chat_assistant import process_user_chat_turn
from src.ui.hydrology_page import render_page_hydrology_and_terrain
from src.ui.liquid_glass_theme import inject_liquid_glass_css, render_hero_header
from src.ui.map_page import infer_turn_step_icon, render_page_map
from src.ui.maps import render_3d_map
from src.ui.session_actions import (
    PAGE_KEYS, PAGE_LABELS, handle_user_chat_submit, init_session_state, run_route_search_from_form, start_quick_chat,
)
from src.ui.theme_mode import init_theme_state, render_theme_toggle
from src.ui.translate_service import SUPPORTED_LANGUAGES, tr_icon_label, warm_ui_translations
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
    handle_user_chat_submit(
        user_text=user_text,
        orchestrator=orchestrator,
        force_offline=force_offline,
        st_module=st,
        understand_fn=understand_chat_turn,
        process_chat_fn=process_user_chat_turn,
    )


_format_relative_time_vn = format_relative_time_vn
_resolve_display_road_name = resolve_display_road_name
_infer_turn_step_icon = infer_turn_step_icon
_run_route_search_from_form = run_route_search_from_form
_render_page_map = render_page_map
_render_page_ai_and_crowdsourcing = render_page_ai_and_crowdsourcing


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
    active_ui_lang = st.session_state.get("ui_lang", "vi")
    if active_ui_lang != "vi":
        warm_ui_translations(
            [
                *[v.split(": ", 1)[-1] for v in PAGE_LABELS.values()],
                "Tìm đường tránh ngập",
                "Điểm xuất phát",
                "Điểm đến",
                "Phương tiện",
                "Thời tiết",
                "Chấp nhận đi vòng tối đa (%)",
                "Tìm đường an toàn",
                f"Tuyến mẫu & danh bạ {get_autocomplete_service().street_count_label()} đường",
                "Chỉ đường từng chặng",
                "Mở trong Google Maps",
                "Sao chép link",
                "Hỏi trợ lý",
                "Trợ lý AI Hội thoại Đa Lượt",
                "Báo ngập Cộng đồng (Crowdsourcing)",
                "Mức ngập bạn thấy",
                "Nhật ký Báo cáo Cộng đồng (Timeline Mới nhất)",
                "Tài khoản Firebase & Đồng bộ Cloud (Lab 07)",
                "🛵 Xe ga",
                "🏍️ Xe số",
                "🚗 Ô tô",
                "📡 Tự động",
                "🌧️ Mưa lớn",
                "🌦️ Mưa vừa",
                "🌤️ Mưa nhỏ",
                "☀️ Khô ráo",
            ],
            active_ui_lang,
        )
    with nav_col:
        selected_page = st.radio(
            "Điều hướng trang chức năng:",
            options=PAGE_KEYS,
            index=PAGE_KEYS.index(st.session_state.get("active_page", "PAGE_MAP")),
            format_func=lambda k: tr_icon_label(PAGE_LABELS[k], active_ui_lang),
            horizontal=True,
            label_visibility="collapsed",
            key="ui_top_page_nav",
        )
    with lang_col:
        lang_keys = list(SUPPORTED_LANGUAGES.keys())
        cur_lang = st.session_state.get("ui_lang", "vi")
        if cur_lang not in lang_keys:
            cur_lang = "vi"
        st.selectbox(
            "Ngôn ngữ",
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


if __name__ == "__main__":
    main()
