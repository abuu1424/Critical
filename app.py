"""
app.py
FloodAware — AI-Powered Flood-Aware Route Assistant
Nền tảng hỗ trợ tìm đường tránh ngập tại TP. Hồ Chí Minh (Quận 7, Quận 8 và Nhà Bè).
Thiết kế theo tiêu chuẩn Modern GIS SaaS / Smart City Platform:
- `src/orchestrator/pipeline_orchestrator.py`: Bộ điều phối Pipeline 7 bước (Backend Core).
- `src/ui/liquid_glass_theme.py`: Hệ thống Design System SaaS (Light Theme, màu sắc, typography, cards).
- `src/ui/chat_assistant.py`: Trợ lý AI hỗ trợ giải thích lộ trình, hỏi đáp thời tiết & kích hoạt Pipeline 7 bước.
- `src/ui/charts.py`: Biểu đồ Dự báo Thủy triều Trạm Phú An, Mặt cắt OpenRouteService & Địa hình 3D DEM.
- `src/ui/maps.py`: Bản đồ Đô thị 3D PyDeck & Bản đồ Lộ trình 2D Folium kèm điều khiển lớp bản đồ.
"""

import html
import os
import subprocess
import sys
from datetime import datetime
from typing import Optional

# Tự động kích hoạt 'streamlit run app.py' khi người dùng nhấn Run Python File trực tiếp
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
        if os.path.exists(_anaconda_st):
            sys.exit(subprocess.call([_anaconda_st, "run", os.path.abspath(__file__)]))
        else:
            sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__)]))

import streamlit as st

from src.ai.llm_provider import SUPPORTED_MODELS
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_flood_risk_legend_card,
    render_glass_kpi_and_comparison,
    render_hero_header,
    render_pipeline_stepper,
    render_route_results_cards,
)
from src.ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, VehicleType
from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)

__all__ = [
    "build_ors_elevation_chart",
    "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure",
    "render_3d_map",
    "get_orchestrator",
    "main",
]


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-11-02-floodaware-saas-v3") -> FloodPipelineOrchestrator:
    """Khởi tạo và lưu cache bộ điều phối Pipeline 7 bước."""
    return FloodPipelineOrchestrator()


def _init_session_state(orchestrator: FloodPipelineOrchestrator) -> None:
    """Khởi tạo trạng thái mặc định cho form tìm đường, bản đồ và trợ lý AI."""
    if "origin_input" not in st.session_state:
        st.session_state["origin_input"] = "Lotte Mart Quận 7"
    if "dest_input" not in st.session_state:
        st.session_state["dest_input"] = "ĐH Tôn Đức Thắng"
    if "vehicle_select" not in st.session_state:
        st.session_state["vehicle_select"] = "scooter"
    if "rain_select" not in st.session_state:
        st.session_state["rain_select"] = "heavy"
    if "selected_route_highlight" not in st.session_state:
        st.session_state["selected_route_highlight"] = "both"
    if "active_map_mode" not in st.session_state:
        st.session_state["active_map_mode"] = "3D"
    if "ai_model_choice" not in st.session_state:
        st.session_state["ai_model_choice"] = "auto"
    if "groq_api_key" not in st.session_state:
        st.session_state["groq_api_key"] = os.getenv("GROQ_API_KEY", "")

    if "last_trace" not in st.session_state:
        initial_trace = orchestrator.run(
            raw_query="Mưa lớn đi từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng",
            override_rain_level=RainLevel.HEAVY,
            override_vehicle_type=VehicleType.SCOOTER,
            force_fallback=True,
            out_map_path=None,
        )
        st.session_state["last_trace"] = initial_trace

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [
            ChatMessage(
                role="assistant",
                content=(
                    "Xin chào bạn! Mình là **Flood-Aware Route Assistant** — Trợ lý AI Tìm đường Tránh ngập 3D "
                    "khu vực **Quận 7, Quận 8 & Nhà Bè**.\n\n"
                    "Bạn có thể hỏi về tình hình thời tiết, tuyến đường hoặc các điểm ngập nhé!"
                ),
                timestamp=datetime.now().strftime("%H:%M"),
                badge="✦ Gemini 3.5 Flash Lite",
                branch_code="WELCOME",
            )
        ]


