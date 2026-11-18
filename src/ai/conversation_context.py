"""Understand a chat turn while keeping only the route facts needed for follow-ups."""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, replace
from enum import Enum
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

from src.ai.area_status import is_area_status_question
from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.guardrails import detect_prompt_injection, normalize_for_security
from src.ai.intent_extractor import GeminiIntentExtractor
from src.ai.llm_provider import execute_llm_request
from src.ai.place_resolution import PlaceResolution, _distance, resolve_place
from src.deterministic.rain_mapping import explicit_rain_level
from src.schemas.pipeline_schemas import ExtractedIntent, FloodReportStatus, RainLevel, VehicleType


class ChatKind(str, Enum):
    """Supported user goals, separate from deterministic routing branches."""

    ROUTE = "route"
    WEATHER = "weather"
    REPORT = "report"
    SOCIAL = "social"
    HELP = "help"
    UNSUPPORTED = "unsupported"


class SemanticTurn(BaseModel):
    """One model interpretation with verbatim evidence from the latest message."""

    model_config = ConfigDict(extra="forbid")

    kind: ChatKind
    operation: str = Field(pattern="^(new|update|continue)$")
    origin: Optional[str] = None
    destination: Optional[str] = None
    vehicle_type: Optional[VehicleType] = None
    rain_level: Optional[RainLevel] = None
    area: Optional[str] = None
    weather_area: Optional[str] = None
    report_location: Optional[str] = None
    report_flood_status: Optional[FloodReportStatus] = None
    report_depth_cm: Optional[float] = Field(default=None, ge=0, le=200)
    reply: Optional[str] = Field(default=None, max_length=180)
    confidence: float = Field(default=0.0, ge=0, le=1)
    evidence: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class ChatContext:
    """Route and area facts held in a single browser session."""

    origin: Optional[str] = None
    destination: Optional[str] = None
    vehicle_type: Optional[VehicleType] = None
    rain_level: Optional[RainLevel] = None
    area: Optional[str] = None
    pending: bool = False


@dataclass(frozen=True)
class ChatTurnResult:
    """Validated chat goal and the state to retain after this turn."""

    kind: ChatKind
    context: ChatContext
    intent: Optional[ExtractedIntent] = None
    area: Optional[str] = None
    clarification: Optional[str] = None
    reply: Optional[str] = None
    source: str = "rule_based_fallback"
    explicit_rain: Optional[RainLevel] = None
    secondary_weather_area: Optional[str] = None
    corrections: tuple[tuple[str, str], ...] = ()


SYSTEM_PROMPT = """Bạn hiểu tin nhắn giao thông/ngập tại Quận 7, Quận 8, Nhà Bè.
Trả duy nhất JSON: kind(route|weather|report|social|help|unsupported),
operation(new|update|continue), origin, destination, vehicle_type(scooter|motorbike|car),
rain_level(none|light|medium|heavy), area, report_location,
report_flood_status(dry|shallow|deep), report_depth_cm, reply, confidence, evidence.
Các trường không có thông tin phải là null. evidence là object ánh xạ tên trường sang
đúng đoạn chữ trong TIN NHẮN MỚI làm căn cứ. Không chép địa điểm từ ví dụ hoặc tự bịa.
Nếu tin nhắn sửa một phần tuyến cũ thì operation=update; yêu cầu tuyến khác là new;
câu bổ sung cho chỗ đang thiếu là continue. 'Ở đó' chỉ dùng tuyến cũ khi rõ một nơi.
Xe máy không rõ xe số/tay ga thì để null. Trời âm u không có nghĩa là đang mưa.
Hỏi cách báo ngập là help, không phải report. Hỏi đường dù có chữ ngập là route.
Nếu vừa hỏi đường vừa hỏi mưa ở một khu vực: kind=route, weather_area=khu vực đó;
evidence.weather_area phải chép đúng chữ người dùng. Mô tả mưa trong câu tìm đường
không tự biến thành câu hỏi thời tiết riêng.
Hiểu lỗi gõ và không dấu nhưng giữ evidence nguyên văn: "Cau Ken Te" có thể là
"Cầu Kênh Tẻ" khi rõ ràng; "RMTI" có thể là "RMIT". Không tự chọn tên mơ hồ.
"Không mưa to" không phải mưa lớn. "Ý mình là RMIT" sửa nơi vừa nhắc;
"đổi sang Vision" chỉ đổi xe; câu "né đường dễ chết máy" là hỏi tuyến.
reply chỉ dùng cho xã giao, tối đa một câu ngắn, không đưa số liệu thực tế.
Không tính đường, điểm rủi ro hoặc tự nhận đã lưu báo cáo."""

