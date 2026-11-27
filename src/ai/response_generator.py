"""Render every routing branch through deterministic, shared response templates."""

import json
import os
import re
from typing import Any, Dict, Optional

from src.ai.fallback_rules import generate_response_fallback
from src.ai.llm_provider import call_gemini_rest
from src.ai.guardrails import contains_secret_leak, safe_refusal_message
from src.schemas.pipeline_schemas import (
    ComputationResult,
    RoutingDecision,
)


_UNSET = object()

_RAIN_LEVEL_VN = {"none": "không mưa", "light": "mưa nhỏ", "medium": "mưa vừa", "heavy": "mưa lớn"}


def _clock(stamp: Any) -> str:
    """'2026-11-27T14:00:00+07:00' → '14:00 27/11'; chuỗi không đọc được thì trả nguyên."""
    from datetime import datetime

    try:
        moment = stamp if isinstance(stamp, datetime) else datetime.fromisoformat(str(stamp))
    except (TypeError, ValueError):
        return str(stamp)
    return moment.strftime("%H:%M %d/%m")


class ResponseGenerator:
    """Render verified facts and optionally add a tightly limited Gemini sentence."""

    def __init__(self, api_key: Any = _UNSET, model_name: Optional[str] = None) -> None:
        """Khởi tạo mẫu trả lời với Gemini diễn đạt bổ sung tùy chọn.

        Args:
            api_key: Khóa Gemini; bỏ qua để đọc biến môi trường, None để tắt.
            model_name: Model Gemini dùng khi bật AI_NARRATION_ENABLED.
        """
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _UNSET else api_key
        self.display_model_name = os.getenv("GEMINI_DISPLAY_MODEL", "Gemini 3.5 Flash Lite")
        self.model_name: str = model_name or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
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
        rain_context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Diễn đạt dữ kiện tuyến, giữ nguyên số liệu và chặn suy diễn AI.

        Args:
            decision: Nhánh xử lý và cảnh báo từ router.
            computation: Kết quả định tuyến đã tính, nếu có.
            origin_name: Tên điểm đi để hiển thị.
            dest_name: Tên điểm đến để hiển thị.
            force_fallback: Bỏ qua lượt Gemini diễn đạt bổ sung khi True.
            model_choice: Lựa chọn model, gồm chế độ offline.
            groq_api_key: Khóa Groq để kiểm tra rò rỉ trong câu trả lời.
            rain_context: Dữ liệu mưa và nguồn do pipeline cung cấp.

        Returns:
            Câu trả lời theo mẫu và câu Gemini tùy chọn đã được kiểm tra.
        """
        answer = generate_response_fallback(decision, computation, origin_name, dest_name)
        if contains_secret_leak(answer, (self.api_key, groq_api_key)):
            return safe_refusal_message()
        if computation is None:
            return answer
        rain = rain_context or {}
        if rain.get("source") == "Open-Meteo":
            # Trình bày cho người đọc: giờ:phút thay chuỗi ISO, tên mức mưa tiếng Việt thay mã enum,
            # bỏ tọa độ và đường dẫn thô (số liệu mm/giờ và nguồn giữ nguyên để kiểm chứng).
            level = _RAIN_LEVEL_VN.get(str(rain.get("rain_level")), str(rain.get("rain_level")))
            note = (
                f"Mưa {rain['mm_per_hour']:.1f} mm/giờ ({level}) lúc {_clock(rain.get('valid_at'))} "
                f"tại điểm giữa tuyến. {rain['label']}. Nguồn: Open-Meteo."
            )
        else:
            note = rain.get("label", "Mức mưa mặc định của mô hình; chưa có dữ liệu mưa hiện tại")
        answer += f"\n\n🌧️ {note}"
        if (
            force_fallback or not self.api_key or os.getenv("AI_NARRATION_ENABLED", "0") != "1"
            or model_choice == "offline"
        ):
            return answer
        try:
            facts = {
                "route_status": computation.route_status.value,
                "risk_reduction_percent": computation.risk_reduction_percent,
                "rain_level": rain.get("rain_level"),
            }
            prompt = (
                "Viết đúng một câu tiếng Việt dưới 180 ký tự diễn giải thận trọng về rủi ro "
                "từ JSON sau. Chỉ trả JSON {\"sentence\": string}. Không viết số, tên địa danh, "
                "chỉ dẫn rẽ, mưa/triều cụ thể, hoặc cam kết an toàn. Dùng từ 'ước lượng' "
                "và 'rủi ro'. Nếu route_status không là meets_threshold, nêu rõ chỉ để tham khảo. "
                + json.dumps(facts, ensure_ascii=False)
            )
            text, _ = call_gemini_rest(
                prompt=prompt, system_prompt="Chỉ diễn đạt dữ kiện đã tính; không tạo dữ kiện mới.",
                model=self.model_name, api_key=self.api_key, json_mode=True, timeout=5.0,
            )
            data = json.loads(text)
            sentence = data.get("sentence") if isinstance(data, dict) and set(data) == {"sentence"} else None
            if not isinstance(sentence, str) or len(sentence) > 180 or not sentence.strip():
                return answer
            lowered = sentence.casefold()
            forbidden = ("cam kết", "chắc chắn", "100%", "không ngập", "an toàn", "xác nhận",
                         "kiểm chứng", "mưa", "triều", "đường", "rẽ", "quận", "phường",
                         "khuyến nghị", "nên đi", "đảm bảo", "tốt nhất")
            if (re.search(r"\d", sentence) or any(word in lowered for word in forbidden)
                    or len(re.findall(r"\b[A-ZĐ][^\W\d_]+", sentence)) > 1
                    or "rủi ro" not in lowered or "ước lượng" not in lowered
                    or (computation.route_status != "meets_threshold" and "tham khảo" not in lowered)
                    or (computation.route_status != "meets_threshold" and "đạt ngưỡng" in lowered)
                    or (computation.risk_reduction_percent <= 0 and any(
                        term in lowered for term in ("thấp hơn", "giảm", "ít hơn", "cải thiện")
                    ))
                    or contains_secret_leak(sentence, (self.api_key, groq_api_key))):
                return answer
            return answer + "\n\n💬 Gemini: " + sentence.strip()
        except Exception:
            return answer
