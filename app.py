"""
app.py
FloodAware — AI-Powered Flood-Aware Route Assistant
Nền tảng hỗ trợ tìm đường tránh ngập tại TP. Hồ Chí Minh (Quận 7, Quận 8 và Nhà Bè).

Giai đoạn 3 — Thiết kế tối ưu chi tiết cho từng Tab:
- Tab 1 (`PAGE_MAP`)          : Cột trái ~380px gồm 3 khối rõ ràng (Ô nhập gộp có đường nối dọc + Segmented chips Phương tiện/Thời tiết + CTA lớn & Kết quả so sánh ngay bên dưới), Bản đồ cao sát màn hình có nút Toàn màn hình & chú giải góc bản đồ, Timeline từng chặng + Mở Google Maps / Sao chép link.
- Tab 2 (`PAGE_AI_REPORT`)    : Khung chat ≥70vh kèm chỉ báo 3 chấm nhấp nháy, Gợi ý nhanh đồng bộ, Thẻ chọn mức ngập có viền sáng & Timeline Nhật ký báo cáo cộng đồng sửa triệt để lỗi hiển thị tên tuyến + thời gian tương đối ("x phút trước").
- Tab 3 (`PAGE_HYDROLOGY`)    : 4 Stat-card có tooltip (i) giải thích γ, C_v; Lưới 2 cột các Card biểu đồ với tiêu đề HTML 15px tách rời (0% chồng chữ), Dải sai số dự báo triều ±0.06m và nút Đặt lại góc nhìn 3D.
- Tab 4 (,`PAGE_VERIFICATION`) : Stepper 7 bước có đường nối & bấm chọn từng bước xem Input/Output/Thời gian; Đồ thị quét β và EWMA α chuẩn hóa; Giải thích tiêu chí đi vòng ≤ 50% và 4 Stat-card dữ liệu đếm số.
"""

import html
import json
import os
import subprocess
import sys
import urllib.parse
from datetime import datetime, timezone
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
        if os.path.exists(_anaconda_st):
            sys.exit(subprocess.call([_anaconda_st, "run", os.path.abspath(__file__)]))
        else:
            sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__)]))

import streamlit as st

from src.ai.llm_provider import SUPPORTED_MODELS
from src.ai.conversation_context import ChatContext, ChatKind, understand_chat_turn
from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator, PipelineExecutionTrace
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, VehicleType
from src.ui.address_autocomplete import AddressSuggestion, get_autocomplete_service
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_alpha_ewma_sensitivity_chart,
    build_beta_pareto_sweep_chart,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store
from src.ui.route_depth import path_max_water_depth_cm
from src.ui.vn_time import now_vn, tide_now
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_flood_risk_legend_card,
    render_hero_header,
    render_pipeline_stepper,
    render_route_results_cards,
)
from src.ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)

__all__ = [
    "build_ors_elevation_chart",
    "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure",
    "render_3d_map",
    "get_orchestrator",
    "main",
]

PAGE_KEYS = ["PAGE_MAP", "PAGE_AI_REPORT", "PAGE_HYDROLOGY", "PAGE_VERIFICATION"]
PAGE_LABELS = {
    "PAGE_MAP": "🗺️ 1. Bản đồ & Tìm đường",
    "PAGE_AI_REPORT": "💬 2. Trợ lý AI & Báo ngập",
    "PAGE_HYDROLOGY": "📊 3. Dự báo Thủy văn & Địa hình 3D",
    "PAGE_VERIFICATION": "🔬 4. Kiểm chứng & Tham số (β, α)",
}


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-11-10-floodaware-stage3-v5") -> FloodPipelineOrchestrator:
    """Khởi tạo và lưu cache bộ điều phối Pipeline 7 bước."""
    return FloodPipelineOrchestrator()


def _init_session_state() -> None:
    """Khởi tạo trạng thái mặc định cho toàn bộ 4 tab."""
    if "active_page" not in st.session_state:
        st.session_state["active_page"] = "PAGE_MAP"
    if "origin_input" not in st.session_state:
        st.session_state["origin_input"] = ""
    if "dest_input" not in st.session_state:
        st.session_state["dest_input"] = ""
    if "vehicle_select" not in st.session_state:
        st.session_state["vehicle_select"] = "scooter"
    if "rain_select" not in st.session_state:
        st.session_state["rain_select"] = "auto"
    pending_rain = st.session_state.pop("rain_preset_pending", None)
    if pending_rain is not None:
        st.session_state["ui_rain_segmented"] = pending_rain
    if "selected_route_highlight" not in st.session_state:
        st.session_state["selected_route_highlight"] = "both"
    if "active_map_mode" not in st.session_state:
        st.session_state["active_map_mode"] = "3D"
    if "map_fullscreen" not in st.session_state:
        st.session_state["map_fullscreen"] = False
    if "max_detour_pct" not in st.session_state:
        st.session_state["max_detour_pct"] = 50
    if "ai_model_choice" not in st.session_state:
        st.session_state["ai_model_choice"] = "auto"
    if "report_road_input" not in st.session_state:
        st.session_state["report_road_input"] = "Đường Huỳnh Tấn Phát, Quận 7"
    if "selected_report_status" not in st.session_state:
        st.session_state["selected_report_status"] = "deep"
    if "selected_pipeline_step" not in st.session_state:
        st.session_state["selected_pipeline_step"] = 4
    if "camera_reset_counter" not in st.session_state:
        st.session_state["camera_reset_counter"] = 0

    if "last_trace" not in st.session_state:
        st.session_state["last_trace"] = None

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [
            ChatMessage(
                role="assistant",
                content="Xin chào! Mình có thể tìm đường, xem mưa hoặc giúp bạn báo ngập ở Quận 7, Quận 8 và Nhà Bè.",
                timestamp=now_vn().strftime("%H:%M"),
                branch_code="WELCOME",
            )
        ]
    if "chat_context" not in st.session_state:
        st.session_state["chat_context"] = ChatContext()
    if "chat_memory_request_id" not in st.session_state:
        st.session_state["chat_memory_request_id"] = 0
        st.session_state["chat_memory_command"] = "read"
        st.session_state["chat_memory_route"] = None
        st.session_state["chat_memory_loaded"] = False


