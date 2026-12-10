"""
src/deterministic/boundary.py
Xác thực ranh giới hành chính thực tế (Polygon) của khu vực hỗ trợ:
Quận 7, Quận 8 và Huyện Nhà Bè (cộng vùng chuyển tiếp trục Đại lộ Nguyễn Văn Linh /
các cầu cửa ngõ kết nối trực tiếp vào Q7/Q8).

Dùng Shapely `prepared.prep` trên GeoJSON ngoại tuyến (`data/raw/south_saigon_boundary.geojson`)
để thay thế việc kiểm tra theo hình chữ nhật thô, loại bỏ triệt để các tuyến ở Quận 1, 4, 5, 6, 10, 11.
"""

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Dict, Optional, Tuple
import unicodedata

from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union
from shapely.prepared import prep

BOUNDARY_GEOJSON_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "raw" / "south_saigon_boundary.geojson"
)

# Vùng đệm ~245 m ôm các nút/cầu giáp kênh mà không trùm sâu sang Q1/Q4/Q5/Q6/Q10/Q11.
SUPPORTED_BOUNDARY_BUFFER_DEG = 0.0022

# Dải trục Đại lộ Nguyễn Văn Linh - Phạm Hùng (Bình Hưng) kẹp giữa Q8 và Q7/Nhà Bè (< 10.735°N).
_SOUTH_SAIGON_TRANSIT_CORRIDOR = Polygon([
    (106.6360, 10.7080),
    (106.6920, 10.7200),
    (106.6920, 10.7340),
    (106.6650, 10.7340),
    (106.6360, 10.7150),
])

# Hai đầu cầu cửa ngõ phía Bắc Quận 7 được kiểm thử sẵn (Cầu Kênh Tẻ & Cầu Tân Thuận).
_GATEWAY_BRIDGE_HUBS: Tuple[Tuple[float, float, float], ...] = (
    (10.755375, 106.701789, 0.0018),  # Chân cầu Kênh Tẻ (Lê Văn Linh)
    (10.756200, 106.711500, 0.0018),  # Cầu Tân Thuận (nối Q7 - Q4)
)

_FALLBACK_BBOX = (10.5750, 10.7790, 106.5940, 106.7860)

_SUPPORTED_DISTRICT_RE = re.compile(
    r"(?:\bquan\s*[78]\b|\bq\.?\s*[78]\b|\b(?:huyen\s+)?nha\s+be\b)"
)

_OUTSIDE_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:quan|q\.)\s*1\b|\bq1\b"), "Quận 1"),
    (re.compile(r"\b(?:quan|q\.)\s*2\b|\bq2\b"), "Quận 2"),
    (re.compile(r"\b(?:quan|q\.)\s*3\b|\bq3\b"), "Quận 3"),
    (re.compile(r"\b(?:quan|q\.)\s*4\b|\bq4\b"), "Quận 4"),
    (re.compile(r"\b(?:quan|q\.)\s*5\b|\bq5\b"), "Quận 5"),
    (re.compile(r"\b(?:quan|q\.)\s*6\b|\bq6\b"), "Quận 6"),
    (re.compile(r"\b(?:quan|q\.)\s*9\b|\bq9\b"), "Quận 9"),
    (re.compile(r"\b(?:quan|q\.)\s*10\b|\bq10\b"), "Quận 10"),
    (re.compile(r"\b(?:quan|q\.)\s*11\b|\bq11\b"), "Quận 11"),
    (re.compile(r"\b(?:quan|q\.)\s*12\b|\bq12\b"), "Quận 12"),
    (re.compile(r"\b(?:quan|q\.?)\s*tan\s+phu\b"), "Quận Tân Phú"),
    (re.compile(r"\b(?:quan\s+)?binh\s+thanh\b"), "Quận Bình Thạnh"),
    (re.compile(r"\b(?:quan\s+)?tan\s+binh\b"), "Quận Tân Bình"),
    (re.compile(r"\b(?:quan\s+)?go\s+vap\b"), "Quận Gò Vấp"),
    (re.compile(r"\b(?:quan\s+)?phu\s+nhuan\b"), "Quận Phú Nhuận"),
    (re.compile(r"\b(?:(?:thanh\s+pho|tp\.?|quan)\s+)?thu\s+duc\b"), "TP. Thủ Đức"),
    (re.compile(r"\b(?:quan\s+)?binh\s+tan\b"), "Quận Bình Tân"),
    (re.compile(r"\b(?:huyen\s+)?binh\s+chanh\b"), "Huyện Bình Chánh"),
    (re.compile(r"\b(?:huyen\s+)?hoc\s+mon\b"), "Huyện Hóc Môn"),
    (re.compile(r"\b(?:huyen\s+)?cu\s+chi\b"), "Huyện Củ Chi"),
    (re.compile(r"\b(?:huyen\s+)?can\s+gio\b"), "Huyện Cần Giờ"),
    (re.compile(r"\b(?:ha\s+noi|da\s+nang|can\s+tho|bien\s+hoa|binh\s+duong|vung\s+tau|dong\s+nai)\b"), "Ngoài TP.HCM"),
)


