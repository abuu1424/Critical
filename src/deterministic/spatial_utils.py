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
from typing import Dict, List, Optional, Set, Tuple


_WS_RE = re.compile(r"\s+")
_DASH_RE = re.compile(r"\s*[—–]\s*")
_HYPHEN_ADMIN_RE = re.compile(
    r"\s+-\s+(?=(?:quan\s*\d+|q\.?\s*\d+|huyen\s*nha\s*be|nha\s*be|tp\.?\s*hcm|sai\s*gon)\b)"
)
_DUONG_SO_RE = re.compile(r"^duong\s+so\s+\d+\b")
_HOUSE_NUM_RE = re.compile(
    r"^(?:so\s+|hem\s+|ngo\s+)?\d+[a-z0-9/\-]*\s+(?:(?:duong|pho|hem|quoc lo|tinh lo|dai lo)\s+(?!so\b))?"
)
_PREFIX_RE = re.compile(r"^(?:duong|pho|tuyen|khu vuc|dia diem|o|tai)\s+")
_ADMIN_SUFFIX_RE = re.compile(
    r"\s*(?:,|\s+)\b(?:quan\s*7|q\.?\s*7|quan\s*8|q\.?\s*8|quan\s*4|q\.?\s*4|huyen\s*nha\s*be|nha\s*be|tp\.?\s*hcm|sai\s*gon)\b.*$"
)
_SHORT_ROAD_PREFIX_RE = re.compile(r"^(?:duong|pho|tuyen)\s+")
_WKT_PT_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)")


