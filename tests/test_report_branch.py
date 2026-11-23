"""
tests/test_report_branch.py
Bo kiem thu tu dong cho hop dong du lieu nhanh REPORT (bao cao ngap cong dong):
1. FloodReportStatus / FloodReport: chuan hoa cheo giua muc do ngap va do sau (cm).
2. ExtractedIntent: 3 field report luon nhat quan khi is_community_report = true.
3. Parity giua SYSTEM_PROMPT cua LLM va Pydantic schema (khong de prompt lech schema).
4. Fallback Regex: boc tach vi tri + do sau tu cau tieng Viet tu nhien.
5. Tich hop Router 5 nhanh va cau tra loi tieng Viet cua ResponseGenerator.

Tac gia: Phan Dinh Quoc (AI, Schemas & QA) - Task Thu Hai, Tuan 2.
"""

import pytest
from pydantic import ValidationError

from src.ai.fallback_rules import StaticFallbackExtractor, generate_response_fallback
from src.ai.intent_extractor import GeminiIntentExtractor
from src.deterministic.router import DeterministicRouter
from src.schemas.pipeline_schemas import (
    AI_EXTRACTABLE_FIELDS,
    MAX_REPORT_DEPTH_CM,
    ExtractedIntent,
    FloodReport,
    FloodReportStatus,
    RainLevel,
    RouteBranch,
    RoutingDecision,
    VehicleType,
)


# =====================================================================
# 1. FLOOD REPORT STATUS & FLOOD REPORT SCHEMA
# =====================================================================

@pytest.mark.parametrize(
    ("depth_cm", "expected"),
    [
        (0.0, FloodReportStatus.DRY),
        (0.5, FloodReportStatus.SHALLOW),
        (15.0, FloodReportStatus.SHALLOW),
        (20.0, FloodReportStatus.SHALLOW),      # bien tren cua "ngap nua banh"
        (20.1, FloodReportStatus.DEEP),
        (35.0, FloodReportStatus.DEEP),
        (MAX_REPORT_DEPTH_CM, FloodReportStatus.DEEP),
    ],
)
def test_flood_report_status_from_depth_bands(depth_cm, expected):
    """Phan loai dry/shallow/deep theo do sau, kiem tra ca cac gia tri bien."""
    assert FloodReportStatus.from_depth_cm(depth_cm) == expected


def test_flood_report_status_default_depths():
    """Moi muc do ngap co mot do sau dai dien on dinh (khong doi theo thoi gian)."""
    assert FloodReportStatus.DRY.default_depth_cm == 0.0
    assert FloodReportStatus.SHALLOW.default_depth_cm == 20.0
    assert FloodReportStatus.DEEP.default_depth_cm == 40.0


def test_flood_report_derives_status_from_depth():
    """Khi co so do do duoc, do sau la nguon su that de suy ra muc do ngap."""
    report = FloodReport(location_name="Le Van Luong", water_depth_cm=35)

    assert report.water_depth_cm == 35.0
    assert report.status == FloodReportStatus.DEEP


def test_flood_report_fills_depth_from_status():
    """Khi nguoi dung chi mo ta bang loi, dien do sau dai dien cua muc do."""
    report = FloodReport(location_name="Huynh Tan Phat", status=FloodReportStatus.SHALLOW)

    assert report.status == FloodReportStatus.SHALLOW
    assert report.water_depth_cm == 20.0


def test_flood_report_accepts_ai_alias_field_names():
    """Cho phep dung alias tu prompt LLM: report_location / report_flood_status / report_depth_cm."""
    report = FloodReport.model_validate(
        {
            "location_name": "Nguyen Huu Tho",
            "report_flood_status": "deep",
            "report_depth_cm": "30,5",
        }
    )

    assert report.status == FloodReportStatus.DEEP
    assert report.water_depth_cm == 30.5


@pytest.mark.parametrize(
    "payload",
    [
        {"location_name": "A", "water_depth_cm": 10},                 # ten qua ngan
        {"location_name": "Huynh Tan Phat", "water_depth_cm": 201},   # vuot 200cm
        {"location_name": "Huynh Tan Phat", "water_depth_cm": -1},    # do sau am
    ],
)
def test_flood_report_rejects_invalid_payload(payload):
    """Du lieu bao cao vo ly phai bi chan ngay tai schema, khong xuong pipeline."""
    with pytest.raises(ValidationError):
        FloodReport.model_validate(payload)