def _norm_plain(text: str) -> str:
    s = (text or "").replace("đ", "d").replace("Đ", "D").strip().lower()
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s)


@lru_cache(maxsize=1)
def _load_boundary_state() -> Tuple[object, Tuple[float, float, float, float], Dict[str, object]]:
    """Nạp đa giác hành chính Q7 + Q8 + Nhà Bè và tạo chỉ mục prepared Shapely."""
    if not BOUNDARY_GEOJSON_PATH.exists():
        return None, _FALLBACK_BBOX, {}

    try:
        with BOUNDARY_GEOJSON_PATH.open("r", encoding="utf-8") as fp:
            payload = json.load(fp)
        district_geoms: Dict[str, object] = {}
        raw_parts = []
        for feat in payload.get("features", []):
            props = feat.get("properties") or {}
            geom = shape(feat["geometry"])
            name = str(props.get("name") or "")
            if name:
                district_geoms[name] = geom
            raw_parts.append(geom)
        if not raw_parts:
            return None, _FALLBACK_BBOX, {}

        bridge_parts = [Point(lon, lat).buffer(rad) for lat, lon, rad in _GATEWAY_BRIDGE_HUBS]
        service_geom = unary_union(
            [unary_union(raw_parts).buffer(SUPPORTED_BOUNDARY_BUFFER_DEG), _SOUTH_SAIGON_TRANSIT_CORRIDOR, *bridge_parts]
        )
        min_lon, min_lat, max_lon, max_lat = service_geom.bounds
        return prep(service_geom), (min_lat, max_lat, min_lon, max_lon), district_geoms
    except Exception:
        return None, _FALLBACK_BBOX, {}


def is_within_south_saigon(lat: float, lon: float) -> bool:
    """Kiểm tra tọa độ (lat, lon) có nằm trong địa giới hỗ trợ (Quận 7, Quận 8, Huyện Nhà Bè)."""
    prep_geom, (min_lat, max_lat, min_lon, max_lon), _ = _load_boundary_state()
    if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
        return False
    if prep_geom is None:
        return True
    pt = Point(float(lon), float(lat))
    return bool(prep_geom.covers(pt))


def detect_explicit_outside_district(text: Optional[str]) -> Optional[str]:
    """
    Trả về tên quận/huyện/tỉnh ngoài phạm vi hỗ trợ nếu người dùng nêu rõ địa danh hành chính khác
    (tránh bắt nhầm số nhà như 650/15Q hay Phường Tân Phú ở Quận 7).
    """
    if not text or not text.strip():
        return None
    norm = _norm_plain(text)
    if _SUPPORTED_DISTRICT_RE.search(norm):
        return None
    for pattern, label in _OUTSIDE_PATTERNS:
        if pattern.search(norm):
            return label
    return None
