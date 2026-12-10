"""
src/ui/chat_assistant.py
Bộ trợ lý hội thoại đa lượt (Multi-turn Chat Assistant) cho giao diện Web Apple Liquid Glass.
Hỗ trợ Multi-Model AI (Gemini Flash Lite, Groq Llama 3.3 70B, Auto-Cascade):
1. Trò chuyện tự nhiên (Chào hỏi: "xin chào", hỏi thăm tình hình: "hôm nay ntn", thời tiết, thủy triều, hướng dẫn sử dụng).
2. Tự động kích hoạt Pipeline 7 bước (FloodPipelineOrchestrator) khi người dùng hỏi lộ trình hoặc báo cáo ngập,
   đồng thời cập nhật Bản đồ 2D/3D, Mặt cắt OpenRouteService và Biểu đồ Thủy triều theo thời gian thực.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src.ui.vn_time import now_vn
from src.ai.area_status import (
    AREA_REFERENCES,
    ChatIntent,
    area_status_reference,
    is_area_status_question,
    render_area_status,
)
from src.ai.flood_agent import FloodAwareWebAgent
from src.ai.guardrails import (
    contains_secret_leak,
    is_blocked_user_input,
    normalize_for_security,
    safe_refusal_message,
)
from src.ai.llm_provider import execute_llm_request
from src.ai.location_status import render_place_weather, render_street_status
from src.ai.conversation_context import ChatKind, ChatTurnResult, PendingTask, _fallback_turn
from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.web_knowledge import is_specific_ward_key, match_weather_ward_area
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator, PipelineExecutionTrace
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    MAX_USER_QUERY_CHARS,
    RainLevel,
    RouteBranch,
    VehicleType,
)


@dataclass
class ChatMessage:

    role: str  # "user" hoặc "assistant"
    content: str
    timestamp: str
    badge: Optional[str] = None
    branch_code: Optional[str] = None
    route_summary: Optional[str] = None
    details: Optional[str] = None
    flood_records: Optional[List[Dict[str, Any]]] = None
    articles: Optional[List[Dict[str, Any]]] = None
    media_items: Optional[List[Dict[str, str]]] = None
    follow_up_prompts: Optional[List[str]] = None
    clarification_question: Optional[str] = None
    ai_analysis: Optional[str] = None
    response_depth: str = "concise"
    ui_actions: Optional[List[Dict[str, Any]]] = None
    applied_turn: Optional[ChatTurnResult] = field(default=None, repr=False, compare=False)


_WEB_AGENT = FloodAwareWebAgent()


def _agent_result_to_message(
    res: Dict[str, Any],
    *,
    timestamp: str,
    branch_code: str,
) -> ChatMessage:
    """Chuyển dict kết quả từ FloodAwareWebAgent thành ChatMessage chuẩn."""
    return ChatMessage(
        role="assistant",
        content=res["content"],
        timestamp=timestamp,
        badge=res.get("badge"),
        branch_code=branch_code,
        flood_records=res.get("flood_records"),
        articles=res.get("articles"),
        media_items=res.get("media_items"),
        follow_up_prompts=res.get("follow_up_prompts"),
        clarification_question=res.get("clarification_question"),
        response_depth=res.get("response_depth", "concise"),
        ui_actions=res.get("ui_actions"),
    )


def _attach_agent_enrichment(
    msg: ChatMessage,
    *,
    trace: Optional[Any] = None,
    understanding: Optional[ChatTurnResult] = None,
    area: Optional[str] = None,
    raw_query: Optional[str] = None,
    enable_llm: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
    ui_surface: str = "tab_chat",
) -> ChatMessage:
    """Bổ sung câu hỏi gợi ý kiểu Gemini, phân tích sâu và tư liệu cảnh báo ngập mà không làm thay đổi content gốc."""
    branch = msg.branch_code or "CHAT"
    enriched = _WEB_AGENT.build_proactive_enrichment(
        branch,
        trace=trace,
        understanding=understanding,
        area=area,
        raw_query=raw_query,
        enable_llm=enable_llm,
        model_choice=model_choice,
        groq_api_key=groq_api_key,
        ui_surface=ui_surface,
    )
    msg.clarification_question = enriched.get("clarification_question")
    msg.follow_up_prompts = enriched.get("follow_up_prompts")
    msg.response_depth = enriched.get("response_depth", msg.response_depth)
    if enriched.get("ai_analysis") and not msg.ai_analysis:
        msg.ai_analysis = enriched.get("ai_analysis")
    if enriched.get("flood_records") and not msg.flood_records:
        msg.flood_records = enriched.get("flood_records")
    if enriched.get("articles") and not msg.articles:
        msg.articles = enriched.get("articles")
    if enriched.get("media_items") and not msg.media_items:
        msg.media_items = enriched.get("media_items")
    if enriched.get("ui_actions") and not msg.ui_actions:
        msg.ui_actions = enriched.get("ui_actions")
    return msg


# Full matches only: a greeting prefix must never hide a road/route question.
_SOCIAL_PHRASES = (
    r"(?:xin )?chao(?: ban)?|hello|hi|hey|alo|"
    r"cam on(?: ban)?|thank(?:s| you)?|tks|ok|oke|"
    r"ban la ai|ban ten gi|ban (?:giup|lam) duoc gi|huong dan(?: su dung)?|"
    r"(?:hom nay )?(?:ntn|the nao|ra sao|sao roi)|"
    r"(?:thoi tiet|tinh hinh|trieu cuong)(?: hom nay)?(?: the nao| ra sao| sao roi)?"
)
_SOCIAL_QUERY = re.compile(rf"(?:(?:{_SOCIAL_PHRASES})(?: nhe| a)?\s*)+")

_RISK_NOTE = "Đây là ước lượng rủi ro tương đối, không cam kết không ngập."
_ROUTE_CHAT_REPLY = (
    "Mình cần điểm đi và điểm đến để kiểm tra lộ trình qua hệ thống tính toán. "
    "Mình chưa có kết quả đã kiểm chứng cho câu hỏi này. " + _RISK_NOTE
)
_CHAT_REPLIES = {
    "greeting": (
        "Xin chào! Mình là Flood-Aware Route Assistant, hỗ trợ tìm đường và báo ngập "
        "tại Quận 7, Quận 8 và Nhà Bè. Bạn hãy nhập điểm đi → điểm đến. " + _RISK_NOTE
    ),
    "thanks": "Rất vui được hỗ trợ bạn! Bạn có thể nhập điểm đi → điểm đến để kiểm tra lộ trình. " + _RISK_NOTE,
    "help": "Bạn hãy nhập điểm đi, điểm đến và phương tiện; hoặc gửi vị trí và tình trạng ngập quan sát được. " + _RISK_NOTE,
    "status": (
        "Mình cần điểm đi → điểm đến để lấy ước tính mưa Open-Meteo gần tuyến và tính đường. "
        "Nguồn này là dự báo mô hình, không phải số đo ngập mặt đường; triều và tình trạng "
        "đường hiện chưa có dữ liệu quan trắc cho thời điểm bạn hỏi. " + _RISK_NOTE
    ),
}


def is_conversational_greeting_or_status(raw_text: str) -> bool:
    """Only allow complete social phrases; send all other questions to the pipeline."""
    return bool(_SOCIAL_QUERY.fullmatch(normalize_for_security(raw_text)))


def _get_static_conversational_reply(norm: str, rain_status: str, vehicle_status: str) -> str:
    """Select reviewed conversation text without live claims or invented figures."""
    if not is_conversational_greeting_or_status(norm):
        return _ROUTE_CHAT_REPLY
    if any(k in norm for k in ("hom nay", "ntn", "the nao", "thoi tiet", "tinh hinh", "sao roi", "trieu cuong", "ra sao")):
        return _CHAT_REPLIES["status"]
    if any(k in norm for k in ("cam on", "thank", "tks", "ok", "oke")):
        return _CHAT_REPLIES["thanks"]
    if any(k in norm for k in ("huong dan", "giup duoc", "lam duoc")):
        return _CHAT_REPLIES["help"]
    return _CHAT_REPLIES["greeting"]


def generate_conversational_reply(
    raw_query: str,
    active_rain: RainLevel = RainLevel.MEDIUM,
    active_vehicle: VehicleType = VehicleType.SCOOTER,
    force_fallback: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
) -> str:
    """
    Sinh câu trả lời trò chuyện tự nhiên, thân thiện cho các câu chào hỏi, hỏi thăm hôm nay thế nào.
    Trả về string phản hồi để giữ tính tương thích 100%.
    """
    reply, _ = generate_conversational_reply_with_badge(
        raw_query=raw_query,
        active_rain=active_rain,
        active_vehicle=active_vehicle,
        force_fallback=force_fallback,
        model_choice=model_choice,
        groq_api_key=groq_api_key,
    )
    return reply


def generate_conversational_reply_with_badge(
    raw_query: str,
    active_rain: RainLevel = RainLevel.MEDIUM,
    active_vehicle: VehicleType = VehicleType.SCOOTER,
    force_fallback: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
) -> Tuple[str, str]:
    """Allow an LLM to select a reviewed reply ID; never display generated prose."""
    if is_blocked_user_input(raw_query, (groq_api_key,)):
        return safe_refusal_message(), "🛡️ Guardrail • Đã chặn yêu cầu"
    norm = normalize_for_security(raw_query)
    static_text = _get_static_conversational_reply(norm, "", "")
    if not is_conversational_greeting_or_status(raw_query):
        return static_text, "🛡️ Mẫu cố định • Cần kiểm tra lộ trình"

    if not force_fallback:
        try:
            res = execute_llm_request(
                prompt=raw_query,
                system_prompt=(
                    'Classify this social message. Return only a JSON object with exactly '
                    'one field "reply_id", one of "greeting", "thanks", "help", "status". '
                    'Do not generate prose, directions, statistics or additional fields.'
                ),
                json_mode=True, model_choice=model_choice,
                groq_api_key=groq_api_key, timeout=10.0,
            )
            if contains_secret_leak(res.text, (groq_api_key,)):
                return safe_refusal_message(), "🛡️ Guardrail • Đã chặn rò rỉ dữ liệu"
            data = res.json_data
            if (
                not res.is_fallback and isinstance(data, dict)
                and set(data) == {"reply_id"} and isinstance(data["reply_id"], str)
                and data["reply_id"] in _CHAT_REPLIES
            ):
                # Only display a provider identity from our fixed allowlist.
                provider = getattr(res, "provider", "")
                source = provider if provider in ("Gemini", "Groq") else "AI"
                return _CHAT_REPLIES[data["reply_id"]], f"💬 {source} chọn mẫu • Mẫu cố định"
        except Exception:
            # Providers and alternate adapters may fail; never expose/log raw errors.
            pass
    return static_text, "🛡️ Quy tắc • Mẫu cố định"


def process_user_chat_turn(
    raw_query: str,
    orchestrator: FloodPipelineOrchestrator,
    override_rain: Optional[RainLevel] = None,
    override_vehicle: Optional[VehicleType] = None,
    force_fallback: bool = False,
    model_choice: str = "auto",
    known_intent: Optional[ExtractedIntent] = None,
    groq_api_key: Optional[str] = None,
    understanding: Optional[ChatTurnResult] = None,
    prior_trace: Optional[PipelineExecutionTrace] = None,
    recent_history: Optional[List[Dict[str, str]]] = None,
    ui_surface: str = "tab_chat",
) -> Tuple[ChatMessage, Optional[PipelineExecutionTrace]]:
    """
    Xử lý 1 lượt tin nhắn từ khung chat:
    - Nếu là câu chào hỏi / hỏi thăm tình hình ("xin chào", "hôm nay ntn") -> Trả lời hội thoại thân thiện, giữ nguyên bản đồ hiện tại.
    - Nếu là câu hỏi tìm đường / báo ngập -> Chạy Pipeline 7 bước và trả về cả ChatMessage lẫn PipelineExecutionTrace.
    """
    now_str = now_vn().strftime("%H:%M")  # giờ Việt Nam, không theo giờ máy chủ (UTC trên Streamlit Cloud)
    eff_rain = override_rain or RainLevel.MEDIUM
    eff_vehicle = override_vehicle or VehicleType.SCOOTER

    # Guardrail: chặn Prompt Injection trước cả nhánh hội thoại lẫn Pipeline 7 bước.
    if is_blocked_user_input(raw_query, (groq_api_key,)):
        return (
            ChatMessage(
                role="assistant",
                content=safe_refusal_message(),
                timestamp=now_str,
                badge="🛡️ Guardrail • Đã chặn Prompt Injection",
                branch_code="REFUSE",
            ),
            None,
        )

    if len(raw_query) > MAX_USER_QUERY_CHARS:
        return (
            ChatMessage(
                role="assistant",
                content=(
                    f"Câu hỏi quá dài ({len(raw_query)} ký tự). "
                    f"Bạn vui lòng rút gọn còn tối đa {MAX_USER_QUERY_CHARS} ký tự nhé."
                ),
                timestamp=now_str,
                badge="⚠️ Câu hỏi quá dài",
                branch_code="CLARIFY",
            ),
            None,
        )

    if understanding is not None and understanding.source == "ai_unavailable":
        return ChatMessage(
            role="assistant", content=understanding.clarification or "Trợ lý AI tạm chưa phản hồi.",
            timestamp=now_str, badge=understanding.source, branch_code="CLARIFY",
        ), None

    if (understanding is not None and understanding.source == "rule_based_fallback"
            and understanding.reason_code is not None):
        force_fallback = True

    if understanding is not None and (understanding.queried_flood_road or understanding.queried_weather_place):
        db_manager = getattr(orchestrator, "db_manager", None)
        rain_service = getattr(orchestrator, "rain_service", None)
        offline = force_fallback or model_choice == "offline"
        parts = []
        badge = understanding.source
        if understanding.queried_weather_place:
            reply, badge = render_place_weather(
                understanding.queried_weather_place, offline=offline, rain_service=rain_service,
                user_query=understanding.weather_status_query or raw_query,
                db_path=getattr(db_manager, "db_path", None),
            )
            parts.append(reply)
        if place := understanding.queried_flood_road:
            status = render_street_status(
                f"{place} có ngập không?", db_manager, rain_service=rain_service,
                offline=offline, model_choice=model_choice, groq_api_key=groq_api_key,
            ) if db_manager is not None else None
            reply, flood_badge = status or (
                f"{place}: mình chưa có dữ liệu xác minh tình trạng ngập hiện tại.",
                understanding.source,
            )
            parts.append(reply)
            if not understanding.queried_weather_place:
                badge = flood_badge
        return ChatMessage(
            role="assistant", content="\n\n".join(parts), timestamp=now_str, badge=badge, branch_code="AREA_STATUS",
        ), None

    if (
        understanding is not None and understanding.clarification
        and understanding.context.pending_task in (PendingTask.FLOOD_CHOICE, PendingTask.FLOOD_LOOKUP,
                                                   PendingTask.ROUTE_STATUS)
    ):
        return ChatMessage(
            role="assistant", content=understanding.clarification, timestamp=now_str,
            badge=understanding.source, branch_code="CLARIFY",
            follow_up_prompts=list(understanding.follow_up_questions) or None,
        ), None

    # Nhánh Web Master Agent: câu hỏi chuyên sâu về lộ trình, so sánh xe, triều, lịch sử, báo cáo cộng đồng & tính năng Web
    norm_for_agent = normalize_for_security(raw_query)
    is_confirmed_report = (
        understanding is not None
        and understanding.kind == ChatKind.REPORT
    )
    is_confirmed_route = (
        understanding is not None
        and understanding.kind == ChatKind.ROUTE
        and understanding.intent is not None
    )
    is_report_howto_help = (
        understanding is not None
        and understanding.kind == ChatKind.HELP
        and not FloodAwareWebAgent.is_web_knowledge_or_feature_query(raw_query)
        and not FloodAwareWebAgent.is_route_explanation_query(raw_query)
    )
    if known_intent is None and not is_confirmed_report and not is_report_howto_help:
        if FloodAwareWebAgent.is_route_explanation_query(raw_query):
            exp_res = _WEB_AGENT.handle_route_explanation_query(
                raw_query,
                prior_trace=prior_trace,
                force_fallback=force_fallback or not hasattr(orchestrator, "db_manager"),
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                ui_surface=ui_surface,
            )
            return _agent_result_to_message(exp_res, timestamp=now_str, branch_code="ROUTE_EXPLANATION"), None

        if (
            FloodAwareWebAgent.is_vehicle_comparison_query(raw_query)
            or FloodAwareWebAgent.is_community_reports_query(raw_query)
            or FloodAwareWebAgent.is_web_knowledge_or_feature_query(raw_query)
        ):
            agent_res = _WEB_AGENT.run_autonomous_agent_turn(
                raw_query,
                orchestrator=orchestrator,
                recent_history=recent_history,
                prior_trace=prior_trace,
                force_fallback=force_fallback,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                ui_surface=ui_surface,
            )
            return _agent_result_to_message(agent_res, timestamp=now_str, branch_code="AGENT_TOOL"), None

        # Chặn trường hợp bộ hiểu ý định hiểu nhầm "24h tới" / "7 ngày tới" ở phường là điểm đến tìm đường
        ward_precheck = match_weather_ward_area(raw_query)
        asks_extended_precheck = any(
            k in norm_for_agent for k in ("24h", "24 gio", "48h", "48 gio", "7 ngay", "tuan toi", "ngay mai", "theo gio", "du bao")
        )
        asks_weather_precheck = any(
            k in norm_for_agent for k in ("thoi tiet", "du bao", "mua", "nhiet do", "gio", "do am")
        )
        has_from_to_route = bool(
            re.search(r"\btu\b.+\b(?:den|ve|toi|sang)\b|\b(?:tim duong|chi duong|di duong nao|lo trinh)\b", norm_for_agent)
        )
        if (
            ward_precheck is not None
            and (is_specific_ward_key(ward_precheck.key) or asks_extended_precheck)
            and asks_weather_precheck
            and not has_from_to_route
        ):
            agent_res = _WEB_AGENT.run_autonomous_agent_turn(
                raw_query,
                orchestrator=orchestrator,
                recent_history=recent_history,
                prior_trace=prior_trace,
                force_fallback=force_fallback,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                ui_surface=ui_surface,
            )
            return _agent_result_to_message(agent_res, timestamp=now_str, branch_code="AGENT_TOOL"), None

        if not is_confirmed_route and FloodAwareWebAgent.is_tide_time_query(raw_query):
            tide_res = _WEB_AGENT.handle_tide_time_query(
                raw_query,
                db_manager=getattr(orchestrator, "db_manager", None),
                force_fallback=force_fallback or not hasattr(orchestrator, "db_manager"),
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                ui_surface=ui_surface,
            )
            return _agent_result_to_message(tide_res, timestamp=now_str, branch_code="TIDE_ADVISOR"), None

        if not is_confirmed_route and FloodAwareWebAgent.is_flood_history_query(raw_query):
            flood_res = _WEB_AGENT.handle_flood_history_query(
                raw_query,
                ui_surface=ui_surface,
                force_fallback=force_fallback,
                model_choice=model_choice,
            )
            return _agent_result_to_message(flood_res, timestamp=now_str, branch_code="FLOOD_HISTORY"), None

        if not is_confirmed_route and FloodAwareWebAgent.is_live_web_search_query(raw_query):
            agent_res = _WEB_AGENT.run_autonomous_agent_turn(
                raw_query,
                orchestrator=orchestrator,
                recent_history=recent_history,
                prior_trace=prior_trace,
                force_fallback=force_fallback,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                ui_surface=ui_surface,
            )
            return _agent_result_to_message(agent_res, timestamp=now_str, branch_code="AGENT_TOOL"), None

    observation = bool(re.search(
        r"\b(?:dang|bi) ngap\b|\bngap (?:toi|den|ngang|qua|nua|sau|nhe)\b",
        norm_for_agent,
    )) and not StaticFallbackExtractor.asks_flood_status(raw_query, norm_for_agent)
    if (is_area_status_question(raw_query) and not observation
            and (understanding is None or understanding.kind not in (ChatKind.REPORT, ChatKind.ROUTE, ChatKind.HELP))
            and getattr(orchestrator, "db_manager", None) is not None):
        street_status = render_street_status(
            raw_query, orchestrator.db_manager,
            rain_service=getattr(orchestrator, "rain_service", None),
            offline=force_fallback, model_choice=model_choice, groq_api_key=groq_api_key,
        )
        if street_status is not None:
            reply, badge = street_status
            return ChatMessage(
                role="assistant", content=reply, timestamp=now_str,
                badge=badge, branch_code="AREA_STATUS",
            ), None

    applied_turn = None
    if understanding is not None and understanding.source == "ai_uncertain":
        rescued = _fallback_turn(raw_query, understanding.context)
        if (
            (rescued.kind == ChatKind.ROUTE and rescued.intent is not None
             and ((rescued.intent.origin and rescued.intent.destination)
                  or rescued.intent.asks_absolute_guarantee))
            or (rescued.kind == ChatKind.ROUTE
                and bool(rescued.context.origin or rescued.context.destination)
                and bool(rescued.clarification))
            or rescued.kind in (ChatKind.HELP, ChatKind.SOCIAL)
            or (force_fallback and rescued.kind == ChatKind.REPORT and rescued.intent is not None)
            or (rescued.kind == ChatKind.WEATHER and rescued.area)
        ):
            applied_turn = understanding = rescued
        else:
            return ChatMessage(
                role="assistant",
                content=understanding.clarification or "Mình chưa hiểu chắc ý bạn. Bạn thử diễn đạt lại câu hỏi nhé.",
                timestamp=now_str,
                badge=understanding.source,
                branch_code="CLARIFY",
            ), None

    if understanding is not None:
        if understanding.clarification:
            msg = ChatMessage(
                role="assistant",
                content=understanding.clarification,
                timestamp=now_str,
                badge=understanding.source,
                applied_turn=applied_turn,
                branch_code="CLARIFY",
            )
            return _attach_agent_enrichment(
                msg, understanding=understanding, raw_query=raw_query, ui_surface=ui_surface
            ), None
        if understanding.kind == ChatKind.HELP:
            msg = ChatMessage(
                role="assistant", timestamp=now_str, branch_code="HELP",
                content="Cách báo ngập: cho mình tên đường hoặc vị trí, tình trạng ngập và độ sâu nếu biết.\n"
                        "Lưu ý: mình chỉ ghi báo cáo sau khi bạn cung cấp thông tin thực tế.",
                badge=understanding.source,
                applied_turn=applied_turn,
            )
            return _attach_agent_enrichment(
                msg, understanding=understanding, raw_query=raw_query, ui_surface=ui_surface
            ), None
        if understanding.kind == ChatKind.SOCIAL:
            social = understanding.reply or (
                "Cảm ơn bạn!" if "cảm ơn" in raw_query.casefold() else
                "Xin chào! Mình giúp tìm đường, xem mưa và báo ngập."
            )
            msg = ChatMessage(
                role="assistant",
                content=social,
                timestamp=now_str,
                badge=understanding.source,
                branch_code="CHAT",
                applied_turn=applied_turn,
            )
            return _attach_agent_enrichment(
                msg, understanding=understanding, raw_query=raw_query, ui_surface=ui_surface
            ), None
        if understanding.kind == ChatKind.UNSUPPORTED:
            if FloodAwareWebAgent.is_domain_or_place_question(
                raw_query, recent_history=recent_history, prior_trace=prior_trace
            ):
                agent_res = _WEB_AGENT.run_autonomous_agent_turn(
                    raw_query,
                    orchestrator=orchestrator,
                    recent_history=recent_history,
                    prior_trace=prior_trace,
                    force_fallback=force_fallback,
                    model_choice=model_choice,
                    groq_api_key=groq_api_key,
                    ui_surface=ui_surface,
                )
                return _agent_result_to_message(agent_res, timestamp=now_str, branch_code="AGENT_TOOL"), None
            msg = ChatMessage(
                role="assistant", timestamp=now_str, branch_code="REFUSE",
                content="Mình hỗ trợ tìm đường, xem mưa và báo ngập ở Quận 7, Quận 8 và Nhà Bè.",
                badge=understanding.source,
            )
            return _attach_agent_enrichment(
                msg, understanding=understanding, raw_query=raw_query, ui_surface=ui_surface
            ), None
        if understanding.kind == ChatKind.WEATHER:
            ward_match = match_weather_ward_area(raw_query)
            asks_extended_forecast = any(
                k in norm_for_agent for k in ("24h", "24 gio", "48h", "48 gio", "7 ngay", "tuan toi", "ngay mai", "theo gio", "du bao")
            )
            reference = AREA_REFERENCES.get(understanding.area or "")
            if (
                (ward_match is not None and (is_specific_ward_key(ward_match.key) or asks_extended_forecast))
                or (
                    reference is None
                    and FloodAwareWebAgent.extract_in_scope_place(
                        raw_query, recent_history=recent_history, prior_trace=prior_trace
                    ) is not None
                )
            ):
                agent_res = _WEB_AGENT.run_autonomous_agent_turn(
                    raw_query,
                    orchestrator=orchestrator,
                    recent_history=recent_history,
                    prior_trace=prior_trace,
                    force_fallback=force_fallback,
                    model_choice=model_choice,
                    groq_api_key=groq_api_key,
                    ui_surface=ui_surface,
                )
                return _agent_result_to_message(agent_res, timestamp=now_str, branch_code="AGENT_TOOL"), None
            if reference is None:
                msg = ChatMessage(
                    role="assistant", timestamp=now_str, branch_code="AREA_STATUS",
                    content="Bạn muốn xem mưa ở Quận 7, Quận 8 hay Nhà Bè?",
                    badge=understanding.source,
                    applied_turn=applied_turn,
                )
                return _attach_agent_enrichment(
                    msg, understanding=understanding, raw_query=raw_query, ui_surface=ui_surface
                ), None
            reply, badge = render_area_status(
                reference, offline=force_fallback,
                rain_service=getattr(orchestrator, "rain_service", None),
                user_query=raw_query, model_choice=model_choice,
                groq_api_key=groq_api_key, compact=True,
            )
            msg = ChatMessage(
                role="assistant",
                content=reply,
                timestamp=now_str,
                badge=badge,
                branch_code="AREA_STATUS",
                applied_turn=applied_turn,
            )
            return _attach_agent_enrichment(
                msg, understanding=understanding, area=reference.area, raw_query=raw_query, ui_surface=ui_surface
            ), None
        known_intent = understanding.intent
        override_vehicle = None
        override_rain = understanding.explicit_rain

    area_reference = area_status_reference(raw_query) if known_intent is None and not observation else None
    chat_intent = (
        ChatIntent.AREA_STATUS if area_reference is not None else
        ChatIntent.SOCIAL if known_intent is None and is_conversational_greeting_or_status(raw_query)
        else ChatIntent.PIPELINE
    )
    if chat_intent == ChatIntent.AREA_STATUS:
        assert area_reference is not None
        reply, badge = render_area_status(
            area_reference,
            offline=force_fallback,
            rain_service=getattr(orchestrator, "rain_service", None),
            user_query=raw_query,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )
        msg = ChatMessage(
            role="assistant", content=reply, timestamp=now_str,
            badge=badge, branch_code="AREA_STATUS",
        )
        return _attach_agent_enrichment(
            msg, area=area_reference.area, raw_query=raw_query, ui_surface=ui_surface
        ), None

    if known_intent is None and not observation and is_area_status_question(raw_query):
        live_service = getattr(orchestrator, "rain_service", None)
        if not force_fallback and live_service is not None:
            reply, badge = render_area_status(
                AREA_REFERENCES["quan 7"],
                offline=False,
                rain_service=live_service,
                user_query=raw_query,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
            )
            msg = ChatMessage(
                role="assistant",
                content=(
                    reply
                    + " Bạn muốn xem ước tính mưa tại Quận 7, Quận 8 hay Nhà Bè? "
                    "Hãy chọn một khu vực để mình lấy ước tính mưa gần hiện tại tại điểm tham chiếu."
                ),
                timestamp=now_str,
                badge=badge,
                branch_code="AREA_STATUS",
            )
            return _attach_agent_enrichment(msg, raw_query=raw_query, ui_surface=ui_surface), None
        msg = ChatMessage(
            role="assistant",
            content="Bạn muốn xem ước tính mưa tại Quận 7, Quận 8 hay Nhà Bè? "
                    "Hãy chọn một khu vực để mình lấy ước tính mưa gần hiện tại tại điểm tham chiếu.",
            timestamp=now_str,
            badge="AREA_STATUS • Cần chọn khu vực",
            branch_code="AREA_STATUS",
        )
        return _attach_agent_enrichment(msg, raw_query=raw_query, ui_surface=ui_surface), None

    if chat_intent == ChatIntent.SOCIAL:
        norm_social = normalize_for_security(raw_query)
        live_service = getattr(orchestrator, "rain_service", None)
        if (
            not force_fallback
            and live_service is not None
            and any(
                k in norm_social
                for k in ("hom nay", "ntn", "the nao", "thoi tiet", "tinh hinh", "sao roi", "trieu cuong", "ra sao")
            )
        ):
            reply, badge = render_area_status(
                AREA_REFERENCES["quan 7"],
                offline=False,
                rain_service=live_service,
                user_query=raw_query,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
            )
            msg = ChatMessage(
                role="assistant",
                content=reply,
                timestamp=now_str,
                badge=badge,
                branch_code="AREA_STATUS",
            )
            return _attach_agent_enrichment(msg, area="Quận 7", raw_query=raw_query, ui_surface=ui_surface), None
        reply_text, badge_text = generate_conversational_reply_with_badge(
            raw_query=raw_query,
            active_rain=eff_rain,
            active_vehicle=eff_vehicle,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )
        msg = ChatMessage(
            role="assistant",
            content=reply_text,
            timestamp=now_str,
            badge=badge_text,
            branch_code="CHAT",
        )
        return _attach_agent_enrichment(msg, raw_query=raw_query, ui_surface=ui_surface), None

    trace = orchestrator.run(
        raw_query=raw_query,
        override_rain_level=override_rain,
        override_vehicle_type=override_vehicle,
        force_fallback=force_fallback,
        model_choice=model_choice,
        known_intent=known_intent,
        groq_api_key=groq_api_key,
    )

    branch_labels: Dict[RouteBranch, str] = {
        RouteBranch.COMPUTE: "COMPUTE • Kết quả tính toán",
        RouteBranch.WARN: "⚠️ WARN • Kết quả chỉ để tham khảo",
        RouteBranch.CLARIFY: "🔵 CLARIFY • Cần làm rõ địa điểm",
        RouteBranch.REPORT: "🟣 REPORT • Đã ghi nhận báo ngập cộng đồng",
        RouteBranch.REFUSE: "🔴 REFUSE • Từ chối yêu cầu ngoài phạm vi/cam kết",
    }

    route_summary = None
    if trace.computation:
        c = trace.computation
        status = getattr(c, "route_status", "unverified")
        if trace.decision.branch == RouteBranch.WARN or status == "reference_only":
            route_summary = "⚠️ Chỉ để tham khảo; chưa xác nhận tuyến đạt ngưỡng."
        elif status != "meets_threshold":
            route_summary = "⚠️ Chưa kiểm chứng lộ trình."
        else:
            route_summary = (
                f"Ngắn nhất: {c.shortest_path.total_length_m:.0f}m "
                f"(điểm rủi ro tương đối {c.shortest_path.average_risk_score:.2f}) | "
                f"Tuyến đạt ngưỡng mô hình: {c.flood_aware_path.total_length_m:.0f}m "
                f"(điểm rủi ro tương đối {c.flood_aware_path.average_risk_score:.2f}). "
                + _RISK_NOTE
            )

    content = trace.final_response.natural_language_answer
    details = None
    if understanding is not None and trace.computation is not None:
        computation = trace.computation
        status = getattr(computation.route_status, "value", computation.route_status)
        short_m = computation.shortest_path.total_length_m
        candidate_m = computation.flood_aware_path.total_length_m
        extra_m = computation.distance_overhead_m
        lead = (
            "⚠️ Chỉ để tham khảo: tuyến có đoạn vượt ngưỡng mô hình. "
            if status == "reference_only" else
            "⚠️ Chỉ để tham khảo: chưa xác nhận tuyến đạt ngưỡng. "
            if status != "meets_threshold" or trace.decision.branch == RouteBranch.WARN else ""
        )
        candidate_label = (
            "tuyến ít rủi ro hơn" if computation.flood_aware_path.average_risk_score
            < computation.shortest_path.average_risk_score else "tuyến thay thế"
        )
        short_ids = getattr(computation.shortest_path, "node_ids", None)
        candidate_ids = getattr(computation.flood_aware_path, "node_ids", None)
        same_route = (
            (short_ids is not None and list(short_ids) == list(candidate_ids or []))
            or abs(candidate_m - short_m) < 1.0
        )
        if same_route:
            content = (
                f"{lead}Từ {trace.intent.origin} đến {trace.intent.destination}: "
                f"tuyến ngắn nhất {short_m:.0f} m cũng là tuyến ít rủi ro nhất, không cần đi vòng. "
                "Đây là ước lượng, không đảm bảo không ngập."
            )
        else:
            content = (
                f"Từ {trace.intent.origin} đến {trace.intent.destination}.\n"
                f"Tuyến ngắn nhất: {short_m:.0f} m.\n"
                f"{candidate_label.capitalize()}: {candidate_m:.0f} m "
                f"(dài thêm {extra_m:.0f} m).\n"
                f"Lưu ý: {lead}Đây là ước lượng, không đảm bảo không ngập."
            )
        rain_source = trace.rain_context.get("source", "default")
        if rain_source == "Open-Meteo":
            content += "\nNguồn mưa: Open-Meteo."
        elif rain_source == "user":
            content += "\nNguồn mưa: theo mô tả của bạn."
        else:
            content += "\nNguồn mưa: mức mặc định do chưa có dữ liệu hiện tại."
        details = trace.final_response.natural_language_answer
        route_summary = None
    if understanding is not None:
        if understanding.corrections:
            corrections = "; ".join(
                f"“{original}” là “{corrected}”"
                for original, corrected in understanding.corrections
            )
            content = f"Mình hiểu {corrections}.\n{content}"
        if understanding.secondary_weather_area:
            reference = AREA_REFERENCES.get(understanding.secondary_weather_area)
            if reference is not None:
                weather, _ = render_area_status(
                    reference, offline=force_fallback,
                    rain_service=getattr(orchestrator, "rain_service", None),
                    compact=True,
                )
                content += f"\n{weather}"
    assistant_msg = ChatMessage(
        role="assistant",
        content=content,
        timestamp=now_str,
        badge=(branch_labels.get(trace.decision.branch, trace.decision.branch.value.upper())
               + (" • Ý định: AI" if trace.intent.extraction_source == "llm" else " • Ý định: quy tắc")
               + (" • Diễn đạt: Gemini" if "💬 Gemini:" in trace.final_response.natural_language_answer
                  else " • Trả lời: mẫu cố định")),
        branch_code=trace.decision.branch.value.upper(),
        route_summary=route_summary,
        details=details,
        applied_turn=applied_turn,
    )
    _attach_agent_enrichment(
        assistant_msg,
        trace=trace,
        understanding=understanding,
        raw_query=raw_query,
        enable_llm=bool(
            not force_fallback
            and model_choice != "offline"
            and hasattr(orchestrator, "db_manager")
        ),
        model_choice=model_choice,
        groq_api_key=groq_api_key,
        ui_surface=ui_surface,
    )
    if (trace.computation is not None and understanding is not None
            and understanding.kind == ChatKind.ROUTE and trace.intent.destination):
        prompt = "Điểm đến có ngập không?"
        existing = assistant_msg.follow_up_prompts or []
        prompt_key = normalize_for_security(prompt)
        assistant_msg.follow_up_prompts = [
            prompt, *(item for item in existing if normalize_for_security(item) != prompt_key),
        ][:4]
    return assistant_msg, trace
