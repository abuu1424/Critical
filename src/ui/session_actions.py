"""Quản lý session state, tìm đường từ form, xử lý hội thoại AI và gợi ý địa chỉ."""

import inspect
import logging
import os
import time
from dataclasses import replace
from typing import Any, Callable, List, Optional

import streamlit as st

from src.ai.conversation_context import (
    ChatContext,
    ChatKind,
    PendingTask,
    understand_chat_turn,
)
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    MAX_USER_QUERY_CHARS,
    RainLevel,
    VehicleType,
)
from src.ui.address_autocomplete import AddressSuggestion, get_autocomplete_service
from src.ui.browser_route_memory import route_to_store
from src.ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.ui.vn_time import now_vn

logger = logging.getLogger(__name__)

PAGE_KEYS = ["PAGE_MAP", "PAGE_AI_REPORT", "PAGE_HYDROLOGY", "PAGE_WEATHER"]
# Trang khác nhờ tab Bản đồ chạy tuyến mẫu: giá trị là trang cần quay lại sau khi tìm đường xong.
QUICK_DEMO_RETURN_KEY = "quick_demo_return_page"
PAGE_LABELS = {
    "PAGE_MAP": ":material/map: Bản đồ & Tìm đường",
    "PAGE_AI_REPORT": ":material/forum: Trợ lý & Báo ngập",
    "PAGE_HYDROLOGY": ":material/water: Thủy văn & Địa hình",
    "PAGE_WEATHER": ":material/partly_cloudy_day: Dự báo thời tiết",
}

_WELCOME_FOLLOW_UPS = [
    "Từ Cầu Kênh Tẻ đến ĐH RMIT đi xe tay ga, đường nào ít ngập?",
    "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
    "Web FloodAware có những tab nào và xem bản đồ 3D ở đâu?",
    "Hôm nay cộng đồng đã báo ngập những tuyến đường nào?",
]

_QUICK_CHAT_QUESTIONS = {
    "route": "Bạn muốn đi từ đâu đến đâu? Hãy nhập ‘Từ [điểm đi] đến [điểm đến]’.",
    "weather": "Bạn muốn kiểm tra mưa ở khu vực nào? Mình hỗ trợ Quận 7, Quận 8 và Nhà Bè.",
    "report": "Bạn thấy ngập ở đường hoặc điểm nào?",
}


def init_session_state(st_module: Any = st) -> None:
    """Khởi tạo trạng thái mặc định cho toàn bộ 4 tab."""
    if st_module.session_state.get("active_page") not in PAGE_KEYS:
        st_module.session_state["active_page"] = "PAGE_MAP"
    # Chuyển trang từ nút trong trang (VD: "Hỏi AI" trên bản đồ, "Tìm đường với mức mưa này"):
    # phải đặt trước khi vẽ thanh điều hướng vì widget có key giữ giá trị riêng.
    pending_page = st_module.session_state.pop("page_pending", None)
    if pending_page in PAGE_KEYS:
        st_module.session_state["active_page"] = pending_page
        st_module.session_state["ui_top_page_nav"] = pending_page

    defaults = {
        "origin_input": "",
        "dest_input": "",
        "vehicle_select": "scooter",
        "rain_select": "auto",
        "selected_route_highlight": "both",
        "active_map_mode": "3D",
        "map_fullscreen": False,
        "max_detour_pct": 50,
        "report_road_input": "",
        "selected_report_status": None,  # chưa chọn mức nước (trước đây mặc định "Ngập sâu")
        "selected_pipeline_step": 4,
        "camera_reset_counter": 0,
        "last_trace": None,
        "ui_lang": "vi",
        "firebase_user": None,
        "firebase_cloud_reports": [],
        "firebase_google_login_url": None,
        "auth_storage_request_id": 0,
        "auth_storage_command": "read",
        "auth_storage_payload": None,
        "auth_session_restore_attempted": False,
        "auth_storage_checked": False,
        "auth_welcome_popup_shown": False,
        "auth_open_modal_requested": False,
    }
    for key, val in defaults.items():
        if key not in st_module.session_state:
            st_module.session_state[key] = val

    pending_rain = st_module.session_state.pop("rain_preset_pending", None)
    if pending_rain is not None:
        st_module.session_state["ui_rain_segmented"] = pending_rain

    # Các tùy chọn kỹ thuật cũ không còn xuất hiện trong UI; tự chọn AI khi có thể.
    st_module.session_state.pop("ai_model_choice", None)
    st_module.session_state.pop("force_offline_mode", None)
    st_module.session_state.pop("ui_ai_model_selector", None)

    if "chat_messages" not in st_module.session_state:
        st_module.session_state["chat_messages"] = [
            ChatMessage(
                role="assistant",
                content="Xin chào! Mình giúp tìm đường, xem mưa và báo ngập.",
                timestamp=now_vn().strftime("%H:%M"),
                branch_code="WELCOME",
                follow_up_prompts=list(_WELCOME_FOLLOW_UPS),
            )
        ]
    if "chat_context" not in st_module.session_state:
        st_module.session_state["chat_context"] = ChatContext()
    if "chat_memory_request_id" not in st_module.session_state:
        st_module.session_state["chat_memory_request_id"] = 0
        st_module.session_state["chat_memory_command"] = "read"
        st_module.session_state["chat_memory_route"] = None
        st_module.session_state["chat_memory_loaded"] = False