# =====================================================================
# 2. EXTRACTED INTENT: 3 FIELD REPORT LUON NHAT QUAN
# =====================================================================

def test_extracted_intent_derives_report_status_from_depth():
    intent = ExtractedIntent(
        is_community_report=True,
        report_location="Le Van Luong",
        report_depth_cm=35,
    )

    assert intent.report_depth_cm == 35.0
    assert intent.report_flood_status == FloodReportStatus.DEEP


def test_extracted_intent_fills_depth_from_report_status():
    """Tuong thich nguoc: code cu chi truyen report_flood_status dang string."""
    intent = ExtractedIntent(
        is_community_report=True,
        report_location="Huynh Tan Phat",
        report_flood_status="shallow",
    )

    assert intent.report_flood_status == FloodReportStatus.SHALLOW
    assert intent.report_depth_cm == 20.0


@pytest.mark.parametrize("fields", [{"report_depth_cm": 500}, {"report_flood_status": "flooded"}])
def test_extracted_intent_rejects_invalid_report(fields):
    with pytest.raises(ValidationError):
        ExtractedIntent(is_community_report=True, report_location="Huynh Tan Phat", **fields)


def test_extracted_intent_does_not_touch_normal_route_query():
    """Cau hoi tim duong thong thuong khong bi gan du lieu bao cao ngap."""
    intent = ExtractedIntent(
        origin="Lotte Mart Q7",
        destination="RMIT",
        report_depth_cm=35,
        report_flood_status="deep",
    )

    assert intent.report_flood_status is None
    assert intent.report_depth_cm is None


# =====================================================================
# 3. PARITY: PROMPT CUA LLM PHAI KHOP SCHEMA
# =====================================================================

def test_prompt_declares_every_ai_extractable_field():
    """Moi field LLM duoc phep dien phai xuat hien trong SYSTEM_PROMPT."""
    prompt = GeminiIntentExtractor.SYSTEM_PROMPT
    missing = [field for field in sorted(AI_EXTRACTABLE_FIELDS) if f'"{field}"' not in prompt]

    assert not missing, f"SYSTEM_PROMPT thieu field: {missing}"


def test_prompt_declares_every_enum_value():
    """Moi gia tri enum ma LLM duoc tra ve phai xuat hien trong prompt."""
    prompt = GeminiIntentExtractor.SYSTEM_PROMPT
    expected_values = (
        [level.value for level in RainLevel]
        + [vehicle.value for vehicle in VehicleType]
        + [status.value for status in FloodReportStatus]
    )

    missing = [value for value in expected_values if f'"{value}"' not in prompt]
    assert not missing, f"SYSTEM_PROMPT thieu gia tri enum: {missing}"


def test_ai_extractable_fields_are_real_schema_fields():
    """Tap field cho LLM khong duoc phep chua field khong ton tai trong schema."""
    schema_fields = set(ExtractedIntent.model_fields)
    assert AI_EXTRACTABLE_FIELDS.issubset(schema_fields)


def test_prompt_contains_report_disambiguation_rule():
    """Prompt phai phan biet ro bao cao ngap vs hoi duong (tranh nham nhanh REPORT)."""
    prompt = GeminiIntentExtractor.SYSTEM_PROMPT.lower()

    assert "is_community_report" in prompt
    assert "diem di" in prompt and "diem den" in prompt
    assert "report_depth_cm" in prompt
    assert "khong tu tinh duong" in prompt


# =====================================================================
# 4. FALLBACK REGEX: BOC TACH VI TRI + DO SAU
# =====================================================================

