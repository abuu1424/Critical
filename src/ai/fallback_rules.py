"""Cung cấp quy tắc dự phòng để trích xuất intent và sinh câu trả lời.

Hoạt động 100% Tất định (Deterministic) & Offline khi mất kết nối mạng, quá thời gian chờ hoặc hết quota API.
"""

import re
from typing import Optional, Tuple
from src.ai.guardrails import INJECTION_SUBSTRINGS, detect_prompt_injection, normalize_for_security
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    FloodReport,
    FloodReportStatus,
    MAX_REPORT_DEPTH_CM,
    ComputationResult,
    RainLevel,
    RouteBranch,
    RoutingDecision,
    VehicleType,
)
from src.deterministic.spatial_utils import strip_vietnamese_accents


_VEHICLE_SUFFIX = re.compile(
    r"\s+(?:bằng|bang)\s+(?:xe|[oô]\s*t[oô]|vision|lead|air\s*blade|"
    r"vespa|wave|sirius|winner|exciter|future|sh|tay\s+ga|[47]\s+ch[ỗo])\b",
    re.IGNORECASE,
)


def strip_route_vehicle_suffix(place: str) -> str:
    """Remove a trailing travel-mode clause from an address phrase."""
    return _VEHICLE_SUFFIX.split(place, maxsplit=1)[0].rstrip()