_AUTO_RAIN_KEY = "auto_rain_cache"
_AUTO_RAIN_OK_TTL_S = 600     # mưa đổi chậm; dịch vụ mưa cũng giữ cache 15 phút
_AUTO_RAIN_FAIL_TTL_S = 300   # mất mạng: không thử lại mỗi lượt vẽ (mỗi lần thử có thể chờ tới 3 giây)


def resolve_auto_rain_level(orchestrator: Any, st_module: Any = st) -> RainLevel:
    """Mức mưa của chế độ "Tự động" khi chưa tìm đường: lấy mưa Open-Meteo ở trung tâm Quận 7 như bước tìm đường.

    Trước đây đầu trang và tab Thủy văn luôn ghi "Mưa vừa" (mức mặc định) trong khi tab Thời tiết ghi
    "khi tìm đường app tính là Mưa nhỏ". Không lấy được số liệu (tắt mưa trực tiếp, mất mạng) thì vẫn là Mưa vừa,
    đúng mức mặc định mà bước tìm đường dùng trong trường hợp đó.
    """
    if os.getenv("RAIN_LIVE_ENABLED", "1") != "1":
        return RainLevel.MEDIUM
    now = time.monotonic()
    cached = st_module.session_state.get(_AUTO_RAIN_KEY)
    if cached:
        stamp, level = cached
        if now - stamp < (_AUTO_RAIN_OK_TTL_S if level is not None else _AUTO_RAIN_FAIL_TTL_S):
            return RainLevel(level) if level is not None else RainLevel.MEDIUM
    level_value: Optional[str] = None
    try:
        from src.weather.areas import AREAS_BY_KEY, DEFAULT_AREA_KEY

        area = AREAS_BY_KEY[DEFAULT_AREA_KEY]
        service = getattr(orchestrator, "rain_service", None)
        if service is not None:
            level_value = RainLevel(service.fetch(area.latitude, area.longitude).rain_level).value
    except Exception:  # noqa: BLE001 — số liệu phụ cho đầu trang, lỗi thì dùng mức mặc định
        level_value = None
    st_module.session_state[_AUTO_RAIN_KEY] = (now, level_value)
    return RainLevel(level_value) if level_value is not None else RainLevel.MEDIUM


