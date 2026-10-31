"""
src/ai/response_generator.py
Buoc 7 (RESPOND): Dien dat ket qua tinh toan da kiem chung thanh cau tra loi tieng Viet tu nhien.
Tuyet doi khong tu bịa so lieu, va luon kem thong diep uoc luong rui ro (Agent.md).
"""

import logging
import os
from typing import Optional, Any
from dotenv import load_dotenv

from src.schemas.pipeline_schemas import (
    RoutingDecision,
    RouteBranch,
    ComputationResult,
)
from src.ai.fallback_rules import generate_response_fallback

logger = logging.getLogger(__name__)

_UNSET = object()


class ResponseGenerator:
    """
    Module RESPOND trong Pipeline 7 buoc.
    Dung Gemini de dien dat muot ma hoac dung Fallback template tinh khi mat mang.
    """

    def __init__(self, api_key: Any = _UNSET, model_name: Optional[str] = None):
        load_dotenv(override=True)
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _UNSET else api_key
        self.display_model_name = os.getenv("GEMINI_DISPLAY_MODEL", "Gemini 3.8 Flash")
        self.model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        # Ánh xạ endpoint tối ưu tốc độ cho Google AI Studio: dùng flash-lite phản hồi siêu tốc (<1.5s)
        if "3.8" in str(self.model_name).lower():
            self.api_endpoint = os.getenv("GEMINI_API_ENDPOINT", "gemini-3.5-flash-lite")
        else:
            self.api_endpoint = self.model_name
        self._genai = None

        if self.api_key:
            try:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", FutureWarning)
                    import google.generativeai as genai
                genai.configure(api_key=self.api_key, transport="rest")
                self._genai = genai
            except Exception as exc:
                logger.warning(
                    "[AI] Could not initialize Gemini response generation (%s); using static fallback.",
                    type(exc).__name__,
                )
                self._genai = None

    def generate(
        self,
        decision: RoutingDecision,
        computation: Optional[ComputationResult] = None,
        origin_name: Optional[str] = None,
        dest_name: Optional[str] = None,
        force_fallback: bool = False,
    ) -> str:
        """
        Sinh cau tra loi tieng Viet cho nguoi dung dua tren RoutingDecision va ComputationResult.
        Neu nhanh la REFUSE, REPORT, CLARIFY hoac mat mang -> dung ngay phan hoi chuan.
        """
        # Cac nhanh khong can tinh toan Dijkstra hoac che do offline -> tra ve template tat dinh ngay
        if (
            force_fallback
            or not self._genai
            or not self.api_key
            or decision.branch in (RouteBranch.REFUSE, RouteBranch.REPORT, RouteBranch.CLARIFY)
            or computation is None
        ):
            return generate_response_fallback(decision, computation, origin_name, dest_name)

        warn_text = " ".join(decision.warning_messages) if decision.warning_messages else "Không có"
        prompt = f"""
Bạn là Trợ lý Giao thông Tránh ngập (Flood-Aware Route Assistant) tại Quận 7, TP.HCM.
Hãy diễn đạt kết quả tìm đường dưới đây thành 3-4 câu tiếng Việt thân thiện, rõ ràng, giữ nguyên 100% các con số:
- Điểm đi: {origin_name} -> Điểm đến: {dest_name}
- Cảnh báo thời tiết/hệ thống: {warn_text}
- Tuyến ngắn nhất (P_short): dài {computation.shortest_path.total_length_m}m, rủi ro ngập trung bình {computation.shortest_path.average_risk_score * 100:.0f}%, độ trũng sâu nhất {computation.shortest_path.max_sink_depth_m}m.
- Tuyến tránh ngập (P_safe): dài {computation.flood_aware_path.total_length_m}m (đi xa hơn +{computation.distance_overhead_m}m, tương đương +{computation.distance_overhead_percent}%), rủi ro ngập chỉ còn {computation.flood_aware_path.average_risk_score * 100:.0f}% (giảm {computation.risk_reduction_percent}% rủi ro).
Lưu ý bắt buộc: Nhắc người dùng đây là ước lượng rủi ro tương đối, không cam kết 100% không ngập.
"""
        try:
            model = self._genai.GenerativeModel(self.api_endpoint)
            res = model.generate_content(prompt, request_options={"timeout": 15.0})
            text = res.text.strip()
            if text:
                return text
            logger.warning(
                "[AI] Gemini returned an empty response; using static fallback."
            )
        except Exception as exc:
            logger.warning(
                "[AI] Gemini response generation failed (%s); using static fallback.",
                type(exc).__name__,
            )

        return generate_response_fallback(decision, computation, origin_name, dest_name)