_PLACE_REFERENCES = {"do", "day", "cho do", "noi do", "o do", "cho nay", "noi nay"}
_AREA_MAP = {"quan 7": "quan 7", "q7": "quan 7", "q 7": "quan 7",
             "quan 8": "quan 8", "q8": "quan 8", "q 8": "quan 8",
             "nha be": "nha be"}


def _area_in_text(text: str) -> Optional[str]:
    """Find one area, tolerating a single missing letter in 'quận'."""
    norm = normalize_for_security(text)
    matches = {area for alias, area in _AREA_MAP.items()
               if re.search(rf"\b{re.escape(alias)}\b", norm)}
    for number in re.findall(r"\bqun\s*([78])\b", norm):
        matches.add(f"quan {number}")
    return next(iter(matches)) if len(matches) == 1 else None


def _evidence(raw_query: str, parsed: SemanticTurn, name: str) -> Optional[str]:
    """Return a literal span only when it occurs in the current user message."""
    span = parsed.evidence.get(name, "").strip(" ,.;:!?\n\t")
    normalized_span = normalize_for_security(span)
    normalized_query = normalize_for_security(raw_query)
    if not normalized_span or f" {normalized_span} " not in f" {normalized_query} ":
        return None
    return span


def _place(raw_query: str, parsed: SemanticTurn, name: str, context: ChatContext) -> PlaceResolution:
    """Use a quoted place, or resolve a pronoun only with one clear antecedent."""
    if not getattr(parsed, name):
        return PlaceResolution()
    span = _evidence(raw_query, parsed, name)
    if not span:
        return PlaceResolution()
    if normalize_for_security(span) in _PLACE_REFERENCES:
        choices = {place for place in (context.origin, context.destination) if place}
        return PlaceResolution(value=next(iter(choices))) if len(choices) == 1 else PlaceResolution(ambiguous=True)
    return resolve_place(_trim_place_phrase(span), str(getattr(parsed, name)))


def _area(raw_query: str, parsed: SemanticTurn, context: ChatContext) -> Optional[str]:
    """Map only the three areas supported by the existing weather service."""
    span = _evidence(raw_query, parsed, "area")
    if span:
        source = normalize_for_security(span)
        claimed = _AREA_MAP.get(normalize_for_security(parsed.area or ""))
        if source in _AREA_MAP:
            return _AREA_MAP[source] if claimed == _AREA_MAP[source] else None
        by_area = {area: min(_distance(source, alias) for alias, value in _AREA_MAP.items()
                             if value == area) for area in set(_AREA_MAP.values())}
        best = min(by_area.values())
        if best <= 1 and list(by_area.values()).count(best) == 1:
            area = next(area for area, distance in by_area.items() if distance == best)
            return area if claimed == area else None
    return context.area if parsed.operation == "continue" else None


def _secondary_weather_area(raw_query: str) -> Optional[str]:
    """Recognize a separate weather question with one stated supported area."""
    text = normalize_for_security(raw_query)
    if not re.search(
        r"\b(?:co mua\s+(?:khong|ko|k)|mua\s+(?:khong|ko|k)|thoi tiet|gio.*co mua|hien.*co mua)\b",
        text,
    ):
        return None
    return _area_in_text(text)


def _is_status_question(raw_query: str) -> bool:
    """Keep a question about rain or flooding separate from an observation."""
    text = normalize_for_security(raw_query)
    return bool(
        is_area_status_question(raw_query)
        and ("?" in raw_query or re.search(
            r"\b(?:khong|ko|k|hay chi|sao|the nao|vay)\b", text
        ))
        and not re.match(r"^(?:bao ngap|bao cao|canh bao ngap)\b", text)
    )