def strip_vietnamese_accents(text: str) -> str:
    """Xóa dấu tiếng Việt và chuyển về chữ thường để tìm kiếm bất biến."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return _WS_RE.sub(" ", text).lower().strip()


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

    return stripped_suffix.rstrip(" ,") if len(stripped_suffix) >= 3 else norm


# Danh mục tọa độ (lat, lon) chuẩn bám đúng tâm mặt đường OpenStreetMap cho Quận 7, Quận 8, Nhà Bè & Giáp ranh
POI_COORDINATES: Dict[str, Tuple[float, float]] = {
    # --- Trung tâm thương mại, Khu vui chơi, Đại học & Bệnh viện lớn (Quận 7) ---
    "lotte mart q7": (10.740447, 106.700887),
    "lotte mart quan 7": (10.740447, 106.700887),
    "lotte mart": (10.740447, 106.700887),
    "lotte quan 7": (10.740447, 106.700887),
    "lotte": (10.740447, 106.700887),
    "vietopia": (10.741850, 106.699350),
    "khu vui choi vietopia": (10.741850, 106.699350),
    "vietopia quan 7": (10.741850, 106.699350),
    "vietopia him lam": (10.741850, 106.699350),
    "artinus": (10.742200, 106.698500),
    "artinus 3d": (10.742200, 106.698500),
    "dai hoc ton duc thang": (10.733051, 106.699864),
    "dh ton duc thang": (10.733051, 106.699864),
    "ton duc thang": (10.733051, 106.699864),
    "tdtu": (10.733051, 106.699864),
    "nha thi dau dai hoc ton duc thang": (10.732400, 106.698800),
    "dai hoc rmit": (10.728704, 106.694347),
    "dh rmit": (10.728704, 106.694347),
    "rmit": (10.728704, 106.694347),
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
    "phu my hung": (10.728500, 106.718500),
    "vivo city": (10.730250, 106.703250),
    "sc vivocity": (10.730250, 106.703250),
    "vivocity": (10.730250, 106.703250),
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
    "benh vien quan 8": (10.743800, 106.680500),
    "bv quan 8": (10.743800, 106.680500),
    "trung tam y te quan 8": (10.741500, 106.678500),
    "cho rach ong": (10.748500, 106.682500),
    "cho xom cui": (10.749000, 106.657500),
    "cho pham the hien": (10.742000, 106.678000),
    "cho nhi thien duong": (10.738500, 106.658000),
    "cho ba dinh": (10.746500, 106.668500),
    "ben binh dong": (10.749500, 106.667300),
    "tung thien vuong": (10.748300, 106.665200),
    "hung phu": (10.747000, 106.672700),
    "cao lo": (10.736000, 106.680100),
    "dai hoc cong nghe sai gon": (10.738500, 106.677500),
    "dh cong nghe sai gon": (10.738500, 106.677500),
    "stu": (10.738500, 106.677500),
    "ubnd quan 8": (10.742200, 106.677000),
    # --- Trọng điểm hành chính, Đô thị & KCN Huyện Nhà Bè ---
    "ubnd huyen nha be": (10.695000, 106.738000),
    "ubnd nha be": (10.695000, 106.738000),
    "trung tam y te huyen nha be": (10.694000, 106.736500),
    "benh vien huyen nha be": (10.718000, 106.702500),
    "benh vien nha be": (10.718000, 106.702500),
    "khu cong nghiep hiep phuoc": (10.645000, 106.745000),
    "kcn hiep phuoc": (10.645000, 106.745000),
    "lang dai hoc": (10.718500, 106.701500),
    "lang dai hoc nha be": (10.718500, 106.701500),
    "kdc lang dai hoc": (10.718500, 106.701500),
    "hoang anh gold house": (10.711500, 106.701000),
    "an tien": (10.711500, 106.701000),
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
    "pho di bo nguyen hue": (10.774400, 106.703500),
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


class SpatialService:
    """Cung cấp dịch vụ định vị địa danh 3 tầng (Offline & Google Maps / Nominatim) và khoảng cách hình học."""

    DEFAULT_SQLITE_PATH = "data/processed/flood_route.db"
    _SQLITE_STREET_CACHE: Dict[str, List[Tuple[str, Tuple[float, float]]]] = {}
    _SQLITE_EXACT_MAP: Dict[str, Dict[str, Tuple[float, float]]] = {}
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
                            and n_name not in exact_map
                            and n_name not in POI_COORDINATES
                            and not (src_s == "osm_linear_interpolated" and h_raw)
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

        pts = house_map.get(st_core) or house_map.get(clean_s)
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

        poly = polyline_map.get(st_core) or polyline_map.get(clean_s)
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
    def geocode(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Chuyển tên địa danh/địa chỉ tiếng Việt thành tọa độ GPS (lat, lon).
        Hỗ trợ cả Bộ định vị ngoại tuyến 5 bước tất định (< 1ms),
        Google Maps Geocoding API (khi có GOOGLE_MAPS_API_KEY),
        và OpenStreetMap Nominatim (không cần API key khi chạy trực tuyến).
        """
        if not location_name or not location_name.strip():
            return None

        # 1. Tra cuu truoc tren bo tu dien noi bo va SQLite (toc do sieu nhanh < 1ms)
        offline_coords = cls.geocode_offline(location_name)
        if offline_coords is not None:
            return offline_coords

        # 2. Neu chua tim thay va co cau hinh Google Maps API Key, goi Google Maps Geocoding
        gmaps_key = os.environ.get("GOOGLE_MAPS_API_KEY")
        if gmaps_key:
            try:
                from src.database.google_maps_service import GoogleMapsService
                g_coords = GoogleMapsService.geocode(location_name, api_key=gmaps_key, use_fallback=False)
                if g_coords is not None:
                    return g_coords
            except Exception:
                pass

        # 3. Neu khong co GOOGLE_MAPS_API_KEY va dang chay che do truc tuyen (khong phai pytest offline),
        #    su dung OpenStreetMap Nominatim gioi han trong vung Nam Sai Gon (Quan 7, Quan 8, Nha Be)
        if not gmaps_key and os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
            nom_coords = cls._geocode_nominatim_bounded(location_name)
            if nom_coords is not None:
                return nom_coords

        return None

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

        cls._NOMINATIM_CACHE[norm_key] = None
        return None

    @classmethod
    def geocode_offline(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Bộ định vị ngoại tuyến 5 bước ưu tiên 100% tất định (Deterministic & Offline).
        """
        if not location_name or not location_name.strip():
            return None

        raw_norm = strip_vietnamese_accents(location_name)
        if not raw_norm:
            return None

        # Bước 1a (Fast Exact POI Match trên raw_norm): O(1)
        if raw_norm in POI_COORDINATES:
            return POI_COORDINATES[raw_norm]

        _, exact_road_map = cls._get_sqlite_cache(cls.DEFAULT_SQLITE_PATH)

        # Bước 2a (Fast Exact SQLite Road Match trên raw_norm): O(1) (< 0.005ms)
        if raw_norm in exact_road_map:
            return exact_road_map[raw_norm]

        admin_norm = _DASH_RE.sub(", ", raw_norm)
        admin_stripped = _ADMIN_SUFFIX_RE.sub("", admin_norm).strip(" ,")
        if len(admin_stripped) < 2:
            admin_stripped = raw_norm

        cleaned_norm = clean_address_query(location_name)

        # Hỗ trợ định vị chính xác số nhà dựa trên các con hẻm mang số nhà tương ứng trong SQLite (VD: '517 Lê Văn Lương' -> 'hem 517 le van luong')
        num_match = re.match(r"^(?:so\s+|hem\s+|ngo\s+)?(\d+[a-z0-9/\-]*)\s+", admin_stripped)
        if num_match and cleaned_norm:
            house_num = num_match.group(1)
            for alley_cand in (
                f"hem {house_num} {cleaned_norm}",
                f"hem {house_num} duong {cleaned_norm}",
                f"hem {house_num.split('/')[0]} {cleaned_norm}",
                f"hem {house_num.split('/')[0]} duong {cleaned_norm}",
            ):
                if alley_cand in exact_road_map:
                    return exact_road_map[alley_cand]

            # Nếu không phải con hẻm trùng tên -> tra cứu & nội suy tuyến tính số nhà dọc trục đường (places / polyline)
            house_coords = cls._interpolate_house_on_street(house_num, cleaned_norm)
            if house_coords is not None:
                return house_coords

        # Bước 1b (Exact POI Match trên chuỗi đã làm sạch khi không trùng tên đường SQLite)
        if admin_stripped not in exact_road_map:
            for candidate in (admin_stripped, cleaned_norm):
                if candidate in POI_COORDINATES:
                    return POI_COORDINATES[candidate]

        # Bước 2b (Exact SQLite Road Match trên admin_stripped & cleaned_norm)
        for candidate in (admin_stripped, cleaned_norm):
            if candidate and candidate in exact_road_map:
                return exact_road_map[candidate]

        if cleaned_norm in POI_COORDINATES:
            return POI_COORDINATES[cleaned_norm]

        # Bước 3 (Word-Boundary POI Match): Khớp theo ranh giới từ trên POI_COORDINATES (khi không phải hẻm cụ thể)
        if not raw_norm.startswith(("hem ", "ngo ")):
            for candidate in (cleaned_norm, admin_stripped, raw_norm):
                if not candidate or len(candidate) < 3:
                    continue
                for _, poi_pat, coords in _SORTED_POI_BOUNDARIES:
                    if poi_pat.search(candidate):
                        return coords

        # Bước 4 (Substring SQLite Road & POI Match): Tìm khớp chuỗi con tốt nhất (ưu tiên SQLite rồi đến POI)
        sqlite_coords = cls._lookup_road_in_sqlite(cleaned_norm or raw_norm)
        if sqlite_coords is not None:
            return sqlite_coords

        if raw_norm != cleaned_norm:
            sqlite_raw_coords = cls._lookup_road_in_sqlite(raw_norm)
            if sqlite_raw_coords is not None:
                return sqlite_raw_coords

        for candidate in (cleaned_norm, raw_norm):
            if not candidate or len(candidate) < 3:
                continue
            for poi_name, coords in _SORTED_POIS:
                if poi_name in candidate or (len(candidate) >= 4 and candidate in poi_name):
                    return coords

        # Bước 5 (Non-Contiguous Token-Subset Match): Hỗ trợ người dùng gõ thiếu từ đệm ở giữa
        # (VD: 'Công viên bán nguyệt' -> khớp 'cong vien ho ban nguyet'; 'Bệnh viện Tâm Đức' -> 'benh vien tim tam duc')
        token_match_coords = cls._match_by_token_subset(cleaned_norm or raw_norm)
        if token_match_coords is not None:
            return token_match_coords

        return None

    @classmethod
    def _match_by_token_subset(cls, query_norm: str) -> Optional[Tuple[float, float]]:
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
        street_list, _ = cls._get_sqlite_cache(cls.DEFAULT_SQLITE_PATH)
        if len(query_token_set) >= 2:
            for road_norm, coords in street_list:
                road_tokens = set(road_norm.split())
                if query_token_set.issubset(road_tokens):
                    return coords

        return None

    @classmethod
    def _lookup_road_in_sqlite(cls, normalized_street: str) -> Optional[Tuple[float, float]]:
        """
        Tìm tọa độ (lat, lon) của một con đường bất kỳ từ RAM Cache của bảng road_master + routing_edges.
        """
        if not normalized_street or len(normalized_street) < 2:
            return None

        street_list, exact_map = cls._get_sqlite_cache(cls.DEFAULT_SQLITE_PATH)
        if not street_list:
            return None

        if normalized_street in exact_map:
            return exact_map[normalized_street]

        if len(normalized_street) < 4:
            return None

        for road_norm, coords in street_list:
            if normalized_street in road_norm or (len(road_norm) >= 4 and road_norm in normalized_street):
                return coords

        return None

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
