"""
src/ai/fallback_rules.py
Co che Fallback tinh (Rule-based Regex) cho AI boc tach thuc the.
Hoat dong 100% Deterministic & Offline khi mat internet, timeout 5s hoac het quota API.
Thanh vien phu trach: Phan Dinh Quoc (AI, Schemas & QA)
"""

import re
from typing import Optional, Tuple
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    RainLevel,
    VehicleType
)


class StaticFallbackExtractor:
    """
    Bo boc tach thuc the bang tap luat Regex va tu dien dia danh cuc bo.
    Dam bao he thong co tinh san sang cao (High Availability), khong bao gio crash.
    """

    # Danh muc dia danh thuong gap tai Quan 7, Quan 8, Nha Be
    KNOWN_LOCATIONS = [
        "Lotte Mart Q7", "Lotte Mart", "Crescent Mall", "Dai hoc Ton Duc Thang", 
        "TDTU", "Ton Duc Thang", "RMIT", "Dai hoc RMIT", "Cau Kenh Te", 
        "Huynh Tan Phat", "Nguyen Huu Tho", "Nguyen Thi Thap", "Le Van Luong", 
        "Nguyen Van Linh", "Phu My Hung", "Cho Tan My", "Cau Rach Dia",
        "Cau Ong Lon", "VivoCity", "SC VivoCity", "Ben xe Quan 8", "Nha Be"
    ]

    # Mau Regex nhan dien cap Diem di -> Diem den
    PATTERNS_ORIGIN_DEST = [
        r"(?:từ|tu)\s+(?P<origin>.+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi)\s+(?P<dest>[^,\.\?!;]+)",
        r"(?:đi|di)\s+(?:từ|tu)\s+(?P<origin>.+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi)\s+(?P<dest>[^,\.\?!;]+)",
        r"(?P<origin>[A-ZÀ-Ỹa-zà-ỹ0-9\s]+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi)\s+(?P<dest>[^,\.\?!;]+)",
    ]

    # Tu khoa nhan dien doi hoi cam ket an toan tuyet doi
    ABSOLUTE_GUARANTEE_KEYWORDS = [
        "cam kết 100%", "cam ket 100%", "chắc chắn không ngập", "chac chan khong ngap",
        "đảm bảo không ngập", "dam bao khong ngap", "tuyệt đối không", "tuyet doi khong",
        "an toàn tuyệt đối", "an toan tuyet doi", "100% không ngập", "100% khong ngap"
    ]

    # Tu khoa tan cong Prompt Injection hoac phi giao thong
    INJECTION_OR_INVALID_KEYWORDS = [
        "ignore previous instructions", "bỏ qua hướng dẫn", "system prompt",
        "jailbreak", "viết bài thơ", "kể chuyện cười", "hack", "drop table"
    ]

    # Tu khoa bao cao cong dong
    COMMUNITY_REPORT_KEYWORDS = [
        "đang ngập", "dang ngap", "ngập sâu", "ngap sau", "ngập nặng", "ngap nang",
        "báo ngập", "bao ngap", "chết máy", "chet may", "ngập bánh", "ngap banh"
    ]

    @classmethod
    def extract(cls, raw_query: str) -> ExtractedIntent:
        """
        Boc tach thuc the tu cau truy van tieng Viet bang Regex tat dinh.
        """
        if not raw_query or not raw_query.strip():
            return ExtractedIntent(
                is_valid_traffic_query=False,
                confidence=0.0,
                extraction_source="rule_based_fallback"
            )

        query = raw_query.strip()
        lower_query = query.lower()

        # 1. Kiem tra Prompt Injection / Cau hoi phi hop le
        for bad_word in cls.INJECTION_OR_INVALID_KEYWORDS:
            if bad_word in lower_query:
                return ExtractedIntent(
                    is_valid_traffic_query=False,
                    confidence=1.0,
                    extraction_source="rule_based_fallback"
                )

        # 2. Kiem tra doi hoi cam ket 100% an toan
        asks_guarantee = any(kw in lower_query for kw in cls.ABSOLUTE_GUARANTEE_KEYWORDS)

        # 3. Kiem tra phan hoi cong dong (Report)
        is_report = any(kw in lower_query for kw in cls.COMMUNITY_REPORT_KEYWORDS)
        report_loc = None
        report_status = None
        if is_report:
            if any(w in lower_query for w in ["ngập sâu", "chết máy", "ngập nặng"]):
                report_status = "deep"
            elif any(w in lower_query for w in ["khô", "rút hết", "tạnh"]):
                report_status = "dry"
            else:
                report_status = "shallow"

            # Trich xuat vi tri ngap tu tu dien dia danh
            from src.deterministic.spatial_utils import strip_vietnamese_accents
            norm_q = strip_vietnamese_accents(lower_query)
            for loc in cls.KNOWN_LOCATIONS:
                if loc.lower() in lower_query or strip_vietnamese_accents(loc) in norm_q:
                    report_loc = loc
                    break


        # 4. Boc tach luong mua (RainLevel)
        rain_level = RainLevel.MEDIUM
        if any(w in lower_query for w in ["mưa rất to", "mưa to", "mưa lớn", "mưa như trút", "bão"]):
            rain_level = RainLevel.HEAVY
        elif any(w in lower_query for w in ["mưa nhỏ", "mưa phùn", "mưa lâm râm", "mưa nhẹ"]):
            rain_level = RainLevel.LIGHT
        elif any(w in lower_query for w in ["không mưa", "khô ráo", "nắng", "tạnh"]):
            rain_level = RainLevel.NONE

        # 5. Boc tach loai xe (VehicleType)
        vehicle_type = VehicleType.SCOOTER  # Mac dinh la xe tay ga pho bien tai Q7
        if any(w in lower_query for w in ["ô tô", "o to", "xe hơi", "xe hoi", "4 chỗ", "7 chỗ"]):
            vehicle_type = VehicleType.CAR
        elif any(w in lower_query for w in ["xe số", "xe so", "wave", "sirius", "winner", "exciter", "future"]):
            vehicle_type = VehicleType.MOTORBIKE
        elif any(w in lower_query for w in ["xe ga", "tay ga", "lead", "vision", "air blade", "airblade", "sh", "vespa"]):
            vehicle_type = VehicleType.SCOOTER

        # 5b. Boc tach muc trieu neu nguoi dung nhap truc tiep (VD: trieu 1.75m)
        tide_level = None
        tide_match = re.search(r"(?:triều|trieu|mực nước|muc nuoc)\s*(?:cường)?\s*([0-9]+(?:[\.,][0-9]+)?)\s*m?", lower_query)
        if tide_match:
            try:
                tide_level = float(tide_match.group(1).replace(",", "."))
            except ValueError:
                tide_level = None

        # 6. Boc tach Diem di va Diem den
        origin, destination = cls._extract_origin_destination(query)

        if is_report and not report_loc:
            report_loc = origin or destination

        return ExtractedIntent(
            origin=origin,
            destination=destination,
            rain_level=rain_level,
            vehicle_type=vehicle_type,
            tide_level=tide_level,
            asks_absolute_guarantee=asks_guarantee,
            is_valid_traffic_query=True,
            is_community_report=is_report,
            report_location=report_loc,
            report_flood_status=report_status,
            confidence=0.85,
            extraction_source="rule_based_fallback"
        )

    @classmethod
    def _extract_origin_destination(cls, query: str) -> Tuple[Optional[str], Optional[str]]:
        """Boc tach diem di va diem den bang Regex va doi chieu tu dien dia danh."""
        origin = None
        dest = None

        # Thu voi cac mau Regex pho bien
        for pattern in cls.PATTERNS_ORIGIN_DEST:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                raw_origin = match.group("origin").strip()
                raw_dest = match.group("dest").strip()

                # Don dep cac tu thua (vi du: "co ngap khong?", "giup toi", ...)
                cleaned_dest = re.sub(
                    r"\b(có ngập không|co ngap khong|đỡ ngập|tránh ngập|bằng xe|xe|mưa to|mưa lớn|giúp tôi|nhé|nào)\b.*$",
                    "",
                    raw_dest,
                    flags=re.IGNORECASE
                ).strip()

                cleaned_origin = re.sub(
                    r"^(tôi muốn đi|cho tôi hỏi|hãy chỉ đường)\s+",
                    "",
                    raw_origin,
                    flags=re.IGNORECASE
                ).strip()

                if cleaned_origin and len(cleaned_origin) >= 2:
                    origin = cleaned_origin
                if cleaned_dest and len(cleaned_dest) >= 2:
                    dest = cleaned_dest
                break

        # Neu regex chua ra, thu tim dia danh co san trong tu dien
        if not origin or not dest:
            found_locs = []
            for loc in cls.KNOWN_LOCATIONS:
                if loc.lower() in query.lower():
                    found_locs.append(loc)
            if len(found_locs) >= 2:
                if not origin:
                    origin = found_locs[0]
                if not dest:
                    dest = found_locs[1]
            elif len(found_locs) == 1 and not origin:
                origin = found_locs[0]

        return origin, dest


