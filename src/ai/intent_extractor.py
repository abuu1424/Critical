"""Bóc tách intent giao thông bằng Groq/Gemini với fallback tĩnh.

Tuân thủ chặt chẽ Hard Constraints của Agent.md:
- Chỉ bóc tách thực thể tại Bước 2 (UNDERSTAND), tuyệt đối không tìm đường tại đây.
- Có timeout và tự động fallback sang StaticFallbackExtractor khi lỗi/mất mạng.
Thành viên phụ trách: Phan Đình Quốc (AI, Schemas & QA)
"""

import logging
import os
import re
from typing import Any, Optional
from dotenv import load_dotenv

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.guardrails import detect_prompt_injection
from src.ai.llm_provider import execute_llm_request
from src.deterministic.spatial_utils import strip_vietnamese_accents
from src.deterministic.rain_mapping import explicit_rain_level
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    AI_EXTRACTABLE_FIELDS,
)

# Cấu hình logging cơ bản
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Tải biến môi trường từ .env
load_dotenv()

_UNSET = object()


def _location_mentioned(raw_query: str, location: str) -> bool:
    """Accept a place only when its words (or standard Vietnamese abbreviations) occur in the user's message."""
    def words(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", strip_vietnamese_accents(value)).strip()

    def expand_abbreviations(text: str) -> str:
        s = f" {words(text)} "
        s = re.sub(r"\bdh\b", "dai hoc", s)
        s = re.sub(r"\bbv\b", "benh vien", s)
        s = re.sub(r"\b(?:tdtu|tdt)\b", "ton duc thang", s)
        s = re.sub(r"\bq\s*(\d+)\b", r"quan \1", s)
        s = re.sub(r"\bkdc\b", "khu dan cu", s)
        s = re.sub(r"\bkcx\b", "khu che xuat", s)
        s = re.sub(r"\bkcn\b", "khu cong nghiep", s)
        s = re.sub(r"\bubnd\b", "uy ban nhan dan", s)
        return re.sub(r"\s+", " ", s).strip()

    place = words(location)
    if not place:
        return False
    query_words = words(raw_query)
    if f" {place} " in f" {query_words} ":
        return True

    exp_place = expand_abbreviations(location)
    exp_query = expand_abbreviations(raw_query)
    if exp_place and f" {exp_place} " in f" {exp_query} ":
        return True

    stripped_place = re.sub(r"^(?:duong|pho|dai lo|tuyen)\s+", "", exp_place).strip()
    if len(stripped_place) >= 4 and f" {stripped_place} " in f" {exp_query} ":
        return True
    return False


class GeminiIntentExtractor:
    """Bóc tách thực thể bằng Groq/Gemini với đầu ra JSON.

    Tự động Fallback xuống Rule-based khi gặp sự cố mạng hoặc hết quota.
    """

    SYSTEM_PROMPT = """
Ban la bo trich xuat intent giao thong TP.HCM. Tra DUY NHAT JSON voi cac truong:
"origin": string|null, "destination": string|null,
"rain_level": "none"|"light"|"medium"|"heavy",
"vehicle_type": "scooter"|"motorbike"|"car",
"tide_level": number|null, "departure_time": string|null,
"asks_absolute_guarantee": boolean, "is_valid_traffic_query": boolean,
"is_community_report": boolean, "report_location": string|null,
"report_flood_status": "dry"|"shallow"|"deep"|null,
"report_depth_cm": number|null.

Chi chep dia diem nguoi dung neu trong tin nhan; khong suy dien vi du hay tuyen demo.
Thieu diem di hoac diem den thi de null. Khong tu them xe, mua, trieu, gio, do sau.
Xe ga/Vision/Lead = "scooter"; xe so/Wave = "motorbike"; o to = "car".
Mua to = "heavy", mua nho = "light", khong mua = "none"; mua khong ro = "medium".
"is_community_report" chi true khi nguoi dung dang bao cao hien trang ngap.
Neu hoi tu diem di den diem den, "is_community_report" la false du co tu ngap.
Bao cao: "report_location" phai duoc neu; so do sau cm/m/tac chi dien khi co can cu.
"report_flood_status": 0 cm = "dry", 0-20 cm = "shallow", >20 cm = "deep".
Neu chi co mo ta bang loi thi de "report_depth_cm" = null.
"Ngap toi goi", "nuoc ngang mat ca chan", "nua banh xe" la mo ta muc ngap
neu co dia diem; khong coi "toi dau goi" la diem den. "Nua banh xe" khong ro
loai xe thi dung muc shallow, khong hoi them loai xe.
Mua di kem mo ta ngap khong bien bao cao thanh hoi thoi tiet. Cau hoi va phu dinh
ve muc ngap khong phai bao cao quan sat.
Khong tu tinh duong, rui ro, hoac them loi khuyen. Khong them van ban ngoai JSON.
"""

    def __init__(self, api_key: Any = _UNSET, model_name: Optional[str] = None) -> None:
        """Khởi tạo extractor với khóa và model Gemini tùy chọn.

        Args:
            api_key: Khóa Gemini; bỏ qua để đọc biến môi trường, None để tắt.
            model_name: Model Gemini ưu tiên khi không chọn Groq.
        """
        load_dotenv()
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _UNSET else api_key
        self.display_model_name = os.getenv("GEMINI_DISPLAY_MODEL", "Gemini 3.5 Flash Lite")
        self.model_name: str = model_name or os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
        self.api_endpoint = os.getenv("GEMINI_API_ENDPOINT", "gemini-3.5-flash-lite")
        self.model = None

    def extract_intent(
        self,
        raw_query: str,
        timeout: float = 15.0,
        model_choice: Optional[str] = None,
        groq_api_key: Optional[str] = None,
    ) -> ExtractedIntent:
        """Bóc tách câu hỏi bằng AI, rồi dùng Regex khi AI thất bại.

        Args:
            raw_query: Nội dung chat cần trích xuất.
            timeout: Ngân sách thời gian cho toàn bộ yêu cầu mô hình, tính bằng giây.
            model_choice: Model được chọn; None để chọn tự động.
            groq_api_key: Khóa Groq tùy chọn cho yêu cầu này.

        Returns:
            Intent đã kiểm tra căn cứ và gắn nguồn trích xuất.
        """
        if not raw_query or not raw_query.strip():
            return StaticFallbackExtractor.extract(raw_query)

        if detect_prompt_injection(raw_query):
            return StaticFallbackExtractor.extract(raw_query)

        if not (self.api_key or groq_api_key or os.getenv("GROQ_API_KEY")):
            return StaticFallbackExtractor.extract(raw_query)

        active_choice: str = model_choice or (
            "auto" if groq_api_key or os.getenv("GROQ_API_KEY") else self.model_name
        )

        try:
            res = execute_llm_request(
                prompt=raw_query,
                system_prompt=self.SYSTEM_PROMPT,
                json_mode=True,
                model_choice=active_choice,
                gemini_api_key=self.api_key,
                groq_api_key=groq_api_key,
                timeout=timeout,
            )

            if res.is_fallback or not res.json_data:
                logger.warning("[AI Extractor] LLM không trả về JSON hợp lệ. Đang chuyển sang Fallback tĩnh...")
                return StaticFallbackExtractor.extract(raw_query)

            data = res.json_data
            if not isinstance(data, dict):
                raise ValueError("LLM payload must be an object")
            # Validate before any merging/default coercion. Invalid supplied fields fail closed.
            payload = {key: value for key, value in data.items() if key in AI_EXTRACTABLE_FIELDS}
            validated = ExtractedIntent.model_validate(payload)
            fallback = StaticFallbackExtractor.extract(raw_query)
            merged = validated.model_dump()
            # Numerical and safety-relevant inputs need evidence in the raw message.
            merged["vehicle_type"] = fallback.vehicle_type
            merged["rain_level"] = explicit_rain_level(raw_query) or fallback.rain_level
            merged["tide_level"] = fallback.tide_level
            if merged["departure_time"] and not _location_mentioned(raw_query, merged["departure_time"]):
                merged["departure_time"] = None
            merged["asks_absolute_guarantee"] = bool(
                merged["asks_absolute_guarantee"] or fallback.asks_absolute_guarantee
            )
            ai_locations = 0
            fallback_locations = 0
            for name in ("origin", "destination"):
                if merged[name] and _location_mentioned(raw_query, merged[name]):
                    ai_locations += 1
                else:
                    merged[name] = getattr(fallback, name)
                    fallback_locations += bool(merged[name])
            # The report branch needs evidence of a user report, not only an AI label.
            merged["is_community_report"] = fallback.is_community_report
            if merged["origin"] and merged["destination"]:
                merged["is_community_report"] = False
            if merged["is_community_report"]:
                if not merged["report_location"] or not _location_mentioned(raw_query, merged["report_location"]):
                    merged["report_location"] = fallback.report_location
                # Only raw numeric evidence gives user_numeric provenance.
                numeric = StaticFallbackExtractor._extract_report_depth_cm(raw_query.lower())
                if numeric is not None:
                    merged["report_depth_cm"] = numeric
                    merged["report_depth_source"] = "user_numeric"
                elif fallback.is_community_report and fallback.report_depth_cm is not None:
                    merged["report_depth_cm"] = fallback.report_depth_cm
                    merged["report_flood_status"] = fallback.report_flood_status
                    merged["report_depth_source"] = fallback.report_depth_source
                elif merged["report_flood_status"] is not None:
                    merged["report_depth_cm"] = merged["report_flood_status"].default_depth_cm
                    merged["report_depth_source"] = "representative"
                else:
                    merged["report_depth_cm"] = None
                    merged["report_depth_source"] = "unknown"
            # The existing UI distinguishes only LLM and static extraction.
            source = "rule_based_fallback" if fallback_locations and not ai_locations else "llm"
            merged.update(confidence=None, extraction_source=source)
            return ExtractedIntent.model_validate(merged)

        except Exception as e:
            logger.warning(
                "[AI] Extraction failed (%s); using static fallback.", type(e).__name__
            )
            return StaticFallbackExtractor.extract(raw_query)

    def extract(
        self,
        raw_query: str,
        force_fallback: bool = False,
        timeout: float = 15.0,
        model_choice: Optional[str] = None,
        groq_api_key: Optional[str] = None,
    ) -> ExtractedIntent:
        """Trích xuất intent qua giao diện tương thích với orchestrator.

        Args:
            raw_query: Nội dung chat cần trích xuất.
            force_fallback: Chỉ dùng quy tắc tĩnh khi True.
            timeout: Ngân sách thời gian gọi mô hình, tính bằng giây.
            model_choice: Model tùy chọn.
            groq_api_key: Khóa Groq tùy chọn.

        Returns:
            Intent đã trích xuất cùng nhãn nguồn.
        """
        if force_fallback:
            return StaticFallbackExtractor.extract(raw_query)
        return self.extract_intent(
            raw_query,
            timeout=timeout,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )

    def extract_with_pending_route(
        self,
        raw_query: str,
        pending_intent: Optional[ExtractedIntent],
        force_fallback: bool = False,
        model_choice: Optional[str] = None,
        groq_api_key: Optional[str] = None,
    ) -> ExtractedIntent:
        """Ghép địa điểm còn thiếu từ lượt chat trước khi phù hợp.

        Args:
            raw_query: Nội dung lượt chat hiện tại.
            pending_intent: Intent trước còn thiếu một đầu tuyến.
            force_fallback: Chỉ dùng quy tắc tĩnh khi True.
            model_choice: Model tùy chọn.
            groq_api_key: Khóa Groq tùy chọn.

        Returns:
            Intent hiện tại, có thể đã ghép một địa điểm từ lượt trước.
        """
        current = self.extract(
            raw_query,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )
        if (
            pending_intent is None or pending_intent.is_community_report
            or current.is_community_report or not current.is_valid_traffic_query
            or (current.origin and current.destination)
        ):
            return current

        missing = "origin" if pending_intent.destination and not pending_intent.origin else (
            "destination" if pending_intent.origin and not pending_intent.destination else None
        )
        if missing is None:
            return current

        normalized = strip_vietnamese_accents(raw_query).strip()
        # "Từ A" or "Đến B" starts a new route when it replaces the same
        # endpoint already held in the pending request.
        if (missing == "origin" and re.match(r"^(?:tu|di tu)\b", normalized)) or (
            missing == "destination" and re.match(r"^(?:den|toi|di den|di toi)\b", normalized)
        ):
            return current

        place = getattr(current, missing)
        if not place:
            opposite = r"\b(?:den|toi|ve|sang)\b" if missing == "origin" else r"\btu\b"
            if not re.search(opposite, normalized):
                place = current.destination if missing == "origin" else current.origin
        if not place:
            return current

        merged = current.model_dump()
        merged[missing] = place
        retained = "destination" if missing == "origin" else "origin"
        merged[retained] = getattr(pending_intent, retained)
        if explicit_rain_level(raw_query) is None:
            merged["rain_level"] = pending_intent.rain_level
        vehicle_words = r"\b(?:o to|oto|xe hoi|4 cho|7 cho|ban tai|xe so|xe ga|tay ga|wave|sirius|winner|exciter|future|lead|vision|air blade|airblade|sh|vespa)\b"
        if not re.search(vehicle_words, strip_vietnamese_accents(raw_query)):
            merged["vehicle_type"] = pending_intent.vehicle_type
        if current.departure_time is None:
            merged["departure_time"] = pending_intent.departure_time
        if current.tide_level is None:
            merged["tide_level"] = pending_intent.tide_level
        if pending_intent.extraction_source == "llm" or current.extraction_source == "llm":
            merged["extraction_source"] = "llm"
        return ExtractedIntent.model_validate(merged)


# Alias backward-compatible cho pipeline_orchestrator
IntentExtractor = GeminiIntentExtractor