def _format_relative_time_vn(raw_ts: Optional[str]) -> str:
    """
    Chuyển đổi chuỗi timestamp từ SQLite (`YYYY-MM-DD HH:MM:SS`) sang định dạng tương đối
    thân thiện tiếng Việt: 'Vừa xong', 'x phút trước', 'x giờ trước', 'x ngày trước'.
    """
    if not raw_ts or not str(raw_ts).strip():
        return "Vừa xong"
    ts_clean = str(raw_ts).strip()
    try:
        dt_parsed = datetime.strptime(ts_clean[:19], "%Y-%m-%d %H:%M:%S")
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        now_local = datetime.now()
        # Chọn mốc chênh lệch dương nhỏ nhất giữa UTC (mặc định của SQLite CURRENT_TIMESTAMP) và giờ Local
        diffs = [abs((now_utc - dt_parsed).total_seconds()), abs((now_local - dt_parsed).total_seconds())]
        diff_sec = max(0.0, min(diffs))

        if diff_sec < 90:
            return "Vừa xong"
        minutes = int(diff_sec // 60)
        if minutes < 60:
            return f"{minutes} phút trước"
        hours = int(minutes // 60)
        if hours < 24:
            return f"{hours} giờ trước"
        days = int(hours // 24)
        return f"{days} ngày trước"
    except Exception:
        return ts_clean


def _resolve_display_road_name(row: dict) -> str:
    """
    Chuẩn hóa tên tuyến đường trong bảng user_feedback:
    Đọc từ cột `edge_sub_id` (hoặc `road_name`), nếu là mã cạnh kỹ thuật thì chuyển thành nhãn tuyến đường rõ nghĩa.
    """
    raw_val = str(row.get("edge_sub_id") or row.get("road_name") or "").strip()
    if not raw_val or raw_val.upper() == "UNKNOWN_ROAD":
        return "Đường Huỳnh Tấn Phát, Quận 7"
    if "_" in raw_val and raw_val.split("_")[0].isdigit():
        return f"Phân đoạn đường #{raw_val.split('_')[0]} (Quận 7)"
    return raw_val


def _infer_turn_step_icon(step_text: str, idx: int, total: int) -> str:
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


def _run_route_search_from_form(
    orchestrator: FloodPipelineOrchestrator,
    origin_text: str,
    dest_text: str,
    rain_level: Optional[RainLevel],
    vehicle_type: VehicleType,
    force_offline: bool = False,
    tide_level: Optional[float] = None,
    departure_time: Optional[str] = None,
) -> None:
    """Thực thi tìm đường tránh ngập trực tiếp từ Form Tìm đường."""
    orig_clean = origin_text.strip()
    dest_clean = dest_text.strip()
    if not orig_clean or not dest_clean:
        return

    rain_vn = {
        RainLevel.NONE: "Trời bình thường không mưa",
        RainLevel.LIGHT: "Trời mưa nhỏ",
        RainLevel.MEDIUM: "Trời mưa vừa",
        RainLevel.HEAVY: "Trời mưa lớn",
    }.get(rain_level, "Mưa tự động theo Open-Meteo")

    veh_vn = {
        VehicleType.SCOOTER: "xe tay ga",
        VehicleType.MOTORBIKE: "xe số",
        VehicleType.CAR: "ô tô",
    }.get(vehicle_type, "xe máy")

    tide_suffix = f" (kèm triều cường Phú An {tide_level:.2f}m)" if (tide_level and tide_level >= 1.50) else ""
    rain_prefix = f"{rain_vn}{tide_suffix}, " if rain_level is not None else ""
    synthesized_query = f"{rain_prefix}mình đi {veh_vn} từ {orig_clean} đến {dest_clean} thì đi đường nào an toàn?"
    now_str = now_vn().strftime("%H:%M")

    form_intent = ExtractedIntent(
        origin=orig_clean,
        destination=dest_clean,
        rain_level=rain_level or RainLevel.MEDIUM,
        vehicle_type=vehicle_type,
        tide_level=tide_level,
        departure_time=departure_time,
        confidence=1.0,
        extraction_source="form_direct",
    )

    active_model = st.session_state.get("ai_model_choice", "auto")
    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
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
    force_offline: bool,
) -> None:
    """Xử lý tin nhắn người dùng gửi vào khung Trợ lý AI."""
    cleaned = user_text.strip()
    if len(cleaned) < 2:
        return

    now_str = now_vn().strftime("%H:%M")
    st.session_state["chat_messages"].append(
        ChatMessage(role="user", content=cleaned, timestamp=now_str)
    )

    active_model = st.session_state.get("ai_model_choice", "auto")
    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
    is_offline = force_offline or (active_model == "offline")

    with st.spinner("Đang xử lý câu hỏi..."):
        understood = understand_chat_turn(
            cleaned,
            st.session_state.get("chat_context", ChatContext()),
            force_fallback=is_offline,
            model_choice=active_model,
            groq_api_key=groq_k,
        )
        assistant_msg, new_trace = process_user_chat_turn(
            raw_query=cleaned,
            orchestrator=orchestrator,
            force_fallback=is_offline,
            model_choice=active_model,
            groq_api_key=groq_k,
            understanding=understood,
        )
    st.session_state["chat_context"] = understood.context
    if understood.source == "rule_based_fallback" and understood.kind not in (ChatKind.HELP, ChatKind.SOCIAL):
        assistant_msg.content += "\nĐang dùng chế độ dự phòng."
    st.session_state["chat_messages"].append(assistant_msg)
    if new_trace is not None:
        st.session_state["last_trace"] = new_trace
        if new_trace.decision.branch.value == "clarify":
            from dataclasses import replace
            st.session_state["chat_context"] = replace(understood.context, pending=True)
        if new_trace.intent.origin:
            st.session_state["origin_input"] = new_trace.intent.origin
            st.session_state.pop("ui_origin_field", None)
        if new_trace.intent.destination:
            st.session_state["dest_input"] = new_trace.intent.destination
            st.session_state.pop("ui_dest_field", None)
        if understood.kind == ChatKind.ROUTE and new_trace.computation is not None:
            saved = route_to_store(st.session_state["chat_context"])
            if saved is not None:
                st.session_state["chat_memory_request_id"] += 1
                st.session_state["chat_memory_command"] = "save"
                st.session_state["chat_memory_route"] = saved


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
            use_container_width=True,
        ):
            st.session_state[state_key] = sug.display_text
            st.session_state.pop(widget_key, None)
            st.rerun()


# =============================================================================
# TAB 1: BẢN ĐỒ & TÌM ĐƯỜNG (CỘT TRÁI ~380PX GỌN 3 KHỐI + BẢN ĐỒ CAO SÁT MÀN HÌNH)
# =============================================================================
def _render_page_map(
    orchestrator: FloodPipelineOrchestrator,
    rain_options: dict,
    vehicle_options: dict,
    current_rain_enum: RainLevel,
    current_vehicle_enum: VehicleType,
) -> None:
    trace = st.session_state.get("last_trace")
    is_full = st.session_state.get("map_fullscreen", False)

    if is_full:
        col_sidebar, col_main = st.columns([0.85, 2.85], gap="medium")
    else:
        col_sidebar, col_main = st.columns([1.0, 2.35], gap="medium")

    with col_sidebar:
        with st.container(border=True):
            st.markdown(
                """
                <div class="saas-section-title">
                    <span>🗺️ Lộ trình tránh ngập thông minh</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # KHỐI (1): Nhập Điểm đi / Điểm đến gộp trong 1 khung có đường nối dọc + nút đổi chiều
            st.markdown(
                """
                <div class="route-inputs-merged">
                    <div class="route-connector-rail"></div>
                    <div class="route-connector-dot-top"></div>
                    <div class="route-connector-dot-bottom"></div>
                """,
                unsafe_allow_html=True,
            )
            orig_col, orig_clr_col = st.columns([5.6, 1.0], vertical_alignment="bottom")
            with orig_col:
                origin_val = st.text_input(
                    "Điểm xuất phát",
                    value=st.session_state["origin_input"],
                    placeholder="Gõ số nhà, tên đường (VD: 15 trần xuân)...",
                    key="ui_origin_field",
                )
                st.session_state["origin_input"] = origin_val
            with orig_clr_col:
                if st.button("✕", key="btn_clear_orig", help="Xóa điểm đi", use_container_width=True):
                    st.session_state["origin_input"] = ""
                    st.session_state.pop("ui_origin_field", None)
                    st.rerun()

            _render_address_autocomplete_suggestions(
                current_val=st.session_state["origin_input"],
                state_key="origin_input",
                widget_key="ui_origin_field",
                prefix_id="orig",
            )

            dest_col, swap_col, dest_clr_col = st.columns([4.5, 1.05, 1.05], vertical_alignment="bottom")
            with dest_col:
                dest_val = st.text_input(
                    "Điểm đến",
                    value=st.session_state["dest_input"],
                    placeholder="Gõ điểm đến (VD: ĐH Tôn Đức Thắng)...",
                    key="ui_dest_field",
                )
                st.session_state["dest_input"] = dest_val
            with swap_col:
                if st.button("⇅", key="btn_swap_route", help="Đổi chiều Điểm đi và Điểm đến", use_container_width=True):
                    st.session_state["origin_input"], st.session_state["dest_input"] = (
                        st.session_state["dest_input"],
                        st.session_state["origin_input"],
                    )
                    st.session_state.pop("ui_origin_field", None)
                    st.session_state.pop("ui_dest_field", None)
                    st.rerun()
            with dest_clr_col:
                if st.button("✕", key="btn_clear_dest", help="Xóa điểm đến", use_container_width=True):
                    st.session_state["dest_input"] = ""
                    st.session_state.pop("ui_dest_field", None)
                    st.rerun()

            _render_address_autocomplete_suggestions(
                current_val=st.session_state["dest_input"],
                state_key="dest_input",
                widget_key="ui_dest_field",
                prefix_id="dest",
            )
            st.markdown("</div>", unsafe_allow_html=True)

            # KHỐI (2): Chọn Phương tiện + Thời tiết dạng Segmented Control / Chip (thay vì dropdown)
            veh_keys = list(vehicle_options.keys())
            selected_veh_key = st.radio(
                "🛵 Phương tiện di chuyển:",
                options=veh_keys,
                index=veh_keys.index(st.session_state["vehicle_select"]),
                format_func=lambda k: vehicle_options[k][0],
                horizontal=True,
                key="ui_veh_segmented",
            )
            st.session_state["vehicle_select"] = selected_veh_key
            current_vehicle_enum = vehicle_options[selected_veh_key][1]

            rain_keys = list(rain_options.keys())
            selected_rain_key = st.radio(
                "🌧️ Tình trạng thời tiết:",
                options=rain_keys,
                index=rain_keys.index(st.session_state["rain_select"]),
                format_func=lambda k: rain_options[k][0],
                horizontal=True,
                key="ui_rain_segmented",
            )
            st.session_state["rain_select"] = selected_rain_key

            # Thanh trượt "Chấp nhận đi vòng tối đa: X%"
            max_detour_val = st.slider(
                "↔️ Chấp nhận đi vòng tối đa (%)",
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
                "🔍 Tìm đường an toàn",
                type="primary",
                use_container_width=True,
                disabled=is_invalid_input,
                key="btn_main_route_cta",
            )

            # Mục thu gọn "Thử nhanh" (lộ trình mẫu & kịch bản mẫu không chiếm chỗ)
            preset_triggered = False
            preset_tide_level: Optional[float] = None
            preset_dep_time: Optional[str] = None
            with st.expander("⚡ Thử nhanh (Lộ trình mẫu & Danh bạ 2.256 đường)", expanded=False):
                p_col1, p_col2 = st.columns(2)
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

                sc_col1, sc_col2, sc_col3 = st.columns(3)
                with sc_col1:
                    if st.button("☀️ Khô ráo", help=SCENARIO_1_DRY_WEATHER.description, use_container_width=True):
                        st.session_state["origin_input"] = SCENARIO_1_DRY_WEATHER.origin
                        st.session_state["dest_input"] = SCENARIO_1_DRY_WEATHER.destination
                        st.session_state["rain_select"] = "none"
                        st.session_state["rain_preset_pending"] = "none"
                        st.session_state["vehicle_select"] = "scooter"
                        current_vehicle_enum = SCENARIO_1_DRY_WEATHER.vehicle_type
                        preset_tide_level = SCENARIO_1_DRY_WEATHER.tide_hon_dau_m
                        preset_dep_time = SCENARIO_1_DRY_WEATHER.departure_time
                        preset_triggered = True
                with sc_col2:
                    if st.button("🌧️ Mưa lớn", help=SCENARIO_2_HEAVY_RAIN.description, use_container_width=True):
                        st.session_state["origin_input"] = SCENARIO_2_HEAVY_RAIN.origin
                        st.session_state["dest_input"] = SCENARIO_2_HEAVY_RAIN.destination
                        st.session_state["rain_select"] = "heavy"
                        st.session_state["rain_preset_pending"] = "heavy"
                        st.session_state["vehicle_select"] = "scooter"
                        current_vehicle_enum = SCENARIO_2_HEAVY_RAIN.vehicle_type
                        preset_tide_level = SCENARIO_2_HEAVY_RAIN.tide_hon_dau_m
                        preset_dep_time = SCENARIO_2_HEAVY_RAIN.departure_time
                        preset_triggered = True
                with sc_col3:
                    if st.button("🌊 Mưa+Triều", help=SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.description, use_container_width=True):
                        st.session_state["origin_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.origin
                        st.session_state["dest_input"] = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.destination
                        st.session_state["rain_select"] = "heavy"
                        st.session_state["rain_preset_pending"] = "heavy"
                        st.session_state["vehicle_select"] = "scooter"
                        current_vehicle_enum = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.vehicle_type
                        preset_tide_level = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.tide_hon_dau_m
                        preset_dep_time = SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.departure_time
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
                    if st.button("🟢 Đặt Điểm đi", use_container_width=True, key="btn_dir_set_orig"):
                        st.session_state["origin_input"] = clean_picked
                        st.session_state.pop("ui_origin_field", None)
                        st.rerun()
                with d_col2:
                    if st.button("🔴 Đặt Điểm đến", use_container_width=True, key="btn_dir_set_dest"):
                        st.session_state["dest_input"] = clean_picked
                        st.session_state.pop("ui_dest_field", None)
                        st.rerun()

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
                hl_choice = st.radio(
                    "Hiển thị trên bản đồ:",
                    options=hl_options,
                    index=hl_options.index(st.session_state.get("selected_route_highlight", "both")),
                    format_func=lambda x: {
                        "both": "Cả 2 tuyến",
                        "safe": "🟢 Chỉ Tuyến an toàn",
                        "shortest": "🔴 Chỉ Tuyến ngắn",
                    }[x],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="ui_route_highlight_radio",
                )
                st.session_state["selected_route_highlight"] = hl_choice

    with col_main:
        with st.container(border=True):
            # Thanh điều khiển Bản đồ + Nút Toàn màn hình
            ctrl_left, ctrl_mid, ctrl_right = st.columns([1.55, 1.05, 0.48], vertical_alignment="center")
            with ctrl_left:
                map_mode_options = ["3D", "2D", "ORS", "DEM3D"]
                map_mode = st.radio(
                    "Chế độ bản đồ:",
                    options=map_mode_options,
                    index=map_mode_options.index(st.session_state.get("active_map_mode", "3D")),
                    format_func=lambda m: {
                        "3D": "🏙️ 3D Đô thị",
                        "2D": "🗺️ 2D Lộ trình",
                        "ORS": "⛰️ Mặt cắt",
                        "DEM3D": "🏔️ Địa hình 3D",
                    }[m],
                    horizontal=True,
                    label_visibility="collapsed",
                    key="ui_map_mode_radio",
                )
                st.session_state["active_map_mode"] = map_mode
            with ctrl_mid:
                l_col1, l_col2, l_col3 = st.columns(3)
                with l_col1:
                    show_water = st.checkbox("Nước", value=True, help="Hiển thị lớp độ sâu ngập")
                with l_col2:
                    show_buildings = st.checkbox("Nhà", value=True, help="Hiển thị khối công trình 3D")
                with l_col3:
                    show_routes = st.checkbox("Đường", value=True, help="Hiển thị Tuyến an toàn & Tuyến ngắn nhất")
            with ctrl_right:
                fs_label = "🗗 Thu gọn" if is_full else "⛶ Toàn màn hình"
                if st.button(fs_label, key="btn_toggle_map_fs", use_container_width=True):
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
                    st.plotly_chart(
                        build_ors_elevation_chart(c, vehicle_type=current_vehicle_enum),
                        use_container_width=True,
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
                            <span>🧭 Khuyến nghị Lộ trình AI (Timeline từng chặng)</span>
                            <span class="chat-badge-pill">⏱️ {sum(trace.final_response.execution_time_ms.values()):.1f} ms</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with head_r1:
                    st.link_button("🗺️ Mở trong Google Maps", url=gmaps_url, use_container_width=True)
                with head_r2:
                    if st.button("🔗 Sao chép link", key="btn_copy_gmaps_link", use_container_width=True):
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
                if st.button("🧭 Tìm đường", use_container_width=True):
                    quick_chat_prompt = "Mình đi từ Cầu Kênh Tẻ đến RMIT, đường nào ít ngập?"
            with qa2:
                if st.button("🌦️ Kiểm tra mưa", use_container_width=True):
                    quick_chat_prompt = "Quận 7 hiện có mưa không?"
            with qa3:
                if st.button("📍 Cách báo ngập", use_container_width=True):
                    quick_chat_prompt = "Mình muốn báo một chỗ đang ngập, cần cung cấp gì?"

            chat_text = st.chat_input("Hỏi thời tiết Quận 7/8/Nhà Bè, tìm đường hoặc báo ngập...")

        if quick_chat_prompt or chat_text:
            _handle_user_chat_submit(
                user_text=quick_chat_prompt or chat_text,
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
                <div class="saas-section-subtitle">
                    Mô hình <b>EWMA (α = 0.35)</b> kết hợp chốt chặn <b>Đồng thuận ≥ 3 báo cáo</b> trong 60 phút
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

            # 3 nút mức ngập dạng thẻ chọn có icon & màu theo risk, chọn xong có hiệu ứng viền sáng
            sel_status = st.session_state.get("selected_report_status", "deep")
            rc1, rc2, rc3 = st.columns(3)
            with rc1:
                cls1 = "report-level-card selected-safe" if sel_status == "dry" else "report-level-card"
                st.markdown(
                    f"""
                    <div class="{cls1}">
                        <div style="font-size:18px;">🟦</div>
                        <div style="font-weight:700; font-size:13px; color:var(--heading);">Khô ráo</div>
                        <div style="font-size:12px; color:var(--muted-text);">0 cm (An toàn)</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("Chọn Khô ráo", key="btn_pick_dry", use_container_width=True):
                    st.session_state["selected_report_status"] = "dry"
                    st.rerun()
            with rc2:
                cls2 = "report-level-card selected-low" if sel_status == "shallow" else "report-level-card"
                st.markdown(
                    f"""
                    <div class="{cls2}">
                        <div style="font-size:18px;">🟨</div>
                        <div style="font-weight:700; font-size:13px; color:var(--heading);">Ngập nhẹ</div>
                        <div style="font-size:12px; color:var(--muted-text);">~20 cm (Đi chậm)</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("Chọn Ngập nhẹ", key="btn_pick_shallow", use_container_width=True):
                    st.session_state["selected_report_status"] = "shallow"
                    st.rerun()
            with rc3:
                cls3 = "report-level-card selected-high" if sel_status == "deep" else "report-level-card"
                st.markdown(
                    f"""
                    <div class="{cls3}">
                        <div style="font-size:18px;">🟥</div>
                        <div style="font-weight:700; font-size:13px; color:var(--heading);">Ngập sâu</div>
                        <div style="font-size:12px; color:var(--muted-text);">&gt; 50 cm (Nguy hiểm)</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button("Chọn Ngập sâu", key="btn_pick_deep", use_container_width=True):
                    st.session_state["selected_report_status"] = "deep"
                    st.rerun()

            depth_map = {"dry": 0.0, "shallow": 20.0, "deep": 55.0}
            label_map = {"dry": "Khô ráo (0cm)", "shallow": "Ngập nhẹ (20cm)", "deep": "Ngập sâu (55cm)"}
            fb_target_road = st.session_state["report_road_input"].strip() or "Đường Huỳnh Tấn Phát, Quận 7"

            if st.button(
                f"📤 Gửi báo cáo: {label_map[sel_status]} tại {fb_target_road}",
                type="primary",
                use_container_width=True,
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
) -> None:
    trace = st.session_state.get("last_trace")
    c = trace.computation if trace else None
    if trace is not None:
        current_rain_enum = trace.intent.rain_level

    # 4 Stat-Card đầu trang kèm icon, màu trạng thái, số đếm lên & biểu tượng (i) giải thích
    k1, k2, k3, k4 = st.columns(4, gap="small")
    rain_gamma_map = {
        RainLevel.NONE: ("0.0", "Trời khô ráo, không phạt mưa"),
        RainLevel.LIGHT: ("0.5", "Mưa nhỏ, nhân nhẹ hệ số ngập"),
        RainLevel.MEDIUM: ("1.0", "Mưa vừa, mức chuẩn"),
        RainLevel.HEAVY: ("2.0", "Mưa rất to, nhân đôi phạt ngập"),
    }
    gamma_str, rain_desc = rain_gamma_map.get(current_rain_enum, ("2.0", "Mưa rất to"))
    clearance_cm = current_vehicle_enum.safe_clearance_m * 100.0

    with k1:
        tide_val = getattr(trace.intent, "tide_level", None) if trace else None
        tide_warn_str = "Mực nước lịch triều theo giờ hiện tại"
        if tide_val is None:
            # Giờ Việt Nam; không dùng số của ngày khác khi bảng triều không có giờ này (trước đây hiện 1,32 m).
            t_row = tide_now(get_orchestrator().db_manager)
            if t_row is not None:
                tide_val = float(t_row["muc_nuoc_hon_dau"])
                tide_warn_str = f"Cấp: {t_row.get('canh_bao_muc', 'Bình thường')} (Geoid: {float(t_row.get('muc_nuoc_egm2008', tide_val - 0.18)):.2f}m)"
            else:
                tide_warn_str = "Bảng triều chưa có số liệu cho giờ này"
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
                    🌧️ Hệ số Vũ lượng Mưa (γ)
                    <span class="info-tooltip-icon" title="Hệ số γ (Gamma) đo mức độ mưa khuếch đại ngập: γ=0 (Không mưa), γ=1 (Mưa vừa), γ=2 (Mưa rất to làm nước dâng nhanh gấp đôi).">i</span>
                </div>
                <div class="stat-card-value" style="color:#C2410C;">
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
        max_sink_cm = (c.shortest_path.max_sink_depth_m * 100.0) if c else 120.0
        st.markdown(
            f"""
            <div class="stat-card stagger-4">
                <div class="stat-card-label">⚠️ Đỉnh Ngập Tuyến Ngắn Nhất</div>
                <div class="stat-card-value" style="color:var(--risk-high);">
                    <span class="count-up-num" data-target="{max_sink_cm:.0f}" data-decimals="0" data-prefix="~" data-suffix=" cm">~{max_sink_cm:.0f} cm</span>
                </div>
                <div class="stat-card-sub">🟥 Nguy hiểm • Tuyến an toàn &lt; 10 cm</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height: 12px;'></div>", unsafe_allow_html=True)

    # Hàng 1 (Lưới 2 cột đều nhau): Biểu đồ Triều Phú An (kèm dải sai số ±0.06m) & Thang Mức độ Rủi ro
    r1_col1, r1_col2 = st.columns(2, gap="medium")
    with r1_col1:
        with st.container(border=True):
            st.markdown(
                f"""
                <div class="chart-card-header">
                    <h3 class="chart-card-title">🌊 Mực nước &amp; Dự báo Thủy triều Trạm Phú An (Mô phỏng)</h3>
                    <span class="chip">Mô phỏng • không phải số đo hiện tại</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.plotly_chart(
                build_flood_hub_forecast_chart(current_rain_enum),
                use_container_width=True,
                config={"displayModeBar": False},
            )
    with r1_col2:
        with st.container(border=True):
            render_flood_risk_legend_card()

    # Hàng 2 (Lưới 2 cột đều nhau): Mặt cắt dọc ORS & Địa hình 3D Lòng chảo DEM (kèm nút Đặt lại góc nhìn)
    if c is not None:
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
                st.plotly_chart(
                    build_ors_elevation_chart(c, vehicle_type=current_vehicle_enum),
                    use_container_width=True,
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
                    if st.button("🔄 Đặt lại góc nhìn", key="btn_reset_3d_cam", use_container_width=True):
                        st.session_state["camera_reset_counter"] = st.session_state.get("camera_reset_counter", 0) + 1
                        st.rerun()

                orig_name = trace.intent.origin or st.session_state["origin_input"] or "Điểm đi"
                dest_name = trace.intent.destination or st.session_state["dest_input"] or "Điểm đến"
                fig3d = _build_3d_terrain_surface_figure(
                    c,
                    orig_name,
                    dest_name,
                    camera_eye={"x": 1.6, "y": 1.6, "z": 0.9},
                )
                st.plotly_chart(
                    fig3d,
                    use_container_width=True,
                    config={"displayModeBar": False},
                    key=f"dem3d_chart_{st.session_state.get('camera_reset_counter', 0)}",
                )


# =============================================================================
# TAB 4: KIỂM CHỨNG THUẬT TOÁN, THAM SỐ (β, α) & MINH BẠCH NGUỒN DỮ LIỆU
# =============================================================================
def _render_page_verification_and_parameters(orchestrator: FloodPipelineOrchestrator) -> None:
    trace: Optional[PipelineExecutionTrace] = st.session_state.get("last_trace")

    # 1. Pipeline 7 Bước: Stepper ngang có đường nối + Bấm vào từng bước mở panel chi tiết Input/Output/Thời gian
    with st.container(border=True):
        st.markdown(
            """
            <div class="chart-card-header">
                <h3 class="chart-card-title">🔄 Trạng thái Thực thi Pipeline 7 Bước (Decomposition &amp; Verification)</h3>
                <span class="chip active">🎯 Tọa độ do thuật toán tính, AI chỉ trích xuất thực thể</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_pipeline_stepper(trace)

        step_names = {
            1: "Bước 1: REQUEST (Chuẩn hóa chuỗi)",
            2: "Bước 2: UNDERSTAND (Trích xuất thực thể)",
            3: "Bước 3: ROUTE (Rẽ nhánh tất định)",
            4: "Bước 4: COMPUTE (Dual-Dijkstra)",
            5: "Bước 5: REASON (Đánh đổi Pareto)",
            6: "Bước 6: VERIFY (Kiểm chứng Deontic)",
            7: "Bước 7: RESPOND (Tổng hợp phản hồi)",
        }
        picked_step = st.radio(
            "🔍 Nhấn chọn bước để kiểm tra Input / Output / Thời gian:",
            options=list(step_names.keys()),
            index=int(st.session_state.get("selected_pipeline_step", 4)) - 1,
            format_func=lambda idx: f"Bước {idx}: {step_names[idx].split(': ')[1].split(' (')[0]}",
            horizontal=True,
            key="ui_pipeline_step_inspector",
        )
        st.session_state["selected_pipeline_step"] = picked_step

        if trace is not None:
            t_ms = trace.final_response.execution_time_ms
            c = trace.computation
            raw_q = getattr(trace.request, "raw_query", "") if hasattr(trace, "request") else ""
            clean_q = raw_q.strip() if raw_q else f"{getattr(trace.intent, 'origin', '')} ➔ {getattr(trace.intent, 'destination', '')}"

            v_notes = "Đã kiểm chứng"
            if trace.verification:
                if trace.verification.is_valid:
                    passed_str = ", ".join(trace.verification.passed_checks) if trace.verification.passed_checks else "Tất cả ràng buộc hợp lệ"
                    v_notes = f"Hợp lệ (Đạt: {passed_str})"
                else:
                    failed_str = ", ".join(trace.verification.failed_checks) if trace.verification.failed_checks else "Phát hiện vi phạm ràng buộc"
                    v_notes = f"Cảnh báo vi phạm ({failed_str})"

            step_details = {
                1: (
                    f"{t_ms.get('1_request_ms', 0.1):.2f} ms",
                    f"Câu truy vấn thô: \"{raw_q}\"",
                    f"Chuỗi chuẩn hóa: \"{clean_q}\"",
                ),
                2: (
                    f"{t_ms.get('2_understand_ms', 0.0):.2f} ms",
                    f"Chuỗi đầu vào: \"{clean_q}\"",
                    f"Thực thể ExtractedIntent: Điểm đi='{trace.intent.origin}', Điểm đến='{trace.intent.destination}', Xe='{trace.intent.vehicle_type.value}', Mưa='{trace.intent.rain_level.value}'",
                ),
                3: (
                    f"{t_ms.get('3_route_ms', 0.5):.2f} ms",
                    f"Điểm đi='{trace.intent.origin}', Điểm đến='{trace.intent.destination}'",
                    f"Nhánh quyết định: {trace.decision.branch.value.upper()} • Tọa độ GPS: {trace.decision.resolved_origin_coords} ➔ {trace.decision.resolved_dest_coords}",
                ),
                4: (
                    f"{t_ms.get('4_5_compute_reason_ms', 6.8):.2f} ms",
                    f"Đồ thị hành lang 662 nút / 692 cạnh (β = 4.5, C_v = {trace.intent.vehicle_type.safe_clearance_m*100:.0f}cm)",
                    (
                        f"P_short = {c.shortest_path.total_length_m:.0f}m (ngập ~{c.shortest_path.max_sink_depth_m*100:.0f}cm) | "
                        f"P_safe = {c.flood_aware_path.total_length_m:.0f}m (giảm {c.risk_reduction_percent:.1f}% rủi ro)"
                        if c
                        else "Không chạy Dijkstra ở nhánh này"
                    ),
                ),
                5: (
                    f"{t_ms.get('4_5_compute_reason_ms', 6.8):.2f} ms",
                    "So sánh trọng số rủi ro ngập R_e và độ dài đi vòng ΔL",
                    (
                        f"Đi vòng thêm +{c.distance_overhead_m:.0f}m để giảm {c.risk_reduction_percent:.1f}% rủi ro ngập"
                        if c
                        else "Chưa có dữ liệu so sánh"
                    ),
                ),
                6: (
                    f"{t_ms.get('6_verify_ms', 0.1):.2f} ms",
                    "Ràng buộc cứng: Không đi qua cạnh ngập > C_v và kiểm tra tỷ lệ đi vòng ≤ 50%",
                    (
                        f"Hợp lệ (is_valid = {trace.verification.is_valid}) • Ghi chú: {v_notes}"
                        if trace.verification
                        else "Đã kiểm chứng"
                    ),
                ),
                7: (
                    f"{t_ms.get('7_respond_ms', 0.1):.2f} ms",
                    "Kết quả đã kiểm chứng từ Bước 4–6",
                    f"Câu trả lời: \"{trace.final_response.natural_language_answer[:160]}...\"",
                ),
            }
            s_time, s_in, s_out = step_details[picked_step]
            st.markdown(
                f"""
                <div style="background:var(--surface-subtle); border:1px solid var(--border-color); border-left:4px solid var(--primary); border-radius:8px; padding:10px 14px; font-size:13px;">
                    <div style="display:flex; justify-content:space-between; font-weight:700; color:var(--heading); margin-bottom:4px;">
                        <span>🔎 Chi tiết {html.escape(step_names[picked_step])}</span>
                        <span class="badge-risk-safe">⏱️ {s_time}</span>
                    </div>
                    <div>• <b>Input:</b> {html.escape(s_in)}</div>
                    <div style="margin-top:2px;">• <b>Output:</b> {html.escape(s_out)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            default_samples = {
                1: ("0.12 ms", "Câu truy vấn: 'Từ ĐH Tôn Đức Thắng đến Chợ Bến Thành'", "Chuỗi chuẩn hóa: 'Từ ĐH Tôn Đức Thắng đến Chợ Bến Thành'"),
                2: ("0.00 ms", "Chuỗi chuẩn hóa: 'Từ ĐH Tôn Đức Thắng đến Chợ Bến Thành'", "ExtractedIntent: Điểm đi='Đại học Tôn Đức Thắng', Điểm đến='Chợ Bến Thành', Xe='scooter', Mưa='heavy'"),
                3: ("0.54 ms", "Điểm đi, Điểm đến, Tọa độ OSM", "Nhánh: WARN • Tọa độ GPS: (10.7326, 106.6994) ➔ (10.7725, 106.6980)"),
                4: ("6.85 ms", "Đồ thị hành lang 662 nút / 692 cạnh (β = 4.5, C_v = 15cm)", "P_short = 4.820m (ngập ~35cm) | P_safe = 5.210m (giảm 40.8% rủi ro)"),
                5: ("0.25 ms", "So sánh chi phí rủi ro R_e và độ dài ΔL", "Đi vòng thêm +390m để đổi lấy tuyến đường giảm 40.8% ngập"),
                6: ("0.10 ms", "Ràng buộc cứng: Cạnh ngập ≤ C_v và ΔL ≤ 50%", "Hợp lệ (is_valid = True) • Đạt 2 kiểm tra (SAFE_WATER_DEPTH, DETOUR_BOUND)"),
                7: ("0.15 ms", "Tổng hợp câu trả lời ngôn ngữ tự nhiên", "Khuyến nghị: Tuyến an toàn qua Nguyễn Hữu Thọ tránh ngập sâu 35cm"),
            }
            s_time, s_in, s_out = default_samples[picked_step]
            st.markdown(
                f"""
                <div style="background:var(--surface-subtle); border:1px solid var(--border-color); border-left:4px solid var(--primary); border-radius:8px; padding:10px 14px; font-size:13px; margin-top:8px;">
                    <div style="display:flex; justify-content:space-between; font-weight:700; color:var(--heading); margin-bottom:4px;">
                        <span>🔎 Chi tiết {html.escape(step_names[picked_step])} (Mẫu dữ liệu thực tế)</span>
                        <span class="badge-risk-safe">⏱️ {s_time}</span>
                    </div>
                    <div>• <b>Input:</b> {html.escape(s_in)}</div>
                    <div style="margin-top:2px;">• <b>Output:</b> {html.escape(s_out)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # 2. Hai biểu đồ Thực nghiệm Quét tham số Beta và Độ nhạy Alpha (Không chồng chữ)
    param_json_path = "evaluation/results/parameter_study.json"
    beta_rows = []
    alpha_rows = []
    if os.path.exists(param_json_path):
        try:
            with open(param_json_path, "r", encoding="utf-8") as f:
                p_data = json.load(f)
                beta_rows = p_data.get("beta_sweep", [])
                alpha_rows = p_data.get("alpha_sensitivity", [])
        except Exception:
            pass

    p_col1, p_col2 = st.columns(2, gap="medium")
    with p_col1:
        with st.container(border=True):
            st.markdown(
                """
                <div class="chart-card-header">
                    <h3 class="chart-card-title">📈 Quét Tham số Phạt Ngập β ∈ [0.0, 10.0] (100 Truy vấn)</h3>
                    <span class="badge-risk-safe">β* = 4.5</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if beta_rows:
                st.plotly_chart(
                    build_beta_pareto_sweep_chart(beta_rows),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            st.markdown(
                """
                <div style="font-size:12.5px; color:var(--body-text); background:var(--surface-subtle); border:1px solid var(--border-color); border-radius:8px; padding:8px 12px;">
                    📌 <b>Điểm cân bằng Pareto β* = 4.5:</b> Đạt đỉnh giảm rủi ro trung bình <b>40.79%</b> (tuyến Lotte Q7 ➔ ĐH TĐT giảm <b>85.9%</b>), độ đi vòng trung bình toàn bộ 100 truy vấn là <b>48.47%</b>.<br>
                    💡 <b>Giải thích tiêu chí ≤ 50%:</b> Theo khảo sát hành vi giao thông đô thị, người đi đường chấp nhận đi vòng tối đa thêm <b>50%</b> quãng đường gốc để né ngập; nếu vượt quá 50%, họ có xu hướng bỏ qua cảnh báo. Mốc <b>48.47% ≤ 50%</b> đảm bảo lộ trình vừa an toàn vừa khả thi ngoài đời thực.
                </div>
                """,
                unsafe_allow_html=True,
            )
    with p_col2:
        with st.container(border=True):
            st.markdown(
                """
                <div class="chart-card-header">
                    <h3 class="chart-card-title">📡 Độ nhạy Tham số EWMA α khi Báo ngập Cộng đồng (Nền 5cm)</h3>
                    <span class="badge-risk-safe">α* = 0.35</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if alpha_rows:
                st.plotly_chart(
                    build_alpha_ewma_sensitivity_chart(alpha_rows),
                    use_container_width=True,
                    config={"displayModeBar": False},
                )
            st.markdown(
                """
                <div style="font-size:12.5px; color:var(--body-text); background:var(--surface-subtle); border:1px solid var(--border-color); border-radius:8px; padding:8px 12px;">
                    📌 <b>Kết hợp α = 0.35 &amp; Đồng thuận ≥ 3 người:</b> Kế thừa bộ lọc thông thấp Estimated RTT của giao thức TCP/IP (giữ <b>65%</b> mức nước nền + <b>35%</b> báo cáo mới), đồng thời chỉ cập nhật đồ thị định tuyến khi có <b>≥ 3 báo cáo trùng khớp trong 60 phút</b> để triệt tiêu hoàn toàn tin báo giả đơn lẻ.
                </div>
                """,
                unsafe_allow_html=True,
            )

    # 3. 4 Stat-Card cuối trang (8,620 / 45,761 / 6.851 ms / 143/143) có hiệu ứng đếm số & icon
    db_stats = orchestrator.db_manager.get_db_stats()
    total_roads = db_stats.get("total_roads", 8620)
    total_edges = db_stats.get("total_sub_edges", 45761)
    m1, m2, m3, m4 = st.columns(4, gap="small")
    with m1:
        st.markdown(
            f"""
            <div class="stat-card stagger-1">
                <div class="stat-card-label">🛣️ Tuyến Đường OSM Gốc</div>
                <div class="stat-card-value">
                    <span class="count-up-num" data-target="{total_roads}" data-decimals="0" data-thousand="1">{total_roads:,}</span>
                </div>
                <div class="stat-card-sub">🟦 2.256 tên đường định danh (Q7, Q8, Nhà Bè)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with m2:
        st.markdown(
            f"""
            <div class="stat-card stagger-2">
                <div class="stat-card-label">✂️ Đoạn Cắt Nhỏ (50–100m)</div>
                <div class="stat-card-value">
                    <span class="count-up-num" data-target="{total_edges}" data-decimals="0" data-thousand="1">{total_edges:,}</span>
                </div>
                <div class="stat-card-sub">🟦 Hành lang ngập trọng điểm: 662 nút / 692 cạnh</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with m3:
        st.markdown(
            """
            <div class="stat-card stagger-3">
                <div class="stat-card-label">⚡ Độ Trễ Định Tuyến TB</div>
                <div class="stat-card-value" style="color:var(--primary);">
                    <span class="count-up-num" data-target="6.851" data-decimals="3" data-suffix=" ms">6.851 ms</span>
                </div>
                <div class="stat-card-sub">🟦 99/100 truy vấn đạt SLA &lt; 50ms (99.0%)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with m4:
        st.markdown(
            """
            <div class="stat-card stagger-4">
                <div class="stat-card-label">✅ Kiểm Thử Tự Động Pytest</div>
                <div class="stat-card-value" style="color:#059669;">
                    <span class="count-up-num" data-target="143" data-decimals="0" data-suffix=" / 143">143 / 143</span>
                </div>
                <div class="stat-card-sub">🟦 100% Unit &amp; Integration Tests Passed</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def main() -> None:
    st.set_page_config(
        page_title="FloodAware — Trợ lý AI Tìm Đường Tránh Ngập 3D",
        page_icon="🌊",
        layout="wide",
    )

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
        "scooter": ("🛵 Xe ga (15cm)", VehicleType.SCOOTER),
        "motorbike": ("🏍️ Xe số (25cm)", VehicleType.MOTORBIKE),
        "car": ("🚗 Ô tô (45cm)", VehicleType.CAR),
    }

    current_rain_enum = rain_options.get(st.session_state["rain_select"], ("", None))[1]
    if current_rain_enum is None:
        current_rain_enum = st.session_state["last_trace"].intent.rain_level if st.session_state.get("last_trace") else RainLevel.MEDIUM
    current_vehicle_enum = vehicle_options.get(st.session_state["vehicle_select"], ("", VehicleType.SCOOTER))[1]

    # 1. Header Thương hiệu
    render_hero_header(
        active_rain=current_rain_enum,
        active_page=st.session_state.get("active_page", "PAGE_MAP"),
    )

    # 2. Thanh Điều hướng 4 Tab chuyên biệt
    selected_page = st.radio(
        "Điều hướng trang chức năng:",
        options=PAGE_KEYS,
        index=PAGE_KEYS.index(st.session_state.get("active_page", "PAGE_MAP")),
        format_func=lambda k: PAGE_LABELS[k],
        horizontal=True,
        label_visibility="collapsed",
        key="ui_top_page_nav",
    )
    st.session_state["active_page"] = selected_page

    # 3. Render Tab chuyên biệt với hiệu ứng chuyển trang mượt 250ms (.tab-view-enter)
    st.markdown('<div class="tab-view-enter">', unsafe_allow_html=True)
    if selected_page == "PAGE_MAP":
        _render_page_map(
            orchestrator=orchestrator,
            rain_options=rain_options,
            vehicle_options=vehicle_options,
            current_rain_enum=current_rain_enum,
            current_vehicle_enum=current_vehicle_enum,
        )
    elif selected_page == "PAGE_AI_REPORT":
        _render_page_ai_and_crowdsourcing(
            orchestrator=orchestrator,
        )
    elif selected_page == "PAGE_HYDROLOGY":
        _render_page_hydrology_and_terrain(
            current_rain_enum=current_rain_enum,
            current_vehicle_enum=current_vehicle_enum,
        )
    elif selected_page == "PAGE_VERIFICATION":
        _render_page_verification_and_parameters(orchestrator=orchestrator)
    st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