def _trim_place_phrase(slot: str) -> str:
    """Strip direction markers and trailing question words, keeping the name."""
    clean = re.sub(r"^(?:(?:đi|di)\s+)?(?:từ|tu)\s+", "", slot.strip(), flags=re.I)
    clean = re.split(
        r"\s+(?:bằng\s+xe|bang\s+xe|bằng\s+ô\s+tô|bang\s+o\s+to|"
        r"đi\s+sao|di\s+sao|đi\s+thế\s+nào|di\s+the\s+nao|"
        r"đi\s+đường\s+nào|di\s+duong\s+nao|đường\s+nào|duong\s+nao|"
        r"nhưng|nhung|thôi|thoi|mưa|mua|trời|troi|giờ|gio|"
        r"có\s+mưa|co\s+mua)\b",
        clean, maxsplit=1, flags=re.I,
    )[0].strip(" ,;:.?!")
    return clean


def _fallback_place(slot: Optional[str]) -> PlaceResolution:
    """Resolve an offline-extracted place after trimming chat wording."""
    if not slot:
        return PlaceResolution()
    clean = _trim_place_phrase(slot)
    if normalize_for_security(clean) in {"muon", "di", "duong", "sao"}:
        return PlaceResolution()
    return resolve_place(clean, clean) if clean else PlaceResolution()


def _known_origin_before_destination(raw_query: str) -> Optional[str]:
    """Recover one explicit known origin before a direction word."""
    text = normalize_for_security(raw_query)
    prefix = re.split(r"\b(?:qua|den|toi|sang)\b", text, maxsplit=1)[0]
    matches = [name for name in StaticFallbackExtractor.KNOWN_LOCATIONS
               if f" {normalize_for_security(name)} " in f" {prefix} "]
    return max(matches, key=len) if matches else None


