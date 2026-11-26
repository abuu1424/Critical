"""Conservative area-status intent and evidence-backed weather response."""

import os
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import requests

from src.ai.guardrails import contains_secret_leak, normalize_for_security
from src.ai.llm_provider import execute_llm_request
from src.database.open_meteo_rain import OpenMeteoRainService, WeatherSnapshot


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
_SKY_QUESTION = r"troi\s+(?:nhu the nao|the nao|ra sao|sao roi|ntn)"
_STATUS_WORDS = re.compile(rf"\b(?:thoi tiet|tinh hinh|hom nay|hien tai|bay gio|ngap|mua|trieu cuong|{_SKY_QUESTION})\b")
_ROUTE_WORDS = re.compile(r"\b(?:tim duong|chi duong|di duong nao|di nga nao|lo trinh|duong di)\b")
_ROUTE_PAIR = re.compile(r"\btu\b.+\b(?:den|ve|toi|sang)\b")
_REPORT_PREFIX = re.compile(r"^(?:bao ngap|bao cao|canh bao ngap|cap nhat ngap)\b")
_NO_VERIFIED_FLOOD = (
    "Chưa có quan trắc ngập mặt đường đã xác minh cho toàn {area} vào thời điểm này. "
    "Báo cáo cộng đồng nếu có là thông tin chưa xác minh; không thể suy ra ngập đường từ lượng mưa."
)
_WEATHER_WORDS = re.compile(rf"\b(?:thoi tiet|tinh hinh|mua|ngap|trieu cuong|{_SKY_QUESTION})\b")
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


def _weather_focus(query: Optional[str]) -> str:
    """Choose which verified facts to show without another model request."""
    words = normalize_for_security(query or "")
    asks_flood = bool(re.search(r"\b(?:ngap|trieu cuong)\b", words))
    asks_weather = bool(re.search(r"\b(?:thoi tiet|troi|nhiet do|do am|suc gio)\b", words))
    asks_weather = asks_weather or "gió" in (query or "").casefold()
    if asks_flood and asks_weather:
        return "both"
    if asks_flood:
        return "flood"
    if asks_weather:
        return "weather"
    return "rain"


def _sky_description(code: Optional[int]) -> Optional[str]:
    """Map documented WMO codes to conservative Vietnamese conditions."""
    if code is None:
        return None
    return {
        0: "trời quang", 1: "ít mây", 2: "có mây", 3: "nhiều mây",
        45: "có sương mù", 48: "có sương mù",
    }.get(code)


def _condition_details(weather: Optional[WeatherSnapshot]) -> str:
    """Show only condition fields that passed source-unit and range checks."""
    if weather is None:
        return ""
    parts = []
    sky = _sky_description(weather.weather_code)
    if sky:
        parts.append(sky)
    if weather.temperature_c is not None:
        parts.append(f"nhiệt độ {weather.temperature_c:.1f}°C")
    if weather.feels_like_c is not None:
        parts.append(f"cảm giác {weather.feels_like_c:.1f}°C")
    if weather.humidity_percent is not None:
        parts.append(f"độ ẩm {weather.humidity_percent:.0f}%")
    if weather.wind_kmh is not None:
        parts.append(f"gió {weather.wind_kmh:.1f} km/giờ")
    return ", ".join(parts)


def _source_failure_reason(error: Exception) -> str:
    """Return a fixed user-safe reason without exposing provider exceptions."""
    if isinstance(error, requests.Timeout):
        return "nguồn thời tiết hết thời gian chờ"
    if isinstance(error, requests.RequestException):
        return "không kết nối được nguồn thời tiết"
    if isinstance(error, ValueError) and str(error) == "Weather data is stale":
        return "dữ liệu quá cũ"
    if isinstance(error, ValueError):
        return "dữ liệu không hợp lệ"
    return "nguồn thời tiết tạm thời không khả dụng"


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
                "\nLưu ý: Chế độ dự phòng; tình trạng ngập đường chưa được xác minh.",
                "AREA_STATUS • Offline",
            )
        return (
            f"Chế độ offline: chưa có dữ liệu mưa hiện tại tại {reference.point} ({reference.area}). "
            + "\nLưu ý: " + flood_note,
            "AREA_STATUS • Offline • Mẫu cố định",
        )
    try:
        service = rain_service or OpenMeteoRainService()
        weather: Optional[WeatherSnapshot] = None
        if hasattr(service, "fetch_weather"):
            weather = service.fetch_weather(reference.latitude, reference.longitude)
            snapshot = weather.rain
        else:
            snapshot = service.fetch(reference.latitude, reference.longitude)
    except Exception as error:
        reason = _source_failure_reason(error)
        if compact:
            return (
                f"Chưa lấy được dữ liệu mưa hiện tại tại {reference.point} ({reference.area}): {reason}. "
                "\nLưu ý: Tình trạng ngập đường chưa được xác minh.",
                "AREA_STATUS • Nguồn mưa lỗi",
            )
        return (
            f"Không lấy được ước tính mưa hiện tại tại {reference.point} ({reference.area}): {reason}. "
            "\nChưa có dữ liệu thời tiết hiện tại để trả lời câu hỏi này."
            "\nLưu ý: " + flood_note,
            "AREA_STATUS • Nguồn mưa lỗi • Mẫu cố định",
        )
    when = snapshot.valid_at.strftime("%d/%m/%Y %H:%M")
    fetched = snapshot.fetched_at.strftime("%d/%m/%Y %H:%M")
    intro = ""
    badge = "AREA_STATUS • Open-Meteo • Mẫu cố định"
    if (user_query and not compact and model_choice != "offline"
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
        state_desc = "không ghi nhận mưa theo ước tính"
    elif rain_lvl == "light":
        state_desc = "mưa nhỏ"
    elif rain_lvl == "medium":
        state_desc = "mưa vừa"
    else:
        state_desc = "mưa lớn"
    if compact:
        focus = _weather_focus(user_query)
        lines = [f"{reference.area}: {state_desc} tại {reference.point}."]
        if focus in ("weather", "both"):
            conditions = _condition_details(weather)
            if conditions:
                lines.append(f"Điều kiện: {conditions}.")
        lines.append(
            f"Lượng mưa: {snapshot.mm_per_hour:.1f} mm/giờ lúc {when} (giờ Việt Nam)."
        )
        if focus in ("flood", "both"):
            lines.append(f"Lưu ý: Ước tính mưa tại một điểm, không đại diện toàn {reference.area}. {flood_note}")
        else:
            lines.append(
                f"Lưu ý: Đây là ước tính tại một điểm, không đại diện toàn {reference.area}; "
                "chưa xác nhận ngập mặt đường."
            )
        lines.append("Nguồn: Open-Meteo.")
        return (
            "\n".join(lines),
            "AREA_STATUS • Open-Meteo",
        )
    conditions = _condition_details(weather) if _weather_focus(user_query) in ("weather", "both") else ""
    lines = [f"{reference.area}: {state_desc} tại {reference.point}."]
    if intro:
        lines.append(intro.strip())
    if conditions:
        lines.append(f"Điều kiện hiện tại: {conditions}.")
    lines.extend((
        f"Lượng mưa: {snapshot.mm_per_hour:.1f} mm/giờ gần {reference.point} "
        f"lúc {when}; truy xuất {fetched} (giờ Việt Nam).",
        f"Lưu ý: Đây là ước tính tại một điểm, không đại diện toàn {reference.area}. {flood_note}",
        f"Nguồn: {snapshot.source_url}.",
    ))
    return (
        "\n".join(lines),
        badge,
    )
