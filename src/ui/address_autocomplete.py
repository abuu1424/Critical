"""
src/ui/address_autocomplete.py
Hệ thống Gợi ý Địa chỉ Tự động kiểu Google Maps (Address Autocomplete Engine)
cho khu vực Quận 7, Quận 8 và Huyện Nhà Bè — TP. Hồ Chí Minh.

Tính năng nổi bật:
1. Nạp trực tiếp toàn bộ tên đường & hẻm thực tế từ CSDL SQLite `data/processed/flood_route.db`
   kết hợp danh mục 45+ Địa danh / Trường ĐH / Bệnh viện / Cầu trọng điểm.
2. Nhận diện thông minh Số nhà / Ngõ hẻm khi người dùng đang gõ dở:
   - Ví dụ gõ: "15 trần xuân" -> Gợi ý ngay:
     + "15 Đường Trần Xuân Soạn, Quận 7, TP.HCM"
     + "Đường Trần Xuân Soạn, Quận 7, TP.HCM"
     + "Hẻm 1005 Trần Xuân Soạn, Quận 7, TP.HCM"
3. Tốc độ truy vấn < 2ms nhờ bộ nhớ đệm (In-memory Normalized Prefix & Token Index).
"""

import os
import re
import sqlite3
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from src.deterministic.boundary import is_within_south_saigon
from src.deterministic.spatial_utils import SpatialService, strip_vietnamese_accents


@dataclass(frozen=True)
class AddressSuggestion:
    """Một mục gợi ý địa chỉ chuẩn hóa kiểu Google Maps."""

    display_text: str          # Chuỗi điền vào ô input khi người dùng chọn (VD: "15 Đường Trần Xuân Soạn, Quận 7")
    primary_label: str         # Dòng tiêu đề đậm (VD: "15 Đường Trần Xuân Soạn")
    secondary_label: str       # Dòng phụ địa giới hành chính (VD: "Quận 7, TP. Hồ Chí Minh")
    category_icon: str         # Icon phân loại: 📍 (Số nhà), 🛣️ (Tuyến đường), 🏢 (Địa danh/POI), 🌉 (Cầu)
    lat: float
    lon: float
    confidence: str = "street_centroid"  # Độ tin cậy: exact_poi | exact_housenumber | interpolated_along_street | street_centroid