@pytest.mark.parametrize(
    ("query", "expected_location", "expected_status", "expected_depth_cm"),
    [
        (
            "Bao ngap: duong Huynh Tan Phat ngap nua banh xe may!",
            "Huỳnh Tấn Phát",
            FloodReportStatus.SHALLOW,
            20.0,
        ),
        (
            "Duong Le Van Luong ngap 35cm, xe ga chet may hang loat",
            "Lê Văn Lương",
            FloodReportStatus.DEEP,
            35.0,
        ),
        ("Nguyen Huu Tho ngap 0.3m", "Nguyễn Hữu Thọ", FloodReportStatus.DEEP, 30.0),
        ("Ngap 2 tac o Pham The Hien", "Phạm Thế Hiển", FloodReportStatus.SHALLOW, 20.0),
        ("Ngap 1m5 tren duong Tran Xuan Soan", "Trần Xuân Soạn", FloodReportStatus.DEEP, 150.0),
        ("Bao cao: duong Nguyen Huu Tho da rut het nuoc", "Nguyễn Hữu Thọ", FloodReportStatus.DRY, 0.0),
        ("Bao ngap Huynh Tan Phat", "Huỳnh Tấn Phát", FloodReportStatus.SHALLOW, 20.0),
    ],
)
def test_fallback_extracts_report_location_and_depth(
    query, expected_location, expected_status, expected_depth_cm
):
    intent = StaticFallbackExtractor.extract(query)

    assert intent.is_community_report is True
    assert intent.report_location == expected_location
    assert intent.report_flood_status == expected_status
    assert intent.report_depth_cm == expected_depth_cm


@pytest.mark.parametrize(("query", "status", "depth_cm"), [
    ("RMIT, ngập tới đầu gối", FloodReportStatus.DEEP, 40.0),
    ("rmit, mưa lớn ngập tới gối", FloodReportStatus.DEEP, 40.0),
    ("RMIT nước lên ngang gối, trời đang mưa", FloodReportStatus.DEEP, 40.0),
    ("RMIT nước ngập đến đầu gối", FloodReportStatus.DEEP, 40.0),
    ("RMIT nước ngang bắp chân", FloodReportStatus.DEEP, 40.0),
    ("RMIT nước tới mắt cá chân", FloodReportStatus.SHALLOW, 20.0),
    ("RMIT ngập nửa bánh xe", FloodReportStatus.SHALLOW, 20.0),
    ("RMIT ngập nửa bánh xe máy", FloodReportStatus.SHALLOW, 20.0),
    ("RMIT ngập nửa bánh ô tô", FloodReportStatus.DEEP, 40.0),
])
def test_fallback_understands_everyday_flood_comparisons(query, status, depth_cm):
    """Body and wheel comparisons use labeled representative model depths."""
    intent = StaticFallbackExtractor.extract(query)
    assert intent.is_community_report is True
    assert intent.report_location == "RMIT"
    assert intent.report_flood_status is status
    assert intent.report_depth_cm == depth_cm
    assert intent.report_depth_source == "representative"


def test_route_with_depth_comparison_stays_a_route():
    for query in (
        "Từ RMIT đến SECC đường ngập tới đầu gối đi sao?",
        "Từ RMIT tới SECC, đường ngập tới gối",
    ):
        intent = StaticFallbackExtractor.extract(query)
        assert intent.is_community_report is False
        assert intent.origin == "RMIT"
        assert intent.destination == "SECC"


@pytest.mark.parametrize("query", [
    "RMIT có ngập tới gối không?",
    "RMIT không ngập tới gối",
    "RMIT có ngập nửa bánh xe không?",
])
def test_depth_question_or_negation_is_not_saved_as_observation(query):
    """Questions and negated comparisons cannot become community reports."""
    intent = StaticFallbackExtractor.extract(query)
    assert intent.is_community_report is False


def test_fallback_ignores_out_of_range_depth():
    """
    So lieu > 200cm bi bo qua (khong tin cay), nhung bao cao van duoc ghi nhan
    va do sau duoc dien theo muc do ngap suy ra tu cau chu.
    """
    intent = StaticFallbackExtractor.extract("Bao ngap: duong Huynh Tan Phat ngap 500cm")

    assert intent.is_community_report is True
    assert intent.report_flood_status == FloodReportStatus.SHALLOW
    assert intent.report_depth_cm == FloodReportStatus.SHALLOW.default_depth_cm


