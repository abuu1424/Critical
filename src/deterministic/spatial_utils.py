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
from typing import Dict, Optional, Tuple


def strip_vietnamese_accents(text: str) -> str:
    """Xóa dấu tiếng Việt và chuyển về chữ thường để tìm kiếm bất biến."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).lower().strip()


def clean_address_query(raw_location: str) -> str:
    """
    Làm sạch địa chỉ tiếng Việt có kèm số nhà hoặc tiền tố hành chính.
    Ví dụ:
      - '28 đường Phạm Thế Hiển' -> 'pham the hien'
      - 'số 14 Lê Văn Linh, Quận 4' -> 'le van linh'
      - 'đường Lê Văn Lương Nhà Bè' -> 'le van luong'
    """
    norm = strip_vietnamese_accents(raw_location)
    if not norm:
        return ""

    # 1. Loại bỏ cụm 'so nha / hem / ngo + con so' ở đầu câu (VD: '28 duong...', 'so 14/2a...')
    norm = re.sub(
        r"^(?:so\s+|hem\s+|ngo\s+)?\d+[a-z0-9/\-]*\s*(?:duong\s+|pho\s+|hem\s+|quoc lo\s+|tinh lo\s+)?",
        "",
        norm,
    ).strip()

    # 2. Loại bỏ tiền tố 'duong / pho / tuyen / khu vuc' nếu đứng đầu mà không có số nhà
    norm = re.sub(r"^(?:duong|pho|tuyen|khu vuc|dia diem|o|tai)\s+", "", norm).strip()

    # 3. Loại bỏ hậu tố quận/huyện/thành phố ở cuối (trừ khi toàn bộ chuỗi chính là tên Quận/Huyện)
    stripped_suffix = re.sub(
        r"\s*(?:,|\s+)\b(?:quan\s*7|q\.?\s*7|quan\s*8|q\.?\s*8|quan\s*4|q\.?\s*4|huyen\s*nha\s*be|nha\s*be|tp\.?\s*hcm|sai\s*gon)\b.*$",
        "",
        norm,
    ).strip()

    return stripped_suffix if len(stripped_suffix) >= 3 else norm


# Danh mục tọa độ (lat, lon) chuẩn cho Quận 7, Quận 8, Nhà Bè & Giáp ranh
POI_COORDINATES: Dict[str, Tuple[float, float]] = {
    # --- Trung tâm thương mại & Trường Đại học lớn (Quận 7) ---
    "lotte mart q7": (10.7420, 106.7012),
    "lotte mart quan 7": (10.7420, 106.7012),
    "lotte mart": (10.7420, 106.7012),
    "lotte quan 7": (10.7420, 106.7012),
    "lotte": (10.7420, 106.7012),
    "dai hoc ton duc thang": (10.7325, 106.6992),
    "dh ton duc thang": (10.7325, 106.6992),
    "ton duc thang": (10.7325, 106.6992),
    "tdtu": (10.7325, 106.6992),
    "dai hoc rmit": (10.7295, 106.6945),
    "dh rmit": (10.7295, 106.6945),
    "rmit": (10.7295, 106.6945),
    "crescent mall": (10.7290, 106.7215),
    "phu my hung": (10.7290, 106.7215),
    "vivo city": (10.7298, 106.7032),
    "sc vivocity": (10.7298, 106.7032),
    "vivocity": (10.7298, 106.7032),
    "cho tan my": (10.7375, 106.7165),
    "tan my": (10.7375, 106.7165),
    "kdc him lam": (10.7445, 106.7015),
    "him lam": (10.7445, 106.7015),
    "kdc trung son": (10.7385, 106.6895),
    "trung son": (10.7385, 106.6895),
    # --- Cầu & Nút giao trọng điểm (Quận 7 - Quận 8 - Nhà Bè) ---
    "cau kenh te": (10.7485, 106.7018),
    "chan cau kenh te": (10.7485, 106.7018),
    "kenh te": (10.7485, 106.7018),
    "cau phu my": (10.7412, 106.7425),
    "phu my": (10.7412, 106.7425),
    "cau phu xuan": (10.6965, 106.7365),
    "phu xuan": (10.6965, 106.7365),
    "cau rach dia": (10.7280, 106.6955),
    "rach dia": (10.7280, 106.6955),
    "cau ong lon": (10.7292, 106.6980),
    "ong lon": (10.7292, 106.6980),
    "cau chu y": (10.7480, 106.6820),
    "cau nguyen tri phuong": (10.7490, 106.6695),
    "cau chanh hung": (10.7435, 106.6680),
    "ben xe quan 8": (10.7350, 106.6625),
    "quan 8": (10.7405, 106.6780),
    "nha be": (10.7015, 106.7050),
    # --- Các trục đường chính Quận 7, Quận 8, Nhà Bè & Giáp ranh ---
    "nguyen thi thap": (10.7425, 106.6960),
    "le van luong nha be": (10.7150, 106.6965),
    "duong le van luong nha be": (10.7150, 106.6965),
    "le van luong": (10.7350, 106.6958),
    "nguyen huu tho": (10.7380, 106.7010),
    "nguyen van linh": (10.7310, 106.7005),
    "huynh tan phat": (10.7395, 106.7280),
    "tran xuan soan": (10.7510, 106.7015),
    "pham the hien": (10.7435, 106.6795),
    "le van linh": (10.7545, 106.7035),
    "ta quang buu": (10.7390, 106.6745),
    "duong ba trac": (10.7440, 106.6885),
    "pham hung": (10.7365, 106.6765),
    "nguyen van cu": (10.7450, 106.6880),
    "lam van ben": (10.7430, 106.7160),
    "nguyen luong bang": (10.7245, 106.7245),
    "dao tri": (10.7180, 106.7410),
    "nguyen binh": (10.6850, 106.7180),
    # --- Địa danh NGOÀI vùng hỗ trợ (Dùng để kiểm thử nhánh REFUSE Out-of-Bounds) ---
    "ho guom": (21.0285, 105.8542),
    "ha noi": (21.0285, 105.8542),
    "cho ben thanh": (10.7725, 106.6980),
    "ben thanh": (10.7725, 106.6980),
    "quan 1": (10.7756, 106.7019),
    "pho di bo nguyen hue": (10.7744, 106.7035),
    "san bay tan son nhat": (10.8185, 106.6588),
    "tan son nhat": (10.8185, 106.6588),
    "thu duc": (10.8494, 106.7537),
}


class SpatialService:
    """Cung cấp dịch vụ định vị địa danh 3 tầng (Offline) và khoảng cách hình học."""

    DEFAULT_SQLITE_PATH = "data/processed/flood_route.db"

    @classmethod
    def geocode(cls, location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Chuyển tên địa danh/địa chỉ tiếng Việt thành tọa độ GPS (lat, lon).
        Hỗ trợ địa chỉ có số nhà (VD: '28 đường Phạm Thế Hiển', '14 Lê Văn Linh').
        """
        if not location_name or not location_name.strip():
            return None

        raw_norm = strip_vietnamese_accents(location_name)
        cleaned_norm = clean_address_query(location_name)

        # 1. Tra cứu khớp trực tiếp (Exact Match) trên chuỗi gốc và chuỗi đã gọt số nhà
        for candidate in (raw_norm, cleaned_norm):
            if candidate in POI_COORDINATES:
                return POI_COORDINATES[candidate]

        # 2. Tra cứu chuỗi con (Substring Match) ưu tiên khóa dài nhất để tránh khớp nhầm
        sorted_pois = sorted(POI_COORDINATES.items(), key=lambda item: len(item[0]), reverse=True)
        for candidate in (cleaned_norm, raw_norm):
            if not candidate or len(candidate) < 3:
                continue
            for poi_name, coords in sorted_pois:
                if poi_name in candidate or (len(candidate) >= 4 and candidate in poi_name):
                    return coords

        # 3. Tra cứu dự phòng trong CSDL SQLite (8,620 tuyến đường Quận 7, Quận 8, Nhà Bè)
        sqlite_coords = cls._lookup_road_in_sqlite(cleaned_norm or raw_norm)
        if sqlite_coords is not None:
            return sqlite_coords

        return None

    @classmethod
    def _lookup_road_in_sqlite(cls, normalized_street: str) -> Optional[Tuple[float, float]]:
        """
        Tìm tọa độ (lat, lon) của một con đường bất kỳ trong bảng road_master + routing_edges.
        """
        if not normalized_street or len(normalized_street) < 4:
            return None
        if not os.path.exists(cls.DEFAULT_SQLITE_PATH):
            return None

        try:
            with sqlite3.connect(cls.DEFAULT_SQLITE_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT rm.name, re.geom
                    FROM road_master rm
                    JOIN routing_edges re ON re.parent_road_id = rm.road_id
                    WHERE re.geom IS NOT NULL AND rm.name != 'Đường nội bộ không tên'
                    GROUP BY rm.road_id
                    """
                )
                for road_name, geom_wkt in cursor.fetchall():
                    road_norm = strip_vietnamese_accents(str(road_name))
                    if normalized_street in road_norm or road_norm in normalized_street:
                        # Parse WKT LINESTRING (lon lat, ...)
                        m = re.search(r"LINESTRING\s*\(\s*([0-9\.]+)\s+([0-9\.]+)", str(geom_wkt))
                        if m:
                            lon, lat = float(m.group(1)), float(m.group(2))
                            return (lat, lon)
        except Exception:
            return None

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
