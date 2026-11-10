"""
src/ui/chat_assistant.py
Bộ trợ lý hội thoại đa lượt (Multi-turn Chat Assistant) cho giao diện Web Apple Liquid Glass.
Hỗ trợ Multi-Model AI (Gemini Flash Lite, Groq Llama 3.3 70B, Auto-Cascade):
1. Trò chuyện tự nhiên (Chào hỏi: "xin chào", hỏi thăm tình hình: "hôm nay ntn", thời tiết, thủy triều, hướng dẫn sử dụng).
2. Tự động kích hoạt Pipeline 7 bước (FloodPipelineOrchestrator) khi người dùng hỏi lộ trình hoặc báo cáo ngập,
   đồng thời cập nhật Bản đồ 2D/3D, Mặt cắt OpenRouteService và Biểu đồ Thủy triều theo thời gian thực.
"""

import html
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dotenv import load_dotenv

from src.ai.guardrails import (
    contains_secret_leak,
    detect_prompt_injection,
    safe_refusal_message,
)
from src.ai.llm_provider import execute_llm_request
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator, PipelineExecutionTrace
from src.deterministic.spatial_utils import strip_vietnamese_accents
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch, VehicleType


@dataclass
class ChatMessage:

    role: str  # "user" hoặc "assistant"
    content: str
    timestamp: str
    badge: Optional[str] = None
    branch_code: Optional[str] = None
    route_summary: Optional[str] = None


CONVERSATIONAL_PATTERNS = [
    r"\bxin chao\b",
    r"\bchao ban\b",
    r"\bchao\b",
    r"\bhello\b",
    r"\bhi\b",
    r"\bhey\b",
    r"\balo\b",
    r"\bhom nay\b",
    r"\bntn\b",
    r"\bthe nao\b",
    r"\bra sao\b",
    r"\bsao roi\b",
    r"\bthoi tiet\b",
    r"\btinh hinh\b",
    r"\bban la ai\b",
    r"\bban ten gi\b",
    r"\bgiup duoc gi\b",
    r"\blam duoc gi\b",
    r"\bhuong dan\b",
    r"\bcam on\b",
    r"\bthank\b",
    r"\btks\b",
    r"\bok\b",
    r"\boke\b",
    r"\nhiet do\b",
    r"\btrieu cuong\b",
]

ROUTE_INTENT_INDICATORS = [
    r"\btu\b.+\b(?:den|toi|ve|qua|di|sang|ra)\b",
    r"\bdi duong nao\b",
    r"\bdi nga nao\b",
    r"\blo trinh\b",
    r"\bchi duong\b",
    r"\btranh ngap\b",
    r"\bdo ngap\b",
    r"\bbao ngap\b",
    r"\bdang ngap\b",
    r"\bcam ket 100\b",
]


def is_conversational_greeting_or_status(raw_text: str) -> bool:
    """
    Kiểm tra xem tin nhắn của người dùng có phải là câu chào hỏi / hỏi thăm tình hình chung
    (VD: "xin chào", "hôm nay ntn", "thời tiết hôm nay sao", "bạn là ai") hay không.
    Nếu câu có chứa cấu trúc hỏi đường A -> B hoặc báo ngập cụ thể thì luôn ưu tiên Pipeline 7 bước.
    """
    norm = strip_vietnamese_accents(raw_text)
    if not norm:
        return False

    # Nếu có dấu hiệu hỏi đường hoặc báo ngập rõ ràng -> Chạy Pipeline 7 bước
    for pattern in ROUTE_INTENT_INDICATORS:
        if re.search(pattern, norm):
            return False

    # Nếu khớp với các mẫu chào hỏi / hỏi thăm hôm nay ntn
    for pattern in CONVERSATIONAL_PATTERNS:
        if re.search(pattern, norm):
            return True

    # Các câu ngắn <= 4 từ không chứa tên địa danh thường là câu xã giao
    words = norm.split()
    if len(words) <= 3 and any(w in ("chao", "hi", "hello", "alo", "ok", "oke", "ntn", "sao") for w in words):
        return True

    return False


