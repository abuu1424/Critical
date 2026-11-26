"""The live chat benchmark must count invented or omitted facts as failures."""

from src.ai.conversation_context import ChatContext, ChatKind, ChatTurnResult
from src.schemas.pipeline_schemas import ExtractedIntent, FloodReportStatus
from tests.live_natural_chat_eval import CASES, Case, check_case


def test_unexpected_route_origin_fails_even_when_destination_matches() -> None:
    case = Case("Đi tới RMIT", ChatKind.ROUTE, destination="RMIT")
    result = ChatTurnResult(ChatKind.ROUTE, ChatContext(origin="SECC", destination="RMIT"),
                            source="llm")
    assert not check_case(case, result, expected_source="llm")[0]


def test_wrong_report_location_and_depth_fail() -> None:
    case = Case("RMIT ngập tới gối", ChatKind.REPORT,
                report_location="RMIT", report_depth_cm=40.0)
    result = ChatTurnResult(ChatKind.REPORT, ChatContext(),
                            intent=ExtractedIntent(is_community_report=True,
                                report_location="SECC", report_flood_status=FloodReportStatus.DEEP,
                                report_depth_cm=60.0), source="llm")
    assert not check_case(case, result, expected_source="llm")[0]


def test_static_result_does_not_pass_live_ai_evaluation() -> None:
    case = Case("Q7 có mưa không?", ChatKind.WEATHER, area="quan 7")
    result = ChatTurnResult(ChatKind.WEATHER, ChatContext(area="quan 7"),
                            area="quan 7", source="rule_based_fallback")
    assert not check_case(case, result, expected_source="llm")[0]


def test_unrequested_report_cannot_pass_as_weather() -> None:
    case = Case("Q7 ngập không?", ChatKind.WEATHER, area="quan 7")
    result = ChatTurnResult(ChatKind.WEATHER, ChatContext(area="quan 7"),
                            intent=ExtractedIntent(is_community_report=True,
                                report_location="Quận 7", report_flood_status=FloodReportStatus.SHALLOW),
                            area="quan 7", source="llm")
    assert not check_case(case, result, expected_source="llm")[0]


def test_weather_cannot_pass_with_an_unrequested_route_intent() -> None:
    case = Case("Q7 có mưa không?", ChatKind.WEATHER, area="quan 7")
    result = ChatTurnResult(ChatKind.WEATHER, ChatContext(area="quan 7"),
                            intent=ExtractedIntent(origin="RMIT", destination="SECC"),
                            area="quan 7", source="llm")
    assert not check_case(case, result, expected_source="llm")[0]


def test_complete_corpus_route_requires_an_actionable_intent() -> None:
    case = next(case for case in CASES if case.query == "Tu Cau Kenh Te den RMIT di the nao?")
    result = ChatTurnResult(
        ChatKind.ROUTE, ChatContext(origin="Cầu Kênh Tẻ", destination="RMIT"), source="llm",
    )

    assert not check_case(case, result, expected_source="llm")[0]


def test_complete_route_cannot_pass_with_unnecessary_clarification() -> None:
    case = Case("Từ RMIT đến SECC", ChatKind.ROUTE, origin="RMIT", destination="SECC")
    result = ChatTurnResult(
        ChatKind.ROUTE,
        ChatContext(origin="RMIT", destination="SECC"),
        intent=ExtractedIntent(origin="RMIT", destination="SECC"),
        clarification="Bạn muốn đi từ đâu?",
        source="llm",
    )

    assert not check_case(case, result, expected_source="llm")[0]


def test_complete_corpus_report_requires_the_observed_facts() -> None:
    case = next(case for case in CASES if case.query == "Bao ngap duong Huynh Tan Phat nuoc 30cm")
    result = ChatTurnResult(ChatKind.REPORT, ChatContext(), source="llm")

    assert not check_case(case, result, expected_source="llm")[0]


def test_complete_corpus_report_accepts_the_same_road_with_its_prefix() -> None:
    case = next(case for case in CASES if case.query == "Bao ngap duong Huynh Tan Phat nuoc 30cm")
    result = ChatTurnResult(
        ChatKind.REPORT,
        ChatContext(),
        intent=ExtractedIntent(
            is_community_report=True, report_location="Đường Huỳnh Tấn Phát", report_depth_cm=30,
        ),
        source="llm",
    )

    assert check_case(case, result, expected_source="llm") == (True, [])


def test_every_corpus_report_declares_readiness_and_complete_facts() -> None:
    for case in CASES:
        if case.kind is ChatKind.REPORT:
            assert case.report_ready is not None, case.query
        if case.report_ready:
            assert case.report_location and case.report_status and case.report_depth_cm is not None, case.query
