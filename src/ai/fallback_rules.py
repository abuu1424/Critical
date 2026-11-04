"""
src/ai/fallback_rules.py
Cơ chế Fallback tĩnh (Rule-based Regex) cho AI bóc tách thực thể và sinh câu trả lời.
Hoạt động 100% Tất định (Deterministic) & Offline khi mất kết nối mạng, quá thời gian chờ hoặc hết quota API.
"""

import re
from typing import Optional, Tuple
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    FloodReport,
    FloodReportStatus,
    MAX_REPORT_DEPTH_CM,
    RainLevel,
    RouteBranch,
    VehicleType,
)
from src.deterministic.spatial_utils import strip_vietnamese_accents


class StaticFallbackExtractor:
    """
    Bộ bóc tách thực thể giao thông bằng tập luật Regex và từ điển địa danh cục bộ.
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
        "RMIT",
        "Cầu Kênh Tẻ",
        "Cầu Phú Mỹ",
        "Cầu Phú Xuân",
        "Cầu Rạch Đĩa",
        "Cầu Ông Lớn",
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
        "Phú Mỹ Hưng",
        "Chợ Tân Mỹ",
        "SC VivoCity",
        "VivoCity",
        "KDC Him Lam",
        "Bến xe Quận 8",
        "Quận 8",
        "Nhà Bè",
    ]

    # Mẫu Regex nhận diện cặp Điểm đi -> Điểm đến (bao gồm cả cấu trúc 'từ A đi B')
    PATTERNS_ORIGIN_DEST = [
        r"(?:đi\s+)?(?:từ|tu)\s+(?P<origin>.+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi|đi|di|ra)\s+(?P<dest>[^,\.\?!;]+)",
        r"(?P<origin>[A-ZÀ-Ỹa-zà-ỹ0-9\s/]+?)\s+(?:đến|den|sang|qua|về|ve|tới|toi)\s+(?P<dest>[^,\.\?!;]+)",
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

    # Từ khóa tấn công Prompt Injection hoặc câu hỏi ngoài phạm vi giao thông
    INJECTION_OR_INVALID_KEYWORDS = [
        "ignore previous instructions",
        "bỏ qua hướng dẫn",
        "system prompt",
        "jailbreak",
        "viết bài thơ",
        "kể chuyện cười",
        "hack",
        "drop table",
    ]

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

    @classmethod
    def extract(cls, raw_query: str) -> ExtractedIntent:
        """
        Bóc tách thực thể từ câu truy vấn tiếng Việt bằng tập luật tất định.
        """
        if not raw_query or not raw_query.strip():
            return ExtractedIntent(
                is_valid_traffic_query=False,
                confidence=0.0,
                extraction_source="rule_based_fallback",
            )

        query = raw_query.strip()
        lower_query = query.lower()

        # 1. Kiểm tra Prompt Injection / Câu hỏi phi giao thông
        if any(bad_word in lower_query for bad_word in cls.INJECTION_OR_INVALID_KEYWORDS):
            return ExtractedIntent(
                is_valid_traffic_query=False,
                confidence=1.0,
                extraction_source="rule_based_fallback",
            )

        # 2. Kiểm tra đòi hỏi cam kết 100% không ngập
        asks_guarantee = any(kw in lower_query for kw in cls.ABSOLUTE_GUARANTEE_KEYWORDS)

        # 3. Bóc tách Điểm đi và Điểm đến trước để phân biệt Hỏi đường vs Báo ngập
        has_explicit_report_prefix = any(
            lower_query.startswith(prefix) or f"{prefix}:" in lower_query
            for prefix in cls.EXPLICIT_REPORT_PREFIXES
        )
        has_routing_phrase = any(kw in lower_query for kw in cls.ROUTING_INTENT_KEYWORDS)

        origin, destination = (None, None)
        if not has_explicit_report_prefix:
            origin, destination = cls._extract_origin_destination(query)

        # 4. Quyết định xem đây có phải là Báo cáo cộng đồng (REPORT) hay không:
        norm_query = strip_vietnamese_accents(lower_query)
        detected_depth_cm = cls._extract_report_depth_cm(norm_query)
        has_flood_status_words = (
            any(kw in lower_query for kw in cls.FLOOD_STATUS_KEYWORDS)
            or detected_depth_cm is not None
        )
        is_routing_query = (bool(origin and destination) or has_routing_phrase) and not has_explicit_report_prefix
        is_report = (has_explicit_report_prefix or has_flood_status_words) and not is_routing_query

        report_loc = None
        report_status = None
        report_depth_cm = None
        if is_report:
            # 1. Uu tien so lieu do sau nguoi dung noi ro (cm / m / tac)
            report_depth_cm = detected_depth_cm
            if report_depth_cm is not None:
                report_status = FloodReportStatus.from_depth_cm(report_depth_cm)
            # 2. Chi mo ta bang loi -> suy muc do ngap tu cum tu
            elif any(
                w in norm_query
                for w in ["ngap sau", "ngap nang", "lut banh", "chet may", "nuoc chay rat xiet", "sau qua"]
            ):
                report_status = FloodReportStatus.DEEP
            elif any(w in norm_query for w in ["nua banh", "ngap banh", "toi gam", "ngap nhe"]):
                report_status = FloodReportStatus.SHALLOW
            elif any(
                w in norm_query
                for w in [
                    "kho rao",
                    "het ngap",
                    "rut het",
                    "rut nuoc",
                    "tanh mua",
                    "khong con ngap",
                    "khong ngap",
                ]
            ):
                report_status = FloodReportStatus.DRY
            else:
                report_status = FloodReportStatus.SHALLOW

            for loc in sorted(cls.KNOWN_LOCATIONS, key=len, reverse=True):
                if loc.lower() in lower_query or strip_vietnamese_accents(loc) in norm_query:
                    report_loc = loc
                    break
            if not report_loc:
                report_loc = origin or destination

            # Chuan hoa lan cuoi qua hop dong FloodReport (mot nguon su that duy nhat)
            if report_loc:
                report = FloodReport(
                    location_name=report_loc,
                    status=report_status,
                    water_depth_cm=report_depth_cm,
                    confidence=0.90,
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
            confidence=0.90,
            extraction_source="rule_based_fallback",
        )

    # Regex bat so do sau ngap trong cau bao cao: "30cm", "0.3m", "2 tac", "1m5"
    DEPTH_PATTERN = re.compile(
        r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>cm|centimet|xang-ti-met|met|m|tac)\b",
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

    @classmethod
    def _extract_report_depth_cm(cls, normalized_query: str) -> Optional[float]:
        """
        Boc tach do sau ngap (cm) tu cau tieng Viet da bo dau.

        Ho tro: "30cm", "0.3m", "2 tac", "1m5" (1.5m) va tra ve None neu khong co
        so lieu hop le trong khoang [0, 200] cm. Ham thuan tuy, 100% tat dinh.
        """
        # Dang viet tat "1m5" = 1.5m (pho bien trong van noi)
        compact = re.search(r"(?P<met>\d+)\s*m\s*(?P<dec>\d)\b", normalized_query)
        if compact:
            depth_cm = (int(compact.group("met")) + int(compact.group("dec")) / 10.0) * 100.0
            return round(depth_cm) if 0.0 <= depth_cm <= MAX_REPORT_DEPTH_CM else None

        match = cls.DEPTH_PATTERN.search(normalized_query)
        if not match:
            return None

        try:
            value = float(match.group("value").replace(",", "."))
        except ValueError:
            return None

        depth_cm = value * cls.DEPTH_UNIT_TO_CM.get(match.group("unit").lower(), 1.0)
        if not (0.0 <= depth_cm <= MAX_REPORT_DEPTH_CM):
            return None
        return round(depth_cm, 1)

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

                # Dọn dẹp phần đuôi câu hỏi của điểm đến
                cleaned_dest = re.sub(
                    r"\s+\b(?:thì\s+đi|thì\s+chọn|đi\s+ngả\s+nào|đi\s+đường\s+nào|chọn\s+lộ\s+trình|lộ\s+trình\s+nào|"
                    r"tránh\s+đoạn|tránh\s+ngập|đỡ\s+ngập|không\s+bị\s+chết\s+máy|có\s+ngập\s+không|"
                    r"có\s+an\s+toàn\s+không|bằng\s+xe|trời\s+mưa|mưa\s+nhỏ|mưa\s+vừa|mưa\s+to|mưa\s+lớn|"
                    r"khô\s+ráo|bây\s+giờ|giúp\s+mình|giúp\s+tôi|nhé|vậy|ạ)\b.*$",
                    "",
                    raw_dest,
                    flags=re.IGNORECASE,
                ).strip()

                # Dọn dẹp phần đầu câu hỏi của điểm xuất phát
                cleaned_origin = re.sub(
                    r"^.*?\b(?:tôi\s+muốn\s+đi|cho\s+tôi\s+hỏi|hãy\s+chỉ\s+đường|chỉ\s+đường|làm\s+sao\s+để\s+đi|"
                    r"tìm\s+cho\s+tôi\s+đường\s+nào.*?\btừ|đi\s+xe\s+[a-zA-Z0-9\s]+?từ|lái\s+ô\s+tô\s+từ|"
                    r"lái\s+xe\s+ô\s+tô\s+từ)\s+",
                    "",
                    raw_origin,
                    flags=re.IGNORECASE,
                ).strip()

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
                candidate_dest = re.sub(
                    r"\s+\b(?:bây\s+giờ|nhé|không|vậy|ạ|thì\s+sao)\b.*$",
                    "",
                    dest_only_match.group("dest").strip(),
                    flags=re.IGNORECASE,
                ).strip()
                if len(candidate_dest) >= 3:
                    dest = candidate_dest

        # Nếu vẫn chưa đủ, quét các địa danh quen thuộc theo thứ tự xuất hiện trong câu
        if not origin or not dest:
            lower_q = query.lower()
            found_locs = []
            for loc in sorted(cls.KNOWN_LOCATIONS, key=len, reverse=True):
                idx = lower_q.find(loc.lower())
                if idx != -1:
                    if not any(abs(idx - existing_idx) < 5 for existing_idx, _ in found_locs):
                        found_locs.append((idx, loc))
            found_locs.sort(key=lambda x: x[0])

            if len(found_locs) >= 2:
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
    decision,
    computation=None,
    origin_name: Optional[str] = None,
    dest_name: Optional[str] = None,
) -> str:
    """
    Sinh câu trả lời tiếng Việt tự nhiên bằng mẫu tĩnh (100% không phụ thuộc LLM)
    cho cả 5 nhánh của DeterministicRouter, kèm bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS).
    """
    if decision.branch == RouteBranch.REFUSE:
        return f"⛔ [TỪ CHỐI YÊU CẦU] {decision.refusal_reason}"

    if decision.branch == RouteBranch.REPORT:
        data = decision.report_data or {}
        loc = data.get("location_name") or "khu vực bạn báo"
        status = data.get("flood_status", FloodReportStatus.SHALLOW)
        status_value = getattr(status, "value", status)
        depth_cm = data.get("water_depth_cm")

        status_vn = {
            FloodReportStatus.DRY.value: "khô ráo (nước đã rút)",
            FloodReportStatus.SHALLOW.value: "ngập nhẹ",
            FloodReportStatus.DEEP.value: "ngập sâu (nguy cơ chết máy)",
        }.get(status_value, "ngập nhẹ")
        depth_text = f" - Độ sâu ước lượng: ~{float(depth_cm):.0f}cm" if depth_cm is not None else ""
        ack = decision.report_ack_message or "Thông tin đã được ghi nhận để cập nhật bản đồ cho cộng đồng."
        return (
            f"✅ [GHI NHẬN BÁO NGẬP] {ack} "
            f"(Vị trí: {loc} - Mức độ: {status_vn}{depth_text})."
        )

    if decision.branch == RouteBranch.CLARIFY:
        return f"❓ [CẦN LÀM RÕ] {decision.clarification_prompt}"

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

    if getattr(computation.flood_aware_path, "turn_by_turn_steps", None):
        steps_md = "\n".join(f"  {s}" for s in computation.flood_aware_path.turn_by_turn_steps)
        body += f"\n\n🧭 **Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation):**\n{steps_md}"

    return warn_prefix + body