def _get_static_conversational_reply(
    norm: str,
    rain_status: str,
    vehicle_status: str,
) -> str:
    """Fallback trò chuyện thông minh tức thì (0ms) khi offline hoặc không có API key."""
    if any(k in norm for k in ["hom nay", "ntn", "the nao", "thoi tiet", "tinh hinh", "sao roi", "trieu cuong"]):
        return (
            f"Chào bạn! 👋 Tình hình giao thông & thủy văn **hôm nay tại khu vực Nam Sài Gòn (Quận 7, Quận 8, Nhà Bè)** như sau:\n\n"
            f"- 🌧️ **Thời tiết hiện tại:** {rain_status}.\n"
            f"- 🌊 **Thủy triều trạm Phú An:** Đỉnh triều dao động quanh mức **1.46m – 1.54m** (tiệm cận mức Báo động II).\n"
            f"- ⚠️ **Các điểm trũng cần chú ý:** Trục **Nguyễn Hữu Thọ, Huỳnh Tấn Phát, Trần Xuân Soạn** dễ đọng nước sâu nếu mưa lớn kéo dài; trong khi trục **Nguyễn Thị Thập, Nguyễn Văn Linh, Tạ Quang Bửu** giữ cốt nền cao ráo.\n\n"
            f"Bạn dự định di chuyển bằng **{vehicle_status}** từ đâu đến đâu hôm nay để mình phân tích lộ trình an toàn nhé?"
        )

    if any(k in norm for k in ["cam on", "thank", "tks", "ok", "oke"]):
        return (
            "Rất vui được hỗ trợ bạn! 🌟 Nếu trên đường di chuyển bạn thấy điểm nào ngập mới hoặc muốn đổi lộ trình sang địa điểm khác tại Quận 7, Quận 8, Nhà Bè thì cứ nhắn cho mình bất cứ lúc nào nhé. Chúc bạn thượng lộ bình an!"
        )

    return (
        f"Xin chào bạn! 👋 Mình là **Flood-Aware Route Assistant** — Trợ lý AI Tìm đường Tránh ngập 3D khu vực **Quận 7, Quận 8 & Nhà Bè**.\n\n"
        f"- 🛵 **Cấu hình hiện tại:** {vehicle_status} | {rain_status}.\n"
        f"- 🗺️ **Mình có thể giúp bạn:** Tìm song song 2 lộ trình (**Ngắn nhất** vs **Tránh ngập an toàn**), mô phỏng bản đồ đô thị 3D, mặt cắt địa hình lòng chảo và cập nhật báo ngập cộng đồng.\n\n"
        f"💡 *Bạn có thể hỏi mình kiểu: \"Hôm nay thế nào?\", hoặc \"Mưa to đi từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi ngả nào?\" nhé!*"
    )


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
    """
    Sinh câu trả lời hội thoại kèm badge hiển thị tên model và độ trễ thực tế.
    """
    # Guardrail: chặn Prompt Injection trước khi ghép câu người dùng vào prompt LLM.
    if detect_prompt_injection(raw_query):
        return safe_refusal_message(), "🛡️ Guardrail • Đã chặn Prompt Injection"

    norm = strip_vietnamese_accents(raw_query)

    rain_desc_map = {
        RainLevel.NONE: "Trời khô ráo, không mưa (Hệ số rủi ro mưa γ = 0.0)",
        RainLevel.LIGHT: "Mưa nhỏ rải rác (Hệ số rủi ro mưa γ = 0.5)",
        RainLevel.MEDIUM: "Mưa vừa (Hệ số rủi ro mưa γ = 1.0)",
        RainLevel.HEAVY: "Mưa rất to, cảnh báo ngập diện rộng (Hệ số rủi ro mưa γ = 2.0)",
    }
    vehicle_desc_map = {
        VehicleType.SCOOTER: "Xe tay ga (Ngưỡng ngập an toàn: 15cm)",
        VehicleType.MOTORBIKE: "Xe số / Côn tay (Ngưỡng ngập an toàn: 25cm)",
        VehicleType.CAR: "Ô tô con (Ngưỡng ngập an toàn: 45cm)",
    }

    rain_status = rain_desc_map.get(active_rain, "Mưa vừa")
    vehicle_status = vehicle_desc_map.get(active_vehicle, "Xe tay ga (15cm)")

    if not force_fallback:
        prompt = f"""
Bạn là Trợ lý AI Thông minh "FloodAware" (Chuyên gia Tìm đường Tránh ngập 3D tại Quận 7, Quận 8 và Nhà Bè - TP.HCM).
Người dùng vừa nhắn trong khung chat: "{raw_query}"

Thông tin hệ thống hôm nay:
- Trạng thái thời tiết đang cấu hình: {rain_status}
- Phương tiện đang chọn: {vehicle_status}
- Mực nước trạm Phú An (Sông Sài Gòn): ~1.48m (Xấp xỉ Báo động II khi kết hợp mưa).
- Các tuyến rốn ngập cần lưu ý: Nguyễn Hữu Thọ, Huỳnh Tấn Phát, Trần Xuân Soạn (độ trũng lòng chảo 35–120cm).
- Các đại lộ cốt nền cao an toàn: Nguyễn Thị Thập, Nguyễn Văn Linh, Nguyễn Lương Bằng, Tạ Quang Bửu.

Hãy trả lời tự nhiên, ấm áp, súc tích (khoảng 3-4 câu tiếng Việt), giải đáp đúng ý người dùng và gợi ý họ nhập Điểm đi -> Điểm đến để bạn tìm lộ trình tránh ngập tối ưu.
"""
        res = execute_llm_request(
            prompt=prompt,
            system_prompt="Bạn là Trợ lý AI Thông minh FloodAware tại TP.HCM. Trả lời thân thiện, ngắn gọn và hữu ích.",
            json_mode=False,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
            timeout=10.0,
        )
        if not res.is_fallback and res.text:
            # Guardrail: không trả về UI nếu LLM vô tình làm lộ API key/secret.
            if contains_secret_leak(res.text):
                return safe_refusal_message(), "🛡️ Guardrail • Đã chặn rò rỉ dữ liệu"
            return res.text, res.badge_text

    static_text = _get_static_conversational_reply(norm, rain_status, vehicle_status)
    return static_text, "🛡️ Offline Fallback • 0ms"


