"""
app.py
FloodAware — AI-Powered Flood-Aware Route Assistant
Nền tảng hỗ trợ tìm đường tránh ngập tại TP. Hồ Chí Minh (Quận 7, Quận 8 và Nhà Bè).

Giai đoạn 3 — Thiết kế tối ưu chi tiết cho từng Tab:
- Tab 1 (`PAGE_MAP`)          : Cột trái ~380px gồm 3 khối rõ ràng (Ô nhập gộp có đường nối dọc + Segmented chips Phương tiện/Thời tiết + CTA lớn & Kết quả so sánh ngay bên dưới), Bản đồ cao sát màn hình có nút Toàn màn hình & chú giải góc bản đồ, Timeline từng chặng + Mở Google Maps / Sao chép link.
- Tab 2 (`PAGE_AI_REPORT`)    : Khung chat ≥70vh kèm chỉ báo 3 chấm nhấp nháy, Gợi ý nhanh đồng bộ, Thẻ chọn mức ngập có viền sáng & Timeline Nhật ký báo cáo cộng đồng sửa triệt để lỗi hiển thị tên tuyến + thời gian tương đối ("x phút trước").
- Tab 3 (`PAGE_HYDROLOGY`)    : 4 Stat-card có tooltip (i) giải thích γ, C_v; Lưới 2 cột các Card biểu đồ với tiêu đề HTML 15px tách rời (0% chồng chữ), Dải sai số dự báo triều ±0.06m và nút Đặt lại góc nhìn 3D.
- Tab 4 (`PAGE_WEATHER`)       : Dự báo thời tiết theo phường/xã (Open-Meteo hoặc MET Norway, số liệu nguyên gốc), nút dùng mức mưa đó để tìm đường.
  Trang "Kiểm chứng & Tham số (β, α)" cũ đã bỏ (11/2026); các hàm biểu đồ β/α vẫn còn trong src/ui/charts.py.

Giao diện v2 (11/2026): mọi lựa chọn nhiều mục là danh sách sổ xuống (selectbox/popover), nút "Hỏi AI" nổi ở góc
phải dưới bản đồ, CSS mới ở assets/ui_v2.css. Hướng dẫn cho cả nhóm: docs/UI_DESIGN_GUIDE.md.
"""

import html
import os
import subprocess
import sys
import urllib.parse
from dataclasses import replace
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

from src.ai.conversation_context import ChatContext, ChatKind, PendingTask, understand_chat_turn
from src.ai.question_bank import get_question_categories
from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, VehicleType
from src.ui.address_autocomplete import AddressSuggestion, get_autocomplete_service
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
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
    render_route_results_cards,
)
from src.ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)
from src.ui.weather_page import render_weather_page
from src.ui.theme_mode import init_theme_state, render_theme_toggle, themed_plotly_chart

__all__ = [
    "build_ors_elevation_chart",
    "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure",
    "render_3d_map",
    "get_orchestrator",
    "main",
]

PAGE_KEYS = ["PAGE_MAP", "PAGE_AI_REPORT", "PAGE_HYDROLOGY", "PAGE_WEATHER"]
PAGE_LABELS = {
    "PAGE_MAP": ":material/map: Bản đồ & Tìm đường",
    "PAGE_AI_REPORT": ":material/forum: Trợ lý & Báo ngập",
    "PAGE_HYDROLOGY": ":material/water: Thủy văn & Địa hình",
    "PAGE_WEATHER": ":material/partly_cloudy_day: Dự báo thời tiết",
}


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-11-10-floodaware-stage3-v5") -> FloodPipelineOrchestrator:
    """Khởi tạo và lưu cache bộ điều phối Pipeline 7 bước."""
    return FloodPipelineOrchestrator()