def _result_from_model(raw_query: str, parsed: SemanticTurn, context: ChatContext) -> ChatTurnResult:
    """Validate model slots against user text before applying conversation state."""
    normalized_query = normalize_for_security(raw_query)
    if parsed.kind != ChatKind.WEATHER and _is_status_question(raw_query):
        return _fallback_turn(raw_query, context)
    if parsed.kind in (ChatKind.WEATHER, ChatKind.REPORT):
        route_hint = StaticFallbackExtractor.extract(raw_query)
        if route_hint.origin and route_hint.destination:
            return _fallback_turn(raw_query, context)
    if parsed.kind == ChatKind.REPORT and re.search(
        r"\b(?:co ngap|ngap|co mua)\s+(?:khong|ko|k|hong|hok)\b",
        normalized_query,
    ) and not re.match(r"^(?:bao ngap|bao cao|canh bao ngap)\b", normalized_query):
        return _fallback_turn(raw_query, context)
    if parsed.kind == ChatKind.REPORT and context.pending and not re.search(
        r"\b(?:bao ngap|bao cao|ngap|nuoc dang|nuoc len|kho rao)\b",
        normalized_query,
    ):
        return _fallback_turn(raw_query, context)
    if parsed.kind in (ChatKind.SOCIAL, ChatKind.HELP, ChatKind.UNSUPPORTED):
        reply = parsed.reply if parsed.reply and not re.search(r"\d|https?://", parsed.reply) else None
        return ChatTurnResult(parsed.kind, context, reply=reply, source="llm")
    if parsed.kind == ChatKind.WEATHER:
        area = _area(raw_query, parsed, context)
        return ChatTurnResult(ChatKind.WEATHER, replace(context, area=area or context.area),
                              area=area, source="llm")

    if parsed.kind == ChatKind.REPORT:
        loc = _place(raw_query, parsed, "report_location", context).value
        status = parsed.report_flood_status if _evidence(raw_query, parsed, "report_flood_status") else None
        depth_span = _evidence(raw_query, parsed, "report_depth_cm")
        depth = parsed.report_depth_cm if depth_span and re.search(r"\d", depth_span) else None
        if not loc or (status is None and depth is None):
            return ChatTurnResult(ChatKind.REPORT, context,
                                  clarification="Bạn cho mình vị trí và tình trạng ngập quan sát được nhé.",
                                  source="llm")
        intent = ExtractedIntent(is_community_report=True, report_location=loc,
                                 report_flood_status=status, report_depth_cm=depth,
                                 report_depth_source="user_numeric" if depth is not None else "representative",
                                 extraction_source="llm")
        return ChatTurnResult(ChatKind.REPORT, context, intent=intent, source="llm")

    origin_match = _place(raw_query, parsed, "origin", context)
    destination_match = _place(raw_query, parsed, "destination", context)
    origin, destination = origin_match.value, destination_match.value
    if (parsed.origin and origin is None) or (parsed.destination and destination is None):
        return ChatTurnResult(
            ChatKind.ROUTE, context,
            clarification="Bạn muốn nói đến địa điểm nào? Hãy ghi rõ tên điểm đi hoặc điểm đến nhé.",
            source="llm",
        )
    vehicle_span = _evidence(raw_query, parsed, "vehicle_type")
    vehicle = parsed.vehicle_type if vehicle_span else None
    if vehicle_span:
        named = normalize_for_security(vehicle_span)
        if re.search(r"\b(?:wave|sirius|winner|exciter|future|xe so)\b", named):
            vehicle = VehicleType.MOTORBIKE
        elif re.search(r"\b(?:vision|lead|air blade|airblade|vespa|tay ga|xe ga)\b", named):
            vehicle = VehicleType.SCOOTER
        elif re.search(r"\b(?:o to|xe hoi|bon banh|4 cho|7 cho)\b", named):
            vehicle = VehicleType.CAR
    rain = parsed.rain_level if _evidence(raw_query, parsed, "rain_level") else None
    stated_rain = explicit_rain_level(raw_query)
    if stated_rain is not None:
        rain = stated_rain
    weather_area = _secondary_weather_area(raw_query)
    if parsed.weather_area and not _evidence(raw_query, parsed, "weather_area"):
        weather_area = None
    if weather_area:
        rain_question = re.search(
            r"\bco mua(?:\s+\w+){0,2}\s+(?:khong|ko|k)\b", normalized_query
        )
        if rain_question:
            rain = explicit_rain_level(normalized_query[:rain_question.start()])
    corrections = tuple(item for item in (origin_match.correction, destination_match.correction) if item)
    # Explicitly named endpoints in one turn always begin a new request.
    new_request = parsed.operation == "new" or bool(origin and destination)
    base = ChatContext() if new_request else context
    merged = ChatContext(
        origin=origin or base.origin,
        destination=destination or base.destination,
        vehicle_type=vehicle or base.vehicle_type,
        rain_level=rain or base.rain_level,
        area=base.area,
        pending=True,
    )
    if not merged.origin or not merged.destination:
        missing = "điểm đi" if not merged.origin else "điểm đến"
        return ChatTurnResult(ChatKind.ROUTE, merged,
                              clarification=f"Bạn cho mình biết {missing} nhé.", source="llm",
                              corrections=corrections)
    intent = ExtractedIntent(origin=merged.origin, destination=merged.destination,
                             vehicle_type=merged.vehicle_type or VehicleType.SCOOTER,
                             rain_level=merged.rain_level or RainLevel.MEDIUM,
                             extraction_source="llm")
    return ChatTurnResult(ChatKind.ROUTE, replace(merged, pending=False), intent=intent,
                          source="llm", explicit_rain=merged.rain_level,
                          secondary_weather_area=weather_area, corrections=corrections)