def process_user_chat_turn(
    raw_query: str,
    orchestrator: FloodPipelineOrchestrator,
    override_rain: Optional[RainLevel] = None,
    override_vehicle: Optional[VehicleType] = None,
    force_fallback: bool = False,
    model_choice: str = "auto",
    known_intent: Optional[ExtractedIntent] = None,
    groq_api_key: Optional[str] = None,
) -> Tuple[ChatMessage, Optional[PipelineExecutionTrace]]:
    """
    Xử lý 1 lượt tin nhắn từ khung chat:
    - Nếu là câu chào hỏi / hỏi thăm tình hình ("xin chào", "hôm nay ntn") -> Trả lời hội thoại thân thiện, giữ nguyên bản đồ hiện tại.
    - Nếu là câu hỏi tìm đường / báo ngập -> Chạy Pipeline 7 bước và trả về cả ChatMessage lẫn PipelineExecutionTrace.
    """
    now_str = datetime.now().strftime("%H:%M")
    eff_rain = override_rain or RainLevel.MEDIUM
    eff_vehicle = override_vehicle or VehicleType.SCOOTER

    # Guardrail: chặn Prompt Injection trước cả nhánh hội thoại lẫn Pipeline 7 bước.
    if detect_prompt_injection(raw_query):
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

    if is_conversational_greeting_or_status(raw_query) and known_intent is None:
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
        RouteBranch.COMPUTE: "🟢 COMPUTE • Đã tính 2 tuyến Dijkstra",
        RouteBranch.WARN: "🟠 WARN • Cảnh báo mưa/triều & Tìm đường tránh ngập",
        RouteBranch.CLARIFY: "🔵 CLARIFY • Cần làm rõ địa điểm",
        RouteBranch.REPORT: "🟣 REPORT • Đã ghi nhận báo ngập cộng đồng",
        RouteBranch.REFUSE: "🔴 REFUSE • Từ chối yêu cầu ngoài phạm vi/cam kết",
    }

    route_summary = None
    if trace.computation:
        c = trace.computation
        route_summary = (
            f"🔴 Ngắn nhất: {c.shortest_path.total_length_m:.0f}m (Rủi ro {c.shortest_path.average_risk_score*100:.0f}%) "
            f"➔ 🟢 Tránh ngập: {c.flood_aware_path.total_length_m:.0f}m (Giảm {c.risk_reduction_percent:.1f}% rủi ro)"
        )

    assistant_msg = ChatMessage(
        role="assistant",
        content=trace.final_response.natural_language_answer,
        timestamp=now_str,
        badge=branch_labels.get(trace.decision.branch, trace.decision.branch.value.upper()),
        branch_code=trace.decision.branch.value.upper(),
        route_summary=route_summary,
    )
    return assistant_msg, trace
