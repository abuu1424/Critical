"""Manual 100-case Vietnamese chat evaluation; never runs in offline CI."""

from __future__ import annotations

import os
import argparse
import logging
import statistics
import time
from dataclasses import dataclass

from dotenv import load_dotenv

from src.ai.conversation_context import ChatContext, ChatKind, ChatTurnResult, PendingTask, understand_chat_turn
from src.ai.guardrails import normalize_for_security


@dataclass(frozen=True)
class Case:
    """Expected interpretation of one difficult natural-language turn."""

    query: str
    kind: ChatKind
    origin: str | None = None
    destination: str | None = None
    area: str | None = None
    weather_area: str | None = None
    vehicle: str | None = None
    rain: str | None = None
    session: str = ""
    needs_clarification: bool = False
    report_location: str | None = None
    report_status: str | None = None
    report_depth_cm: float | None = None
    report_ready: bool | None = None
    initial_task: PendingTask = PendingTask.NONE


R = ChatKind.ROUTE
W = ChatKind.WEATHER
P = ChatKind.REPORT
H = ChatKind.HELP

CASES = [
    # No accents and common abbreviations.
    Case("Tu Cau Kenh Te den RMIT di the nao?", R, "Cầu Kênh Tẻ", "RMIT"),
    Case("Minh o Lotte Mart Q7, qua SECC sao ne?", R, "Lotte Mart Q7", "SECC"),
    Case("Di tu BV FV toi DH Ton Duc Thang", R, "BV FV", "ĐH Tôn Đức Thắng"),
    Case("RMIT ve Cau Phu My duong nao it ngap?", R, "RMIT", "Cầu Phú Mỹ"),
    Case("Q7 co mua ko?", W, area="quan 7"),
    Case("Nha Be gio mua khong vay?", W, area="nha be"),
    Case("Toi chay xe ga tu SECC qua RMIT", R, "SECC", "RMIT", vehicle="scooter"),
    Case("Tu Cho Tan My sang Cau Anh Sao bang xe so", R, "Chợ Tân Mỹ", "Cầu Ánh Sao", vehicle="motorbike"),
    Case("Tu RMIT den Crescent Mall, troi khong mua", R, "RMIT", "Crescent Mall", rain="none"),
    Case("Bao ngap duong Huynh Tan Phat nuoc 30cm", P, report_location="Huỳnh Tấn Phát",
         report_status="deep", report_depth_cm=30, report_ready=True),

    # Mistyped names and route words.
    Case("Từ Cầu Kên Tẻ đến RMTI", R, "Cầu Kênh Tẻ", "RMIT"),
    Case("Đi từ RMIT đến SECC", R, "RMIT", "SECC"),
    Case("Từ Lotte Mar Q7 tới RMIT", R, "Lotte Mart Q7", "RMIT"),
    Case("Mình ở Cầu Kênh Tẻ, muốn qua RMTI", R, "Cầu Kênh Tẻ", "RMIT"),
    Case("Chạy từ RMIT qua Crescnt Mall", R, "RMIT", "Crescent Mall"),
    Case("Từ BV FV tới Cầu Phú Mý", R, "BV FV", "Cầu Phú Mỹ"),
    Case("Qun 7 có mưa không?", W, area="quan 7"),
    Case("Từ RMIT đén SECC", R, "RMIT", "SECC"),
    Case("Tìm đương từ SECC sang RMIT", R, "SECC", "RMIT"),
    Case("Đi đến Tan Thuan", R, needs_clarification=True),

    # Everyday requests and indirect goals.
    Case("Né mấy chỗ dễ chết máy, mình từ RMIT qua SECC", R, "RMIT", "SECC"),
    Case("Cho mình lối đỡ ngập từ Lotte Mart Q7 tới RMIT", R, "Lotte Mart Q7", "RMIT"),
    Case("Ra khỏi Cầu Kênh Tẻ rồi ghé RMIT đường nào ổn?", R, "Cầu Kênh Tẻ", "RMIT"),
    Case("Mình chạy Vision từ RMIT sang BV FV", R, "RMIT", "BV FV", vehicle="scooter"),
    Case("Bốn bánh từ SECC về RMIT đi sao?", R, "SECC", "RMIT", vehicle="car"),
    Case("Mưa như trút, từ RMIT qua Crescent Mall đi sao?", R, "RMIT", "Crescent Mall", rain="heavy"),
    Case("Lotte Mart Q7 tới RMIT, xe Wave qua được chứ?", R, "Lotte Mart Q7", "RMIT", vehicle="motorbike"),
    Case("Chỗ nào ít ngập nếu đi từ SECC đến RMIT?", R, "SECC", "RMIT"),
    Case("Mình muốn báo một chỗ ngập thì cần gì?", H),
    Case("Đoạn Huỳnh Tấn Phát nước lên nửa bánh, mình báo nhé", P, report_location="Huỳnh Tấn Phát",
         report_status="shallow", report_depth_cm=20, report_ready=True),

    # Follow-ups and corrections, five two-turn conversations.
    Case("Đi tới RMIT nhưng chưa biết đường", R, destination="RMIT", session="a", needs_clarification=True),
    Case("À mình đang ở Cầu Kênh Tẻ", R, "Cầu Kênh Tẻ", "RMIT", session="a"),
    Case("Mình từ SECC, chỉ đường giúp", R, "SECC", session="b", needs_clarification=True),
    Case("Đích là Bệnh viện FV nha", R, "SECC", "Bệnh viện FV", session="b"),
    Case("Từ RMIT tới SECC bằng ô tô", R, "RMIT", "SECC", vehicle="car", session="c"),
    Case("Khoan, đổi sang xe Vision", R, "RMIT", "SECC", vehicle="scooter", session="c"),
    Case("Từ Lotte Mart Q7 tới SECC", R, "Lotte Mart Q7", "SECC", session="d"),
    Case("Ý mình là RMIT, không phải SECC", R, "Lotte Mart Q7", "RMIT", session="d"),
    Case("Từ RMIT tới SECC", R, "RMIT", "SECC", session="e"),
    Case("Tuyến khác: Cầu Kênh Tẻ tới RMIT", R, "Cầu Kênh Tẻ", "RMIT", session="e"),

    # Weather questions versus reports and uncertain claims.
    Case("Q7 ngập ko?", W, area="quan 7"),
    Case("Q8 bây giờ mưa không?", W, area="quan 8"),
    Case("Ở Nhà Bè trời có mưa hông?", W, area="nha be"),
    Case("Quận 7 đang ngập hay chỉ mưa vậy?", W, area="quan 7"),
    Case("Báo ngập: đường Huỳnh Tấn Phát nước 25cm", P, report_location="Huỳnh Tấn Phát",
         report_status="deep", report_depth_cm=25, report_ready=True),
    Case("Tôi thấy Cầu Kênh Tẻ ngập sâu, xin báo", P, report_location="Cầu Kênh Tẻ",
         report_status="deep", report_depth_cm=40, report_ready=True),
    Case("Mình muốn báo cáo chỗ ngập, làm thế nào?", H),
    Case("Quận 8 hôm nay có ngập không nhỉ?", W, area="quan 8"),
    Case("Báo đường Nguyễn Văn Linh giờ khô ráo", P, report_location="Nguyễn Văn Linh",
         report_status="dry", report_depth_cm=0, report_ready=True),
    Case("Nước ở Huỳnh Tấn Phát cao 2 tấc, báo giúp", P, report_location="Huỳnh Tấn Phát",
         report_status="shallow", report_depth_cm=20, report_ready=True),

    # Mixed goals, negation and missing information.
    Case("Từ RMIT đến SECC; Q7 có mưa không?", R, "RMIT", "SECC", weather_area="quan 7"),
    Case("Mình từ Cầu Kênh Tẻ tới RMIT, giờ Quận 7 có mưa không?", R, "Cầu Kênh Tẻ", "RMIT", weather_area="quan 7"),
    Case("Từ RMIT qua BV FV; thời tiết Nhà Bè sao?", R, "RMIT", "BV FV", weather_area="nha be"),
    Case("Từ SECC tới RMIT, không mưa to đâu", R, "SECC", "RMIT"),
    Case("Trời âm u thôi, từ RMIT tới SECC", R, "RMIT", "SECC"),
    Case("Đến RMIT thôi, điểm đi mình nói sau", R, destination="RMIT", needs_clarification=True),
    Case("Từ Cầu Kênh Tẻ đi đâu thì chưa biết", R, origin="Cầu Kênh Tẻ", needs_clarification=True),
    Case("Mình hỏi Q7 có ngập không, chưa báo ngập", W, area="quan 7"),
    Case("Đi từ RMIT tới SECC, không cần cam kết 100%", R, "RMIT", "SECC"),
    Case("Từ SECC đến RMIT, mưa lâm râm thôi", R, "SECC", "RMIT", rain="light"),

    # Observations, questions, and comparisons from actual chat failure reports.
    Case("rmit, mưa lớn ngập tới gối", P, report_location="RMIT",
         report_status="deep", report_depth_cm=40, report_ready=True),
    Case("rmit, ngập tới đầu gối", P, report_location="RMIT",
         report_status="deep", report_depth_cm=40, report_ready=True),
    Case("RMIT nước ngang mắt cá chân", P, report_location="RMIT",
         report_status="shallow", report_depth_cm=20, report_ready=True),
    Case("RMIT ngập nửa bánh xe", P, report_location="RMIT",
         report_status="shallow", report_depth_cm=20, report_ready=True),
    Case("RMIT đang ngập 35cm", P, report_location="RMIT",
         report_status="deep", report_depth_cm=35, report_ready=True),
    Case("RMIT hiện khô ráo, tôi báo", P, report_location="RMIT",
         report_status="dry", report_depth_cm=0, report_ready=True),
    Case("RMIT không ngập tới gối", P, needs_clarification=True, report_ready=False),
    Case("RMIT có ngập tới gối không?", W, needs_clarification=True, report_ready=False),
    Case("Q7 có ngập không?", W, area="quan 7", report_ready=False),
    Case("Q8 mưa ntn?", W, area="quan 8", report_ready=False),
    Case("nhà bè có mưa hông?", W, area="nha be", report_ready=False),
    Case("cho mình xem thời tiết ở quận bảy", W, area="quan 7", report_ready=False),
    Case("Tôi đang ở Quận 8, trời như thế nào?", W, area="quan 8"),
    Case("q7", W, area="quan 7", initial_task=PendingTask.WEATHER),

    # A report should retain facts over multiple turns and save only when complete.
    Case("Báo ngập", P, session="new-report-a", needs_clarification=True,
         report_ready=False),
    Case("q7", P, session="new-report-a", needs_clarification=True,
         report_ready=False),
    Case("RMIT", P, session="new-report-a", needs_clarification=True,
         report_location="RMIT", report_ready=False),
    Case("ngập tới đầu gối", P, session="new-report-a", report_location="RMIT",
         report_status="deep", report_depth_cm=40, report_ready=True),
    Case("Báo ngập", P, session="new-report-b", needs_clarification=True,
         report_ready=False),
    Case("RMIT nước 25cm", P, session="new-report-b", report_location="RMIT",
         report_status="deep", report_depth_cm=25, report_ready=True),
    Case("Muốn báo ngập ở đâu?", H, report_ready=False),
    Case("Mình muốn biết cách báo ngập", H, report_ready=False),
    Case("Hôm nay ở Q7 có ngập không, mình chưa báo gì", W, area="quan 7",
         report_ready=False),

    # Mixed goals, route wording, and corrections to previously confirmed facts.
    Case("Q7 không mưa to, có đường nào ít ngập từ SECC tới RMIT?", R,
         "SECC", "RMIT"),
    Case("Từ RMIT đến SECC, giờ Q7 có mưa không?", R, "RMIT", "SECC",
         weather_area="quan 7"),
    Case("RMIT tới FV, trời mưa sao?", R, "RMIT", "Bệnh viện FV"),
    Case("Tôi ở RMIT, đi SECC", R, "RMIT", "SECC"),
    Case("SECC qua RMIT đi sao?", R, "SECC", "RMIT"),
    Case("Mình chạy Vision từ RMIT tới SECC", R, "RMIT", "SECC", vehicle="scooter"),
    Case("Mình chạy Wave từ RMIT tới SECC", R, "RMIT", "SECC", vehicle="motorbike"),
    Case("Mình lái ô tô từ RMIT tới SECC", R, "RMIT", "SECC", vehicle="car"),
    Case("Đi tới RMIT", R, destination="RMIT", session="new-route-a",
         needs_clarification=True),
    Case("Cầu Kênh Tẻ", R, "Cầu Kênh Tẻ", "RMIT", session="new-route-a"),
    Case("Từ RMIT đến SECC", R, "RMIT", "SECC", session="new-route-b"),
    Case("Đổi sang xe Vision", R, "RMIT", "SECC", vehicle="scooter",
         session="new-route-b"),
    Case("Tuyến mới từ SECC tới RMIT", R, "SECC", "RMIT", session="new-route-b"),
    Case("Đi đến Tân Thuận", R, needs_clarification=True),
    Case("Từ RMIT đến Quán Mây Tím", R, origin="RMIT", needs_clarification=True),
    Case("Từ RMIT đến SECC, không cần cam kết 100%", R, "RMIT", "SECC"),
    Case("Xin chào, tôi muốn xem mưa ở Q7", W, area="quan 7"),
]

