"""Web AI Agent độc lập (FloodAwareWebAgent) cho giao diện trợ lý tránh ngập.

Hỗ trợ đa công cụ tất định kết hợp tổng hợp ngôn ngữ tự nhiên có kiểm soát (Grounded Synthesis):
1. FloodHistoryMediaTool: Truy xuất 20 điểm ngập lịch sử (2022–2026) và tư liệu mặt cắt quá khứ.
2. RouteExplainerTool: Giải thích lý do chọn tuyến tránh ngập, hàm phạt W_e, ngưỡng gầm xe và luật 50%.
3. TideAndTimeAdvisorTool: Tra lịch triều Phú An theo giờ hỏi + đối chiếu điểm ngập triều cường.
4. Grounded LLM Synthesis: Tổng hợp phân tích tự nhiên qua Groq/Gemini kèm hậu kiểm chống bịa/cam kết 100%.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.flood_history_service import FloodHistoryRecord, FloodHistoryService
from src.ai.guardrails import contains_secret_leak, detect_prompt_injection, normalize_for_security
from src.ai.llm_provider import execute_llm_request
from src.ai.question_bank import generate_proactive_followups
from src.ai.web_knowledge import match_weather_ward_area
from src.ai.web_tools import (
    TOOL_ALIASES,
    WebMasterToolkit,
    extract_clock_time as _wt_extract_clock_time,
    extract_route_metrics as _wt_extract_route_metrics,
)
from src.deterministic.spatial_utils import POI_COORDINATES, SpatialService, strip_vietnamese_accents
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.weather.areas import AREAS_BY_KEY

_ACCENTED_PLACE_DISPLAY: Dict[str, str] = {}
for _loc in StaticFallbackExtractor.KNOWN_LOCATIONS:
    _norm_loc = normalize_for_security(_loc)
    if _norm_loc and _norm_loc not in _ACCENTED_PLACE_DISPLAY:
        _ACCENTED_PLACE_DISPLAY[_norm_loc] = _loc

_OUT_OF_SCOPE_KEYS = {
    "ho guom", "ha noi", "cho ben thanh", "ben thanh", "quan 1",
    "pho di bo nguyen hue", "san bay tan son nhat", "tan son nhat", "thu duc",
}
_DISTRICT_ONLY_KEYS = {"quan 7", "quan 8", "nha be"}
_SORTED_IN_SCOPE_POIS: List[Tuple[str, Tuple[float, float]]] = sorted(
    (
        (name, coords)
        for name, coords in POI_COORDINATES.items()
        if name not in _OUT_OF_SCOPE_KEYS and name not in _DISTRICT_ONLY_KEYS
    ),
    key=lambda item: len(item[0]),
    reverse=True,
)
_PLACE_PHRASE_RE = re.compile(
    r"\b(?:tai|o|gan|khu vuc|doan|qua|tren)\s+(?P<place>(?:duong|dai lo|cau|cho|kdc|hem|benh vien|bv|dh|dai hoc)?\s*[a-z0-9\s]{3,45})"
)
_ROAD_PHRASE_RE = re.compile(
    r"\b(?P<place>(?:duong|dai lo|cau|cho|kdc|ben|hem)\s+[a-z0-9\s]{3,40})"
)
_PLACE_TAIL_SPLIT_RE = re.compile(
    r"\s+(?:hien tai|hom nay|bay gio|luc nay|chieu nay|sang nay|toi nay|"
    r"co mua|mua|co ngap|ngap|thoi tiet|ra sao|the nao|ntn|on khong|di duoc|"
    r"khong|ko|k|vay|nhi|nhe|a)\b"
)
_DOMAIN_KNOWLEDGE_RE = re.compile(
    r"\b(?:xe tay ga|xe ga|xe so|o to|ong po|gam xe|loi nuoc|chet may|"
    r"phan biet|trieu cuong|bao dong|ngap|mua|thoi tiet|duong|lo trinh|tranh ngap|"
    r"cau |kenh |rach |phu an|open meteo|"
    r"cong ngan trieu|chong ngap|triet trieu|du an|tram bom|ke song|ket xe|un tac|sat lo)\b"
)
_LIVE_WEB_SEARCH_RE = re.compile(
    r"\b(?:"
    r"tim tren mang|tim kiem|tra cuu tren mang|tra cuu mang|tim tin|tin moi|tin tuc|bao chi|"
    r"google|internet|cap nhat moi|moi nhat|cong ngan trieu|du an chong ngap|ket xe|sat lo"
    r")\b"
)
_PRONOUN_REF_RE = re.compile(r"\b(?:o do|cho do|duong do|khu do|noi do|tuyen do)\b")

_ROUTE_QUERY_RE = re.compile(
    r"(?:\btu\b.+\b(?:den|ve|toi|sang)\b|\b(?:tim duong|chi duong|di duong nao|di nga nao|lo trinh)\b)"
)
_ACTIVE_ROUTE_FIND_RE = re.compile(
    r"\btu\b.+\b(?:den|ve|toi|sang)\b.*\b(?:di duong nao|tim duong|chi duong|lo trinh nao)\b"
)
_REPORT_CMD_RE = re.compile(r"^(?:bao ngap|bao cao|canh bao ngap|cap nhat ngap)\b")
_REPORT_DEPTH_STMT_RE = re.compile(r"\b\d+\s*(?:cm|m|tac)\b")
_QUESTION_WORDS_RE = re.compile(r"\b(?:bao nhieu|may|nao|sao|the nao|ra sao|khong|ko|k|o dau)\b|\?")

_EXPLICIT_FLOOD_HISTORY_RE = re.compile(
    r"\b(?:"
    r"diem ngap|du lieu ngap|du lieu lich su|lich su ngap|ngap lich su|ho so diem ngap|do sau ngap|"
    r"qua khu|hinh anh|anh ngap|anh thuc te|"
    r"bai bao|bao chi|tin tuc ngap|bao cao ngap|bao cao thuy van|dan chung|"
    r"nguyen nhan ngap|nguon du lieu|danh sach ngap|thong ke ngap|ho so ngap|ron ngap|"
    r"bao nhieu diem ngap|co may diem ngap|mua hay trieu"
    r")\b"
)
_DEEP_RESPONSE_RE = re.compile(
    r"\b(?:"
    r"tai sao|vi sao|giai thich|chi tiet|cu the|phan tich|nguyen nhan|co che|"
    r"so sanh|khac nhau|khac gi|ewma|dijkstra|gamma|bang|"
    r"bai bao|bao chi|dan chung|hinh anh|anh thuc te|tu lieu|lich su|ho so|"
    r"thong ke|bao nhieu diem|co may diem|cong thuc|thuat toan|nhung tab nao|co may tab|"
    r"tim tren mang|tim kiem|tra cuu|tin moi|tin tuc|cong ngan trieu|du an|cap nhat"
    r")\b"
)


def detect_response_depth(raw_query: str, ui_surface: str = "tab_chat") -> str:
    """Phân loại độ sâu câu trả lời: 'concise' mặc định (hoặc ở FAB), 'detailed' khi hỏi sâu/tư liệu."""
    if ui_surface == "map_fab":
        return "concise"
    norm = normalize_for_security(raw_query or "")
    if not norm:
        return "concise"
    if _DEEP_RESPONSE_RE.search(norm):
        return "detailed"
    return "concise"
_CURRENT_WEATHER_RE = re.compile(r"\b(?:thoi tiet|hom nay|bay gio|hien tai)\b")
_FLOOD_HOW_RE = re.compile(
    r"\b(?:ngap (?:sau )?(?:nhu )?the nao|ngap (?:sau )?ra sao|hay ngap|thuong ngap|co hay ngap|ngap sau bao nhieu|ngap do dau)\b"
)

_EXPLAIN_TRIGGER_RE = re.compile(
    r"\b(?:tai sao|vi sao|giai thich|ly do|khac gi|so sanh hai tuyen|"
    r"di vong qua 50|canh bao warn|cong thuc phat|nguyen ly)\b"
)
_WHY_ONLY_RE = re.compile(r"\b(?:tai sao|vi sao|giai thich|ly do)\b")

_CLOCK_TIME_RE = re.compile(r"\b(\d{1,2})\s*(?:h|gio|:)\s*(\d{0,2})\b")
_TIDE_OR_ROAD_RE = re.compile(
    r"\b(?:ngap|trieu|tran xuan soan|huynh tan phat|le van luong|nguyen huu tho|"
    r"pham the hien|quoc lo 50|dao tri|nguyen binh|quan 7|quan 8|nha be)\b"
)
_TIDE_FOCUS_RE = re.compile(
    r"\b(?:dinh trieu|trieu rut|lich trieu|tram phu an|muc nuoc trieu|trieu cuong)\b|"
    r"\b(?:khung gio|thoi diem nao|luc nao|may gio)\b.*\b(?:trieu|ngap)\b|"
    r"\bkhong mua\b.*\btrieu\b"
)
_HELP_REPORT_HOWTO_RE = re.compile(
    r"\b(?:muon bao|can cung cap gi|cach bao ngap|huong dan bao|bao nhu the nao)\b"
)
_WEB_FEATURE_RE = re.compile(
    r"\b(?:"
    r"floodaware|web(?:site)? nay|ung dung nay|trang web|he thong nay|"
    r"nhung tab nao|co may tab|cac tab|tab thuy van|tab ban do|tab du bao|tab bao ngap|"
    r"tinh nang|chuc nang|ban do 3d|pydeck|mat cat cao do|ors|dem3d|dia hinh 3d|"
    r"sap nhap 2025|phuong nao|xa nao|11 khu vuc|11 phuong|"
    r"thuat toan|dijkstra|cong thuc|ewma|dong thuan|geoid|hon dau|egm2008|"
    r"shapely|tach canh|edge split|pipeline|7 buoc|5 nhanh|4 tru cot|tu duy may tinh|"
    r"6 lap luan|reasoning|deontic|csdl|co so du lieu|database|sqlite|"
    r"bao nhieu duong|bao nhieu tuyen duong|nguon du lieu|provenance|agent\.md"
    r")\b"
)
_COMMUNITY_READ_RE = re.compile(
    r"(?:\bcong dong\b.*\b(?:bao|ngap|duong|cap nhat|nhung|xem|hom nay|vua)\b|"
    r"\b(?:bao cao ngap nao|bao ngap nao|nhat ky bao cao|danh sach bao cao|"
    r"bao cao moi nhat|bao cao gan day|nguoi dan bao|ai vua bao|user_feedback)\b|"
    r"\b(?:vua|moi|hom nay)\b.*\bbao ngap\b.*\b(?:duong nao|nhung duong|khong)\b)"
)
_COMPARE_VEHICLE_HINT_RE = re.compile(
    r"\b(?:so sanh xe|khac nhau|khac gi|nen di xe nao|xe nao di duoc|doi xe|vs)\b|"
    r"(?:\b(?:xe tay ga|xe ga)\b.*\b(?:xe so|o to|xe hoi)\b)|"
    r"(?:\b(?:xe so|o to|xe hoi)\b.*\b(?:xe tay ga|xe ga)\b)"
)

_FORBIDDEN_GUARANTEES = (
    "100% không ngập",
    "đảm bảo 100%",
    "chắc chắn không ngập",
    "cam kết không ngập",
    "tuyệt đối không ngập",
    "đảm bảo an toàn tuyệt đối",
)

_VEHICLE_LABELS = {
    VehicleType.SCOOTER: ("Xe tay ga", 15),
    VehicleType.MOTORBIKE: ("Xe số", 25),
    VehicleType.CAR: ("Ô tô", 45),
}
_RAIN_LABELS = {
    RainLevel.NONE: "Không mưa (γ = 0.0)",
    RainLevel.LIGHT: "Mưa nhỏ (γ = 0.5)",
    RainLevel.MEDIUM: "Mưa vừa (γ = 1.0)",
    RainLevel.HEAVY: "Mưa lớn (γ = 2.0)",
}


def _is_safe_grounded_text(text: str, secrets: Tuple[Optional[str], ...]) -> bool:
    """Hậu kiểm đầu ra LLM: chặn rò rỉ bí mật và mọi cam kết 100% không ngập."""
    if not text or not text.strip() or len(text.strip()) > 3000:
        return False
    if contains_secret_leak(text, secrets):
        return False
    lowered = text.casefold()
    return not any(term in lowered for term in _FORBIDDEN_GUARANTEES)


def _extract_clock_time(raw_query: str) -> Optional[Tuple[int, int]]:
    """Trích xuất giờ/phút từ câu hỏi tiếng Việt (VD: '17h30', '18 giờ', '6:15')."""
    norm = normalize_for_security(raw_query)
    match = _CLOCK_TIME_RE.search(norm)
    if not match:
        return None
    hour = int(match.group(1))
    minute_raw = match.group(2)
    minute = int(minute_raw) if minute_raw else 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def _extract_route_metrics(comp: Any) -> Dict[str, Any]:
    """Đọc an toàn các chỉ số định tuyến từ ComputationResult hoặc SimpleNamespace test stub."""
    short_p = comp.shortest_path
    safe_p = comp.flood_aware_path
    short_len = float(getattr(short_p, "total_length_m", 0.0) or 0.0)
    safe_len = float(getattr(safe_p, "total_length_m", 0.0) or 0.0)
    detour_m = float(getattr(comp, "distance_overhead_m", max(0.0, safe_len - short_len)) or 0.0)
    detour_pct_raw = getattr(comp, "distance_overhead_percent", None)
    detour_pct = float(detour_pct_raw) if detour_pct_raw is not None else (
        (detour_m / short_len * 100.0) if short_len > 0 else 0.0
    )
    short_risk = float(getattr(short_p, "average_risk_score", 0.0) or 0.0)
    safe_risk = float(getattr(safe_p, "average_risk_score", 0.0) or 0.0)
    risk_red_raw = getattr(comp, "risk_reduction_percent", None)
    risk_red_pct = float(risk_red_raw) if risk_red_raw is not None else (
        ((short_risk - safe_risk) / short_risk * 100.0) if short_risk > 0 else 0.0
    )
    status_val = getattr(getattr(comp, "route_status", None), "value", getattr(comp, "route_status", "unverified"))
    return {
        "short_p": short_p,
        "safe_p": safe_p,
        "short_len": short_len,
        "safe_len": safe_len,
        "detour_m": detour_m,
        "detour_pct": detour_pct,
        "short_risk": short_risk,
        "safe_risk": safe_risk,
        "risk_red_pct": risk_red_pct,
        "status_val": status_val,
    }


def _strip_heavy_media_payloads(obj: Any) -> Any:
    """Loại bỏ chuỗi ảnh base64 (`data_uri`) khỏi JSON gửi lên LLM để tránh vượt giới hạn token."""
    if isinstance(obj, dict):
        return {k: _strip_heavy_media_payloads(v) for k, v in obj.items() if k != "data_uri"}
    if isinstance(obj, list):
        return [_strip_heavy_media_payloads(item) for item in obj]
    return obj


def _synthesize_grounded_analysis(
    user_query: str,
    verified_facts: Dict[str, Any],
    *,
    force_fallback: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
    response_depth: str = "concise",
) -> Optional[str]:
    """Dùng LLM tổng hợp câu trả lời theo độ sâu ('concise' vs 'detailed') chỉ từ JSON dữ kiện."""
    if force_fallback or (model_choice or "").lower() == "offline":
        return None
    g_key = os.getenv("GEMINI_API_KEY")
    q_key = groq_api_key or os.getenv("GROQ_API_KEY")
    if not (q_key or g_key):
        return None

    effective_choice = model_choice
    if (model_choice or "auto").lower() == "auto":
        effective_choice = "auto"

    depth_rule = (
        "3. CHẾ ĐỘ NGẮN GỌN (mặc định): Trả lời cực kỳ súc tích trong 2–4 dòng ngắn (dưới 420 ký tự), "
        "chốt thẳng câu trả lời (đi/tránh tuyến nào, mức mưa/triều hoặc độ ngập then chốt), không vẽ bảng Markdown dài.\n"
        if response_depth != "detailed"
        else "3. CHẾ ĐỘ CHI TIẾT: Khi có dữ liệu so sánh nhiều loại xe (15/25/45cm), dự báo 24h/7 ngày, EWMA, 4 Tab Web "
        "hoặc bài báo/báo cáo (mục `verified_press_articles`/`articles`), trình bày bảng Markdown gọn hoặc gạch đầu dòng phân nhóm rõ, "
        "nêu tóm tắt tên bài báo/đơn vị phát hành tự nhiên (dưới 1800 ký tự).\n"
    )
    system_prompt = (
        "Bạn là FloodAware Web Master Agent — chuyên gia am hiểu toàn diện ứng dụng Web định tuyến tránh ngập "
        "tại TP.HCM (Quận 7, Quận 8, Nhà Bè). "
        "Hãy trả lời tự nhiên, mạch lạc, đúng trọng tâm dựa DUY NHẤT vào JSON dữ kiện từ các công cụ Web. "
        "Quy tắc bắt buộc:\n"
        "1. Chỉ sử dụng con số, tên đường, tên phường/xã, tên Tab/chức năng, tiêu đề bài báo và nguồn có trong JSON; tuyệt đối không tự bịa số liệu hay đường link.\n"
        "2. Không khẳng định hay cam kết 100% không ngập; luôn coi mọi kết quả là ước lượng rủi ro mô hình.\n"
        f"{depth_rule}"
        "4. Không nhắc tên biến hay trường JSON kỹ thuật tiếng Anh; diễn đạt hoàn toàn tự nhiên bằng tiếng Việt."
    )
    sanitized_facts = _strip_heavy_media_payloads(verified_facts)
    prompt = (
        f"CÂU HỎI NGƯỜI DÙNG: {user_query}\n\n"
        f"DỮ KIỆN ĐÃ KIỂM CHỨNG (JSON):\n{json.dumps(sanitized_facts, ensure_ascii=False)}"
    )
    try:
        res = execute_llm_request(
            prompt=prompt,
            system_prompt=system_prompt,
            json_mode=False,
            model_choice=effective_choice,
            gemini_api_key=g_key,
            groq_api_key=q_key,
            timeout=5.5,
            max_attempts=2,
        )
        if res.is_fallback or not _is_safe_grounded_text(res.text, (g_key, q_key)):
            return None
        return res.text.strip()
    except Exception:
        return None


class FloodAwareWebAgent:
    """Web Master Agent trung tâm: hiểu toàn bộ nội dung Web, phối hợp 8 tools và gợi ý UI actions."""

    def __init__(self, flood_service: Optional[FloodHistoryService] = None) -> None:
        self.flood_service = flood_service or FloodHistoryService()
        self.toolkit = WebMasterToolkit(flood_service=self.flood_service)

    @staticmethod
    def is_route_explanation_query(raw_query: str) -> bool:
        """Nhận diện câu hỏi 'Tại sao?', giải thích đánh đổi lộ trình hoặc cơ chế cảnh báo WARN."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or _REPORT_CMD_RE.search(norm):
            return False
        if _ACTIVE_ROUTE_FIND_RE.search(norm) and not _WHY_ONLY_RE.search(norm):
            return False
        if _EXPLAIN_TRIGGER_RE.search(norm):
            return True
        return False

    @staticmethod
    def _mentions_out_of_scope_place(norm: str) -> bool:
        return any(re.search(rf"\b{re.escape(out_key)}\b", norm) for out_key in _OUT_OF_SCOPE_KEYS)

    @classmethod
    def is_tide_time_query(cls, raw_query: str) -> bool:
        """Nhận diện câu hỏi kiểm tra ngập theo giờ cụ thể hoặc quy luật đỉnh triều Phú An."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or cls._mentions_out_of_scope_place(norm) or _ROUTE_QUERY_RE.search(norm) or _REPORT_CMD_RE.search(norm):
            return False
        if _REPORT_DEPTH_STMT_RE.search(norm) and not _QUESTION_WORDS_RE.search(norm):
            return False

        parsed_clock = _extract_clock_time(raw_query)
        # Câu hỏi thời tiết/dự báo (bao gồm "24h tới", "48h tới", "7 ngày") không thuộc luồng triều nếu không hỏi triều
        if ("thoi tiet" in norm or "du bao" in norm) and parsed_clock is None:
            if not re.search(r"\b(?:trieu|phu an)\b", norm):
                return False

        if parsed_clock is not None and _TIDE_OR_ROAD_RE.search(norm):
            return True

        # Nếu hỏi đích danh dữ liệu/ảnh/bài báo lịch sử mà không hỏi giờ/khung giờ đỉnh triều -> nhường FLOOD_HISTORY
        if any(
            k in norm
            for k in (
                "hinh anh", "anh ngap", "anh thuc te", "du lieu ngap", "du lieu lich su",
                "lich su ngap", "ngap lich su", "ho so diem ngap", "do sau ngap",
                "qua khu", "bao nhieu diem", "bai bao", "bao chi", "dan chung", "tin tuc ngap",
            )
        ):
            if parsed_clock is None and not re.search(r"\b(?:khung gio|thoi diem|dinh trieu|trieu rut)\b", norm):
                return False

        return bool(_TIDE_FOCUS_RE.search(norm))

    @classmethod
    def is_flood_history_query(cls, raw_query: str) -> bool:
        """Nhận diện câu hỏi tra cứu dữ liệu ngập/hình ảnh quá khứ mà không cướp luồng ROUTE/REPORT/AREA_STATUS."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or cls._mentions_out_of_scope_place(norm):
            return False

        if _ROUTE_QUERY_RE.search(norm):
            return False
        if _REPORT_CMD_RE.search(norm):
            return False
        if _REPORT_DEPTH_STMT_RE.search(norm) and not _QUESTION_WORDS_RE.search(norm):
            return False

        # Câu hỏi ghép: vừa hỏi thời tiết/mưa hiện tại vừa hỏi ngập lịch sử tại một điểm -> nhường Web Master Agent
        asks_compound_live_weather = bool(
            re.search(
                r"\b(?:hien tai|bay gio|luc nay|hom nay)\b.*\b(?:mua|thoi tiet)\b|\b(?:co mua khong|mua khong)\b",
                norm,
            )
        )
        if asks_compound_live_weather and not any(
            k in norm for k in ("bai bao", "bao chi", "dan chung", "hinh anh", "anh thuc te")
        ):
            return False

        # Nếu người dùng chủ động yêu cầu tìm trên mạng / cống ngăn triều / kẹt xe -> nhường cho AGENT_TOOL
        if re.search(
            r"\b(?:tim tren mang|tim kiem|tra cuu|internet|google|cong ngan trieu|du an chong ngap|ket xe|un tac|sat lo)\b",
            norm,
        ):
            return False

        if _EXPLICIT_FLOOD_HISTORY_RE.search(norm):
            return True

        if _CURRENT_WEATHER_RE.search(norm):
            return False

        if _FLOOD_HOW_RE.search(norm):
            return True

        return False

    def handle_route_explanation_query(
        self,
        raw_query: str,
        *,
        prior_trace: Optional[Any] = None,
        force_fallback: bool = False,
        model_choice: str = "auto",
        groq_api_key: Optional[str] = None,
        ui_surface: str = "tab_chat",
    ) -> Dict[str, Any]:
        """Giải thích lý do chọn tuyến tránh ngập, đánh đổi độ dài và hồ sơ điểm ngập liên quan."""
        records = self.flood_service.query(raw_query, limit=3)
        norm_q = normalize_for_security(raw_query)
        if "nguyen huu tho" in norm_q:
            nht_recs = self.flood_service.query("Nguyễn Hữu Thọ", limit=2)
            seen_ids = {r.obs_id for r in records}
            for r in nht_recs:
                if r.obs_id not in seen_ids:
                    records.append(r)
                    seen_ids.add(r.obs_id)
        records = records[:3]
        articles = self.flood_service.query_articles(
            raw_query, road_names=[r.road_name for r in records], limit=2
        )
        media_items = (
            self.flood_service.get_media_for_records(records, max_items=2)
            + self.flood_service.get_real_photo_media(articles, max_items=2)
        )
        response_depth = detect_response_depth(raw_query, ui_surface=ui_surface)

        facts: Dict[str, Any] = {
            "user_question": raw_query,
            "formula": "W_e = L_e * (1 + gamma_rain * min(4.0, beta * R_e) * eta_vehicle)",
            "vehicle_clearances_cm": {"scooter": 15, "motorbike": 25, "car": 45},
            "deontic_warn_rule": "Nếu tuyến tránh ngập dài hơn tuyến ngắn nhất > 50% hoặc vẫn còn đoạn vượt gầm xe -> gắn cờ WARN (chỉ để tham khảo).",
            "matched_flood_hotspots": [r.to_dict() for r in records],
            "verified_press_articles": [a.to_dict() for a in articles],
        }

        lines: List[str] = []
        trace_origin = trace_dest = None
        trace_vehicle = VehicleType.SCOOTER

        if prior_trace is not None and getattr(prior_trace, "computation", None) is not None:
            m = _extract_route_metrics(prior_trace.computation)
            intent = getattr(prior_trace, "intent", None)
            trace_origin = getattr(intent, "origin", None)
            trace_dest = getattr(intent, "destination", None)
            trace_vehicle = getattr(intent, "vehicle_type", VehicleType.SCOOTER) or VehicleType.SCOOTER
            veh_name, veh_cm = _VEHICLE_LABELS.get(trace_vehicle, ("Xe tay ga", 15))
            facts["active_route"] = {
                "origin": trace_origin,
                "destination": trace_dest,
                "vehicle": f"{veh_name} ({veh_cm} cm)",
                "shortest_m": round(m["short_len"], 1),
                "safe_m": round(m["safe_len"], 1),
                "detour_m": round(m["detour_m"], 1),
                "detour_percent": round(m["detour_pct"], 1),
                "shortest_risk": round(m["short_risk"], 3),
                "safe_risk": round(m["safe_risk"], 3),
                "risk_reduction_percent": round(m["risk_red_pct"], 1),
                "route_status": m["status_val"],
            }
            lines.append(
                f"Đối với lộ trình hiện tại từ **{trace_origin}** đến **{trace_dest}** ({veh_name} — gầm an toàn **{veh_cm} cm**):"
            )
            lines.append(
                f"• **Đánh đổi quãng đường vs. rủi ro:** Tuyến ngắn nhất dài **{m['short_len']:.0f} m** "
                f"(rủi ro TB {m['short_risk'] * 100:.1f}/100), trong khi tuyến đề xuất dài **{m['safe_len']:.0f} m** "
                f"(đi vòng thêm **{m['detour_m']:.0f} m / {m['detour_pct']:.1f}%**, giảm **{m['risk_red_pct']:.1f}%** rủi ro ngập)."
            )
        else:
            lines.append("**Giải thích nguyên lý đánh đổi lộ trình & xử lý cảnh báo của FloodAware:**")

        lines.append(
            "• **Cơ chế thuật toán Dijkstra + Phạt ngập:** Mỗi đoạn cắt 50–100m mang độ rủi ro $R_e$ và độ sâu ước tính theo mưa ($\\gamma$) + triều. "
            "Nếu đoạn đi thẳng (ví dụ trục trũng như Nguyễn Hữu Thọ / Huỳnh Tấn Phát) có mức ngập lịch sử 26–55 cm vượt gầm **xe tay ga (15 cm)** hoặc **xe số (25 cm)**, "
            "trọng số đoạn đó bị nhân phạt mạnh theo công thức $W_e$, buộc thuật toán bẻ lái sang trục cốt nền cao hơn (như Nguyễn Thị Thập / Lê Văn Lương đoạn cao ráo)."
        )
        lines.append(
            "• **Quy tắc cảnh báo `WARN` & Ngưỡng đi vòng 50%:** Nếu tuyến né ngập làm quãng đường tăng quá **50%** so với đường ngắn nhất hoặc không thể tránh hết đoạn vượt gầm xe, "
            "hệ thống bắt buộc gắn nhãn **`WARN` (Chỉ để tham khảo)** để bạn cân nhắc đổi sang ô tô (gầm 45 cm) hoặc dời giờ xuất phát."
        )

        if records:
            top = records[0]
            lines.append(
                f"• **Dữ liệu điểm ngập đối chiếu:** {top.road_name} ({top.segment_desc}) từng ghi nhận ngập TB **~{top.typical_depth_cm:.0f} cm** "
                f"(cực đại **~{top.max_depth_cm:.0f} cm**, nguyên nhân: {top.cause_label_vn()}; nguồn: {top.source_name})."
            )

        lines.append("⚠️ Lưu ý: Mọi số liệu chỉ là ước lượng hỗ trợ quyết định, không cam kết 100% không ngập.")

        llm_text = _synthesize_grounded_analysis(
            raw_query,
            facts,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
            response_depth=response_depth,
        )
        final_text = llm_text if llm_text else "\n".join(lines)

        clarify, followups = generate_proactive_followups(
            "ROUTE_EXPLANATION",
            origin=trace_origin,
            destination=trace_dest,
            vehicle_type=trace_vehicle,
            flood_roads=[r.road_name for r in records],
        )
        ui_actions = self.toolkit.build_ui_actions(
            raw_query,
            tools_executed=["tool_route_search", "tool_flood_history_media"],
            observations={"flood_history": {"records": [r.to_dict() for r in records]}},
            prior_trace=prior_trace,
        )
        return {
            "content": final_text,
            "flood_records": [r.to_dict() for r in records],
            "articles": [a.to_dict() for a in articles],
            "media_items": media_items,
            "response_depth": response_depth,
            "clarification_question": clarify,
            "follow_up_prompts": followups,
            "ui_actions": ui_actions,
            "badge": "ROUTE_EXPLANATION • Phân tích đánh đổi & Thuật toán",
        }

    def handle_tide_time_query(
        self,
        raw_query: str,
        *,
        db_manager: Optional[Any] = None,
        force_fallback: bool = False,
        model_choice: str = "auto",
        groq_api_key: Optional[str] = None,
        ui_surface: str = "tab_chat",
    ) -> Dict[str, Any]:
        """Tra cứu lịch triều Phú An theo giờ hỏi và đối chiếu dữ liệu điểm ngập triều cường."""
        from src.ui.vn_time import now_vn, tide_now

        parsed_time = _extract_clock_time(raw_query)
        now_local = now_vn()
        target_dt: Optional[datetime] = None
        time_label = "khung giờ đỉnh triều trong ngày"
        in_peak_window = False
        if parsed_time is not None:
            hh, mm = parsed_time
            target_dt = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
            time_label = f"{hh:02d}:{mm:02d} (giờ Việt Nam)"
            minutes_of_day = hh * 60 + mm
            in_peak_window = (4 * 60 + 30 <= minutes_of_day <= 7 * 60 + 30) or (
                16 * 60 <= minutes_of_day <= 19 * 60 + 30
            )

        tide_row = tide_now(db_manager, when=target_dt) if db_manager is not None else None
        response_depth = detect_response_depth(raw_query, ui_surface=ui_surface)

        records = self.flood_service.query(raw_query, limit=4)
        tide_records = [r for r in records if r.cause_type in ("TIDE", "COMPOUND")] or records
        articles = self.flood_service.query_articles(
            raw_query, road_names=[r.road_name for r in tide_records], limit=2
        )
        media_items = (
            self.flood_service.get_media_for_records(tide_records, max_items=2)
            + self.flood_service.get_real_photo_media(articles, max_items=2)
        )

        facts: Dict[str, Any] = {
            "user_question": raw_query,
            "requested_time": time_label,
            "in_documented_peak_tide_window": in_peak_window,
            "phu_an_peak_windows": ["04:30–07:00", "16:30–19:30 (đặc biệt kỳ Rằm & Mùng 1 âm lịch)"],
            "phu_an_thresholds_m": {
                "Báo động I": 1.40,
                "Báo động II": 1.50,
                "Báo động III": 1.60,
                "geoid_offset_C_m": -0.18,
            },
            "tide_observation": tide_row,
            "matched_tide_hotspots": [r.to_dict() for r in tide_records[:3]],
            "verified_press_articles": [a.to_dict() for a in articles],
            "vehicle_clearances_cm": {"scooter": 15, "motorbike": 25, "car": 45},
        }

        lines: List[str] = []
        if tide_row is not None:
            h_hd = float(tide_row["muc_nuoc_hon_dau"])
            h_egm = float(tide_row.get("muc_nuoc_egm2008", round(h_hd - 0.18, 2)))
            warn_lvl = tide_row.get("canh_bao_muc", "Chưa phân cấp")
            lines.append(
                f"🌊 **Mực triều Phú An lúc {time_label}:** **{h_hd:.2f} m** (mốc Hòn Dấu) | "
                f"Geoid EGM2008: **{h_egm:.2f} m** — **{warn_lvl}**."
            )
        else:
            lines.append(
                f"🌊 **Thủy triều Phú An ({time_label}):** "
                "Chưa có số đo trực tiếp cho giờ này trong bảng lịch triều."
            )

        if response_depth != "detailed":
            if parsed_time is not None:
                lines.append(
                    f"• Khung `{time_label}` **nằm trong giờ nhạy cảm triều dâng** (16:30–19:30 / 04:30–07:00); "
                    "đoạn trũng ven kênh có thể ngập ngay cả khi không mưa."
                    if in_peak_window
                    else f"• Ngoài hai khung đỉnh triều phổ biến (`04:30–07:00`, `16:30–19:30`), nguy cơ ngập thuần do triều giảm mạnh."
                )
            else:
                lines.append(
                    "• Đỉnh triều Phú An dễ gây ngập nhất vào **04:30–07:00** và **16:30–19:30** "
                    "(Báo động II: **1.50 m**, Báo động III: **1.60 m**)."
                )
            if tide_records:
                top_r = tide_records[0]
                lines.append(
                    f"• **Điểm cần lưu ý:** {top_r.road_name} ({top_r.segment_desc}) — ngập lịch sử TB ~**{top_r.typical_depth_cm:.0f} cm** "
                    f"(cực đại ~**{top_r.max_depth_cm:.0f} cm**)."
                )
        else:
            if parsed_time is not None:
                if in_peak_window:
                    lines.append(
                        f"• **Đánh giá khung giờ {time_label}:** Đây là **khung giờ nhạy cảm trùng nhịp triều dâng buổi sáng/chiều tại sông Sài Gòn – Kênh Tẻ** "
                        "(thường dâng mạnh từ **16:30–19:30** và **04:30–07:00**, đặc biệt vào ngày **Rằm và Mùng 1 âm lịch**). "
                        "Khi mực triều đạt Báo động II–III (**1.50–1.60 m**), các tuyến trũng ven kênh rạch có thể ngập **kể cả khi trời không mưa**."
                    )
                else:
                    lines.append(
                        f"• **Đánh giá khung giờ {time_label}:** Ngoài hai khung đỉnh triều phổ biến (`04:30–07:00` và `16:30–19:30`), "
                        "nguy cơ ngập thuần do triều thường giảm đáng kể; tuy nhiên vẫn cần kiểm tra mưa lớn cục bộ."
                    )
            else:
                lines.append(
                    "• **Quy luật đỉnh triều trạm Phú An (bán nhật triều không đều):** Mỗi ngày có 2 lần triều lên và 2 lần triều rút; "
                    "khung giờ dễ gây ngập nhất là **04:30–07:00** và **16:30–19:30** vào kỳ triều cường **Rằm (15 ÂL) & Mùng 1 ÂL** (đỉnh năm tháng 9–11 âm lịch). "
                    "Ngưỡng cảnh báo: Báo động I (**1.40 m**), Báo động II (**1.50 m**), Báo động III (**1.60 m**)."
                )
            if tide_records:
                lines.append("**Các đoạn đường liên quan chịu ảnh hưởng triều cường (2022–2026):**")
                for rec in tide_records[:3]:
                    cause = rec.cause_label_vn() if hasattr(rec, "cause_label_vn") else (rec.cause_type or "triều cường")
                    lines.append(
                        f"• **{rec.road_name}** ({rec.district} — {rec.segment_desc}): ngập TB **~{rec.typical_depth_cm:.0f} cm** "
                        f"(cực đại **~{rec.max_depth_cm:.0f} cm**), nguyên nhân: {cause}, {rec.active_time_window} "
                        f"(Nguồn: {rec.source_name}, {rec.recorded_period}). "
                        "(Vượt ngưỡng gầm xe tay ga 15 cm và xe số 25 cm)."
                    )
            lines.append("⚠️ Đây là phân tích dựa trên quy luật lịch triều & hồ sơ ngập quá khứ, không phải cam kết 100% không ngập.")

        llm_text = _synthesize_grounded_analysis(
            raw_query,
            facts,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
            response_depth=response_depth,
        )
        final_text = llm_text if llm_text else "\n".join(lines)

        clarify, followups = generate_proactive_followups(
            "TIDE_ADVISOR",
            flood_roads=[r.road_name for r in tide_records],
        )
        ui_actions = self.toolkit.build_ui_actions(
            raw_query,
            tools_executed=["tool_tide_schedule", "tool_flood_history_media"],
            observations={"flood_history": {"records": [r.to_dict() for r in tide_records[:3]]}},
        )
        return {
            "content": final_text,
            "flood_records": [r.to_dict() for r in tide_records[:3]],
            "articles": [a.to_dict() for a in articles],
            "media_items": media_items,
            "response_depth": response_depth,
            "clarification_question": clarify,
            "follow_up_prompts": followups,
            "ui_actions": ui_actions,
            "badge": "TIDE_ADVISOR • Lịch triều Phú An & Tư vấn giờ đi",
        }

    def _merge_articles_with_live_search(
        self,
        raw_query: str,
        local_articles: List[Dict[str, Any]],
        *,
        place_name: Optional[str] = None,
        force_fallback: bool = False,
        model_choice: str = "auto",
        live_media_out: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """Gọi tool_live_web_search khi online để bổ sung tin báo chí uy tín mới nhất & ảnh bài viết."""
        norm_q = normalize_for_security(raw_query)
        wants_live = any(
            k in norm_q
            for k in (
                "bai bao", "bao chi", "tin tuc", "tin moi", "tim tren mang", "tim kiem",
                "tra cuu", "internet", "google", "moi nhat", "gan day", "hom nay",
                "tuan nay", "dan chung", "cap nhat", "cong ngan trieu", "du an", "ket xe", "sat lo",
            )
        )
        offline_mode = force_fallback or (model_choice or "").lower() == "offline"
        if offline_mode or (not wants_live and len(local_articles) >= 2):
            return local_articles, False

        live_res = self.toolkit.tool_live_web_search(
            raw_query,
            place_name=place_name,
            limit=3,
            force_fallback=offline_mode,
        )
        live_rows = live_res.get("articles") or []
        if live_media_out is not None and live_res.get("media_items"):
            live_media_out.extend(live_res["media_items"])
        if not live_rows:
            return local_articles, False

        # Khi người dùng hỏi tin tức/tìm trên mạng mới nhất, ưu tiên xếp bài báo live lên đầu.
        ordered = (list(live_rows) + list(local_articles)) if wants_live else (list(local_articles) + list(live_rows))
        merged: List[Dict[str, Any]] = []
        seen_titles: set[str] = set()
        for row in ordered:
            t_key = normalize_for_security(row.get("article_title", ""))
            if t_key and t_key not in seen_titles:
                seen_titles.add(t_key)
                merged.append(row)
        return merged[:4], True

    def handle_flood_history_query(
        self,
        raw_query: str,
        *,
        ui_surface: str = "tab_chat",
        force_fallback: bool = False,
        model_choice: str = "auto",
    ) -> Dict[str, Any]:
        """Truy xuất số liệu thống kê, bài báo dẫn chứng (kèm tìm kiếm mạng), điểm ngập và ảnh hiện trường."""
        stats = self.flood_service.get_summary_stats()
        records: List[FloodHistoryRecord] = self.flood_service.query(raw_query, limit=4)
        articles = self.flood_service.query_articles(
            raw_query, road_names=[r.road_name for r in records], limit=3
        )
        svg_items = self.flood_service.get_media_for_records(records, max_items=3)
        real_photos = self.flood_service.get_real_photo_media(articles, max_items=2)
        response_depth = detect_response_depth(raw_query, ui_surface=ui_surface)

        article_dicts = [a.to_dict() for a in articles]
        live_media_items: List[Dict[str, Any]] = []
        article_dicts, used_live_search = self._merge_articles_with_live_search(
            raw_query,
            article_dicts,
            place_name=records[0].road_name if records else None,
            force_fallback=force_fallback,
            model_choice=model_choice,
            live_media_out=live_media_items,
        )
        media_items = (live_media_items + real_photos + svg_items)[:4]

        by_dist_text = ", ".join(f"{dist}: {cnt} điểm" for dist, cnt in stats["by_district"].items())
        periods_text = ", ".join(stats["recorded_periods"])

        lines: List[str] = [
            f"Hiện hệ thống đang theo dõi **{stats['total_points']} điểm/đoạn ngập trọng điểm** "
            f"có trích dẫn nguồn ({by_dist_text}; giai đoạn ghi nhận **{periods_text}**).",
            "",
            "**Chi tiết các điểm ngập liên quan:**",
        ]
        for rec in records:
            lines.append(
                f"• **{rec.road_name}** ({rec.district}) — {rec.segment_desc}: "
                f"ngập TB ~**{rec.typical_depth_cm:.0f} cm** (cực đại ~**{rec.max_depth_cm:.0f} cm**), "
                f"nguyên nhân **{rec.cause_label_vn()}**, thời điểm: {rec.active_time_window} "
                f"(Nguồn: {rec.source_name}, {rec.recorded_period})."
            )

        if article_dicts:
            lines.append("")
            lines.append("**📰 Bài báo & báo cáo dẫn chứng:**")
            for art in article_dicts[:2]:
                lines.append(
                    f"• **{art['article_title']}** ({art['publisher']}, {art['published_date']}) — {art['article_summary']}"
                )

        if media_items:
            lines.append("")
            lines.append(
                "🖼️ Kèm theo **ảnh tư liệu hiện trường & mặt cắt ngưỡng xe** bên dưới "
                "(đây là tư liệu báo chí/lịch sử để đối chiếu mức ngập 15/25/45 cm, không phải camera trực tiếp)."
            )

        clarify, followups = generate_proactive_followups(
            "FLOOD_HISTORY",
            flood_roads=[r.road_name for r in records],
        )
        tools_used = ["tool_flood_history_media"] + (["tool_live_web_search"] if used_live_search else [])
        ui_actions = self.toolkit.build_ui_actions(
            raw_query,
            tools_executed=tools_used,
            observations={"flood_history": {"records": [r.to_dict() for r in records]}},
        )
        return {
            "content": "\n".join(lines),
            "flood_records": [r.to_dict() for r in records],
            "articles": article_dicts,
            "media_items": media_items,
            "response_depth": response_depth,
            "clarification_question": clarify,
            "follow_up_prompts": followups,
            "ui_actions": ui_actions,
            "badge": "FLOOD_HISTORY • Dữ liệu ngập & Tư liệu quá khứ",
        }

    def _build_route_analysis(
        self,
        trace: Any,
        matched_records: List[FloodHistoryRecord],
        *,
        is_warning: bool,
        raw_query: Optional[str],
        enable_llm: bool,
        model_choice: str,
        groq_api_key: Optional[str],
        response_depth: str = "concise",
    ) -> Optional[str]:
        """Tạo phần phân tích chuyên sâu có căn cứ cho lộ trình Dijkstra vừa tính."""
        comp = getattr(trace, "computation", None)
        if comp is None:
            return None

        intent = getattr(trace, "intent", None)
        vehicle_type = getattr(intent, "vehicle_type", VehicleType.SCOOTER) or VehicleType.SCOOTER
        rain_level = getattr(intent, "rain_level", RainLevel.MEDIUM) or RainLevel.MEDIUM
        tide_level = getattr(intent, "tide_level", None)
        veh_name, veh_cm = _VEHICLE_LABELS.get(vehicle_type, ("Xe tay ga", 15))
        rain_desc = _RAIN_LABELS.get(rain_level, str(rain_level))

        m = _extract_route_metrics(comp)
        short_p = m["short_p"]
        safe_p = m["safe_p"]
        status_val = m["status_val"]

        facts: Dict[str, Any] = {
            "origin": getattr(intent, "origin", None),
            "destination": getattr(intent, "destination", None),
            "vehicle": f"{veh_name} (gầm {veh_cm} cm)",
            "rain": rain_desc,
            "tide_hon_dau_m": tide_level,
            "shortest_length_m": round(m["short_len"], 1),
            "safe_length_m": round(m["safe_len"], 1),
            "detour_m": round(m["detour_m"], 1),
            "detour_percent": round(m["detour_pct"], 1),
            "risk_reduction_percent": round(m["risk_red_pct"], 1),
            "route_status": status_val,
            "shortest_steps": (getattr(short_p, "turn_by_turn_steps", None) or [])[:5],
            "safe_steps": (getattr(safe_p, "turn_by_turn_steps", None) or [])[:5],
            "historical_hotspots_near_route": [r.to_dict() for r in matched_records],
        }

        if enable_llm and raw_query and response_depth == "detailed":
            llm_summary = _synthesize_grounded_analysis(
                f"Phân tích kết quả định tuyến cho câu hỏi: {raw_query}",
                facts,
                force_fallback=False,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                response_depth=response_depth,
            )
            if llm_summary:
                return llm_summary

        parts: List[str] = [
            f"• **Đối chiếu phương tiện:** Bạn đang xét **{veh_name}** (ngưỡng lội nước an toàn **≤ {veh_cm} cm**) trong điều kiện **{rain_desc}**"
            + (f", mực triều **{tide_level:.2f} m**." if tide_level is not None else "."),
            f"• **Hiệu quả tránh ngập:** Tuyến đề xuất đi vòng thêm **{m['detour_m']:.0f} m** (+{m['detour_pct']:.1f}%) "
            f"nhưng giúp giảm **{m['risk_red_pct']:.1f}%** điểm rủi ro ngập so với đường ngắn nhất.",
        ]
        if matched_records:
            hotspots = "; ".join(
                f"{r.road_name} (TB ~{r.typical_depth_cm:.0f} cm, {r.cause_label_vn()})"
                for r in matched_records[:2]
            )
            parts.append(f"• **Điểm ngập lịch sử cần lưu ý gần hành lang:** {hotspots}.")
        if is_warning or status_val != "meets_threshold":
            parts.append(
                "• **Lý do cảnh báo:** Có phân đoạn vượt ngưỡng an toàn hoặc độ đi vòng cao; nên ưu tiên kiểm tra thêm ảnh ngập lịch sử hoặc đổi phương tiện gầm cao hơn."
            )
        return "\n".join(parts)

    def build_proactive_enrichment(
        self,
        branch_code: str,
        *,
        trace: Optional[Any] = None,
        understanding: Optional[Any] = None,
        area: Optional[str] = None,
        raw_query: Optional[str] = None,
        enable_llm: bool = False,
        model_choice: str = "auto",
        groq_api_key: Optional[str] = None,
        ui_surface: str = "tab_chat",
    ) -> Dict[str, Any]:
        """Tạo câu hỏi hỏi lại kiểu Gemini, follow-up chips, phân tích tuyến và tư liệu cảnh báo ngập."""
        origin = None
        destination = None
        vehicle_type = None
        rain_level = None
        is_warning = branch_code.upper() == "WARN"
        matched_records: List[FloodHistoryRecord] = []
        matched_articles: List[Any] = []
        media_items: List[Dict[str, str]] = []
        ai_analysis: Optional[str] = None
        response_depth = detect_response_depth(raw_query or "", ui_surface=ui_surface)

        if understanding is not None:
            ctx = getattr(understanding, "context", None)
            if ctx is not None:
                origin = getattr(ctx, "origin", None)
                destination = getattr(ctx, "destination", None)
                vehicle_type = getattr(ctx, "vehicle_type", None)
                rain_level = getattr(ctx, "rain_level", None)
            if not area:
                area = getattr(understanding, "area", None)

        if trace is not None:
            intent = getattr(trace, "intent", None)
            if intent is not None:
                origin = getattr(intent, "origin", None) or origin
                destination = getattr(intent, "destination", None) or destination
                vehicle_type = getattr(intent, "vehicle_type", None) or vehicle_type
                rain_level = getattr(intent, "rain_level", None) or rain_level

            comp = getattr(trace, "computation", None)
            if comp is not None:
                status_val = getattr(getattr(comp, "route_status", None), "value", getattr(comp, "route_status", None))
                if status_val == "reference_only":
                    is_warning = True

                road_hints: List[str] = []
                shortest = getattr(comp, "shortest_path", None)
                if shortest is not None:
                    road_hints.extend(getattr(shortest, "turn_by_turn_steps", None) or [])
                if raw_query:
                    road_hints.append(raw_query)
                if origin:
                    road_hints.append(origin)
                if destination:
                    road_hints.append(destination)

                matched_records = self.flood_service.query_by_road_names(road_hints, limit=2)
                if is_warning and not matched_records:
                    matched_records = self.flood_service.query(raw_query or f"{origin or ''} {destination or ''}", limit=2)
                if is_warning and matched_records:
                    matched_articles = self.flood_service.query_articles(
                        raw_query or "", road_names=[r.road_name for r in matched_records], limit=2
                    )
                    media_items = (
                        self.flood_service.get_media_for_records(matched_records, max_items=2)
                        + self.flood_service.get_real_photo_media(matched_articles, max_items=2)
                    )

                ai_analysis = self._build_route_analysis(
                    trace,
                    matched_records,
                    is_warning=is_warning,
                    raw_query=raw_query,
                    enable_llm=enable_llm,
                    model_choice=model_choice,
                    groq_api_key=groq_api_key,
                    response_depth=response_depth,
                )

        clarify, followups = generate_proactive_followups(
            branch_code,
            origin=origin,
            destination=destination,
            vehicle_type=vehicle_type,
            rain_level=rain_level,
            area=area,
            flood_roads=[r.road_name for r in matched_records],
            is_warning=is_warning,
        )
        ui_actions = self.toolkit.build_ui_actions(
            raw_query or "",
            tools_executed=["tool_route_search", "tool_flood_history_media"] if is_warning else ["tool_route_search"],
            observations={"flood_history": {"records": [r.to_dict() for r in matched_records]}},
            prior_trace=trace,
        )
        return {
            "clarification_question": clarify,
            "follow_up_prompts": followups,
            "flood_records": [r.to_dict() for r in matched_records] if is_warning and matched_records else None,
            "articles": [a.to_dict() for a in matched_articles] if is_warning and matched_articles else None,
            "media_items": media_items if is_warning and media_items else None,
            "ai_analysis": ai_analysis,
            "response_depth": response_depth,
            "ui_actions": ui_actions,
        }

    @staticmethod
    def _in_south_saigon_bbox(coords: Tuple[float, float]) -> bool:
        lat, lon = coords
        return 10.60 <= lat <= 10.77 and 106.60 <= lon <= 106.78

    @classmethod
    def extract_in_scope_place(
        cls,
        raw_query: str,
        *,
        recent_history: Optional[List[Dict[str, str]]] = None,
        prior_trace: Optional[Any] = None,
    ) -> Optional[Tuple[str, Tuple[float, float]]]:
        """Tìm tên đường hoặc địa danh cụ thể trong Q7/Q8/Nhà Bè kèm tọa độ GPS."""
        norm = normalize_for_security(raw_query)
        if not norm:
            return None

        # Không nhận nếu người dùng hỏi về địa điểm ngoài vùng hỗ trợ
        for out_key in _OUT_OF_SCOPE_KEYS:
            if re.search(rf"\b{re.escape(out_key)}\b", norm):
                return None

        # 1. Khớp trực tiếp các địa danh/trục đường trong POI_COORDINATES
        for name, coords in _SORTED_IN_SCOPE_POIS:
            if re.search(rf"\b{re.escape(name)}\b", norm) and cls._in_south_saigon_bbox(coords):
                display = _ACCENTED_PLACE_DISPLAY.get(name)
                if not display:
                    display = name.title()
                    if display.startswith("Dai Lo "):
                        display = "Đại lộ " + display[7:]
                if any(w in name for w in ("nguyen ", "huynh ", "tran ", "le ", "pham ", "ta ", "duong ba ", "lam ", "dao ", "cao ", "hung ", "tung ")) and not display.lower().startswith(("đường ", "đại lộ ", "duong ", "dai lo ")):
                    display = "Đường " + display
                return display, coords

        # 2. Trích cụm tên đường/địa danh sau giới từ ("tại đường ...", "ở cầu ...", "đường ...")
        for pat in (_ROAD_PHRASE_RE, _PLACE_PHRASE_RE):
            for match in pat.finditer(norm):
                cand = _PLACE_TAIL_SPLIT_RE.split(match.group("place"), maxsplit=1)[0].strip()
                if (
                    len(cand) < 4
                    or cand in _DISTRICT_ONLY_KEYS
                    or cand.endswith((" nao", " gi"))
                ):
                    continue
                coords = SpatialService.geocode_offline(cand)
                if coords is not None and cls._in_south_saigon_bbox(coords):
                    return cand.title(), coords

        # 3. Giải tham chiếu đại từ ("ở đó", "đường đó") từ lịch sử hội thoại gần nhất hoặc prior_trace
        if _PRONOUN_REF_RE.search(norm):
            if recent_history:
                for turn in reversed(recent_history):
                    content = str(turn.get("content", ""))
                    found = cls.extract_in_scope_place(content)
                    if found is not None:
                        return found
            if prior_trace is not None and getattr(prior_trace, "intent", None) is not None:
                for ep in (getattr(prior_trace.intent, "destination", None), getattr(prior_trace.intent, "origin", None)):
                    if ep:
                        coords = SpatialService.geocode_offline(ep)
                        if coords is not None and cls._in_south_saigon_bbox(coords):
                            return ep, coords
        return None

    @staticmethod
    def is_web_knowledge_or_feature_query(raw_query: str) -> bool:
        """Nhận diện câu hỏi về cấu trúc 4 Tab, chế độ 3D/ORS/DEM, 11 phường, thuật toán và CSDL của Web."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or _REPORT_CMD_RE.search(norm) or _HELP_REPORT_HOWTO_RE.search(norm):
            return False
        if _REPORT_DEPTH_STMT_RE.search(norm) and not _QUESTION_WORDS_RE.search(norm):
            return False
        if _ACTIVE_ROUTE_FIND_RE.search(norm):
            return False
        return bool(_WEB_FEATURE_RE.search(norm))

    @staticmethod
    def is_community_reports_query(raw_query: str) -> bool:
        """Nhận diện câu hỏi XEM/ĐỌC nhật ký báo ngập cộng đồng (khác với gửi báo cáo hoặc hỏi cách báo)."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or _REPORT_CMD_RE.search(norm) or _HELP_REPORT_HOWTO_RE.search(norm):
            return False
        if _REPORT_DEPTH_STMT_RE.search(norm) and not _QUESTION_WORDS_RE.search(norm):
            return False
        return bool(_COMMUNITY_READ_RE.search(norm))

    @staticmethod
    def is_vehicle_comparison_query(raw_query: str) -> bool:
        """Nhận diện câu hỏi so sánh nhiều loại xe (tay ga 15cm vs xe số 25cm vs ô tô 45cm)."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or _REPORT_CMD_RE.search(norm) or _HELP_REPORT_HOWTO_RE.search(norm):
            return False
        return bool(_COMPARE_VEHICLE_HINT_RE.search(norm))

    @classmethod
    def is_live_web_search_query(cls, raw_query: str) -> bool:
        """Nhận diện câu hỏi cần tìm tin tức/hạ tầng/ngập mới nhất trực tiếp trên Internet."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm or cls._mentions_out_of_scope_place(norm) or _REPORT_CMD_RE.search(norm) or _HELP_REPORT_HOWTO_RE.search(norm):
            return False
        if _REPORT_DEPTH_STMT_RE.search(norm) and not _QUESTION_WORDS_RE.search(norm):
            return False
        if _ROUTE_QUERY_RE.search(norm) or _ACTIVE_ROUTE_FIND_RE.search(norm):
            return False
        return bool(_LIVE_WEB_SEARCH_RE.search(norm))

    @classmethod
    def is_domain_or_place_question(
        cls,
        raw_query: str,
        *,
        recent_history: Optional[List[Dict[str, str]]] = None,
        prior_trace: Optional[Any] = None,
    ) -> bool:
        """Kiểm tra câu hỏi có thuộc lĩnh vực FloodAware Web để Agent xử lý thay vì từ chối cứng."""
        if not raw_query or detect_prompt_injection(raw_query):
            return False
        norm = normalize_for_security(raw_query)
        if not norm:
            return False
        for out_key in _OUT_OF_SCOPE_KEYS:
            if re.search(rf"\b{re.escape(out_key)}\b", norm):
                return False
        if (
            cls.is_web_knowledge_or_feature_query(raw_query)
            or cls.is_community_reports_query(raw_query)
            or cls.is_vehicle_comparison_query(raw_query)
            or cls.is_live_web_search_query(raw_query)
            or match_weather_ward_area(raw_query) is not None
        ):
            return True
        if cls.extract_in_scope_place(raw_query, recent_history=recent_history, prior_trace=prior_trace) is not None:
            return True
        return bool(_DOMAIN_KNOWLEDGE_RE.search(norm))

    def _plan_agent_tools(
        self,
        raw_query: str,
        *,
        place_info: Optional[Tuple[str, Tuple[float, float]]],
        ward_area: Optional[Any] = None,
        recent_history: Optional[List[Dict[str, str]]],
        force_fallback: bool,
        model_choice: str,
        groq_api_key: Optional[str],
    ) -> List[str]:
        """Bước Think/Plan của ReAct Web Master Agent: chọn 1..N công cụ trong 9 Web Tools."""
        tools: List[str] = []
        norm = normalize_for_security(raw_query)

        def _push(t: str) -> None:
            if t not in tools:
                tools.append(t)

        if place_info is not None:
            _push("geocode_place")
        if self.is_web_knowledge_or_feature_query(raw_query):
            _push("tool_web_knowledge_and_stats")
        if self.is_community_reports_query(raw_query):
            _push("tool_community_reports")
        if self.is_vehicle_comparison_query(raw_query):
            _push("tool_compare_vehicles")
        if self.is_live_web_search_query(raw_query):
            _push("tool_live_web_search")
        if ward_area is not None and any(k in norm for k in ("thoi tiet", "du bao", "mua", "24h", "48h", "7 ngay", "tuan toi", "ngay mai", "theo gio", "nhiet do", "gio", "do am", "the nao", "ra sao")):
            _push("tool_weather_forecast")
        elif any(k in norm for k in ("mua", "thoi tiet", "du bao", "24h", "7 ngay", "nhiet do", "gio", "do am", "troi", "nang", "u am", "o dau", "ra sao", "the nao", "on khong")):
            _push("get_live_weather")
        if any(k in norm for k in ("trieu", "gio", "chieu", "sang", "toi", "phu an")) or _wt_extract_clock_time(raw_query):
            _push("tool_tide_schedule")
        if any(k in norm for k in ("ngap", "lu", "nuoc", "duong", "chet may", "xe ")) or place_info is not None:
            _push("tool_flood_history_media")
        if (
            "tool_compare_vehicles" not in tools
            and any(k in norm for k in ("xe tay ga", "xe ga", "xe so", "o to", "gam xe", "chet may", "cm", "phan biet"))
        ):
            _push("tool_web_knowledge_and_stats")

        if not tools and not force_fallback and (model_choice or "").lower() != "offline":
            q_key = groq_api_key or os.getenv("GROQ_API_KEY")
            g_key = os.getenv("GEMINI_API_KEY")
            if q_key or g_key:
                history_snippet = "\n".join(
                    f"{t.get('role')}: {str(t.get('content', ''))[:160]}"
                    for t in (recent_history or [])[-4:]
                )
                allowed_tools = {
                    "geocode_place", "get_live_weather", "tool_weather_forecast",
                    "tool_tide_schedule", "tool_flood_history_media",
                    "tool_community_reports", "tool_compare_vehicles",
                    "tool_web_knowledge_and_stats", "tool_route_search",
                    "tool_live_web_search",
                }
                planner_prompt = (
                    f"Ngữ cảnh gần đây:\n{history_snippet or '(trống)'}\n\n"
                    f"Câu hỏi hiện tại: {raw_query}\n"
                    "Chọn 1 đến 4 công cụ cần gọi trong danh sách: "
                    "[\"geocode_place\", \"tool_weather_forecast\", \"tool_tide_schedule\", "
                    "\"tool_flood_history_media\", \"tool_community_reports\", "
                    "\"tool_compare_vehicles\", \"tool_web_knowledge_and_stats\", \"tool_live_web_search\"]. "
                    "Trả về JSON duy nhất: {\"tools\": [\"...\"]}."
                )
                try:
                    choice = "qwen/qwen3.8-27b" if (model_choice or "auto").lower() == "auto" and q_key else model_choice
                    res = execute_llm_request(
                        prompt=planner_prompt,
                        system_prompt="Chọn công cụ truy xuất dữ kiện Web phù hợp nhất; chỉ trả JSON {\"tools\": [...]}.",
                        json_mode=True,
                        model_choice=choice,
                        gemini_api_key=g_key,
                        groq_api_key=q_key,
                        timeout=3.5,
                        max_attempts=1,
                    )
                    if not res.is_fallback and isinstance(res.json_data, dict):
                        planned = res.json_data.get("tools", [])
                        if isinstance(planned, list):
                            for item in planned:
                                if not isinstance(item, str):
                                    continue
                                mapped = TOOL_ALIASES.get(item, item)
                                # Giữ nguyên tương thích tên cho thời tiết điểm khi chưa có ward cụ thể
                                if mapped == "tool_weather_forecast" and ward_area is None:
                                    mapped = "get_live_weather"
                                if mapped in allowed_tools:
                                    _push(mapped)
                except Exception:
                    pass

        return tools or ["tool_web_knowledge_and_stats"]

    @staticmethod
    def _format_offline_web_master_answer(
        raw_query: str,
        observations: Dict[str, Any],
        *,
        response_depth: str = "detailed",
    ) -> str:
        """Định dạng câu trả lời giàu cấu trúc từ dữ kiện thật theo độ sâu ('concise' vs 'detailed')."""
        del raw_query
        parts: List[str] = []

        # 0. Ngữ cảnh địa điểm đã định vị (nếu chưa có block thời tiết / so sánh xe riêng)
        if "resolved_place" in observations and "weather" not in observations and "vehicle_comparison" not in observations:
            rp = observations["resolved_place"]
            parts.append(f"📍 **Khu vực / tuyến đường đang xét:** **{rp['name']}** (tọa độ {rp['latitude']:.4f}, {rp['longitude']:.4f}).")

        # 1. Kiến thức Web & Thống kê CSDL
        if "web_knowledge" in observations:
            wk = observations["web_knowledge"]
            db_stats = wk.get("database_stats") or {}
            hotspot_stats = wk.get("historical_hotspot_stats") or {}
            if wk.get("vehicle_and_flood_rules"):
                vfr = wk["vehicle_and_flood_rules"]
                clr = vfr["vehicle_safe_clearance_cm"]
                clr_str = ", ".join(f"**{k}** ≤ {v} cm" for k, v in clr.items())
                parts.append(f"• **Ngưỡng ngập an toàn theo phương tiện:** {clr_str}.")
                parts.append(f"• **Quy tắc cảnh báo:** {vfr['detour_warning_rule']}")
            if wk.get("tabs_and_modes"):
                parts.append("**🗺️ Kiến trúc 4 Tab & Tính năng trên Web FloodAware:**")
                for tab in wk["tabs_and_modes"].values():
                    parts.append(f"• **{tab['title']}:** {tab['summary']}")
                    if tab.get("map_modes"):
                        modes_txt = " | ".join(f"`{k}`: {v.split('—')[0].strip()}" for k, v in tab["map_modes"].items())
                        parts.append(f"  - *4 chế độ bản đồ:* {modes_txt}.")
            if wk.get("supported_wards_2025"):
                grouped: Dict[str, List[str]] = {}
                for w in wk["supported_wards_2025"]:
                    grouped.setdefault(w["group"], []).append(w["name"])
                parts.append(f"**📍 {len(wk['supported_wards_2025'])} khu vực/phường hỗ trợ sau sắp xếp 2025:**")
                for grp, names in grouped.items():
                    parts.append(f"• **{grp}:** {', '.join(names)}.")
            if wk.get("algorithms_and_ct"):
                alg = wk["algorithms_and_ct"]
                fm = alg["formulas"]
                parts.append("**⚙️ Thuật toán, Công thức & Kiểm định An toàn:**")
                parts.append(f"• Trọng số Dijkstra: `{fm['edge_weight']}` (tách cạnh Shapely 50–100 m).")
                parts.append(f"• Quy đổi trắc địa: `{fm['geoid_conversion']}`.")
                parts.append(f"• Crowdsourcing EWMA: `{fm['crowdsourcing_ewma']}`.")
                parts.append("• Ngưỡng ngập xe: Xe tay ga **≤ 15 cm**, Xe số **≤ 25 cm**, Ô tô **≤ 45 cm**; cảnh báo `WARN` khi đi vòng **> 50%**.")
            if db_stats or wk.get("provenance"):
                parts.append("**🗄️ Cơ sở dữ liệu & Nguồn dữ liệu (Provenance):**")
                if db_stats:
                    parts.append(
                        f"• CSDL SQLite hiện lưu **{db_stats.get('total_roads_in_master', 0):,} tuyến đường**, "
                        f"**{db_stats.get('total_routing_sub_edges', 0):,} tiểu phân đoạn định tuyến**, "
                        f"**{db_stats.get('total_tide_records', 0):,} mốc thủy triều Phú An** và "
                        f"**{db_stats.get('total_user_feedback', 0):,} báo cáo cộng đồng** "
                        f"(cùng **{hotspot_stats.get('total_points', 20)} điểm ngập lịch sử** 2022–2026)."
                    )
                prov = wk.get("provenance") or {}
                datasets = prov.get("datasets") or []
                if datasets:
                    ds_labels = "; ".join(f"{d.get('name', d.get('id'))} ({d.get('source', '')})" for d in datasets[:4])
                    parts.append(f"• Nguồn dữ liệu gốc (`provenance.json`): {ds_labels}.")

        # 2. Nhật ký Báo ngập Cộng đồng (EWMA)
        if "community_reports" in observations:
            cr = observations["community_reports"]
            rule = cr.get("ewma_consensus_rule", {})
            parts.append("**📡 Nhật ký Báo ngập Cộng đồng (Bảng `user_feedback`):**")
            reports = cr.get("reports") or []
            if reports:
                for rep in reports[:6]:
                    depth_s = f" (~{rep['water_depth_cm']:.0f} cm)" if rep.get("water_depth_cm") is not None else ""
                    parts.append(
                        f"• **#{rep.get('feedback_id')} • {rep['road_or_segment']}**: "
                        f"{rep['status_label_vn']}{depth_s} — ghi nhận lúc `{rep.get('timestamp')}`."
                    )
            else:
                parts.append(f"• {cr.get('note') or 'Hiện chưa có báo cáo ngập cộng đồng mới trong CSDL.'}")
            parts.append(
                f"• *Cơ chế chống nhiễu:* Mô hình dùng lọc **EWMA (α = {rule.get('ewma_alpha', 0.35)})** "
                f"và chốt chặn **đồng thuận ≥ {rule.get('consensus_reports_required', 3)} báo cáo trùng khớp trong {rule.get('consensus_window_minutes', 60)} phút** mới cập nhật trọng số đồ thị."
            )

        # 3. So sánh 3 loại phương tiện (15cm / 25cm / 45cm)
        if "vehicle_comparison" in observations:
            vc = observations["vehicle_comparison"]
            comps = vc.get("comparisons") or []
            rain_vn_map = {
                "none": "không mưa",
                "light": "mưa nhỏ",
                "medium": "mưa vừa",
                "heavy": "mưa lớn",
            }
            rain_vn_lbl = rain_vn_map.get(
                str(vc.get("rain_level") or "medium").lower(),
                str(vc.get("rain_level") or "mưa vừa"),
            )
            if comps:
                parts.append(
                    f"**🛵🚗 So sánh 3 loại phương tiện** từ **{vc.get('origin')}** đến **{vc.get('destination')}** "
                    f"(điều kiện **{rain_vn_lbl}**):"
                )
                parts.append("| Phương tiện | Gầm an toàn | Ngắn nhất | Ít ngập | Đi vòng | Giảm rủi ro | Trạng thái |")
                parts.append("|---|---:|---:|---:|---:|---:|---|")
                for c in comps:
                    if "error" in c:
                        parts.append(f"| {c['vehicle_label']} | ≤ {c['safe_clearance_cm']} cm | — | — | — | — | Lỗi tính: {c['error']} |")
                    else:
                        st_lbl = "Đạt ngưỡng" if c["route_status"] == "meets_threshold" else "WARN (Tham khảo)"
                        parts.append(
                            f"| **{c['vehicle_label']}** | ≤ {c['safe_clearance_cm']} cm | "
                            f"{c['shortest_length_m']:.0f} m | {c['safe_length_m']:.0f} m | "
                            f"+{c['detour_m']:.0f} m ({c['detour_percent']:.1f}%) | "
                            f"**{c['risk_reduction_percent']:.1f}%** | {st_lbl} |"
                        )
            else:
                parts.append("**🛵🚗 So sánh khả năng lội nước 3 loại xe trên FloodAware:**")
                parts.append("| Phương tiện | Ngưỡng mô hình | Khuyến nghị |")
                parts.append("|---|---:|---|")
                for sp in vc.get("vehicle_specs", []):
                    parts.append(f"| **{sp['label']}** | ≤ {sp['safe_clearance_cm']} cm | {sp['guidance']} |")
                parts.append("• Để tính quãng đường đi vòng cụ thể cho từng xe, hãy cho biết **Điểm đi → Điểm đến** (VD: *từ Cầu Kênh Tẻ đến RMIT*).")

        # 4. Thời tiết & Dự báo 24h / 7 ngày
        if "weather" in observations:
            wf = observations["weather"]
            if wf.get("status") == "live" and wf.get("mode") == "area_forecast_24h_7d":
                cur = wf["current"]
                n24 = wf["next_24h_summary"]
                if response_depth != "detailed":
                    parts.append(
                        f"🌦️ **{wf['area_label']} ({cur['time_vn']}):** {cur['label']}, **{cur.get('temperature_c')}°C**, "
                        f"mưa **{cur.get('rain_rate_mm_h')} mm/giờ** (mức `{cur.get('rain_level')}`). "
                        f"24h tới: tổng mưa ~**{n24['total_rain_mm']} mm** (đỉnh **{n24['max_hourly_rain_mm']} mm/giờ**)."
                    )
                else:
                    parts.append(
                        f"🌦️ **Dự báo tại {wf['area_label']}** (mở rộng từ Open-Meteo — {wf.get('area_note', '')}):"
                    )
                    parts.append(
                        f"• **Hiện tại ({cur['time_vn']}):** {cur['label']}, nhiệt độ **{cur.get('temperature_c')}°C**, "
                        f"độ ẩm **{cur.get('humidity_pct')}%**, cường độ mưa **{cur.get('rain_rate_mm_h')} mm/giờ** "
                        f"(mức mô hình `{cur.get('rain_level')}`), gió **{cur.get('wind_kmh')} km/giờ**."
                    )
                    parts.append(
                        f"• **24 giờ tới:** Tổng lượng mưa dự kiến **{n24['total_rain_mm']} mm** "
                        f"(đỉnh theo giờ **{n24['max_hourly_rain_mm']} mm** lúc {n24.get('peak_rain_time_vn') or 'đang cập nhật'}), "
                        f"nhiệt độ từ **{n24.get('temp_min_c')}°C đến {n24.get('temp_max_c')}°C**."
                    )
                    d7 = wf.get("next_7d_summary") or []
                    if d7:
                        d_preview = " | ".join(f"{d['day']}: {d['label']} ({d.get('precip_sum_mm') or 0:.1f} mm)" for d in d7[:3])
                        parts.append(f"• **Xu hướng 3–7 ngày tới:** {d_preview}.")
            elif wf.get("status") == "live":
                mm = wf["mm_per_hour"]
                place_name = wf.get("location_name", "khu vực đã chọn")
                rain_desc = "không ghi nhận mưa" if mm <= 0 else f"đang có mưa ({mm:.1f} mm/giờ, mức {wf['rain_level']})"
                extra = []
                if wf.get("temperature_c") is not None:
                    extra.append(f"nhiệt độ {wf['temperature_c']:.1f}°C")
                if wf.get("humidity_percent") is not None:
                    extra.append(f"độ ẩm {wf['humidity_percent']:.0f}%")
                if wf.get("wind_kmh") is not None:
                    extra.append(f"gió {wf['wind_kmh']:.1f} km/giờ")
                extra_str = f" ({', '.join(extra)})" if extra else ""
                if response_depth != "detailed":
                    parts.append(
                        f"🌦️ **{place_name}**: Open-Meteo ước tính **{rain_desc}** lúc {wf['valid_at_vn']} giờ VN{extra_str} (ước tính mô hình gần tuyến)."
                    )
                else:
                    parts.append(
                        f"🌦️ Tại **{place_name}** (tọa độ {wf['latitude']:.4f}, {wf['longitude']:.4f}): Open-Meteo ước tính **{rain_desc}** "
                        f"lúc {wf['valid_at_vn']} giờ Việt Nam{extra_str}."
                    )
                    parts.append("• Lưu ý: Đây là ước tính mô hình tại điểm mẫu gần tuyến, không phải cảm biến ngập mặt đường.")
            else:
                target_lbl = wf.get("target_label") or wf.get("area_label") or wf.get("location_name") or "khu vực đã chọn"
                parts.append(f"🌦️ **{target_lbl}:** {wf.get('note', 'Chưa tải được dữ liệu thời tiết.')}")

        # 5. Lịch triều Phú An
        if "tide" in observations:
            td = observations["tide"]
            obs_row = td.get("observation")
            if obs_row is not None:
                h_hd = float(obs_row["muc_nuoc_hon_dau"])
                h_egm = float(obs_row.get("muc_nuoc_egm2008", round(h_hd + float(td.get("geoid_offset_C_m", -0.18)), 2)))
                parts.append(
                    f"🌊 **Thủy triều Phú An ({td['requested_time_vn']}):** Mực nước **{h_hd:.2f} m** (Hòn Dấu) | "
                    f"Geoid EGM2008: **{h_egm:.2f} m** — **{obs_row.get('canh_bao_muc', '')}**."
                )

        # 6. Dữ liệu ngập lịch sử & Bài báo dẫn chứng
        if "flood_history" in observations:
            fh = observations["flood_history"]
            if fh.get("records"):
                for r in fh["records"]:
                    cause = r.get("cause_label") or r.get("cause_type") or "triều cường/mưa lớn"
                    source = r.get("source_name") or "CSDL FloodAware"
                    period = r.get("recorded_period") or "2022–2026"
                    parts.append(
                        f"• **Dữ liệu ngập liên quan:** {r['road_name']} ({r['segment_desc']}) "
                        f"từng ngập TB ~**{r['typical_depth_cm']:.0f} cm** (cực đại ~**{r['max_depth_cm']:.0f} cm**, "
                        f"nguyên nhân: {cause}) (Nguồn: {source}, {period})."
                    )
            elif fh.get("note"):
                parts.append(f"• **Hồ sơ ngập:** {fh['note']}")
            if response_depth == "detailed" and fh.get("articles"):
                top_art = fh["articles"][0]
                parts.append(
                    f"• **📰 Báo chí & báo cáo dẫn chứng:** *{top_art['article_title']}* "
                    f"({top_art['publisher']}, {top_art['published_date']}) — {top_art['article_summary']}"
                )

        # 7. Tin tức & Tìm kiếm Internet trực tuyến
        if "live_web_search" in observations:
            lws = observations["live_web_search"]
            lws_arts = lws.get("articles") or []
            if lws_arts:
                parts.append(f"**🌐 Kết quả tìm kiếm trực tuyến mới nhất (`{lws.get('query', '')}`):**")
                for art in lws_arts[:3]:
                    summary = art.get("article_excerpt") or art.get("article_summary") or ""
                    parts.append(
                        f"• **{art['article_title']}** ({art['publisher']}, {art['published_date']}): {summary}"
                    )

        if not parts:
            return (
                "Mình đã kiểm tra tri thức và công cụ của FloodAware trong phạm vi Quận 7, Quận 8 và Nhà Bè. "
                "Bạn hãy cho biết thêm điểm đi → điểm đến, tên phường hoặc loại xe để mình phân tích chi tiết hơn nhé."
            )
        return "\n".join(parts)

    def run_autonomous_agent_turn(
        self,
        raw_query: str,
        *,
        orchestrator: Optional[Any] = None,
        recent_history: Optional[List[Dict[str, str]]] = None,
        prior_trace: Optional[Any] = None,
        active_page: str = "PAGE_AI_REPORT",
        force_fallback: bool = False,
        model_choice: str = "auto",
        groq_api_key: Optional[str] = None,
        ui_surface: str = "tab_chat",
    ) -> Dict[str, Any]:
        """Vòng lặp ReAct Web Master Agent (Plan 8 Tools -> Execute & Observe -> Synthesize -> UI Actions)."""
        response_depth = detect_response_depth(raw_query, ui_surface=ui_surface)
        ward_area = match_weather_ward_area(raw_query)
        place_info = self.extract_in_scope_place(
            raw_query,
            recent_history=recent_history,
            prior_trace=prior_trace,
        )
        planned_tools = self._plan_agent_tools(
            raw_query,
            place_info=place_info,
            ward_area=ward_area,
            recent_history=recent_history,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
        )

        db_mgr = getattr(orchestrator, "db_manager", None) if orchestrator is not None else None
        observations: Dict[str, Any] = {
            "user_query": raw_query,
            "active_web_context": {
                "active_page": active_page,
                "has_open_route": bool(prior_trace and getattr(prior_trace, "computation", None)),
            },
            "recent_conversation": (recent_history or [])[-4:],
            "tools_executed": [],
        }

        # Tool: geocode_place
        if place_info is not None:
            place_name, (lat, lon) = place_info
            observations["tools_executed"].append("geocode_place")
            observations["resolved_place"] = {"name": place_name, "latitude": lat, "longitude": lon}

        # Tool: tool_web_knowledge_and_stats
        if "tool_web_knowledge_and_stats" in planned_tools:
            observations["tools_executed"].append("tool_web_knowledge_and_stats")
            observations["web_knowledge"] = self.toolkit.tool_web_knowledge_and_stats(
                raw_query, db_manager=db_mgr
            )

        # Tool: tool_community_reports
        if "tool_community_reports" in planned_tools:
            observations["tools_executed"].append("tool_community_reports")
            observations["community_reports"] = self.toolkit.tool_community_reports(
                raw_query, db_manager=db_mgr, limit=8
            )

        # Tool: tool_compare_vehicles
        if "tool_compare_vehicles" in planned_tools:
            observations["tools_executed"].append("tool_compare_vehicles")
            observations["vehicle_comparison"] = self.toolkit.tool_compare_vehicles(
                raw_query, orchestrator=orchestrator, prior_trace=prior_trace
            )

        # Tool: get_live_weather / tool_weather_forecast
        if "tool_weather_forecast" in planned_tools or "get_live_weather" in planned_tools:
            tool_label = "tool_weather_forecast" if "tool_weather_forecast" in planned_tools else "get_live_weather"
            observations["tools_executed"].append(tool_label)
            observations["weather"] = self.toolkit.tool_weather_forecast(
                raw_query,
                orchestrator=orchestrator,
                place_info=place_info,
                ward_area=ward_area,
                force_fallback=force_fallback,
            )

        # Tool: tool_tide_schedule
        if "tool_tide_schedule" in planned_tools or "get_tide_info" in planned_tools:
            observations["tools_executed"].append("tool_tide_schedule")
            observations["tide"] = self.toolkit.tool_tide_schedule(raw_query, db_manager=db_mgr)

        # Tool: tool_flood_history_media & tool_live_web_search
        matched_records: List[FloodHistoryRecord] = []
        matched_articles: List[Any] = []
        fh_res: Dict[str, Any] = {}
        attach_records_to_ui = False
        attach_articles_to_ui = False
        live_media_items: List[Dict[str, Any]] = []
        merged_art_dicts: List[Dict[str, Any]] = []
        used_live = False
        norm_raw = normalize_for_security(raw_query)
        asks_articles_or_media = any(
            k in norm_raw
            for k in (
                "bai bao", "bao chi", "hinh anh", "anh ngap", "anh thuc te", "tu lieu",
                "tin tuc", "tin moi", "dan chung", "tim tren mang", "tim kiem", "cong ngan trieu",
            )
        )
        if "tool_flood_history_media" in planned_tools or "get_flood_history" in planned_tools:
            observations["tools_executed"].append("tool_flood_history_media")
            fh_res = self.toolkit.tool_flood_history_media(
                raw_query,
                place_name=place_info[0] if place_info is not None else None,
                limit=3,
            )
            matched_records = fh_res.pop("_raw_records", [])
            matched_articles = fh_res.pop("_raw_articles", [])
            merged_art_dicts, used_live = self._merge_articles_with_live_search(
                raw_query,
                fh_res.get("articles") or [a.to_dict() for a in matched_articles],
                place_name=place_info[0] if place_info is not None else (matched_records[0].road_name if matched_records else None),
                force_fallback=force_fallback,
                model_choice=model_choice,
                live_media_out=live_media_items,
            )
            fh_res["articles"] = merged_art_dicts
            if used_live:
                observations["tools_executed"].append("tool_live_web_search")
            if place_info is not None and not matched_records:
                fh_res["note"] = (
                    f"{place_info[0]} không nằm trong danh mục điểm ngập trọng điểm 2022–2026 đã lưu; "
                    "vẫn cần chú ý các nút giao trũng lân cận khi mưa lớn."
                )
            observations["flood_history"] = fh_res
            attach_records_to_ui = bool(matched_records) and (
                place_info is not None or "ngap" in norm_raw or asks_articles_or_media
            )
            attach_articles_to_ui = bool(merged_art_dicts) and (attach_records_to_ui or asks_articles_or_media)

        if "tool_live_web_search" in planned_tools and not used_live:
            live_res = self.toolkit.tool_live_web_search(
                raw_query,
                place_name=place_info[0] if place_info is not None else None,
                limit=3,
                force_fallback=force_fallback,
            )
            live_arts = live_res.get("articles") or []
            if live_arts:
                observations["tools_executed"].append("tool_live_web_search")
                observations["live_web_search"] = live_res
                merged_art_dicts = live_arts
                attach_articles_to_ui = True
            if live_res.get("media_items"):
                live_media_items.extend(live_res["media_items"])

        # Bước Synthesize: Tổng hợp tự nhiên có căn cứ qua LLM (hoặc định dạng tất định theo response_depth)
        llm_answer = _synthesize_grounded_analysis(
            raw_query,
            observations,
            force_fallback=force_fallback,
            model_choice=model_choice,
            groq_api_key=groq_api_key,
            response_depth=response_depth,
        )
        content = (
            llm_answer
            if llm_answer
            else self._format_offline_web_master_answer(raw_query, observations, response_depth=response_depth)
        )

        combined_media = live_media_items + (
            list(fh_res.get("media_items") or [])
            if (attach_records_to_ui or asks_articles_or_media)
            else []
        )
        media_items = combined_media[:4] if combined_media else None

        ui_actions = self.toolkit.build_ui_actions(
            raw_query,
            tools_executed=observations["tools_executed"],
            observations=observations,
            prior_trace=prior_trace,
            ward_area=ward_area,
        )

        if "tool_community_reports" in observations["tools_executed"]:
            clarify = "Bạn có đang đi qua tuyến đường nào vừa được báo ngập không? Bạn có thể gửi thêm xác nhận ở khung Báo ngập bên phải."
            followups = [
                "Từ Cầu Kênh Tẻ đến RMIT đi đường nào tránh đường vừa báo ngập?",
                "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
                "Cơ chế EWMA và đồng thuận 3 báo cáo hoạt động thế nào?",
                "Mở Tab Dự báo thời tiết Quận 7",
            ]
        elif "tool_compare_vehicles" in observations["tools_executed"]:
            clarify = "Bạn muốn chuyển sang chạy tuyến chi tiết trên Bản đồ 3D cho loại xe nào trong 3 xe trên?"
            followups = [
                "Từ Cầu Kênh Tẻ đến RMIT đi xe tay ga đường nào ít ngập?",
                "Tại sao hệ thống cảnh báo WARN khi đi vòng quá 50%?",
                "Hôm nay cộng đồng đã báo ngập những tuyến đường nào?",
                "Chiều nay 17h30 đi đường Trần Xuân Soạn có ngập do triều cường không?",
            ]
        elif ward_area is not None:
            clarify = f"Bạn có cần tìm lộ trình tránh ngập qua khu vực {ward_area.name} với mức mưa dự báo trên không?"
            followups = [
                "Tìm đường từ Cầu Kênh Tẻ đến RMIT lúc mưa lớn",
                f"{ward_area.name} có điểm ngập lịch sử nào đáng chú ý?",
                "Hôm nay cộng đồng đã báo ngập những đường nào?",
                "So sánh đi xe tay ga vs ô tô qua Quận 7 lúc mưa",
            ]
        elif place_info is not None:
            p_name = place_info[0]
            clarify = (
                f"Bạn có đang chuẩn bị đi qua **{p_name}** không? "
                "Hãy cho mình biết điểm đi/điểm đến và loại xe (xe tay ga 15cm, xe số 25cm hay ô tô 45cm) để mình tìm đường tránh ngập cho bạn."
            )
            followups = [
                f"Tìm đường từ {p_name} đến ĐH Tôn Đức Thắng bằng xe tay ga",
                f"Tìm đường từ Cầu Kênh Tẻ qua {p_name} lúc mưa lớn",
                "Đường Huỳnh Tấn Phát ngập thế nào? Cho xem dữ liệu và hình ảnh lịch sử",
                "Thời điểm nào trong ngày ở Quận 7 và Nhà Bè dễ gặp đỉnh triều cường gây ngập nhất?",
            ]
        elif "tool_web_knowledge_and_stats" in observations["tools_executed"]:
            clarify = "Bạn muốn mở trực tiếp Tab nào hoặc thử tìm lộ trình tránh ngập mẫu trên FloodAware ngay bây giờ?"
            followups = [
                "Từ Cầu Kênh Tẻ đến ĐH RMIT đi xe tay ga, đường nào ít ngập?",
                "Hôm nay cộng đồng đã báo ngập những tuyến đường nào?",
                "Dự báo thời tiết 24h tới ở Phường Tân Mỹ Quận 7 thế nào?",
                "So sánh giúp mình đi từ Cầu Kênh Tẻ đến RMIT bằng xe tay ga vs ô tô",
            ]
        else:
            clarify, followups = generate_proactive_followups("CHAT")

        return {
            "content": content,
            "flood_records": [r.to_dict() for r in matched_records] if attach_records_to_ui and matched_records else None,
            "articles": merged_art_dicts if attach_articles_to_ui and merged_art_dicts else None,
            "media_items": media_items,
            "response_depth": response_depth,
            "clarification_question": clarify,
            "follow_up_prompts": followups,
            "ui_actions": ui_actions,
            "badge": f"AGENT_TOOL • {', '.join(observations['tools_executed'])}",
            "tools_executed": observations["tools_executed"],
        }
