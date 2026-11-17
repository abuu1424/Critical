"""Understand a chat turn while keeping only the route facts needed for follow-ups."""

from __future__ import annotations

import os
import re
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
reply chỉ dùng cho xã giao, tối đa một câu ngắn, không đưa số liệu thực tế.
Không tính đường, điểm rủi ro hoặc tự nhận đã lưu báo cáo."""

_PLACE_REFERENCES = {"do", "day", "cho do", "noi do", "o do", "cho nay", "noi nay"}
_AREA_MAP = {"quan 7": "quan 7", "q7": "quan 7", "q 7": "quan 7",
             "quan 8": "quan 8", "q8": "quan 8", "q 8": "quan 8",
             "nha be": "nha be"}


def _evidence(raw_query: str, parsed: SemanticTurn, name: str) -> Optional[str]:
    """Return a literal span only when it occurs in the current user message."""
    span = parsed.evidence.get(name, "").strip(" ,.;:!?\n\t")
    normalized_span = normalize_for_security(span)
    normalized_query = normalize_for_security(raw_query)
    if not normalized_span or f" {normalized_span} " not in f" {normalized_query} ":
        return None
    return span


def _place(raw_query: str, parsed: SemanticTurn, name: str, context: ChatContext) -> Optional[str]:
    """Use a quoted place, or resolve a pronoun only with one clear antecedent."""
    if not getattr(parsed, name):
        return None
    span = _evidence(raw_query, parsed, name)
    if not span:
        return None
    if normalize_for_security(span) in _PLACE_REFERENCES:
        choices = {place for place in (context.origin, context.destination) if place}
        return next(iter(choices)) if len(choices) == 1 else None
    return span


def _area(raw_query: str, parsed: SemanticTurn, context: ChatContext) -> Optional[str]:
    """Map only the three areas supported by the existing weather service."""
    span = _evidence(raw_query, parsed, "area")
    if span:
        return _AREA_MAP.get(normalize_for_security(span))
    return context.area if parsed.operation == "continue" else None


def _result_from_model(raw_query: str, parsed: SemanticTurn, context: ChatContext) -> ChatTurnResult:
    """Validate model slots against user text before applying conversation state."""
    normalized_query = normalize_for_security(raw_query)
    if parsed.kind in (ChatKind.WEATHER, ChatKind.REPORT):
        route_hint = StaticFallbackExtractor.extract(raw_query)
        if route_hint.origin and route_hint.destination:
            return _fallback_turn(raw_query, context)
    if parsed.kind == ChatKind.REPORT and re.search(
        r"\b(?:co ngap khong|ngap khong|co mua khong)\b", normalized_query
    ):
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
        loc = _place(raw_query, parsed, "report_location", context)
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

    origin = _place(raw_query, parsed, "origin", context)
    destination = _place(raw_query, parsed, "destination", context)
    if (parsed.origin and origin is None) or (parsed.destination and destination is None):
        return ChatTurnResult(
            ChatKind.ROUTE, context,
            clarification="Bạn muốn nói đến địa điểm nào? Hãy ghi rõ tên điểm đi hoặc điểm đến nhé.",
            source="llm",
        )
    vehicle = parsed.vehicle_type if _evidence(raw_query, parsed, "vehicle_type") else None
    rain = parsed.rain_level if _evidence(raw_query, parsed, "rain_level") else None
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
                              clarification=f"Bạn cho mình biết {missing} nhé.", source="llm")
    intent = ExtractedIntent(origin=merged.origin, destination=merged.destination,
                             vehicle_type=merged.vehicle_type or VehicleType.SCOOTER,
                             rain_level=merged.rain_level or RainLevel.MEDIUM,
                             extraction_source="llm")
    return ChatTurnResult(ChatKind.ROUTE, replace(merged, pending=False), intent=intent,
                          source="llm", explicit_rain=merged.rain_level)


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
    intent = StaticFallbackExtractor.extract(raw_query)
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
            vehicle_type=updated.vehicle_type,
            rain_level=updated.rain_level or RainLevel.MEDIUM,
            extraction_source="rule_based_fallback",
        )
        return ChatTurnResult(ChatKind.ROUTE, updated, intent=combined)
    route_like = bool(intent.destination or (intent.origin and re.search(r"\btu\b", text)))
    if is_area_status_question(raw_query) and not route_like and not intent.is_community_report:
        area = next((value for alias, value in _AREA_MAP.items() if re.search(rf"\b{alias}\b", text)), None)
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
    # The existing extractor handles a one-sided follow-up without another model call.
    pending = None
    if context.pending:
        pending = ExtractedIntent(origin=context.origin, destination=context.destination,
                                  vehicle_type=context.vehicle_type or VehicleType.SCOOTER,
                                  rain_level=context.rain_level or RainLevel.MEDIUM,
                                  extraction_source="rule_based_fallback")
        intent = GeminiIntentExtractor(api_key=None).extract_with_pending_route(
            raw_query, pending, force_fallback=True)
    merged = ChatContext(origin=intent.origin, destination=intent.destination,
                         vehicle_type=intent.vehicle_type, rain_level=intent.rain_level,
                         area=context.area, pending=not bool(intent.origin and intent.destination))
    if not intent.origin or not intent.destination:
        missing = "điểm đi" if not intent.origin else "điểm đến"
        return ChatTurnResult(ChatKind.ROUTE, merged,
                              clarification=f"Bạn cho mình biết {missing} nhé.")
    return ChatTurnResult(ChatKind.ROUTE, merged, intent=intent,
                          explicit_rain=None)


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
    for choice in choices:
        response = execute_llm_request(prompt=prompt, system_prompt=SYSTEM_PROMPT,
                                       json_mode=True, model_choice=choice,
                                       groq_api_key=groq_api_key, timeout=8.0)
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