def _run_route_search_from_form(
    orchestrator: FloodPipelineOrchestrator,
    origin_text: str,
    dest_text: str,
    rain_level: RainLevel,
    vehicle_type: VehicleType,
    force_offline: bool = False,
    tide_level: Optional[float] = None,
    departure_time: Optional[str] = None,
) -> None:
    """Thực thi tìm đường tránh ngập trực tiếp từ Form Sidebar bên trái."""
    orig_clean = origin_text.strip()
    dest_clean = dest_text.strip()
    if not orig_clean or not dest_clean:
        return

    rain_vn = {
        RainLevel.NONE: "Trời bình thường không mưa",
        RainLevel.LIGHT: "Trời mưa nhỏ",
        RainLevel.MEDIUM: "Trời mưa vừa",
        RainLevel.HEAVY: "Trời mưa lớn",
    }.get(rain_level, "Trời mưa lớn")

    veh_vn = {
        VehicleType.SCOOTER: "xe tay ga",
        VehicleType.MOTORBIKE: "xe số",
        VehicleType.CAR: "ô tô",
    }.get(vehicle_type, "xe máy")

    tide_suffix = f" (kèm triều cường Phú An {tide_level:.2f}m)" if (tide_level and tide_level >= 1.50) else ""
    synthesized_query = f"{rain_vn}{tide_suffix}, mình đi {veh_vn} từ {orig_clean} đến {dest_clean} thì đi đường nào an toàn?"
    now_str = datetime.now().strftime("%H:%M")

    # Tối ưu hóa: Khi người dùng submit Form, Điểm đi & Điểm đến đã xác định 100%.
    # Truyền known_intent để Bước 2 bỏ qua gọi LLM bóc tách, tiết kiệm 50% API calls và tránh 429 quota!
    form_intent = ExtractedIntent(
        origin=orig_clean,
        destination=dest_clean,
        rain_level=rain_level,
        vehicle_type=vehicle_type,
        tide_level=tide_level,
        departure_time=departure_time,
        confidence=1.0,
        extraction_source="form_direct",
    )

    active_model = st.session_state.get("ai_model_choice", "auto")
    groq_k = st.session_state.get("groq_api_key", "").strip() or None
    is_offline = force_offline or (active_model == "offline")

    assistant_msg, new_trace = process_user_chat_turn(
        raw_query=synthesized_query,
        orchestrator=orchestrator,
        override_rain=rain_level,
        override_vehicle=vehicle_type,
        force_fallback=is_offline,
        model_choice=active_model,
        known_intent=form_intent,
        groq_api_key=groq_k,
    )
    if new_trace is not None:
        st.session_state["last_trace"] = new_trace
    st.session_state["chat_messages"].append(
        ChatMessage(
            role="user",
            content=f"Tìm đường: {orig_clean} ➔ {dest_clean} ({veh_vn}, {rain_vn.lower()}{tide_suffix})",
            timestamp=now_str,
        )
    )
    st.session_state["chat_messages"].append(assistant_msg)


def _handle_user_chat_submit(
    user_text: str,
    orchestrator: FloodPipelineOrchestrator,
    override_rain: Optional[RainLevel],
    override_vehicle: Optional[VehicleType],
    force_offline: bool,
) -> None:
    """Xử lý tin nhắn người dùng gửi vào khung Trợ lý AI."""
    cleaned = user_text.strip()
    if len(cleaned) < 2:
        return

    now_str = datetime.now().strftime("%H:%M")
    st.session_state["chat_messages"].append(
        ChatMessage(role="user", content=cleaned, timestamp=now_str)
    )

    active_model = st.session_state.get("ai_model_choice", "auto")
    groq_k = st.session_state.get("groq_api_key", "").strip() or None
    is_offline = force_offline or (active_model == "offline")

    assistant_msg, new_trace = process_user_chat_turn(
        raw_query=cleaned,
        orchestrator=orchestrator,
        override_rain=override_rain,
        override_vehicle=override_vehicle,
        force_fallback=is_offline,
        model_choice=active_model,
        groq_api_key=groq_k,
    )
    st.session_state["chat_messages"].append(assistant_msg)
    if new_trace is not None:
        st.session_state["last_trace"] = new_trace
        if new_trace.intent.origin:
            st.session_state["origin_input"] = new_trace.intent.origin
            st.session_state.pop("ui_origin_field", None)
        if new_trace.intent.destination:
            st.session_state["dest_input"] = new_trace.intent.destination
            st.session_state.pop("ui_dest_field", None)


