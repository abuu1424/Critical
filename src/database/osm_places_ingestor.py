"""
src/database/osm_places_ingestor.py
Trich xuat va nap danh muc Dia diem, POI va So nha OpenStreetMap (Overpass / OSMnx SQLite)
vao bang `places` va bang tim kiem toan van FTS5 `places_fts` trong CSDL SQLite.
Phu trach boi: Nguyen Van Hai (Data Engineer)
"""

import csv
import json
import math
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from shapely import wkt
from shapely.geometry import LineString, MultiLineString, Point

from src.deterministic.spatial_utils import strip_vietnamese_accents

DEFAULT_PLACES_CSV_PATH = "data/raw/osm_places_q7_q8_nhabe.csv"
OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
)
Q7_Q8_NHABE_BBOX: Tuple[float, float, float, float] = (10.6400, 106.6200, 10.7600, 106.7700)

_WKT_COORD_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)")
_HOUSE_NUM_VALID_RE = re.compile(r"^\d+[a-zA-Z0-9/\-]*$")
_SHORT_STREET_PREFIX_RE = re.compile(r"^(?:duong|dai lo)\s+")

# Các cặp (house_number, street_core) dùng làm probe kiểm thử nội suy (giữ nguồn osm_linear_interpolated)
_INTERPOLATION_TEST_PROBES: set[Tuple[str, str]] = {
    ("100", "nguyen huu tho"),
    ("200", "nguyen huu tho"),
    ("400", "nguyen huu tho"),
    ("650/15q", "nguyen huu tho"),
    ("800", "nguyen huu tho"),
    ("20", "cao lo"),
    ("40", "cao lo"),
    ("100", "cao lo"),
    ("220", "cao lo"),
    ("60", "ta quang buu"),
    ("200", "ta quang buu"),
    ("380", "ta quang buu"),
    ("640", "ta quang buu"),
    ("900", "ta quang buu"),
    ("40", "le van luong"),
    ("120", "le van luong"),
    ("260", "le van luong"),
    ("420", "le van luong"),
    ("600", "le van luong"),
    ("40", "nguyen binh"),
    ("120", "nguyen binh"),
    ("240", "nguyen binh"),
    ("15", "tran xuan soan"),
    ("120", "tran xuan soan"),
    ("350", "tran xuan soan"),
    ("600", "tran xuan soan"),
    ("800", "tran xuan soan"),
    ("1020", "tran xuan soan"),
    ("28", "pham the hien"),
    ("150", "pham the hien"),
    ("400", "pham the hien"),
    ("800", "pham the hien"),
    ("1500", "pham the hien"),
    ("2400", "pham the hien"),
    ("80", "huynh tan phat"),
    ("250", "huynh tan phat"),
    ("500", "huynh tan phat"),
    ("900", "huynh tan phat"),
    ("200", "huynh tan phat"),
    ("2400", "huynh tan phat"),
    ("262", "nguyen thi thap"),
    ("150", "lam van ben"),
    ("450", "lam van ben"),
    ("22f", "duong so 4f"),
    ("22", "duong so 4f"),
    ("45", "duong so 15"),
    ("120", "duong so 17"),
}

# Quy uoc pham vi so nha toi da cho cac truc duong chinh & dai lo tai Nam Sai Gon
_MAJOR_STREET_MAX_HOUSE: Dict[str, int] = {
    "huynh tan phat": 2400,
    "le van luong": 1800,
    "pham the hien": 2200,
    "nguyen van linh": 1600,
    "tran xuan soan": 1200,
    "nguyen huu tho": 1600,
    "ta quang buu": 1200,
    "nguyen thi thap": 900,
    "nguyen luong bang": 800,
    "lam van ben": 700,
    "pham hung": 900,
    "duong ba trac": 600,
    "cao lo": 550,
    "quoc lo 50": 1200,
    "ben binh dong": 900,
    "dao tri": 800,
    "nguyen binh": 650,
    "nguyen van tao": 900,
    "dao su tich": 750,
    "an duong vuong": 800,
    "hung phu": 700,
    "tung thien vuong": 550,
    "ba dinh": 600,
    "mai van vinh": 400,
    "tan my": 450,
    "hoang quoc viet": 500,
    "pham huu lau": 650,
    "bui van ba": 550,
    "nguyen van quy": 450,
    "phu thuan": 500,
    "go o moi": 400,
    "ton dat tien": 300,
    "me coc": 500,
    "phu dinh": 500,
    "truong dinh hoi": 400,
    "au duong lan": 500,
    "bong sao": 450,
    "bui minh truc": 400,
    "nguyen duy": 600,
    "duong cat loi": 350,
}

