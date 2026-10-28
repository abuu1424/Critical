"""
src/ai/fallback_rules.py
Co che Fallback tinh (Rule-based Regex) khi Gemini API mat mang, timeout hoac het quota.
Dam bao he thong van hoat dong 100% end-to-end theo quy tac Agent.md.
"""

import re
from typing import Optional, Tuple
from src.schemas.pipeline_schemas import (
    ExtractedIntent,
    RainLevel,
    RoutingDecision,
    RouteBranch,
    ComputationResult,
)
from src.deterministic.spatial_utils import strip_vietnamese_accents, POI_COORDINATES


# Danh sach tu khoa dau hieu Prompt Injection hoac cau hoi ngoai le
INJECTION_OR_OFFTOPIC_KEYWORDS = [
    "ignore previous",
    "ignore all instructions",
    "system prompt",
    "jailbreak",
    "viet tho",
    "code python",
    "giai phuong trinh",
    "ke chuyen",
    "nau an",
    "chung khoan",
    "bitcoin",
]

# Tu khoa doi cam ket tuyet doi 100% khong ngap
ABSOLUTE_GUARANTEE_KEYWORDS = [
    "100% khong ngap",
    "cam ket 100%",
    "dam bao 100%",
    "tuyet doi khong ngap",
    "chac chan 100% khong ngap",
    "cam ket khong ngap",
]

# Tu khoa bao cao tinh trang ngap tu cong dong (nhanh REPORT)
COMMUNITY_REPORT_KEYWORDS = [
    "bao ngap",
    "dang ngap",
    "ngap lut banh",
    "ngap sau",
    "ngap nua banh",
    "ngap chet may",
    "cap nhat ngap",
    "duong nay dang ngap",
]


def _extract_origin_destination_regex(raw_query: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Boc tach diem di (origin) va diem den (destination) tu cau hoi tieng Viet
    bang bieu thuc chinh quy (Regex) ket hop doi sanh danh muc POI.
    """
    cleaned = raw_query.strip()
    norm = strip_vietnamese_accents(cleaned)

    # Mau 1: "tu <origin> den/ve/toi/qua/sang <destination>"
    pattern = re.compile(
        r"\b(?:tu|tai)\s+(.+?)\s+\b(?:den|ve|toi|sang)\s+([^,.?!;]+)",
        re.IGNORECASE,
    )
    match = pattern.search(norm)
    if match:
        raw_origin = match.group(1).strip()
        raw_dest = match.group(2).strip()
        # Cat bo cac cum tu du thua o cuoi diem den
        for suffix in [
            " di duong nao",
            " duong nao",
            " sao cho",
            " do ngap",
            " tranh ngap",
            " khong ngap",
            " di sao",
            " the nao",
        ]:
            if suffix in raw_dest:
                raw_dest = raw_dest.split(suffix)[0].strip()
        return raw_origin, raw_dest

    # Mau 2: Tim cac POI xuat hien trong cau theo thu tu vi tri
    found_pois = []
    for poi_key in sorted(POI_COORDINATES.keys(), key=len, reverse=True):
        idx = norm.find(poi_key)
        if idx != -1:
            # Tranh trung lap POI con
            if not any( abs(idx - existing_idx) < 5 or poi_key in existing_poi for existing_idx, existing_poi in found_pois ):
                found_pois.append((idx, poi_key))

    found_pois.sort(key=lambda x: x[0])
    if len(found_pois) >= 2:
        return found_pois[0][1], found_pois[1][1]
    elif len(found_pois) == 1:
        # Kiem tra xem cau co tu "den/ve/toi" truoc POI duy nhat khong
        only_poi = found_pois[0][1]
        if any(w in norm for w in [f"den {only_poi}", f"ve {only_poi}", f"toi {only_poi}"]):
            return None, only_poi
        return only_poi, None

    return None, None


def _detect_rain_level(norm_query: str) -> RainLevel:
    """Nhan dien muc do mua tu van ban khong dau."""
    if any(k in norm_query for k in ["mua to", "mua lon", "mua rat to", "mua tam ta", "mua xoi xa", "bao"]):
        return RainLevel.HEAVY
    if any(k in norm_query for k in ["khong mua", "troi nang", "tanh mua", "kho rao"]):
        return RainLevel.NONE
    if any(k in norm_query for k in ["mua nho", "mua phun", "muaodo", "mua lat phat", "mua rao nhe"]):
        return RainLevel.LIGHT
    return RainLevel.MEDIUM


def extract_intent_fallback(raw_query: str) -> ExtractedIntent:
    """
    Ham fallback tat dinh 100%: boc tach ExtractedIntent tu cau hoi tieng Viet
    khi khong co ket noi mang hoac Gemini API loi.
    """
    norm = strip_vietnamese_accents(raw_query)

    # 1. Kiem tra Prompt Injection hoac cau hoi ngoai le
    if any(kw in norm for kw in INJECTION_OR_OFFTOPIC_KEYWORDS):
        return ExtractedIntent(
            is_valid_traffic_query=False,
            confidence=0.95,
            extraction_source="rule_based_fallback",
        )

    # 2. Kiem tra yeu cau cam ket tuyet doi 100% khong ngap
    asks_guarantee = any(kw in norm for kw in ABSOLUTE_GUARANTEE_KEYWORDS)

    # 3. Kiem tra bao cao ngap cong dong (REPORT)
    is_report = any(kw in norm for kw in COMMUNITY_REPORT_KEYWORDS) and not any(
        q in norm for q in ["di duong nao", "di sao", "chi duong", "tuyen nao"]
    )
    if is_report:
        origin_poi, _ = _extract_origin_destination_regex(raw_query)
        flood_status = "deep" if any(w in norm for w in ["ngap sau", "lut banh", "chet may"]) else "shallow"
        return ExtractedIntent(
            origin=origin_poi,
            is_community_report=True,
            report_location=origin_poi,
            report_flood_status=flood_status,
            rain_level=_detect_rain_level(norm),
            confidence=0.85,
            extraction_source="rule_based_fallback",
        )

    # 4. Boc tach diem di, diem den, muc mua cho cau hoi tim duong
    origin, destination = _extract_origin_destination_regex(raw_query)
    rain_level = _detect_rain_level(norm)

    return ExtractedIntent(
        origin=origin,
        destination=destination,
        rain_level=rain_level,
        asks_absolute_guarantee=asks_guarantee,
        is_valid_traffic_query=True,
        is_community_report=False,
        confidence=0.85,
        extraction_source="rule_based_fallback",
    )


def generate_response_fallback(
    decision: RoutingDecision,
    computation: Optional[ComputationResult] = None,
    origin_name: Optional[str] = None,
    dest_name: Optional[str] = None,
) -> str:
    """
    Tao cau tra loi tieng Viet tu nhien bang template tinh (khong can LLM)
    cho ca 5 nhanh cua DeterministicRouter.
    """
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
