"""
src/ai/response_generator.py
Bước 7 (RESPOND): Diễn đạt kết quả tính toán đã kiểm chứng thành câu trả lời tiếng Việt tự nhiên.
Tuyệt đối không tự bịa số liệu, và luôn kèm thông điệp ước lượng rủi ro (Agent.md).
Hỗ trợ Multi-Model AI (Gemini Flash Lite, Groq Llama 3.3, Auto-Cascade).
"""

import logging
import os
from typing import Any, Optional
from dotenv import load_dotenv

from src.ai.fallback_rules import generate_response_fallback
from src.ai.llm_provider import execute_llm_request
from src.schemas.pipeline_schemas import (
    ComputationResult,
    RouteBranch,
    RoutingDecision,
)

logger = logging.getLogger(__name__)

_UNSET = object()


class ResponseGenerator:
    """
    Module RESPOND trong Pipeline 7 bước.
    Dùng Multi-Model AI (Gemini/Groq với Auto-Cascade) để diễn đạt mượt mà
    hoặc dùng Fallback template tĩnh khi mất mạng/hết quota.
    """

    def __init__(self, api_key: Any = _UNSET, model_name: Optional[str] = None):
        load_dotenv(override=True)
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _UNSET else api_key
        self.display_model_name = os.getenv("GEMINI_DISPLAY_MODEL", "Gemini 3.5 Flash Lite")
        self.model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.api_endpoint = os.getenv("GEMINI_API_ENDPOINT", "gemini-3.5-flash-lite")
        self._genai = None

    def generate(
        self,
        decision: RoutingDecision,
        computation: Optional[ComputationResult] = None,
        origin_name: Optional[str] = None,
        dest_name: Optional[str] = None,
        force_fallback: bool = False,
        model_choice: Optional[str] = None,
        groq_api_key: Optional[str] = None,
    ) -> str:
        """
        Sinh câu trả lời tiếng Việt cho người dùng dựa trên RoutingDecision và ComputationResult.
        Nếu nhánh là REFUSE, REPORT, CLARIFY hoặc mất mạng -> dùng ngay phản hồi chuẩn.
        """
        # Các nhánh không cần tính toán Dijkstra hoặc chế độ offline -> trả về template tất định ngay
        if (
            force_fallback
            or decision.branch in (RouteBranch.REFUSE, RouteBranch.REPORT, RouteBranch.CLARIFY)
            or computation is None
        ):
            return generate_response_fallback(decision, computation, origin_name, dest_name)

        # Hỗ trợ MockGenAI cho backward compatibility trong automated unit tests
        if self._genai is not None and self.api_key:
            warn_text = " ".join(decision.warning_messages) if decision.warning_messages else "Không có"
            prompt = self._build_prompt(decision, computation, origin_name, dest_name, warn_text)
            try:
                model = self._genai.GenerativeModel(self.api_endpoint)
                res = model.generate_content(prompt, request_options={"timeout": 15.0})
                text = res.text.strip() if res and hasattr(res, "text") and res.text else ""
                if text:
                    return text
                logger.warning("[AI] Gemini returned an empty response; using static fallback.")
            except Exception as exc:
                logger.warning(
                    "[AI] Gemini response generation failed (%s); using static fallback.",
                    type(exc).__name__,
                )
            return generate_response_fallback(decision, computation, origin_name, dest_name)

        # Kiểm tra nếu không có bất kỳ API key nào
        has_any_key = bool(self.api_key or groq_api_key or os.getenv("GROQ_API_KEY"))
        if not has_any_key:
            return generate_response_fallback(decision, computation, origin_name, dest_name)

        warn_text = " ".join(decision.warning_messages) if decision.warning_messages else "Không có"
        prompt = self._build_prompt(decision, computation, origin_name, dest_name, warn_text)
        system_instruction = (
            "Bạn là Trợ lý Giao thông Tránh ngập (Flood-Aware Route Assistant) tại TP.HCM. "
            "Hãy diễn đạt kết quả tìm đường thành 3-4 câu tiếng Việt thân thiện, rõ ràng, "
            "giữ nguyên 100% các con số khoảng cách và rủi ro. Nhắc người dùng đây là ước lượng rủi ro tương đối."
        )

        active_choice = model_choice or self.model_name or "auto"
        res = execute_llm_request(
            prompt=prompt,
            system_prompt=system_instruction,
            json_mode=False,
            model_choice=active_choice,
            gemini_api_key=self.api_key,
            groq_api_key=groq_api_key,
            timeout=12.0,
        )

        if not res.is_fallback and res.text:
            return res.text

        logger.warning("[AI] AI response generation failed; using static fallback.")
        return generate_response_fallback(decision, computation, origin_name, dest_name)

    @staticmethod
    def _build_prompt(
        decision: RoutingDecision,
        computation: ComputationResult,
        origin_name: Optional[str],
        dest_name: Optional[str],
        warn_text: str,
    ) -> str:
        return f"""
Bạn là Trợ lý Giao thông Tránh ngập (Flood-Aware Route Assistant) tại Quận 7, TP.HCM.
Hãy diễn đạt kết quả tìm đường dưới đây thành 3-4 câu tiếng Việt thân thiện, rõ ràng, giữ nguyên 100% các con số:
- Điểm đi: {origin_name} -> Điểm đến: {dest_name}
- Cảnh báo thời tiết/hệ thống: {warn_text}
- Tuyến ngắn nhất (P_short): dài {computation.shortest_path.total_length_m}m, rủi ro ngập trung bình {computation.shortest_path.average_risk_score * 100:.0f}%, độ trũng sâu nhất {computation.shortest_path.max_sink_depth_m}m.
- Tuyến tránh ngập (P_safe): dài {computation.flood_aware_path.total_length_m}m (đi xa hơn +{computation.distance_overhead_m}m, tương đương +{computation.distance_overhead_percent}%), rủi ro ngập chỉ còn {computation.flood_aware_path.average_risk_score * 100:.0f}% (giảm {computation.risk_reduction_percent}% rủi ro).
Lưu ý bắt buộc: Nhắc người dùng đây là ước lượng rủi ro tương đối, không cam kết 100% không ngập.
"""