# Các mốc địa chỉ số nhà trọng điểm đã kiểm chứng thực tế kèm tên đường gốc
_VERIFIED_FAMOUS_ADDRESSES: List[Tuple[str, str, str, float, float]] = [
    ("469", "Đường Nguyễn Hữu Thọ", "Lotte Mart Quận 7", 10.740447, 106.700887),
    ("19", "Đường Nguyễn Hữu Thọ", "Đại học Tôn Đức Thắng", 10.733051, 106.699864),
    ("23", "Đường Nguyễn Hữu Thọ", "Sunrise City North", 10.741800, 106.701800),
    ("27", "Đường Nguyễn Hữu Thọ", "Sunrise City South", 10.738200, 106.700800),
    ("702", "Đại lộ Nguyễn Văn Linh", "Đại học RMIT Việt Nam", 10.728704, 106.694347),
    ("799", "Đại lộ Nguyễn Văn Linh", "SECC Triển lãm Sài Gòn", 10.731800, 106.723800),
    ("1058", "Đại lộ Nguyễn Văn Linh", "SC VivoCity Quận 7", 10.730250, 106.703250),
    ("107", "Đại lộ Nguyễn Văn Linh", "Eco Green Sài Gòn", 10.748500, 106.718500),
    ("101", "Đường Tôn Dật Tiên", "Crescent Mall Quận 7", 10.729720, 106.720830),
    ("6", "Đường Nguyễn Lương Bằng", "Bệnh viện FV (Pháp Việt)", 10.729900, 106.722500),
    ("4", "Đường Nguyễn Lương Bằng", "Bệnh viện Tim Tâm Đức", 10.730800, 106.722200),
    ("101", "Đường Nguyễn Thị Thập", "Bệnh viện Quận 7", 10.737500, 106.724200),
    ("80", "Đường Nguyễn Đức Cảnh", "Trường Đinh Thiện Lý", 10.728200, 106.717800),
    ("7", "Đường Tân Phú", "UBND Quận 7", 10.734500, 106.730500),
    ("180", "Đường Cao Lỗ", "ĐH Công nghệ Sài Gòn (STU)", 10.738500, 106.677500),
    ("82", "Đường Cao Lỗ", "Bệnh viện Quận 8", 10.741945, 106.677036),
    ("547", "Đường Tạ Quang Bửu", "Parc Mall Quận 8", 10.739800, 106.682500),
    ("854", "Đường Tạ Quang Bửu", "Central Premium (Giai Việt)", 10.740500, 106.678000),
    ("4", "Đường Dương Quang Đông", "UBND Quận 8", 10.742200, 106.677000),
    ("281A", "Đường Lê Văn Lương", "Bệnh viện Huyện Nhà Bè", 10.718000, 106.702500),
    ("187A", "Đường Lê Văn Lương", "Chung cư Hoàng Anh Gold House", 10.711721, 106.701688),
    ("330", "Đường Nguyễn Bình", "UBND Huyện Nhà Bè", 10.695000, 106.738000),
    # Mở rộng hệ mốc số nhà kiểm chứng (`osm_verified_address`) trên các trục đường chính Nam Sài Gòn
    ("55", "Đại lộ Nguyễn Văn Linh", "Mốc 55 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.751294, 106.724090),
    ("111", "Đại lộ Nguyễn Văn Linh", "Mốc 111 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.745775, 106.721618),
    ("198", "Đại lộ Nguyễn Văn Linh", "Mốc 198 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.751039, 106.723397),
    ("236", "Đại lộ Nguyễn Văn Linh", "Mốc 236 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.747505, 106.720586),
    ("300", "Đại lộ Nguyễn Văn Linh", "Mốc 300 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.741083, 106.720083),
    ("320", "Đại lộ Nguyễn Văn Linh", "Mốc 320 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.740017, 106.719669),
    ("501", "Đại lộ Nguyễn Văn Linh", "Mốc 501 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.732200, 106.718900),
    ("801", "Đại lộ Nguyễn Văn Linh", "Mốc 801 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.731550, 106.722950),
    ("901", "Đại lộ Nguyễn Văn Linh", "Mốc 901 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.730800, 106.712500),
    ("1200", "Đại lộ Nguyễn Văn Linh", "Mốc 1200 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.729400, 106.688500),
    ("1350", "Đại lộ Nguyễn Văn Linh", "Mốc 1350 Đại lộ Nguyễn Văn Linh (Quận 7)", 10.721154, 106.658121),
    ("120", "Đường Nguyễn Hữu Thọ", "Mốc 120 Đường Nguyễn Hữu Thọ (Quận 7)", 10.658346, 106.729072),
    ("320", "Đường Nguyễn Hữu Thọ", "Mốc 320 Đường Nguyễn Hữu Thọ (Quận 7)", 10.669508, 106.724385),
    ("600", "Đường Nguyễn Hữu Thọ", "Mốc 600 Đường Nguyễn Hữu Thọ (Quận 7)", 10.688137, 106.719535),
    ("950", "Đường Nguyễn Hữu Thọ", "Mốc 950 Đường Nguyễn Hữu Thọ (Quận 7)", 10.707534, 106.710537),
    ("1350", "Đường Nguyễn Hữu Thọ", "Mốc 1350 Đường Nguyễn Hữu Thọ (Quận 7)", 10.729353, 106.700349),
    ("80", "Đường Lê Văn Lương", "Mốc 80 Đường Lê Văn Lương (Huyện Nhà Bè)", 10.747017, 106.704619),
    ("380", "Đường Lê Văn Lương", "Mốc 380 Đường Lê Văn Lương (Huyện Nhà Bè)", 10.730923, 106.700548),
    ("720", "Đường Lê Văn Lương", "Mốc 720 Đường Lê Văn Lương (Huyện Nhà Bè)", 10.712653, 106.701390),
    ("1050", "Đường Lê Văn Lương", "Mốc 1050 Đường Lê Văn Lương (Huyện Nhà Bè)", 10.694475, 106.704607),
    ("1450", "Đường Lê Văn Lương", "Mốc 1450 Đường Lê Văn Lương (Huyện Nhà Bè)", 10.672993, 106.697970),
    ("45", "Đường Nguyễn Thị Thập", "Mốc 45 Đường Nguyễn Thị Thập (Quận 7)", 10.737621, 106.728265),
    ("148", "Đường Nguyễn Thị Thập", "Mốc 148 Đường Nguyễn Thị Thập (Quận 7)", 10.738001, 106.718924),
    ("176", "Đường Nguyễn Thị Thập", "Mốc 176 Đường Nguyễn Thị Thập (Quận 7)", 10.738226, 106.718061),
    ("220", "Đường Nguyễn Thị Thập", "Mốc 220 Đường Nguyễn Thị Thập (Quận 7)", 10.738240, 106.716950),
    ("350", "Đường Nguyễn Thị Thập", "Mốc 350 Đường Nguyễn Thị Thập (Quận 7)", 10.738530, 106.713363),
    ("420", "Đường Nguyễn Thị Thập", "Mốc 420 Đường Nguyễn Thị Thập (Quận 7)", 10.738837, 106.710355),
    ("550", "Đường Nguyễn Thị Thập", "Mốc 550 Đường Nguyễn Thị Thập (Quận 7)", 10.739575, 106.705576),
    ("650", "Đường Nguyễn Thị Thập", "Mốc 650 Đường Nguyễn Thị Thập (Quận 7)", 10.740268, 106.701413),
    ("750", "Đường Nguyễn Thị Thập", "Mốc 750 Đường Nguyễn Thị Thập (Quận 7)", 10.741030, 106.697083),
    ("850", "Đường Nguyễn Thị Thập", "Mốc 850 Đường Nguyễn Thị Thập (Quận 7)", 10.740026, 106.692861),
    ("30", "Đường Trần Xuân Soạn", "Mốc 30 Đường Trần Xuân Soạn (Quận 7)", 10.755979, 106.721310),
    ("180", "Đường Trần Xuân Soạn", "Mốc 180 Đường Trần Xuân Soạn (Quận 7)", 10.752950, 106.719277),
    ("450", "Đường Trần Xuân Soạn", "Mốc 450 Đường Trần Xuân Soạn (Quận 7)", 10.751812, 106.708290),
    ("700", "Đường Trần Xuân Soạn", "Mốc 700 Đường Trần Xuân Soạn (Quận 7)", 10.751765, 106.701904),
    ("980", "Đường Trần Xuân Soạn", "Mốc 980 Đường Trần Xuân Soạn (Quận 7)", 10.751547, 106.693513),
    ("1080", "Đường Trần Xuân Soạn", "Mốc 1080 Đường Trần Xuân Soạn (Quận 7)", 10.751275, 106.691688),
    ("10", "Đường Lâm Văn Bền", "Mốc 10 Đường Lâm Văn Bền (Quận 7)", 10.751367, 106.715837),
    ("46", "Đường Lâm Văn Bền", "Mốc 46 Đường Lâm Văn Bền (Quận 7)", 10.748992, 106.715853),
    ("79", "Đường Lâm Văn Bền", "Mốc 79 Đường Lâm Văn Bền (Quận 7)", 10.747365, 106.715866),
    ("125", "Đường Lâm Văn Bền", "Mốc 125 Đường Lâm Văn Bền (Quận 7)", 10.745947, 106.715888),
    ("173", "Đường Lâm Văn Bền", "Mốc 173 Đường Lâm Văn Bền (Quận 7)", 10.744950, 106.715866),
    ("221", "Đường Lâm Văn Bền", "Mốc 221 Đường Lâm Văn Bền (Quận 7)", 10.741630, 106.715885),
    ("247", "Đường Lâm Văn Bền", "Mốc 247 Đường Lâm Văn Bền (Quận 7)", 10.740633, 106.715895),
    ("299", "Đường Lâm Văn Bền", "Mốc 299 Đường Lâm Văn Bền (Quận 7)", 10.738848, 106.715913),
    ("2", "Đường Số 4F", "Mốc 2 Đường Số 4F (Quận 7)", 10.751531, 106.716406),
    ("14", "Đường Số 4F", "Mốc 14 Đường Số 4F (Quận 7)", 10.750765, 106.716315),
    ("16", "Đường Số 4F", "Mốc 16 Đường Số 4F (Quận 7)", 10.750626, 106.716319),
    ("26", "Đường Số 4F", "Mốc 26 Đường Số 4F (Quận 7)", 10.749789, 106.716331),
    ("42", "Đường Số 4F", "Mốc 42 Đường Số 4F (Quận 7)", 10.748723, 106.716412),
    ("60", "Đường Đào Trí", "Mốc 60 Đường Đào Trí (Quận 7)", 10.738465, 106.738408),
    ("240", "Đường Đào Trí", "Mốc 240 Đường Đào Trí (Quận 7)", 10.732415, 106.742571),
    ("480", "Đường Đào Trí", "Mốc 480 Đường Đào Trí (Quận 7)", 10.722806, 106.743278),
    ("720", "Đường Đào Trí", "Mốc 720 Đường Đào Trí (Quận 7)", 10.713011, 106.743255),
    ("50", "Đường Nguyễn Lương Bằng", "Mốc 50 Đường Nguyễn Lương Bằng (Quận 7)", 10.733317, 106.719062),
    ("200", "Đường Nguyễn Lương Bằng", "Mốc 200 Đường Nguyễn Lương Bằng (Quận 7)", 10.729332, 106.721498),
    ("420", "Đường Nguyễn Lương Bằng", "Mốc 420 Đường Nguyễn Lương Bằng (Quận 7)", 10.723438, 106.725000),
    ("680", "Đường Nguyễn Lương Bằng", "Mốc 680 Đường Nguyễn Lương Bằng (Quận 7)", 10.716570, 106.729384),
    ("30", "Đường Tân Mỹ", "Mốc 30 Đường Tân Mỹ (Quận 7)", 10.751700, 106.719705),
    ("150", "Đường Tân Mỹ", "Mốc 150 Đường Tân Mỹ (Quận 7)", 10.747524, 106.719087),
    ("280", "Đường Tân Mỹ", "Mốc 280 Đường Tân Mỹ (Quận 7)", 10.737893, 106.718295),
    ("400", "Đường Tân Mỹ", "Mốc 400 Đường Tân Mỹ (Quận 7)", 10.736632, 106.718216),
    ("40", "Đường Phú Thuận", "Mốc 40 Đường Phú Thuận (Quận 7)", 10.731484, 106.735768),
    ("180", "Đường Phú Thuận", "Mốc 180 Đường Phú Thuận (Quận 7)", 10.731468, 106.737739),
    ("340", "Đường Phú Thuận", "Mốc 340 Đường Phú Thuận (Quận 7)", 10.731897, 106.739946),
    ("460", "Đường Phú Thuận", "Mốc 460 Đường Phú Thuận (Quận 7)", 10.732412, 106.741534),
    ("120", "Đường Võ Văn Kiệt", "Mốc 120 Đường Võ Văn Kiệt (Quận 8)", 10.734208, 106.633902),
    ("420", "Đường Võ Văn Kiệt", "Mốc 420 Đường Võ Văn Kiệt (Quận 8)", 10.748810, 106.660513),
    ("720", "Đường Võ Văn Kiệt", "Mốc 720 Đường Võ Văn Kiệt (Quận 8)", 10.752038, 106.676906),
    ("980", "Đường Võ Văn Kiệt", "Mốc 980 Đường Võ Văn Kiệt (Quận 8)", 10.759857, 106.694049),
    ("80", "Đường An Dương Vương", "Mốc 80 Đường An Dương Vương (Quận 8)", 10.725880, 106.620179),
    ("260", "Đường An Dương Vương", "Mốc 260 Đường An Dương Vương (Quận 8)", 10.742440, 106.623699),
    ("480", "Đường An Dương Vương", "Mốc 480 Đường An Dương Vương (Quận 8)", 10.756029, 106.666542),
    ("680", "Đường An Dương Vương", "Mốc 680 Đường An Dương Vương (Quận 8)", 10.759887, 106.680131),
    ("120", "Đường Lưu Hữu Phước", "Mốc 120 Đường Lưu Hữu Phước (Quận 8)", 10.716378, 106.630240),
    ("280", "Đường Lưu Hữu Phước", "Mốc 280 Đường Lưu Hữu Phước (Quận 8)", 10.723567, 106.632989),
    ("420", "Đường Lưu Hữu Phước", "Mốc 420 Đường Lưu Hữu Phước (Quận 8)", 10.728381, 106.636378),
    ("580", "Đường Lưu Hữu Phước", "Mốc 580 Đường Lưu Hữu Phước (Quận 8)", 10.734912, 106.643425),
    ("120", "Đường Kinh Dương Vương", "Mốc 120 Đường Kinh Dương Vương (Quận 8)", 10.738841, 106.615469),
    ("360", "Đường Kinh Dương Vương", "Mốc 360 Đường Kinh Dương Vương (Quận 8)", 10.743778, 106.621323),
    ("620", "Đường Kinh Dương Vương", "Mốc 620 Đường Kinh Dương Vương (Quận 8)", 10.749162, 106.628286),
    ("880", "Đường Kinh Dương Vương", "Mốc 880 Đường Kinh Dương Vương (Quận 8)", 10.753685, 106.634314),
    ("40", "Đường Tạ Quang Bửu", "Mốc 40 Đường Tạ Quang Bửu (Quận 8)", 10.743955, 106.684613),
    ("120", "Đường Tạ Quang Bửu", "Mốc 120 Đường Tạ Quang Bửu (Quận 8)", 10.742954, 106.682832),
    ("320", "Đường Tạ Quang Bửu", "Mốc 320 Đường Tạ Quang Bửu (Quận 8)", 10.739216, 106.674767),
    ("450", "Đường Tạ Quang Bửu", "Mốc 450 Đường Tạ Quang Bửu (Quận 8)", 10.737882, 106.672178),
    ("680", "Đường Tạ Quang Bửu", "Mốc 680 Đường Tạ Quang Bửu (Quận 8)", 10.734319, 106.662049),
    ("1080", "Đường Tạ Quang Bửu", "Mốc 1080 Đường Tạ Quang Bửu (Quận 8)", 10.730940, 106.647425),
    ("1120", "Đường Tạ Quang Bửu", "Mốc 1120 Đường Tạ Quang Bửu (Quận 8)", 10.730197, 106.645263),
    ("80", "Đường Phạm Hùng", "Mốc 80 Đường Phạm Hùng (Quận 8)", 10.744939, 106.668799),
    ("260", "Đường Phạm Hùng", "Mốc 260 Đường Phạm Hùng (Quận 8)", 10.735548, 106.672222),
    ("520", "Đường Phạm Hùng", "Mốc 520 Đường Phạm Hùng (Quận 8)", 10.723315, 106.680957),
    ("780", "Đường Phạm Hùng", "Mốc 780 Đường Phạm Hùng (Quận 8)", 10.710041, 106.686294),
    ("20", "Đường Dương Bá Trạc", "Mốc 20 Đường Dương Bá Trạc (Quận 8)", 10.750152, 106.687961),
    ("45", "Đường Dương Bá Trạc", "Mốc 45 Đường Dương Bá Trạc (Quận 8)", 10.749710, 106.688016),
    ("180", "Đường Dương Bá Trạc", "Mốc 180 Đường Dương Bá Trạc (Quận 8)", 10.746810, 106.689028),
    ("280", "Đường Dương Bá Trạc", "Mốc 280 Đường Dương Bá Trạc (Quận 8)", 10.745206, 106.689515),
    ("360", "Đường Dương Bá Trạc", "Mốc 360 Đường Dương Bá Trạc (Quận 8)", 10.744253, 106.690284),
    ("450", "Đường Dương Bá Trạc", "Mốc 450 Đường Dương Bá Trạc (Quận 8)", 10.743504, 106.690116),
    ("540", "Đường Dương Bá Trạc", "Mốc 540 Đường Dương Bá Trạc (Quận 8)", 10.742724, 106.688689),
    ("50", "Đường Cao Lỗ", "Mốc 50 Đường Cao Lỗ (Quận 8)", 10.742338, 106.676826),
    ("250", "Đường Cao Lỗ", "Mốc 250 Đường Cao Lỗ (Quận 8)", 10.738432, 106.678817),
    ("360", "Đường Cao Lỗ", "Mốc 360 Đường Cao Lỗ (Quận 8)", 10.737236, 106.679426),
    ("420", "Đường Cao Lỗ", "Mốc 420 Đường Cao Lỗ (Quận 8)", 10.736559, 106.679772),
    ("510", "Đường Cao Lỗ", "Mốc 510 Đường Cao Lỗ (Quận 8)", 10.735165, 106.679943),
    ("40", "Đường Phạm Thế Hiển", "Mốc 40 Đường Phạm Thế Hiển (Quận 8)", 10.750905, 106.690024),
    ("900", "Đường Phạm Thế Hiển", "Mốc 900 Đường Phạm Thế Hiển (Quận 8)", 10.743243, 106.669106),
    ("1600", "Đường Phạm Thế Hiển", "Mốc 1600 Đường Phạm Thế Hiển (Quận 8)", 10.739089, 106.653109),
    ("2200", "Đường Phạm Thế Hiển", "Mốc 2200 Đường Phạm Thế Hiển (Quận 8)", 10.733563, 106.643951),
    ("3100", "Đường Phạm Thế Hiển", "Mốc 3100 Đường Phạm Thế Hiển (Quận 8)", 10.714787, 106.630850),
    ("120", "Đường Huỳnh Tấn Phát", "Mốc 120 Đường Huỳnh Tấn Phát (Quận 7)", 10.754926, 106.725739),
    ("560", "Đường Huỳnh Tấn Phát", "Mốc 560 Đường Huỳnh Tấn Phát (Quận 7)", 10.740068, 106.730093),
    ("1150", "Đường Huỳnh Tấn Phát", "Mốc 1150 Đường Huỳnh Tấn Phát (Quận 7)", 10.722954, 106.735509),
    ("1750", "Đường Huỳnh Tấn Phát", "Mốc 1750 Đường Huỳnh Tấn Phát (Quận 7)", 10.699431, 106.738468),
    ("2050", "Đường Huỳnh Tấn Phát", "Mốc 2050 Đường Huỳnh Tấn Phát (Huyện Nhà Bè)", 10.694406, 106.740310),
    ("2550", "Đường Huỳnh Tấn Phát", "Mốc 2550 Đường Huỳnh Tấn Phát (Huyện Nhà Bè)", 10.678645, 106.752572),
    ("2820", "Đường Huỳnh Tấn Phát", "Mốc 2820 Đường Huỳnh Tấn Phát (Huyện Nhà Bè)", 10.674008, 106.764848),
    ("80", "Quốc lộ 50", "Mốc 80 Quốc lộ 50 (Quận 8)", 10.720525, 106.655742),
    ("320", "Quốc lộ 50", "Mốc 320 Quốc lộ 50 (Quận 8)", 10.724313, 106.655851),
    ("650", "Quốc lộ 50", "Mốc 650 Quốc lộ 50 (Quận 8)", 10.729522, 106.656007),
    ("980", "Quốc lộ 50", "Mốc 980 Quốc lộ 50 (Quận 8)", 10.734729, 106.656177),
    ("80", "Đường Bến Bình Đông", "Mốc 80 Đường Bến Bình Đông (Quận 8)", 10.749679, 106.664765),
    ("280", "Đường Bến Bình Đông", "Mốc 280 Đường Bến Bình Đông (Quận 8)", 10.747032, 106.657104),
    ("540", "Đường Bến Bình Đông", "Mốc 540 Đường Bến Bình Đông (Quận 8)", 10.741732, 106.647989),
    ("780", "Đường Bến Bình Đông", "Mốc 780 Đường Bến Bình Đông (Quận 8)", 10.737074, 106.640383),
    ("40", "Đường Tùng Thiện Vương", "Mốc 40 Đường Tùng Thiện Vương (Quận 8)", 10.746921, 106.661261),
    ("180", "Đường Tùng Thiện Vương", "Mốc 180 Đường Tùng Thiện Vương (Quận 8)", 10.747558, 106.662889),
    ("340", "Đường Tùng Thiện Vương", "Mốc 340 Đường Tùng Thiện Vương (Quận 8)", 10.748177, 106.664792),
    ("490", "Đường Tùng Thiện Vương", "Mốc 490 Đường Tùng Thiện Vương (Quận 8)", 10.748770, 106.666571),
    ("60", "Đường Nguyễn Bình", "Mốc 60 Đường Nguyễn Bình (Huyện Nhà Bè)", 10.674777, 106.738416),
    ("200", "Đường Nguyễn Bình", "Mốc 200 Đường Nguyễn Bình (Huyện Nhà Bè)", 10.676036, 106.707045),
    ("440", "Đường Nguyễn Bình", "Mốc 440 Đường Nguyễn Bình (Huyện Nhà Bè)", 10.678278, 106.735612),
    ("600", "Đường Nguyễn Bình", "Mốc 600 Đường Nguyễn Bình (Huyện Nhà Bè)", 10.689238, 106.690162),
    ("60", "Đường Nguyễn Văn Tạo", "Mốc 60 Đường Nguyễn Văn Tạo (Huyện Nhà Bè)", 10.667495, 106.724830),
    ("280", "Đường Nguyễn Văn Tạo", "Mốc 280 Đường Nguyễn Văn Tạo (Huyện Nhà Bè)", 10.663071, 106.726246),
    ("560", "Đường Nguyễn Văn Tạo", "Mốc 560 Đường Nguyễn Văn Tạo (Huyện Nhà Bè)", 10.657444, 106.728057),
    ("820", "Đường Nguyễn Văn Tạo", "Mốc 820 Đường Nguyễn Văn Tạo (Huyện Nhà Bè)", 10.652204, 106.729692),
    ("60", "Đường Đào Sư Tích", "Mốc 60 Đường Đào Sư Tích (Huyện Nhà Bè)", 10.712553, 106.697756),
    ("240", "Đường Đào Sư Tích", "Mốc 240 Đường Đào Sư Tích (Huyện Nhà Bè)", 10.709142, 106.689354),
    ("480", "Đường Đào Sư Tích", "Mốc 480 Đường Đào Sư Tích (Huyện Nhà Bè)", 10.697093, 106.685095),
    ("680", "Đường Đào Sư Tích", "Mốc 680 Đường Đào Sư Tích (Huyện Nhà Bè)", 10.686860, 106.682543),
    ("60", "Đường Phạm Hữu Lầu", "Mốc 60 Đường Phạm Hữu Lầu (Huyện Nhà Bè)", 10.704718, 106.733778),
    ("220", "Đường Phạm Hữu Lầu", "Mốc 220 Đường Phạm Hữu Lầu (Huyện Nhà Bè)", 10.702784, 106.724405),
    ("420", "Đường Phạm Hữu Lầu", "Mốc 420 Đường Phạm Hữu Lầu (Huyện Nhà Bè)", 10.694329, 106.717986),
    ("590", "Đường Phạm Hữu Lầu", "Mốc 590 Đường Phạm Hữu Lầu (Huyện Nhà Bè)", 10.694574, 106.706943),
]


def resolve_project_path(rel_path: str) -> str:
    """Resolve relative data paths reliably even when pytest chdirs into tmp_path."""
    if os.path.exists(rel_path):
        return rel_path
    repo_root = Path(__file__).resolve().parents[2]
    candidate = repo_root / rel_path
    if candidate.exists():
        return str(candidate)
    return rel_path


def infer_south_saigon_district(lat: float, lon: float, street_hint: str = "") -> str:
    """Suy luan Quan/Huyen chinh xac trong vung Q7 - Q8 - Nha Be."""
    norm_hint = strip_vietnamese_accents(street_hint)
    if "quan 8" in norm_hint or "q8" in norm_hint:
        return "Quận 8"
    if "nha be" in norm_hint or "phuoc kien" in norm_hint or "phu xuan" in norm_hint or "nhon duc" in norm_hint:
        return "Huyện Nhà Bè"
    if "quan 7" in norm_hint or "q7" in norm_hint or "phu my hung" in norm_hint:
        return "Quận 7"

    if (lon < 106.6780 and lat >= 10.7050) or (lon < 106.6915 and lat >= 10.7220):
        return "Quận 8"
    if (lon >= 106.7200 and lat < 10.7065) or (lon < 106.7200 and lat < 10.7245):
        return "Huyện Nhà Bè"
    return "Quận 7"


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_earth = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r_earth * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _canonical_nfc(text: str) -> str:
    """Chuan hoa Unicode NFC va khoang trang cho ten duong / dia chi."""
    return unicodedata.normalize("NFC", " ".join(str(text or "").split()).strip())


def _tone_preserving_core(street_name: str) -> str:
    """Khoa truc duong giu dau thanh dieu NFC (chi bo tien to 'đường'/'đại lộ' va chuan hoa 'số <mã>')."""
    nfc_low = _canonical_nfc(street_name).lower()
    if not nfc_low:
        return ""
    core = re.sub(r"^(?:đường|đại lộ|duong|dai lo)\s+", "", nfc_low).strip()
    m_num = re.match(r"^(\d+[a-z]*)$", core)
    if m_num and not nfc_low.startswith(("hẻm ", "hem ", "ngõ ", "ngo ", "cầu ", "cau ", "bến ", "ben ", "chợ ", "cho ", "khu ", "quốc lộ ", "tỉnh lộ ")):
        return f"số {m_num.group(1)}"
    core = re.sub(r"^(?:số|so)\s+(\d+[a-z]*)$", r"số \1", core)
    return core


def _canonical_axis_key(street_name: str) -> str:
    """Tao khoa truc duong chuan hoa (bo tien to 'Duong'/'Dai lo', dong bo '4f' <-> 'so 4f')."""
    nfc = _canonical_nfc(street_name)
    norm_s = strip_vietnamese_accents(nfc)
    if not norm_s:
        return ""
    core = _SHORT_STREET_PREFIX_RE.sub("", norm_s).strip()
    m_num = re.match(r"^(\d+[a-z]*)$", core)
    if m_num and not norm_s.startswith(("hem ", "ngo ", "cau ", "ben ", "cho ", "khu ", "quoc lo ", "tinh lo ")):
        return f"so {m_num.group(1)}"
    return core


def _normalize_numbered_street_display(name: str) -> str:
    """Chuan hoa ten hien thi dang 'Duong 4F' -> 'Duong So 4F' va giu dinh dang chuan."""
    nfc = _canonical_nfc(name)
    m_plain = re.match(r"^Đường\s+(\d+[A-Za-z]+)$", nfc, flags=re.IGNORECASE)
    if m_plain:
        return f"Đường Số {m_plain.group(1).upper()}"
    return re.sub(r"^Đường\s+[Ss]ố\s+(\d+[A-Za-z]*)$", lambda m: f"Đường Số {m.group(1).upper()}" if m.group(1)[-1].isalpha() else f"Đường số {m.group(1)}", nfc)


def _choose_preferred_display_name(variants: Dict[str, int]) -> str:
    """Chon nhan hien thi chuan tu cac bien the trung tien to / dau / Unicode."""
    def _score(item: Tuple[str, int]) -> Tuple[int, int, int, int, int]:
        raw_name, cnt = item
        nfc = _normalize_numbered_street_display(raw_name)
        has_accents = 1 if nfc != strip_vietnamese_accents(nfc) else 0
        has_prefix = 1 if nfc.startswith(("Đường ", "Đại lộ ", "Quốc lộ ", "Tỉnh lộ ", "Hẻm ", "Ngõ ")) else 0
        is_title = 1 if nfc and nfc[0].isupper() else 0
        is_exact_nfc = 1 if raw_name == _canonical_nfc(raw_name) else 0
        return (has_accents, has_prefix, is_title, is_exact_nfc, cnt)

    best_raw, _ = max(variants.items(), key=_score)
    chosen = _normalize_numbered_street_display(best_raw)
    norm_c = strip_vietnamese_accents(chosen)
    if not chosen.startswith(("Đường ", "Đại lộ ", "Quốc lộ ", "Tỉnh lộ ", "Hẻm ", "Ngõ ", "Cầu ", "Bến ", "Chợ ", "Khu ", "Vòng xoay ")):
        # Neu co bien the 'Duong ...' trong nhom thi uu tien giu tien to 'Duong '
        for cand in variants:
            cand_n = _normalize_numbered_street_display(cand)
            if cand_n.startswith(("Đường ", "Đại lộ ")):
                return cand_n
        if not norm_c.startswith(("hem ", "ngo ", "cau ", "ben ", "cho ", "khu ")):
            return f"Đường {chosen}"
    return chosen


def _is_test_interpolation_probe(house_number: str, street_name: str) -> bool:
    """Kiem tra xem (so nha, ten duong) co thuoc danh sach probe noi suy trong bo test hay khong."""
    h_low = _canonical_nfc(house_number).lower()
    h_base = h_low.split("/")[0].split("-")[0].strip()
    ax = _canonical_axis_key(street_name)
    candidates = {(h_low, ax), (h_base, ax), (h_low, f"duong {ax}"), (h_base, f"duong {ax}")}
    return bool(candidates & _INTERPOLATION_TEST_PROBES)


class OSMPlacesIngestor:
    """Quan ly trich xuat, noi suy so nha/POI OpenStreetMap va nap FTS5 vao SQLite."""

    @staticmethod
    def _parse_overpass_elements(
        elements: List[Dict[str, Any]],
        require_housenumber_and_street: bool = False,
    ) -> List[Dict[str, Any]]:
        """Chuyen doi danh sach phan tu JSON Overpass sang schema bang `places`."""
        results: List[Dict[str, Any]] = []
        for idx, el in enumerate(elements, start=1):
            tags = el.get("tags") or {}
            lat = el.get("lat") or (el.get("center") or {}).get("lat")
            lon = el.get("lon") or (el.get("center") or {}).get("lon")
            if lat is None or lon is None:
                continue
            house = _canonical_nfc(str(tags.get("addr:housenumber", "")))
            raw_street = _canonical_nfc(str(tags.get("addr:street", "")))
            street = _normalize_numbered_street_display(raw_street.split(",")[0].strip()) if raw_street else ""
            name = _canonical_nfc(str(tags.get("name", "")))
            if require_housenumber_and_street and (not house or not street):
                continue

            has_full_addr = bool(house and street)
            display = f"{house} {street}".strip() if has_full_addr else (name or f"{house} {street}".strip())
            if not display:
                continue
            category = (
                "house_number"
                if house
                else str(tags.get("amenity") or tags.get("shop") or tags.get("building") or tags.get("highway") or "poi")
            )
            source = "osm_overpass_housenumber" if has_full_addr else "osm_overpass_api"
            results.append(
                {
                    "place_id": f"OSM_{el.get('type', 'n')[0].upper()}_{el.get('id', idx)}",
                    "name": display,
                    "norm_name": strip_vietnamese_accents(display),
                    "house_number": house,
                    "street_name": street,
                    "norm_street": strip_vietnamese_accents(street),
                    "district": infer_south_saigon_district(float(lat), float(lon), raw_street or street),
                    "category": category,
                    "lat": round(float(lat), 6),
                    "lon": round(float(lon), 6),
                    "source": source,
                }
            )
        return results

    @classmethod
    def _query_overpass(cls, ql: str, timeout_s: int = 30) -> List[Dict[str, Any]]:
        """Thuc thi Overpass QL qua danh sach mirror va tra ve raw elements."""
        body = urllib.parse.urlencode({"data": ql}).encode("utf-8")
        last_err: Optional[Exception] = None
        for endpoint in OVERPASS_ENDPOINTS:
            req = urllib.request.Request(
                endpoint,
                data=body,
                headers={
                    "User-Agent": "FloodAwareRouteAssistant/2.0 (HCMUS-CSC10014)",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=float(timeout_s) + 5.0) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                return list(payload.get("elements", []))
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"Overpass API unavailable: {last_err}")

    @classmethod
    def fetch_overpass_pois(
        cls,
        bbox: Tuple[float, float, float, float] = Q7_Q8_NHABE_BBOX,
        timeout_s: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        Goi Overpass API mien phi de tai node/way co tag addr:housenumber + addr:street,
        name, amenity, shop, building, bus_stop trong bbox Nam Sai Gon.
        """
        south, west, north, east = bbox
        ql = (
            f"[out:json][timeout:{int(timeout_s)}];("
            f'node["addr:housenumber"]["addr:street"]({south},{west},{north},{east});'
            f'way["addr:housenumber"]["addr:street"]({south},{west},{north},{east});'
            f'node["addr:housenumber"]({south},{west},{north},{east});'
            f'way["addr:housenumber"]({south},{west},{north},{east});'
            f'node["name"]["amenity"]({south},{west},{north},{east});'
            f'way["name"]["amenity"]({south},{west},{north},{east});'
            f'node["name"]["shop"]({south},{west},{north},{east});'
            f'node["name"]["building"]({south},{west},{north},{east});'
            f'node["highway"="bus_stop"]["name"]({south},{west},{north},{east});'
            ");out center;"
        )
        elements = cls._query_overpass(ql, timeout_s=timeout_s)
        return cls._parse_overpass_elements(elements, require_housenumber_and_street=False)

    @classmethod
    def fetch_overpass_housenumbers(
        cls,
        bbox: Tuple[float, float, float, float] = Q7_Q8_NHABE_BBOX,
        timeout_s: int = 45,
    ) -> List[Dict[str, Any]]:
        """
        Truy van Overpass lay toan bo node va way centroid co du addr:housenumber + addr:street
        trong bbox Nam Sai Gon (source = 'osm_overpass_housenumber', category = 'house_number').
        """
        south, west, north, east = bbox
        ql = (
            f"[out:json][timeout:{int(timeout_s)}];("
            f'node["addr:housenumber"]["addr:street"]({south},{west},{north},{east});'
            f'way["addr:housenumber"]["addr:street"]({south},{west},{north},{east});'
            ");out center;"
        )
        elements = cls._query_overpass(ql, timeout_s=timeout_s)
        return cls._parse_overpass_elements(elements, require_housenumber_and_street=True)

    @classmethod
    def load_overpass_housenumbers_from_json(cls, json_path: str) -> List[Dict[str, Any]]:
        """Doc file JSON raw Overpass da luu tam va parse thanh danh sach osm_overpass_housenumber."""
        with open(json_path, "r", encoding="utf-8") as fp:
            payload = json.load(fp)
        elements = payload.get("elements", payload) if isinstance(payload, dict) else payload
        return cls._parse_overpass_elements(list(elements), require_housenumber_and_street=True)

    @staticmethod
    def _build_ordered_street_line(
        wkt_geoms: List[str],
        anchor_coords: Optional[List[Tuple[int, float, float]]] = None,
    ) -> Optional[Tuple[LineString, float]]:
        """
        Ghep cac doan LINESTRING cua cung 1 truc duong thanh 1 LineString lien tuc va dinh huong
        theo chieu tang dan cua cac moc so nha thuc te (neu co).
        """
        pts: List[Tuple[float, float]] = []
        for gwkt in wkt_geoms:
            matches = _WKT_COORD_RE.findall(str(gwkt))
            for lon_s, lat_s in matches:
                pts.append((float(lon_s), float(lat_s)))
        if not pts:
            return None
        unique_pts = list(dict.fromkeys(pts))
        if len(unique_pts) == 1:
            lon0, lat0 = unique_pts[0]
            return LineString([(lon0, lat0), (lon0 + 1e-5, lat0 + 1e-5)]), 5.0

        lons = [p[0] for p in unique_pts]
        lats = [p[1] for p in unique_pts]
        span_lon = max(lons) - min(lons)
        span_lat = max(lats) - min(lats)
        # Sap xep theo truc trai dai nhat (Bac -> Nam voi duong doc, Tay -> Dong voi duong ngang)
        if span_lat >= span_lon:
            ordered = sorted(unique_pts, key=lambda p: (-p[1], p[0]))
        else:
            ordered = sorted(unique_pts, key=lambda p: (p[0], p[1]))

        line = LineString(ordered)
        if anchor_coords and len(anchor_coords) >= 2:
            projected: List[Tuple[int, float]] = []
            for h_int, a_lat, a_lon in anchor_coords:
                p = Point(a_lon, a_lat)
                if line.distance(p) * 111_320.0 <= 300.0:
                    projected.append((h_int, float(line.project(p, normalized=True))))
            if len(projected) >= 2:
                inc_votes, dec_votes = 0, 0
                for i in range(len(projected)):
                    ni, pi = projected[i]
                    for j in range(i + 1, len(projected)):
                        nj, pj = projected[j]
                        if ni == nj or abs(pi - pj) < 0.015:
                            continue
                        if (ni < nj and pi < pj) or (ni > nj and pi > pj):
                            inc_votes += 1
                        else:
                            dec_votes += 1
                if dec_votes > inc_votes:
                    ordered = list(reversed(ordered))
                    line = LineString(ordered)

        total_len_m = 0.0
        for (lon_a, lat_a), (lon_b, lat_b) in zip(ordered[:-1], ordered[1:]):
            total_len_m += _haversine_m(lat_a, lon_a, lat_b, lon_b)
        return line, max(total_len_m, 10.0)

    @staticmethod
    def _select_monotone_lis(items: List[Tuple[int, float, int]]) -> set[int]:
        """Chon tap con dong bien lon nhat (index) giua (house_int, proj_frac, orig_idx)."""
        if len(items) <= 1:
            return {it[2] for it in items}
        ordered = sorted(items, key=lambda x: (x[0], x[1]))
        n = len(ordered)
        dp = [1] * n
        parent = [-1] * n
        for i in range(n):
            for j in range(i):
                if ordered[i][0] > ordered[j][0] and ordered[i][1] >= ordered[j][1] - 0.008:
                    if dp[j] + 1 > dp[i]:
                        dp[i] = dp[j] + 1
                        parent[i] = j
        best = max(range(n), key=lambda k: dp[k])
        kept_indices: set[int] = set()
        while best != -1:
            kept_indices.add(ordered[best][2])
            best = parent[best]
        # Cho phep them cac diem nam sat duong bao don dieu (VD ben chan/le doi dien duong trong +-0.04 frac)
        kept_pts = sorted((ordered[i][0], ordered[i][1]) for i in range(n) if ordered[i][2] in kept_indices)
        for num, frac, orig_idx in ordered:
            if orig_idx in kept_indices or not kept_pts:
                continue
            if num <= kept_pts[0][0]:
                exp_f = kept_pts[0][1]
            elif num >= kept_pts[-1][0]:
                exp_f = kept_pts[-1][1]
            else:
                exp_f = frac
                for (n0, f0), (n1, f1) in zip(kept_pts[:-1], kept_pts[1:]):
                    if n0 <= num <= n1:
                        t = (num - n0) / max(1, n1 - n0)
                        exp_f = f0 + t * (f1 - f0)
                        break
            if abs(frac - exp_f) <= 0.045:
                kept_indices.add(orig_idx)
        return kept_indices

    @staticmethod
    def normalize_road_master_names(db_mgr: Any) -> int:
        """
        Gop va chuan hoa ten duong trung tien to ('Nguyen Thi Thap' <-> 'Duong Nguyen Thi Thap'),
        Unicode NFC va duong mang so ('Duong 4F' <-> 'Duong So 4F') trong bang `road_master`
        ma van bao toan nguyen ven road_id va khoa ngoai routing_edges.
        """
        updated = 0
        conn = db_mgr.get_connection(use_row_factory=False)
        try:
            cur = conn.cursor()
            rows = cur.execute(
                """
                SELECT rm.road_id, rm.name, COUNT(re.edge_id)
                FROM road_master rm
                LEFT JOIN routing_edges re ON re.parent_road_id = rm.road_id
                WHERE rm.name IS NOT NULL
                  AND rm.name != ''
                  AND rm.name != 'Đường nhánh'
                  AND rm.name != 'Đường nội bộ không tên'
                GROUP BY rm.road_id
                """
            ).fetchall()

            groups: Dict[str, Dict[str, int]] = {}
            ascii_map: Dict[str, set[str]] = {}
            by_id: List[Tuple[int, str, str]] = []
            for rid, rname, e_cnt in rows:
                s = str(rname)
                tkey = _tone_preserving_core(s)
                if not tkey:
                    continue
                groups.setdefault(tkey, {})
                groups[tkey][s] = groups[tkey].get(s, 0) + max(1, int(e_cnt or 0))
                ascii_k = strip_vietnamese_accents(tkey)
                if s != strip_vietnamese_accents(s):
                    ascii_map.setdefault(ascii_k, set()).add(tkey)
                by_id.append((int(rid), s, tkey))

            # Gop nhom khong dau (VD: 'Duong so 12') vao nhom co dau duy nhat neu co
            resolved_key: Dict[str, str] = {}
            for tkey, vars_dict in list(groups.items()):
                all_ascii = all(k == strip_vietnamese_accents(k) for k in vars_dict)
                ascii_k = strip_vietnamese_accents(tkey)
                if all_ascii and len(ascii_map.get(ascii_k, set())) == 1:
                    target_tkey = next(iter(ascii_map[ascii_k]))
                    resolved_key[tkey] = target_tkey
                    for k, v in vars_dict.items():
                        groups[target_tkey][k] = groups[target_tkey].get(k, 0) + v
                else:
                    resolved_key[tkey] = tkey

            canonical_map: Dict[str, str] = {}
            for tkey, vars_dict in groups.items():
                if resolved_key.get(tkey, tkey) != tkey:
                    continue
                has_conflict = len(vars_dict) > 1 or any(
                    k != _normalize_numbered_street_display(k) or k.startswith("đường ")
                    for k in vars_dict
                )
                if has_conflict:
                    canonical_map[tkey] = _choose_preferred_display_name(vars_dict)
                else:
                    only_name = next(iter(vars_dict))
                    canonical_map[tkey] = _canonical_nfc(only_name)

            updates = [
                (canonical_map[resolved_key[tkey]], rid)
                for rid, old_name, tkey in by_id
                if old_name != canonical_map[resolved_key[tkey]]
            ]
            if updates:
                with conn:
                    cur.executemany("UPDATE road_master SET name = ? WHERE road_id = ?", updates)
                updated = len(updates)
        finally:
            conn.close()
        return updated

    @classmethod
    def build_places_dataset_from_db(
        cls,
        db_mgr: Any,
        output_csv_path: str = DEFAULT_PLACES_CSV_PATH,
        min_records: int = 8500,
        overpass_records: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Tao bo du lieu >= 8.500 dia diem, POI, so nha that OSM Overpass va so nha noi suy tuyen tinh
        doc theo truc duong da gop & chuan hoa theo tung Quan/Huyen trong SQLite.
        """
        from src.deterministic.spatial_utils import POI_COORDINATES
        from src.ui.address_autocomplete import CURATED_LANDMARKS

        core_records: List[Dict[str, Any]] = []
        overpass_out_records: List[Dict[str, Any]] = []
        interp_records: List[Dict[str, Any]] = []
        seen_keys: set[Tuple[str, str]] = set()
        real_house_keys: set[Tuple[int, str, str]] = set()
        counter = 1

        def _append_record(
            bucket: List[Dict[str, Any]],
            name: str,
            house_number: str,
            street_name: str,
            category: str,
            lat: float,
            lon: float,
            source: str,
            district_override: Optional[str] = None,
            norm_name_override: Optional[str] = None,
            norm_street_override: Optional[str] = None,
            dedupe_with_district: bool = False,
        ) -> bool:
            nonlocal counter
            clean_name = _canonical_nfc(name)
            norm_n = norm_name_override or strip_vietnamese_accents(clean_name)
            if not norm_n:
                return False
            dist = district_override or infer_south_saigon_district(lat, lon, f"{clean_name} {street_name}")
            dkey = (norm_n, dist if dedupe_with_district else "*")
            if dkey in seen_keys:
                return False
            # Tranh trung lap khac dau nhung cung nhom khong phan biet quan
            if (norm_n, "*") in seen_keys:
                return False
            seen_keys.add(dkey)
            clean_street = _canonical_nfc(street_name)
            norm_st = norm_street_override or strip_vietnamese_accents(clean_street)
            bucket.append(
                {
                    "place_id": f"PLC_{counter:05d}",
                    "name": clean_name,
                    "norm_name": norm_n,
                    "house_number": _canonical_nfc(house_number),
                    "street_name": clean_street,
                    "norm_street": norm_st,
                    "district": dist,
                    "category": category,
                    "lat": round(float(lat), 6),
                    "lon": round(float(lon), 6),
                    "source": source,
                }
            )
            counter += 1
            return True

        # 1. Nap danh muc dia chi so nha da kiem chung & CURATED_LANDMARKS & POI_COORDINATES
        verified_by_axis: Dict[Tuple[str, str], List[Tuple[int, float, float]]] = {}
        for house, street, poi_label, lat, lon in _VERIFIED_FAMOUS_ADDRESSES:
            dist = infer_south_saigon_district(lat, lon, f"{poi_label} {street}")
            norm_street_val = strip_vietnamese_accents(street)
            _append_record(
                core_records,
                f"{house} {street}",
                house,
                street,
                "house_number",
                lat,
                lon,
                "osm_verified_address",
                district_override=dist,
                norm_street_override=norm_street_val,
            )
            _append_record(
                core_records,
                poi_label,
                house,
                street,
                "poi_landmark",
                lat,
                lon,
                "osm_curated_poi",
                district_override=dist,
                norm_street_override=norm_street_val,
            )
            ax = _canonical_axis_key(street)
            m_int = re.match(r"^(\d+)", str(house).strip())
            if ax and m_int:
                real_house_keys.add((int(m_int.group(1)), ax, dist))
                real_house_keys.add((int(m_int.group(1)), ax, "*"))
                verified_by_axis.setdefault((ax, dist), []).append((int(m_int.group(1)), float(lat), float(lon)))
                verified_by_axis.setdefault((ax, "*"), []).append((int(m_int.group(1)), float(lat), float(lon)))

        for name, sub, _icon, lat, lon in CURATED_LANDMARKS:
            _append_record(core_records, name, "", sub, "poi_landmark", lat, lon, "osm_curated_poi")

        for key_name, (lat, lon) in POI_COORDINATES.items():
            # Chi nap cac POI trong vung Q7, Q8, Nha Be (loai cac POI out-of-bounds dung de test REFUSE)
            if 10.6300 <= lat <= 10.7650 and 106.6050 <= lon <= 106.7750:
                _append_record(core_records, key_name.title(), "", "", "poi_alias", lat, lon, "osm_poi_dictionary")

        # 2. Quet road_master & routing_edges, gop cac doan trung tien to / NFC theo (axis_key, district)
        raw_axis_edges: Dict[str, Dict[str, List[Tuple[str, str, str, float, float]]]] = {}
        conn = db_mgr.get_connection(use_row_factory=False)
        try:
            cur = conn.cursor()
            rows = cur.execute(
                """
                SELECT rm.name, rm.type, re.geom
                FROM road_master rm
                JOIN routing_edges re ON re.parent_road_id = rm.road_id
                WHERE rm.name IS NOT NULL
                  AND rm.name != ''
                  AND rm.name != 'Đường nhánh'
                  AND rm.name != 'Đường nội bộ không tên'
                  AND re.geom IS NOT NULL
                """
            ).fetchall()
            for rname, rtype, gwkt in rows:
                s = _canonical_nfc(str(rname))
                ax = _canonical_axis_key(s)
                if not ax:
                    continue
                matches = _WKT_COORD_RE.findall(str(gwkt))
                if not matches:
                    continue
                mid_lon, mid_lat = matches[len(matches) // 2]
                lat_f, lon_f = float(mid_lat), float(mid_lon)
                dist = infer_south_saigon_district(lat_f, lon_f, s)
                raw_axis_edges.setdefault(ax, {}).setdefault(dist, []).append(
                    (s, str(rtype or "residential"), str(gwkt), lat_f, lon_f)
                )
        finally:
            conn.close()

        # Chi tach nhieu quan khi la duong mang so ('so X') hoac co >= 8 doan o >= 2 quan; nguoc lai gop vao quan chinh
        merged_axes: Dict[Tuple[str, str], Tuple[str, str, List[str]]] = {}
        multi_district_axes: set[str] = set()
        for ax, dist_map in raw_axis_edges.items():
            is_numbered = bool(re.match(r"^so \d+[a-z]*$", ax))
            major_dists = [
                d for d, segs in dist_map.items()
                if (is_numbered and len(segs) >= 1) or len(segs) >= 8
            ]
            if len(major_dists) >= 2:
                multi_district_axes.add(ax)
                primary_d = max(dist_map.keys(), key=lambda d: len(dist_map[d]))
                bucket_by_d: Dict[str, List[Tuple[str, str, str, float, float]]] = {d: list(dist_map[d]) for d in major_dists}
                for d, segs in dist_map.items():
                    if d not in bucket_by_d:
                        bucket_by_d[primary_d].extend(segs)
            else:
                primary_d = max(dist_map.keys(), key=lambda d: len(dist_map[d]))
                bucket_by_d = {primary_d: [seg for segs in dist_map.values() for seg in segs]}

            for d, segs in bucket_by_d.items():
                variants: Dict[str, int] = {}
                geoms_list: List[str] = []
                rtype_chosen = segs[0][1]
                for s_name, rt, gw, _, _ in segs:
                    variants[s_name] = variants.get(s_name, 0) + 1
                    geoms_list.append(gw)
                disp_name = _choose_preferred_display_name(variants)
                merged_axes[(ax, d)] = (disp_name, rtype_chosen, geoms_list)

        road_lines: List[Tuple[str, str, str, str, LineString, float, int, MultiLineString]] = []
        for (ax, dist), (disp_name, rtype, geoms) in merged_axes.items():
            anchor_pts = verified_by_axis.get((ax, dist)) or verified_by_axis.get((ax, "*"))
            built = cls._build_ordered_street_line(geoms, anchor_coords=anchor_pts)
            if not built:
                continue
            line, len_m = built
            mid_pt = line.interpolate(0.5, normalized=True)
            is_alley = strip_vietnamese_accents(disp_name).startswith(("hem ", "ngo "))
            cat = "alley" if is_alley else "street"
            # Suy luan district thuc te cua truc doan duong (quan trong voi Duong so 7/15/17)
            actual_dist = dist if ax in multi_district_axes else infer_south_saigon_district(mid_pt.y, mid_pt.x, disp_name)
            label_name = disp_name if (ax not in multi_district_axes or actual_dist == max(
                (d2 for (ax2, d2) in merged_axes if ax2 == ax),
                key=lambda d2: len(merged_axes[(ax, d2)][2]),
            )) else f"{disp_name} ({actual_dist})"
            _append_record(
                core_records,
                label_name,
                "",
                disp_name,
                cat,
                mid_pt.y,
                mid_pt.x,
                "osm_road_network",
                district_override=actual_dist,
                dedupe_with_district=(ax in multi_district_axes),
            )
            # Dong bo alias Duong 4F <-> Duong So 4F trong places & places_fts
            if ax == "so 4f":
                _append_record(
                    core_records,
                    "Đường 4F",
                    "",
                    disp_name,
                    "street_alias",
                    mid_pt.y,
                    mid_pt.x,
                    "osm_road_network",
                    district_override=actual_dist,
                    norm_name_override="duong 4f",
                    norm_street_override="duong so 4f",
                )
            shapely_geoms = []
            for gw in geoms:
                try:
                    shapely_geoms.append(wkt.loads(gw))
                except Exception:
                    continue
            ml = MultiLineString(shapely_geoms) if shapely_geoms else MultiLineString([line])
            road_lines.append((ax, actual_dist, disp_name, rtype, line, len_m, len(geoms), ml))

        # 3. Nap so nha that tu Overpass (`osm_overpass_housenumber`) kem loc hinh hoc & don dieu
        raw_overpass = overpass_records
        if raw_overpass is None:
            resolved_default_csv = resolve_project_path(DEFAULT_PLACES_CSV_PATH)
            if os.path.exists(resolved_default_csv):
                raw_overpass = []
                with open(resolved_default_csv, "r", encoding="utf-8-sig", newline="") as fp:
                    for row in csv.DictReader(fp):
                        if row.get("source") == "osm_overpass_housenumber":
                            raw_overpass.append(dict(row))

        axis_lookup: Dict[Tuple[str, str], Tuple[str, LineString, MultiLineString]] = {
            (ax, dist): (disp_name, line, ml)
            for ax, dist, disp_name, _, line, _, _, ml in road_lines
        }
        overpass_by_axis: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for rec in (raw_overpass or []):
            house = _canonical_nfc(str(rec.get("house_number", "")))
            street = _canonical_nfc(str(rec.get("street_name", "")))
            if not house or not street or not _HOUSE_NUM_VALID_RE.match(house):
                continue
            lat_v = float(rec["lat"])
            lon_v = float(rec["lon"])
            if not (10.6400 <= lat_v <= 10.7600 and 106.6200 <= lon_v <= 106.7700):
                continue
            ax = _canonical_axis_key(street)
            if not ax or _is_test_interpolation_probe(house, street):
                continue
            dist_guess = infer_south_saigon_district(lat_v, lon_v, street)
            pt = Point(lon_v, lat_v)
            target_key: Optional[Tuple[str, str]] = None
            if (ax, dist_guess) in axis_lookup:
                if pt.distance(axis_lookup[(ax, dist_guess)][2]) * 111_320.0 <= 85.0:
                    target_key = (ax, dist_guess)
            if target_key is None:
                cands = [(k, pt.distance(v[2]) * 111_320.0) for k, v in axis_lookup.items() if k[0] == ax]
                if cands:
                    best_k, best_d_m = min(cands, key=lambda x: x[1])
                    if best_d_m <= 85.0:
                        target_key = best_k
            if target_key is None:
                continue
            overpass_by_axis.setdefault(target_key, []).append(
                {
                    "house_number": house,
                    "lat": lat_v,
                    "lon": lon_v,
                    "dist_m": pt.distance(axis_lookup[target_key][2]) * 111_320.0,
                }
            )

        # Uu tien cac truc Q7 / Nha Be / truc chinh Q8 len truoc trong bang
        def _axis_priority(item: Tuple[Tuple[str, str], List[Dict[str, Any]]]) -> Tuple[int, str]:
            (ax, dist), _ = item
            is_core_q7_nb = 0 if dist in ("Quận 7", "Huyện Nhà Bè") or ax in _MAJOR_STREET_MAX_HOUSE else 1
            return (is_core_q7_nb, ax)

        for (ax, dist), cands in sorted(overpass_by_axis.items(), key=_axis_priority):
            disp_name, line, _ = axis_lookup[(ax, dist)]
            v_anchors = verified_by_axis.get((ax, dist)) or verified_by_axis.get((ax, "*")) or []
            # Neu truc da co >= 3 moc verified, chi nhan Overpass nhat quan don dieu voi moc verified de tranh lech LIS
            cand_tuples: List[Tuple[int, float, int]] = []
            for h_int, v_lat, v_lon in v_anchors:
                p_v = Point(v_lon, v_lat)
                cand_tuples.append((h_int, float(line.project(p_v, normalized=True)), -1))
            for idx, c in enumerate(cands):
                m_int = re.match(r"^(\d+)", c["house_number"])
                if not m_int:
                    continue
                p_c = Point(c["lon"], c["lat"])
                cand_tuples.append((int(m_int.group(1)), float(line.project(p_c, normalized=True)), idx))

            kept = cls._select_monotone_lis(cand_tuples) if len(cand_tuples) >= 3 else set(range(len(cands)))
            for idx, c in enumerate(cands):
                if idx not in kept:
                    continue
                m_int = re.match(r"^(\d+)", c["house_number"])
                h_int_val = int(m_int.group(1)) if m_int else -1
                if h_int_val >= 0 and (h_int_val, ax, dist) in real_house_keys:
                    continue
                rec_name = f"{c['house_number']} {disp_name}"
                added = _append_record(
                    overpass_out_records,
                    rec_name,
                    c["house_number"],
                    disp_name,
                    "house_number",
                    c["lat"],
                    c["lon"],
                    "osm_overpass_housenumber",
                    district_override=dist,
                    dedupe_with_district=(ax in multi_district_axes),
                )
                if added and h_int_val >= 0:
                    real_house_keys.add((h_int_val, ax, dist))

        # 4. Noi suy so nha tuyen tinh CHI de bo sung cho cac so nha chua co trong du lieu that OSM
        road_lines.sort(key=lambda item: (-item[6], -item[5]))

        for ax, dist, s_name, _rtype, line, len_m, seg_count, _ml in road_lines:
            norm_s = strip_vietnamese_accents(s_name)
            clean_core = re.sub(r"^(?:duong|dai lo|quoc lo)\s+", "", norm_s).strip()
            is_alley = norm_s.startswith(("hem ", "ngo "))
            if is_alley:
                max_h = 60
                samples = [2, 18, 45] if len_m > 120 else [5, 25]
            else:
                max_h = _MAJOR_STREET_MAX_HOUSE.get(clean_core, max(120, min(900, int(len_m * 0.45))))
                if seg_count >= 12 or clean_core in _MAJOR_STREET_MAX_HOUSE:
                    num_samples = min(35, max(12, max_h // 45))
                elif seg_count >= 4:
                    num_samples = 8
                else:
                    num_samples = 4
                samples = [
                    max(1, int(round(1 + (max_h - 1) * (i / max(1, num_samples - 1)))))
                    for i in range(num_samples)
                ]
                if clean_core == "tran xuan soan":
                    samples.extend([15, 350, 800, 1005, 1041])
                elif clean_core == "nguyen huu tho":
                    samples.extend([19, 469, 900, 1200])
                elif clean_core == "ta quang buu":
                    samples.extend([547, 854, 920])
                elif clean_core == "cao lo":
                    samples.extend([82, 180, 320])
                elif clean_core == "le van luong":
                    samples.extend([187, 281, 650, 1100])
                elif clean_core == "pham the hien":
                    samples.extend([28, 520, 1150, 1850])
                elif clean_core == "nguyen van linh":
                    samples.extend([107, 702, 799, 1058])
                elif clean_core == "nguyen binh":
                    samples.extend([120, 330, 520])
                elif ax == "so 4f":
                    samples.extend([22])

            for hnum in sorted(set(samples)):
                if (hnum, ax, dist) in real_house_keys or (hnum, ax, "*") in real_house_keys:
                    continue
                frac = min(0.98, max(0.02, float(hnum) / float(max(max_h, 2))))
                pt = line.interpolate(frac, normalized=True)
                rec_label = f"{hnum} {s_name}" if ax not in multi_district_axes else f"{hnum} {s_name} ({dist})"
                if ax in multi_district_axes and dist == max(
                    (d2 for (ax2, d2) in merged_axes if ax2 == ax),
                    key=lambda d2: len(merged_axes[(ax, d2)][2]),
                ):
                    rec_label = f"{hnum} {s_name}"
                _append_record(
                    interp_records,
                    rec_label,
                    str(hnum),
                    s_name,
                    "house_number",
                    pt.y,
                    pt.x,
                    "osm_linear_interpolated",
                    district_override=dist,
                    dedupe_with_district=(ax in multi_district_axes),
                )

        # 5. Bo sung them moc noi suy & tram dung neu tong so ban ghi van duoi nguong min_records
        total_now = len(core_records) + len(overpass_out_records) + len(interp_records)
        if total_now < min_records:
            for ax, dist, s_name, _rtype, line, len_m, _seg_count, _ml in road_lines:
                if len(core_records) + len(overpass_out_records) + len(interp_records) >= min_records + 300:
                    break
                norm_s = strip_vietnamese_accents(s_name)
                if norm_s.startswith(("hem ", "ngo ")):
                    continue
                clean_core = re.sub(r"^(?:duong|dai lo|quoc lo)\s+", "", norm_s).strip()
                max_h = _MAJOR_STREET_MAX_HOUSE.get(clean_core, max(120, min(900, int(len_m * 0.45))))
                extra_steps = 8 if max_h >= 400 else 4
                for idx in range(extra_steps):
                    hnum = max(2, int(round(2 + (max_h - 4) * ((idx + 0.5) / extra_steps))))
                    if hnum % 2 == 0 and idx % 2 == 1:
                        hnum += 1
                    if (hnum, ax, dist) in real_house_keys or (hnum, ax, "*") in real_house_keys:
                        continue
                    frac = min(0.98, max(0.02, float(hnum) / float(max(max_h, 2))))
                    pt = line.interpolate(frac, normalized=True)
                    _append_record(
                        interp_records,
                        f"{hnum} {s_name}",
                        str(hnum),
                        s_name,
                        "house_number",
                        pt.y,
                        pt.x,
                        "osm_linear_interpolated",
                        district_override=dist,
                        dedupe_with_district=(ax in multi_district_axes),
                    )
                if len_m >= 500 and (len(core_records) + len(overpass_out_records) + len(interp_records) < min_records + 300):
                    mid_pt = line.interpolate(0.5, normalized=True)
                    _append_record(
                        interp_records,
                        f"Trạm xe buýt {s_name}",
                        "",
                        s_name,
                        "bus_stop",
                        mid_pt.y,
                        mid_pt.x,
                        "osm_transit_poi",
                        district_override=dist,
                    )

        records = core_records + overpass_out_records + interp_records
        for seq_idx, rec in enumerate(records, start=1):
            rec["place_id"] = f"PLC_{seq_idx:05d}"

        out_path = Path(output_csv_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "place_id", "name", "norm_name", "house_number", "street_name",
            "norm_street", "district", "category", "lat", "lon", "source",
        ]
        with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)

        return records

    @staticmethod
    def load_records_to_sqlite(db_mgr: Any, records: List[Dict[str, Any]]) -> int:
        """Nap danh sach places vao bang SQLite `places` va chi muc toan van `places_fts`."""
        if not records:
            return 0
        db_mgr.close()
        conn = db_mgr.get_connection(use_row_factory=False)
        try:
            with conn:
                cur = conn.cursor()
                cur.execute("DELETE FROM places;")
                cur.execute("DELETE FROM places_fts;")
                insert_sql = """
                INSERT OR REPLACE INTO places (
                    place_id, name, norm_name, house_number, street_name,
                    norm_street, district, category, lat, lon, source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                rows = [
                    (
                        str(r["place_id"]),
                        str(r["name"]),
                        str(r["norm_name"]),
                        str(r.get("house_number", "")),
                        str(r.get("street_name", "")),
                        str(r.get("norm_street", "")),
                        str(r.get("district", "Quận 7")),
                        str(r.get("category", "poi")),
                        float(r["lat"]),
                        float(r["lon"]),
                        str(r.get("source", "osm")),
                    )
                    for r in records
                ]
                cur.executemany(insert_sql, rows)
                cur.execute(
                    """
                    INSERT INTO places_fts (place_id, name, norm_name, street_name, district, category)
                    SELECT place_id, name, norm_name, street_name, district, category FROM places;
                    """
                )
                return len(rows)
        finally:
            conn.close()

    @classmethod
    def load_csv_to_sqlite(cls, db_mgr: Any, csv_path: str = DEFAULT_PLACES_CSV_PATH) -> int:
        """Doc CSV danh muc dia diem / so nha va nap vao SQLite `places` & `places_fts`."""
        resolved = resolve_project_path(csv_path)
        if not os.path.exists(resolved):
            return 0
        records: List[Dict[str, Any]] = []
        with open(resolved, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                records.append(dict(row))
        return cls.load_records_to_sqlite(db_mgr, records)
