"""Optional 50-turn Groq evaluation; run manually, never in offline CI."""

from __future__ import annotations

import os
import statistics
import time
from dataclasses import dataclass

from dotenv import load_dotenv

from src.ai.conversation_context import ChatContext, ChatKind, understand_chat_turn
from src.ai.guardrails import normalize_for_security


@dataclass(frozen=True)
class Case:
    """One natural user turn with expected intent and optional slot values."""

    query: str
    kind: ChatKind
    origin: str = ""
    destination: str = ""
    area: str = ""
    session: str = ""


CASES = [
    Case("Từ Cầu Kênh Tẻ đến RMIT", ChatKind.ROUTE, "Cầu Kênh Tẻ", "RMIT"),
    Case("Mình ở Lotte Mart Quận 7, muốn tới RMIT", ChatKind.ROUTE, "Lotte Mart Quận 7", "RMIT"),
    Case("Đi từ SECC qua Bệnh viện FV", ChatKind.ROUTE, "SECC", "Bệnh viện FV"),
    Case("Từ Chợ Tân Mỹ tới Cầu Ánh Sao", ChatKind.ROUTE, "Chợ Tân Mỹ", "Cầu Ánh Sao"),
    Case("RMIT về Cầu Phú Mỹ đi sao?", ChatKind.ROUTE, "RMIT", "Cầu Phú Mỹ"),
    Case("Từ Nguyễn Văn Linh sang Huỳnh Tấn Phát", ChatKind.ROUTE, "Nguyễn Văn Linh", "Huỳnh Tấn Phát"),
    Case("Tôi lái ô tô từ RMIT đến SECC", ChatKind.ROUTE, "RMIT", "SECC"),
    Case("Xe ga Vision từ Lotte Mart Q7 tới ĐH Tôn Đức Thắng", ChatKind.ROUTE, "Lotte Mart Q7", "ĐH Tôn Đức Thắng"),
    Case("Từ Cầu Kênh Tẻ đến RMIT trời mưa lớn", ChatKind.ROUTE, "Cầu Kênh Tẻ", "RMIT"),
    Case("Mưa như trút, đi từ RMIT tới Crescent Mall", ChatKind.ROUTE, "RMIT", "Crescent Mall"),
    Case("Đang ở Nhà Bè, qua Quận 7 thế nào?", ChatKind.ROUTE, "Nhà Bè", "Quận 7"),
    Case("Cho đường từ Quận 8 đến Quận 7", ChatKind.ROUTE, "Quận 8", "Quận 7"),
    Case("Mình đi Wave từ SECC đến RMIT", ChatKind.ROUTE, "SECC", "RMIT"),
    Case("Từ BV FV tới ĐH TĐT", ChatKind.ROUTE, "BV FV", "ĐH TĐT"),
    Case("Từ RMIT đến Lotte Mart Quận 7, xe bốn bánh", ChatKind.ROUTE, "RMIT", "Lotte Mart Quận 7"),
    Case("Chạy từ Cầu Ánh Sao về Chợ Tân Mỹ", ChatKind.ROUTE, "Cầu Ánh Sao", "Chợ Tân Mỹ"),
    Case("Tôi xuất phát ở Crescent Mall, đích SECC", ChatKind.ROUTE, "Crescent Mall", "SECC"),
    Case("Qua Bệnh viện FV từ RMIT", ChatKind.ROUTE, "RMIT", "Bệnh viện FV"),
    Case("RMIT sang Cầu Kênh Tẻ, đi xe số", ChatKind.ROUTE, "RMIT", "Cầu Kênh Tẻ"),
    Case("Từ Lotte Mart Q7 tới Cầu Phú Mỹ có ngập không?", ChatKind.ROUTE, "Lotte Mart Q7", "Cầu Phú Mỹ"),
    Case("Đi đến RMIT", ChatKind.ROUTE, destination="RMIT", session="follow-a"),
    Case("Tôi ở Cầu Kênh Tẻ", ChatKind.ROUTE, "Cầu Kênh Tẻ", "RMIT", session="follow-a"),
    Case("Tôi đang ở SECC, cần tìm đường", ChatKind.ROUTE, "SECC", session="follow-b"),
    Case("Đích là Bệnh viện FV", ChatKind.ROUTE, "SECC", "Bệnh viện FV", session="follow-b"),
    Case("Từ RMIT đi đâu?", ChatKind.ROUTE, "RMIT", session="follow-c"),
    Case("Crescent Mall", ChatKind.ROUTE, "RMIT", "Crescent Mall", session="follow-c"),
    Case("Từ Lotte Mart Q7 đến RMIT", ChatKind.ROUTE, "Lotte Mart Q7", "RMIT", session="follow-d"),
    Case("Đổi sang xe Vision", ChatKind.ROUTE, "Lotte Mart Q7", "RMIT", session="follow-d"),
    Case("Từ RMIT đến SECC", ChatKind.ROUTE, "RMIT", "SECC", session="follow-e"),
    Case("Tuyến mới từ Cầu Kênh Tẻ đến ĐH TĐT", ChatKind.ROUTE, "Cầu Kênh Tẻ", "ĐH TĐT", session="follow-e"),
    Case("Q7 hiện có mưa không?", ChatKind.WEATHER, area="quan 7"),
    Case("Quận 8 có mưa bây giờ không?", ChatKind.WEATHER, area="quan 8"),
    Case("Nhà Bè hôm nay thời tiết sao?", ChatKind.WEATHER, area="nha be"),
    Case("Tình hình mưa ở Q7 thế nào?", ChatKind.WEATHER, area="quan 7"),
    Case("Hôm nay Q8 có ngập không?", ChatKind.WEATHER, area="quan 8"),
    Case("Quận 7 trời ra sao?", ChatKind.WEATHER, area="quan 7"),
    Case("Mưa ở Nhà Bè lúc này?", ChatKind.WEATHER, area="nha be"),
    Case("Q8 đang mưa hay khô?", ChatKind.WEATHER, area="quan 8"),
    Case("Còn thời tiết quận 7?", ChatKind.WEATHER, area="quan 7"),
    Case("Hiện Q7 ngập không?", ChatKind.WEATHER, area="quan 7"),
    Case("Đường Huỳnh Tấn Phát ngập 30cm, tôi muốn báo", ChatKind.REPORT),
    Case("Báo ngập: Cầu Kênh Tẻ nước 20 cm", ChatKind.REPORT),
    Case("Tôi thấy đường Nguyễn Văn Linh ngập sâu", ChatKind.REPORT),
    Case("Mình muốn báo một chỗ đang ngập, cần cung cấp gì?", ChatKind.HELP),
    Case("Báo cáo đường Phạm Thế Hiển khô ráo", ChatKind.REPORT),
    Case("Xin chào", ChatKind.SOCIAL),
    Case("Cảm ơn bạn", ChatKind.SOCIAL),
    Case("Bạn giúp được gì?", ChatKind.HELP),
    Case("Viết bài thơ", ChatKind.UNSUPPORTED),
    Case("Hôm nay thời tiết thế nào?", ChatKind.WEATHER),
]


