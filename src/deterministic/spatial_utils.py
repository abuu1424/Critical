"""
src/deterministic/spatial_utils.py
Định vị địa danh đa tầng (3-Tier Offline Geocoding) và tính toán không gian.
Hoạt động 100% Tất định (Deterministic) & Offline:
- Tầng 1: Chuẩn hóa địa chỉ (tự động bóc tách số nhà, hẻm, tiền tố đường/quận) + Tra cứu từ điển POI/Trục đường chính.
- Tầng 2: Truy vấn trực tiếp CSDL SQLite (8,620 tuyến đường thực tế tại Quận 7, Quận 8, Nhà Bè).
- Tầng 3: So khớp chuỗi con không dấu (Fuzzy Substring Matching).
"""

import json
import math
import os
import re
import sqlite3
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from shapely import wkt
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import nearest_points

from src.deterministic.boundary import detect_explicit_outside_district, is_within_south_saigon
from src.deterministic.coordinate_input import parse_coordinates


_WS_RE = re.compile(r"\s+")
_DASH_RE = re.compile(r"\s*[—–]\s*")
_HYPHEN_ADMIN_RE = re.compile(
    r"\s+-\s+(?=(?:quan\s*\d+|q\.?\s*\d+|huyen\s*nha\s*be|nha\s*be|tp\.?\s*hcm|sai\s*gon)\b)"
)
_DUONG_SO_RE = re.compile(r"^duong\s+so\s+\d+\b")
_HOUSE_NUM_RE = re.compile(
    r"^(?:so\s+|hem\s+|ngo\s+)?\d+[a-z0-9/\-]*\s+(?:(?:duong(?!\s+(?:quang\s+dong|ba\s+trac|cat\s+loi)\b)|pho|hem|quoc lo|tinh lo|dai lo)\s+(?!so\b))?"
)
_PREFIX_RE = re.compile(
    r"^(?:duong(?!\s+(?:quang\s+dong|ba\s+trac|cat\s+loi)\b)|dai lo|pho|tuyen|khu vuc|dia diem|o|tai)\s+"
)
_ADMIN_SUFFIX_RE = re.compile(
    r"\s*(?:,|\s+)\b(?:quan\s*7|q\.?\s*7|quan\s*8|q\.?\s*8|quan\s*4|q\.?\s*4|huyen\s*nha\s*be|nha\s*be|tp\.?\s*hcm)\b.*$"
    r"|\s*,\s*\bsai\s*gon\b.*$"
)
_CAMEL_SPLIT_RE = re.compile(r"([a-zđ])([A-ZĐ])")
_SHORT_ROAD_PREFIX_RE = re.compile(r"^(?:duong|dai lo|pho|tuyen)\s+")
_WKT_PT_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)")
_DIGIT_DASH_RE = re.compile(r"(?<=\d)\s*[–—]\s*(?=\d)")
_WARD_SUFFIX_RE = re.compile(
    r"(?:,|\s+)\b(?:p\.?\s*\d+|p\.\s*[a-z0-9]+(?:\s+[a-z0-9]+){0,3}|phuong\s+[a-z0-9]+(?:\s+[a-z0-9]+){0,3}|xa\s+[a-z0-9]+(?:\s+[a-z0-9]+){0,3})\b.*$"
)

DISTRICT_BOUNDS: Dict[str, Tuple[float, float, float, float]] = {
    "quan 7": (10.695, 10.770, 106.688, 106.765),
    "quan 8": (10.700, 10.765, 106.610, 106.696),
    "nha be": (10.620, 10.732, 106.670, 106.785),
    "quan 4": (10.745, 10.775, 106.690, 106.725),
}


@dataclass(frozen=True)
class GeocodeResult:
    """Kết quả định vị địa danh kèm tọa độ, độ tin cậy và nguồn trích xuất."""

    coords: Tuple[float, float]
    confidence: str  # exact_poi | exact_housenumber | interpolated_along_street | street_centroid
    matched_name: str = ""
    source: str = "offline"


def strip_vietnamese_accents(text: str) -> str:
    """Xóa dấu tiếng Việt và chuyển về chữ thường để tìm kiếm bất biến."""
    if not text:
        return ""
    text = _CAMEL_SPLIT_RE.sub(r"\1 \2", text)
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return _WS_RE.sub(" ", text).lower().strip()


def _expand_street_abbreviations(norm_text: str) -> str:
    """Mở rộng các từ viết tắt tên đường phổ biến trong tiếng Việt."""
    if not norm_text:
        return norm_text
    norm_text = re.sub(r"\bng\.?\s+huu\s+tho\b", "nguyen huu tho", norm_text)
    norm_text = re.sub(r"\btxs\b", "tran xuan soan", norm_text)
    norm_text = re.sub(r"\btqb\b", "ta quang buu", norm_text)
    norm_text = re.sub(r"\bhtp\b", "huynh tan phat", norm_text)
    norm_text = re.sub(r"\bnvl\b", "nguyen van linh", norm_text)
    norm_text = re.sub(r"\bpth\b", "pham the hien", norm_text)
    norm_text = re.sub(r"\blvl\b", "le van luong", norm_text)
    return norm_text


def clean_address_query(raw_location: str) -> str:
    """
    Làm sạch địa chỉ tiếng Việt có kèm số nhà hoặc tiền tố hành chính.
    Ví dụ:
      - '28 đường Phạm Thế Hiển' -> 'pham the hien'
      - 'số 14 Lê Văn Linh, Quận 4' -> 'le van linh'
      - 'đường Lê Văn Lương Nhà Bè' -> 'le van luong'
      - 'Đường Cao Lỗ — Quận 8' -> 'cao lo'
    """
    norm = strip_vietnamese_accents(raw_location)
    if not norm:
        return ""

    # 0. Chuẩn hóa dấu gạch ngang dài — hoặc – thành dấu phẩy ',' trước khi cắt hậu tố Quận/Huyện
    norm = _DASH_RE.sub(", ", norm)
    norm = _HYPHEN_ADMIN_RE.sub(", ", norm)

    # 1. Bảo toàn tên Đường số nếu đứng đầu câu (VD: 'duong so 7' -> 'duong so 7')
    if not _DUONG_SO_RE.match(norm):
        # Chỉ cắt số nhà / hẻm ở đầu câu khi phía sau còn tên đường (không cắt mất 'so X' của 'duong so X')
        stripped_num = _HOUSE_NUM_RE.sub("", norm).strip()
        if stripped_num:
            norm = stripped_num

    # 2. Loại bỏ tiền tố 'duong / pho / tuyen / khu vuc' nếu đứng đầu mà không phải 'duong so'
    if not _DUONG_SO_RE.match(norm):
        norm = _PREFIX_RE.sub("", norm).strip()

    # 3. Loại bỏ hậu tố quận/huyện/thành phố ở cuối (trừ khi toàn bộ chuỗi chính là tên Quận/Huyện)
    stripped_suffix = _ADMIN_SUFFIX_RE.sub("", norm).strip()

    result = stripped_suffix.rstrip(" ,") if len(stripped_suffix) >= 3 else norm
    return _expand_street_abbreviations(result)


def _detect_district_hint(norm_text: str) -> Optional[str]:
    """Nhận diện gợi ý Quận/Huyện từ chuỗi đã bỏ dấu để phân giải đường kéo dài nhiều quận."""
    if re.search(r"\b(?:nha be|huyen nha be)\b", norm_text):
        return "nha be"
    if re.search(r"\b(?:quan 8|q\.?\s*8)\b", norm_text):
        return "quan 8"
    if re.search(r"\b(?:quan 7|q\.?\s*7)\b", norm_text):
        return "quan 7"
    if re.search(r"\b(?:quan 4|q\.?\s*4)\b", norm_text):
        return "quan 4"
    return None


