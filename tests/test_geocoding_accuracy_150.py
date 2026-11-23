"""Acceptance corpus for South Saigon address resolution on the shipped data."""

import csv
import math
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from shapely import wkt
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from src.deterministic.spatial_utils import SpatialService, clean_address_query


ROOT = Path(__file__).resolve().parents[1]

# Street, OSM addresses marked as verified in the input catalog, and probes for interpolation.
# The latter test location on the correct street, not the actual position of a doorway.
HOUSE_MATRIX = (
    ("Nguyễn Hữu Thọ", ("19", "23", "27", "469"), ("100", "200", "400", "650/15Q", "800")),
    ("Nguyễn Văn Linh", ("702", "799", "1058", "107"), ()),
    ("Tôn Dật Tiên", ("101",), ()),
    ("Nguyễn Lương Bằng", ("4", "6"), ()),
    ("Nguyễn Thị Thập", ("101",), ()),
    ("Nguyễn Đức Cảnh", ("80",), ()),
    ("Tân Phú", ("7",), ()),
    ("Cao Lỗ", ("82", "180"), ("20", "40", "100", "220")),
    ("Tạ Quang Bửu", ("547", "854"), ("60", "200", "380", "640", "900")),
    ("Dương Quang Đông", ("4",), ()),
    ("Lê Văn Lương", ("187A", "281A"), ("40", "120", "260", "420", "600")),
    ("Nguyễn Bình", ("330",), ("40", "120", "240")),
    ("Trần Xuân Soạn", (), ("15", "120", "350", "600", "800", "1020")),
    ("Phạm Thế Hiển", (), ("28", "150", "400", "800", "1500", "2400")),
    ("Huỳnh Tấn Phát", (), ("80", "250", "500", "900")),
)
HOUSE_CASES = [
    pytest.param(number, street, verified, id=f"house-{index:02d}-{number}")
    for index, (number, street, verified) in enumerate(
        (
            (number, street, verified)
            for street, exact, estimated in HOUSE_MATRIX
            for numbers, verified in ((exact, True), (estimated, False))
            for number in numbers
        ),
        start=1,
    )
]
POIS = (
    "Lotte Mart Quận 7",
    "Đại học Tôn Đức Thắng",
    "Sunrise City North",
    "Sunrise City South",
    "Đại học RMIT Việt Nam",
    "SECC Triển lãm Sài Gòn",
    "SC VivoCity Quận 7",
    "Eco Green Sài Gòn",
    "Crescent Mall Quận 7",
    "Bệnh viện FV (Pháp Việt)",
    "Bệnh viện Tim Tâm Đức",
    "Bệnh viện Quận 7",
    "Trường Đinh Thiện Lý",
    "UBND Quận 7",
    "Công viên Hồ Bán Nguyệt",
    "Vietopia",
    "Sky Garden Phú Mỹ Hưng",
    "Trường Quốc tế Canada (CIS)",
    "Trường Quốc tế VFIS",
    "KDC Him Lam",
    "Chợ Tân Mỹ",
    "Chợ Tân Quy",
    "Chợ Tân Thuận",
    "Cầu Kênh Tẻ",
    "Cầu Ánh Sao",
    "ĐH Công nghệ Sài Gòn (STU)",
    "Bệnh viện Quận 8",
    "Parc Mall Quận 8",
    "Central Premium (Giai Việt)",
    "UBND Quận 8",
    "Cầu Chữ Y",
    "Cầu Nguyễn Tri Phương",
    "Cầu Chánh Hưng",
    "Cầu Nhị Thiên Đường",
    "Topaz Elite",
    "Bến xe Quận 8",
    "Bến Bình Đông",
    "Cho Rach Ong",
    "Cho Xom Cui",
    "Bệnh viện Huyện Nhà Bè",
    "Chung cư Hoàng Anh Gold House",
    "UBND Huyện Nhà Bè",
    "Cầu Rạch Đĩa",
    "Cầu Phú Xuân",
    "Khu đô thị Zeitgeist Nhà Bè",
    "KCN Hiệp Phước",
    "Bến phà Bình Khánh",
    "Sunrise Riverside",
    "Cau Long Kieng",
    "Celesta Rise",
)
VARIANTS = (
    ("15 txs q7", "15 Trần Xuân Soạn"),
    ("120 tran xuan soan q7", "120 Trần Xuân Soạn"),
    ("350 duong tran xuan soan, quan 7", "350 Trần Xuân Soạn"),
    ("800 Tran Xuan Soan Q.7", "800 Trần Xuân Soạn"),
    ("19 nguyen huu tho q7", "19 Nguyễn Hữu Thọ"),
    ("469 ng huu tho, q7", "469 Nguyễn Hữu Thọ"),
    ("số 180 cao lo, quận 8", "180 Cao Lỗ"),
    ("547 tqb q8", "547 Tạ Quang Bửu"),
    ("281a duong le van luong nha be", "281A Lê Văn Lương"),
    ("330 nguyen binh, huyen nha be", "330 Nguyễn Bình"),
    ("dh rmit", "Đại học RMIT Việt Nam"),
    ("rmit q7", "Đại học RMIT Việt Nam"),
    ("RMTI", "Đại học RMIT Việt Nam"),
    ("dh tdt", "Đại học Tôn Đức Thắng"),
    ("ton duc thang q7", "Đại học Tôn Đức Thắng"),
    ("dai hoc ton duc thang", "Đại học Tôn Đức Thắng"),
    ("lotte q7", "Lotte Mart Quận 7"),
    ("lote mart q7", "Lotte Mart Quận 7"),
    ("lotte mart, q7", "Lotte Mart Quận 7"),
    ("crecent mall", "Crescent Mall Quận 7"),
    ("crescentmall q7", "Crescent Mall Quận 7"),
    ("crescent mall phu my hung", "Crescent Mall Quận 7"),
    ("sc vivocity", "SC VivoCity Quận 7"),
    ("sc vivocitty", "SC VivoCity Quận 7"),
    ("vivo city q7", "SC VivoCity Quận 7"),
    ("bv fv", "Bệnh viện FV (Pháp Việt)"),
    ("benh vien phap viet", "Bệnh viện FV (Pháp Việt)"),
    ("bv tam duc", "Bệnh viện Tim Tâm Đức"),
    ("cau ken te", "Cầu Kênh Tẻ"),
    ("cau kenh te q7", "Cầu Kênh Tẻ"),
    ("càu ánh sao", "Cầu Ánh Sao"),
    ("dh cnsg", "ĐH Công nghệ Sài Gòn (STU)"),
    ("STU q8", "ĐH Công nghệ Sài Gòn (STU)"),
    ("parc mall q8", "Parc Mall Quận 8"),
    ("cho rach ong q8", "Cho Rach Ong"),
    ("cho xom cui q8", "Cho Xom Cui"),
    ("cau phu xuan", "Cầu Phú Xuân"),
    ("bv nha be", "Bệnh viện Huyện Nhà Bè"),
    ("ubnd nha be", "UBND Huyện Nhà Bè"),
    ("zeitgeist nha be", "Khu đô thị Zeitgeist Nhà Bè"),
)