def _fallback_turn(raw_query: str, context: ChatContext) -> ChatTurnResult:
    """Keep a limited, clearly labeled offline path when a model is unavailable."""
    text = normalize_for_security(raw_query)
    asks_how_to_report = (
        bool(re.search(r"\b(?:muon|can|cach)\s+bao\b", text))
        and bool(re.search(r"\b(?:cung cap|lam sao|the nao|gi)\b", text))
    )
    if asks_how_to_report and not re.search(r"\b\d+\s*(?:cm|m|tac)\b", text):
        return ChatTurnResult(ChatKind.HELP, context)
    if re.search(r"\b(?:giup duoc gi|lam duoc gi|ho tro gi)\b", text):
        return ChatTurnResult(ChatKind.HELP, context)
    correction = re.search(
        r"(?:ý\s+mình\s+là|y\s+minh\s+la)\s+(.+?)\s*,?\s*"
        r"(?:không\s+phải|khong\s+phai)\s+([^,.?!]+)", raw_query, re.I,
    )
    if correction and context.origin and context.destination:
        new_place = _fallback_place(correction.group(1))
        old = normalize_for_security(correction.group(2))
        field = ("origin" if normalize_for_security(context.origin) == old else
                 "destination" if normalize_for_security(context.destination) == old else None)
        if field and new_place.value and not new_place.ambiguous:
            updated = (replace(context, origin=new_place.value, pending=False)
                       if field == "origin" else
                       replace(context, destination=new_place.value, pending=False))
            intent = ExtractedIntent(
                origin=updated.origin, destination=updated.destination,
                vehicle_type=updated.vehicle_type or VehicleType.SCOOTER,
                rain_level=updated.rain_level or RainLevel.MEDIUM,
                extraction_source="rule_based_fallback",
            )
            return ChatTurnResult(ChatKind.ROUTE, updated, intent=intent,
                                  corrections=(new_place.correction,) if new_place.correction else ())
    intent = StaticFallbackExtractor.extract(raw_query)
    explicit_rain = explicit_rain_level(raw_query)
    if re.search(r"\bkhong mua (?:to|lon)\b", text):
        explicit_rain = RainLevel.MEDIUM
    if explicit_rain is not None:
        intent = intent.model_copy(update={"rain_level": explicit_rain})
    if re.search(r"\b(?:bon banh|xe bon banh)\b", text):
        intent = intent.model_copy(update={"vehicle_type": VehicleType.CAR})
    if context.origin and context.destination and re.search(
        r"\b(?:doi sang|chuyen sang|thay bang)\s+(?:xe\s+)?", text
    ):
        updated = ChatContext(
            origin=context.origin, destination=context.destination,
            vehicle_type=intent.vehicle_type, rain_level=context.rain_level,
            area=context.area, pending=False,
        )
        combined = ExtractedIntent(
            origin=updated.origin, destination=updated.destination,
            vehicle_type=updated.vehicle_type or VehicleType.SCOOTER,
            rain_level=updated.rain_level or RainLevel.MEDIUM,
            extraction_source="rule_based_fallback",
        )
        return ChatTurnResult(ChatKind.ROUTE, updated, intent=combined)
    route_like = bool(intent.destination or (intent.origin and re.search(r"\btu\b", text)))
    if is_area_status_question(raw_query) and not route_like and (
        not intent.is_community_report or _is_status_question(raw_query)
    ):
        area = _area_in_text(text)
        return ChatTurnResult(ChatKind.WEATHER, replace(context, area=area or context.area),
                              area=area or context.area)
    if text in {"xin chao", "chao", "hello", "hi", "cam on", "cam on ban", "thanks", "ok"}:
        return ChatTurnResult(ChatKind.SOCIAL, context)
    if not intent.is_valid_traffic_query:
        return ChatTurnResult(ChatKind.UNSUPPORTED, context)
    if intent.is_community_report:
        if not intent.report_location or not intent.report_flood_status:
            return ChatTurnResult(ChatKind.REPORT, context,
                                  clarification="Bạn cho mình vị trí và tình trạng ngập quan sát được nhé.")
        return ChatTurnResult(ChatKind.REPORT, context, intent=intent)
    origin_match = _fallback_place(intent.origin)
    destination_match = _fallback_place(intent.destination)
    if origin_match.ambiguous or destination_match.ambiguous:
        return ChatTurnResult(ChatKind.ROUTE, context,
                              clarification="Bạn muốn nói đến địa điểm nào? Hãy ghi rõ tên nhé.")
    origin, destination = origin_match.value, destination_match.value
    if origin is None and destination:
        origin = _known_origin_before_destination(raw_query)
    intent = intent.model_copy(update={"origin": origin, "destination": destination})
    # The existing extractor handles a one-sided follow-up without another model call.
    pending = None
    if context.pending:
        pending = ExtractedIntent(origin=context.origin, destination=context.destination,
                                  vehicle_type=context.vehicle_type or VehicleType.SCOOTER,
                                  rain_level=context.rain_level or RainLevel.MEDIUM,
                                  extraction_source="rule_based_fallback")
        intent = GeminiIntentExtractor(api_key=None).extract_with_pending_route(
            raw_query, pending, force_fallback=True)
        origin_match = _fallback_place(intent.origin)
        destination_match = _fallback_place(intent.destination)
        if origin_match.ambiguous or destination_match.ambiguous:
            return ChatTurnResult(ChatKind.ROUTE, context,
                                  clarification="Bạn muốn nói đến địa điểm nào? Hãy ghi rõ tên nhé.")
        intent = intent.model_copy(update={"origin": origin_match.value,
                                           "destination": destination_match.value})
    merged = ChatContext(origin=intent.origin, destination=intent.destination,
                         vehicle_type=intent.vehicle_type, rain_level=intent.rain_level,
                         area=context.area, pending=not bool(intent.origin and intent.destination))
    if not intent.origin or not intent.destination:
        missing = "điểm đi" if not intent.origin else "điểm đến"
        return ChatTurnResult(ChatKind.ROUTE, merged,
                              clarification=f"Bạn cho mình biết {missing} nhé.")
    return ChatTurnResult(ChatKind.ROUTE, merged, intent=intent,
                          explicit_rain=None,
                          secondary_weather_area=_secondary_weather_area(raw_query),
                          corrections=tuple(item for item in
                                            (origin_match.correction, destination_match.correction) if item))