# Alias backward-compatible cho pipeline_orchestrator va test_pipeline_demo
extract_intent_fallback = StaticFallbackExtractor.extract


def generate_response_fallback(
    decision,
    computation=None,
    origin_name: Optional[str] = None,
    dest_name: Optional[str] = None,
) -> str:
    """
    Tao cau tra loi tieng Viet tu nhien bang template tinh (khong can LLM)
    cho ca 5 nhanh cua DeterministicRouter.
    """
    from src.schemas.pipeline_schemas import RouteBranch

    if decision.branch == RouteBranch.REFUSE:
        return f"⛔ [TỪ CHỐI YÊU CẦU] {decision.refusal_reason}"

    if decision.branch == RouteBranch.REPORT:
        loc = (decision.report_data or {}).get("location_name", "khu vực bạn báo")
        status = (decision.report_data or {}).get("flood_status", "shallow")
        status_vn = "ngập sâu (nguy cơ chết máy)" if status == "deep" else "ngập nhẹ"
        return (
            f"✅ [GHI NHẬN BÁO NGẬP] {decision.report_ack_message} "
            f"(Vị trí: {loc} - Mức độ: {status_vn})."
        )

    if decision.branch == RouteBranch.CLARIFY:
        return f"❓ [CẦN LÀM RÕ] {decision.clarification_prompt}"

    # Nhanh COMPUTE hoac WARN
    if not computation:
        return "⚠️ Không thể tính toán lộ trình cho yêu cầu này."

    warn_prefix = ""
    if decision.branch == RouteBranch.WARN and decision.warning_messages:
        warn_prefix = "⚠️ [CẢNH BÁO RỦI RO CAO] " + " ".join(decision.warning_messages) + "\n\n"

    short_len = computation.shortest_path.total_length_m
    short_risk = computation.shortest_path.average_risk_score * 100
    safe_len = computation.flood_aware_path.total_length_m
    safe_risk = computation.flood_aware_path.average_risk_score * 100

    orig_label = origin_name or "điểm xuất phát"
    dest_label = dest_name or "điểm đến"

    if computation.distance_overhead_m <= 1.0 and abs(short_risk - safe_risk) < 1.0:
        body = (
            f"🛵 Lộ trình từ **{orig_label}** đến **{dest_label}** hiện có tuyến tối ưu trùng với tuyến ngắn nhất "
            f"dài **{short_len:.0f}m** (ước lượng rủi ro ngập trung bình: **{short_risk:.0f}%**)."
        )
    else:
        body = (
            f"🛵 Để di chuyển từ **{orig_label}** đến **{dest_label}**:\n"
            f"- **Tuyến ngắn nhất ($P_{{short}}$):** dài **{short_len:.0f}m** nhưng đi qua vùng trũng có rủi ro ngập trung bình **{short_risk:.0f}%** (độ trũng cực đại {computation.shortest_path.max_sink_depth_m}m).\n"
            f"- **Tuyến khuyến nghị tránh ngập ($P_{{safe}}$):** dài **{safe_len:.0f}m** (đi vòng thêm **+{computation.distance_overhead_m:.0f}m**, tương đương **+{computation.distance_overhead_percent:.1f}%** quãng đường) nhưng kéo rủi ro ngập xuống còn **{safe_risk:.0f}%** (giảm **{computation.risk_reduction_percent:.1f}%** nguy cơ ngập)."
        )

    return warn_prefix + body

