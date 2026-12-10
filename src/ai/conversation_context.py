"""Understand a chat turn while keeping only the route facts needed for follow-ups."""

from __future__ import annotations

import os
import re
import time
import logging
from dataclasses import dataclass, replace
from enum import Enum
from typing import Literal, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.ai.area_status import AREA_REFERENCES, is_area_status_question
from src.ai.fallback_rules import StaticFallbackExtractor, strip_route_vehicle_suffix
from src.ai.guardrails import is_blocked_user_input, normalize_for_security
from src.ai.intent_extractor import GeminiIntentExtractor
from src.ai.llm_provider import execute_llm_request
from src.ai.place_resolution import PlaceResolution, _distance, resolve_place
from src.deterministic.rain_mapping import explicit_rain_level
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    FloodReportStatus,
    MAX_USER_QUERY_CHARS,
    RainLevel,
    VehicleType,
)

logger = logging.getLogger(__name__)


class ChatKind(str, Enum):
    """Supported user goals, separate from deterministic routing branches."""

    ROUTE = "route"
    WEATHER = "weather"
    REPORT = "report"
    SOCIAL = "social"
    HELP = "help"
    UNSUPPORTED = "unsupported"


class PendingTask(str, Enum):
    """The single unfinished user task in a chat session."""

    NONE = "none"
    ROUTE = "route"
    WEATHER = "weather"
    REPORT = "report"
    FLOOD_CHOICE = "flood_choice"
    FLOOD_LOOKUP = "flood_lookup"
    ROUTE_STATUS = "route_status"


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

    @model_validator(mode="before")
    @classmethod
    def _sanitize_nullable_llm_fields(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        cleaned = dict(data)
        if cleaned.get("confidence") is None:
            cleaned["confidence"] = 0.0
        ev = cleaned.get("evidence")
        if ev is None or not isinstance(ev, dict):
            cleaned["evidence"] = {}
        else:
            cleaned["evidence"] = {
                str(k): str(v)
                for k, v in ev.items()
                if isinstance(k, str) and isinstance(v, str) and v.strip()
            }
        kind_val = cleaned.get("kind")
        kind_str = getattr(kind_val, "value", kind_val)
        if kind_str not in ("social", "help", "unsupported"):
            cleaned["reply"] = None
        elif isinstance(cleaned.get("reply"), str) and len(cleaned["reply"]) > 180:
            cleaned["reply"] = cleaned["reply"][:180].rstrip()
        return cleaned


@dataclass(frozen=True)
class ChatContext:
    """Route, user-stated rain, area and unfinished task held in one session."""

    origin: Optional[str] = None
    destination: Optional[str] = None
    vehicle_type: Optional[VehicleType] = None
    rain_level: Optional[RainLevel] = None
    area: Optional[str] = None
    pending_task: PendingTask = PendingTask.NONE
    report_location: Optional[str] = None
    report_status: Optional[FloodReportStatus] = None
    report_depth_cm: Optional[float] = None
    flood_subject: Optional[str] = None
    status_focus: Optional[Literal["weather", "flood", "both"]] = None
    status_weather_query: Optional[str] = None

    @property
    def pending(self) -> bool:
        """Retain the route-state read contract while using one task field."""
        return self.pending_task is PendingTask.ROUTE

    @property
    def pending_report(self) -> bool:
        """Whether the next reply should complete a flood report."""
        return self.pending_task is PendingTask.REPORT

    @property
    def pending_weather(self) -> bool:
        """Whether the next reply should identify a weather area."""
        return self.pending_task is PendingTask.WEATHER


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
    reason_code: Optional[str] = None
    provider: Optional[str] = None
    follow_up_questions: tuple[str, ...] = ()
    queried_flood_road: Optional[str] = None
    queried_weather_place: Optional[str] = None
    weather_status_query: Optional[str] = None


class SemanticConflict(ValueError):
    """A model interpretation conflicts with user evidence or current task."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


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
"Muốn báo ngập ở đâu?" và "cần cung cấp gì để báo ngập?" là help;
"Tôi muốn báo ngập" là report đang thiếu vị trí.
"Q7 ngập ko?", "RMIT có ngập tới gối không?" và "hôm nay Quận 8 có ngập không?"
là hỏi tình trạng (kind=weather), không phải báo ngập hay tìm đường. Chỉ khi
người dùng yêu cầu đi từ nơi này đến nơi khác mới là route.
"Cầu Kênh Tẻ đang ngập sâu hay ngập nhẹ" vẫn là câu hỏi dù thiếu dấu hỏi.
Khi đang chờ báo ngập, câu ngắn như "q7" bổ sung khu vực; phải hỏi tiếp tên đường
và tình trạng ngập, không tự coi cả quận là một điểm ngập. Khi đang chờ thời tiết,
"q7" là khu vực cần xem thời tiết. Dùng pending_task, report_location và area
ở dưới để hiểu câu nối tiếp.
"Báo ngập" là bắt đầu báo cáo, kể cả khi chưa có vị trí; chỉ câu hỏi về cách báo
ngập mới là help. Khi đang chờ một tác vụ, câu ngắn chỉ bổ sung dữ kiện còn thiếu;
không đổi tác vụ nếu người dùng chưa nêu rõ yêu cầu mới.
Mô tả như "mưa lớn ngập tới gối", "nước ngang mắt cá chân", "nửa bánh xe"
ở một địa điểm là report; mưa kèm theo không biến báo cáo thành weather.
"Ngập tới gối" là độ sâu, không coi "gối" là điểm đến. Câu hỏi hoặc phủ định
về độ sâu không phải báo cáo quan sát.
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
             "quan bay": "quan 7",
             "quan 8": "quan 8", "q8": "quan 8", "q 8": "quan 8",
             "quan tam": "quan 8",
             "nha be": "nha be"}


def _area_in_text(text: str) -> Optional[str]:
    """Find one area, tolerating a single missing letter in 'quận'."""
    norm = normalize_for_security(text)
    matches = {area for alias, area in _AREA_MAP.items()
               if re.search(rf"\b{re.escape(alias)}\b", norm)}
    for number in re.findall(r"\bqun\s*([78])\b", norm):
        matches.add(f"quan {number}")
    return next(iter(matches)) if len(matches) == 1 else None


_PLACE_TYPE_PREFIXES = (
    "dai hoc ", "dh ", "truong ", "benh vien ", "bv ",
    "duong ", "dai lo ", "cau ", "cho ", "ben ", "kdc ", "hem ",
)


def _evidence(raw_query: str, parsed: SemanticTurn, name: str) -> Optional[str]:
    """Return a literal span only when it occurs in the current user message."""
    span = parsed.evidence.get(name, "").strip(" ,.;:!?\n\t")
    normalized_span = normalize_for_security(span)
    normalized_query = normalize_for_security(raw_query)
    if not normalized_span:
        return None
    if f" {normalized_span} " in f" {normalized_query} ":
        return span
    core = normalized_span
    for prefix in _PLACE_TYPE_PREFIXES:
        if core.startswith(prefix) and len(core) > len(prefix) + 2:
            core = core[len(prefix):].strip()
            break
    if len(core) >= 3 and f" {core} " in f" {normalized_query} ":
        return span
    return None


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
    source = _trim_place_phrase(span)
    claim = _trim_place_phrase(str(getattr(parsed, name)))
    if f" {normalize_for_security(claim)} " in f" {normalize_for_security(source)} ":
        source = claim
    return resolve_place(source, claim)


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
    return _area_in_text(raw_query) or (context.area if parsed.operation == "continue" else None)


_RAIN_QUESTION = re.compile(
    r"\b(?:co\s+)?mua(?:\s+(?:to|lon|nho|nhe|vua|gio|bay gio))?\s+(?:khong|ko|k|hong|hok)\b"
)
_NEGATED_RAIN_INTENSITY = re.compile(r"\bkhong mua (?:rat )?(?:to|lon|nho|nhe|vua)\b")


def _rain_statement(text: str) -> str:
    """Keep affirmative statements and clear no-rain observations."""
    return _NEGATED_RAIN_INTENSITY.sub(" ", _RAIN_QUESTION.sub(" ", text))


def _secondary_weather_area(raw_query: str) -> Optional[str]:
    """Recognize a separate weather question with one stated supported area."""
    text = normalize_for_security(raw_query)
    if not (
        _RAIN_QUESTION.search(text) or re.search(r"\b(?:thoi tiet|gio.*co mua|hien.*co mua)\b", text)
    ):
        return None
    return _area_in_text(text)


def _is_status_question(raw_query: str) -> bool:
    """Keep a question about rain or flooding separate from an observation."""
    text = normalize_for_security(raw_query)
    return StaticFallbackExtractor.asks_flood_status(raw_query, text) or bool(
        is_area_status_question(raw_query)
        and ("?" in raw_query or _RAIN_QUESTION.search(text)
             or re.search(
            r"\b(?:khong|ko|k|hong|hok)$|\b(?:hay chi|sao|the nao|vay)\b", text
        ))
        and not re.match(r"^(?:bao ngap|bao cao|canh bao ngap)\b", text)
    )


def _trim_place_phrase(slot: str) -> str:
    """Strip direction markers and trailing question words, keeping the name."""
    clean = re.sub(r"^(?:(?:đi|di)\s+)?(?:từ|tu)\s+", "", slot.strip(), flags=re.I)
    clean = strip_route_vehicle_suffix(clean)
    clean = re.split(
        r"\s+(?:đi\s+sao|di\s+sao|đi\s+thế\s+nào|di\s+the\s+nao|"
        r"đi\s+đường\s+nào|di\s+duong\s+nao|đường\s+nào|duong\s+nao|"
        r"nhưng|nhung|thôi|thoi|mưa|mua|trời|troi|giờ|gio|"
        r"có\s+mưa|co\s+mua)\b",
        clean, maxsplit=1, flags=re.I,
    )[0].strip(" ,;:.?!")
    return re.sub(r"\s+(?:nha|nhé|nhe|ạ|a)$", "", clean, flags=re.I).strip()


_OUT_OF_REGION_AREA_RE = re.compile(
    r"^(?:quan\s+(?:[1-69]|1[0-2])|q\s*(?:[1-69]|1[0-2])|thu\s*duc|tp\s*thu\s*duc|"
    r"binh\s*thanh|go\s*vap|tan\s*binh|phu\s*nhuan|tan\s*phu|binh\s*tan|"
    r"binh\s*chanh|can\s*gio|cu\s*chi|hoc\s*mon|ha\s*noi|da\s*nang)$"
)


def _fallback_place(slot: Optional[str]) -> PlaceResolution:
    """Resolve an offline-extracted place after trimming chat wording."""
    if not slot:
        return PlaceResolution()
    clean = _trim_place_phrase(slot)
    norm_clean = normalize_for_security(clean)
    if norm_clean in {"muon", "di", "duong", "sao"}:
        return PlaceResolution()
    if not clean:
        return PlaceResolution()
    resolved = resolve_place(clean, clean)
    if resolved.value is None and not resolved.ambiguous and _OUT_OF_REGION_AREA_RE.match(norm_clean):
        return PlaceResolution(value=clean)
    return resolved


def _known_origin_before_destination(raw_query: str) -> Optional[str]:
    """Recover one explicit known origin before a direction word."""
    text = normalize_for_security(raw_query)
    prefix = re.split(r"\b(?:qua|den|toi|sang)\b", text, maxsplit=1)[0]
    matches = [name for name in StaticFallbackExtractor.KNOWN_LOCATIONS
               if f" {normalize_for_security(name)} " in f" {prefix} "]
    return max(matches, key=len) if matches else None


_NEW_REPORT = re.compile(r"\b(?:bao|bao cao)\s+(?:ngap\s+)?(?:cho|diem|noi)\s+(?:khac|moi)\b")
_REPORT_PLACE_CUE = re.compile(r"\b(?:tai|o(?!\s+to\b)|gan|tren|nga tu|duong)\s+(?!do\b|day\b)[a-z]")
_REPORT_PLACE_BEFORE_OBSERVATION = re.compile(
    r"^\s*(?P<place>.+?)\s+(?:(?:đang|dang|bị|bi|có|co)\s+)?"
    r"(?:ngập|ngap|nước|nuoc|khô ráo|kho rao)\b", re.I,
)


def _report_place_hints(raw_query: str) -> tuple[str, ...]:
    """Collect distinct subjects of flood observations, including unresolved names."""
    text = re.sub(
        r"^\s*(?:báo ngập|bao ngap|báo cáo ngập|bao cao ngap)\s*:\s*", "", raw_query, flags=re.I,
    )
    clauses = []
    for sentence in re.split(r"[,;!?]|\.(?=\s)", text):
        parts = re.split(r"\s+(?:và|va)\s+|(?<!không)(?<!khong)\s+(?:còn|con)\s+", sentence, flags=re.I)
        if all(_REPORT_PLACE_BEFORE_OBSERVATION.match(part) for part in parts):
            clauses.extend(parts)
        else:
            clauses.append(sentence)
    hints: dict[str, str] = {}
    for clause in clauses:
        match = _REPORT_PLACE_BEFORE_OBSERVATION.match(clause)
        if not match:
            continue
        place = re.sub(
            r"^(?:(?:mình|minh|tôi|toi|em)\s+(?:thấy|thay|đang ở|dang o)\s+)?"
            r"(?:(?:tại|tai|ở|o)\s+(?!(?:đó|do|đây|day)\b))?",
            "", match["place"].strip(), flags=re.I,
        )
        normalized = normalize_for_security(place)
        if place and not re.match(
            r"^(?:bao|canh bao|cap nhat|mua|nuoc|muc nuoc|cho minh|cho nay|duong nay|"
            r"o do|tai do|o day|minh|toi|em|khong|chua|tu|di|tim duong|lo trinh)\b",
            normalized,
        ):
            hints.setdefault(normalized, place)
    return tuple(hints.values())


def _report_location_from_context(
    raw_query: str, context: ChatContext, *, has_new_place: bool,
) -> Optional[str]:
    """Reuse the saved location only for an observation about the same place."""
    text = normalize_for_security(raw_query)
    if has_new_place or not context.pending_report or _REPORT_PLACE_CUE.search(text):
        return None
    if (StaticFallbackExtractor.stated_report_status(text) is not None
            or StaticFallbackExtractor.report_measurements(raw_query)
            or re.search(r"\b(?:o do|tai do|o day|cho nay|duong nay)\b", text)):
        return context.report_location
    return None


def _report_turn(
    raw_query: str, draft: ChatContext, *, source: str, clarification: Optional[str] = None,
) -> ChatTurnResult:
    """Use user-stated measurements and keep an unfinished report in the session."""
    text = normalize_for_security(raw_query)
    depths = set(StaticFallbackExtractor.report_measurements(raw_query))
    negated = StaticFallbackExtractor.negates_report_depth(text)
    uncertain = negated or len(depths) > 1 or None in depths
    status = StaticFallbackExtractor.stated_report_status(text)
    if uncertain:
        draft = replace(draft, report_depth_cm=None, report_status=None)
        question = (
            "Bạn thấy nước tới mức nào? Nếu biết, cho mình độ sâu quan sát được nhé."
            if negated else "Bạn xác nhận giúp mình một độ sâu ngập và đơn vị đo nhé."
        )
        return ChatTurnResult(ChatKind.REPORT, draft, clarification=question, source=source)
    if depths:
        depth = next(iter(depths))
        assert depth is not None
        draft = replace(draft, report_depth_cm=depth, report_status=FloodReportStatus.from_depth_cm(depth))
    elif status is not None:
        draft = replace(draft, report_depth_cm=None, report_status=status)

    if clarification is None and not draft.report_location:
        clarification = (
            f"Bạn thấy ngập ở đường hoặc điểm nào trong Quận {draft.area[-1]}?"
            if draft.area in ("quan 7", "quan 8") else
            "Bạn thấy ngập ở đường hoặc điểm nào?"
        )
    if clarification is None and draft.report_status is None:
        clarification = "Mức ngập bạn quan sát như thế nào?"
    if clarification:
        return ChatTurnResult(ChatKind.REPORT, draft, clarification=clarification, source=source)

    intent = ExtractedIntent(
        is_community_report=True,
        report_location=draft.report_location,
        report_flood_status=draft.report_status,
        report_depth_cm=draft.report_depth_cm,
        report_depth_source="user_numeric" if draft.report_depth_cm is not None else "representative",
        extraction_source=source,
    )
    return ChatTurnResult(
        ChatKind.REPORT,
        replace(draft, pending_task=PendingTask.NONE, report_location=None,
                report_status=None, report_depth_cm=None),
        intent=intent, source=source,
    )


def _report_draft(
    context: ChatContext, location: Optional[str], area: Optional[str], *, reset: bool,
) -> ChatContext:
    """Keep missing facts only while the user is working on the same report."""
    return replace(
        context, pending_task=PendingTask.REPORT, report_location=location, area=area,
        report_status=None if reset else context.report_status,
        report_depth_cm=None if reset else context.report_depth_cm,
        flood_subject=None,
    )


def _explicit_route_order(
    raw_query: str, origin: Optional[str], destination: Optional[str],
) -> tuple[bool, bool, bool]:
    """Find affirmative directions and whether a direction was explicitly denied."""
    if not origin or not destination:
        return False, False, False
    prefixes = "|".join(re.escape(prefix) for prefix in _PLACE_TYPE_PREFIXES)
    query = f" {normalize_for_security(raw_query)} "
    names = []
    for place in (origin, destination):
        name = normalize_for_security(place)
        if f" {name} " not in query:
            name = re.sub(rf"^(?:{prefixes})", "", name, count=1)
        names.append(rf"(?:{prefixes})?{re.escape(name)}")
    start, end = names
    between = r"\s+(?:den|toi|ve|sang|qua)\s+"
    clauses = re.split(r"[,;.!?]|\b(?:nhưng|nhung|mà|ma|thay vào đó|thay vao do)\b", raw_query, flags=re.I)
    directions = set()
    denied = False
    for source, target, forward in ((start, end, True), (end, start, False)):
        pattern = (
            rf"(?:\btu\s+{source}{between}{target}"
            rf"|\b(?:di|den|toi|ve|sang|qua)\s+{target}\s+tu\s+{source}"
            rf"|^{source}{between}{target})\b"
        )
        for clause in clauses:
            text = normalize_for_security(clause)
            for match in re.finditer(pattern, text):
                if re.search(
                    r"\b(?:khong|chua|chang)(?:\s+(?:muon|can|nen|di|xuat phat))*\s*$",
                    text[:match.start()],
                ):
                    denied = True
                else:
                    directions.add(forward)
    return True in directions, False in directions, denied


_ORIGIN_REFERENCE = r"(?:diem di|noi xuat phat|diem xuat phat)"
_DESTINATION_REFERENCE = r"(?:diem den|noi den|dich den|diem toi)"
_ENDPOINT_REFERENCE = re.compile(rf"\b(?:{_ORIGIN_REFERENCE}|{_DESTINATION_REFERENCE})\b")
_WEATHER_STATUS_WORDS = re.compile(r"\b(?:mua|thoi tiet|nhiet do|do am|toc do gio)\b")
_FLOOD_STATUS_WORDS = re.compile(r"\bngap\b")


def _separate_area_weather_question(raw_query: str) -> tuple[str, Optional[str]]:
    """Separate a named area's weather question from an endpoint flood question."""
    clauses = re.split(r"[,;]|(?<=[?!])\s*|\s+(?:còn|con|và|va)\s+", raw_query, flags=re.I)
    weather_clauses = []
    for index, clause in enumerate(clauses):
        text = normalize_for_security(clause)
        if (_WEATHER_STATUS_WORDS.search(text) and _area_in_text(clause)
                and not (_FLOOD_STATUS_WORDS.search(text) or _ENDPOINT_REFERENCE.search(text))):
            weather_clauses.append(index)
    if len(weather_clauses) == 1:
        weather = clauses.pop(weather_clauses[0]).strip()
        remaining = " ".join(clauses)
        if _FLOOD_STATUS_WORDS.search(normalize_for_security(remaining)):
            return remaining, weather
    return raw_query, None


def _resolve_route_status(raw_query: str, context: ChatContext, source: str) -> Optional[ChatTurnResult]:
    """Resolve a read-only status question about a route endpoint in the session."""
    text = normalize_for_security(raw_query)
    choosing = context.pending_task is PendingTask.ROUTE_STATUS
    use_origin = use_destination = False
    focus: Optional[Literal["weather", "flood", "both"]] = None
    weather_query: Optional[str] = None
    if choosing and context.status_focus:
        use_origin = bool(re.fullmatch(_ORIGIN_REFERENCE, text)) or bool(
            context.origin and text == normalize_for_security(context.origin)
        )
        use_destination = bool(re.fullmatch(_DESTINATION_REFERENCE, text)) or bool(
            context.destination and text == normalize_for_security(context.destination)
        )
        if use_origin or use_destination:
            focus = context.status_focus
            weather_query = context.status_weather_query
    if focus is None:
        if not is_area_status_question(raw_query) or not (
            _is_status_question(raw_query) or re.search(r"\b(?:xem|kiem tra)\b", text)
        ):
            return None
        primary_query, weather_query = _separate_area_weather_question(raw_query)
        text = normalize_for_security(primary_query)
        use_origin = bool(re.search(rf"\b{_ORIGIN_REFERENCE}\b", text))
        use_destination = bool(re.search(rf"\b{_DESTINATION_REFERENCE}\b", text))
        there = bool(re.search(r"\b(?:o do|tai do|cho do|noi do)\b", text))
        if not (use_origin or use_destination or (there and not context.pending_report)):
            return None
        if not (context.origin or context.destination) and there and not (use_origin or use_destination):
            return None
        if weather_query is None and _WEATHER_STATUS_WORDS.search(text):
            weather_query = primary_query
        weather = weather_query is not None
        flood = bool(_FLOOD_STATUS_WORDS.search(text))
        if not (weather or flood):
            return None
        focus = "both" if weather and flood else "flood" if flood else "weather"

    if use_origin != use_destination:
        place = context.origin if use_origin else context.destination
        if place is None:
            label = "điểm đi" if use_origin else "điểm đến"
            return ChatTurnResult(
                ChatKind.WEATHER, context, source=source,
                clarification=f"Bạn cho mình tên {label} để kiểm tra nhé.",
            )
    elif context.origin and context.destination and (
        normalize_for_security(context.origin) != normalize_for_security(context.destination)
    ):
        return ChatTurnResult(
            ChatKind.WEATHER,
            replace(context, pending_task=PendingTask.ROUTE_STATUS, status_focus=focus,
                    status_weather_query=weather_query),
            source=source, follow_up_questions=("Điểm đi", "Điểm đến"),
            clarification=f"Bạn muốn kiểm tra ở {context.origin} (điểm đi) hay {context.destination} (điểm đến)?",
        )
    else:
        place = context.origin or context.destination
        if place is None:
            return ChatTurnResult(ChatKind.WEATHER, context, source=source,
                                  clarification="Bạn muốn mình kiểm tra ở địa điểm nào?")

    if choosing:
        context = replace(context, pending_task=PendingTask.NONE, status_focus=None, status_weather_query=None)
    weather_place = place
    if weather_query and not _ENDPOINT_REFERENCE.search(normalize_for_security(weather_query)):
        weather_area = _area_in_text(weather_query)
        if weather_area:
            weather_place = AREA_REFERENCES[weather_area].area
    return ChatTurnResult(
        ChatKind.WEATHER, context, source=source,
        queried_weather_place=weather_place if focus in ("weather", "both") else None,
        queried_flood_road=place if focus in ("flood", "both") else None,
        weather_status_query=weather_query,
    )


def _resolve_flood_choice(raw_query: str, context: ChatContext, source: str) -> Optional[ChatTurnResult]:
    """Handle explicit comparisons and clarify terse flood mentions."""
    text = normalize_for_security(raw_query)
    subject = context.flood_subject
    if is_area_status_question(raw_query) and StaticFallbackExtractor.asks_flood_status_choice(text):
        subject = re.split(r"\s+(?:(?:đang|dang|bị|bi|có|co)\s+)?(?:ngập|ngap)\b", raw_query,
                           maxsplit=1, flags=re.I)[0].strip()
        raw_query = subject
    elif context.pending_task is PendingTask.FLOOD_CHOICE and subject:
        if re.fullmatch(r"(?:bao ngap|bao cao)(?: tai do| o do| thoi| nhe)?", text):
            location = _fallback_place(subject).value
            if location and normalize_for_security(location) in _AREA_MAP:
                location = None
            draft = _report_draft(context, location, _area_in_text(subject), reset=True)
            return _report_turn("", draft, source=source)
        if re.fullmatch(r"(?:kiem tra|xem tinh hinh|hoi tinh hinh)(?: tai do| o do| thoi| nhe)?", text):
            raw_query = subject
        else:
            return None
    elif context.pending_task is not PendingTask.FLOOD_LOOKUP:
        if context.pending_report or "?" in raw_query or not is_area_status_question(raw_query):
            return None
        mention = re.fullmatch(r"\s*(?P<place>.+?)\s+(?:ngập|ngap)[.!\s]*", raw_query, re.I)
        if not mention:
            return None
        subject = mention["place"]
        resolved = _fallback_place(subject)
        if not (resolved.value or resolved.ambiguous):
            return None
        return ChatTurnResult(
            ChatKind.UNSUPPORTED,
            replace(context, pending_task=PendingTask.FLOOD_CHOICE, flood_subject=subject),
            clarification=f"Bạn muốn kiểm tra tình hình hay báo ngập tại {subject}?",
            source=source,
        )

    area = _AREA_MAP.get(normalize_for_security(raw_query))
    place = _fallback_place(raw_query).value if not area else None
    if not (place or area):
        if context.pending_task is PendingTask.FLOOD_LOOKUP and re.search(
            r"\b(?:tu\b.+\bden|tim duong|bao ngap|thoi tiet|co mua)\b", text
        ):
            return None
        return ChatTurnResult(
            ChatKind.WEATHER, replace(context, pending_task=PendingTask.FLOOD_LOOKUP, flood_subject=subject),
            clarification=f"Bạn muốn kiểm tra đoạn đường hoặc điểm nào ở {subject}?",
            source=source,
        )
    return ChatTurnResult(
        ChatKind.WEATHER, replace(context, pending_task=PendingTask.NONE, flood_subject=None),
        queried_flood_road=place or AREA_REFERENCES[area].area, source=source,
    )


_OUT_OF_SCOPE_AREA_LABELS: Tuple[Tuple[str, str], ...] = (
    ("pho di bo nguyen hue", "Phố đi bộ Nguyễn Huệ (Quận 1)"),
    ("cho ben thanh", "Chợ Bến Thành (Quận 1)"),
    ("san bay tan son nhat", "Sân bay Tân Sơn Nhất"),
    ("tan son nhat", "khu vực Tân Sơn Nhất"),
    ("ho guom", "Hồ Gươm (Hà Nội)"),
    ("ha noi", "Hà Nội"),
    ("da nang", "Đà Nẵng"),
    ("can tho", "Cần Thơ"),
    ("hai phong", "Hải Phòng"),
    ("vung tau", "Vũng Tàu"),
    ("binh duong", "Bình Dương"),
    ("dong nai", "Đồng Nai"),
    ("thu duc", "TP. Thủ Đức"),
    ("binh thanh", "Quận Bình Thạnh"),
    ("go vap", "Quận Gò Vấp"),
    ("phu nhuan", "Quận Phú Nhuận"),
    ("tan binh", "Quận Tân Bình"),
    ("tan phu", "Quận Tân Phú"),
    ("binh tan", "Quận Bình Tân"),
    ("quan 10", "Quận 10"),
    ("quan 11", "Quận 11"),
    ("quan 12", "Quận 12"),
    ("quan 1", "Quận 1"),
    ("quan 2", "Quận 2"),
    ("quan 3", "Quận 3"),
    ("quan 4", "Quận 4"),
    ("quan 5", "Quận 5"),
    ("quan 6", "Quận 6"),
    ("quan 9", "Quận 9"),
)


def _out_of_scope_area_label(normalized_text: str) -> Optional[str]:
    """Nhận diện khu vực/tỉnh thành ngoài phạm vi Quận 7, Quận 8 & Nhà Bè."""
    padded = f" {normalized_text} "
    for token, display in _OUT_OF_SCOPE_AREA_LABELS:
        if f" {token} " in padded:
            return display
    return None


def _result_from_model(raw_query: str, parsed: SemanticTurn, context: ChatContext) -> ChatTurnResult:
    """Validate model slots against user text before applying conversation state."""
    normalized_query = normalize_for_security(raw_query)
    if parsed.kind == ChatKind.REPORT and _is_status_question(raw_query):
        raise SemanticConflict("status_question_mislabeled")
    if parsed.kind in (ChatKind.WEATHER, ChatKind.REPORT):
        route_hint = StaticFallbackExtractor.extract(raw_query)
        if (
            route_hint.origin
            and route_hint.destination
            and _fallback_place(route_hint.origin).value
            and _fallback_place(route_hint.destination).value
        ):
            raise SemanticConflict("route_mislabeled")
    if parsed.kind == ChatKind.REPORT and re.search(
        r"\b(?:co ngap|ngap|co mua)\s+(?:khong|ko|k|hong|hok)\b",
        normalized_query,
    ) and not re.match(r"^(?:bao ngap|bao cao|canh bao ngap)\b", normalized_query):
        raise SemanticConflict("question_mislabeled_report")
    if parsed.kind == ChatKind.REPORT and context.pending and not re.search(
        r"\b(?:bao ngap|bao cao|ngap|nuoc dang|nuoc len|kho rao)\b",
        normalized_query,
    ):
        raise SemanticConflict("pending_route_mislabeled")
    if parsed.kind in (ChatKind.SOCIAL, ChatKind.HELP, ChatKind.UNSUPPORTED):
        reply = parsed.reply if parsed.reply and not re.search(r"\d|https?://", parsed.reply) else None
        next_context = replace(context, pending_task=PendingTask.NONE, report_location=None)
        return ChatTurnResult(parsed.kind, next_context, reply=reply, source="llm")
    if parsed.kind == ChatKind.WEATHER:
        area = _area(raw_query, parsed, context)
        if area is None:
            outside = _out_of_scope_area_label(normalized_query)
            if outside is not None:
                return ChatTurnResult(
                    ChatKind.WEATHER,
                    replace(context, pending_task=PendingTask.NONE, report_location=None),
                    area=None,
                    source="llm",
                    clarification=(
                        f"Xin lỗi, {outside} hiện nằm ngoài phạm vi dữ liệu. "
                        "Hệ thống chỉ hỗ trợ tra cứu ngập, thời tiết và tìm đường tại Quận 7, Quận 8 và Nhà Bè."
                    ),
                )
        return ChatTurnResult(ChatKind.WEATHER, replace(
                                  context, area=area or context.area,
                                  pending_task=(PendingTask.WEATHER if area is None else PendingTask.NONE),
                                  report_location=None),
                              area=area, source="llm",
                              clarification=("Bạn muốn kiểm tra tình trạng ở khu vực nào?"
                                             if area is None else None))

    if parsed.kind == ChatKind.REPORT:
        reset = not context.pending_report or parsed.operation == "new" or bool(_NEW_REPORT.search(normalized_query))
        area = _area(raw_query, parsed, context) or (None if reset else context.area)
        location = _place(raw_query, parsed, "report_location", context).value
        if location and normalize_for_security(location) in _AREA_MAP:
            location = None
        names = StaticFallbackExtractor.report_location_mentions(normalized_query)
        quoted = _evidence(raw_query, parsed, "report_location")
        hint = next(iter(_report_place_hints(raw_query)), None)
        if (
            not location and len(names) == 1 and quoted
            and normalize_for_security(quoted).removeprefix("duong ") == normalize_for_security(names[0])
            and normalize_for_security(parsed.report_location or "").removeprefix("duong ")
            == normalize_for_security(names[0])
        ):
            location = names[0]
        # A name mentioned in another clause cannot override the subject of the observation.
        if location and hint and not _evidence(hint, parsed, "report_location"):
            location = None
        if not location and not reset:
            location = _report_location_from_context(
                raw_query, context, has_new_place=bool(parsed.report_location or names or hint),
            )
        reset |= bool(context.report_location and location != context.report_location)
        draft = _report_draft(context, location, area, reset=reset)
        return _report_turn(
            raw_query, draft, source="llm",
            clarification=f"Bạn thấy ngập ở đoạn đường hoặc điểm nào tại {hint}?" if hint and not location else None,
        )

    origin_match = _place(raw_query, parsed, "origin", context)
    destination_match = _place(raw_query, parsed, "destination", context)
    if origin_match.value and destination_match.value and origin_match.value != destination_match.value:
        forward, reverse, denied = _explicit_route_order(
            raw_query, _evidence(raw_query, parsed, "origin"), _evidence(raw_query, parsed, "destination"),
        )
        if (forward and reverse) or (denied and not (forward or reverse)):
            return ChatTurnResult(
                ChatKind.ROUTE, context, clarification="Bạn muốn đi từ đâu và đến đâu?",
                source="llm",
            )
        if reverse:
            origin_match, destination_match = destination_match, origin_match
    origin, destination = origin_match.value, destination_match.value
    allow_inherit = parsed.operation != "new" or context.pending
    inherited_origin = allow_inherit and _matches_context_place(parsed.origin, context.origin)
    inherited_destination = allow_inherit and _matches_context_place(parsed.destination, context.destination)
    if ((parsed.origin and origin is None and not inherited_origin)
            or (parsed.destination and destination is None and not inherited_destination)):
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
    rain_text = _rain_statement(normalized_query)
    rain = explicit_rain_level(rain_text)
    rain_evidence = normalize_for_security(_evidence(raw_query, parsed, "rain_level") or "")
    if (
        rain is None
        and re.search(r"\b(?:mua+|troi\s+do|tam ta)\b", rain_evidence)
        and f" {rain_evidence} " in f" {rain_text} "
    ):
        rain = parsed.rain_level
    weather_area = _secondary_weather_area(raw_query)
    if parsed.weather_area and not _evidence(raw_query, parsed, "weather_area"):
        weather_area = None
    corrections = tuple(item for item in (origin_match.correction, destination_match.correction) if item)
    # Explicitly named endpoints in one turn always begin a new request.
    # A new 1-endpoint query (e.g. "Mình muốn đi tới ĐH RMIT bằng ô tô") also starts fresh
    # unless it directly fills the missing half of a pending route or explicitly corrects one endpoint.
    has_both_endpoints = bool(origin and destination)
    has_one_endpoint = bool(origin) ^ bool(destination)
    is_explicit_correction = bool(
        re.search(r"\b(?:y minh la|khong phai|thay|doi diem|sua)\b", normalized_query)
    )
    asks_where_to = bool(re.search(r"\bdi\s+dau\b", normalized_query))
    completes_pending_route = (
        context.pending
        and has_one_endpoint
        and not asks_where_to
        and not re.search(r"\b(?:tuyen moi|tuyen khac)\b", normalized_query)
        and (
            (origin is not None and not context.origin and bool(context.destination))
            or (destination is not None and not context.destination and bool(context.origin))
        )
    )
    if has_both_endpoints or asks_where_to:
        new_request = True
    elif completes_pending_route or (has_one_endpoint and is_explicit_correction):
        new_request = False
    elif not context.pending and has_one_endpoint and not is_explicit_correction:
        new_request = True
    else:
        new_request = parsed.operation == "new"
    base = ChatContext() if new_request else context
    merged = ChatContext(
        origin=origin or base.origin,
        destination=destination or base.destination,
        vehicle_type=vehicle or base.vehicle_type,
        rain_level=rain or base.rain_level,
        area=base.area,
        pending_task=PendingTask.ROUTE,
    )
    asks_guarantee = StaticFallbackExtractor.extract(raw_query).asks_absolute_guarantee
    if asks_guarantee:
        intent = ExtractedIntent(
            origin=merged.origin,
            destination=merged.destination,
            vehicle_type=merged.vehicle_type or VehicleType.SCOOTER,
            rain_level=merged.rain_level or RainLevel.MEDIUM,
            asks_absolute_guarantee=True,
            extraction_source="llm",
        )
        return ChatTurnResult(
            ChatKind.ROUTE,
            replace(merged, pending_task=PendingTask.NONE),
            intent=intent,
            source="llm",
            explicit_rain=merged.rain_level,
            secondary_weather_area=weather_area,
            corrections=corrections,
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
    return ChatTurnResult(ChatKind.ROUTE, replace(merged, pending_task=PendingTask.NONE), intent=intent,
                          source="llm", explicit_rain=merged.rain_level,
                          secondary_weather_area=weather_area, corrections=corrections)


def _matches_context_place(claimed: Optional[str], saved: Optional[str]) -> bool:
    """Return True when a claimed route endpoint matches the already-confirmed context place."""
    if not claimed or not saved:
        return False
    if normalize_for_security(claimed) == normalize_for_security(saved):
        return True
    resolved = _fallback_place(claimed).value
    return bool(resolved and normalize_for_security(resolved) == normalize_for_security(saved))


def _saved_route_turn(
    context: ChatContext, corrections: tuple[tuple[str, str], ...] = (),
) -> ChatTurnResult:
    """Recalculate a complete offline route after updating its saved facts."""
    intent = ExtractedIntent(
        origin=context.origin, destination=context.destination,
        vehicle_type=context.vehicle_type or VehicleType.SCOOTER,
        rain_level=context.rain_level or RainLevel.MEDIUM,
        extraction_source="rule_based_fallback",
    )
    return ChatTurnResult(
        ChatKind.ROUTE, replace(context, pending_task=PendingTask.NONE, report_location=None),
        intent=intent, explicit_rain=context.rain_level, corrections=corrections,
    )


def _fallback_turn(raw_query: str, context: ChatContext) -> ChatTurnResult:
    """Keep a limited, clearly labeled offline path when a model is unavailable."""
    text = normalize_for_security(raw_query)
    asks_how_to_report = (
        bool(re.search(r"\bcach\s+(?:gui\s+)?(?:bao ngap|bao cao (?:ngap|diem ngap))\b", text))
        or (
            bool(re.search(r"\b(?:muon|can|cach)\s+bao\b", text))
            and bool(re.search(r"\b(?:cung cap|lam sao|the nao|gi|o dau|cho nao)\b", text))
        )
    )
    if asks_how_to_report and not re.search(r"\b\d+\s*(?:cm|m|tac)\b", text):
        return ChatTurnResult(ChatKind.HELP, context)
    if re.search(r"\b(?:giup duoc gi|lam duoc gi|ho tro gi)\b", text):
        return ChatTurnResult(ChatKind.HELP, context)
    if text in {"xin chao", "chao", "hello", "hi", "cam on", "cam on ban", "thanks", "ok"}:
        return ChatTurnResult(ChatKind.SOCIAL,
                              replace(context, pending_task=PendingTask.NONE, report_location=None))
    short_area = _area_in_text(raw_query) if len(text.split()) <= 2 else None
    if short_area and context.pending_report:
        label = "Nhà Bè" if short_area == "nha be" else f"Quận {short_area[-1]}"
        return ChatTurnResult(
            ChatKind.REPORT, replace(context, area=short_area),
            clarification=f"Bạn thấy ngập ở đường hoặc điểm nào trong {label}?",
        )
    if short_area and context.pending_weather:
        return ChatTurnResult(
            ChatKind.WEATHER,
            replace(context, area=short_area, pending_task=PendingTask.NONE,
                    report_location=None),
            area=short_area,
        )
    explicit_rain = explicit_rain_level(_rain_statement(text))
    has_explicit_pair = bool(re.search(
        r"\btu\b(?!\s+\d+(?:\s+\d+)?(?:\s*(?:cm|met|m|tac))?\s+(?:den|toi)\s+\d+\b)"
        r".+\b(?:den|ve|toi|sang|qua|di|ra)\b",
        text,
    ))
    if context.origin and context.destination and not has_explicit_pair:
        endpoint_update = re.match(
            r"^\s*(?:đổi|doi|sửa|sua|thay)\s+(?:điểm|diem)\s+"
            r"(?P<endpoint>đi|di|đến|den)\s+(?:sang|thành|thanh)\s+(?P<place>.+)",
            raw_query, re.I,
        )
        correction = re.search(
            r"(?:ý\s+mình\s+là|y\s+minh\s+la)\s+(.+?)\s*,?\s*"
            r"(?:không\s+phải|khong\s+phai)\s+([^,.?!]+)", raw_query, re.I,
        )
        field = None
        place = None
        if endpoint_update:
            field = "origin" if normalize_for_security(endpoint_update["endpoint"]) == "di" else "destination"
            place = endpoint_update["place"]
        elif correction:
            old = normalize_for_security(correction.group(2))
            field = ("origin" if normalize_for_security(context.origin) == old else
                     "destination" if normalize_for_security(context.destination) == old else None)
            place = correction.group(1)
        if field:
            new_place = _fallback_place(place)
            if not new_place.value or new_place.ambiguous:
                return ChatTurnResult(ChatKind.ROUTE, context,
                                      clarification="Bạn muốn đổi sang địa điểm nào? Hãy ghi rõ tên nhé.")
            updated = replace(
                context,
                origin=new_place.value if field == "origin" else context.origin,
                destination=new_place.value if field == "destination" else context.destination,
                rain_level=explicit_rain or context.rain_level,
            )
            return _saved_route_turn(updated, (new_place.correction,) if new_place.correction else ())
    intent = StaticFallbackExtractor.extract(raw_query)
    has_explicit_route_syntax = has_explicit_pair or bool(
        re.search(r"\b(?:tim duong|chi duong|di duong nao|di nga nao|lo trinh|di den|di toi|di tu)\b", text)
    )
    report_followup = context.pending_report and not (
        (intent.origin and intent.destination) or has_explicit_route_syntax
    )
    uncertain_observation = not has_explicit_route_syntax and (
        StaticFallbackExtractor.negates_report_depth(text)
        or (re.search(r"\b(?:bao ngap|ngap|nuoc)\b", text)
            and StaticFallbackExtractor.report_measurements(raw_query))
    )
    if not _is_status_question(raw_query) and (
        report_followup or intent.is_community_report or uncertain_observation or _NEW_REPORT.search(text)
    ):
        named_places = StaticFallbackExtractor.report_location_mentions(text)
        hint = next(iter(_report_place_hints(raw_query)), None)
        if hint:
            subject = f" {normalize_for_security(hint)} "
            named_places = [place for place in named_places if f" {normalize_for_security(place)} " in subject]
        reset = not context.pending_report or bool(_NEW_REPORT.search(text))
        candidate = named_places[0] if len(named_places) == 1 else hint or intent.report_location
        if report_followup and not candidate and not intent.is_community_report:
            candidate = raw_query
        # A catalog road name is enough for a road-level report, even if it has many segments.
        location = candidate if candidate in named_places else _fallback_place(candidate).value
        if location and normalize_for_security(location) in _AREA_MAP:
            location = None
        if not location and not reset:
            location = _report_location_from_context(raw_query, context, has_new_place=bool(named_places or hint))
        if len(named_places) > 1 and report_followup:
            location = None
        reset |= bool(context.report_location and location != context.report_location)
        draft = _report_draft(context, location, _area_in_text(raw_query) or context.area, reset=reset)
        return _report_turn(
            raw_query, draft, source="rule_based_fallback",
            clarification=f"Bạn thấy ngập ở đoạn đường hoặc điểm nào tại {hint}?" if hint and not location else None,
        )
    if re.search(r"\b(?:bon banh|xe bon banh)\b", text):
        intent = intent.model_copy(update={"vehicle_type": VehicleType.CAR})
    vehicle_change = re.match(
        r"^(?:(?:khoan|a|ah|y minh la)\s+)?(?:(?:minh|toi|em)\s+)?(?:doi sang|chuyen sang|thay bang)\s+"
        r"(?:xe\s+)?(?:so|ga|hoi|o\s*to|bon banh|tay ga|"
        r"vision|lead|wave|vespa|sh|air\s*blade|sirius|winner|exciter|future)\b", text,
    )
    recalculate = (
        not (intent.origin or intent.destination)
        and (
            re.search(r"\b(?:tinh lai|cap nhat)\b", text)
            or (explicit_rain is not None and re.search(r"\b(?:tuyen nay|duong nay)\b", text))
        )
    )
    if (
        context.origin and context.destination
        and not has_explicit_pair and not intent.is_community_report
        and not _RAIN_QUESTION.search(text) and (vehicle_change or recalculate)
    ):
        updated = replace(
            context, vehicle_type=intent.vehicle_type if vehicle_change else context.vehicle_type,
            rain_level=explicit_rain or context.rain_level,
        )
        return _saved_route_turn(updated)
    status_query = is_area_status_question(raw_query)
    route_matches = None
    route_order = None
    if status_query and not has_explicit_route_syntax and intent.origin and intent.destination:
        origin_text = _trim_place_phrase(intent.origin)
        destination_text = _trim_place_phrase(intent.destination)
        route_order = _explicit_route_order(raw_query, origin_text, destination_text)
        forward, reverse, _ = route_order
        if forward or reverse:
            start, end = _fallback_place(origin_text), _fallback_place(destination_text)
            if start.value and end.value:
                route_matches = start, end
    route_like = (
        has_explicit_route_syntax
        or route_matches is not None
        or (
            bool(intent.destination or (intent.origin and re.search(r"\btu\b", text)))
            and not status_query
            and not _is_status_question(raw_query)
            and not re.search(
                r"\b(?:diem ngap|du lieu ngap|du lieu lich su|lich su ngap|ngap lich su|ho so diem ngap|do sau ngap|bai bao|bao chi|hinh anh)\b",
                text,
            )
        )
    )
    if (
        not has_explicit_route_syntax
        and re.search(
            r"\b(?:diem ngap|du lieu ngap|du lieu lich su|lich su ngap|ngap lich su|ho so diem ngap|do sau ngap)\b",
            text,
        )
    ):
        return ChatTurnResult(ChatKind.UNSUPPORTED, context)
    if status_query and not route_like and (
        not intent.is_community_report or _is_status_question(raw_query)
    ):
        area = _area_in_text(text)
        if area is None:
            outside = _out_of_scope_area_label(text)
            if outside is not None:
                return ChatTurnResult(
                    ChatKind.WEATHER,
                    replace(context, pending_task=PendingTask.NONE, report_location=None),
                    area=None,
                    clarification=(
                        f"Xin lỗi, {outside} hiện nằm ngoài phạm vi dữ liệu. "
                        "Hệ thống chỉ hỗ trợ tra cứu ngập, thời tiết và tìm đường tại Quận 7, Quận 8 và Nhà Bè."
                    ),
                )
        needs_depth_location = (
            area is None and context.area is None
            and StaticFallbackExtractor.qualitative_report_status(text) is not None
            and _is_status_question(raw_query)
        )
        return ChatTurnResult(ChatKind.WEATHER,
                              replace(context, area=area or context.area,
                                      pending_task=(PendingTask.WEATHER if area is None else PendingTask.NONE),
                                      report_location=None),
                              area=area or context.area,
                              clarification=("Bạn muốn kiểm tra độ sâu ở đoạn đường hoặc điểm nào?"
                                             if needs_depth_location else None))
    if not intent.is_valid_traffic_query:
        return ChatTurnResult(ChatKind.UNSUPPORTED, context)
    has_current_pair = has_explicit_pair or bool(intent.origin and intent.destination)
    origin_match, destination_match = route_matches or (
        _fallback_place(intent.origin), _fallback_place(intent.destination),
    )
    if origin_match.ambiguous or destination_match.ambiguous:
        return ChatTurnResult(ChatKind.ROUTE, context,
                              clarification="Bạn muốn nói đến địa điểm nào? Hãy ghi rõ tên nhé.")
    if origin_match.value and destination_match.value and origin_match.value != destination_match.value:
        forward, reverse, denied = route_order or _explicit_route_order(
            raw_query, _trim_place_phrase(intent.origin or ""), _trim_place_phrase(intent.destination or ""),
        )
        if (forward and reverse) or (denied and not (forward or reverse)):
            return ChatTurnResult(ChatKind.ROUTE, context, clarification="Bạn muốn đi từ đâu và đến đâu?")
        if reverse:
            origin_match, destination_match = destination_match, origin_match
    origin, destination = origin_match.value, destination_match.value
    if origin is None and destination:
        origin = _known_origin_before_destination(raw_query)
    intent = intent.model_copy(update={"origin": origin, "destination": destination})
    # The existing extractor handles a one-sided follow-up without another model call.
    if context.pending and not has_current_pair:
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
        if explicit_rain is None and intent.origin and intent.destination:
            explicit_rain = context.rain_level
    intent = intent.model_copy(update={"rain_level": explicit_rain or RainLevel.MEDIUM})
    merged = ChatContext(origin=intent.origin, destination=intent.destination,
                         vehicle_type=intent.vehicle_type, rain_level=explicit_rain,
                         area=context.area,
                         pending_task=(PendingTask.NONE if intent.origin and intent.destination
                                       else PendingTask.ROUTE))
    if intent.asks_absolute_guarantee:
        return ChatTurnResult(ChatKind.ROUTE, replace(merged, pending_task=PendingTask.NONE), intent=intent)
    if not intent.origin or not intent.destination:
        missing = "điểm đi" if not intent.origin else "điểm đến"
        return ChatTurnResult(ChatKind.ROUTE, merged,
                              clarification=f"Bạn cho mình biết {missing} nhé.")
    return ChatTurnResult(ChatKind.ROUTE, merged, intent=intent,
                          explicit_rain=explicit_rain,
                          secondary_weather_area=_secondary_weather_area(raw_query),
                          corrections=tuple(item for item in
                                            (origin_match.correction, destination_match.correction) if item))


def _clarify_missing_fact(context: ChatContext) -> str:
    """Ask for one pending fact after both model interpretations fail."""
    if context.pending_task is PendingTask.ROUTE:
        if not context.origin:
            return "Bạn cho mình biết điểm đi nhé."
        return "Bạn cho mình biết điểm đến nhé."
    if context.pending_task is PendingTask.REPORT:
        if not context.report_location:
            return "Bạn thấy ngập ở đường hoặc điểm nào?"
        return "Mức ngập bạn quan sát như thế nào?"
    if context.pending_task is PendingTask.WEATHER:
        return "Bạn muốn kiểm tra mưa ở khu vực nào?"
    return "Mình chưa hiểu chắc ý bạn. Bạn thử diễn đạt lại câu hỏi nhé."


def _current_context(context: ChatContext) -> ChatContext:
    """Upgrade chat state retained by Streamlit across a code reload."""
    task = getattr(context, "pending_task", None)
    if isinstance(context, ChatContext) and isinstance(task, PendingTask):
        if not context.pending_report and (context.report_location or context.report_status is not None
                                           or context.report_depth_cm is not None):
            context = replace(context, report_location=None, report_status=None, report_depth_cm=None)
        if task not in (PendingTask.FLOOD_CHOICE, PendingTask.FLOOD_LOOKUP) and context.flood_subject:
            context = replace(context, flood_subject=None)
        if task is not PendingTask.ROUTE_STATUS and (context.status_focus or context.status_weather_query):
            context = replace(context, status_focus=None, status_weather_query=None)
        return context
    if task is not None:
        try:
            task = PendingTask(task)
        except ValueError:
            task = PendingTask.NONE
    elif getattr(context, "pending_report", False):
        task = PendingTask.REPORT
    elif getattr(context, "pending_weather", False):
        task = PendingTask.WEATHER
    elif getattr(context, "pending", False):
        task = PendingTask.ROUTE
    else:
        task = PendingTask.NONE
    return ChatContext(
        origin=getattr(context, "origin", None),
        destination=getattr(context, "destination", None),
        vehicle_type=getattr(context, "vehicle_type", None),
        rain_level=getattr(context, "rain_level", None),
        area=getattr(context, "area", None),
        pending_task=task,
        report_location=getattr(context, "report_location", None),
        report_status=getattr(context, "report_status", None),
        report_depth_cm=getattr(context, "report_depth_cm", None),
        flood_subject=getattr(context, "flood_subject", None),
        status_focus=getattr(context, "status_focus", None),
        status_weather_query=getattr(context, "status_weather_query", None),
    )


def understand_chat_turn(
    raw_query: str,
    context: ChatContext,
    *,
    force_fallback: bool = False,
    model_choice: str = "auto",
    groq_api_key: Optional[str] = None,
) -> ChatTurnResult:
    """Interpret one user message, escalating only uncertain model results."""
    started = time.perf_counter()
    context = _current_context(context)
    if len(raw_query) > MAX_USER_QUERY_CHARS:
        return ChatTurnResult(
            ChatKind.UNSUPPORTED,
            context,
            source="input_too_long",
            clarification=(
                f"Câu hỏi quá dài ({len(raw_query)} ký tự). "
                f"Bạn vui lòng rút gọn còn tối đa {MAX_USER_QUERY_CHARS} ký tự nhé."
            ),
        )
    if is_blocked_user_input(raw_query, (groq_api_key,)):
        return ChatTurnResult(ChatKind.UNSUPPORTED, context)
    offline = force_fallback or model_choice == "offline"
    if context.pending_task in (PendingTask.REPORT, PendingTask.FLOOD_CHOICE, PendingTask.FLOOD_LOOKUP,
                                PendingTask.ROUTE_STATUS):
        if normalize_for_security(raw_query) in {"huy", "huy bao ngap", "bo qua", "thoi khong bao nua"}:
            cleared = replace(context, pending_task=PendingTask.NONE, report_location=None,
                              report_status=None, report_depth_cm=None, flood_subject=None, status_focus=None,
                              status_weather_query=None)
            return ChatTurnResult(ChatKind.SOCIAL, cleared, reply="Mình đã hủy yêu cầu đang nhập.",
                                  source="user_context")
    local_source = "rule_based_fallback" if offline else "user_context"
    if len(_report_place_hints(raw_query)) > 1 and not _is_status_question(raw_query):
        draft = _report_draft(context, None, _area_in_text(raw_query), reset=True)
        return ChatTurnResult(
            ChatKind.REPORT, draft, source=local_source,
            clarification="Bạn muốn báo ngập ở địa điểm nào? Cho mình tên và mức ngập tại một điểm mỗi lần nhé.",
        )
    choice = _resolve_route_status(raw_query, context, local_source) or _resolve_flood_choice(
        raw_query, context, local_source,
    )
    if choice is not None:
        return choice
    load_dotenv()
    if offline:
        return _fallback_turn(raw_query, context)
    has_groq = bool(groq_api_key or os.getenv("GROQ_API_KEY"))
    has_gemini = bool(os.getenv("GEMINI_API_KEY"))
    if not (has_groq or has_gemini):
        return ChatTurnResult(
            ChatKind.UNSUPPORTED, context, source="ai_unavailable",
            clarification="Trợ lý AI chưa được kết nối trên máy chủ. Bạn thử lại sau nhé.",
            reason_code="missing_api_key",
        )
    if model_choice == "auto":
        choices = (["openai/gpt-oss-20b", "gemini-3.5-flash-lite"] if has_groq and has_gemini else
                   ["openai/gpt-oss-20b", "openai/gpt-oss-120b"] if has_groq else
                   ["gemini-3.5-flash-lite", "gemini-3.5-flash"])
    else:
        choices = [model_choice]
    prompt = (
        f"Ngữ cảnh đã xác nhận: origin={context.origin!r}, destination={context.destination!r}, "
        f"vehicle={context.vehicle_type.value if context.vehicle_type else None!r}, "
        f"rain={context.rain_level.value if context.rain_level else None!r}, "
        f"area={context.area!r}, pending_task={context.pending_task.value!r}, "
        f"report_location={context.report_location!r}, "
        f"report_status={context.report_status.value if context.report_status else None!r}, "
        f"report_depth_cm={context.report_depth_cm!r}.\n"
        f"TIN NHẮN MỚI: {raw_query}"
    )
    deadline = time.perf_counter() + 10.0
    provider_responded = False
    rejection_reason = "provider_unavailable"
    last_choice = "none"
    for index, choice in enumerate(choices):
        last_choice = choice
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            rejection_reason = "time_budget_exhausted"
            break
        call_budget = remaining / 2 if index == 0 and len(choices) > 1 else remaining
        try:
            response = execute_llm_request(prompt=prompt, system_prompt=SYSTEM_PROMPT,
                                           json_mode=True, model_choice=choice,
                                           groq_api_key=groq_api_key, timeout=call_budget,
                                           max_attempts=1)
        except Exception:
            # Never expose provider exceptions, which may contain request metadata.
            rejection_reason = "provider_exception"
            continue
        if response.is_fallback or not isinstance(response.json_data, dict):
            rejection_reason = getattr(response, "error", None) or "provider_invalid_json"
            continue
        provider_responded = True
        try:
            parsed = SemanticTurn.model_validate(response.json_data)
            if parsed.kind == ChatKind.ROUTE and _is_status_question(raw_query) and not context.pending:
                route_hint = StaticFallbackExtractor.extract(raw_query)
                if not (route_hint.origin and route_hint.destination):
                    raise SemanticConflict("weather_mislabeled_route")
            if (StaticFallbackExtractor.qualitative_report_status(
                    normalize_for_security(raw_query)) is not None
                    and not _is_status_question(raw_query)
                    and parsed.kind != ChatKind.REPORT):
                raise SemanticConflict("observation_mislabeled")
            allow_inherit = parsed.operation != "new" or context.pending
            if parsed.kind == ChatKind.ROUTE and (
                (parsed.origin and not _evidence(raw_query, parsed, "origin")
                 and not (allow_inherit and _matches_context_place(parsed.origin, context.origin)))
                or (parsed.destination and not _evidence(raw_query, parsed, "destination")
                    and not (allow_inherit and _matches_context_place(parsed.destination, context.destination)))
            ):
                raise SemanticConflict("place_evidence_missing")
            result = _result_from_model(raw_query, parsed, context)
            logger.info("chat_semantics provider=%s outcome=accepted latency_ms=%d",
                        choice, int((time.perf_counter() - started) * 1000))
            return replace(result, provider=choice)
        except SemanticConflict as exc:
            rejection_reason = exc.reason_code
            logger.info("chat_semantics provider=%s outcome=rejected reason=%s latency_ms=%d",
                        choice, rejection_reason, int((time.perf_counter() - started) * 1000))
            continue
        except Exception:
            rejection_reason = "schema_or_validation_error"
            continue
    logger.info("chat_semantics provider=%s outcome=%s reason=%s latency_ms=%d",
                last_choice, "uncertain" if provider_responded else "unavailable",
                rejection_reason, int((time.perf_counter() - started) * 1000))
    return ChatTurnResult(
        ChatKind.UNSUPPORTED, context,
        source="ai_uncertain" if provider_responded else "ai_unavailable",
        clarification=(
            _clarify_missing_fact(context)
            if provider_responded else
            "Trợ lý AI tạm chưa phản hồi. Bạn thử lại sau ít phút nhé."
        ),
        reason_code=rejection_reason,
    )
