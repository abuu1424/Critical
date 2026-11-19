"""The live chat benchmark must count invented or omitted facts as failures."""

from src.ai.conversation_context import ChatContext, ChatKind, ChatTurnResult
from src.schemas.pipeline_schemas import ExtractedIntent, FloodReportStatus
from tests.live_natural_chat_eval import Case, check_case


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
