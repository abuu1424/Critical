"""
src/deterministic/spatial_utils.py
Định vị địa danh đa tầng (3-Tier Offline Geocoding) và tính toán không gian.
Hoạt động 100% Tất định (Deterministic) & Offline:
- Tầng 1: Chuẩn hóa địa chỉ (tự động bóc tách số nhà, hẻm, tiền tố đường/quận) + Tra cứu từ điển POI/Trục đường chính.
- Tầng 2: Truy vấn trực tiếp CSDL SQLite (8,620 tuyến đường thực tế tại Quận 7, Quận 8, Nhà Bè).
- Tầng 3: So khớp chuỗi con không dấu (Fuzzy Substring Matching).
"""

import math
import os
import re
import sqlite3
import unicodedata
from typing import Dict, List, Optional, Tuple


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
    # --- Trung tâm thương mại, Đại học & Bệnh viện lớn (Quận 7) ---
    "lotte mart q7": (10.740447, 106.700887),
    "lotte mart quan 7": (10.740447, 106.700887),
    "lotte mart": (10.740447, 106.700887),
    "lotte quan 7": (10.740447, 106.700887),
    "lotte": (10.740447, 106.700887),
    "dai hoc ton duc thang": (10.733051, 106.699864),
    "dh ton duc thang": (10.733051, 106.699864),
    "ton duc thang": (10.733051, 106.699864),
    "tdtu": (10.733051, 106.699864),
    "dai hoc rmit": (10.728704, 106.694347),
    "dh rmit": (10.728704, 106.694347),
    "rmit": (10.728704, 106.694347),
    "crescent mall": (10.731033, 106.720309),
    "phu my hung": (10.731033, 106.720309),
    "vivo city": (10.728905, 106.700323),
    "sc vivocity": (10.728905, 106.700323),
    "vivocity": (10.728905, 106.700323),
    "cho tan my": (10.738784, 106.711214),
    "tan my": (10.738784, 106.711214),
    "cho tan quy": (10.745200, 106.708800),
    "cho tan thuan": (10.755000, 106.721000),
    "cho phuoc long": (10.725800, 106.728500),
    "kdc him lam": (10.742587, 106.701271),
    "him lam": (10.742587, 106.701271),
    "kdc trung son": (10.741249, 106.696083),
    "trung son": (10.741249, 106.696083),
    "benh vien fv": (10.730200, 106.721400),
    "bv fv": (10.730200, 106.721400),
    "benh vien phap viet": (10.730200, 106.721400),
    "benh vien tim tam duc": (10.730800, 106.720800),
    "tim tam duc": (10.730800, 106.720800),
    "benh vien quan 7": (10.737500, 106.724200),
    "bv quan 7": (10.737500, 106.724200),
    "trung tam y te quan 7": (10.738000, 106.725000),
    "khu che xuat tan thuan": (10.758000, 106.732000),
    "kcx tan thuan": (10.758000, 106.732000),
    "secc": (10.731500, 106.722500),
    "trung tam hoi cho va trien lam sai gon": (10.731500, 106.722500),
    "ubnd quan 7": (10.736000, 106.728000),
    "cong vien canh doi": (10.726000, 106.722000),
    "cong vien ho ban nguyet": (10.731033, 106.720309),
    "cau anh sao": (10.729800, 106.721000),
    "cau phu thuan": (10.735000, 106.733000),
    # --- Cầu & Nút giao trọng điểm (Quận 7 - Quận 8 - Nhà Bè) ---
    "cau kenh te": (10.746123, 106.701978),
    "chan cau kenh te": (10.746123, 106.701978),
    "kenh te": (10.746123, 106.701978),
    "cau phu my": (10.742890, 106.740759),
    "phu my": (10.742890, 106.740759),
    "cau tan thuan": (10.756200, 106.711500),
    "cau tan thuan 1": (10.756200, 106.711500),
    "cau tan thuan 2": (10.756200, 106.711500),
    "cau phu xuan": (10.714662, 106.699535),
    "phu xuan": (10.714662, 106.699535),
    "cau rach dia": (10.728843, 106.690866),
    "cau rach dia 2": (10.728500, 106.692000),
    "rach dia": (10.728843, 106.690866),
    "cau ong lon": (10.728905, 106.700323),
    "ong lon": (10.728905, 106.700323),
    "cau chu y": (10.745658, 106.680369),
    "cau nguyen tri phuong": (10.745658, 106.680369),
    "cau chanh hung": (10.739045, 106.674580),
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
    "ben xe quan 8": (10.739045, 106.674580),
    "quan 8": (10.745658, 106.680369),
    "nha be": (10.714662, 106.699535),
    # --- Trọng điểm hành chính & Dân sinh Quận 8 ---
    "benh vien quan 8": (10.743800, 106.680500),
    "bv quan 8": (10.743800, 106.680500),
    "trung tam y te quan 8": (10.741500, 106.678500),
    "cho rach ong": (10.748500, 106.682500),
    "cho xom cui": (10.749000, 106.657500),
    "cho pham the hien": (10.742000, 106.678000),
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
    "benh vien huyen nha be": (10.694000, 106.736500),
    "benh vien nha be": (10.694000, 106.736500),
    "khu cong nghiep hiep phuoc": (10.645000, 106.745000),
    "kcn hiep phuoc": (10.645000, 106.745000),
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
    "duong ba trac": (10.739045, 106.674580),
    "pham hung": (10.739045, 106.674580),
    "nguyen van cu": (10.741249, 106.696083),
    "lam van ben": (10.738784, 106.711214),
    "nguyen luong bang": (10.731033, 106.720309),
    "dao tri": (10.739805, 106.728077),
    "nguyen binh": (10.714662, 106.699535),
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


