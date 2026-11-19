"""
src/ui/chat_assistant.py
Bộ trợ lý hội thoại đa lượt (Multi-turn Chat Assistant) cho giao diện Web Apple Liquid Glass.
Hỗ trợ Multi-Model AI (Gemini Flash Lite, Groq Llama 3.3 70B, Auto-Cascade):
1. Trò chuyện tự nhiên (Chào hỏi: "xin chào", hỏi thăm tình hình: "hôm nay ntn", thời tiết, thủy triều, hướng dẫn sử dụng).
2. Tự động kích hoạt Pipeline 7 bước (FloodPipelineOrchestrator) khi người dùng hỏi lộ trình hoặc báo cáo ngập,
   đồng thời cập nhật Bản đồ 2D/3D, Mặt cắt OpenRouteService và Biểu đồ Thủy triều theo thời gian thực.
"""

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from src.ui.vn_time import now_vn
from src.ai.area_status import (
    AREA_REFERENCES,
    ChatIntent,
    area_status_reference,
    is_area_status_question,
    render_area_status,
)
from src.ai.guardrails import (
    contains_secret_leak,
    detect_prompt_injection,
    normalize_for_security,
    safe_refusal_message,
)
from src.ai.llm_provider import execute_llm_request
from src.ai.location_status import render_street_status
from src.ai.conversation_context import ChatKind, ChatTurnResult
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator, PipelineExecutionTrace
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch, VehicleType


@dataclass
class ChatMessage:

    role: str  # "user" hoặc "assistant"
    content: str
    timestamp: str
    badge: Optional[str] = None
    branch_code: Optional[str] = None
    route_summary: Optional[str] = None
    details: Optional[str] = None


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
    if detect_prompt_injection(raw_query) or contains_secret_leak(raw_query, (groq_api_key,)):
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
    if detect_prompt_injection(raw_query) or contains_secret_leak(raw_query, (groq_api_key,)):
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

    if understanding is not None and understanding.source in ("ai_unavailable", "ai_uncertain"):
        return ChatMessage(
            role="assistant", content=understanding.clarification or "Trợ lý AI tạm chưa phản hồi.",
            timestamp=now_str, badge=understanding.source, branch_code="CLARIFY",
        ), None

    observation = bool(re.search(
        r"\b(?:dang|bi) ngap\b|\bngap (?:toi|den|ngang|qua|nua|sau|nhe)\b",
        normalize_for_security(raw_query),
    )) and not raw_query.rstrip().endswith("?")
    if (is_area_status_question(raw_query) and not observation
            and (understanding is None or understanding.kind not in (ChatKind.REPORT, ChatKind.ROUTE))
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

    if understanding is not None:
        if understanding.clarification:
            return ChatMessage(role="assistant", content=understanding.clarification,
                               timestamp=now_str, badge=understanding.source,
                               branch_code="CLARIFY"), None
        if understanding.kind == ChatKind.HELP:
            return ChatMessage(
                role="assistant", timestamp=now_str, branch_code="HELP",
                content="Cách báo ngập: cho mình tên đường hoặc vị trí, tình trạng ngập và độ sâu nếu biết.\n"
                        "Lưu ý: mình chỉ ghi báo cáo sau khi bạn cung cấp thông tin thực tế.",
                badge=understanding.source,
            ), None
        if understanding.kind == ChatKind.SOCIAL:
            social = understanding.reply or (
                "Cảm ơn bạn!" if "cảm ơn" in raw_query.casefold() else
                "Xin chào! Mình có thể tìm đường, xem mưa hoặc giúp bạn báo ngập ở Quận 7, Quận 8 và Nhà Bè."
            )
            return ChatMessage(role="assistant", content=social, timestamp=now_str,
                               badge=understanding.source, branch_code="CHAT"), None
        if understanding.kind == ChatKind.UNSUPPORTED:
            return ChatMessage(
                role="assistant", timestamp=now_str, branch_code="REFUSE",
                content="Mình hỗ trợ tìm đường, xem mưa và báo ngập ở Quận 7, Quận 8 và Nhà Bè.",
                badge=understanding.source,
            ), None
        if understanding.kind == ChatKind.WEATHER:
            reference = AREA_REFERENCES.get(understanding.area or "")
            if reference is None:
                return ChatMessage(
                    role="assistant", timestamp=now_str, branch_code="AREA_STATUS",
                    content="Bạn muốn xem mưa ở Quận 7, Quận 8 hay Nhà Bè?",
                    badge=understanding.source,
                ), None
            reply, badge = render_area_status(
                reference, offline=force_fallback,
                rain_service=getattr(orchestrator, "rain_service", None),
                user_query=raw_query, model_choice=model_choice,
                groq_api_key=groq_api_key, compact=True,
            )
            return ChatMessage(role="assistant", content=reply, timestamp=now_str,
                               badge=badge, branch_code="AREA_STATUS"), None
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
        return ChatMessage(
            role="assistant", content=reply, timestamp=now_str,
            badge=badge, branch_code="AREA_STATUS",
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
            return ChatMessage(
                role="assistant",
                content=(
                    reply
                    + " Bạn muốn xem ước tính mưa tại Quận 7, Quận 8 hay Nhà Bè? "
                    "Hãy chọn một khu vực để mình lấy ước tính mưa gần hiện tại tại điểm tham chiếu."
                ),
                timestamp=now_str,
                badge=badge,
                branch_code="AREA_STATUS",
            ), None
        return ChatMessage(
            role="assistant",
            content="Bạn muốn xem ước tính mưa tại Quận 7, Quận 8 hay Nhà Bè? "
                    "Hãy chọn một khu vực để mình lấy ước tính mưa gần hiện tại tại điểm tham chiếu.",
            timestamp=now_str,
            badge="AREA_STATUS • Cần chọn khu vực",
            branch_code="AREA_STATUS",
        ), None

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
            return (
                ChatMessage(
                    role="assistant",
                    content=reply,
                    timestamp=now_str,
                    badge=badge,
                    branch_code="AREA_STATUS",
                ),
                None,
            )
        reply_text, badge_text = generate_conversational_reply_with_badge(
            raw_query=raw_query,
            active_rain=eff_rain,
            active_vehicle=eff_vehicle,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )
        return (
            ChatMessage(
                role="assistant",
                content=reply_text,
                timestamp=now_str,
                badge=badge_text,
                branch_code="CHAT",
            ),
            None,
        )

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
    )
    return assistant_msg, trace