def run_route_search_from_form(
    orchestrator: FloodPipelineOrchestrator,
    origin_text: str,
    dest_text: str,
    rain_level: Optional[RainLevel],
    vehicle_type: VehicleType,
    force_offline: bool = False,
    tide_level: Optional[float] = None,
    departure_time: Optional[str] = None,
    *,
    st_module: Any = st,
    process_chat_fn: Callable[..., Any] = process_user_chat_turn,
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

    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
    assistant_msg, new_trace = process_chat_fn(
        raw_query=synthesized_query,
        orchestrator=orchestrator,
        override_rain=rain_level,
        override_vehicle=vehicle_type,
        force_fallback=force_offline,
        model_choice="auto",
        known_intent=form_intent,
        groq_api_key=groq_k,
    )
    if new_trace is not None:
        st_module.session_state["last_trace"] = new_trace
    st_module.session_state["chat_messages"].append(
        ChatMessage(
            role="user",
            content=f"Tìm đường: {orig_clean} ➔ {dest_clean} ({veh_vn}, {rain_vn.lower()}{tide_suffix})",
            timestamp=now_str,
        )
    )
    st_module.session_state["chat_messages"].append(assistant_msg)


def start_quick_chat(topic: str, *, st_module: Any = st) -> None:
    """Hỏi thông tin ngắn gọn trước khi đưa câu hỏi vào pipeline hội thoại."""
    previous = st_module.session_state.get("chat_context", ChatContext())
    st_module.session_state["chat_context"] = ChatContext(
        area=previous.area,
        pending_task={
            "route": PendingTask.ROUTE,
            "weather": PendingTask.WEATHER,
            "report": PendingTask.REPORT,
        }[topic],
    )
    st_module.session_state["chat_memory_loaded"] = True
    st_module.session_state["chat_quick_topic"] = topic
    question = _QUICK_CHAT_QUESTIONS[topic]
    if topic == "weather" and previous.area:
        area_name = "Nhà Bè" if previous.area == "nha be" else f"Quận {previous.area[-1]}"
        question = f"Bạn muốn kiểm tra mưa ở {area_name} vừa nhắc hay khu vực khác?"
    st_module.session_state["chat_messages"].append(
        ChatMessage(
            role="assistant",
            content=question,
            timestamp=now_vn().strftime("%H:%M"),
            branch_code="CLARIFY",
        )
    )


def handle_user_chat_submit(
    user_text: str,
    orchestrator: FloodPipelineOrchestrator,
    force_offline: bool,
    *,
    st_module: Any = st,
    understand_fn: Callable[..., Any] = understand_chat_turn,
    process_chat_fn: Callable[..., Any] = process_user_chat_turn,
) -> None:
    """Xử lý tin nhắn người dùng gửi vào khung Trợ lý AI."""
    cleaned = user_text.strip()
    if len(cleaned) < 2:
        return

    now_str = now_vn().strftime("%H:%M")
    if len(cleaned) > MAX_USER_QUERY_CHARS:
        st_module.session_state["chat_messages"].append(
            ChatMessage(
                role="assistant",
                content=(
                    f"Câu hỏi quá dài ({len(cleaned)} ký tự). "
                    f"Bạn vui lòng rút gọn còn tối đa {MAX_USER_QUERY_CHARS} ký tự nhé."
                ),
                timestamp=now_str,
                badge="⚠️ Câu hỏi quá dài",
                branch_code="CLARIFY",
            )
        )
        return

    user_msg = ChatMessage(role="user", content=cleaned, timestamp=now_str)

    active_model = "auto"
    groq_k = os.getenv("GROQ_API_KEY", "").strip() or None
    st_module.session_state.pop("chat_quick_topic", None)

    ui_surface = st_module.session_state.pop("chat_ui_surface", "tab_chat")
    recent_hist = [
        {"role": m.role, "content": m.content}
        for m in st_module.session_state.get("chat_messages", [])[-6:]
    ]
    try:
        with st_module.spinner("Đang xử lý câu hỏi..."):
            understood = understand_fn(
                cleaned,
                st_module.session_state.get("chat_context", ChatContext()),
                force_fallback=force_offline,
                model_choice=active_model,
                groq_api_key=groq_k,
            )
            if understood.kind == ChatKind.REPORT:
                from src.database.firebase_service import FirebaseCommunityService
                from src.ui.auth_panel import is_authenticated_reporter

                if FirebaseCommunityService().is_configured() and not is_authenticated_reporter(
                    st_module.session_state.get("firebase_user"),
                    allow_anonymous=False,
                ):
                    st_module.session_state["auth_open_modal_requested"] = True
                    st_module.session_state["chat_messages"].append(user_msg)
                    st_module.session_state["chat_messages"].append(
                        ChatMessage(
                            role="assistant",
                            content=(
                                "🔒 Bạn cần đăng nhập hoặc tạo tài khoản trước khi gửi báo ngập để hệ thống xác thực đúng người dùng. "
                                "Hãy đăng nhập trong cửa sổ vừa mở hoặc bấm nút **Sign in | Log in** ở góc trên phải nhé!"
                            ),
                            timestamp=now_str,
                            branch_code="AUTH_REQUIRED",
                        )
                    )
                    return
            chat_kwargs = {
                "raw_query": cleaned,
                "orchestrator": orchestrator,
                "force_fallback": force_offline,
                "model_choice": active_model,
                "groq_api_key": groq_k,
                "understanding": understood,
                "prior_trace": st_module.session_state.get("last_trace"),
                "recent_history": recent_hist,
            }
            if "ui_surface" in inspect.signature(process_chat_fn).parameters:
                chat_kwargs["ui_surface"] = ui_surface
            assistant_msg, new_trace = process_chat_fn(**chat_kwargs)
    except Exception:
        logger.exception("Chat turn failed")
        st_module.session_state["chat_messages"].append(user_msg)
        st_module.session_state["chat_messages"].append(
            ChatMessage(
                role="assistant",
                content="Trợ lý tạm thời chưa xử lý kịp câu hỏi này. Bạn vui lòng gửi lại giúp mình nhé.",
                timestamp=now_str,
                badge="⚠️ Lỗi xử lý",
                branch_code="CLARIFY",
            )
        )
        return
    st_module.session_state["chat_messages"].append(user_msg)
    if ui_surface == "map_fab" and hasattr(assistant_msg, "response_depth"):
        assistant_msg.response_depth = "concise"
    applied_turn = getattr(assistant_msg, "applied_turn", None)
    if applied_turn is not None:
        understood = applied_turn
        assistant_msg.applied_turn = None
    st_module.session_state["chat_context"] = understood.context
    if (
        getattr(assistant_msg, "branch_code", None) in ("FLOOD_HISTORY", "TIDE_ADVISOR", "ROUTE_EXPLANATION", "AGENT_TOOL")
        and st_module.session_state["chat_context"].pending_task != PendingTask.NONE
    ):
        st_module.session_state["chat_context"] = replace(
            st_module.session_state["chat_context"], pending_task=PendingTask.NONE
        )
    if (
        understood.source == "rule_based_fallback"
        and understood.kind not in (ChatKind.HELP, ChatKind.SOCIAL)
        and assistant_msg.branch_code not in ("FLOOD_HISTORY", "ROUTE_EXPLANATION", "TIDE_ADVISOR", "AGENT_TOOL")
    ):
        assistant_msg.content += "\nĐang dùng chế độ dự phòng."
    st_module.session_state["chat_messages"].append(assistant_msg)
    # Keep the displayed route when chat returns a flood-report receipt.
    if new_trace is not None and new_trace.decision.branch.value != "report":
        st_module.session_state["last_trace"] = new_trace
        if new_trace.decision.branch.value == "clarify":
            st_module.session_state["chat_context"] = replace(understood.context, pending_task=PendingTask.ROUTE)
        if new_trace.intent.origin:
            st_module.session_state["origin_input"] = new_trace.intent.origin
            st_module.session_state.pop("ui_origin_field", None)
        if new_trace.intent.destination:
            st_module.session_state["dest_input"] = new_trace.intent.destination
            st_module.session_state.pop("ui_dest_field", None)
        if understood.kind == ChatKind.ROUTE and new_trace.computation is not None:
            saved = route_to_store(st_module.session_state["chat_context"])
            if saved is not None:
                st_module.session_state["chat_memory_request_id"] += 1
                st_module.session_state["chat_memory_command"] = "save"
                st_module.session_state["chat_memory_route"] = saved


def render_address_autocomplete_suggestions(
    current_val: str,
    state_key: str,
    widget_key: str,
    prefix_id: str,
    *,
    st_module: Any = st,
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

    st_module.markdown(
        '<div class="ac-header-caption">Gợi ý địa chỉ:</div>',
        unsafe_allow_html=True,
    )
    for idx, sug in enumerate(suggestions[:3]):
        btn_label = f"{sug.category_icon} {sug.display_text}"
        if st_module.button(
            btn_label,
            key=f"ac_btn_{prefix_id}_{idx}_{sug.display_text}",
            help=f"{sug.primary_label} — {sug.secondary_label} (GPS: {sug.lat:.5f}, {sug.lon:.5f})",
            width="stretch",
        ):
            st_module.session_state[state_key] = sug.display_text
            st_module.session_state.pop(widget_key, None)
            st_module.rerun()