# Danh mục Địa danh / POI trọng điểm kèm địa chỉ chi tiết chuẩn thực tế
CURATED_LANDMARKS: List[Tuple[str, str, str, float, float]] = [
    ("Lotte Mart Quận 7", "469 Nguyễn Hữu Thọ, P. Tân Hưng, Quận 7", "🏢", 10.740447, 106.700887),
    ("ĐH Tôn Đức Thắng", "19 Nguyễn Hữu Thọ, P. Tân Phong, Quận 7", "🎓", 10.733051, 106.699864),
    ("ĐH RMIT", "702 Nguyễn Văn Linh, P. Tân Phong, Quận 7", "🎓", 10.728704, 106.694347),
    ("Học viện Cảnh sát nhân dân", "Đường Nguyễn Hữu Thọ, P. Tân Phong, Quận 7", "🎓", 10.735800, 106.695200),
    ("Crescent Mall", "101 Tôn Dật Tiên, Phú Mỹ Hưng, Quận 7", "🏢", 10.729720, 106.720830),
    ("Công viên Hồ Bán Nguyệt", "Khu Hồ Bán Nguyệt, Phú Mỹ Hưng, Quận 7", "🌳", 10.725542, 106.717058),
    ("Công viên Saigon Wonderland", "Đại lộ Nguyễn Văn Linh, Phú Mỹ Hưng, Quận 7", "🌳", 10.728750, 106.711500),
    ("Vietopia", "Số 2–4 Đường số 9, KDC Him Lam, Quận 7", "🎡", 10.741850, 106.699350),
    ("SC VivoCity", "1058 Nguyễn Văn Linh, P. Tân Phong, Quận 7", "🏢", 10.730250, 106.703250),
    ("Sunrise City", "23–27 Nguyễn Hữu Thọ, P. Tân Hưng, Quận 7", "🏢", 10.740850, 106.701650),
    ("Sky Garden Phú Mỹ Hưng", "Đại lộ Nguyễn Văn Linh, Phú Mỹ Hưng, Quận 7", "🏘️", 10.730500, 106.707500),
    ("Phú Mỹ Hưng Midtown (Sakura Park)", "Đường Nguyễn Lương Bằng, Phú Mỹ Hưng, Quận 7", "🌸", 10.724500, 106.721500),
    ("Trường Quốc tế Canada (CIS)", "Số 7 Đường số 23, Phú Mỹ Hưng, Quận 7", "🎓", 10.722500, 106.723500),
    ("Trường Quốc tế VFIS", "Số 1 Đường D1, P. Tân Phong, Quận 7", "🎓", 10.730500, 106.698200),
    ("Trường Đinh Thiện Lý", "80 Nguyễn Đức Cảnh, Phú Mỹ Hưng, Quận 7", "🎓", 10.728200, 106.717800),
    ("Bệnh viện FV", "6 Nguyễn Lương Bằng, Phú Mỹ Hưng, Quận 7", "🏥", 10.729900, 106.722500),
    ("Bệnh viện Tim Tâm Đức", "4 Nguyễn Lương Bằng, Phú Mỹ Hưng, Quận 7", "🏥", 10.730800, 106.722200),
    ("Bệnh viện Quận 7", "101 Nguyễn Thị Thập, P. Tân Phú, Quận 7", "🏥", 10.737500, 106.724200),
    ("SECC Triển lãm Sài Gòn", "799 Nguyễn Văn Linh, Phú Mỹ Hưng, Quận 7", "🏢", 10.731800, 106.723800),
    ("KDC Him Lam", "Phường Tân Hưng, Quận 7, TP.HCM", "🏘️", 10.742587, 106.701271),
    ("KDC Trung Sơn", "Bình Hưng, Giáp Quận 7 & Quận 8, TP.HCM", "🏘️", 10.741249, 106.696083),
    ("KDC Nam Long", "Đường Trần Trọng Cung, P. Tân Thuận Đông, Quận 7", "🏘️", 10.743500, 106.733500),
    ("Jamona City", "Đường Đào Trí, P. Phú Thuận, Quận 7", "🏘️", 10.736500, 106.734500),
    ("KDC Tân Quy Đông", "Phường Tân Phong, Quận 7, TP.HCM", "🏘️", 10.735500, 106.702500),
    ("Eco Green Sài Gòn", "107 Nguyễn Văn Linh, P. Tân Thuận Tây, Quận 7", "🏢", 10.748500, 106.718500),
    ("Chung cư Era Town (Đức Khải)", "Đường 15B Nguyễn Lương Bằng, P. Phú Mỹ, Quận 7", "🏢", 10.713500, 106.731500),
    ("Chợ Tân Mỹ", "Đường Tân Mỹ, P. Tân Phú, Quận 7", "🏪", 10.738784, 106.711214),
    ("Chợ Tân Quy", "Đường Mai Văn Vĩnh, P. Tân Quy, Quận 7", "🏪", 10.745200, 106.708800),
    ("Chợ Tân Thuận", "Đường Huỳnh Tấn Phát, P. Tân Thuận Đông, Quận 7", "🏪", 10.755000, 106.721000),
    ("KCX Tân Thuận", "Phường Tân Thuận Đông, Quận 7, TP.HCM", "🏭", 10.758000, 106.732000),
    ("UBND Quận 7", "7 Tân Phú, P. Tân Phú, Quận 7", "🏛️", 10.734500, 106.730500),
    ("Cầu Kênh Tẻ", "Nối Quận 4 & Đường Nguyễn Hữu Thọ, Quận 7", "🌉", 10.746123, 106.701978),
    ("Cầu Phú Mỹ", "Nối Quận 7 & TP. Thủ Đức", "🌉", 10.742890, 106.740759),
    ("Cầu Tân Thuận", "Nối Quận 4 & Đường Huỳnh Tấn Phát, Quận 7", "🌉", 10.756200, 106.711500),
    ("Cầu Ánh Sao", "Khu Hồ Bán Nguyệt, Phú Mỹ Hưng, Quận 7", "🌉", 10.728350, 106.719650),
    ("Cầu Rạch Bàng", "Đường Lê Văn Lương (P. Tân Phong, Quận 7)", "🌉", 10.737891, 106.703208),
    ("Cầu Rạch Đĩa", "Đường Lê Văn Lương (Nối Quận 7 & Nhà Bè)", "🌉", 10.726500, 106.700800),
    ("Cầu Phú Xuân", "Đường Huỳnh Tấn Phát (Nối Quận 7 & Nhà Bè)", "🌉", 10.707200, 106.735800),
    ("Cầu Chữ Y", "Nối Quận 5 & Đường Phạm Thế Hiển, Quận 8", "🌉", 10.749500, 106.684500),
    ("Cầu Nguyễn Tri Phương", "Nối Quận 5 & Đường Phạm Hùng, Quận 8", "🌉", 10.748500, 106.678500),
    ("Cầu Chánh Hưng", "Trục Phạm Hùng – Tạ Quang Bửu, Quận 8", "🌉", 10.742400, 106.678200),
    ("Cầu Nhị Thiên Đường", "Quốc lộ 50 – Tùng Thiện Vương, Quận 8", "🌉", 10.738000, 106.657000),
    ("Parc Mall Quận 8", "547–549 Tạ Quang Bửu, Phường 4, Quận 8", "🏢", 10.739800, 106.682500),
    ("Topaz Elite", "Đường Tạ Quang Bửu – Cao Lỗ, Phường 4, Quận 8", "🏢", 10.738800, 106.679500),
    ("Central Premium (Giai Việt)", "854 Tạ Quang Bửu, Phường 5, Quận 8", "🏢", 10.740500, 106.678000),
    ("KDC Đại Phúc Green Villas", "Đường Phạm Hùng, Bình Hưng (Giáp Quận 8)", "🏘️", 10.723500, 106.681500),
    ("KDC Phú Lợi", "Đại lộ Nguyễn Văn Linh, Phường 7, Quận 8", "🏘️", 10.711500, 106.638500),
    ("Bến xe Quận 8", "Quốc lộ 50, Phường 5, Quận 8", "🚌", 10.738800, 106.664500),
    ("ĐH Công nghệ Sài Gòn (STU)", "180 Cao Lỗ, Phường 4, Quận 8", "🎓", 10.738500, 106.677500),
    ("Bệnh viện Quận 8", "82 Cao Lỗ, Phường 4, Quận 8", "🏥", 10.743800, 106.680500),
    ("Bến Bình Đông", "Ven kênh Tàu Hủ, Phường 13–14, Quận 8", "🛣️", 10.749500, 106.667300),
    ("UBND Quận 8", "4 Dương Quang Đông, Phường 5, Quận 8", "🏛️", 10.742200, 106.677000),
    ("Làng Đại học Nhà Bè", "Đường Lê Văn Lương – Nguyễn Hữu Thọ, Phước Kiển, Nhà Bè", "🏘️", 10.718500, 106.701500),
    ("Hoàng Anh Gold House (An Tiến)", "187A Lê Văn Lương, Xã Phước Kiển, Nhà Bè", "🏢", 10.711500, 106.701000),
    ("Khu đô thị Zeitgeist Nhà Bè", "Đường Nguyễn Hữu Thọ, Xã Phước Kiển – Nhơn Đức, Nhà Bè", "🏙️", 10.692500, 106.704500),
    ("UBND Huyện Nhà Bè", "330 Nguyễn Bình, Xã Phú Xuân, Nhà Bè", "🏛️", 10.695000, 106.738000),
    ("Bệnh viện Huyện Nhà Bè", "281A Lê Văn Lương, Xã Phước Kiển, Nhà Bè", "🏥", 10.718000, 106.702500),
    ("KCN Hiệp Phước", "Xã Hiệp Phước, Huyện Nhà Bè", "🏭", 10.645000, 106.745000),
    ("Bến phà Bình Khánh", "Cuối đường Huỳnh Tấn Phát, Nhà Bè", "⛴️", 10.668000, 106.755000),
]

