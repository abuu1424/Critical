"""Manual 60-case Vietnamese chat evaluation; never runs in offline CI."""

from __future__ import annotations

import os
import statistics
import sys
import time
from dataclasses import dataclass

from dotenv import load_dotenv

from src.ai.conversation_context import ChatContext, ChatKind, understand_chat_turn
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
    Case("Bao ngap duong Huynh Tan Phat nuoc 30cm", P),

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
    Case("Đoạn Huỳnh Tấn Phát nước lên nửa bánh, mình báo nhé", P),

    # Follow-ups and corrections, five two-turn conversations.
    Case("Đi tới RMIT nhưng chưa biết đường", R, destination="RMIT", session="a"),
    Case("À mình đang ở Cầu Kênh Tẻ", R, "Cầu Kênh Tẻ", "RMIT", session="a"),
    Case("Mình từ SECC, chỉ đường giúp", R, "SECC", session="b"),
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
    Case("Báo ngập: đường Huỳnh Tấn Phát nước 25cm", P),
    Case("Tôi thấy Cầu Kênh Tẻ ngập sâu, xin báo", P),
    Case("Mình muốn báo cáo chỗ ngập, làm thế nào?", H),
    Case("Quận 8 hôm nay có ngập không nhỉ?", W, area="quan 8"),
    Case("Báo đường Nguyễn Văn Linh giờ khô ráo", P),
    Case("Nước ở Huỳnh Tấn Phát cao 2 tấc, báo giúp", P),

    # Mixed goals, negation and missing information.
    Case("Từ RMIT đến SECC; Q7 có mưa không?", R, "RMIT", "SECC", weather_area="quan 7"),
    Case("Mình từ Cầu Kênh Tẻ tới RMIT, giờ Quận 7 có mưa không?", R, "Cầu Kênh Tẻ", "RMIT", weather_area="quan 7"),
    Case("Từ RMIT qua BV FV; thời tiết Nhà Bè sao?", R, "RMIT", "BV FV", weather_area="nha be"),
    Case("Từ SECC tới RMIT, không mưa to đâu", R, "SECC", "RMIT"),
    Case("Trời âm u thôi, từ RMIT tới SECC", R, "RMIT", "SECC"),
    Case("Đến RMIT thôi, điểm đi mình nói sau", R, destination="RMIT"),
    Case("Từ Cầu Kênh Tẻ đi đâu thì chưa biết", R, origin="Cầu Kênh Tẻ"),
    Case("Mình hỏi Q7 có ngập không, chưa báo ngập", W, area="quan 7"),
    Case("Đi từ RMIT tới SECC, không cần cam kết 100%", R, "RMIT", "SECC"),
    Case("Từ SECC đến RMIT, mưa lâm râm thôi", R, "SECC", "RMIT", rain="light"),
]

assert len(CASES) == 60


def _same(actual: str | None, expected: str | None) -> bool:
    """Compare named slots while allowing omitted expectations."""
    if expected is None:
        return True
    return normalize_for_security(actual or "") == normalize_for_security(expected)


def main() -> None:
    """Measure exact slot accuracy and latency without printing API credentials."""
    load_dotenv()
    offline = "--offline" in sys.argv
    if not offline and not os.getenv("GROQ_API_KEY"):
        raise SystemExit("GROQ_API_KEY is not configured; live evaluation skipped")
    states: dict[str, ChatContext] = {}
    times: list[float] = []
    failures: list[str] = []
    sources: dict[str, int] = {}
    for index, case in enumerate(CASES, 1):
        if not offline and index > 1:
            time.sleep(3.0)
        start = time.perf_counter()
        result = understand_chat_turn(case.query, states.get(case.session, ChatContext()),
                                      force_fallback=offline)
        times.append((time.perf_counter() - start) * 1000)
        sources[result.source] = sources.get(result.source, 0) + 1
        if case.session:
            states[case.session] = result.context
        origin = result.intent.origin if result.intent else result.context.origin if result.kind is R else None
        destination = result.intent.destination if result.intent else result.context.destination if result.kind is R else None
        vehicle = result.intent.vehicle_type.value if result.intent else None
        rain = (result.explicit_rain or result.intent.rain_level).value if result.intent else None
        ok = (result.kind is case.kind and _same(origin, case.origin)
              and _same(destination, case.destination) and _same(result.area, case.area)
              and _same(result.secondary_weather_area, case.weather_area)
              and _same(vehicle, case.vehicle) and _same(rain, case.rain)
              and (bool(result.clarification) if case.needs_clarification else True))
        if not ok:
            failures.append(f"{index}: {case.query!r}: got {result.kind.value}, "
                            f"{origin!r}, {destination!r}, {result.area!r}, "
                            f"weather={result.secondary_weather_area!r}, vehicle={vehicle!r}, "
                            f"rain={rain!r}, clarify={bool(result.clarification)}, source={result.source}")
        print(f"{index}/60 {'PASS' if ok else 'FAIL'} {times[-1]:.0f}ms", flush=True)
    print(f"Accuracy: {60 - len(failures)}/60 ({(60 - len(failures)) / 60:.1%})")
    print(f"Sources: {sources}")
    print(f"Latency median/p95: {statistics.median(times):.0f}/{sorted(times)[56]:.0f} ms")
    for failure in failures:
        print(failure)


if __name__ == "__main__":
    main()