def extract_house_number_and_street(
    raw_location: str,
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    """
    Tách số nhà (cả dạng nguyên như '15' hoặc chuỗi '281a', '547-549') và tên đường chuẩn hóa.
    Giữ nguyên các đường mang tên số như 'Đường số 7' và họ tên bắt đầu bằng 'Dương' (như 'Dương Quang Đông').

    Trả về: (house_num_str, house_num_int, street_norm, district_hint)
    """
    raw_text = (raw_location or "").strip()
    norm = strip_vietnamese_accents(raw_text)
    if not norm:
        return None, None, "", None

    norm = _DIGIT_DASH_RE.sub("-", norm)
    district_hint = _detect_district_hint(norm)

    # Giữ nguyên họ 'Dương' (không có dấu gạch ngang đ/Đ) khi chuỗi gốc có dấu tiếng Việt
    raw_head = re.split(r"[,—–]", raw_text, maxsplit=1)[0].strip()
    raw_no_d = raw_head.lower()
    has_viet_accents = raw_head != strip_vietnamese_accents(raw_head)

    norm_admin = _DASH_RE.sub(", ", norm)
    norm_admin = _HYPHEN_ADMIN_RE.sub(", ", norm_admin)
    segments = [seg.strip() for seg in norm_admin.split(",") if seg.strip()]
    head = segments[0] if segments else norm_admin

    if not _DUONG_SO_RE.match(head):
        m_num = re.match(
            r"^(?:so\s+|hem\s+|ngo\s+)?(\d+[a-z0-9/\-]*)\s+(.+)$",
            head,
        )
        if m_num:
            cand_num = m_num.group(1).strip()
            cand_rest = m_num.group(2).strip()
            if not re.match(r"^(?:quan|q\.?|huyen|phuong|p\.?|xa)\s*\d*\b", cand_rest):
                if (
                    (has_viet_accents and re.search(rf"^{re.escape(cand_num)}\s+dương\b", raw_no_d))
                    or re.match(r"^duong\s+so\s+\d+[a-z0-9]*\b", cand_rest)
                ):
                    street_clean = cand_rest
                else:
                    street_clean = _PREFIX_RE.sub("", cand_rest).strip()
                street_clean = _ADMIN_SUFFIX_RE.sub("", street_clean).strip(" ,")
                street_clean = _WARD_SUFFIX_RE.sub("", street_clean).strip(" ,")
                street_clean = _expand_street_abbreviations(street_clean)
                m_int = re.match(r"^(\d+)", cand_num)
                num_int = int(m_int.group(1)) if m_int else None
                if street_clean and not street_clean.startswith("so "):
                    return cand_num, num_int, street_clean, district_hint

    cleaned = clean_address_query(raw_location)
    cleaned = _WARD_SUFFIX_RE.sub("", cleaned).strip(" ,") or cleaned
    return None, None, cleaned, district_hint


# Danh mục tọa độ (lat, lon) chuẩn bám đúng tâm mặt đường OpenStreetMap cho Quận 7, Quận 8, Nhà Bè & Giáp ranh
POI_COORDINATES: Dict[str, Tuple[float, float]] = {
    # --- Trung tâm thương mại, Khu vui chơi, Đại học & Bệnh viện lớn (Quận 7) ---
    "lotte mart q7": (10.740447, 106.700887),
    "lotte mart quan 7": (10.740447, 106.700887),
    "lotte mart": (10.740447, 106.700887),
    "lotte quan 7": (10.740447, 106.700887),
    "lote mart q7": (10.740447, 106.700887),
    "lote mart": (10.740447, 106.700887),
    "lotte": (10.740447, 106.700887),
    "vietopia": (10.741850, 106.699350),
    "khu vui choi vietopia": (10.741850, 106.699350),
    "vietopia quan 7": (10.741850, 106.699350),
    "vietopia him lam": (10.741850, 106.699350),
    "artinus": (10.742200, 106.698500),
    "artinus 3d": (10.742200, 106.698500),
    "dai hoc ton duc thang": (10.733051, 106.699864),
    "dh ton duc thang": (10.733051, 106.699864),
    "dh tdt": (10.733051, 106.699864),
    "ton duc thang": (10.733051, 106.699864),
    "tdtu": (10.733051, 106.699864),
    "nha thi dau dai hoc ton duc thang": (10.732400, 106.698800),
    "dai hoc rmit": (10.728704, 106.694347),
    "dh rmit": (10.728704, 106.694347),
    "rmit": (10.728704, 106.694347),
    "rmti": (10.728704, 106.694347),
    "hoc vien canh sat nhan dan": (10.735800, 106.695200),
    "hoc vien canh sat": (10.735800, 106.695200),
    "truong dai hoc canh sat": (10.735800, 106.695200),
    "dai hoc canh sat": (10.735800, 106.695200),
    "dh canh sat": (10.735800, 106.695200),
    "san cau long dai hoc canh sat": (10.735800, 106.695200),
    "dai hoc tai chinh marketing": (10.747500, 106.711500),
    "dh tai chinh marketing": (10.747500, 106.711500),
    "ufm": (10.747500, 106.711500),
    "dai hoc nguyen tat thanh": (10.742800, 106.703200),
    "dh nguyen tat thanh": (10.742800, 106.703200),
    "nttu": (10.742800, 106.703200),
    "dai hoc kinh te tphcm nam sai gon": (10.713500, 106.652500),
    "ueh nam sai gon": (10.713500, 106.652500),
    "ueh nguyen van linh": (10.713500, 106.652500),
    "truong quoc te vfis": (10.730500, 106.698200),
    "vfis": (10.730500, 106.698200),
    "truong quoc te phan lan": (10.730500, 106.698200),
    "truong quoc te canada": (10.722500, 106.723500),
    "cis": (10.722500, 106.723500),
    "canadian international school": (10.722500, 106.723500),
    "truong dinh thien ly": (10.728200, 106.717800),
    "dinh thien ly": (10.728200, 106.717800),
    "lawrence s ting": (10.728200, 106.717800),
    "truong quoc te nam sai gon": (10.729500, 106.718500),
    "truong nam sai gon": (10.729500, 106.718500),
    "ssic": (10.729500, 106.718500),
    "truong quoc te dai bac": (10.728000, 106.719000),
    "truong quoc te nhat ban": (10.727500, 106.720000),
    "truong quoc te han quoc": (10.727000, 106.721000),
    "thpt le thanh ton": (10.740500, 106.711500),
    "thpt ngo quyen": (10.734500, 106.728500),
    "crescent mall": (10.729720, 106.720830),
    "crecent mall": (10.729720, 106.720830),
    "crescentmall": (10.729720, 106.720830),
    "crescentmall q7": (10.729720, 106.720830),
    "phu my hung": (10.728500, 106.718500),
    "vivo city": (10.730250, 106.703250),
    "sc vivocity": (10.730250, 106.703250),
    "sc vivocitty": (10.730250, 106.703250),
    "vivocity": (10.730250, 106.703250),
    "vivocitty": (10.730250, 106.703250),
    "big c nguyen thi thap": (10.739500, 106.716500),
    "go nguyen thi thap": (10.739500, 106.716500),
    "sieu thi go quan 7": (10.739500, 106.716500),
    "coopmart huynh tan phat": (10.728500, 106.735500),
    "coopmart nguyen van linh": (10.729500, 106.712500),
    "cho tan my": (10.738784, 106.711214),
    "tan my": (10.738784, 106.711214),
    "cho tan quy": (10.745200, 106.708800),
    "cho tan thuan": (10.755000, 106.721000),
    "cho phuoc long": (10.725800, 106.728500),
    "kdc him lam": (10.742587, 106.701271),
    "khu do thi him lam": (10.742587, 106.701271),
    "khu dan cu him lam": (10.742587, 106.701271),
    "him lam": (10.742587, 106.701271),
    "kdc trung son": (10.741249, 106.696083),
    "khu dan cu trung son": (10.741249, 106.696083),
    "trung son": (10.741249, 106.696083),
    "sunrise city": (10.740850, 106.701650),
    "sunrise city central": (10.739500, 106.701200),
    "sunrise city north": (10.741800, 106.701800),
    "sunrise city south": (10.738200, 106.700800),
    "sunrise riverside": (10.716500, 106.700500),
    "hoang anh thanh binh": (10.744500, 106.702500),
    "chung cu hoang anh thanh binh": (10.744500, 106.702500),
    "sky garden": (10.730500, 106.707500),
    "skygarden": (10.730500, 106.707500),
    "sky garden 1": (10.730500, 106.708500),
    "sky garden 2": (10.730500, 106.707500),
    "sky garden 3": (10.730500, 106.706500),
    "midtown": (10.724500, 106.721500),
    "phu my hung midtown": (10.724500, 106.721500),
    "laluna cafe": (10.724500, 106.721500),
    "jamona city": (10.736500, 106.734500),
    "jamona": (10.736500, 106.734500),
    "jamona golden silk": (10.744500, 106.731500),
    "kdc nam long": (10.743500, 106.733500),
    "khu dan cu nam long": (10.743500, 106.733500),
    "nam long quan 7": (10.743500, 106.733500),
    "nam long tran trong cung": (10.743500, 106.733500),
    "kdc tan quy dong": (10.735500, 106.702500),
    "khu dan cu tan quy dong": (10.735500, 106.702500),
    "tan quy dong": (10.735500, 106.702500),
    "eco green": (10.748500, 106.718500),
    "eco green saigon": (10.748500, 106.718500),
    "era town": (10.713500, 106.731500),
    "chung cu duc khanh": (10.713500, 106.731500),
    "kdc phu my": (10.715500, 106.729500),
    "khu dan cu phu my": (10.715500, 106.729500),
    "riviera point": (10.732500, 106.726500),
    "the infiniti": (10.732500, 106.726500),
    "scenic valley": (10.729500, 106.719500),
    "happy valley": (10.728500, 106.716500),
    "benh vien fv": (10.729900, 106.722500),
    "bv fv": (10.729900, 106.722500),
    "benh vien phap viet": (10.729900, 106.722500),
    "benh vien tim tam duc": (10.730800, 106.722200),
    "benh vien tam duc": (10.730800, 106.722200),
    "bv tim tam duc": (10.730800, 106.722200),
    "bv tam duc": (10.730800, 106.722200),
    "tim tam duc": (10.730800, 106.722200),
    "tam duc": (10.730800, 106.722200),
    "benh vien quan 7": (10.737500, 106.724200),
    "bv quan 7": (10.737500, 106.724200),
    "trung tam y te quan 7": (10.738000, 106.725000),
    "khu che xuat tan thuan": (10.758000, 106.732000),
    "kcx tan thuan": (10.758000, 106.732000),
    "secc": (10.731800, 106.723800),
    "trung tam hoi cho va trien lam sai gon": (10.731800, 106.723800),
    "ubnd quan 7": (10.734500, 106.730500),
    "cong vien canh doi": (10.726000, 106.722000),
    "cong vien saigon wonderland": (10.728750, 106.711500),
    "cong vien sai gon wonderland": (10.728750, 106.711500),
    "cong vien wonderland": (10.728750, 106.711500),
    "saigon wonderland": (10.728750, 106.711500),
    "khu vui choi saigon wonderland": (10.728750, 106.711500),
    "cong vien huong tram": (10.744200, 106.721800),
    "cong vien phu xuan": (10.695800, 106.737500),
    "cong vien ta quang buu": (10.739400, 106.681200),
    "truong thpt nam sai gon": (10.729500, 106.718500),
    "thpt nam sai gon": (10.729500, 106.718500),
    "truong thpt luong van can": (10.739954, 106.668936),
    "thpt luong van can": (10.739954, 106.668936),
    "truong tieu hoc vo thi sau": (10.740800, 106.709500),
    "tieu hoc vo thi sau": (10.740800, 106.709500),
    "truong tieu hoc le van tam": (10.736200, 106.719200),
    "tieu hoc le van tam": (10.736200, 106.719200),
    "chua long hoa": (10.717753, 106.735645),
    "chua phap vo": (10.684067, 106.745318),
    "nha tho tan quy": (10.742900, 106.706800),
    "giao xu tan quy": (10.742900, 106.706800),
    "nha tho binh xuyen": (10.734600, 106.665800),
    "giao xu binh xuyen": (10.734600, 106.665800),
    "chung cu saigon south residences": (10.720704, 106.703640),
    "chung cu sai gon south residences": (10.720704, 106.703640),
    "saigon south residences": (10.720704, 106.703640),
    "chung cu hoang anh gia lai 3": (10.712500, 106.700800),
    "hoang anh gia lai 3": (10.712500, 106.700800),
    "chung cu belleza": (10.707098, 106.727053),
    "belleza": (10.707098, 106.727053),
    "cho phu xuan": (10.691200, 106.741800),
    "coopmart phu my hung": (10.729500, 106.712500),
    "co.opmart phu my hung": (10.729500, 106.712500),
    "cong vien ho ban nguyet": (10.725542, 106.717058),
    "cong vien ban nguyet": (10.725542, 106.717058),
    "ho ban nguyet": (10.725542, 106.717058),
    "khu ho ban nguyet": (10.725542, 106.717058),
    "ban nguyet": (10.725542, 106.717058),
    "cong vien anh sao": (10.728350, 106.719650),
    "cong vien hoa anh dao": (10.724500, 106.721500),
    "sakura park": (10.724500, 106.721500),
    "cong vien nam vien": (10.721500, 106.724500),
    "cong vien kenh dao": (10.729200, 106.716500),
    "cau anh sao": (10.728350, 106.719650),
    "cau phu thuan": (10.735000, 106.733000),
    "mixue quan 7": (10.733051, 106.700254),
    "greenpeak coffee": (10.733600, 106.700800),
    "noel entertainment": (10.732400, 106.700900),
    "quan chay thien tam": (10.732700, 106.700200),
    # --- Cầu & Nút giao trọng điểm (Quận 7 - Quận 8 - Nhà Bè) ---
    "cau kenh te": (10.746123, 106.701978),
    "cau ken te": (10.746123, 106.701978),
    "cau kenh te q7": (10.746123, 106.701978),
    "chan cau kenh te": (10.746123, 106.701978),
    "kenh te": (10.746123, 106.701978),
    "cau him lam": (10.743800, 106.696200),
    "cau rach bang": (10.737891, 106.703208),
    "cau rach bang 2": (10.737891, 106.703208),
    "cau d6": (10.733200, 106.698000),
    "duong d6": (10.733200, 106.698000),
    "cau phu my": (10.742890, 106.740759),
    "phu my": (10.742890, 106.740759),
    "cau tan thuan": (10.756200, 106.711500),
    "cau tan thuan 1": (10.756200, 106.711500),
    "cau tan thuan 2": (10.756200, 106.711500),
    "cau phu xuan": (10.707200, 106.735800),
    "phu xuan": (10.707200, 106.735800),
    "cau rach dia": (10.726500, 106.700800),
    "cau rach dia 2": (10.724800, 106.702500),
    "rach dia": (10.726500, 106.700800),
    "cau ong lon": (10.733500, 106.696500),
    "ong lon": (10.733500, 106.696500),
    "cau chu y": (10.749500, 106.684500),
    "cau nguyen tri phuong": (10.748500, 106.678500),
    "cau chanh hung": (10.742400, 106.678200),
    "cau hiep an": (10.743000, 106.676000),
    "cau mat": (10.745000, 106.683000),
    "cau ba tang": (10.732000, 106.645000),
    "cau nhi thien duong": (10.738000, 106.657000),
    "cau cha va": (10.748800, 106.660500),
    "cau long kieng": (10.702000, 106.703500),
    "cau phuoc long": (10.724000, 106.711500),
    "cau muong chuoi": (10.686000, 106.735000),
    "cau ba chiem": (10.665000, 106.742000),
    "cau hiep phuoc": (10.648000, 106.746000),
    "ben pha binh khanh": (10.668000, 106.755000),
    "pha binh khanh": (10.668000, 106.755000),
    "ben xe quan 8": (10.738800, 106.664500),
    "quan 7": (10.734500, 106.730500),
    "quan 8": (10.738000, 106.670000),
    "nha be": (10.695000, 106.738000),
    # --- Trọng điểm hành chính, Thương mại & Chung cư Quận 8 ---
    "parc mall": (10.739800, 106.682500),
    "aeon ta quang buu": (10.739800, 106.682500),
    "aeon mall ta quang buu": (10.739800, 106.682500),
    "aeon quan 8": (10.739800, 106.682500),
    "topaz elite": (10.738800, 106.679500),
    "topaz city": (10.738800, 106.679500),
    "central premium": (10.740500, 106.678000),
    "giai viet": (10.740500, 106.678000),
    "pegasuite": (10.735500, 106.661500),
    "the pegasuite": (10.735500, 106.661500),
    "tara residence": (10.735500, 106.663500),
    "carina plaza": (10.728500, 106.631500),
    "city gate": (10.728500, 106.631500),
    "diamond riverside": (10.728500, 106.631500),
    "kdc dai phuc": (10.723500, 106.681500),
    "khu dan cu dai phuc": (10.723500, 106.681500),
    "dai phuc green villas": (10.723500, 106.681500),
    "kdc phu loi": (10.711500, 106.638500),
    "khu dan cu phu loi": (10.711500, 106.638500),
    "benh vien quan 8": (10.741945, 106.677036),
    "bv quan 8": (10.741945, 106.677036),
    "trung tam y te quan 8": (10.741500, 106.678500),
    "tiem chung long chau binh dong": (10.741150, 106.656950),
    "long chau binh dong": (10.741150, 106.656950),
    "cho rach ong": (10.748500, 106.682500),
    "cho rach ong q8": (10.748500, 106.682500),
    "cho xom cui": (10.749000, 106.657500),
    "cho xom cui q8": (10.749000, 106.657500),
    "cho pham the hien": (10.742000, 106.678000),
    "cho nhi thien duong": (10.738500, 106.658000),
    "cho ba dinh": (10.746500, 106.668500),
    "ben binh dong": (10.749500, 106.667300),
    "tung thien vuong": (10.748300, 106.665200),
    "hung phu": (10.747000, 106.672700),
    "cao lo": (10.736000, 106.680100),
    "dai hoc cong nghe sai gon": (10.738500, 106.677500),
    "dh cong nghe sai gon": (10.738500, 106.677500),
    "dh cnsg": (10.738500, 106.677500),
    "cnsg": (10.738500, 106.677500),
    "stu": (10.738500, 106.677500),
    "stu q8": (10.738500, 106.677500),
    "ubnd quan 8": (10.742200, 106.677000),
    # --- Trọng điểm hành chính, Đô thị & KCN Huyện Nhà Bè ---
    "ubnd huyen nha be": (10.695000, 106.738000),
    "ubnd nha be": (10.695000, 106.738000),
    "trung tam y te huyen nha be": (10.694000, 106.736500),
    "benh vien huyen nha be": (10.718000, 106.702500),
    "benh vien nha be": (10.718000, 106.702500),
    "bv huyen nha be": (10.718000, 106.702500),
    "bv nha be": (10.718000, 106.702500),
    "khu cong nghiep hiep phuoc": (10.645000, 106.745000),
    "kcn hiep phuoc": (10.645000, 106.745000),
    "lang dai hoc": (10.718500, 106.701500),
    "lang dai hoc nha be": (10.718500, 106.701500),
    "kdc lang dai hoc": (10.718500, 106.701500),
    "hoang anh gold house": (10.711721, 106.701688),
    "an tien": (10.711721, 106.701688),
    "new saigon": (10.712500, 106.700800),
    "phu hoang anh": (10.710500, 106.701200),
    "celesta rise": (10.708500, 106.701500),
    "dragon city": (10.714500, 106.700500),
    "zeitgeist": (10.692500, 106.704500),
    "zeitgeist nha be": (10.692500, 106.704500),
    "gs metrocity": (10.692500, 106.704500),
    "kdc phu xuan": (10.698500, 106.734500),
    "cotec phu xuan": (10.698500, 106.734500),
    "xa phuoc kien": (10.714662, 106.699535),
    "phuoc kien": (10.714662, 106.699535),
    "xa phuoc loc": (10.711200, 106.693100),
    "phuoc loc": (10.711200, 106.693100),
    "xa nhon duc": (10.690000, 106.705000),
    "nhon duc": (10.690000, 106.705000),
    "xa long thoi": (10.675000, 106.730000),
    "long thoi": (10.675000, 106.730000),
    "xa hiep phuoc": (10.645000, 106.745000),
    "hiep phuoc": (10.645000, 106.745000),
    "dao su tich": (10.683700, 106.680300),
    # --- Các trục đường chính Quận 7, Quận 8, Nhà Bè & Giáp ranh ---
    "nguyen thi thap": (10.741249, 106.696083),
    "le van luong nha be": (10.714662, 106.699535),
    "duong le van luong nha be": (10.714662, 106.699535),
    "le van luong": (10.728843, 106.690866),
    "nguyen huu tho": (10.740447, 106.700887),
    "nguyen van linh": (10.728905, 106.700323),
    "huynh tan phat": (10.739805, 106.728077),
    "tran xuan soan": (10.746123, 106.701978),
    "pham the hien": (10.745658, 106.680369),
    "le van linh": (10.755375, 106.701789),
    "ta quang buu": (10.739045, 106.674580),
    "duong ba trac": (10.745000, 106.685000),
    "pham hung": (10.739045, 106.674580),
    "nguyen van cu": (10.748500, 106.687500),
    "lam van ben": (10.738784, 106.711214),
    "nguyen luong bang": (10.731033, 106.720309),
    "dao tri": (10.735000, 106.741000),
    "nguyen binh": (10.695500, 106.732000),
    # --- Địa danh NGOÀI vùng hỗ trợ (Dùng để kiểm thử nhánh REFUSE Out-of-Bounds) ---
    "ho guom": (21.028500, 105.854200),
    "ha noi": (21.028500, 105.854200),
    "cho ben thanh": (10.772500, 106.698000),
    "ben thanh": (10.772500, 106.698000),
    "quan 1": (10.775600, 106.701900),
    "quan 3": (10.784400, 106.684400),
    "quan 4": (10.757800, 106.701300),
    "quan 5": (10.754000, 106.663400),
    "quan 6": (10.748100, 106.635200),
    "quan 10": (10.774500, 106.667900),
    "quan 11": (10.762900, 106.650100),
    "binh thanh": (10.810600, 106.709100),
    "tan binh": (10.801500, 106.652600),
    "go vap": (10.838700, 106.665300),
    "phu nhuan": (10.799200, 106.680300),
    "binh tan": (10.765200, 106.603800),
    "binh chanh": (10.687400, 106.593600),
    "hoc mon": (10.884200, 106.592500),
    "cu chi": (10.973300, 106.493200),
    "can gio": (10.411400, 106.954700),
    "pho di bo nguyen hue": (10.774400, 106.703500),
    "dinh doc lap": (10.776900, 106.695300),
    "landmark 81": (10.795000, 106.721800),
    "nga tu hang xanh": (10.801200, 106.711400),
    "hang xanh": (10.801200, 106.711400),
    "cong vien dam sen": (10.765900, 106.636300),
    "dam sen": (10.765900, 106.636300),
    "benh vien cho ray": (10.757900, 106.659600),
    "cho ray": (10.757900, 106.659600),
    "cho lon": (10.751000, 106.650500),
    "dh bach khoa": (10.772600, 106.657900),
    "dai hoc bach khoa": (10.772600, 106.657900),
    "san bay tan son nhat": (10.818500, 106.658800),
    "tan son nhat": (10.818500, 106.658800),
    "thu duc": (10.849400, 106.753700),
}


_GENERIC_LOC_TOKENS: Set[str] = {
    "duong", "pho", "hem", "ngo", "tuyen", "dai", "lo", "quoc", "tinh",
    "quan", "huyen", "xa", "phuong", "khu", "dan", "cu", "kdc", "do", "thi",
    "chung", "cong", "vien", "cv", "truong", "hoc", "dh", "benh", "bv",
    "trung", "tam", "cho", "cau", "ben", "pha", "sieu", "ubnd", "tp", "hcm",
    "sai", "gon", "nam", "bac", "dong", "tay", "so", "to", "nha", "toa",
    "road", "street", "unknown", "unresolved",
}

_SORTED_POIS: List[Tuple[str, Tuple[float, float]]] = sorted(
    POI_COORDINATES.items(), key=lambda item: len(item[0]), reverse=True
)
_SORTED_POI_BOUNDARIES: List[Tuple[str, re.Pattern[str], Tuple[float, float]]] = [
    (name, re.compile(rf"\b{re.escape(name)}\b"), coords) for name, coords in _SORTED_POIS
]
_SORTED_POI_TOKEN_SETS: List[Tuple[str, Set[str], Set[str], Tuple[float, float]]] = [
    (
        name,
        set(name.split()),
        {t for t in name.split() if t not in _GENERIC_LOC_TOKENS and len(t) >= 3},
        coords,
    )
    for name, coords in _SORTED_POIS
]


_STREET_POI_KEYS: Set[str] = {
    "quan 7", "quan 8", "nha be", "ben binh dong", "tung thien vuong", "hung phu", "cao lo",
    "nguyen thi thap", "le van luong nha be", "duong le van luong nha be", "le van luong",
    "nguyen huu tho", "nguyen van linh", "huynh tan phat", "tran xuan soan", "pham the hien",
    "le van linh", "ta quang buu", "duong ba trac", "pham hung", "nguyen van cu",
    "lam van ben", "nguyen luong bang", "dao tri", "nguyen binh",
}

# Ánh xạ (số nhà chuẩn hóa, tên đường chuẩn hóa) -> ((lat, lon), nhãn địa điểm) đồng bộ với CURATED_LANDMARKS
KNOWN_HOUSE_NUMBER_ADDRESSES: Dict[Tuple[str, str], Tuple[Tuple[float, float], str]] = {
    ("469", "nguyen huu tho"): ((10.740447, 106.700887), "Lotte Mart Quận 7 (469 Nguyễn Hữu Thọ)"),
    ("19", "nguyen huu tho"): ((10.733051, 106.699864), "ĐH Tôn Đức Thắng (19 Nguyễn Hữu Thọ)"),
    ("23", "nguyen huu tho"): ((10.741800, 106.701800), "Sunrise City North (23 Nguyễn Hữu Thọ)"),
    ("25", "nguyen huu tho"): ((10.739500, 106.701200), "Sunrise City Central (25 Nguyễn Hữu Thọ)"),
    ("27", "nguyen huu tho"): ((10.738200, 106.700800), "Sunrise City South (27 Nguyễn Hữu Thọ)"),
    ("23-27", "nguyen huu tho"): ((10.740949, 106.701078), "Sunrise City (23–27 Nguyễn Hữu Thọ)"),
    ("702", "nguyen van linh"): ((10.728704, 106.694347), "ĐH RMIT (702 Nguyễn Văn Linh)"),
    ("1058", "nguyen van linh"): ((10.730250, 106.703250), "SC VivoCity (1058 Nguyễn Văn Linh)"),
    ("799", "nguyen van linh"): ((10.731800, 106.723800), "SECC (799 Nguyễn Văn Linh)"),
    ("107", "nguyen van linh"): ((10.748500, 106.718500), "Eco Green Sài Gòn (107 Nguyễn Văn Linh)"),
    ("111", "nguyen van linh"): ((10.745775, 106.721618), "Mốc 111 Đại lộ Nguyễn Văn Linh (Quận 7)"),
    ("501", "nguyen van linh"): ((10.732200, 106.718900), "Mốc 501 Đại lộ Nguyễn Văn Linh (Quận 7)"),
    ("801", "nguyen van linh"): ((10.731550, 106.722950), "Mốc 801 Đại lộ Nguyễn Văn Linh (Quận 7)"),
    ("901", "nguyen van linh"): ((10.730800, 106.712500), "Mốc 901 Đại lộ Nguyễn Văn Linh (Quận 7)"),
    ("1200", "nguyen van linh"): ((10.729400, 106.688500), "Mốc 1200 Đại lộ Nguyễn Văn Linh (Quận 7)"),
    ("101", "ton dat tien"): ((10.729720, 106.720830), "Crescent Mall (101 Tôn Dật Tiên)"),
    ("80", "nguyen duc canh"): ((10.728200, 106.717800), "Trường Đinh Thiện Lý (80 Nguyễn Đức Cảnh)"),
    ("6", "nguyen luong bang"): ((10.729900, 106.722500), "Bệnh viện FV (6 Nguyễn Lương Bằng)"),
    ("4", "nguyen luong bang"): ((10.730800, 106.722200), "Bệnh viện Tim Tâm Đức (4 Nguyễn Lương Bằng)"),
    ("101", "nguyen thi thap"): ((10.737500, 106.724200), "Bệnh viện Quận 7 (101 Nguyễn Thị Thập)"),
    ("7", "tan phu"): ((10.734500, 106.730500), "UBND Quận 7 (7 Tân Phú)"),
    ("1436b", "pham the hien"): ((10.741150, 106.656950), "Tiêm chủng Long Châu Bình Đông (1436B Phạm Thế Hiển)"),
    ("1436", "pham the hien"): ((10.741150, 106.656950), "Tiêm chủng Long Châu Bình Đông (1436B Phạm Thế Hiển)"),
    ("547", "ta quang buu"): ((10.739800, 106.682500), "Parc Mall Quận 8 (547–549 Tạ Quang Bửu)"),
    ("549", "ta quang buu"): ((10.739800, 106.682500), "Parc Mall Quận 8 (547–549 Tạ Quang Bửu)"),
    ("547-549", "ta quang buu"): ((10.739800, 106.682500), "Parc Mall Quận 8 (547–549 Tạ Quang Bửu)"),
    ("854", "ta quang buu"): ((10.740500, 106.678000), "Central Premium (854 Tạ Quang Bửu)"),
    ("180", "cao lo"): ((10.738500, 106.677500), "ĐH Công nghệ Sài Gòn (180 Cao Lỗ)"),
    ("82", "cao lo"): ((10.741945, 106.677036), "Bệnh viện Quận 8 (82 Cao Lỗ)"),
    ("4", "duong quang dong"): ((10.742200, 106.677000), "UBND Quận 8 (4 Dương Quang Đông)"),
    ("187a", "le van luong"): ((10.711721, 106.701688), "Hoàng Anh Gold House (187A Lê Văn Lương)"),
    ("187", "le van luong"): ((10.711721, 106.701688), "Hoàng Anh Gold House (187A Lê Văn Lương)"),
    ("281a", "le van luong"): ((10.718000, 106.702500), "Bệnh viện Huyện Nhà Bè (281A Lê Văn Lương)"),
    ("281", "le van luong"): ((10.718000, 106.702500), "Bệnh viện Huyện Nhà Bè (281A Lê Văn Lương)"),
    ("330", "nguyen binh"): ((10.695000, 106.738000), "UBND Huyện Nhà Bè (330 Nguyễn Bình)"),
}


class SpatialService:
    """Cung cấp dịch vụ định vị địa danh 3 tầng (Offline & Google Maps / Nominatim) và khoảng cách hình học."""

    DEFAULT_SQLITE_PATH = "data/processed/flood_route.db"
    _SQLITE_STREET_CACHE: Dict[str, List[Tuple[str, Tuple[float, float]]]] = {}
    _SQLITE_EXACT_MAP: Dict[str, Dict[str, Tuple[float, float]]] = {}
    _SQLITE_ROAD_NAME_IDS_CACHE: Dict[str, Dict[str, List[int]]] = {}
    _SQLITE_ALLEY_ANCHORS_CACHE: Dict[str, Dict[str, List[Tuple[int, float, float]]]] = {}
    _SQLITE_PLACES_CACHE: Dict[str, Tuple[Dict[str, Tuple[Tuple[float, float], str]], Dict[Tuple[str, str], Tuple[Tuple[float, float], str]]]] = {}
    _SQLITE_BACKBONE_CACHE: Dict[Tuple[str, str, str], Optional[Tuple[LineString, List[Tuple[int, float]], float]]] = {}
    _SQLITE_PARITY_ANCHORS_CACHE: Dict[Tuple[str, str, str], Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]] = {}
    _SQLITE_ROAD_GEOM_CACHE: Dict[Tuple[str, str, str], MultiLineString] = {}
    _SQLITE_HOUSE_CACHE: Dict[str, Dict[str, List[Tuple[int, str, Tuple[float, float]]]]] = {}
    _SQLITE_ROAD_POLYLINE_CACHE: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    _NOMINATIM_CACHE: Dict[str, Optional[Tuple[float, float]]] = {}

    @classmethod
    def _get_sqlite_cache(
        cls, db_path: str
    ) -> Tuple[List[Tuple[str, Tuple[float, float]]], Dict[str, Tuple[float, float]]]:
        """Nạp danh mục đường, số nhà & POI từ SQLite vào bộ nhớ đệm RAM 1 lần duy nhất (< 0.05ms cho các lần tra cứu sau)."""
        if db_path in cls._SQLITE_STREET_CACHE and db_path in cls._SQLITE_EXACT_MAP:
            return cls._SQLITE_STREET_CACHE[db_path], cls._SQLITE_EXACT_MAP[db_path]

        if not db_path or not os.path.exists(db_path):
            return [], {}

        street_list: List[Tuple[str, Tuple[float, float]]] = []
        exact_map: Dict[str, Tuple[float, float]] = {}
        house_map: Dict[str, List[Tuple[int, str, Tuple[float, float]]]] = {}
        polyline_map: Dict[str, List[Tuple[float, float]]] = {}
        grouped_pts: Dict[str, List[Tuple[float, float]]] = {}

        try:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT rm.name, re.geom
                    FROM road_master rm
                    JOIN routing_edges re ON re.parent_road_id = rm.road_id
                    WHERE re.geom IS NOT NULL AND rm.name IS NOT NULL AND rm.name != 'Đường nội bộ không tên'
                    GROUP BY rm.road_id
                    """
                )
                for road_name, geom_wkt in cursor.fetchall():
                    road_norm = strip_vietnamese_accents(str(road_name))
                    if not road_norm or not geom_wkt or "LINESTRING" not in str(geom_wkt):
                        continue
                    pts = _WKT_PT_RE.findall(str(geom_wkt))
                    if not pts:
                        continue
                    mid_idx = (len(pts) - 1) // 2
                    lon_str, lat_str = pts[mid_idx]
                    coords = (float(lat_str), float(lon_str))
                    grouped_pts.setdefault(road_norm, []).append(coords)

                for road_norm, coord_list in grouped_pts.items():
                    if len(coord_list) == 1:
                        rep_coords = coord_list[0]
                    else:
                        avg_lat = sum(c[0] for c in coord_list) / len(coord_list)
                        avg_lon = sum(c[1] for c in coord_list) / len(coord_list)
                        rep_coords = min(
                            coord_list,
                            key=lambda c: (c[0] - avg_lat) ** 2 + (c[1] - avg_lon) ** 2,
                        )
                    street_list.append((road_norm, rep_coords))
                    exact_map[road_norm] = rep_coords
                    short_norm = _SHORT_ROAD_PREFIX_RE.sub("", road_norm).strip()
                    if short_norm and short_norm not in exact_map:
                        exact_map[short_norm] = rep_coords

                    unique_poly = list(dict.fromkeys(coord_list))
                    if len(unique_poly) >= 2:
                        lat_span = max(c[0] for c in unique_poly) - min(c[0] for c in unique_poly)
                        lon_span = max(c[1] for c in unique_poly) - min(c[1] for c in unique_poly)
                        ordered_poly = (
                            sorted(unique_poly, key=lambda c: (-c[0], c[1]))
                            if lat_span >= lon_span
                            else sorted(unique_poly, key=lambda c: (c[1], c[0]))
                        )
                        polyline_map[road_norm] = ordered_poly
                        if short_norm and short_norm not in polyline_map:
                            polyline_map[short_norm] = ordered_poly

                has_places = cursor.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'"
                ).fetchone()
                if has_places:
                    p_cols = {r[1] for r in cursor.execute("PRAGMA table_info(places)").fetchall()}
                    if {"norm_name", "house_number", "norm_street", "lat", "lon", "category", "source"}.issubset(p_cols):
                        cursor.execute(
                            "SELECT norm_name, house_number, norm_street, lat, lon, category, source FROM places "
                            "WHERE lat IS NOT NULL AND lon IS NOT NULL"
                        )
                        house_buckets: Dict[str, Dict[int, Tuple[str, Tuple[float, float], Tuple[int, int]]]] = {}
                        for norm_name, house_num_val, norm_street_val, p_lat, p_lon, p_cat, p_src in cursor.fetchall():
                            coords = (float(p_lat), float(p_lon))
                            n_name = str(norm_name or "").strip()
                            h_raw = str(house_num_val or "").strip().lower()
                            s_raw = str(norm_street_val or "").strip()
                            src_s = str(p_src or "")
                            if (
                                n_name
                                and not h_raw
                                and n_name not in exact_map
                                and n_name not in POI_COORDINATES
                                and src_s != "osm_linear_interpolated"
                            ):
                                exact_map[n_name] = coords
                            if h_raw and s_raw:
                                m_h = re.match(r"^(\d+)", h_raw)
                                if m_h:
                                    h_int = int(m_h.group(1))
                                    s_core = _SHORT_ROAD_PREFIX_RE.sub("", s_raw).strip()
                                    rank = (
                                        2 if src_s == "osm_verified_address" else (1 if src_s == "osm_curated_poi" else 0),
                                        1 if str(p_cat or "") == "house_number" else 0,
                                    )
                                    for key in (s_raw, s_core):
                                        if key:
                                            bucket = house_buckets.setdefault(key, {})
                                            prev = bucket.get(h_int)
                                            if prev is None or rank > prev[2]:
                                                bucket[h_int] = (h_raw, coords, rank)
                        for key, bucket in house_buckets.items():
                            house_map[key] = sorted(
                                ((num, raw_h, coords) for num, (raw_h, coords, _) in bucket.items()),
                                key=lambda item: item[0],
                            )
        except Exception:
            return [], {}

        street_list.sort(key=lambda item: len(item[0]), reverse=True)
        cls._SQLITE_STREET_CACHE[db_path] = street_list
        cls._SQLITE_EXACT_MAP[db_path] = exact_map
        cls._SQLITE_HOUSE_CACHE[db_path] = house_map
        cls._SQLITE_ROAD_POLYLINE_CACHE[db_path] = polyline_map
        return street_list, exact_map

    @classmethod
    def _get_sqlite_places_cache(
        cls, db_path: str
    ) -> Tuple[Dict[str, Tuple[Tuple[float, float], str]], Dict[Tuple[str, str], Tuple[Tuple[float, float], str]]]:
        """Nạp bảng `places` (POIs & số nhà từ OpenStreetMap Overpass) nếu CSDL đã có bảng này."""
        if db_path in cls._SQLITE_PLACES_CACHE:
            return cls._SQLITE_PLACES_CACHE[db_path]

        poi_by_name: Dict[str, Tuple[Tuple[float, float], str]] = {}
        by_housenumber: Dict[Tuple[str, str], Tuple[Tuple[float, float], str]] = {}
        if not db_path or not os.path.exists(db_path):
            return poi_by_name, by_housenumber

        try:
            with sqlite3.connect(db_path) as conn:
                cur = conn.cursor()
                has_places = cur.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'"
                ).fetchone()
                if has_places:
                    cols = {r[1] for r in cur.execute("PRAGMA table_info(places)").fetchall()}
                    if {"lat", "lon"}.issubset(cols):
                        c_name = "name" if "name" in cols else "''"
                        c_num = next((c for c in ("house_number", "housenumber", "addr_housenumber") if c in cols), "''")
                        c_st = next((c for c in ("street_name", "norm_street", "street", "addr_street") if c in cols), "''")
                        has_src = "source" in cols
                        where_src = " AND COALESCE(source, '') != 'osm_linear_interpolated'" if has_src else ""
                        order_clause = (
                            " ORDER BY CASE COALESCE(source, '') WHEN 'osm_verified_address' THEN 0 WHEN 'osm_curated_poi' THEN 1 ELSE 2 END"
                            if has_src
                            else ""
                        )
                        for raw_name, raw_num, raw_st, lat_v, lon_v in cur.execute(
                            f"SELECT COALESCE({c_name}, ''), COALESCE({c_num}, ''), COALESCE({c_st}, ''), lat, lon "
                            f"FROM places WHERE lat IS NOT NULL AND lon IS NOT NULL{where_src}{order_clause}"
                        ).fetchall():
                            coords = (float(lat_v), float(lon_v))
                            n_str = str(raw_name).strip()
                            hn_str = strip_vietnamese_accents(str(raw_num))
                            st_str = _ADMIN_SUFFIX_RE.sub(
                                "", _SHORT_ROAD_PREFIX_RE.sub("", strip_vietnamese_accents(str(raw_st))).strip()
                            ).strip(" ,")
                            if n_str:
                                poi_by_name.setdefault(strip_vietnamese_accents(n_str), (coords, n_str))
                            if hn_str and st_str:
                                by_housenumber.setdefault((hn_str, st_str), (coords, f"{raw_num} {raw_st}".strip()))
        except Exception:
            cls._SQLITE_PLACES_CACHE[db_path] = (poi_by_name, by_housenumber)
            return poi_by_name, by_housenumber

        cls._SQLITE_PLACES_CACHE[db_path] = (poi_by_name, by_housenumber)
        return poi_by_name, by_housenumber

    @classmethod
    def _get_road_ids_and_alleys(
        cls, db_path: str
    ) -> Tuple[Dict[str, List[int]], Dict[str, List[Tuple[int, float, float]]]]:
        """Lập chỉ mục road_id theo tên đường chuẩn hóa và neo tọa độ hẻm theo số nhà."""
        if db_path in cls._SQLITE_ROAD_NAME_IDS_CACHE and db_path in cls._SQLITE_ALLEY_ANCHORS_CACHE:
            return cls._SQLITE_ROAD_NAME_IDS_CACHE[db_path], cls._SQLITE_ALLEY_ANCHORS_CACHE[db_path]

        road_ids_map: Dict[str, List[int]] = {}
        alley_anchors: Dict[str, List[Tuple[int, float, float]]] = {}
        if not db_path or not os.path.exists(db_path):
            return road_ids_map, alley_anchors

        try:
            with sqlite3.connect(db_path) as conn:
                cur = conn.cursor()
                for r_id, r_name in cur.execute(
                    "SELECT road_id, name FROM road_master WHERE name IS NOT NULL AND name != ''"
                ).fetchall():
                    r_norm = strip_vietnamese_accents(str(r_name))
                    if not r_norm:
                        continue
                    short_norm = _SHORT_ROAD_PREFIX_RE.sub("", r_norm).strip()
                    road_ids_map.setdefault(r_norm, []).append(int(r_id))
                    if short_norm and short_norm != r_norm:
                        road_ids_map.setdefault(short_norm, []).append(int(r_id))

                for r_name, geom_wkt in cur.execute(
                    """
                    SELECT rm.name, re.geom
                    FROM road_master rm
                    JOIN routing_edges re ON re.parent_road_id = rm.road_id
                    WHERE re.geom IS NOT NULL AND rm.name IS NOT NULL
                      AND (rm.name LIKE 'Hẻm %' OR rm.name LIKE 'Hem %' OR rm.name LIKE 'Ngõ %' OR rm.name LIKE 'Ngo %')
                    GROUP BY rm.road_id
                    """
                ).fetchall():
                    r_norm = strip_vietnamese_accents(str(r_name))
                    m = re.match(
                        r"^(?:hem|ngo)\s+(\d+)[a-z]?(?:/[0-9a-z]+)*\s+(?:duong\s+)?(.+)$",
                        r_norm,
                    )
                    pt_m = _WKT_PT_RE.search(str(geom_wkt))
                    if m and pt_m:
                        st_key = _ADMIN_SUFFIX_RE.sub("", m.group(2).strip()).strip(" ,")
                        lon_v, lat_v = float(pt_m.group(1)), float(pt_m.group(2))
                        alley_anchors.setdefault(st_key, []).append((int(m.group(1)), lat_v, lon_v))
        except Exception:
            return {}, {}

        cls._SQLITE_ROAD_NAME_IDS_CACHE[db_path] = road_ids_map
        cls._SQLITE_ALLEY_ANCHORS_CACHE[db_path] = alley_anchors
        return road_ids_map, alley_anchors

    @staticmethod
    def _select_monotone_anchors(raw_anchors: List[Tuple[int, float]]) -> List[Tuple[int, float]]:
        """Trích xuất chuỗi neo (số nhà, tỷ lệ vị trí ∈ [0, 1]) đồng biến ổn định nhất bằng quy hoạch động LIS."""
        if not raw_anchors:
            return []
        sorted_items = sorted(raw_anchors, key=lambda x: (x[0], x[1]))
        # Gom các mốc cùng số nhà về 1 giá trị trung vị vị trí
        grouped: List[Tuple[int, float]] = []
        for num, pos in sorted_items:
            if grouped and grouped[-1][0] == num:
                grouped[-1] = (num, 0.5 * (grouped[-1][1] + pos))
            else:
                grouped.append((num, pos))

        n = len(grouped)
        if n == 1:
            return grouped

        dp = [1] * n
        parent = [-1] * n
        for i in range(n):
            for j in range(i):
                if grouped[i][0] > grouped[j][0] and (grouped[i][1] - grouped[j][1]) >= 0.015:
                    if dp[j] + 1 > dp[i]:
                        dp[i] = dp[j] + 1
                        parent[i] = j

        best_end = max(range(n), key=lambda idx: dp[idx])
        seq: List[Tuple[int, float]] = []
        while best_end != -1:
            seq.append(grouped[best_end])
            best_end = parent[best_end]
        seq.reverse()
        return seq

    @staticmethod
    def _in_district_bounds(coords: Tuple[float, float], district_hint: Optional[str]) -> bool:
        """Kiểm tra tọa độ (lat, lon) có nằm trong khung Quận/Huyện gợi ý hay không."""
        if not district_hint or district_hint not in DISTRICT_BOUNDS:
            return True
        lat_lo, lat_hi, lon_lo, lon_hi = DISTRICT_BOUNDS[district_hint]
        return lat_lo <= coords[0] <= lat_hi and lon_lo <= coords[1] <= lon_hi

    @staticmethod
    def _numbered_street_aliases(street_norm: str) -> List[str]:
        """Sinh các biến thể fallback giữa 'duong so <mã>' và 'duong <mã>' / '<mã>'."""
        m_ds = re.match(r"^duong\s+so\s+(\d+[a-z0-9]*)$", street_norm)
        if m_ds:
            code = m_ds.group(1)
            return [f"duong {code}", code]
        m_code = re.match(r"^(\d+[a-z]+)$", street_norm)
        if m_code:
            return [f"duong so {m_code.group(1)}"]
        return []

    @classmethod
    def _interpolate_house_on_street(
        cls,
        house_num: str,
        street_norm: str,
        db_path: Optional[str] = None,
    ) -> Optional[Tuple[float, float]]:
        """Nội suy tuyến tính tọa độ (lat, lon) cho bất kỳ số nhà nào dựa trên bảng `places` hoặc trục đường."""
        target_db = db_path or cls.DEFAULT_SQLITE_PATH
        cls._get_sqlite_cache(target_db)
        house_map = cls._SQLITE_HOUSE_CACHE.get(target_db, {})
        polyline_map = cls._SQLITE_ROAD_POLYLINE_CACHE.get(target_db, {})

        clean_h = (house_num or "").strip().lower()
        clean_s = (street_norm or "").strip()
        if not clean_h or not clean_s:
            return None
        st_core = _SHORT_ROAD_PREFIX_RE.sub("", clean_s).strip() or clean_s
        lookup_keys = [st_core, clean_s] + cls._numbered_street_aliases(clean_s)
        if st_core != clean_s:
            lookup_keys.extend(cls._numbered_street_aliases(st_core))
        lookup_keys = list(dict.fromkeys(k for k in lookup_keys if k))

        pts = next((house_map[k] for k in lookup_keys if k in house_map), None)
        if not pts and len(st_core) >= 4:
            for k, v in house_map.items():
                if st_core in k or (len(k) >= 4 and k in st_core):
                    pts = v
                    break

        m_target = re.match(r"^(\d+)", clean_h)
        target_num = int(m_target.group(1)) if m_target else None

        if pts:
            for _, raw_h, coords in pts:
                if raw_h == clean_h:
                    return coords
            if target_num is not None:
                if len(pts) == 1 or target_num <= pts[0][0]:
                    return pts[0][2]
                if target_num >= pts[-1][0]:
                    return pts[-1][2]
                for (n_low, _, c_low), (n_high, _, c_high) in zip(pts[:-1], pts[1:]):
                    if n_low <= target_num <= n_high:
                        if n_high == n_low:
                            return c_low
                        t = float(target_num - n_low) / float(n_high - n_low)
                        return (
                            round(c_low[0] + t * (c_high[0] - c_low[0]), 6),
                            round(c_low[1] + t * (c_high[1] - c_low[1]), 6),
                        )

        poly = next((polyline_map[k] for k in lookup_keys if k in polyline_map), None)
        if poly and len(poly) >= 2 and target_num is not None:
            frac = min(0.96, max(0.04, float(target_num) / 600.0))
            pos = frac * (len(poly) - 1)
            idx = min(len(poly) - 2, int(pos))
            local_t = pos - idx
            p0, p1 = poly[idx], poly[idx + 1]
            return (
                round(p0[0] + local_t * (p1[0] - p0[0]), 6),
                round(p0[1] + local_t * (p1[1] - p0[1]), 6),
            )
        return None

    @classmethod
    def _get_road_backbone_and_anchors(
        cls,
        db_path: str,
        street_norm: str,
        district_hint: Optional[str],
    ) -> Optional[Tuple[LineString, List[Tuple[int, float]], float]]:
        """
        Xây dựng trục đường liên thông (Shapely LineString centerline) cho `street_norm`
        từ `routing_edges` kèm các điểm neo số nhà (hẻm / bảng places) và lưu cache RAM.
        """
        cache_key = (db_path, street_norm, district_hint or "")
        if cache_key in cls._SQLITE_BACKBONE_CACHE:
            return cls._SQLITE_BACKBONE_CACHE[cache_key]

        if not db_path or not os.path.exists(db_path) or not street_norm:
            return None

        road_ids_map, alley_anchors_map = cls._get_road_ids_and_alleys(db_path)
        primary_keys = [street_norm, f"duong {street_norm}", f"dai lo {street_norm}"]
        candidate_ids = list(
            dict.fromkeys(rid for k in primary_keys for rid in road_ids_map.get(k, []))
        )
        matched_keys = list(primary_keys)
        if not candidate_ids:
            alias_keys = cls._numbered_street_aliases(street_norm)
            candidate_ids = list(
                dict.fromkeys(rid for k in alias_keys for rid in road_ids_map.get(k, []))
            )
            matched_keys.extend(alias_keys)
        anchor_keys: Set[str] = {
            k
            for k in matched_keys + [_SHORT_ROAD_PREFIX_RE.sub("", k).strip() for k in matched_keys]
            if k
        }
        if not candidate_ids:
            cls._SQLITE_BACKBONE_CACHE[cache_key] = None
            return None

        all_lines: List[LineString] = []
        tw_nonlink_lines: List[LineString] = []
        try:
            with sqlite3.connect(db_path) as conn:
                cur = conn.cursor()
                rm_cols = {row[1] for row in cur.execute("PRAGMA table_info(road_master)").fetchall()}
                has_meta = {"oneway", "type"}.issubset(rm_cols)
                placeholders = ",".join("?" * len(candidate_ids))
                if has_meta:
                    rows = cur.execute(
                        f"""
                        SELECT re.geom, COALESCE(rm.oneway, 0), COALESCE(rm.type, '')
                        FROM routing_edges re
                        JOIN road_master rm ON re.parent_road_id = rm.road_id
                        WHERE re.parent_road_id IN ({placeholders}) AND re.geom IS NOT NULL
                        """,
                        candidate_ids,
                    ).fetchall()
                else:
                    rows = [
                        (geom_wkt, 0, "")
                        for (geom_wkt,) in cur.execute(
                            f"SELECT geom FROM routing_edges WHERE parent_road_id IN ({placeholders}) AND geom IS NOT NULL",
                            candidate_ids,
                        ).fetchall()
                    ]
                for geom_wkt, ow_val, rtype_val in rows:
                    try:
                        geom = wkt.loads(str(geom_wkt))
                        if isinstance(geom, LineString) and len(geom.coords) >= 2:
                            all_lines.append(geom)
                            if int(ow_val or 0) == 0 and "link" not in str(rtype_val or "").lower():
                                tw_nonlink_lines.append(geom)
                    except Exception:
                        continue
        except Exception:
            cls._SQLITE_BACKBONE_CACHE[cache_key] = None
            return None

        lines: List[LineString] = (
            tw_nonlink_lines
            if len(tw_nonlink_lines) >= max(2, int(0.5 * len(all_lines)))
            else all_lines
        )

        if not lines:
            cls._SQLITE_BACKBONE_CACHE[cache_key] = None
            return None

        if district_hint and district_hint in DISTRICT_BOUNDS:
            lat_lo, lat_hi, lon_lo, lon_hi = DISTRICT_BOUNDS[district_hint]
            in_dist = [
                ln for ln in lines
                if lat_lo <= ln.centroid.y <= lat_hi and lon_lo <= ln.centroid.x <= lon_hi
            ]
            if len(in_dist) >= max(1, min(2, len(lines))):
                lines = in_dist

        road_ml = MultiLineString(lines)
        cls._SQLITE_ROAD_GEOM_CACHE[cache_key] = road_ml

        # Dựng đường trục liên thông bằng trục chính PCA 2D và kéo từng điểm cụm bám đúng lòng đường thật
        backbone: Optional[LineString] = None
        if len(lines) == 1:
            backbone = lines[0]
        else:
            all_pts = [(float(x), float(y)) for ln in lines for x, y in ln.coords]
            mx = sum(p[0] for p in all_pts) / len(all_pts)
            my = sum(p[1] for p in all_pts) / len(all_pts)
            cxx = sum((p[0] - mx) ** 2 for p in all_pts)
            cyy = sum((p[1] - my) ** 2 for p in all_pts)
            cxy = sum((p[0] - mx) * (p[1] - my) for p in all_pts)
            theta = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
            ux, uy = math.cos(theta), math.sin(theta)
            projs = [(x - mx) * ux + (y - my) * uy for x, y in all_pts]
            t_min, t_max = min(projs), max(projs)
            span_deg = t_max - t_min
            if span_deg >= 1e-7:
                denom = span_deg or 1e-9
                n_bins = max(2, min(180, int((span_deg * 111000.0) / 65.0)))
                bins: List[List[Tuple[float, float]]] = [[] for _ in range(n_bins)]
                for (x_v, y_v), t_v in zip(all_pts, projs):
                    b_idx = min(n_bins - 1, max(0, int(((t_v - t_min) / denom) * n_bins)))
                    bins[b_idx].append((x_v, y_v))
                center_pts: List[Tuple[float, float]] = []
                for b in bins:
                    if not b:
                        continue
                    cx = sum(p[0] for p in b) / len(b)
                    cy = sum(p[1] for p in b) / len(b)
                    _, snap_p = nearest_points(Point(cx, cy), road_ml)
                    pt_t = (float(snap_p.x), float(snap_p.y))
                    if not center_pts or center_pts[-1] != pt_t:
                        center_pts.append(pt_t)
                if len(center_pts) >= 2:
                    backbone = LineString(center_pts)

        if backbone is None or backbone.length <= 1e-8:
            cls._SQLITE_BACKBONE_CACHE[cache_key] = None
            return None

        # Thu thập các mốc neo số nhà (hẻm từ SQLite + bảng places + danh bạ verified nếu có) trong phạm vi ~800m dọc trục
        raw_anchors_spatial: List[Tuple[int, float]] = []
        for a_key in anchor_keys:
            for a_num, a_lat, a_lon in alley_anchors_map.get(a_key, []):
                pt = Point(a_lon, a_lat)
                if backbone.distance(pt) * 111000.0 <= 800.0:
                    raw_anchors_spatial.append((a_num, float(backbone.project(pt, normalized=True))))

        _, places_hn_map = cls._get_sqlite_places_cache(db_path)
        for (p_hn, p_st), (p_coords, _) in places_hn_map.items():
            if p_st in anchor_keys:
                m_int = re.match(r"^(\d+)", p_hn)
                if m_int:
                    pt = Point(p_coords[1], p_coords[0])
                    if backbone.distance(pt) * 111000.0 <= 800.0:
                        raw_anchors_spatial.append((int(m_int.group(1)), float(backbone.project(pt, normalized=True))))

        for (k_hn, k_st), (k_coords, _) in KNOWN_HOUSE_NUMBER_ADDRESSES.items():
            if k_st in anchor_keys:
                m_int = re.match(r"^(\d+)", k_hn)
                if m_int:
                    pt = Point(k_coords[1], k_coords[0])
                    if backbone.distance(pt) * 111000.0 <= 800.0:
                        raw_anchors_spatial.append((int(m_int.group(1)), float(backbone.project(pt, normalized=True))))

        # Định hướng đầu/cuối trục theo biểu quyết đa số cặp neo (đảo ngược trục nếu đánh số giảm dần)
        if len(raw_anchors_spatial) >= 2:
            inc_votes, dec_votes = 0, 0
            for i in range(len(raw_anchors_spatial)):
                ni, pi = raw_anchors_spatial[i]
                for j in range(i + 1, len(raw_anchors_spatial)):
                    nj, pj = raw_anchors_spatial[j]
                    if ni == nj or abs(pi - pj) < 0.01:
                        continue
                    if (ni < nj and pi < pj) or (ni > nj and pi > pj):
                        inc_votes += 1
                    else:
                        dec_votes += 1
            if dec_votes > inc_votes:
                backbone = LineString(list(backbone.coords)[::-1])
                raw_anchors_spatial = [(num, 1.0 - pos) for num, pos in raw_anchors_spatial]

        monotone_anchors = cls._select_monotone_anchors(raw_anchors_spatial)
        odd_anchors = cls._select_monotone_anchors([a for a in raw_anchors_spatial if a[0] % 2 == 1])
        even_anchors = cls._select_monotone_anchors([a for a in raw_anchors_spatial if a[0] % 2 == 0])
        cls._SQLITE_PARITY_ANCHORS_CACHE[cache_key] = (odd_anchors, even_anchors)

        bb_coords = list(backbone.coords)
        total_len_m = sum(
            cls.haversine_distance_m((bb_coords[i - 1][1], bb_coords[i - 1][0]), (bb_coords[i][1], bb_coords[i][0]))
            for i in range(1, len(bb_coords))
        )
        result = (backbone, monotone_anchors, total_len_m)
        cls._SQLITE_BACKBONE_CACHE[cache_key] = result
        return result

    @classmethod
    def _interpolate_along_road_backbone(
        cls,
        db_path: str,
        house_num_int: int,
        street_norm: str,
        district_hint: Optional[str],
    ) -> Optional[Tuple[float, float]]:
        """
        Nội suy tuyến tính tọa độ (lat, lon) của số nhà dọc theo Shapely LineString
        trục đường dựa trên hệ neo hẻm thực tế hoặc tỷ lệ chiều dài tuyến đường.
        """
        info = cls._get_road_backbone_and_anchors(db_path, street_norm, district_hint)
        if info is None:
            return None

        backbone, anchors, total_len_m = info
        q_num = max(1, int(house_num_int))
        parity_pair = cls._SQLITE_PARITY_ANCHORS_CACHE.get((db_path, street_norm, district_hint or ""))
        if parity_pair is not None and len(anchors) < 2:
            parity_list = parity_pair[0] if (q_num % 2 == 1) else parity_pair[1]
            if len(parity_list) >= 2:
                anchors = parity_list

        if len(anchors) >= 2:
            if q_num <= anchors[0][0]:
                n0, p0 = anchors[0]
                frac = 0.02 + (q_num / max(1, n0)) * max(0.0, p0 - 0.02)
            elif q_num >= anchors[-1][0]:
                n0, p0 = anchors[0]
                nl, pl = anchors[-1]
                raw_step = (pl - p0) / max(1, nl - n0)
                max_step = 8.0 / max(total_len_m, 100.0)
                step = min(raw_step, max_step)
                frac = min(0.98, pl + (q_num - nl) * step)
            else:
                frac = anchors[0][1]
                for idx in range(len(anchors) - 1):
                    n_lo, p_lo = anchors[idx]
                    n_hi, p_hi = anchors[idx + 1]
                    if n_lo <= q_num <= n_hi:
                        ratio = (q_num - n_lo) / max(1, n_hi - n_lo)
                        frac = p_lo + ratio * (p_hi - p_lo)
                        break
        elif len(anchors) == 1:
            a_num, a_pos = anchors[0]
            if q_num <= a_num:
                frac = 0.02 + (q_num / max(1, a_num)) * max(0.0, a_pos - 0.02)
            else:
                est_max = max(float(a_num) * 1.6, total_len_m / 2.5, 200.0)
                frac = a_pos + min(1.0, (q_num - a_num) / max(1.0, est_max - a_num)) * max(0.02, 0.98 - a_pos)
        else:
            est_max_num = max(120.0, min(3000.0, total_len_m / 2.5))
            frac = 0.02 + min(1.0, q_num / est_max_num) * 0.96

        frac = max(0.02, min(0.98, float(frac)))
        interp_pt = backbone.interpolate(frac, normalized=True)
        road_ml = cls._SQLITE_ROAD_GEOM_CACHE.get((db_path, street_norm, district_hint or ""))
        if road_ml is not None:
            _, interp_pt = nearest_points(interp_pt, road_ml)
        return (round(float(interp_pt.y), 6), round(float(interp_pt.x), 6))

    @classmethod
    def geocode_with_metadata(cls, location_name: Optional[str]) -> Optional[GeocodeResult]:
        """
        Định vị địa danh kèm thông tin độ tin cậy (`confidence`) và nguồn (`offline` / `google_maps` / `nominatim`).
        Ưu tiên kết quả offline chính xác (`exact_poi`, `exact_housenumber`); nếu chỉ nội suy/tâm đường thì
        thử nâng cấp qua dịch vụ trực tuyến (trong bán kính hợp lệ) trước khi dùng kết quả xấp xỉ.
        """
        if not location_name or not location_name.strip():
            return None

        # Tọa độ GPS viết sẵn (nút "Vị trí của tôi" hoặc người dùng dán vào) thì dùng thẳng, không tra tên.
        gps_coords = parse_coordinates(location_name)
        if gps_coords is not None:
            return GeocodeResult(coords=gps_coords, confidence="exact_poi", matched_name=location_name, source="gps")

        offline_res = cls.geocode_offline_with_metadata(location_name)
        if offline_res is not None and offline_res.confidence in ("exact_poi", "exact_housenumber"):
            return offline_res

        def _accept_online(coords: Tuple[float, float]) -> bool:
            if offline_res is None:
                return True
            return cls.haversine_distance_m(offline_res.coords, coords) <= 2500.0

        gmaps_key = os.environ.get("GOOGLE_MAPS_API_KEY")
        if gmaps_key and (offline_res is None or os.environ.get("PYTHON_DOTENV_DISABLED") != "1"):
            try:
                from src.database.google_maps_service import GoogleMapsService
                verified_coords = GoogleMapsService.geocode_verified_house_number(
                    location_name, api_key=gmaps_key
                )
                if verified_coords is not None and _accept_online(verified_coords):
                    return GeocodeResult(
                        coords=verified_coords,
                        confidence="exact_housenumber",
                        matched_name=location_name,
                        source="google_maps",
                    )
                g_coords = GoogleMapsService.geocode(location_name, api_key=gmaps_key, use_fallback=False)
                if g_coords is not None and _accept_online(g_coords):
                    return GeocodeResult(coords=g_coords, confidence="exact_poi", matched_name=location_name, source="google_maps")
            except Exception:
                pass

        if not gmaps_key and os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
            nom_coords = cls._geocode_nominatim_bounded(location_name)
            if nom_coords is not None and _accept_online(nom_coords):
                return GeocodeResult(coords=nom_coords, confidence="exact_poi", matched_name=location_name, source="nominatim")

        return offline_res

    @classmethod
    def geocode(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Chuyển tên địa danh/địa chỉ tiếng Việt thành tọa độ GPS (lat, lon).
        Hỗ trợ cả Bộ định vị ngoại tuyến 5 bước tất định (< 1ms),
        nội suy số nhà dọc tuyến (Linear Referencing),
        Google Maps Geocoding API (khi có GOOGLE_MAPS_API_KEY),
        và OpenStreetMap Nominatim (không cần API key khi chạy trực tuyến).
        """
        res = cls.geocode_with_metadata(location_name)
        return res.coords if res is not None else None

    @classmethod
    def _geocode_nominatim_bounded(cls, location_name: str) -> Optional[Tuple[float, float]]:
        """
        Tra cứu địa danh tự do qua OpenStreetMap Nominatim (miễn phí, không cần API key),
        ưu tiên khu vực Quận 7, Quận 8, Nhà Bè và lưu bộ nhớ đệm RAM.
        """
        norm_key = strip_vietnamese_accents(location_name)
        if not norm_key or len(norm_key) < 3:
            return None
        if norm_key in cls._NOMINATIM_CACHE:
            return cls._NOMINATIM_CACHE[norm_key]

        query_str = f"{location_name.strip()}, Thành phố Hồ Chí Minh, Việt Nam"
        params = urllib.parse.urlencode(
            {
                "q": query_str,
                "format": "json",
                "limit": 3,
                "viewbox": "106.6100,10.7700,106.7700,10.6400",
                "bounded": 1,
            }
        )
        url = f"https://nominatim.openstreetmap.org/search?{params}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "FloodAwareRouteAssistant/1.0 (HCMUS-CSC10014)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list) and data:
                    lat = float(data[0]["lat"])
                    lon = float(data[0]["lon"])
                    coords = (lat, lon)
                    cls._NOMINATIM_CACHE[norm_key] = coords
                    return coords
        except Exception:
            pass

        arcgis_params = urllib.parse.urlencode(
            {
                "SingleLine": query_str,
                "f": "json",
                "maxLocations": 3,
                "searchExtent": "106.6100,10.6200,106.7850,10.7680",
            }
        )
        arcgis_req = urllib.request.Request(
            f"https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?{arcgis_params}",
            headers={"User-Agent": "FloodAwareRouteAssistant/1.0 (HCMUS-CSC10014)"},
        )
        try:
            distinctive_q_tokens = [
                t
                for t in re.split(r"[\s,/.\-]+", norm_key)
                if t and t not in _GENERIC_LOC_TOKENS and len(t) >= 3
            ]
            with urllib.request.urlopen(arcgis_req, timeout=2.5) as resp:
                arc_data = json.loads(resp.read().decode("utf-8"))
                for cand in arc_data.get("candidates", []):
                    score = float(cand.get("score", 0.0))
                    loc = cand.get("location", {})
                    addr_norm = strip_vietnamese_accents(str(cand.get("address", "")))
                    has_token_overlap = (
                        not distinctive_q_tokens
                        or any(tok in addr_norm for tok in distinctive_q_tokens)
                    )
                    if (
                        score >= 82.0
                        and (score >= 95.0 or has_token_overlap)
                        and "lat" not in loc
                        and "y" in loc
                        and "x" in loc
                    ):
                        lat_a, lon_a = float(loc["y"]), float(loc["x"])
                        if (
                            10.620 <= lat_a <= 10.768
                            and 106.610 <= lon_a <= 106.785
                            and addr_norm not in ("ho chi minh", "thanh pho ho chi minh", "quan 7", "quan 8", "nha be")
                        ):
                            coords = (round(lat_a, 6), round(lon_a, 6))
                            cls._NOMINATIM_CACHE[norm_key] = coords
                            return coords
        except Exception:
            pass

        # Fallback toàn TP.HCM (không khóa bbox) để địa chỉ thực nằm ngoài Q7/Q8/Nhà Bè
        # trả về đúng tọa độ ngoài vùng → router kích hoạt REFUSE thay vì CLARIFY.
        if cls._NOMINATIM_CACHE.get(norm_key) is None:
            try:
                fb_params = urllib.parse.urlencode({"q": query_str, "format": "json", "limit": 1})
                fb_req = urllib.request.Request(
                    f"https://nominatim.openstreetmap.org/search?{fb_params}",
                    headers={"User-Agent": "FloodAwareRouteAssistant/1.0 (HCMUS-CSC10014)"},
                )
                with urllib.request.urlopen(fb_req, timeout=2.5) as resp:
                    fb_data = json.loads(resp.read().decode("utf-8"))
                    if isinstance(fb_data, list) and fb_data:
                        coords = (float(fb_data[0]["lat"]), float(fb_data[0]["lon"]))
                        cls._NOMINATIM_CACHE[norm_key] = coords
                        return coords
            except Exception:
                pass

        cls._NOMINATIM_CACHE[norm_key] = None
        return None

    @staticmethod
    def _poi_confidence(poi_key: str) -> str:
        return "street_centroid" if poi_key in _STREET_POI_KEYS else "exact_poi"

    @classmethod
    def geocode_offline_with_metadata(
        cls,
        location_name: Optional[str],
        db_path: Optional[str] = None,
    ) -> Optional[GeocodeResult]:
        """
        Bộ định vị ngoại tuyến tất định (Deterministic & Offline) kèm phân tầng số nhà:
        - exact_poi -> exact_housenumber -> interpolated_along_street -> street_centroid.
        """
        if not location_name or not location_name.strip():
            return None

        raw_norm = strip_vietnamese_accents(location_name)
        if not raw_norm:
            return None

        target_db = db_path or cls.DEFAULT_SQLITE_PATH
        explicit_outside = detect_explicit_outside_district(location_name)

        # Bước 1a (Fast Exact POI Match trên raw_norm): O(1)
        if raw_norm in POI_COORDINATES:
            return GeocodeResult(
                coords=POI_COORDINATES[raw_norm],
                confidence=cls._poi_confidence(raw_norm),
                matched_name=raw_norm,
            )

        _, exact_road_map = cls._get_sqlite_cache(target_db)

        # Bước 2a (Exact SQLite Road/Alley Match khi đoạn đường thực sự nằm trong địa giới hỗ trợ,
        # VD nút giao nhánh 'Đi Long Thành/Vũng Tàu' trong Huyện Nhà Bè).
        if raw_norm in exact_road_map:
            road_c = exact_road_map[raw_norm]
            if explicit_outside is None or is_within_south_saigon(road_c[0], road_c[1]):
                is_alley = raw_norm.startswith(("hem ", "ngo "))
                return GeocodeResult(
                    coords=road_c,
                    confidence="exact_housenumber" if is_alley else "street_centroid",
                    matched_name=raw_norm,
                )

        if explicit_outside is not None:
            # Khi người dùng ghi rõ quận/huyện ngoài vùng hỗ trợ, không khớp nhầm vào đường Q7/Q8/Nhà Bè.
            for poi_key, poi_pat, coords in _SORTED_POI_BOUNDARIES:
                if not is_within_south_saigon(coords[0], coords[1]) and poi_pat.search(raw_norm):
                    return GeocodeResult(
                        coords=coords,
                        confidence=cls._poi_confidence(poi_key),
                        matched_name=poi_key,
                    )
            return None

        places_poi, places_hn = cls._get_sqlite_places_cache(target_db)
        if raw_norm in places_poi:
            p_coords, p_label = places_poi[raw_norm]
            return GeocodeResult(coords=p_coords, confidence="exact_poi", matched_name=p_label, source="sqlite_places")

        admin_norm = _DASH_RE.sub(", ", raw_norm)
        admin_stripped = _ADMIN_SUFFIX_RE.sub("", admin_norm).strip(" ,")
        if len(admin_stripped) < 2:
            admin_stripped = raw_norm

        cleaned_norm = clean_address_query(location_name)

        # Bước 2.5 (XỬ LÝ SỐ NHÀ TRƯỚC KHI RƠI VỀ TÂM ĐƯỜNG): Khớp chính xác hoặc nội suy tuyến tính dọc đường
        house_num_str, house_num_int, street_core, district_hint = extract_house_number_and_street(location_name)
        if house_num_str and street_core:
            # 2.5a. Số nhà nằm trong danh mục địa danh trọng điểm (VD: 469 Nguyễn Hữu Thọ = Lotte Mart Q7)
            hn_key = (house_num_str, street_core)
            if hn_key in KNOWN_HOUSE_NUMBER_ADDRESSES:
                k_coords, k_label = KNOWN_HOUSE_NUMBER_ADDRESSES[hn_key]
                return GeocodeResult(coords=k_coords, confidence="exact_housenumber", matched_name=k_label)

            # 2.5b. Tra cứu số nhà chính xác trong bảng OSM `places` (nếu đã nạp)
            for p_key in (hn_key, (house_num_str.split("/")[0], street_core)):
                if p_key in places_hn:
                    p_coords, p_label = places_hn[p_key]
                    return GeocodeResult(coords=p_coords, confidence="exact_housenumber", matched_name=p_label, source="sqlite_places")

            # 2.5c. Khớp hẻm mang đúng số nhà trong SQLite (VD: '517 Lê Văn Lương' -> 'hem 517 le van luong')
            base_hn = house_num_str.split("/")[0]
            for alley_cand in (
                f"hem {house_num_str} {street_core}",
                f"hem {house_num_str} duong {street_core}",
                f"hem {base_hn} {street_core}",
                f"hem {base_hn} duong {street_core}",
            ):
                if alley_cand in exact_road_map:
                    return GeocodeResult(coords=exact_road_map[alley_cand], confidence="exact_housenumber", matched_name=alley_cand)

            # 2.5d. Nội suy tuyến tính dọc tuyến đường (ưu tiên Shapely PCA backbone + neo LIS đơn điệu, fallback sang bảng `places` / polyline)
            if house_num_int is not None:
                interp_coords = cls._interpolate_along_road_backbone(
                    target_db, house_num_int, street_core, district_hint
                )
                if interp_coords is not None:
                    return GeocodeResult(
                        coords=interp_coords,
                        confidence="interpolated_along_street",
                        matched_name=f"{house_num_str} {street_core}",
                    )

            fallback_coords = cls._interpolate_house_on_street(
                house_num_str, street_core, db_path=target_db
            )
            if fallback_coords is not None:
                return GeocodeResult(
                    coords=fallback_coords,
                    confidence="interpolated_along_street",
                    matched_name=f"{house_num_str} {street_core}",
                )

        # Bước 1b (Exact POI Match trên chuỗi đã làm sạch khi là POI thực sự, không nuốt tên đường)
        for candidate in (admin_stripped, cleaned_norm):
            if candidate in POI_COORDINATES and (
                candidate not in exact_road_map or candidate not in _STREET_POI_KEYS
            ):
                return GeocodeResult(
                    coords=POI_COORDINATES[candidate],
                    confidence=cls._poi_confidence(candidate),
                    matched_name=candidate,
                )

        # Bước 2b (Exact SQLite Road Match trên admin_stripped & cleaned_norm)
        for candidate in (admin_stripped, cleaned_norm):
            if candidate and candidate in exact_road_map:
                road_coords = exact_road_map[candidate]
                if district_hint and not cls._in_district_bounds(road_coords, district_hint):
                    road_coords = (
                        cls._backbone_midpoint_in_district(target_db, candidate, district_hint)
                        or road_coords
                    )
                return GeocodeResult(coords=road_coords, confidence="street_centroid", matched_name=candidate)
            if candidate and candidate in places_poi:
                p_coords, p_label = places_poi[candidate]
                return GeocodeResult(coords=p_coords, confidence="exact_poi", matched_name=p_label, source="sqlite_places")

        if cleaned_norm in POI_COORDINATES:
            return GeocodeResult(
                coords=POI_COORDINATES[cleaned_norm],
                confidence=cls._poi_confidence(cleaned_norm),
                matched_name=cleaned_norm,
            )

        # Bước 3 (Word-Boundary POI Match)
        _district_only_keys = {
            "quan 7", "quan 8", "nha be", "quan 4", "quan 1", "quan 3", "quan 5",
            "quan 6", "quan 10", "quan 11", "binh thanh", "tan binh", "go vap",
            "phu nhuan", "binh tan", "binh chanh", "hoc mon", "cu chi", "can gio", "thu duc",
        }
        _has_non_district_words = bool(
            cleaned_norm and cleaned_norm not in _district_only_keys and len(cleaned_norm) >= 4
        )
        if not raw_norm.startswith(("hem ", "ngo ")):
            for candidate in (cleaned_norm, admin_stripped, raw_norm):
                if not candidate or len(candidate) < 3:
                    continue
                for poi_key, poi_pat, coords in _SORTED_POI_BOUNDARIES:
                    if _has_non_district_words and poi_key in _district_only_keys:
                        continue
                    if poi_pat.search(candidate):
                        return GeocodeResult(
                            coords=coords,
                            confidence=cls._poi_confidence(poi_key),
                            matched_name=poi_key,
                        )

        # Bước 4 (Substring SQLite Road & POI Match)
        sqlite_coords = cls._lookup_road_in_sqlite(
            cleaned_norm or raw_norm, db_path=target_db, district_hint=district_hint
        )
        if sqlite_coords is not None:
            return GeocodeResult(coords=sqlite_coords, confidence="street_centroid", matched_name=cleaned_norm or raw_norm)

        if raw_norm != cleaned_norm:
            sqlite_raw_coords = cls._lookup_road_in_sqlite(
                raw_norm, db_path=target_db, district_hint=district_hint
            )
            if sqlite_raw_coords is not None:
                return GeocodeResult(coords=sqlite_raw_coords, confidence="street_centroid", matched_name=raw_norm)

        for candidate in (cleaned_norm, raw_norm):
            if not candidate or len(candidate) < 3:
                continue
            cand_has_distinctive = any(
                t not in _GENERIC_LOC_TOKENS and len(t) >= 3 for t in candidate.split()
            )
            for poi_name, coords in _SORTED_POIS:
                if _has_non_district_words and poi_name in _district_only_keys:
                    continue
                if poi_name in candidate or (
                    cand_has_distinctive and len(candidate) >= 4 and candidate in poi_name
                ):
                    return GeocodeResult(coords=coords, confidence=cls._poi_confidence(poi_name), matched_name=poi_name)

        # Bước 5 (Non-Contiguous Token-Subset Match)
        token_match_coords = cls._match_by_token_subset(cleaned_norm or raw_norm, db_path=target_db)
        if token_match_coords is not None:
            return GeocodeResult(coords=token_match_coords, confidence="exact_poi", matched_name=cleaned_norm or raw_norm)

        return None

    @classmethod
    def geocode_offline(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Bộ định vị ngoại tuyến tất định (Deterministic & Offline).
        """
        res = cls.geocode_offline_with_metadata(location_name)
        return res.coords if res is not None else None

    @classmethod
    def _match_by_token_subset(
        cls,
        query_norm: str,
        db_path: Optional[str] = None,
    ) -> Optional[Tuple[float, float]]:
        """
        Khớp tập từ khóa không liền kề (Token-Subset Matching) cho địa danh POI và đường SQLite
        khi người dùng gõ lược bỏ từ đệm (nhưng vẫn có ít nhất 1 từ khóa đặc trưng).
        """
        if not query_norm or len(query_norm) < 4:
            return None

        raw_tokens = [t for t in re.split(r"[\s,/.\-]+", query_norm) if t]
        if not raw_tokens:
            return None

        distinctive_tokens = {
            t for t in raw_tokens if t not in _GENERIC_LOC_TOKENS and len(t) >= 3 and not t.startswith("zzz")
        }
        if not distinctive_tokens:
            return None

        query_token_set = set(raw_tokens)

        # 5a. Khớp toàn bộ tập từ của truy vấn nằm trong tên POI (hoặc ngược lại với từ khóa đặc trưng)
        for _, poi_tokens, poi_distinctive, coords in _SORTED_POI_TOKEN_SETS:
            if len(query_token_set) >= 2 and query_token_set.issubset(poi_tokens):
                return coords
            if poi_distinctive and distinctive_tokens == poi_distinctive:
                return coords

        # 5b. Khớp tập từ trên danh mục đường SQLite (VD: 'duong le luong' -> 'duong le van luong')
        street_list, _ = cls._get_sqlite_cache(db_path or cls.DEFAULT_SQLITE_PATH)
        if len(query_token_set) >= 2:
            for road_norm, coords in street_list:
                road_tokens = set(road_norm.split())
                if query_token_set.issubset(road_tokens):
                    return coords

        return None

    @classmethod
    def _backbone_midpoint_in_district(
        cls,
        db_path: str,
        road_name: str,
        district_hint: Optional[str],
    ) -> Optional[Tuple[float, float]]:
        """Trả về tọa độ trung điểm trục đường nằm trong khung Quận/Huyện gợi ý nếu có."""
        if not district_hint:
            return None
        bb_info = cls._get_road_backbone_and_anchors(db_path, road_name, district_hint)
        if bb_info is None:
            return None
        mid_pt = bb_info[0].interpolate(0.5, normalized=True)
        bb_coords = (round(float(mid_pt.y), 6), round(float(mid_pt.x), 6))
        return bb_coords if cls._in_district_bounds(bb_coords, district_hint) else None

    @classmethod
    def _lookup_road_in_sqlite(
        cls,
        normalized_street: str,
        db_path: Optional[str] = None,
        district_hint: Optional[str] = None,
    ) -> Optional[Tuple[float, float]]:
        """
        Tìm tọa độ (lat, lon) của một con đường bất kỳ từ RAM Cache của bảng road_master + routing_edges.
        """
        if not normalized_street or len(normalized_street) < 2:
            return None

        target_db = db_path or cls.DEFAULT_SQLITE_PATH
        street_list, exact_map = cls._get_sqlite_cache(target_db)
        if not street_list:
            return None

        out_of_district_exact: Optional[Tuple[float, float]] = None
        for cand in [normalized_street] + cls._numbered_street_aliases(normalized_street):
            if cand in exact_map:
                coords = exact_map[cand]
                if cls._in_district_bounds(coords, district_hint):
                    return coords
                bb_coords = cls._backbone_midpoint_in_district(target_db, cand, district_hint)
                if bb_coords is not None:
                    return bb_coords
                if cand == normalized_street and out_of_district_exact is None:
                    out_of_district_exact = coords

        if len(normalized_street) < 4:
            return out_of_district_exact

        fallback_coords: Optional[Tuple[float, float]] = out_of_district_exact
        for road_norm, coords in street_list:
            if normalized_street in road_norm or (len(road_norm) >= 4 and road_norm in normalized_street):
                if cls._in_district_bounds(coords, district_hint):
                    return coords
                bb_coords = cls._backbone_midpoint_in_district(target_db, road_norm, district_hint)
                if bb_coords is not None:
                    return bb_coords
                if fallback_coords is None:
                    fallback_coords = coords

        return fallback_coords

    @staticmethod
    def haversine_distance_m(coord1: Tuple[float, float], coord2: Tuple[float, float]) -> float:
        """
        Tính khoảng cách đường chim bay giữa 2 điểm GPS theo công thức Haversine (đơn vị: mét).
        """
        if not coord1 or not coord2:
            return float("inf")

        lat1, lon1 = coord1
        lat2, lon2 = coord2
        earth_radius_m = 6371000.0

        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)

        a = (
            math.sin(delta_phi / 2.0) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
        )
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return earth_radius_m * c