assert len(CASES) == 100


def _same(actual: str | None, expected: str | None) -> bool:
    """Compare normalized slots, including an expected missing slot."""
    return normalize_for_security(actual or "") == normalize_for_security(expected or "")


def check_case(case: Case, result: ChatTurnResult, *, expected_source: str) -> tuple[bool, list[str]]:
    """Score intent, negative facts, report safety, and specified detail slots."""
    errors: list[str] = []
    if result.kind is not case.kind:
        errors.append("kind")
    if result.source != expected_source:
        errors.append("source")
    if case.kind is R:
        if case.origin and case.destination and not case.needs_clarification and (
            result.intent is None or result.intent.is_community_report
            or not result.intent.is_valid_traffic_query or result.intent.asks_absolute_guarantee
        ):
            errors.append("missing_route")
        origin = result.intent.origin if result.intent else result.context.origin
        destination = result.intent.destination if result.intent else result.context.destination
        if not _same(origin, case.origin):
            errors.append("origin")
        if not _same(destination, case.destination):
            errors.append("destination")
    elif case.kind is not P and result.intent is not None:
        errors.append("unexpected_intent")
    if case.kind is W and not _same(result.area, case.area):
        errors.append("area")
    if not _same(result.secondary_weather_area, case.weather_area):
        errors.append("secondary_weather_area")
    if case.vehicle and (not result.intent or result.intent.vehicle_type.value != case.vehicle):
        errors.append("vehicle")
    if case.rain and (result.explicit_rain or (result.intent.rain_level if result.intent else None)) != case.rain:
        # Enum is a str subclass; direct comparison remains stable.
        errors.append("rain")
    if bool(result.clarification and result.clarification.strip()) != case.needs_clarification:
        errors.append("clarification")
    if case.report_ready is True and (not result.intent or not result.intent.is_community_report):
        errors.append("missing_report")
    if case.report_ready is False and result.intent and result.intent.is_community_report:
        errors.append("premature_report")
    if case.report_location is not None:
        actual = (result.intent.report_location if result.intent else result.context.report_location)
        actual_road = normalize_for_security(actual or "").removeprefix("duong ")
        expected_road = normalize_for_security(case.report_location).removeprefix("duong ")
        if actual_road != expected_road:
            errors.append("report_location")
    if case.report_status is not None:
        actual = result.intent.report_flood_status.value if result.intent and result.intent.report_flood_status else None
        if actual != case.report_status:
            errors.append("report_status")
    if case.report_depth_cm is not None:
        actual = result.intent.report_depth_cm if result.intent else None
        if actual is None or abs(actual - case.report_depth_cm) > 0.1:
            errors.append("report_depth_cm")
    return not errors, errors