def main() -> None:
    st.set_page_config(
        page_title="FloodAware — Trợ lý AI Tìm Đường Tránh Ngập 3D",
        page_icon="🌊",
        layout="wide",
    )

    inject_liquid_glass_css()
    orchestrator = get_orchestrator()
    _init_session_state(orchestrator)

    trace = st.session_state.get("last_trace")

    rain_options = {
        "heavy": ("🌧️ Mưa lớn", RainLevel.HEAVY),
        "medium": ("🌦️ Mưa vừa", RainLevel.MEDIUM),
        "light": ("🌤️ Mưa nhỏ", RainLevel.LIGHT),
        "none": ("☀️ Bình thường", RainLevel.NONE),
    }
    vehicle_options = {
        "scooter": ("🛵 Xe máy (15cm)", VehicleType.SCOOTER),
        "motorbike": ("🏍️ Xe số (25cm)", VehicleType.MOTORBIKE),
        "car": ("🚗 Ô tô (45cm)", VehicleType.CAR),
    }

    current_rain_enum = rain_options.get(st.session_state["rain_select"], ("", RainLevel.HEAVY))[1]
    current_vehicle_enum = vehicle_options.get(st.session_state["vehicle_select"], ("", VehicleType.SCOOTER))[1]

    # =========================================================================
    # 1. HEADER CHÍNH (Nền trắng, chiều cao 64-72px, thương hiệu & điều hướng)
    # =========================================================================
    render_hero_header(active_rain=current_rain_enum)

    # Chia bố cục 2 cột: Sidebar tương tác bên trái (~390px) & Bản đồ + Thủy triều bên phải
    col_sidebar, col_main = st.columns([1.0, 2.3], gap="medium")

    # =========================================================================
    # 2. SIDEBAR BÊN TRÁI — TRUNG TÂM TƯƠNG TÁC (3 CARD NỀN TRẮNG)
    # =========================================================================
    with col_sidebar:
        # ---------------------------------------------------------------------
        # 5.1. TÌM ĐƯỜNG TRÁNH NGẬP (RouteSearchForm)
        # ---------------------------------------------------------------------
        with st.container(border=True):
            st.markdown(
                """
                <div class="saas-section-title">
                    <span>🗺️ Tìm đường tránh ngập</span>
                </div>
                <div class="saas-section-subtitle">
                    Hỗ trợ tránh ngập tại Quận 7, Quận 8 và Nhà Bè
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Hàng Điểm đi + Nút xóa
            orig_col, orig_clr_col = st.columns([5.8, 1.0])
            with orig_col:
                origin_val = st.text_input(
                    "🟢 Điểm đi",
                    value=st.session_state["origin_input"],
                    placeholder="Nhập điểm xuất phát (VD: Lotte Mart Quận 7)...",
                    key="ui_origin_field",
                )
                st.session_state["origin_input"] = origin_val
            with orig_clr_col:
                st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                if st.button("✕", key="btn_clear_orig", help="Xóa điểm đi", use_container_width=True):
                    st.session_state["origin_input"] = ""
                    st.session_state.pop("ui_origin_field", None)
                    st.rerun()

            # Hàng Điểm đến + Nút Đảo chiều tuyến đường (⇅) + Nút xóa
            dest_col, swap_col, dest_clr_col = st.columns([4.8, 1.0, 1.0])
            with dest_col:
                dest_val = st.text_input(
                    "🔴 Điểm đến",
                    value=st.session_state["dest_input"],
                    placeholder="Nhập điểm đến (VD: ĐH Tôn Đức Thắng)...",
                    key="ui_dest_field",
                )
                st.session_state["dest_input"] = dest_val
            with swap_col:
                st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                if st.button("⇅", key="btn_swap_route", help="Đảo chiều Điểm đi và Điểm đến", use_container_width=True):
                    st.session_state["origin_input"], st.session_state["dest_input"] = (
                        st.session_state["dest_input"],
                        st.session_state["origin_input"],
                    )
                    st.session_state.pop("ui_origin_field", None)
                    st.session_state.pop("ui_dest_field", None)
                    st.rerun()
            with dest_clr_col:
                st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
                if st.button("✕", key="btn_clear_dest", help="Xóa điểm đến", use_container_width=True):
                    st.session_state["dest_input"] = ""
                    st.session_state.pop("ui_dest_field", None)
                    st.rerun()

            # Hàng Phương tiện & Điều kiện thời tiết
            v_col, w_col = st.columns(2)
            with v_col:
                veh_keys = list(vehicle_options.keys())
                selected_veh_key = st.selectbox(
                    "Phương tiện",
                    options=veh_keys,
                    index=veh_keys.index(st.session_state["vehicle_select"]),
                    format_func=lambda k: vehicle_options[k][0],
                )
                st.session_state["vehicle_select"] = selected_veh_key
                current_vehicle_enum = vehicle_options[selected_veh_key][1]

            with w_col:
                rain_keys = list(rain_options.keys())
                selected_rain_key = st.selectbox(
                    "Thời tiết",
                    options=rain_keys,
                    index=rain_keys.index(st.session_state["rain_select"]),
                    format_func=lambda k: rain_options[k][0],
                )
                st.session_state["rain_select"] = selected_rain_key
                current_rain_enum = rain_options[selected_rain_key][1]

            # Nút chính: Tìm đường (Nền teal #0F766E, chữ trắng, rộng 100%, vô hiệu hóa khi thiếu đầu vào)
            is_invalid_input = not (st.session_state["origin_input"].strip() and st.session_state["dest_input"].strip())
            search_clicked = st.button(
                "🔍 Tìm đường",
                type="primary",
                use_container_width=True,
                disabled=is_invalid_input,
            )

            # Gợi ý lộ trình nhanh 1-chạm giúp kiểm thử thuận tiện
            st.caption("Hoặc chọn nhanh lộ trình mẫu:")
            p_col1, p_col2 = st.columns(2)
            preset_triggered = False
            preset_tide_level: Optional[float] = None
            preset_dep_time: Optional[str] = None
            with p_col1:
                if st.button("Lotte Q7 ➔ ĐH TĐT", use_container_width=True):
                    st.session_state["origin_input"] = "Lotte Mart Quận 7"
                    st.session_state["dest_input"] = "ĐH Tôn Đức Thắng"
                    preset_triggered = True
            with p_col2:
                if st.button("Cầu Kênh Tẻ ➔ RMIT", use_container_width=True):
                    st.session_state["origin_input"] = "Cầu Kênh Tẻ"
                    st.session_state["dest_input"] = "ĐH RMIT"
                    preset_triggered = True

            # Bộ 3 kịch bản demo mẫu đại diện (Nhiệm vụ Thứ Năm - Tuần 2 - Văn Hải)
            st.caption("Hoặc chọn nhanh 3 kịch bản demo đại diện:")
            sc_col1, sc_col2, sc_col3 = st.columns(3)
            with sc_col1:
                if st.button(
                    "☀️ (1) Khô ráo",
                    help=SCENARIO_1_DRY_WEATHER.description,
                    use_container_width=True,
                ):
                    st.session_state["origin_input"] = SCENARIO_1_DRY_WEATHER.origin
                    st.session_state["dest_input"] = SCENARIO_1_DRY_WEATHER.destination
                    st.session_state["rain_select"] = "none"
                    st.session_state["vehicle_select"] = "scooter"
                    current_rain_enum = SCENARIO_1_DRY_WEATHER.rain_level
                    current_vehicle_enum = SCENARIO_1_DRY_WEATHER.vehicle_type
                    preset_tide_level = SCENARIO_1_DRY_WEATHER.tide_hon_dau_m
                    preset_dep_time = SCENARIO_1_DRY_WEATHER.departure_time
                    preset_triggered = True
            with sc_col2:
                if st.button(
                    "🌧️ (2) Mưa lớn",
                    help=SCENARIO_2_HEAVY_RAIN.description,
                    use_container_width=True,
                ):
                    st.session_state["origin_input"] = SCENARIO_2_HEAVY_RAIN.origin
                    st.session_state["dest_input"] = SCENARIO_2_HEAVY_RAIN.destination
                    st.session_state["rain_select"] = "heavy"
                    st.session_state["vehicle_select"] = "scooter"
                    current_rain_enum = SCENARIO_2_HEAVY_RAIN.rain_level
                    current_vehicle_enum = SCENARIO_2_HEAVY_RAIN.vehicle_type
                    preset_tide_level = SCENARIO_2_HEAVY_RAIN.tide_hon_dau_m
                    preset_dep_time = SCENARIO_2_HEAVY_RAIN.departure_time
                    preset_triggered = True
            with sc_col3:
                if st.button(
                    "🌊 (3) Mưa + Triều",
                    help=SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.description,
                    use_container_width=True,
                ):
                    st.session_state["origin_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.origin
                    st.session_state["dest_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.destination
                    st.session_state["rain_select"] = "heavy"
                    st.session_state["vehicle_select"] = "scooter"
                    current_rain_enum = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.rain_level
                    current_vehicle_enum = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.vehicle_type
                    preset_tide_level = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.tide_hon_dau_m
                    preset_dep_time = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.departure_time
                    preset_triggered = True

        if search_clicked or preset_triggered:
            if preset_triggered:
                st.session_state.pop("ui_origin_field", None)
                st.session_state.pop("ui_dest_field", None)
            with st.spinner("Đang phân tích độ sâu ngập và tính toán lộ trình an toàn..."):
                _run_route_search_from_form(
                    orchestrator=orchestrator,
                    origin_text=st.session_state["origin_input"],
                    dest_text=st.session_state["dest_input"],
                    rain_level=current_rain_enum,
                    vehicle_type=current_vehicle_enum,
                    force_offline=st.session_state.get("force_offline_mode", False),
                    tide_level=preset_tide_level,
                    departure_time=preset_dep_time,
                )
            st.rerun()

        # ---------------------------------------------------------------------
        # 5.2. KẾT QUẢ GỢI Ý TUYẾN ĐƯỜNG (RouteResults: Card 1 Ngắn nhất & Card 2 An toàn)
        # ---------------------------------------------------------------------
        with st.container(border=True):
            st.markdown(
                """
                <div class="saas-section-title" style="margin-bottom:0.5rem;">
                    <span>🛣️ Gợi ý tuyến đường</span>
                    <span style="font-size:0.74rem; font-weight:600; color:#0F766E;">Chi tiết &rsaquo;</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            active_computation = trace.computation if trace else None
            render_route_results_cards(
                computation=active_computation,
                active_vehicle=current_vehicle_enum,
                selected_route=st.session_state.get("selected_route_highlight", "both"),
            )

            if active_computation is not None:
                hl_options = ["both", "safe", "shortest"]
                hl_choice = st.radio(
                    "Làm nổi bật tuyến trên bản đồ:",
                    options=hl_options,
                    index=hl_options.index(st.session_state.get("selected_route_highlight", "both")),
                    format_func=lambda x: {
                        "both": "Cả 2 tuyến",
                        "safe": ("🟢 Tuyến đạt ngưỡng mô hình" if active_computation.route_status == "meets_threshold" else "🟠 Chỉ để tham khảo"),
                        "shortest": "🔴 Tuyến ngắn nhất",
                    }[x],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="ui_route_highlight_radio",
                )
                st.session_state["selected_route_highlight"] = hl_choice

                if active_computation.route_status == "meets_threshold" and active_computation.flood_aware_path.turn_by_turn_steps:
                    with st.expander("🧭 Xem chỉ dẫn từng chặng (Turn-by-Turn GPS)", expanded=False):
                        for step_txt in active_computation.flood_aware_path.turn_by_turn_steps:
                            st.markdown(f"- {step_txt}")

        # ---------------------------------------------------------------------
        # 5.3. TRỢ LÝ AI (AIChatPanel — Nhỏ gọn, tinh tế, hỗ trợ giải thích)
        # ---------------------------------------------------------------------
        with st.container(border=True):
            active_m = st.session_state.get("ai_model_choice", "auto")
            tag_display_map = {
                "auto": "🔄 Auto-Cascade",
                "qwen/qwen3.8-27b": "⚡ Groq Qwen 3.8",
                "openai/gpt-oss-120b": "⚡ Groq GPT-OSS 120B",
                "llama-3.3-70b-versatile": "⚡ Groq Llama 3.3",
                "gemini-3.5-flash-lite": "✦ Gemini 3.5 Flash Lite",
                "gemini-flash-lite-latest": "✦ Gemini Flash Lite",
                "gemini-3.8-flash": "✦ Gemini 3.8 Flash",
                "gemini-3.5-flash": "✦ Gemini 3.5 Flash",
                "offline": "🛡️ Offline Fallback",
            }
            active_tag_txt = tag_display_map.get(active_m, active_m)

            st.markdown(
                f"""
                <div class="ai-panel-header">
                    <div class="ai-title-left">
                        <span class="ai-icon-badge">💬</span>
                        <span>Trợ lý AI</span>
                    </div>
                    <span class="ai-model-tag">{html.escape(active_tag_txt)}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            with st.expander("⚙️ Chọn mô hình AI & Cấu hình API", expanded=False):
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

                groq_input = st.text_input(
                    "⚡ Groq Cloud API Key (tùy chọn - siêu tốc ~0.3s):",
                    value=st.session_state.get("groq_api_key", ""),
                    type="password",
                    key="ui_groq_api_key_field",
                    help="Miễn phí 30 RPM, 14.400 req/ngày. Lấy key tại console.groq.com/keys",
                )
                if groq_input != st.session_state.get("groq_api_key", ""):
                    st.session_state["groq_api_key"] = groq_input
                    st.rerun()

                if groq_input.strip():
                    st.caption("✅ Đã kích hoạt Groq LPU (~300ms)!")
                st.caption("💡 Hệ thống tự động chuyển tầng thông minh khi gặp lỗi 429 quota hoặc mất mạng.")

            render_chat_history(st.session_state["chat_messages"])

            qa1, qa2 = st.columns(2)
            quick_chat_prompt: Optional[str] = None
            with qa1:
                if st.button("👋 Hôm nay thế nào?", use_container_width=True):
                    quick_chat_prompt = "Xin chào, hôm nay tình hình thời tiết và ngập ở Quận 7 thế nào?"
            with qa2:
                if st.button("⚠️ Báo ngập Huỳnh Tấn Phát", use_container_width=True):
                    quick_chat_prompt = "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu chết máy!"

            chat_text = st.chat_input("Nhập câu hỏi của bạn...")

        if quick_chat_prompt or chat_text:
            _handle_user_chat_submit(
                user_text=quick_chat_prompt or chat_text,
                orchestrator=orchestrator,
                override_rain=current_rain_enum,
                override_vehicle=current_vehicle_enum,
                force_offline=st.session_state.get("force_offline_mode", False),
            )
            st.rerun()

    # =========================================================================
    # 3. KHU VỰC BẢN ĐỒ & DỮ LIỆU BÊN PHẢI (Map-Centric + Thủy triều Phú An)
    # =========================================================================
    with col_main:
        # ---------------------------------------------------------------------
        # 6. KHU VỰC BẢN ĐỒ CHÍNH (Chiếm phần lớn diện tích màn hình)
        # ---------------------------------------------------------------------
        with st.container(border=True):
            # Thanh công cụ điều khiển Bản đồ (Chuyển đổi 3D / 2D / Mặt cắt & Lớp bản đồ)
            ctrl_left, ctrl_right = st.columns([1.65, 1.15])
            with ctrl_left:
                map_mode_options = ["3D", "2D", "ORS", "DEM3D"]
                map_mode = st.radio(
                    "Chế độ hiển thị bản đồ:",
                    options=map_mode_options,
                    index=map_mode_options.index(st.session_state.get("active_map_mode", "3D")),
                    format_func=lambda m: {
                        "3D": "🏙️ Bản đồ 3D",
                        "2D": "🗺️ Bản đồ 2D",
                        "ORS": "⛰️ Mặt cắt Ngập",
                        "DEM3D": "🏔️ Địa hình 3D",
                    }[m],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="ui_map_mode_radio",
                )
                st.session_state["active_map_mode"] = map_mode
            with ctrl_right:
                l_col1, l_col2, l_col3 = st.columns(3)
                with l_col1:
                    show_water = st.checkbox("Mực nước", value=True, help="Hiển thị lớp độ sâu ngập ước tính")
                with l_col2:
                    show_buildings = st.checkbox("Tòa nhà", value=True, help="Hiển thị khối công trình 3D")
                with l_col3:
                    show_routes = st.checkbox("Tuyến đường", value=True, help="Hiển thị tuyến theo ngưỡng mô hình và tuyến ngắn nhất")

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
                    )
                elif map_mode == "ORS":
                    st.plotly_chart(
                        build_ors_elevation_chart(c, vehicle_type=current_vehicle_enum),
                        use_container_width=True,
                    )
                else:
                    render_3d_map(
                        computation=c,
                        orig_coords=orig_coords,
                        dest_coords=dest_coords,
                        origin_name=orig_name,
                        dest_name=dest_name,
                        terrain_mode=True,
                    )
            else:
                render_default_support_map()

        # ---------------------------------------------------------------------
        # 7. KHU VỰC DỰ BÁO THỦY TRIỀU & MỨC ĐỘ RỦI RO NGẬP (Panel ngang bên dưới)
        # ---------------------------------------------------------------------
        tide_col, risk_col = st.columns([1.95, 1.05], gap="medium")

        with tide_col:
            with st.container(border=True):
                now_dt_str = datetime.now().strftime("%H:%M &bull; %d/%m/%Y")
                st.markdown(
                    f"""
                    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.15rem;">
                        <span style="font-size:0.78rem; color:#102A43; font-weight:600;">
                            Trạm đo: <b>Phú An (Sông Sài Gòn)</b>
                        </span>
                        <span style="font-size:0.74rem; color:#486581;">
                            Cập nhật gần nhất: {now_dt_str}
                        </span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.plotly_chart(
                    build_flood_hub_forecast_chart(current_rain_enum),
                    use_container_width=True,
                )

        with risk_col:
            with st.container(border=True):
                render_flood_risk_legend_card()

        # ---------------------------------------------------------------------
        # 8. THÔNG TIN KỸ THUẬT & ĐÓNG GÓP CỘNG ĐỒNG (Ẩn gọn cho người dùng phổ thông)
        # ---------------------------------------------------------------------
        with st.expander("⚙️ Thông tin kỹ thuật (Technical Insights), Đóng góp Cộng đồng & Cài đặt", expanded=False):
            st.markdown("##### 🔄 Trạng thái Thực thi Pipeline 7 Bước")
            render_pipeline_stepper(trace)

            st.markdown("##### 📡 Đóng góp Phản hồi Thực tế Sau Chuyến Đi (Crowdsourcing)")
            fb_target_road = (
                st.session_state.get("origin_input", "Đường Nguyễn Hữu Thọ").strip()
                or "Đường Nguyễn Hữu Thọ"
            )
            fb1, fb2, fb3 = st.columns(3)
            with fb1:
                if st.button("👍 Đường khô ráo, dễ đi", use_container_width=True):
                    res_fb = orchestrator.record_community_feedback(
                        edge_or_road_name=fb_target_road,
                        reported_status="dry",
                        water_depth_cm=0.0,
                    )
                    st.toast(
                        f"Cảm ơn bạn! Đã ghi bản ghi #{res_fb.get('feedback_id')} ('Khô ráo' - {fb_target_road}) vào bảng user_feedback SQLite.",
                        icon="✅",
                    )
            with fb2:
                if st.button("⚠️ Ngập nhẹ (10–30 cm)", use_container_width=True):
                    res_fb = orchestrator.record_community_feedback(
                        edge_or_road_name=fb_target_road,
                        reported_status="shallow",
                        water_depth_cm=20.0,
                    )
                    st.toast(
                        f"Đã ghi bản ghi #{res_fb.get('feedback_id')} ('Ngập nhẹ 20cm' - {fb_target_road}) vào bảng user_feedback SQLite.",
                        icon="⚠️",
                    )
            with fb3:
                if st.button("❌ Ngập sâu (> 50 cm)", use_container_width=True):
                    res_fb = orchestrator.record_community_feedback(
                        edge_or_road_name=fb_target_road,
                        reported_status="deep",
                        water_depth_cm=55.0,
                    )
                    st.toast(
                        f"Cảnh báo khẩn! Đã ghi bản ghi #{res_fb.get('feedback_id')} ('Ngập sâu 55cm') vào user_feedback và cập nhật trọng số R_e.",
                        icon="🚨",
                    )

            cfg_col1, cfg_col2 = st.columns([2, 1])
            with cfg_col1:
                force_offline_val = st.checkbox(
                    "Chế độ Offline Fallback (Sử dụng Regex + Template tốc độ 0ms)",
                    value=st.session_state.get("force_offline_mode", False),
                )
                st.session_state["force_offline_mode"] = force_offline_val
            with cfg_col2:
                if st.button("🗑️ Làm mới phiên làm việc", use_container_width=True):
                    for k in ["chat_messages", "last_trace"]:
                        st.session_state.pop(k, None)
                    st.rerun()

            if trace is not None:
                st.caption(f"📌 {trace.final_response.disclaimer}")
                st.write("⏱️ **Thời gian thực thi từng bước (ms):**", trace.final_response.execution_time_ms)
                st.json(trace.intent.model_dump())


if __name__ == "__main__":
    main()