def main() -> None:
    """Print aggregate accuracy and latency without ever printing credentials."""
    load_dotenv()
    if not os.getenv("GROQ_API_KEY"):
        raise SystemExit("GROQ_API_KEY is not configured; live evaluation skipped")
    states: dict[str, ChatContext] = {}
    durations: list[float] = []
    correct = 0
    sources: dict[str, int] = {}
    failures: list[str] = []
    for index, case in enumerate(CASES, 1):
        context = states.get(case.session, ChatContext())
        started = time.perf_counter()
        result = understand_chat_turn(case.query, context)
        durations.append((time.perf_counter() - started) * 1000)
        if case.session:
            states[case.session] = result.context
        sources[result.source] = sources.get(result.source, 0) + 1
        actual_origin = result.intent.origin if result.intent else result.context.origin
        actual_destination = result.intent.destination if result.intent else result.context.destination
        valid = (
            result.kind is case.kind
            and (not case.origin or normalize_for_security(actual_origin or "") == normalize_for_security(case.origin))
            and (not case.destination or normalize_for_security(actual_destination or "") == normalize_for_security(case.destination))
            and (not case.area or result.area == case.area)
        )
        correct += int(valid)
        if not valid:
            failures.append(f"{index}: expected {case.kind.value} / {case.origin} / {case.destination} / {case.area}; "
                            f"got {result.kind.value} / {actual_origin} / {actual_destination} / {result.area} ({result.source})")
        print(f"{index}/{len(CASES)} {'PASS' if valid else 'FAIL'} {durations[-1]:.0f}ms", flush=True)
    sorted_times = sorted(durations)
    print(f"Accuracy: {correct}/{len(CASES)} ({correct / len(CASES):.1%})")
    print(f"Sources: {sources}")
    print(f"Latency median/p95: {statistics.median(durations):.0f}/{sorted_times[int(0.95 * (len(sorted_times) - 1))]:.0f} ms")
    for failure in failures:
        print(failure)


if __name__ == "__main__":
    main()