def _init_session_state() -> None:
    """Khởi tạo trạng thái mặc định cho toàn bộ 4 tab."""
    if st.session_state.get("active_page") not in PAGE_KEYS:
        st.session_state["active_page"] = "PAGE_MAP"
    # Chuyển trang từ nút trong trang (VD: "Hỏi AI" trên bản đồ, "Tìm đường với mức mưa này"):
    # phải đặt trước khi vẽ thanh điều hướng vì widget có key giữ giá trị riêng.
    pending_page = st.session_state.pop("page_pending", None)
    if pending_page in PAGE_KEYS:
        st.session_state["active_page"] = pending_page
        st.session_state["ui_top_page_nav"] = pending_page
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
    # Các tùy chọn kỹ thuật cũ không còn xuất hiện trong UI; tự chọn AI khi có thể.
    st.session_state.pop("ai_model_choice", None)
    st.session_state.pop("force_offline_mode", None)
    st.session_state.pop("ui_ai_model_selector", None)
    if "report_road_input" not in st.session_state:
        st.session_state["report_road_input"] = ""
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
                content="Xin chào! Mình giúp tìm đường, xem mưa và báo ngập.",
                timestamp=now_vn().strftime("%H:%M"),
                branch_code="WELCOME",
                follow_up_prompts=[
                    "Từ Cầu Kênh Tẻ đến ĐH RMIT đi xe tay ga, đường nào ít ngập?",
                    "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
                    "Web FloodAware có những tab nào và xem bản đồ 3D ở đâu?",
                    "Hôm nay cộng đồng đã báo ngập những tuyến đường nào?",
                ],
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

    active_model = "auto"
    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
    is_offline = force_offline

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