# Danh sách các trục đường huyết mạch được ưu tiên hiển thị đầu tiên khi gõ
PRIORITY_MAJOR_STREETS: List[Tuple[str, str, float, float]] = [
    ("Đường Trần Xuân Soạn", "Quận 7, TP. Hồ Chí Minh (Trục ven kênh Tẻ)", 10.746123, 106.701978),
    ("Đường Huỳnh Tấn Phát", "Quận 7 & Huyện Nhà Bè, TP. Hồ Chí Minh", 10.739805, 106.728077),
    ("Đường Nguyễn Hữu Thọ", "Quận 7 & Huyện Nhà Bè, TP. Hồ Chí Minh", 10.740447, 106.700887),
    ("Đường Nguyễn Thị Thập", "Quận 7, TP. Hồ Chí Minh (Trục cốt nền cao)", 10.741249, 106.696083),
    ("Đại lộ Nguyễn Văn Linh", "Quận 7 & Quận 8, TP. Hồ Chí Minh", 10.728905, 106.700323),
    ("Đường Lê Văn Lương", "Quận 7 & Huyện Nhà Bè, TP. Hồ Chí Minh", 10.728843, 106.690866),
    ("Đường Phạm Thế Hiển", "Quận 8, TP. Hồ Chí Minh", 10.745658, 106.680369),
    ("Đường Tạ Quang Bửu", "Quận 8, TP. Hồ Chí Minh (Trục cốt nền cao)", 10.739045, 106.674580),
    ("Đường Dương Bá Trạc", "Quận 8, TP. Hồ Chí Minh", 10.745000, 106.685000),
    ("Đường Phạm Hùng", "Quận 8, TP. Hồ Chí Minh", 10.739045, 106.674580),
    ("Đường Nguyễn Lương Bằng", "Phú Mỹ Hưng, Quận 7, TP. Hồ Chí Minh", 10.731033, 106.720309),
    ("Đường Lâm Văn Bền", "Quận 7, TP. Hồ Chí Minh", 10.738784, 106.711214),
    ("Đường Đào Trí", "Quận 7, TP. Hồ Chí Minh (Ven sông Sài Gòn)", 10.735000, 106.741000),
    ("Đường Lê Văn Linh", "Giáp ranh Cầu Kênh Tẻ, TP. Hồ Chí Minh", 10.755375, 106.701789),
    ("Đường Nguyễn Bình", "Huyện Nhà Bè, TP. Hồ Chí Minh", 10.695500, 106.732000),
    ("Đường Cao Lỗ", "Quận 8, TP. Hồ Chí Minh", 10.736000, 106.680100),
    ("Đường Hưng Phú", "Quận 8, TP. Hồ Chí Minh", 10.747000, 106.672700),
    ("Đường Tùng Thiện Vương", "Quận 8, TP. Hồ Chí Minh", 10.748300, 106.665200),
]


