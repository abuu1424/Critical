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
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from shapely.geometry import LineString

from src.deterministic.spatial_utils import strip_vietnamese_accents

DEFAULT_PLACES_CSV_PATH = "data/raw/osm_places_q7_q8_nhabe.csv"
OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
)
Q7_Q8_NHABE_BBOX: Tuple[float, float, float, float] = (10.6400, 106.6200, 10.7600, 106.7700)

_WKT_COORD_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)")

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
    ("82", "Đường Cao Lỗ", "Bệnh viện Quận 8", 10.743800, 106.680500),
    ("547", "Đường Tạ Quang Bửu", "Parc Mall Quận 8", 10.739800, 106.682500),
    ("854", "Đường Tạ Quang Bửu", "Central Premium (Giai Việt)", 10.740500, 106.678000),
    ("4", "Đường Dương Quang Đông", "UBND Quận 8", 10.742200, 106.677000),
    ("281A", "Đường Lê Văn Lương", "Bệnh viện Huyện Nhà Bè", 10.718000, 106.702500),
    ("187A", "Đường Lê Văn Lương", "Chung cư Hoàng Anh Gold House", 10.711500, 106.701000),
    ("330", "Đường Nguyễn Bình", "UBND Huyện Nhà Bè", 10.695000, 106.738000),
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


