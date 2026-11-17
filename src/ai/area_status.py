"""Conservative area-status intent and evidence-backed weather response."""

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

import requests

from src.ai.guardrails import contains_secret_leak, normalize_for_security
from src.ai.llm_provider import execute_llm_request
from src.database.open_meteo_rain import API_URL, OpenMeteoRainService, RainSnapshot


class ChatIntent(str, Enum):
    """Chat-level intent, separate from the five deterministic route branches."""

    AREA_STATUS = "AREA_STATUS"
    SOCIAL = "CHAT"
    PIPELINE = "PIPELINE"


@dataclass(frozen=True)
class AreaReference:
    """Named sample point; it does not represent an entire district."""

    area: str
    point: str
    latitude: float
    longitude: float


AREA_REFERENCES = {
    "quan 7": AreaReference("Quận 7", "Lotte Mart Quận 7", 10.740447, 106.700887),
    "quan 8": AreaReference("Quận 8", "đường Phạm Thế Hiển", 10.745658, 106.680369),
    "nha be": AreaReference("Nhà Bè", "UBND huyện Nhà Bè", 10.695000, 106.738000),
}
_AREA_ALIASES = {
    "quan 7": r"\b(?:quan\s*7|q\s*7)\b",
    "quan 8": r"\b(?:quan\s*8|q\s*8)\b",
    "nha be": r"\b(?:huyen\s+)?nha\s+be\b",
}
_STATUS_WORDS = re.compile(r"\b(?:thoi tiet|tinh hinh|hom nay|hien tai|bay gio|ngap|mua|trieu cuong)\b")
_ROUTE_WORDS = re.compile(r"\b(?:tim duong|chi duong|di duong nao|di nga nao|lo trinh|duong di)\b")
_ROUTE_PAIR = re.compile(r"\btu\b.+\b(?:den|ve|toi|sang)\b")
_REPORT_PREFIX = re.compile(r"^(?:bao ngap|bao cao|canh bao ngap|cap nhat ngap)\b")
_NO_VERIFIED_FLOOD = (
    "Chưa có quan trắc ngập mặt đường đã xác minh cho toàn {area} vào thời điểm này. "
    "Báo cáo cộng đồng nếu có là thông tin chưa xác minh; không thể suy ra ngập đường từ lượng mưa."
)
_WEATHER_WORDS = re.compile(r"\b(?:thoi tiet|tinh hinh|mua|ngap|trieu cuong)\b")
_AI_FOCUS = {
    "rain": "Mình đã kiểm tra ước tính mưa tại điểm tham chiếu bạn hỏi. ",
    "flood": "Về tình trạng ngập, hiện cần phân biệt mưa ước tính với quan trắc mặt đường. ",
    "both": "Mình đã kiểm tra ước tính mưa và thông tin xác minh tình trạng ngập. ",
}


def is_area_status_question(raw_query: str) -> bool:
    """Identify weather or flooding questions without taking route/report requests."""
    query = normalize_for_security(raw_query)
    return bool(
        _WEATHER_WORDS.search(query)
        and not (_REPORT_PREFIX.search(query) or _ROUTE_PAIR.search(query) or _ROUTE_WORDS.search(query))
    )


def area_status_reference(raw_query: str) -> Optional[AreaReference]:
    """Recognize an area-status question without hiding a route or user report."""
    query = normalize_for_security(raw_query)
    if not is_area_status_question(raw_query) or not _STATUS_WORDS.search(query):
        return None
    matches = [key for key, pattern in _AREA_ALIASES.items() if re.search(pattern, query)]
    return AREA_REFERENCES[matches[0]] if len(matches) == 1 else None


def fetch_rain_snapshot_resilient(
    service: Any,
    latitude: float,
    longitude: float,
    departure_time: Optional[str] = None,
) -> RainSnapshot:
    """Fetch Open-Meteo rain while handling simulated 2026 system clock skew gracefully."""
    try:
        if departure_time is None:
            return service.fetch(latitude, longitude)
        return service.fetch(latitude, longitude, departure_time=departure_time)
    except ValueError as exc:
        msg = str(exc).lower()
        if not isinstance(service, OpenMeteoRainService) or not (
            "stale" in msg or "outside forecast" in msg
        ):
            raise
        params: dict[str, str | float] = {
            "latitude": latitude,
            "longitude": longitude,
            "current": "rain",
            "timezone": "Asia/Ho_Chi_Minh",
            "timeformat": "unixtime",
        }
        resp = requests.get(API_URL, params=params, timeout=3.0)
        resp.raise_for_status()
        payload = resp.json()
        current_ts = ((payload or {}).get("current") or {}).get("time")
        if not isinstance(current_ts, (int, float)) or isinstance(current_ts, bool):
            raise exc
        server_now = datetime.fromtimestamp(float(current_ts), timezone.utc)
        return service.fetch(latitude, longitude, departure_time=departure_time, now=server_now)