_QUICK_CHAT_QUESTIONS = {
    "route": "Bạn muốn đi từ đâu đến đâu? Hãy nhập ‘Từ [điểm đi] đến [điểm đến]’.",
    "weather": "Bạn muốn kiểm tra mưa ở khu vực nào? Mình hỗ trợ Quận 7, Quận 8 và Nhà Bè.",
    "report": "Bạn thấy ngập ở đường hoặc điểm nào?",
}
def _start_quick_chat(topic: str) -> None:
    """Ask for user facts before any quick action invokes the chat pipeline."""
    previous = st.session_state.get("chat_context", ChatContext())
    st.session_state["chat_context"] = ChatContext(
        area=previous.area,
        pending_task={"route": PendingTask.ROUTE, "weather": PendingTask.WEATHER,
                      "report": PendingTask.REPORT}[topic],
    )
    st.session_state["chat_memory_loaded"] = True
    st.session_state["chat_quick_topic"] = topic
    question = _QUICK_CHAT_QUESTIONS[topic]
    if topic == "weather" and previous.area:
        area_name = "Nhà Bè" if previous.area == "nha be" else f"Quận {previous.area[-1]}"
        question = f"Bạn muốn kiểm tra mưa ở {area_name} vừa nhắc hay khu vực khác?"
    st.session_state["chat_messages"].append(ChatMessage(
        role="assistant", content=question,
        timestamp=now_vn().strftime("%H:%M"), branch_code="CLARIFY",
    ))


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

    active_model = "auto"
    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
    is_offline = force_offline
    st.session_state.pop("chat_quick_topic", None)

    with st.spinner("Đang xử lý câu hỏi..."):
        understood = understand_chat_turn(
            cleaned,
            st.session_state.get("chat_context", ChatContext()),
            force_fallback=is_offline,
            model_choice=active_model,
            groq_api_key=groq_k,
        )
        recent_hist = [
            {"role": m.role, "content": m.content}
            for m in st.session_state.get("chat_messages", [])[-7:-1]
        ]
        assistant_msg, new_trace = process_user_chat_turn(
            raw_query=cleaned,
            orchestrator=orchestrator,
            force_fallback=is_offline,
            model_choice=active_model,
            groq_api_key=groq_k,
            understanding=understood,
            prior_trace=st.session_state.get("last_trace"),
            recent_history=recent_hist,
        )
    st.session_state["chat_context"] = understood.context
    if (
        understood.source == "rule_based_fallback"
        and understood.kind not in (ChatKind.HELP, ChatKind.SOCIAL)
        and assistant_msg.branch_code not in ("FLOOD_HISTORY", "ROUTE_EXPLANATION", "TIDE_ADVISOR", "AGENT_TOOL")
    ):
        assistant_msg.content += "\nĐang dùng chế độ dự phòng."
    st.session_state["chat_messages"].append(assistant_msg)
    if new_trace is not None:
        st.session_state["last_trace"] = new_trace
        if new_trace.decision.branch.value == "clarify":
            st.session_state["chat_context"] = replace(understood.context, pending_task=PendingTask.ROUTE)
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
            width="stretch",
        ):
            st.session_state[state_key] = sug.display_text
            st.session_state.pop(widget_key, None)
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
                        f'<div class="fab-answer" tabindex="0" role="region" aria-label="Câu trả lời gần nhất">'
                        f'<div class="fab-answer-meta">Trả lời gần nhất · {last_answer.timestamp}</div>'
                        f"{text}</div>",
                        unsafe_allow_html=True,
                    )
                    fab_followups = (getattr(last_answer, "follow_up_prompts", None) or [])[:2]
                    if fab_followups:
                        st.caption("Gợi ý hỏi tiếp:")
                        for f_idx, f_prompt in enumerate(fab_followups):
                            if st.button(f"💡 {f_prompt}", key=f"btn_fab_followup_{f_idx}", width="stretch"):
                                _handle_user_chat_submit(
                                    user_text=f_prompt,
                                    orchestrator=orchestrator,
                                    force_offline=False,
                                )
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
                    <span>Tìm đường tránh ngập</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # KHỐI (1): Điểm đi / Điểm đến trong một khung có key (CSS .st-key-route_inputs vẽ đường nối dọc).
            # Trước đây khung mở/đóng bằng hai st.markdown riêng nên Streamlit vẽ một thanh rỗng phía trên.
            with st.container(key="route_inputs"):
                orig_col, orig_clr_col = st.columns([5.6, 1.0], vertical_alignment="bottom")
                with orig_col:
                    origin_val = st.text_input(
                        "Điểm xuất phát",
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
                        index=veh_keys.index(st.session_state["vehicle_select"]),
                        format_func=lambda k: vehicle_options[k][0],
                        key="ui_veh_segmented",
                        help="Số trong ngoặc là mực nước tối đa xe đi qua an toàn.",
                    )
                with sel_rain_col:
                    selected_rain_key = st.selectbox(
                        "Thời tiết",
                        options=rain_keys,
                        index=rain_keys.index(st.session_state["rain_select"]),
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

            # Mục thu gọn "Thử nhanh" (lộ trình mẫu & kịch bản mẫu không chiếm chỗ)
            preset_triggered = False
            preset_tide_level: Optional[float] = None
            preset_dep_time: Optional[str] = None
            with st.expander("Tuyến mẫu & danh bạ 2.256 đường", icon=":material/bolt:", expanded=False):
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
                    if st.button("🟢 Đặt Điểm đi", width="stretch", key="btn_dir_set_orig"):
                        st.session_state["origin_input"] = clean_picked
                        st.session_state.pop("ui_origin_field", None)
                        st.rerun()
                with d_col2:
                    if st.button("🔴 Đặt Điểm đến", width="stretch", key="btn_dir_set_dest"):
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
                    force_offline=False,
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

    with col_main:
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

            remembered = route_to_store(st.session_state["chat_context"])
            if remembered is not None:
                st.caption(
                    f"Tuyến đã nhớ: {remembered['origin']} → {remembered['destination']}."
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

            quick_chat_prompt: Optional[str] = None
            last_assistant_msg = next(
                (m for m in reversed(st.session_state.get("chat_messages", [])) if m.role == "assistant"),
                None,
            )
            ui_actions = (getattr(last_assistant_msg, "ui_actions", None) or [])[:3] if last_assistant_msg else []
            if ui_actions:
                st.caption("⚡ Điều hướng & Thao tác nhanh trên Web:")
                act_cols = st.columns(len(ui_actions), gap="small")
                for a_idx, act in enumerate(ui_actions):
                    with act_cols[a_idx]:
                        if st.button(
                            act["label"],
                            key=f"btn_agent_ui_action_{len(st.session_state['chat_messages'])}_{a_idx}",
                            width="stretch",
                        ):
                            act_type = act.get("action_type")
                            target_page = act.get("page")
                            if act_type == "open_map_mode" and act.get("map_mode"):
                                st.session_state["active_map_mode"] = act["map_mode"]
                                st.session_state.pop("ui_map_mode_radio", None)
                            if act_type == "open_weather_area" and act.get("wx_area"):
                                st.session_state["wx_area"] = act["wx_area"]
                                st.session_state.pop("ui_wx_area", None)
                            if act_type == "prefill_report" and act.get("report_road"):
                                st.session_state["report_road_input"] = act["report_road"]
                                st.session_state.pop("ui_report_road_field", None)
                            if target_page and target_page != st.session_state.get("active_page"):
                                st.session_state["page_pending"] = target_page
                            st.rerun()

            follow_ups = (getattr(last_assistant_msg, "follow_up_prompts", None) or [])[:4] if last_assistant_msg else []
            if follow_ups:
                st.caption("💡 Gợi ý hỏi tiếp từ Agent (1 chạm):")
                fu_col1, fu_col2 = st.columns(2, gap="small")
                for fu_idx, fu_text in enumerate(follow_ups):
                    target_col = fu_col1 if fu_idx % 2 == 0 else fu_col2
                    with target_col:
                        if st.button(
                            fu_text,
                            key=f"btn_agent_followup_{len(st.session_state['chat_messages'])}_{fu_idx}",
                            width="stretch",
                        ):
                            quick_chat_prompt = fu_text

            # Gợi ý nhanh đồng bộ kích thước, không lệch dòng
            qa1, qa2, qa3 = st.columns(3, vertical_alignment="center")
            quick_chat_topic: Optional[str] = None
            with qa1:
                if st.button("🧭 Tìm đường", width="stretch"):
                    quick_chat_topic = "route"
            with qa2:
                if st.button("🌦️ Kiểm tra mưa", width="stretch"):
                    quick_chat_topic = "weather"
            with qa3:
                if st.button("📍 Cách báo ngập", width="stretch"):
                    quick_chat_topic = "report"

            with st.expander("📚 Ngân hàng 42 Câu hỏi Gợi ý Chi tiết (6 Chủ đề)", expanded=False):
                categories = get_question_categories()
                cat_names = list(categories.keys())
                chosen_cat = st.selectbox(
                    "Chọn nhóm câu hỏi:",
                    options=cat_names,
                    key="ui_question_bank_cat",
                )
                for q_idx, q_text in enumerate(categories.get(chosen_cat, [])):
                    if st.button(
                        f"💬 {q_text}",
                        key=f"btn_qbank_{cat_names.index(chosen_cat)}_{q_idx}",
                        width="stretch",
                    ):
                        quick_chat_prompt = q_text

            chat_text = st.chat_input("Hỏi thời tiết Quận 7/8/Nhà Bè, tìm đường hoặc báo ngập...")

        if quick_chat_topic:
            _start_quick_chat(quick_chat_topic)
            st.rerun()

        # Câu soạn từ nút "Hỏi AI" trên bản đồ → gửi ngay khi mở tab này.
        pending_prompt = st.session_state.pop("chat_pending_prompt", None)
        if quick_chat_prompt or chat_text or pending_prompt:
            _handle_user_chat_submit(
                user_text=quick_chat_prompt or chat_text or pending_prompt,
                orchestrator=orchestrator,
                force_offline=False,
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
                value=st.session_state.get("report_road_input", ""),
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

            recent_logs = orchestrator.db_manager.get_recent_user_feedback(limit=20)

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
            fb_target_road = st.session_state["report_road_input"].strip()
            if fb_target_road:
                st.caption("Chỉ có tên đường: báo cáo sẽ được lưu là chưa rõ đoạn, không đổi rủi ro định tuyến.")

            if st.button(
                f"📤 Gửi báo cáo: {label_map[sel_status]} tại {fb_target_road}",
                type="primary",
                width="stretch",
                key="btn_submit_flood_report",
                disabled=not fb_target_road,
            ):
                res_fb = orchestrator.record_community_feedback(
                    edge_or_road_name=fb_target_road,
                    reported_status=sel_status,
                    water_depth_cm=depth_map[sel_status],
                )
                cons_ok = res_fb.get("consensus_reached", False)
                cnt = res_fb.get("recent_matching_reports", 1)
                if res_fb.get("routing_eligible"):
                    message = f"Đã lưu báo cáo #{res_fb.get('feedback_id')} tại đoạn đường đã chọn. Đồng thuận: {cnt}/3."
                    if cons_ok:
                        message += " Đã cập nhật dữ liệu rủi ro đoạn này."
                        if res_fb.get("in_memory_edges_updated", 0):
                            message += " Đồ thị tìm đường hiện tại đã cập nhật."
                        else:
                            message += " Đồ thị tìm đường hiện tại chưa có đoạn này."
                else:
                    message = f"Đã lưu báo cáo #{res_fb.get('feedback_id')} ({fb_target_road}) nhưng chưa xác định được đoạn đường; rủi ro định tuyến chưa đổi."
                st.toast(message, icon="✅" if cons_ok else "📡")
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
            if recent_logs:
                tl_html = []
                for row in recent_logs[:6]:
                    status_code = str(row.get("reported_status") or "shallow").lower()
                    road_display = row.get("location_name") or _resolve_display_road_name(row)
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
                        f'🕒 {html.escape(rel_time)} · '
                        f'{"📍 Điểm do người dùng chọn" if row.get("routing_eligible") else "Chưa rõ đoạn"}'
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
        # Độ sâu nước theo mô hình (src/ui/route_depth.py), không phải độ trũng mặt đường như trước (~120 cm).
        short_cm = safe_cm = None
        if c is not None:
            pf = get_orchestrator().pathfinder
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
            depth_color = "var(--risk-high)" if over else ("#B45309" if short_cm >= 10 else "var(--risk-safe)")
            safe_txt = f"tuyến an toàn ~{safe_cm:.0f} cm" if safe_cm is not None else "tuyến an toàn: —"
            depth_sub = f"{'🟥 Vượt' if over else '🟦 Dưới'} ngưỡng xe {clearance_cm:.0f} cm • {safe_txt}"
        st.markdown(
            f"""
            <div class="stat-card stagger-4">
                <div class="stat-card-label">⚠️ Nước sâu nhất trên tuyến ngắn nhất</div>
                <div class="stat-card-value" style="color:{depth_color};">
                    {depth_value_html}
                </div>
                <div class="stat-card-sub">{html.escape(depth_sub)}</div>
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
            themed_plotly_chart(
                build_flood_hub_forecast_chart(current_rain_enum),
                width="stretch",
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
                themed_plotly_chart(
                    build_ors_elevation_chart(c, vehicle_type=current_vehicle_enum),
                    width="stretch",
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
                    if st.button("🔄 Đặt lại góc nhìn", key="btn_reset_3d_cam", width="stretch"):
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
                themed_plotly_chart(
                    fig3d,
                    width="stretch",
                    config={"displayModeBar": False},
                    key=f"dem3d_chart_{st.session_state.get('camera_reset_counter', 0)}",
                )


def main() -> None:
    st.set_page_config(
        page_title="FloodAware — Trợ lý AI Tìm Đường Tránh Ngập 3D",
        page_icon="🌊",
        layout="wide",
    )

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
        current_rain_enum = st.session_state["last_trace"].intent.rain_level if st.session_state.get("last_trace") else RainLevel.MEDIUM
    current_vehicle_enum = vehicle_options.get(st.session_state["vehicle_select"], ("", VehicleType.SCOOTER))[1]

    # 1. Header Thương hiệu
    render_hero_header(
        active_rain=current_rain_enum,
        active_page=st.session_state.get("active_page", "PAGE_MAP"),
    )

    # 2. Thanh điều hướng 4 trang (radio được CSS vẽ thành thanh tab; giữ st.radio vì test của nhóm khóa CSS này)
    nav_col, theme_col = st.columns([5.2, 1.0], vertical_alignment="center")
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
    with theme_col:
        render_theme_toggle()  # công tắc giao diện Sáng / Tối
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
    elif selected_page == "PAGE_WEATHER":
        render_weather_page()
    st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