@pytest.mark.parametrize(
    "query",
    [
        "Mua to qua, tu Lotte Mart Q7 den RMIT di xe Vision co bi ngap khong?",
        "Tim duong tu Lotte Mart den RMIT tranh doan ngap sau",
        "Toi di xe Wave tu Ton Duc Thang sang Nha Be troi mua nho",
    ],
)
def test_fallback_route_query_is_not_a_flood_report(query):
    """Cau hoi tim duong co tu 'ngap' khong duoc nham thanh bao cao cong dong."""
    intent = StaticFallbackExtractor.extract(query)

    assert intent.is_community_report is False
    assert intent.report_location is None
    assert intent.report_depth_cm is None


# =====================================================================
# 5. TICH HOP ROUTER + RESPONSE GENERATOR
# =====================================================================

@pytest.fixture
def router():
    return DeterministicRouter()


def test_router_accepts_flood_report_with_depth(router):
    intent = StaticFallbackExtractor.extract("Duong Le Van Luong ngap 35cm, xe ga chet may")
    decision = router.route(intent)

    assert decision.branch == RouteBranch.REPORT
    assert decision.reason_code == "COMMUNITY_FLOOD_REPORT_ACCEPTED"
    assert decision.report_data is not None
    assert decision.report_data["location_name"] == "Lê Văn Lương"
    assert decision.report_data["flood_status"] == "deep"
    assert isinstance(decision.report_data["flood_status"], str)
    assert decision.report_data["water_depth_cm"] == 35.0

    # Do sau phai di xuyen qua cau tra loi tieng Viet cho nguoi dung
    answer = generate_response_fallback(decision)
    assert "35 cm" in answer
    assert "ngập sâu" in answer


def test_router_rejects_report_location_too_short(router):
    """Vi tri bao cao chi 1 ky tu khong du de dinh vi -> hoi lai thay vi crash schema."""
    intent = ExtractedIntent(
        is_community_report=True,
        report_location="A",
        report_flood_status="deep",
    )
    decision = router.route(intent)

    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "MISSING_REPORT_LOCATION"


def test_router_asks_for_location_when_report_has_no_place(router):
    intent = StaticFallbackExtractor.extract("Bao cao: het ngap roi, duong kho rao")
    decision = router.route(intent)

    assert decision.branch == RouteBranch.CLARIFY
    assert decision.reason_code == "MISSING_REPORT_LOCATION"


def test_response_fallback_shows_depth_and_status():
    decision = RoutingDecision(
        branch=RouteBranch.REPORT,
        reason_code="COMMUNITY_FLOOD_REPORT_ACCEPTED",
        report_ack_message="Cam on ban da chia se!",
        report_data={
            "location_name": "Le Van Luong",
            "flood_status": FloodReportStatus.DEEP,
            "water_depth_cm": 35,
        },
    )

    answer = generate_response_fallback(decision)

    assert "[GHI NHẬN BÁO NGẬP]" in answer
    assert "ngập sâu" in answer
    assert "35 cm" in answer
    assert "None" not in answer


def test_representative_report_reply_is_short_without_measurement_note():
    """A natural depth comparison gets one concise approximate depth."""
    decision = RoutingDecision(
        branch=RouteBranch.REPORT,
        reason_code="COMMUNITY_FLOOD_REPORT_ACCEPTED",
        report_data={
            "location_name": "RMIT",
            "flood_status": FloodReportStatus.DEEP,
            "water_depth_cm": 40,
            "depth_source": "representative",
        },
    )
    answer = generate_response_fallback(decision)
    assert "Độ sâu khoảng 40 cm." in answer
    assert "số đo thực tế" not in answer
    assert "giá trị đại diện" not in answer


def test_response_fallback_dry_report_has_no_fake_depth():
    """Bao cao kho rao khong duoc tu bịa them do sau."""
    decision = RoutingDecision(
        branch=RouteBranch.REPORT,
        reason_code="COMMUNITY_FLOOD_REPORT_ACCEPTED",
        report_data={"location_name": "Nguyen Huu Tho", "flood_status": FloodReportStatus.DRY},
    )

    answer = generate_response_fallback(decision)

    assert "khô ráo" in answer
    assert "cm" not in answer