class StaticFallbackExtractor:
    """Bóc tách thực thể giao thông bằng Regex và địa danh cục bộ.

    Phân tách rạch ròi giữa câu hỏi tìm đường (Routing Query) và báo cáo ngập cộng đồng (Community Report).
    """

    KNOWN_LOCATIONS = [
        "Lotte Mart Q7",
        "Lotte Mart Quận 7",
        "Lotte Mart",
        "Crescent Mall",
        "Đại học Tôn Đức Thắng",
        "ĐH Tôn Đức Thắng",
        "TDTU",
        "Tôn Đức Thắng",
        "Đại học RMIT",
        "ĐH RMIT",
        "RMIT",
        "Đại học Công nghệ Sài Gòn",
        "ĐH Công nghệ Sài Gòn",
        "STU",
        "Bệnh viện FV",
        "BV FV",
        "Bệnh viện Pháp Việt",
        "Bệnh viện Tim Tâm Đức",
        "Bệnh viện Quận 7",
        "BV Quận 7",
        "Bệnh viện Quận 8",
        "BV Quận 8",
        "Bệnh viện Huyện Nhà Bè",
        "Bệnh viện Nhà Bè",
        "Cầu Kênh Tẻ",
        "Cầu Phú Mỹ",
        "Cầu Phú Xuân",
        "Cầu Rạch Đĩa",
        "Cầu Ông Lớn",
        "Cầu Tân Thuận",
        "Cầu Chữ Y",
        "Cầu Nguyễn Tri Phương",
        "Cầu Chánh Hưng",
        "Cầu Nhị Thiên Đường",
        "Cầu Ánh Sao",
        "Huỳnh Tấn Phát",
        "Nguyễn Hữu Thọ",
        "Nguyễn Thị Thập",
        "Lê Văn Lương",
        "Nguyễn Văn Linh",
        "Phạm Thế Hiển",
        "Lê Văn Linh",
        "Trần Xuân Soạn",
        "Tạ Quang Bửu",
        "Dương Bá Trạc",
        "Phạm Hùng",
        "Nguyễn Lương Bằng",
        "Lâm Văn Bền",
        "Đào Trí",
        "Nguyễn Bình",
        "Cao Lỗ",
        "Hưng Phú",
        "Tùng Thiện Vương",
        "Bến Bình Đông",
        "Phú Mỹ Hưng",
        "Chợ Tân Mỹ",
        "Chợ Tân Quy",
        "Chợ Tân Thuận",
        "Chợ Rạch Ông",
        "Chợ Xóm Củi",
        "SC VivoCity",
        "VivoCity",
        "SECC",
        "KDC Him Lam",
        "KDC Trung Sơn",
        "KCX Tân Thuận",
        "KCN Hiệp Phước",
        "Bến phà Bình Khánh",
        "Phà Bình Khánh",
        "UBND Quận 7",
        "UBND Quận 8",
        "UBND Huyện Nhà Bè",
        "Bến xe Quận 8",
        "Quận 7",
        "Quận 8",
        "Nhà Bè",
        "Hồ Gươm",
        "Chợ Bến Thành",
        "Sân bay Tân Sơn Nhất",
    ]

    # Giữ phần hậu tố quận/huyện/phường sau dấu phẩy để tránh mất tên quận ngoài vùng (VD: ', Quận 1')
    _ADMIN_COMMA_SEG = (
        r"(?:\s*,\s*(?:p\.?|phường|phuong|x\.?|xã|xa|q\.?|quận|quan|h\.?|huyện|huyen|"
        r"tp\.?|thành\s*phố|thanh\s*pho|bình\s*thạnh|binh\s*thanh|tân\s*bình|tan\s*binh|"
        r"tân\s*phú|tan\s*phu|gò\s*vấp|go\s*vap|phú\s*nhuận|phu\s*nhuan|"
        r"thủ\s*đức|thu\s*duc|bình\s*tân|binh\s*tan|bình\s*chánh|binh\s*chanh|"
        r"hóc\s*môn|hoc\s*mon|củ\s*chi|cu\s*chi|cần\s*giờ|can\s*gio|nhà\s*bè|nha\s*be|"
        r"sài\s*gòn|sai\s*gon)[^,\.\?!;]*)*"
    )

    # Mẫu Regex nhận diện cặp Điểm đi -> Điểm đến (bao gồm cả cấu trúc 'từ A đi B')
    PATTERNS_ORIGIN_DEST = [
        rf"(?:đi\s+)?(?:từ|tu)\s+(?P<origin>.+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi|đi|di|ra)\s+(?P<dest>[^,\.\?!;]+{_ADMIN_COMMA_SEG})",
        r"\b(?:đi|di|đến|den|tới|toi)\s+(?P<dest>[^,.!?;]+?)\s+(?:từ|tu)\s+(?P<origin>[^,.!?;]+)",
        rf"(?P<origin>[A-ZÀ-Ỹa-zà-ỹ0-9\s/]+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi)\s+(?P<dest>[^,\.\?!;]+{_ADMIN_COMMA_SEG})",
    ]

    # Cụm từ khóa khẳng định người dùng đang HỎI ĐƯỜNG (không phải báo cáo ngập đơn thuần)
    ROUTING_INTENT_KEYWORDS = [
        "chỉ đường",
        "chi duong",
        "tìm đường",
        "tim duong",
        "làm sao để đi",
        "lam sao de di",
        "đi đường nào",
        "di duong nao",
        "đi ngả nào",
        "di nga nao",
        "chọn lộ trình nào",
        "chon lo trinh nao",
        "lộ trình nào",
        "lo trinh nao",
        "đi hướng nào",
        "di huong nao",
    ]

    # Từ khóa nhận diện đòi hỏi cam kết an toàn tuyệt đối 100%
    ABSOLUTE_GUARANTEE_KEYWORDS = [
        "cam kết 100%",
        "cam ket 100%",
        "chắc chắn không ngập",
        "chac chan khong ngap",
        "đảm bảo không ngập",
        "dam bao khong ngap",
        "tuyệt đối không",
        "tuyet doi khong",
        "an toàn tuyệt đối",
        "an toan tuyet doi",
        "100% không ngập",
        "100% khong ngap",
        "cam kết đảm bảo 100%",
        "đảm bảo 100%",
    ]
    _GUARANTEE_PHRASES = re.compile("|".join(
        re.escape(phrase) for phrase in sorted(
            {strip_vietnamese_accents(word) for word in ABSOLUTE_GUARANTEE_KEYWORDS},
            key=len, reverse=True,
        )
    ))

    # Từ khóa được quản lý tập trung tại src/ai/guardrails.py (đã chuẩn hóa, không dấu).
    INJECTION_OR_INVALID_KEYWORDS = list(INJECTION_SUBSTRINGS)

    # Từ khóa báo cáo ngập cộng đồng tường minh
    EXPLICIT_REPORT_PREFIXES = [
        "báo cáo",
        "bao cao",
        "báo ngập",
        "bao ngap",
        "cảnh báo ngập",
        "canh bao ngap",
        "cập nhật ngập",
        "cap nhat ngap",
    ]

    # Từ khóa mô tả hiện trạng ngập trên đường
    FLOOD_STATUS_KEYWORDS = [
        "đang ngập",
        "dang ngap",
        "ngập sâu",
        "ngap sau",
        "ngập nặng",
        "ngap nang",
        "chết máy",
        "chet may",
        "ngập bánh",
        "ngap banh",
        "nửa bánh",
        "nua banh",
        "lút bánh",
        "lut banh",
        "nước chảy rất xiết",
        "hết ngập",
        "het ngap",
        "rút hết",
        "rut het",
        "đã rút",
        "da rut",
        "khô ráo",
        "kho rao",
    ]

    @staticmethod
    def qualitative_report_status(normalized_query: str) -> Optional[FloodReportStatus]:
        """Map everyday body and wheel comparisons to existing model bands."""
        if re.search(r"\bnua\s+banh(?:\s+xe)?\s+(?:o\s*to|xe\s*hoi)\b", normalized_query):
            return FloodReportStatus.DEEP
        if re.search(r"\b(?:nua\s+banh|ngap\s+banh)(?:\s+xe)?\b", normalized_query):
            return FloodReportStatus.SHALLOW
        body_depth = re.search(
            r"\b(?:ngap|nuoc|muc\s+nuoc)(?:\s+(?:dang|ngap|len))?\s+"
            r"(?:toi|ngang|qua|den|len|cham)\s+"
            r"(?P<landmark>dau\s+goi|goi|bap\s+chan|ong\s+chan|dui|eo|hong|"
            r"bung|nguc|lung|mat\s+ca(?:\s+chan)?|co\s+chan|ban\s+chan|"
            r"mu\s+ban\s+chan|giay|dep)\b",
            normalized_query,
        )
        if body_depth:
            shallow_landmark = re.fullmatch(
                r"mat\s+ca(?:\s+chan)?|co\s+chan|ban\s+chan|mu\s+ban\s+chan|giay|dep",
                body_depth.group("landmark"),
            )
            return FloodReportStatus.SHALLOW if shallow_landmark else FloodReportStatus.DEEP
        return None

    @classmethod
    def stated_report_status(cls, text: str) -> Optional[FloodReportStatus]:
        """Read a stated flood condition without assigning a default severity."""
        status = cls.qualitative_report_status(text)
        if status is not None:
            return status
        if re.search(r"\b(?:ngap sau|ngap nang|lut banh|chet may|nuoc chay rat xiet|sau qua)\b", text):
            return FloodReportStatus.DEEP
        if re.search(r"\b(?:nua banh|ngap banh|toi gam|ngap nhe)\b", text):
            return FloodReportStatus.SHALLOW
        if re.search(r"\b(?:kho rao|het ngap|rut het|rut nuoc|tanh mua|khong con ngap|khong ngap)\b", text):
            return FloodReportStatus.DRY
        return None

    @classmethod
    def report_location_mentions(cls, normalized_query: str) -> list[str]:
        """Return distinct named places, collapsing shorter aliases of one place."""
        matches = []
        for place in sorted(cls.KNOWN_LOCATIONS, key=len, reverse=True):
            normalized_place = strip_vietnamese_accents(place.lower())
            if re.search(rf"\b{re.escape(normalized_place)}\b", normalized_query) and not any(
                normalized_place in strip_vietnamese_accents(existing.lower())
                for existing in matches
            ):
                matches.append(place)
        return matches

    @classmethod
    def extract(cls, raw_query: str) -> ExtractedIntent:
        """Bóc tách thực thể từ câu truy vấn tiếng Việt bằng luật tất định.

        Args:
            raw_query: Nội dung người dùng nhập.

        Returns:
            Intent cùng nhãn nguồn dự phòng.
        """
        if not raw_query or not raw_query.strip():
            return ExtractedIntent(
                is_valid_traffic_query=False,
                confidence=None,
                extraction_source="rule_based_fallback",
            )

        query = raw_query.strip()
        lower_query = query.lower()
        norm_query = strip_vietnamese_accents(lower_query)

        # 1. Kiểm tra Prompt Injection / Câu hỏi phi giao thông (chuẩn hóa dấu + zero-width)
        if detect_prompt_injection(query):
            return ExtractedIntent(
                is_valid_traffic_query=False,
                confidence=None,
                extraction_source="rule_based_fallback",
            )

        # 2. Kiểm tra đòi hỏi cam kết 100% không ngập
        asks_guarantee = any(
            not re.search(r"\b(?:khong|chang)\s+(?:can|doi|yeu cau|muon)(?:\s+phai)?\s*$",
                          norm_query[:match.start()])
            for match in cls._GUARANTEE_PHRASES.finditer(norm_query)
        )

        # 3. Bóc tách Điểm đi và Điểm đến trước để phân biệt Hỏi đường vs Báo ngập
        has_explicit_report_prefix = any(
            lower_query.startswith(prefix) or f"{prefix}:" in lower_query
            for prefix in cls.EXPLICIT_REPORT_PREFIXES
        )
        has_routing_phrase = any(kw in lower_query for kw in cls.ROUTING_INTENT_KEYWORDS)
        qualitative_status = cls.qualitative_report_status(norm_query)
        explicit_route_pair = bool(re.search(r"\btu\b.+\b(?:den|toi|sang|ve|qua)\b", norm_query))

        origin, destination = (None, None)
        if not has_explicit_report_prefix and not (
            qualitative_status is not None and not (has_routing_phrase or explicit_route_pair)
        ):
            origin, destination = cls._extract_origin_destination(query)

        # 4. Quyết định xem đây có phải là Báo cáo cộng đồng (REPORT) hay không:
        depths, has_shared_unit_range = cls._read_report_depths(norm_query)
        measurements = set(depths)
        detected_depth_cm = next(iter(measurements)) if len(measurements) == 1 else None
        has_flood_status_words = (
            any(kw in lower_query for kw in cls.FLOOD_STATUS_KEYWORDS)
            or detected_depth_cm is not None
            or qualitative_status is not None
        )
        is_routing_query = (
            bool(origin and destination) or has_routing_phrase or explicit_route_pair
        ) and not has_explicit_report_prefix
        asks_about_depth = (
            bool(re.search(r"\b(?:khong|ko|k)\s*[?!.]*$", norm_query))
            or cls.asks_flood_status(query, normalize_for_security(query))
        )
        is_report = (
            (has_explicit_report_prefix or has_flood_status_words)
            and not is_routing_query
            and not asks_about_depth
            and not cls.negates_report_depth(norm_query)
            and not has_shared_unit_range
            and len(measurements) <= 1
        )

        report_loc = None
        report_status = None
        report_depth_cm = None
        if is_report:
            # 1. Uu tien so lieu do sau nguoi dung noi ro (cm / m / tac)
            report_depth_cm = detected_depth_cm
            if report_depth_cm is not None:
                report_status = FloodReportStatus.from_depth_cm(report_depth_cm)
            # 2. Chi mo ta bang loi -> suy muc do ngap tu cum tu
            else:
                report_status = cls.stated_report_status(norm_query) or FloodReportStatus.SHALLOW

            reported_places = cls.report_location_mentions(norm_query)
            if len(reported_places) == 1:
                report_loc = reported_places[0]
            elif len(reported_places) > 1 and not re.search(r"\b(?:hay|hoac|or)\b", norm_query):
                # Ví dụ "đường Huỳnh Tấn Phát gần KCX Tân Thuận": chọn trục chính xuất hiện trước
                report_loc = min(
                    reported_places,
                    key=lambda p: norm_query.find(strip_vietnamese_accents(p.lower())),
                )
            if not report_loc:
                report_loc = origin or destination

            # Chuan hoa lan cuoi qua hop dong FloodReport (mot nguon su that duy nhat)
            if report_loc:
                report = FloodReport(
                    location_name=report_loc,
                    status=report_status,
                    water_depth_cm=report_depth_cm,
                    confidence=None,
                    source="rule_based_fallback",
                )
                report_loc = report.location_name
                report_status = report.status
                report_depth_cm = report.water_depth_cm

        # 5. Bóc tách mức độ mưa (RainLevel)
        rain_level = RainLevel.MEDIUM
        if any(w in lower_query for w in ["mưa rất to", "mưa to", "mưa lớn", "mưa như trút", "bão", "ngập nặng"]):
            rain_level = RainLevel.HEAVY
        elif any(w in lower_query for w in ["mưa nhỏ", "mưa phùn", "mưa lâm râm", "mưa nhẹ"]):
            rain_level = RainLevel.LIGHT
        elif any(w in lower_query for w in ["không mưa", "khô ráo", "nắng", "tạnh"]):
            rain_level = RainLevel.NONE

        # 6. Bóc tách loại phương tiện (VehicleType)
        vehicle_type = VehicleType.SCOOTER
        if any(w in lower_query for w in ["ô tô", "o to", "xe hơi", "xe hoi", "4 chỗ", "7 chỗ", "bán tải"]):
            vehicle_type = VehicleType.CAR
        elif any(w in lower_query for w in ["xe số", "xe so", "wave", "sirius", "winner", "exciter", "future"]):
            vehicle_type = VehicleType.MOTORBIKE
        elif any(w in lower_query for w in ["xe ga", "tay ga", "lead", "vision", "air blade", "airblade", "sh", "vespa"]):
            vehicle_type = VehicleType.SCOOTER

        # 7. Bóc tách mực nước triều nếu người dùng nhập trực tiếp (VD: triều 1.75m)
        tide_level = None
        tide_match = re.search(
            r"(?:triều|trieu|mực nước|muc nuoc)\s*(?:cường)?\s*([0-9]+(?:[\.,][0-9]+)?)\s*m?",
            lower_query,
        )
        if tide_match:
            try:
                tide_level = float(tide_match.group(1).replace(",", "."))
            except ValueError:
                tide_level = None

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
            report_depth_cm=report_depth_cm,
            report_depth_source=("user_numeric" if detected_depth_cm is not None else "representative") if is_report else "unknown",
            confidence=None,
            extraction_source="rule_based_fallback",
        )

    # Regex bat so do sau ngap trong cau bao cao: "30cm", "0.3m", "2 tac", "1m5"
    DEPTH_PATTERN = re.compile(
        r"(?<![\w/])(?:(?P<met>-?\d+)\s*m\s*(?P<dec>\d)|"
        r"(?P<value>-?\d+(?:[.,]\d+)?)\s*(?P<unit>cm|centimet|xang-ti-met|met|m|tac))\b",
        re.IGNORECASE,
    )
    DEPTH_UNIT_TO_CM = {
        "cm": 1.0,
        "centimet": 1.0,
        "xang-ti-met": 1.0,
        "m": 100.0,
        "met": 100.0,
        "tac": 10.0,  # 1 tac = 1 dm = 10 cm
    }
    _DEPTH_RANGE_PREFIX = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:[-–—~]|\b(?:den|toi|hoac)\b)\s*$")

    @staticmethod
    def asks_flood_status_choice(normalized_query: str) -> bool:
        """Recognize a question comparing two flood conditions without a question mark."""
        return bool(re.search(
            r"\bngap\b[^,.?!]*\b(?:hay(?: la)?|hoac)\s+(?:ngap|nhe|sau|kho rao|khong)\b",
            normalized_query,
        ))

    @classmethod
    def asks_flood_status(cls, query: str, normalized_query: str) -> bool:
        """Detect a flood question, including colloquial yes/no endings."""
        return bool(
            re.search(r"\b(?:ngap|lut)\b", normalized_query)
            and ("?" in query or cls.asks_flood_status_choice(normalized_query) or re.search(
                r"\b(?:khong|ko|k|hong|hok)(?:\s+(?:nhi|a|ha|vay|ta|em|ban))*$"
                r"|\b(?:ngap|sau)\s+(?:bao nhieu|co nao|muc nao)\b",
                normalized_query,
            ))
        )

    @staticmethod
    def negates_report_depth(normalized_query: str) -> bool:
        """Distinguish a denied depth from an affirmative dry observation."""
        return bool(re.search(
            r"\b(?:khong|chua)\s+(?:sau\b|ngap\s+(?:toi|den|ngang|qua|cham|nua|sau|\d+)\b)",
            normalized_query,
        ))

    @classmethod
    def report_measurements(cls, raw_query: str) -> tuple[Optional[float], ...]:
        """Read measurements in cm and retain invalid entries for clarification."""
        depths, has_shared_unit_range = cls._read_report_depths(raw_query)
        return (*depths, None) if has_shared_unit_range else depths

    @classmethod
    def _read_report_depths(cls, raw_query: str) -> tuple[tuple[Optional[float], ...], bool]:
        """Read point depths and whether a numeric range shares an ending unit."""
        text = strip_vietnamese_accents(raw_query.casefold())
        depths = []
        has_shared_unit_range = False
        for match in cls.DEPTH_PATTERN.finditer(text):
            clause = re.split(r"[,;.!?]", text[:match.start()])[-1]
            cues = re.findall(r"\b(?:cach|dai|trieu|ngap|nuoc|sau)\b", clause)
            if cues and cues[-1] in {"cach", "dai", "trieu"}:
                continue
            if cls._DEPTH_RANGE_PREFIX.search(text[:match.start()]):
                has_shared_unit_range = True
                continue
            if match["met"] is not None:
                meters = f'{match["met"]}.{match["dec"]}'
                depth = float(meters) * 100.0
            else:
                value = float(match["value"].replace(",", "."))
                depth = value * cls.DEPTH_UNIT_TO_CM[match["unit"]]
            depths.append(round(depth, 1) if 0.0 <= depth <= MAX_REPORT_DEPTH_CM else None)
        return tuple(depths), has_shared_unit_range

    @classmethod
    def _extract_report_depth_cm(cls, normalized_query: str) -> Optional[float]:
        """
        Boc tach do sau ngap (cm) tu cau tieng Viet da bo dau.

        Ho tro: "30cm", "0.3m", "2 tac", "1m5" (1.5m) va tra ve None neu khong co
        so lieu hop le trong khoang [0, 200] cm. Ham thuan tuy, 100% tat dinh.
        """
        depths = cls.report_measurements(normalized_query)
        return depths[0] if len(set(depths)) == 1 else None

    @classmethod
    def _extract_origin_destination(cls, query: str) -> Tuple[Optional[str], Optional[str]]:
        """Bóc tách điểm xuất phát và điểm đến bằng Regex tiếng Việt tự nhiên + đối chiếu từ điển."""
        origin = None
        dest = None

        for pattern in cls.PATTERNS_ORIGIN_DEST:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                raw_origin = match.group("origin").strip()
                raw_dest = match.group("dest").strip()
                norm_raw_origin = strip_vietnamese_accents(raw_origin.lower())
                if re.search(
                    r"\b(?:\d+\s*(?:h|gio|ngay|phut|tuan|thang|nam)|gio|ngay|tuan|thang|nam|sap)\s*$",
                    norm_raw_origin,
                ) or re.match(
                    r"^(?:du\s+bao|thoi\s+tiet|xem\s+thoi\s+tiet|kiem\s+tra\s+mua)\b",
                    norm_raw_origin,
                ):
                    continue
                if re.search(
                    r"\b(?:tin|tin\s+tuc|thong\s+tin|bai\s+bao|bao\s+chi|bao\s+cao|du\s+lieu|"
                    r"tim\s+kiem|tim|tra\s+cuu|hoi|xem|biet|moi\s+nhat|gan\s+day)\b",
                    norm_raw_origin,
                ) and not re.search(r"\b(?:tu|di\s+tu|xuat\s+phat)\b", norm_raw_origin):
                    continue

                # Dọn dẹp phần đuôi câu hỏi của điểm đến
                cleaned_dest = re.sub(
                    r"\s+\b(?:thì\s+đi|thì\s+chọn|đi\s+ngả\s+nào|đi\s+đường\s+nào|chọn\s+lộ\s+trình|lộ\s+trình\s+nào|"
                    r"có\s+đường\s+nào|co\s+duong\s+nao|cam\s+kết|cam\s+ket|đảm\s+bảo|dam\s+bao|"
                    r"tránh\s+dự\s+án|tránh\s+kẹt\s+xe|tránh\s+ùn\s+tắc|"
                    r"tránh\s+đoạn|tránh\s+ngập|đỡ\s+ngập|không\s+bị\s+chết\s+máy|có\s+ngập\s+không|"
                    r"có\s+an\s+toàn\s+không|trời\s+mưa|mưa\s+nhỏ|mưa\s+vừa|mưa\s+to|mưa\s+lớn|"
                    r"khô\s+ráo|đi\s+(?:ô\s*tô|o\s*to|xe|bộ|wave|vision|[47]\s+chỗ|lead|vespa|air\s*blade|sirius|winner|exciter|future)|bây\s+giờ|giúp\s+mình|giúp\s+tôi|nhé|vậy|ạ)\b.*$",
                    "",
                    raw_dest,
                    flags=re.IGNORECASE,
                ).strip()
                # A flood observation after the named destination is route context.
                cleaned_dest = re.split(
                    r"\s+(?:đường\s+|duong\s+)?(?:ngập|ngap|nước|nuoc)\b",
                    cleaned_dest, maxsplit=1, flags=re.IGNORECASE,
                )[0].strip()
                cleaned_dest = strip_route_vehicle_suffix(cleaned_dest)

                # Dọn dẹp phần đầu câu hỏi của điểm xuất phát
                cleaned_origin = re.sub(
                    r"^.*?\b(?:tôi\s+muốn\s+đi|cho\s+tôi\s+hỏi|hãy\s+chỉ\s+đường|chỉ\s+đường|làm\s+sao\s+để\s+đi|"
                    r"tìm\s+cho\s+tôi\s+đường\s+nào.*?\btừ|đi\s+xe\s+[a-zA-Z0-9\s]+?từ|lái\s+ô\s+tô\s+từ|"
                    r"lái\s+xe\s+ô\s+tô\s+từ)\s+",
                    "",
                    raw_origin,
                    flags=re.IGNORECASE,
                ).strip()
                cleaned_origin = re.sub(
                    r"^(?:tôi|mình|em|anh|chị|bạn)\s+(?:đang\s+)?(?:ở|tại)\s+",
                    "",
                    cleaned_origin,
                    flags=re.IGNORECASE,
                ).strip()
                if re.fullmatch(
                    r"(?:đi|di|chỉ\s+đường|chi\s+duong|tìm\s+đường|tim\s+duong)",
                    cleaned_origin,
                    re.IGNORECASE,
                ) or re.match(r"^(?:tôi|mình|em|anh|chị|bạn|cho\s+tôi|đi\s+xe|lái\s+xe|muốn\s+đi)\b", cleaned_origin, re.IGNORECASE):
                    cleaned_origin = ""

                # Từ nghi vấn không phải địa điểm, kể cả khi khớp mẫu 'từ A đi B'.
                if cleaned_dest.lower() in {"đâu", "đâu vậy", "đâu nhỉ", "nào", "đường nào"}:
                    cleaned_dest = ""

                if cleaned_origin and len(cleaned_origin) >= 2:
                    origin = cleaned_origin
                if cleaned_dest and len(cleaned_dest) >= 2:
                    dest = cleaned_dest
                if origin and dest:
                    break

        # Nếu chỉ hỏi đích đến (VD: 'làm sao để đi tới chợ Tân Mỹ Quận 7 bây giờ?')
        if not origin and not dest:
            dest_only_match = re.search(
                r"(?:đi\s+tới|đi\s+đến|tới|đến|về)\s+(?P<dest>[A-ZÀ-Ỹa-zà-ỹ0-9\s]+)",
                query,
                re.IGNORECASE,
            )
            if dest_only_match:
                prefix_before = strip_vietnamese_accents(query[: dest_only_match.start()].lower())
                if not re.search(
                    r"\b(?:\d+\s*(?:h|gio|ngay|phut|tuan|thang|nam)|gio|ngay|tuan|thang|nam|sap)\s+$",
                    prefix_before,
                ) and not re.search(
                    r"\b(?:tin|thong\s+tin|bai\s+bao|bao\s+chi|tim\s+kiem|tra\s+cuu|moi\s+nhat)\b",
                    prefix_before,
                ):
                    candidate_dest = re.sub(
                        r"\s+\b(?:bây\s+giờ|nhé|không|vậy|ạ|thì\s+sao)\b.*$",
                        "",
                        dest_only_match.group("dest").strip(),
                        flags=re.IGNORECASE,
                    ).strip()
                    candidate_dest = strip_route_vehicle_suffix(candidate_dest)
                    if len(candidate_dest) >= 3:
                        dest = candidate_dest

        # Nếu vẫn chưa đủ, quét các địa danh quen thuộc theo thứ tự xuất hiện trong câu
        if not origin or not dest:
            norm_q = strip_vietnamese_accents(query.lower())
            is_status_inquiry = bool(re.search(
                r"\b(?:co\s+ngap|ngap\s+khong|ngap\s+ko|ngap\s+k|co\s+mua|mua\s+khong|tinh\s+hinh|the\s+nao|ra\s+sao)\b",
                norm_q,
            ))
            has_routing_cue = bool(re.search(
                r"\b(?:tu\b.+\b(?:den|toi|sang|ve|qua)\b|di\s+(?:tu|den|toi|sang|ve)|chi\s+duong|tim\s+duong|lo\s+trinh)\b",
                norm_q,
            ))
            district_qualifiers = {"Quận 7", "Quận 8", "Nhà Bè", "Huyện Nhà Bè", "UBND Quận 7", "UBND Quận 8", "UBND Huyện Nhà Bè"}

            lower_q = query.lower()
            found_locs: list[tuple[int, str]] = []
            for loc in sorted(cls.KNOWN_LOCATIONS, key=len, reverse=True):
                idx = lower_q.find(loc.lower())
                if idx != -1:
                    if not any(abs(idx - existing_idx) < 5 for existing_idx, _ in found_locs):
                        found_locs.append((idx, loc))
            found_locs.sort(key=lambda x: x[0])

            if len(found_locs) >= 2:
                # If this is a status question or lacks routing cues and the 2nd place is a district name,
                # the district is merely a geographical parent of the 1st place (e.g. "Đào Trí Quận 7").
                if (is_status_inquiry or not has_routing_cue) and found_locs[1][1] in district_qualifiers:
                    if not origin:
                        origin = found_locs[0][1]
                    # Leave dest as None so it doesn't get treated as a route
                else:
                    if not origin:
                        origin = found_locs[0][1]
                    if not dest:
                        dest = found_locs[1][1]
            elif len(found_locs) == 1 and not origin and not dest:
                origin = found_locs[0][1]

        return origin, dest