def _infer_district_label(lat: float, lon: float) -> str:
    """Suy luận tên Quận/Huyện dựa theo tọa độ thực tế trong vùng Nam Sài Gòn."""
    # Phía tây (Phú Định, Rạch Cát, KDC Phú Lợi…) vẫn thuộc Quận 8 dù vĩ độ thấp hơn 10,718.
    if lon < 106.6600 and lat >= 10.6950:
        return "Quận 8, TP. Hồ Chí Minh"
    if lat < 10.7180:
        return "Huyện Nhà Bè, TP. Hồ Chí Minh"
    if lon < 106.6900:
        return "Quận 8, TP. Hồ Chí Minh"
    return "Quận 7, TP. Hồ Chí Minh"


def _extract_house_number_and_street(raw_query: str) -> Tuple[Optional[str], str]:
    """
    Tách số nhà (nếu có) và phần tên đường từ chuỗi người dùng đang gõ.
    Ví dụ:
      - "15 trần xuân" -> ("15", "trần xuân")
      - "số 28/4A phạm thế" -> ("28/4A", "phạm thế")
      - "lotte mart" -> (None, "lotte mart")
    """
    text = raw_query.strip()
    if not text:
        return None, ""

    m = re.match(
        r"^(?:số\s+|so\s+)?(\d+[a-zA-Z0-9/\-]*)\s+(?:đường\s+|duong\s+|phố\s+|pho\s+)?(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if m:
        house_num = m.group(1).strip()
        street_part = m.group(2).strip()
        # Không tách nếu phần sau là số quận (VD: "Quận 7")
        if not re.match(r"^(?:quận|quan|q\.?)\s*\d+$", street_part, flags=re.IGNORECASE):
            return house_num, street_part

    return None, text


class AddressAutocompleteService:
    """
Bộ máy gợi ý địa chỉ tự động kiểu Google Maps kết hợp CSDL SQLite (số tên đường lấy trực tiếp từ dữ liệu),
    bảng `places` OSM (nếu có) và danh bạ Địa danh trọng điểm tại Quận 7, Quận 8, Nhà Bè.
    """

    def __init__(self, db_path: str = "data/processed/flood_route.db"):
        self.db_path = db_path
        self._street_catalog: List[Tuple[str, str, str, float, float, bool]] = []
        self._landmark_catalog: List[Tuple[str, str, str, str, float, float]] = []
        self._places_catalog: List[Tuple[str, str, str, str, str, float, float, bool]] = []
        self._build_index()

    def _build_index(self) -> None:
        """Nạp danh mục địa danh và toàn bộ tên đường thực tế từ SQLite vào bộ nhớ."""
        # 1. Nạp danh mục địa danh (POIs) thuộc địa giới hỗ trợ (Quận 7, Quận 8, Huyện Nhà Bè)
        for name, sub, icon, lat, lon in CURATED_LANDMARKS:
            if not is_within_south_saigon(lat, lon):
                continue
            norm_key = strip_vietnamese_accents(f"{name} {sub}")
            self._landmark_catalog.append((name, sub, icon, norm_key, lat, lon))

        # 2. Nạp các trục đường huyết mạch ưu tiên thuộc vùng hỗ trợ
        seen_norms: Dict[str, bool] = {}
        for st_name, dist_label, lat, lon in PRIORITY_MAJOR_STREETS:
            if not is_within_south_saigon(lat, lon):
                continue
            clean_st = re.sub(r"^(?:Đường|Đại lộ)\s+", "", st_name, flags=re.IGNORECASE).strip()
            norm_st = strip_vietnamese_accents(clean_st)
            seen_norms[norm_st] = True
            self._street_catalog.append((st_name, dist_label, norm_st, lat, lon, False))

        # 3. Quét toàn bộ tên đường & hẻm thực tế từ bảng road_master + routing_edges (và bảng places nếu có)
        if os.path.exists(self.db_path):
            try:
                with sqlite3.connect(self.db_path) as conn:
                    cur = conn.cursor()
                    cur.execute(
                        """
                        SELECT rm.name, re.geom
                        FROM road_master rm
                        JOIN routing_edges re ON re.parent_road_id = rm.road_id
                        WHERE rm.name IS NOT NULL
                          AND rm.name != ''
                          AND rm.name != 'Đường nhánh'
                          AND rm.name != 'Đường nội bộ không tên'
                          AND re.geom IS NOT NULL
                        GROUP BY rm.name
                        ORDER BY LENGTH(rm.name) ASC
                        """
                    )
                    for raw_name, geom_wkt in cur.fetchall():
                        name_str = str(raw_name).strip()
                        norm_name = strip_vietnamese_accents(name_str)
                        if not norm_name or len(norm_name) < 3 or norm_name in seen_norms:
                            continue

                        # Parse tọa độ đầu tiên từ WKT LINESTRING (lon lat, ...)
                        m = re.search(r"LINESTRING\s*\(\s*([0-9\.]+)\s+([0-9\.]+)", str(geom_wkt))
                        if not m:
                            continue
                        lon, lat = float(m.group(1)), float(m.group(2))
                        if not is_within_south_saigon(lat, lon):
                            continue
                        dist_label = _infer_district_label(lat, lon)
                        is_alley = norm_name.startswith("hem ") or norm_name.startswith("ngo ")

                        if not is_alley and not name_str.lower().startswith(("đường", "đại lộ", "quốc lộ", "cầu", "bến", "chợ", "khu")):
                            display_road = f"Đường {name_str}"
                        else:
                            display_road = name_str.replace("Hem ", "Hẻm ")

                        seen_norms[norm_name] = True
                        self._street_catalog.append((display_road, dist_label, norm_name, lat, lon, is_alley))

                    has_places = cur.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'"
                    ).fetchone()
                    if has_places:
                        cols = {r[1] for r in cur.execute("PRAGMA table_info(places)").fetchall()}
                        if {"lat", "lon"}.issubset(cols):
                            sel_name = "name" if "name" in cols else "''"
                            sel_num = (
                                "house_number"
                                if "house_number" in cols
                                else ("housenumber" if "housenumber" in cols else ("addr_housenumber" if "addr_housenumber" in cols else "''"))
                            )
                            sel_st = (
                                "street_name"
                                if "street_name" in cols
                                else ("street" if "street" in cols else ("addr_street" if "addr_street" in cols else "''"))
                            )
                            where_src = " AND COALESCE(source, '') != 'osm_linear_interpolated'" if "source" in cols else ""
                            for p_name, p_num, p_st, p_lat, p_lon in cur.execute(
                                f"SELECT COALESCE({sel_name}, ''), COALESCE({sel_num}, ''), COALESCE({sel_st}, ''), lat, lon "
                                f"FROM places WHERE lat IS NOT NULL AND lon IS NOT NULL{where_src} LIMIT 5000"
                            ).fetchall():
                                p_lat_f, p_lon_f = float(p_lat), float(p_lon)
                                if not is_within_south_saigon(p_lat_f, p_lon_f):
                                    continue
                                p_num_s = str(p_num).strip()
                                p_st_s = str(p_st).strip()
                                p_name_s = str(p_name).strip()
                                if p_num_s and p_st_s:
                                    label = f"{p_num_s} {p_st_s}"
                                    sub = p_name_s or _infer_district_label(p_lat_f, p_lon_f)
                                    is_hn = True
                                elif p_name_s:
                                    label = p_name_s
                                    sub = p_st_s or _infer_district_label(p_lat_f, p_lon_f)
                                    is_hn = False
                                else:
                                    continue
                                label_norm = strip_vietnamese_accents(label)
                                norm_p = strip_vietnamese_accents(f"{label} {sub}")
                                icon = "📍" if is_hn else "🏢"
                                self._places_catalog.append((label, label_norm, sub, icon, norm_p, p_lat_f, p_lon_f, is_hn))
            except Exception:
                pass

    def street_count(self) -> int:
        """Số tuyến đường & hẻm thực tế đang có trong danh bạ (đếm từ dữ liệu, không ghi cứng)."""
        return len(self._street_catalog)

    def street_count_label(self) -> str:
        """Số tuyến dạng kiểu Việt Nam (dấu chấm ngăn nghìn), ví dụ 2153 -> '2.153'."""
        return f"{self.street_count():,}".replace(",", ".")

    def directory_labels(self) -> List[str]:
        """Toàn bộ mục danh bạ trong vùng hỗ trợ (địa danh + các tuyến đường thuộc Q7/Q8/Nhà Bè)."""
        return [
            f"{name} ({sub})"
            for name, sub, _, _, lat, lon in self._landmark_catalog
            if is_within_south_saigon(lat, lon)
        ] + [
            f"{road} — {dist}"
            for road, dist, _, lat, lon, _ in self._street_catalog
            if is_within_south_saigon(lat, lon)
        ]

    def _resolve_house_number_suggestion(
        self,
        display_text: str,
        fallback_lat: float,
        fallback_lon: float,
    ) -> Tuple[float, float, str]:
        """Nội suy / tra cứu tọa độ chuẩn xác cho gợi ý có kèm số nhà."""
        resolved = SpatialService.geocode_offline_with_metadata(display_text, db_path=self.db_path)
        if resolved is not None:
            return resolved.coords[0], resolved.coords[1], resolved.confidence
        return fallback_lat, fallback_lon, "street_centroid"

    def suggest(self, raw_query: str, limit: int = 6) -> List[AddressSuggestion]:
        """
        Trả về danh sách tối đa `limit` gợi ý địa chỉ sát nhất với chuỗi người dùng đang gõ.
        Hỗ trợ gõ số nhà + tên đường viết tắt/không dấu (VD: "15 trần xuân" -> "15 Đường Trần Xuân Soạn, Quận 7")
        và tự động gắn tọa độ đã nội suy dọc theo trục đường thật.
        """
        cleaned_raw = (raw_query or "").strip()
        if not cleaned_raw:
            # Trả về các địa điểm phổ biến mặc định khi ô tìm kiếm trống
            return [
                AddressSuggestion(
                    display_text=name,
                    primary_label=name,
                    secondary_label=sub,
                    category_icon=icon,
                    lat=lat,
                    lon=lon,
                    confidence="exact_poi",
                )
                for name, sub, icon, _, lat, lon in self._landmark_catalog[:limit]
            ]

        house_num, street_part = _extract_house_number_and_street(cleaned_raw)
        norm_search = strip_vietnamese_accents(street_part)
        # Bỏ tiền tố "duong", "pho" trong từ khóa tìm kiếm để khớp nhanh tên đường
        norm_search_core = re.sub(r"^(?:duong|pho|dai lo|tuyen)\s+", "", norm_search).strip()
        if not norm_search_core:
            norm_search_core = norm_search

        results: List[Tuple[int, AddressSuggestion, bool]] = []
        search_tokens = [t for t in norm_search_core.split() if t]
        hn_low = house_num.lower() if house_num else ""

        # 1. Tìm kiếm trong Địa danh (POI): nếu có số nhà -> khớp luôn POI mang đúng số nhà đó (VD: 469 Nguyễn Hữu Thọ)
        for name, sub, icon, norm_key, lat, lon in self._landmark_catalog:
            if house_num is None:
                name_norm = strip_vietnamese_accents(name)
                if name_norm == norm_search_core:
                    score = 100
                elif name_norm.startswith(norm_search_core):
                    score = 92
                elif norm_search_core in name_norm:
                    score = 84
                elif norm_search_core in norm_key:
                    score = 72
                elif len(search_tokens) >= 2 and all(tok in norm_key for tok in search_tokens):
                    score = 70
                else:
                    continue
                sug_conf = "exact_poi"
            else:
                sub_norm = strip_vietnamese_accents(sub)
                # Khớp chính xác số nhà đầu địa chỉ POI hoặc nằm trong dãy số (vd 547 trong 547-549)
                has_exact_hn = bool(
                    re.match(rf"^(?:so\s+)?{re.escape(hn_low)}(?:\b|[-/])", sub_norm)
                )
                if not has_exact_hn:
                    continue
                if norm_search_core and norm_search_core in sub_norm:
                    score = 112
                elif search_tokens and all(tok in sub_norm for tok in search_tokens):
                    score = 104
                else:
                    continue
                sug_conf = "exact_housenumber"

            results.append(
                (
                    score,
                    AddressSuggestion(
                        display_text=name,
                        primary_label=f"{name} ({sub.split(',')[0]})" if house_num else name,
                        secondary_label=sub,
                        category_icon=icon,
                        lat=lat,
                        lon=lon,
                        confidence=sug_conf,
                    ),
                    False,
                )
            )

        # 1b. Tìm kiếm trong bảng `places` của SQLite (OSM POIs & số nhà nếu đã nạp)
        full_norm = strip_vietnamese_accents(cleaned_raw)
        for label, label_norm, sub, icon, norm_p, p_lat, p_lon, is_hn in self._places_catalog:
            if full_norm == label_norm:
                score = 115
            elif label_norm.startswith(full_norm):
                score = 96
            elif house_num and label_norm.startswith(f"{hn_low} ") and norm_search_core and norm_search_core in label_norm:
                score = 109
            elif house_num is None and norm_search_core in norm_p:
                score = 80
            else:
                continue
            results.append(
                (
                    score,
                    AddressSuggestion(
                        display_text=label,
                        primary_label=label,
                        secondary_label=sub,
                        category_icon=icon,
                        lat=p_lat,
                        lon=p_lon,
                        confidence="exact_housenumber" if is_hn else "exact_poi",
                    ),
                    False,
                )
            )

        # 2. Tìm kiếm trên toàn bộ tuyến đường & hẻm thực tế (chỉ giữ đoạn nằm trong địa giới Q7/Q8/Nhà Bè)
        for road_display, dist_label, norm_road, lat, lon, is_alley in self._street_catalog:
            if not is_within_south_saigon(lat, lon):
                continue
            if norm_road == norm_search_core:
                base_score = 98
            elif norm_road.startswith(norm_search_core):
                base_score = 90
            elif f" {norm_search_core}" in f" {norm_road}":
                base_score = 82
            elif norm_search_core in norm_road:
                base_score = 74
            elif len(search_tokens) >= 2 and all(tok in norm_road for tok in search_tokens):
                base_score = 68
            else:
                continue

            if is_alley and not norm_search.startswith("hem"):
                base_score -= 12

            short_dist = dist_label.split(",")[0].strip()
            if house_num and not is_alley:
                full_primary = f"{house_num} {road_display}"
                full_display = f"{house_num} {road_display}, {short_dist}"
                results.append(
                    (
                        base_score + 10,
                        AddressSuggestion(
                            display_text=full_display,
                            primary_label=full_primary,
                            secondary_label=dist_label,
                            category_icon="📍",
                            lat=lat,
                            lon=lon,
                            confidence="interpolated_along_street",
                        ),
                        True,
                    )
                )
                road_full_display = f"{road_display}, {short_dist}"
                results.append(
                    (
                        base_score + 2,
                        AddressSuggestion(
                            display_text=road_full_display,
                            primary_label=road_display,
                            secondary_label=dist_label,
                            category_icon="🛣️",
                            lat=lat,
                            lon=lon,
                            confidence="street_centroid",
                        ),
                        False,
                    )
                )
            else:
                alley_bonus = 6 if (house_num and is_alley and f" {house_num} " in f" {norm_road} ") else 0
                full_display = f"{road_display}, {short_dist}"
                results.append(
                    (
                        base_score + alley_bonus,
                        AddressSuggestion(
                            display_text=full_display,
                            primary_label=road_display,
                            secondary_label=dist_label,
                            category_icon="🛣️" if not is_alley else "🏘️",
                            lat=lat,
                            lon=lon,
                            confidence="exact_housenumber" if alley_bonus > 0 else "street_centroid",
                        ),
                        False,
                    )
                )

        # Sắp xếp điểm từ cao xuống thấp, lọc trùng và CHỈ nội suy tọa độ cho top `limit` gợi ý cuối cùng (< 2ms)
        results.sort(key=lambda item: (-item[0], len(item[1].primary_label)))
        unique_suggestions: List[AddressSuggestion] = []
        seen_display = set()
        street_norms = {entry[2] for entry in self._street_catalog}
        curated_names = {entry[0] for entry in self._landmark_catalog}
        for _, sug, needs_interp in results:
            key_lower = sug.display_text.lower()
            if key_lower in seen_display:
                continue
            seen_display.add(key_lower)
            if sug.confidence == "exact_poi" and sug.display_text not in curated_names:
                # Tên phụ không dấu của bộ định vị (VD "Nguyen Huu Tho" trỏ về Lotte Mart) lọt vào bảng places:
                # trùng tên một con đường thì bỏ, gợi ý đường thật đã có ở mục 🛣️.
                label_norm = re.sub(r"^(?:duong|pho|dai lo)\s+", "", strip_vietnamese_accents(sug.display_text)).strip()
                if label_norm in street_norms:
                    continue
            if sug.confidence == "exact_poi":
                # Nhiều tên cho cùng một chỗ (VD "Lotte", "Lotte Quan 7", "Lotte Mart Q7"): gộp thành một mục,
                # giữ tên trong danh mục chuẩn, rồi tới tên có dấu tiếng Việt.
                twin = next((i for i, kept in enumerate(unique_suggestions)
                             if kept.confidence == "exact_poi" and _same_spot(kept, sug)), None)
                if twin is not None:
                    if _better_label(sug, unique_suggestions[twin], curated_names):
                        unique_suggestions[twin] = sug
                    continue
            if needs_interp:
                r_lat, r_lon, r_conf = self._resolve_house_number_suggestion(
                    sug.display_text, sug.lat, sug.lon
                )
                if not is_within_south_saigon(r_lat, r_lon):
                    continue
                sug = AddressSuggestion(
                    display_text=sug.display_text,
                    primary_label=sug.primary_label,
                    secondary_label=sug.secondary_label,
                    category_icon=sug.category_icon,
                    lat=r_lat,
                    lon=r_lon,
                    confidence=r_conf,
                )
            unique_suggestions.append(sug)
            if len(unique_suggestions) >= limit:
                break

        return unique_suggestions