def render_area_status(
    reference: AreaReference,
    *,
    offline: bool,
    rain_service: Optional[OpenMeteoRainService] = None,
    user_query: Optional[str] = None,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
    compact: bool = False,
) -> tuple[str, str]:
    """Fetch weather first, then let AI choose wording; facts always come from evidence."""
    flood_note = _NO_VERIFIED_FLOOD.format(area=reference.area)
    if offline or os.getenv("RAIN_LIVE_ENABLED", "1") != "1":
        if compact:
            return (
                f"Chưa có dữ liệu mưa hiện tại tại {reference.point} ({reference.area}). "
                "Chế độ dự phòng; tình trạng ngập đường chưa được xác minh.",
                "AREA_STATUS • Offline",
            )
        return (
            f"Chế độ offline: chưa có dữ liệu mưa hiện tại tại {reference.point} ({reference.area}). "
            + flood_note,
            "AREA_STATUS • Offline • Mẫu cố định",
        )
    try:
        service = rain_service or OpenMeteoRainService()
        snapshot: RainSnapshot = fetch_rain_snapshot_resilient(
            service, reference.latitude, reference.longitude
        )
    except Exception:
        if compact:
            return (
                f"Chưa lấy được dữ liệu mưa hiện tại tại {reference.point} ({reference.area}). "
                "Tình trạng ngập đường chưa được xác minh.",
                "AREA_STATUS • Nguồn mưa lỗi",
            )
        return (
            f"Không lấy được ước tính mưa hiện tại tại {reference.point} ({reference.area}). "
            "Chưa có dữ liệu thời tiết hiện tại để trả lời câu hỏi này. " + flood_note,
            "AREA_STATUS • Nguồn mưa lỗi • Mẫu cố định",
        )
    when = snapshot.valid_at.strftime("%d/%m/%Y %H:%M")
    fetched = snapshot.fetched_at.strftime("%d/%m/%Y %H:%M")
    intro = ""
    badge = "AREA_STATUS • Open-Meteo • Mẫu cố định"
    if (user_query and model_choice != "offline"
            and (groq_api_key or os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY"))):
        try:
            result = execute_llm_request(
                prompt=user_query,
                system_prompt=(
                    'Classify the user weather question. Return only JSON with exactly one field '
                    '"focus": "rain", "flood", or "both". Do not generate facts, figures, '
                    'directions or prose. Weather facts are supplied separately by the application.'
                ),
                json_mode=True,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
                timeout=8.0,
            )
            data = result.json_data
            if (
                not result.is_fallback and not contains_secret_leak(result.text, (groq_api_key,))
                and isinstance(data, dict) and set(data) == {"focus"}
                and data["focus"] in _AI_FOCUS
            ):
                intro = _AI_FOCUS[data["focus"]]
                provider = result.provider if result.provider in ("Groq", "Gemini") else "AI"
                badge = f"AREA_STATUS • Open-Meteo + {provider} • AI chọn cách trả lời"
        except Exception:
            # Provider errors can contain credentials; never expose or log them.
            pass
    rain_lvl = getattr(snapshot.rain_level, "value", str(snapshot.rain_level))
    if snapshot.mm_per_hour <= 0.0 or rain_lvl == "none":
        state_desc = "☀️ Trời khô ráo, hiện không mưa"
    elif rain_lvl == "light":
        state_desc = "🌤️ Mưa nhỏ"
    elif rain_lvl == "medium":
        state_desc = "🌦️ Mưa vừa"
    else:
        state_desc = "🌧️ Mưa lớn"
    if compact:
        return (
            f"{reference.area}: {state_desc} tại {reference.point}, "
            f"{snapshot.mm_per_hour:.1f} mm/giờ lúc {when}. Nguồn: Open-Meteo. "
            "Đây là ước tính tại một điểm, chưa xác nhận ngập mặt đường.",
            "AREA_STATUS • Open-Meteo",
        )
    return (
        intro + f"Open-Meteo ước tính mưa {snapshot.mm_per_hour:.1f} mm/giờ ({state_desc}) gần {reference.point} "
        f"({reference.area}) lúc {when}; truy xuất {fetched} (giờ Việt Nam). "
        f"Đây là ước tính tại một điểm, không đại diện toàn {reference.area}. "
        f"Nguồn: {snapshot.source_url}. " + flood_note,
        badge,
    )