_SORTED_POIS: List[Tuple[str, Tuple[float, float]]] = sorted(
    POI_COORDINATES.items(), key=lambda item: len(item[0]), reverse=True
)
_SORTED_POI_BOUNDARIES: List[Tuple[str, re.Pattern[str], Tuple[float, float]]] = [
    (name, re.compile(rf"\b{re.escape(name)}\b"), coords) for name, coords in _SORTED_POIS
]


class SpatialService:
    """Cung cấp dịch vụ định vị địa danh 3 tầng (Offline & Google Maps) và khoảng cách hình học."""

    DEFAULT_SQLITE_PATH = "data/processed/flood_route.db"
    _SQLITE_STREET_CACHE: Dict[str, List[Tuple[str, Tuple[float, float]]]] = {}
    _SQLITE_EXACT_MAP: Dict[str, Dict[str, Tuple[float, float]]] = {}

    @classmethod
    def _get_sqlite_cache(
        cls, db_path: str
    ) -> Tuple[List[Tuple[str, Tuple[float, float]]], Dict[str, Tuple[float, float]]]:
        """Nạp danh mục đường từ SQLite vào bộ nhớ đệm RAM 1 lần duy nhất (< 0.05ms cho các lần tra cứu sau)."""
        if db_path in cls._SQLITE_STREET_CACHE and db_path in cls._SQLITE_EXACT_MAP:
            return cls._SQLITE_STREET_CACHE[db_path], cls._SQLITE_EXACT_MAP[db_path]

        if not db_path or not os.path.exists(db_path):
            return [], {}

        street_list: List[Tuple[str, Tuple[float, float]]] = []
        exact_map: Dict[str, Tuple[float, float]] = {}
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
        except Exception:
            return [], {}

        street_list.sort(key=lambda item: len(item[0]), reverse=True)
        cls._SQLITE_STREET_CACHE[db_path] = street_list
        cls._SQLITE_EXACT_MAP[db_path] = exact_map
        return street_list, exact_map

    @classmethod
    def geocode(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Chuyển tên địa danh/địa chỉ tiếng Việt thành tọa độ GPS (lat, lon).
        Hỗ trợ cả Google Maps Geocoding API (khi có GOOGLE_MAPS_API_KEY)
        và Bộ định vị ngoại tuyến 3 tầng tất định (Offline Fallback).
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

        return None

    @classmethod
    def geocode_offline(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Bộ định vị ngoại tuyến 4 bước ưu tiên 100% tất định (Deterministic & Offline).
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