def understand_chat_turn(
    raw_query: str,
    context: ChatContext,
    *,
    force_fallback: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
) -> ChatTurnResult:
    """Interpret one user message, escalating only uncertain model results."""
    if detect_prompt_injection(raw_query):
        return ChatTurnResult(ChatKind.UNSUPPORTED, context)
    load_dotenv()
    if force_fallback or model_choice == "offline" or not (
        groq_api_key or os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY")
    ):
        return _fallback_turn(raw_query, context)
    choices = (["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
               if model_choice == "auto" and (groq_api_key or os.getenv("GROQ_API_KEY"))
               else [model_choice])
    prompt = (
        f"Ngữ cảnh đã xác nhận: origin={context.origin!r}, destination={context.destination!r}, "
        f"vehicle={context.vehicle_type.value if context.vehicle_type else None!r}, "
        f"rain={context.rain_level.value if context.rain_level else None!r}, "
        f"area={context.area!r}, pending={context.pending}.\n"
        f"TIN NHẮN MỚI: {raw_query}"
    )
    deadline = time.perf_counter() + 10.0
    for index, choice in enumerate(choices):
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        call_budget = remaining / 2 if index == 0 and len(choices) > 1 else remaining
        response = execute_llm_request(prompt=prompt, system_prompt=SYSTEM_PROMPT,
                                       json_mode=True, model_choice=choice,
                                       groq_api_key=groq_api_key, timeout=call_budget,
                                       max_attempts=1 if len(choices) > 1 else 2)
        if getattr(response, "error", None) == "rate_limited":
            if os.getenv("GEMINI_API_KEY") and index == 0:
                choices[1] = "gemini-3.5-flash-lite"
            else:
                break
        if response.is_fallback or not isinstance(response.json_data, dict):
            continue
        try:
            parsed = SemanticTurn.model_validate(response.json_data)
            if parsed.confidence < 0.65:
                continue
            result = _result_from_model(raw_query, parsed, context)
            # A named place without a quoted span is an unusable interpretation.
            if parsed.kind == ChatKind.ROUTE and (
                (parsed.origin and not _evidence(raw_query, parsed, "origin"))
                or (parsed.destination and not _evidence(raw_query, parsed, "destination"))
            ):
                continue
            return result
        except Exception:
            continue
    return _fallback_turn(raw_query, context)