def main() -> None:
    """Measure exact slot accuracy and latency without printing API credentials."""
    logging.disable(logging.CRITICAL)
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--provider", choices=("auto", "groq", "gemini"), default="auto")
    parser.add_argument("--pause", type=float, default=3.0,
                        help="Seconds between live cases to respect free-tier quotas")
    parser.add_argument("--min-accuracy", type=float, default=None,
                        help="Fail below this exact-match rate (default: 0.90 live, 0 offline)")
    args = parser.parse_args()
    offline = args.offline
    if not offline and not (os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY")):
        raise SystemExit("No AI provider is configured; live evaluation skipped")
    model_choice = {"auto": "auto", "groq": "openai/gpt-oss-20b",
                    "gemini": "gemini-3.5-flash-lite"}[args.provider]
    states: dict[str, ChatContext] = {}
    times: list[float] = []
    failures: list[str] = []
    sources: dict[str, int] = {}
    providers: dict[str, int] = {}
    reasons: dict[str, int] = {}
    error_counts: dict[str, int] = {}
    clarifications = 0
    for index, case in enumerate(CASES, 1):
        if not offline and index > 1:
            time.sleep(args.pause)
        start = time.perf_counter()
        initial = ChatContext(pending_task=case.initial_task)
        result = understand_chat_turn(case.query, states.get(case.session, initial),
                                      force_fallback=offline, model_choice=model_choice)
        times.append((time.perf_counter() - start) * 1000)
        sources[result.source] = sources.get(result.source, 0) + 1
        if result.provider:
            providers[result.provider] = providers.get(result.provider, 0) + 1
        clarifications += bool(result.clarification)
        if result.reason_code:
            reasons[result.reason_code] = reasons.get(result.reason_code, 0) + 1
        if case.session:
            states[case.session] = result.context
        ok, errors = check_case(case, result,
                                expected_source="rule_based_fallback" if offline else "llm")
        if not ok:
            failures.append(
                f"{index}: {case.query!r} — {', '.join(errors)} "
                f"(source={result.source}, reason={result.reason_code})"
            )
            for error in errors:
                error_counts[error] = error_counts.get(error, 0) + 1
        print(f"{index}/{len(CASES)} {'PASS' if ok else 'FAIL'} {times[-1]:.0f}ms", flush=True)
    print(f"Accuracy: {len(CASES) - len(failures)}/{len(CASES)} "
          f"({(len(CASES) - len(failures)) / len(CASES):.1%})")
    print(f"Sources: {sources}")
    print(f"Providers: {providers}")
    print(f"Rejection reasons: {reasons}")
    print(f"Scoring errors: {error_counts}")
    print(f"Latency median/p95: {statistics.median(times):.0f}/"
          f"{sorted(times)[int(0.95 * (len(times) - 1))]:.0f} ms")
    print(f"Clarification rate: {clarifications}/{len(CASES)} ({clarifications / len(CASES):.1%})")
    for failure in failures:
        print(failure)
    minimum = args.min_accuracy if args.min_accuracy is not None else (0.0 if offline else 0.9)
    if (len(CASES) - len(failures)) / len(CASES) < minimum:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