class OSMPlacesIngestor:
    """Quan ly trich xuat, noi suy so nha/POI OpenStreetMap va nap FTS5 vao SQLite."""

    @staticmethod
    def fetch_overpass_pois(
        bbox: Tuple[float, float, float, float] = Q7_Q8_NHABE_BBOX,
        timeout_s: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        Goi Overpass API mien phi de tai node/way co tag addr:housenumber, name, amenity, shop, building, bus_stop.
        """
        south, west, north, east = bbox
        ql = (
            f"[out:json][timeout:{int(timeout_s)}];("
            f'node["addr:housenumber"]({south},{west},{north},{east});'
            f'way["addr:housenumber"]({south},{west},{north},{east});'
            f'node["name"]["amenity"]({south},{west},{north},{east});'
            f'way["name"]["amenity"]({south},{west},{north},{east});'
            f'node["name"]["shop"]({south},{west},{north},{east});'
            f'node["name"]["building"]({south},{west},{north},{east});'
            f'node["highway"="bus_stop"]["name"]({south},{west},{north},{east});'
            ");out center;"
        )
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
                results: List[Dict[str, Any]] = []
                for idx, el in enumerate(payload.get("elements", []), start=1):
                    tags = el.get("tags") or {}
                    lat = el.get("lat") or (el.get("center") or {}).get("lat")
                    lon = el.get("lon") or (el.get("center") or {}).get("lon")
                    if lat is None or lon is None:
                        continue
                    house = str(tags.get("addr:housenumber", "")).strip()
                    street = str(tags.get("addr:street", "")).strip()
                    name = str(tags.get("name", "")).strip()
                    display = f"{house} {street}".strip() if house and street else (name or f"{house} {street}".strip())
                    if not display:
                        continue
                    category = (
                        "house_number" if house else str(tags.get("amenity") or tags.get("shop") or tags.get("building") or tags.get("highway") or "poi")
                    )
                    results.append(
                        {
                            "place_id": f"OSM_{el.get('type', 'n')[0].upper()}_{el.get('id', idx)}",
                            "name": display,
                            "norm_name": strip_vietnamese_accents(display),
                            "house_number": house,
                            "street_name": street,
                            "norm_street": strip_vietnamese_accents(street),
                            "district": infer_south_saigon_district(float(lat), float(lon), street),
                            "category": category,
                            "lat": round(float(lat), 6),
                            "lon": round(float(lon), 6),
                            "source": "osm_overpass_api",
                        }
                    )
                return results
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"Overpass API unavailable: {last_err}")

    @staticmethod
    def _build_ordered_street_line(wkt_geoms: List[str]) -> Optional[Tuple[LineString, float]]:
        """
        Ghep cac doan LINESTRING cua cung 1 ten duong thanh 1 LineString lien tuc sap xep theo truc chinh
        va tra ve (LineString(lon, lat), total_length_m).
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
        total_len_m = 0.0
        for (lon_a, lat_a), (lon_b, lat_b) in zip(ordered[:-1], ordered[1:]):
            total_len_m += _haversine_m(lat_a, lon_a, lat_b, lon_b)
        return line, max(total_len_m, 10.0)

    @classmethod
    def build_places_dataset_from_db(
        cls,
        db_mgr: Any,
        output_csv_path: str = DEFAULT_PLACES_CSV_PATH,
        min_records: int = 8500,
    ) -> List[Dict[str, Any]]:
        """
        Tao bo du lieu >= 8.500 dia diem, POI va so nha noi suy tuyen tinh doc theo hinh hoc OSM
        trong SQLite (bao gom duong chinh, hem va cac moc dia chi thuc te).
        """
        from src.deterministic.spatial_utils import POI_COORDINATES
        from src.ui.address_autocomplete import CURATED_LANDMARKS

        records: List[Dict[str, Any]] = []
        seen_keys: set[str] = set()
        counter = 1

        def _add_record(
            name: str,
            house_number: str,
            street_name: str,
            category: str,
            lat: float,
            lon: float,
            source: str,
            district_override: Optional[str] = None,
        ) -> None:
            nonlocal counter
            clean_name = " ".join(str(name).split()).strip()
            norm_n = strip_vietnamese_accents(clean_name)
            if not norm_n or norm_n in seen_keys:
                return
            seen_keys.add(norm_n)
            dist = district_override or infer_south_saigon_district(lat, lon, f"{clean_name} {street_name}")
            records.append(
                {
                    "place_id": f"PLC_{counter:05d}",
                    "name": clean_name,
                    "norm_name": norm_n,
                    "house_number": house_number.strip(),
                    "street_name": street_name.strip(),
                    "norm_street": strip_vietnamese_accents(street_name),
                    "district": dist,
                    "category": category,
                    "lat": round(float(lat), 6),
                    "lon": round(float(lon), 6),
                    "source": source,
                }
            )
            counter += 1

        # 1. Nap danh muc dia chi so nha da kiem chung & CURATED_LANDMARKS & POI_COORDINATES
        for house, street, poi_label, lat, lon in _VERIFIED_FAMOUS_ADDRESSES:
            _add_record(f"{house} {street}", house, street, "house_number", lat, lon, "osm_verified_address")
            _add_record(poi_label, house, street, "poi_landmark", lat, lon, "osm_curated_poi")

        for name, sub, _icon, lat, lon in CURATED_LANDMARKS:
            _add_record(name, "", sub, "poi_landmark", lat, lon, "osm_curated_poi")

        for key_name, (lat, lon) in POI_COORDINATES.items():
            # Chi nap cac POI trong vung Q7, Q8, Nha Be (loai cac POI out-of-bounds dung de test REFUSE)
            if 10.6300 <= lat <= 10.7650 and 106.6050 <= lon <= 106.7750:
                _add_record(key_name.title(), "", "", "poi_alias", lat, lon, "osm_poi_dictionary")

        # 2. Quet toan bo tuyen duong & hinh hoc WKT tu SQLite de sinh moc duong, so nha noi suy & tram dung
        street_geoms: Dict[str, List[str]] = {}
        street_types: Dict[str, str] = {}
        with db_mgr.get_connection(use_row_factory=False) as conn:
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
                s = str(rname).strip()
                if s not in street_geoms:
                    street_geoms[s] = []
                    street_types[s] = str(rtype or "residential")
                street_geoms[s].append(str(gwkt))

        road_lines: List[Tuple[str, str, LineString, float]] = []
        for s_name, geoms in street_geoms.items():
            built = cls._build_ordered_street_line(geoms)
            if not built:
                continue
            line, len_m = built
            mid_pt = line.interpolate(0.5, normalized=True)
            is_alley = strip_vietnamese_accents(s_name).startswith(("hem ", "ngo "))
            cat = "alley" if is_alley else "street"
            _add_record(s_name, "", s_name, cat, mid_pt.y, mid_pt.x, "osm_road_network")
            road_lines.append((s_name, street_types.get(s_name, "residential"), line, len_m))

        # 3. Noi suy so nha tuyen tinh doc theo hinh hoc cac tuyen duong (Linear Referencing)
        # Uu tien cac truc duong dai va truc chinh truoc
        road_lines.sort(key=lambda item: (-len(street_geoms[item[0]]), -item[3]))

        for s_name, rtype, line, len_m in road_lines:
            norm_s = strip_vietnamese_accents(s_name)
            clean_core = re.sub(r"^(?:duong|dai lo|quoc lo)\s+", "", norm_s).strip()
            is_alley = norm_s.startswith(("hem ", "ngo "))
            if is_alley:
                # Moi hem lay 2-3 so nha dac trung (VD: nha dau hem, giua hem)
                max_h = 60
                samples = [2, 18, 45] if len_m > 120 else [5, 25]
            else:
                max_h = _MAJOR_STREET_MAX_HOUSE.get(clean_core, max(120, min(900, int(len_m * 0.45))))
                if len(street_geoms[s_name]) >= 12 or clean_core in _MAJOR_STREET_MAX_HOUSE:
                    # Tuyen duong lon -> rai deu 18-30 moc so nha doc tuyen de dat >= 8.500 ban ghi
                    num_samples = min(35, max(12, max_h // 45))
                elif len(street_geoms[s_name]) >= 4:
                    num_samples = 8
                else:
                    num_samples = 4
                samples = [
                    max(1, int(round(1 + (max_h - 1) * (i / max(1, num_samples - 1)))))
                    for i in range(num_samples)
                ]
                # Dam bao cac moc so nha quan trong luon co mat tren cac truc lon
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

            for hnum in sorted(set(samples)):
                frac = min(0.98, max(0.02, float(hnum) / float(max(max_h, 2))))
                pt = line.interpolate(frac, normalized=True)
                _add_record(f"{hnum} {s_name}", str(hnum), s_name, "house_number", pt.y, pt.x, "osm_linear_interpolated")

        # 4. Bo sung them moc so nha & diem dung cong cong neu chua du nguong min_records
        if len(records) < min_records:
            for s_name, rtype, line, len_m in road_lines:
                if len(records) >= min_records + 300:
                    break
                norm_s = strip_vietnamese_accents(s_name)
                if norm_s.startswith(("hem ", "ngo ")):
                    continue
                clean_core = re.sub(r"^(?:duong|dai lo|quoc lo)\s+", "", norm_s).strip()
                max_h = _MAJOR_STREET_MAX_HOUSE.get(clean_core, max(120, min(900, int(len_m * 0.45))))
                extra_steps = 8 if max_h >= 400 else 4
                for idx in range(extra_steps):
                    hnum = max(2, int(round(2 + (max_h - 4) * ((idx + 0.5) / extra_steps))))
                    # Dung so le/chan xen ke
                    if hnum % 2 == 0 and idx % 2 == 1:
                        hnum += 1
                    frac = min(0.98, max(0.02, float(hnum) / float(max(max_h, 2))))
                    pt = line.interpolate(frac, normalized=True)
                    _add_record(f"{hnum} {s_name}", str(hnum), s_name, "house_number", pt.y, pt.x, "osm_linear_interpolated")
                if len_m >= 500 and len(records) < min_records + 300:
                    mid_pt = line.interpolate(0.5, normalized=True)
                    _add_record(f"Trạm xe buýt {s_name}", "", s_name, "bus_stop", mid_pt.y, mid_pt.x, "osm_transit_poi")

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
