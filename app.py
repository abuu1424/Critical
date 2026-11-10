"""
app.py
FloodAware — AI-Powered Flood-Aware Route Assistant
Nền tảng hỗ trợ tìm đường tránh ngập tại TP. Hồ Chí Minh (Quận 7, Quận 8 và Nhà Bè).
Thiết kế theo tiêu chuẩn Modern GIS SaaS / Smart City Platform:
- `src/orchestrator/pipeline_orchestrator.py`: Bộ điều phối Pipeline 7 bước (Backend Core).
- `src/ui/clean_layout.py`: Bố cục gọn (thẻ kết quả, bản đồ 2D, mặt cắt dọc, chú giải) — Phạm Thành Lâm.
- `src/ui/liquid_glass_theme.py`: Design System cũ (giữ lại cho các hàm tương thích ngược).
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
import streamlit.components.v1 as st_components

from src.ui.clean_layout import (
    CLEAN_CSS,
    DISCLAIMER,
    PLOTLY_CONFIG,
    RAIN_LABEL,
    VEHICLE_LABEL,
    build_area_map,
    build_profile_figure,
    build_route_map_2d,
    decision_card_html,
    escape_markdown_dollars,
    header_html,
    intro_card_html,
    legend_html,
    map_html,
    map_legend_items,
    profile_legend_items,
    route_card_html,
)
from src.ui.maps import render_3d_map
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


# =============================================================================
# GIAO DIỆN (bản gọn — Phạm Thành Lâm, 10/11/2026)
# Cột trái: NHẬP (tab Tìm đường / tab Trợ lý AI). Cột phải: XEM (thẻ kết quả + 1 khu vực hiển thị).
# Cài đặt AI & thông tin kỹ thuật dồn xuống cuối trang.
# =============================================================================

RAIN_OPTIONS = {
    "heavy": RainLevel.HEAVY,
    "medium": RainLevel.MEDIUM,
    "light": RainLevel.LIGHT,
    "none": RainLevel.NONE,
}
VEHICLE_OPTIONS = {
    "scooter": VehicleType.SCOOTER,
    "motorbike": VehicleType.MOTORBIKE,
    "car": VehicleType.CAR,
}
SCENARIOS = {
    "dry": ("Khô ráo", SCENARIO_1_DRY_WEATHER, "none"),
    "rain": ("Mưa lớn", SCENARIO_2_HEAVY_RAIN, "heavy"),
    "tide": ("Mưa + triều", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE, "heavy"),
}
QUICK_PROMPTS = {
    "status": ("Hôm nay ngập thế nào?", "Xin chào, hôm nay tình hình thời tiết và ngập ở Quận 7 thế nào?"),
    "report": ("Báo ngập Huỳnh Tấn Phát", "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu chết máy!"),
}
FEEDBACK_OPTIONS = {
    "dry": ("Khô ráo", 0.0),
    "shallow": ("Ngập nửa bánh", 20.0),
    "deep": ("Ngập chết máy", 55.0),
}
VIEW_OPTIONS = {"2D": "Bản đồ 2D", "3D": "Bản đồ 3D", "PROFILE": "Mặt cắt dọc", "TIDE": "Thủy triều"}
AREA_LANDMARKS = [
    ("Lotte Mart Quận 7", (10.7420, 106.7012)),
    ("ĐH Tôn Đức Thắng", (10.7325, 106.6992)),
    ("ĐH RMIT", (10.7295, 106.6945)),
    ("Crescent Mall", (10.7290, 106.7215)),
    ("Cầu Kênh Tẻ", (10.7485, 106.7018)),
    ("Cầu Phú Mỹ", (10.7412, 106.7425)),
]


def _on_pick_scenario() -> None:
    key = st.session_state.get("ui_scenario_pick")
    if key:
        st.session_state["pending_scenario"] = key
    st.session_state["ui_scenario_pick"] = None


def _on_pick_quick_prompt() -> None:
    key = st.session_state.get("ui_quick_prompt")
    if key:
        st.session_state["pending_chat"] = QUICK_PROMPTS[key][1]
    st.session_state["ui_quick_prompt"] = None


def _swap_endpoints() -> None:
    st.session_state["origin_input"], st.session_state["dest_input"] = (
        st.session_state["dest_input"],
        st.session_state["origin_input"],
    )
    st.session_state.pop("ui_origin_field", None)
    st.session_state.pop("ui_dest_field", None)


def _render_search_tab() -> bool:
    """Form tìm đường. Trả về True nếu người dùng bấm Tìm đường."""
    origin_val = st.text_input(
        "Điểm đi",
        value=st.session_state["origin_input"],
        placeholder="Ví dụ: Lotte Mart Quận 7",
        key="ui_origin_field",
    )
    st.session_state["origin_input"] = origin_val
    dest_val = st.text_input(
        "Điểm đến",
        value=st.session_state["dest_input"],
        placeholder="Ví dụ: ĐH Tôn Đức Thắng",
        key="ui_dest_field",
    )
    st.session_state["dest_input"] = dest_val
    st.button("⇅ Đổi chiều đi và đến", key="btn_swap_route", type="tertiary", on_click=_swap_endpoints)

    v_col, w_col = st.columns(2)
    veh_keys = list(VEHICLE_OPTIONS)
    st.session_state["vehicle_select"] = v_col.selectbox(
        "Phương tiện",
        options=veh_keys,
        index=veh_keys.index(st.session_state["vehicle_select"]),
        format_func=lambda k: VEHICLE_LABEL[VEHICLE_OPTIONS[k]],
        help="Ngưỡng ngập an toàn: xe tay ga 15 cm, xe số 25 cm, ô tô 45 cm.",
    )
    rain_keys = list(RAIN_OPTIONS)
    st.session_state["rain_select"] = w_col.selectbox(
        "Thời tiết",
        options=rain_keys,
        index=rain_keys.index(st.session_state["rain_select"]),
        format_func=lambda k: RAIN_LABEL[RAIN_OPTIONS[k]],
    )

    invalid = not (st.session_state["origin_input"].strip() and st.session_state["dest_input"].strip())
    clicked = st.button("Tìm đường", type="primary", width="stretch", disabled=invalid)
    st.pills(
        "Thử nhanh",
        options=list(SCENARIOS),
        format_func=lambda k: SCENARIOS[k][0],
        key="ui_scenario_pick",
        on_change=_on_pick_scenario,
        selection_mode="single",
    )
    return clicked


def _render_chat_tab() -> Optional[str]:
    """Khung trợ lý AI. Trả về câu hỏi mới (nếu có)."""
    with st.container(height=420, border=False):
        for msg in st.session_state["chat_messages"]:
            with st.chat_message(msg.role):
                st.markdown(escape_markdown_dollars(msg.content))
                if msg.role == "assistant" and msg.badge:
                    st.caption(msg.badge)
    st.pills(
        "Gợi ý",
        options=list(QUICK_PROMPTS),
        format_func=lambda k: QUICK_PROMPTS[k][0],
        key="ui_quick_prompt",
        on_change=_on_pick_quick_prompt,
        selection_mode="single",
        label_visibility="collapsed",
    )
    return st.chat_input("Hỏi về tuyến đường hoặc báo ngập…")


def _render_result_view(trace, vehicle: VehicleType, rain: RainLevel) -> None:
    """Một khu vực hiển thị duy nhất; chỉ vẽ chế độ đang chọn."""
    view = st.segmented_control(
        "Chế độ hiển thị",
        options=list(VIEW_OPTIONS),
        format_func=lambda k: VIEW_OPTIONS[k],
        key="ui_view",
        selection_mode="single",
        required=True,
        label_visibility="collapsed",
    ) or "2D"
    c = trace.computation if trace else None
    orig_coords = trace.decision.resolved_origin_coords if trace else None
    dest_coords = trace.decision.resolved_dest_coords if trace else None
    orig_name = (trace.intent.origin if trace else None) or st.session_state["origin_input"] or "Điểm đi"
    dest_name = (trace.intent.destination if trace else None) or st.session_state["dest_input"] or "Điểm đến"

    if view == "TIDE":
        st.caption("Trạm đo Phú An (sông Sài Gòn)")
        st.plotly_chart(build_flood_hub_forecast_chart(rain), width="stretch", config=PLOTLY_CONFIG)
        return

    if c is None or orig_coords is None or dest_coords is None:
        st_components.html(map_html(build_area_map(AREA_LANDMARKS)), height=460)
        st.caption("Khu vực hỗ trợ: Quận 7, Quận 8 và Nhà Bè. Chọn “Tìm đường” để xem tuyến.")
        return

    if view == "2D":
        st.markdown(legend_html(map_legend_items(vehicle)), unsafe_allow_html=True)
        m = build_route_map_2d(c, orig_coords, dest_coords, orig_name, dest_name, vehicle)
        st_components.html(map_html(m), height=470)
    elif view == "PROFILE":
        st.markdown(legend_html(profile_legend_items(vehicle)), unsafe_allow_html=True)
        st.plotly_chart(build_profile_figure(c, vehicle), width="stretch", config=PLOTLY_CONFIG)
        st.caption("Rê chuột lên biểu đồ để xem cao độ mặt đất và độ ngập của cả hai tuyến tại cùng một điểm.")
    else:
        kind_col, l1, l2, l3 = st.columns([1.6, 1, 1, 1])
        kind = kind_col.radio(
            "Kiểu 3D", ["city", "terrain"], horizontal=True, label_visibility="collapsed",
            format_func=lambda k: {"city": "Đô thị", "terrain": "Địa hình"}[k], key="ui_3d_kind",
        )
        show_water = l1.checkbox("Mực nước", value=True)
        show_buildings = l2.checkbox("Tòa nhà", value=True)
        show_routes = l3.checkbox("Tuyến đường", value=True)
        render_3d_map(
            computation=c,
            orig_coords=orig_coords,
            dest_coords=dest_coords,
            origin_name=orig_name,
            dest_name=dest_name,
            show_water=show_water,
            show_buildings=show_buildings,
            show_routes=show_routes,
            selected_route="both",
            terrain_mode=(kind == "terrain"),
        )


def _render_feedback(orchestrator: FloodPipelineOrchestrator, trace) -> None:
    """Ba nút phản hồi nhanh sau chuyến đi -> bảng user_feedback (SQLite) qua orchestrator."""
    key = f"ui_feedback_{id(trace)}"
    done = st.session_state.get("feedback_done", {}).get(key)
    if done:
        st.caption(f"Đã gửi phản hồi “{FEEDBACK_OPTIONS[done][0]}”. Cảm ơn bạn.")
        return

    def _send() -> None:
        choice = st.session_state.get(key)
        if not choice:
            return
        road = st.session_state.get("origin_input", "").strip() or "Đường Nguyễn Hữu Thọ"
        res = orchestrator.record_community_feedback(
            edge_or_road_name=road,
            reported_status=choice,
            water_depth_cm=FEEDBACK_OPTIONS[choice][1],
        )
        st.session_state.setdefault("feedback_done", {})[key] = choice
        st.session_state["pending_toast"] = f"Đã ghi phản hồi #{res.get('feedback_id')} vào bảng user_feedback."

    st.pills(
        "Sau chuyến đi, đường thực tế thế nào?",
        options=list(FEEDBACK_OPTIONS),
        format_func=lambda k: FEEDBACK_OPTIONS[k][0],
        key=key,
        on_change=_send,
        selection_mode="single",
    )


def _render_settings(trace) -> None:
    """Cài đặt AI và thông tin kỹ thuật: gom vào một mục thu gọn ở cuối trang."""
    with st.expander("Cài đặt AI và thông tin kỹ thuật"):
        a_col, b_col = st.columns(2)
        model_keys = list(SUPPORTED_MODELS.keys())
        active_m = st.session_state.get("ai_model_choice", "auto")
        chosen = a_col.selectbox(
            "Mô hình AI",
            options=model_keys,
            index=model_keys.index(active_m) if active_m in model_keys else 0,
            format_func=lambda k: SUPPORTED_MODELS[k],
            key="ui_ai_model_selector",
        )
        st.session_state["ai_model_choice"] = chosen
        groq = b_col.text_input(
            "Groq API key (tùy chọn)",
            value=st.session_state.get("groq_api_key", ""),
            type="password",
            key="ui_groq_api_key_field",
            help="Hệ thống tự chuyển sang mô hình khác khi gặp lỗi quota hoặc mất mạng.",
        )
        st.session_state["groq_api_key"] = groq
        st.session_state["force_offline_mode"] = a_col.checkbox(
            "Chế độ offline (dùng luật cố định, không gọi AI)",
            value=st.session_state.get("force_offline_mode", False),
        )
        if b_col.button("Làm mới phiên làm việc"):
            for k in ["chat_messages", "last_trace"]:
                st.session_state.pop(k, None)
            st.rerun()

        if trace is not None:
            st.markdown("**Pipeline 7 bước**")
            steps = trace.final_response.execution_time_ms or {}
            st.dataframe(
                [{"Bước": k, "Thời gian (ms)": round(v, 1)} for k, v in steps.items()],
                hide_index=True,
                width="stretch",
            )
            st.caption(
                f"Nhánh: {trace.decision.branch.value.upper()} · Nguồn bóc tách: {trace.intent.extraction_source}"
            )
            if trace.computation is not None:
                st.json(trace.computation.data_provenance_summary, expanded=False)
            st.json(trace.intent.model_dump(), expanded=False)


def main() -> None:
    st.set_page_config(
        page_title="Trợ lý tìm đường tránh ngập",
        page_icon="🌊",
        layout="wide",
    )
    st.markdown(CLEAN_CSS, unsafe_allow_html=True)
    orchestrator = get_orchestrator()
    _init_session_state(orchestrator)
    st.session_state.setdefault("ui_view", "2D")

    if st.session_state.get("pending_toast"):
        st.toast(st.session_state.pop("pending_toast"))

    current_vehicle = VEHICLE_OPTIONS.get(st.session_state["vehicle_select"], VehicleType.SCOOTER)
    current_rain = RAIN_OPTIONS.get(st.session_state["rain_select"], RainLevel.HEAVY)
    offline = st.session_state.get("force_offline_mode", False) or st.session_state.get("ai_model_choice") == "offline"

    # --- Xử lý các yêu cầu đang chờ (từ nút "Thử nhanh" / gợi ý chat) trước khi vẽ trang ---
    pending = st.session_state.pop("pending_scenario", None)
    if pending:
        _, scenario, rain_key = SCENARIOS[pending]
        st.session_state["origin_input"] = scenario.origin
        st.session_state["dest_input"] = scenario.destination
        st.session_state["rain_select"] = rain_key
        st.session_state["vehicle_select"] = "scooter"
        st.session_state.pop("ui_origin_field", None)
        st.session_state.pop("ui_dest_field", None)
        with st.spinner("Đang tính hai tuyến đường…"):
            _run_route_search_from_form(
                orchestrator=orchestrator,
                origin_text=scenario.origin,
                dest_text=scenario.destination,
                rain_level=scenario.rain_level,
                vehicle_type=scenario.vehicle_type,
                force_offline=offline,
                tide_level=scenario.tide_hon_dau_m,
                departure_time=scenario.departure_time,
            )
        current_vehicle = scenario.vehicle_type
        current_rain = scenario.rain_level

    pending_chat = st.session_state.pop("pending_chat", None)
    if pending_chat:
        _handle_user_chat_submit(pending_chat, orchestrator, current_rain, current_vehicle, offline)

    trace = st.session_state.get("last_trace")
    if trace is not None and trace.intent is not None:
        current_vehicle = trace.intent.vehicle_type or current_vehicle

    st.markdown(header_html("Quận 7, Quận 8 và Nhà Bè, TP.HCM", offline), unsafe_allow_html=True)
    col_left, col_main = st.columns([1, 2.3], gap="large")

    with col_left:
        tab_search, tab_chat = st.tabs(["Tìm đường", "Trợ lý AI"])
        with tab_search:
            search_clicked = _render_search_tab()
        with tab_chat:
            chat_text = _render_chat_tab()

    if search_clicked:
        with st.spinner("Đang tính hai tuyến đường…"):
            _run_route_search_from_form(
                orchestrator=orchestrator,
                origin_text=st.session_state["origin_input"],
                dest_text=st.session_state["dest_input"],
                rain_level=RAIN_OPTIONS[st.session_state["rain_select"]],
                vehicle_type=VEHICLE_OPTIONS[st.session_state["vehicle_select"]],
                force_offline=offline,
            )
        st.rerun()
    if chat_text:
        _handle_user_chat_submit(chat_text, orchestrator, current_rain, current_vehicle, offline)
        st.rerun()

    with col_main:
        if trace is None:
            st.markdown(intro_card_html(), unsafe_allow_html=True)
        elif trace.computation is not None:
            st.markdown(route_card_html(trace.computation, trace.decision, current_vehicle), unsafe_allow_html=True)
        else:
            st.markdown(decision_card_html(trace.decision, trace.final_response.natural_language_answer), unsafe_allow_html=True)

        _render_result_view(trace, current_vehicle, current_rain)

        if trace is not None and trace.computation is not None:
            steps = trace.computation.flood_aware_path.turn_by_turn_steps
            if steps:
                with st.expander("Chỉ dẫn từng chặng theo tuyến an toàn"):
                    for step in steps:
                        st.markdown(f"- {escape_markdown_dollars(step)}")
            _render_feedback(orchestrator, trace)

    _render_settings(trace)
    st.markdown(f'<div class="fa-foot">{DISCLAIMER}</div>', unsafe_allow_html=True)


if __name__ == "__main__":
    main()