@pytest.fixture(scope="module")
def geodata(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Point the offline geocoder at a copy of the committed database."""
    path = tmp_path_factory.mktemp("geo-acceptance") / "flood_route.db"
    shutil.copyfile(ROOT / "data/processed/flood_route.db", path)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(path))
        yield path


@pytest.fixture(scope="module")
def references() -> tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """Use the source catalog as an independent lookup for stored anchors and POIs."""
    houses: dict[str, tuple[float, float]] = {}
    places: dict[str, tuple[float, float]] = {}
    data = ROOT / "data/raw/osm_places_q7_q8_nhabe.csv"
    with data.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            coords = (float(row["lat"]), float(row["lon"]))
            if row["source"] == "osm_verified_address":
                key = f'{row["house_number"]} {clean_address_query(row["street_name"])}'
                houses[key] = coords
            if row["source"] in {"osm_curated_poi", "osm_poi_dictionary"}:
                places[row["name"]] = coords
    return houses, places


@pytest.fixture(scope="module")
def sample_streets(geodata: Path) -> dict[str, BaseGeometry]:
    """Build independent road geometries from the SQLite edge lines."""
    wanted = {clean_address_query(street) for street, _, estimated in HOUSE_MATRIX if estimated}
    lines: dict[str, list[BaseGeometry]] = {name: [] for name in wanted}
    with closing(sqlite3.connect(geodata.as_uri() + "?mode=ro", uri=True)) as db:
        for name, line in db.execute(
            "SELECT r.name, e.geom FROM road_master r JOIN routing_edges e "
            "ON e.parent_road_id = r.road_id WHERE r.name IS NOT NULL AND e.geom IS NOT NULL"
        ):
            key = clean_address_query(name)
            if key in lines:
                lines[key].append(wkt.loads(line))
    assert all(lines.values()), "A street in the acceptance corpus has no geometry in the snapshot"
    return {name: unary_union(geometries) for name, geometries in lines.items()}


def _in_service_region(query: str) -> tuple[float, float]:
    """Require the production offline entry point to return a point inside the agreed box."""
    coords = SpatialService.geocode_offline(query)
    assert coords is not None, f"No location found for {query!r}"
    lat, lon = coords
    assert math.isfinite(lat) and math.isfinite(lon), (query, coords)
    assert 10.64 <= lat <= 10.76 and 106.62 <= lon <= 106.77, (query, coords)
    return coords


@pytest.mark.parametrize(("number", "street", "verified"), HOUSE_CASES)
def test_house_number_is_near_the_address_or_street(
    number: str,
    street: str,
    verified: bool,
    references: tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]],
    sample_streets: dict[str, BaseGeometry],
) -> None:
    """Check verified anchors individually and interpolation against the named road."""
    query = f"{number} {street}"
    coords = _in_service_region(query)
    street_key = clean_address_query(street)
    if verified:
        expected = references[0][f"{number} {street_key}"]
        assert SpatialService.haversine_distance_m(coords, expected) <= 40, (query, coords, expected)
    else:
        lat, lon = coords
        # Conservative conversion from degrees near latitude 10.7 to metres.
        distance = Point(lon, lat).distance(sample_streets[street_key]) * 111_320
        assert distance <= 120, (query, coords, f"{distance:.1f} m from the named road")


@pytest.mark.parametrize("name", POIS, ids=[f"poi-{i:02d}" for i in range(1, 51)])
def test_poi_resolves_to_its_catalog_location(
    name: str,
    geodata: Path,
    references: tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]],
) -> None:
    """Keep named places close to their catalog coordinates, allowing for entrances."""
    coords = _in_service_region(name)
    expected = references[1][name]
    assert SpatialService.haversine_distance_m(coords, expected) <= 150, (name, coords, expected)


@pytest.mark.parametrize(("query", "canonical"), VARIANTS, ids=[f"variant-{i:02d}" for i in range(1, 41)])
def test_abbreviated_unaccented_and_typo_inputs(
    query: str,
    canonical: str,
    geodata: Path,
    references: tuple[dict[str, tuple[float, float]], dict[str, tuple[float, float]]],
) -> None:
    """Check raw user spellings before any external provider can mask a mismatch."""
    expected = references[1].get(canonical)
    if expected is None:
        expected = _in_service_region(canonical)
    coords = _in_service_region(query)
    assert SpatialService.haversine_distance_m(coords, expected) <= 90, (query, canonical, coords, expected)


def test_far_house_numbers_on_tran_xuan_soan_do_not_share_a_pin(geodata: Path) -> None:
    """Separate distant house numbers on the same street by more than 300 m."""
    start = _in_service_region("15 Trần Xuân Soạn")
    end = _in_service_region("800 Trần Xuân Soạn")
    assert SpatialService.haversine_distance_m(start, end) > 300


@pytest.mark.parametrize(
    ("query", "confidence"),
    [
        ("Crescent Mall", "exact_poi"),
        ("180 Cao Lỗ", "exact_housenumber"),
        ("15 Trần Xuân Soạn", "interpolated_along_street"),
    ],
    ids=["poi", "verified-number", "interpolated-number"],
)
def test_geocoding_exposes_quality_metadata(query: str, confidence: str, geodata: Path) -> None:
    """The caller can distinguish a verified address from an estimated one."""
    geocode = getattr(SpatialService, "geocode_offline_with_metadata", None)
    assert callable(geocode), "SpatialService does not expose geocoding confidence on this branch"
    match = geocode(query)
    assert match is not None and match.confidence == confidence, (query, match)
    assert match.coords == pytest.approx(_in_service_region(query), abs=1e-6)