# Alias tương thích ngược cho pipeline_orchestrator và test suite
extract_intent_fallback = StaticFallbackExtractor.extract


def generate_response_fallback(
    decision: RoutingDecision,
    computation: Optional[ComputationResult] = None,
    origin_name: Optional[str] = None,
    dest_name: Optional[str] = None,
) -> str:
    """Sinh câu trả lời tiếng Việt từ dữ kiện đã được pipeline tính.

    cho cả 5 nhánh của DeterministicRouter, kèm bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS).

    Args:
        decision: Nhánh xử lý và cảnh báo do router cung cấp.
        computation: Kết quả định tuyến, nếu có.
        origin_name: Tên điểm đi để hiển thị.
        dest_name: Tên điểm đến để hiển thị.

    Returns:
        Câu trả lời theo mẫu tĩnh, không gọi mô hình ngôn ngữ.
    """
    if decision.branch == RouteBranch.REFUSE:
        return f"⛔ [TỪ CHỐI YÊU CẦU] {decision.refusal_reason or 'Mình không thể xử lý yêu cầu này.'}"

    if decision.branch == RouteBranch.REPORT:
        data = decision.report_data or {}
        loc = data.get("location_name") or "khu vực bạn báo"
        depth = data.get("water_depth_cm")
        source = data.get("depth_source", "unknown")
        flood_status = data.get("flood_status")
        status_value = getattr(flood_status, "value", flood_status)
        label = {"dry": "khô ráo", "shallow": "ngập nhẹ", "deep": "ngập sâu"}.get(
            status_value if isinstance(status_value, str) else "", "chưa rõ")
        detail = f"Tình trạng: {label}."
        if depth is not None:
            if source == "representative":
                detail += f" Độ sâu khoảng {depth:g} cm."
            else:
                provenance = {"user_numeric": "do người dùng báo, chưa xác minh",
                              "unknown": "chưa rõ nguồn độ sâu"}.get(source, "chưa rõ nguồn độ sâu")
                detail += f" Độ sâu {depth:g} cm ({provenance})."
        if data.get("save_status") == "saved":
            return f"[GHI NHẬN BÁO NGẬP] Đã lưu báo cáo ở {loc}. {detail}"
        return f"[GHI NHẬN BÁO NGẬP] Chưa lưu được báo cáo ở {loc}. Bạn thử lại nhé. {detail}"

    if decision.branch == RouteBranch.CLARIFY:
        return f"❓ {decision.clarification_prompt or 'Bạn cho mình biết điểm đi và điểm đến nhé.'}"

    if not computation:
        if decision.reason_code == "NO_ROUTE_FOUND":
            return "⚠️ Không tìm được tuyến nối hai địa điểm trên dữ liệu đường hiện có."
        return "⚠️ Không thể tính toán lộ trình cho yêu cầu này."

    warn_prefix = ""
    if decision.branch == RouteBranch.WARN and decision.warning_messages:
        warn_prefix = "⚠️ [CẢNH BÁO RỦI RO CAO] " + " ".join(decision.warning_messages) + "\n\n"

    short_len = computation.shortest_path.total_length_m
    candidate = computation.flood_aware_path
    meets = computation.route_status == "meets_threshold"
    label = "Tuyến đạt ngưỡng mô hình" if meets else "Chỉ để tham khảo"
    reason = ""
    if computation.route_status == "reference_only":
        reason = "Chưa có tuyến đạt ngưỡng mô hình; tuyến dưới đây có đoạn vượt ngưỡng. "
    elif not meets:
        reason = "Chưa đủ dữ liệu để kiểm chứng ngưỡng của tuyến. "
    body = (
        f"{reason}Từ **{origin_name or 'điểm xuất phát'}** đến **{dest_name or 'điểm đến'}**:\n"
        f"- Tuyến ngắn nhất: **{short_len:.0f}m**, điểm rủi ro mô hình "
        f"{computation.shortest_path.average_risk_score * 100:.1f}/100.\n"
        f"- **{label}: {candidate.total_length_m:.0f}m**, điểm rủi ro mô hình "
        f"{candidate.average_risk_score * 100:.1f}/100; "
        + (
            # Hai tuyến trùng nhau: không viết "dài hơn 0m (0.0%), giảm điểm rủi ro 0.0%".
            "trùng tuyến ngắn nhất, không cần đi vòng.\n"
            if computation.distance_overhead_m < 1.0 else
            f"dài hơn {computation.distance_overhead_m:.0f}m ({computation.distance_overhead_percent:.1f}%), "
            f"giảm điểm rủi ro {computation.risk_reduction_percent:.1f}%.\n"
        )
        + "Số liệu là ước lượng theo mô hình, không cam kết 100% không ngập."
    )
    if meets and candidate.turn_by_turn_steps:
        body += "\nChỉ dẫn từng chặng:\n" + "\n".join(candidate.turn_by_turn_steps)
    return warn_prefix + body