def _same_spot(a: "AddressSuggestion", b: "AddressSuggestion", max_m: float = 30.0) -> bool:
    """Hai gợi ý chỉ cùng một chỗ (cách nhau dưới `max_m` mét)."""
    dy = (a.lat - b.lat) * 111_320.0
    dx = (a.lon - b.lon) * 111_320.0 * 0.982  # cos(10,7°)
    return (dx * dx + dy * dy) ** 0.5 < max_m


def _better_label(new: "AddressSuggestion", old: "AddressSuggestion", curated: set) -> bool:
    """Tên trong danh mục chuẩn hơn tên phụ; tên có dấu tiếng Việt hơn tên không dấu."""
    if (new.display_text in curated) != (old.display_text in curated):
        return new.display_text in curated
    def accented(text: str) -> bool:
        return strip_vietnamese_accents(text) != text.lower()
    return accented(new.display_text) and not accented(old.display_text)


_AUTOCOMPLETE_SINGLETON: Optional[AddressAutocompleteService] = None


def get_autocomplete_service() -> AddressAutocompleteService:
    """Lấy thực thể Singleton của AddressAutocompleteService (khởi tạo 1 lần duy nhất)."""
    global _AUTOCOMPLETE_SINGLETON
    if _AUTOCOMPLETE_SINGLETON is None:
        _AUTOCOMPLETE_SINGLETON = AddressAutocompleteService()
    return _AUTOCOMPLETE_SINGLETON
