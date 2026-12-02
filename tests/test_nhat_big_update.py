"""
tests/test_nhat_big_update.py
Kiểm thử toàn diện phần Big Update của Nguyễn Hoàng Nhật:
1. Định vị chính xác số nhà & Nội suy tuyến tính dọc hình học đường (Linear Referencing + OSM places).
2. AddressAutocompleteService gắn tọa độ nội suy & độ tin cậy định vị.
3. Đồ thị 3D bám sát quỹ đạo đường quanh co & địa hình thực tế (_build_3d_terrain_surface_figure).
4. Mặt cắt dọc 2D ORS đánh dấu mốc giao lộ / khúc rẽ & dữ liệu DEM từ pathfinder.
"""

from pathlib import Path
import shutil
import sqlite3

import networkx as nx
import pytest

from src.database.google_maps_service import GoogleMapsService
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.deterministic.spatial_utils import (
    DISTRICT_BOUNDS,
    GeocodeResult,
    SpatialService,
    extract_house_number_and_street,
)
from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RainLevel,
    RouteStatus,
    VehicleType,
)
from src.ui.address_autocomplete import AddressAutocompleteService
from src.ui.charts import _build_3d_terrain_surface_figure, build_ors_elevation_chart


# =====================================================================
# 1. KIỂM THỬ TÁCH SỐ NHÀ & ĐỊNH VỊ NỘI SUY TUYẾN TÍNH (SPATIAL UTILS)
# =====================================================================


@pytest.mark.parametrize(
    "raw,exp_str,exp_int,exp_street,exp_dist",
    [
        ("15 Trần Xuân Soạn, Quận 7", "15", 15, "tran xuan soan", "quan 7"),
        ("số 281A đường Lê Văn Lương, xã Phước Kiển, Nhà Bè", "281a", 281, "le van luong", "nha be"),
        ("547–549 Tạ Quang Bửu, P. 4, Q. 8", "547-549", 547, "ta quang buu", "quan 8"),
        ("Đường số 7, Quận 7", None, None, "duong so 7", "quan 7"),
        ("22F Đường Số 4F, Quận 7", "22f", 22, "duong so 4f", "quan 7"),
        ("45 Đường số 15, Quận 7", "45", 45, "duong so 15", "quan 7"),
        ("4 Dương Quang Đông, Quận 4", "4", 4, "duong quang dong", "quan 4"),
        ("   ", None, None, "", None),
    ],
)
def test_extract_house_number_and_street(
    raw: str,
    exp_str: str | None,
    exp_int: int | None,
    exp_street: str,
    exp_dist: str | None,
) -> None:
    """Bóc tách chính xác số nhà, tên đường và gợi ý quận mà không cắt nhầm 'Đường số X'."""
    h_str, h_int, street, dist = extract_house_number_and_street(raw)
    assert h_str == exp_str
    assert h_int == exp_int
    assert street == exp_street
    assert dist == exp_dist


def test_curated_house_numbers_are_exact_and_distinct() -> None:
    """Các địa chỉ có số nhà thuộc danh bạ trọng điểm phải trả về tọa độ chính xác và khác nhau."""
    pairs = [
        ("19 Nguyễn Hữu Thọ", "469 Nguyễn Hữu Thọ"),
        ("547 Tạ Quang Bửu, Quận 8", "854 Tạ Quang Bửu, Quận 8"),
        ("180 Cao Lỗ, Quận 8", "82 Cao Lỗ, Quận 8"),
        ("187A Lê Văn Lương, Nhà Bè", "281A Lê Văn Lương, Nhà Bè"),
    ]
    for a, b in pairs:
        ra = SpatialService.geocode_offline_with_metadata(a)
        rb = SpatialService.geocode_offline_with_metadata(b)
        assert ra is not None and rb is not None
        assert ra.confidence == "exact_housenumber"
        assert rb.confidence == "exact_housenumber"
        assert SpatialService.haversine_distance_m(ra.coords, rb.coords) > 200.0

    r_nb = SpatialService.geocode_offline_with_metadata("330 Nguyễn Bình, Nhà Bè")
    assert r_nb is not None and r_nb.confidence == "exact_housenumber"

    r_poi = SpatialService.geocode_offline_with_metadata("Lotte Mart Q7")
    r_centroid = SpatialService.geocode_offline_with_metadata("Trần Xuân Soạn")
    assert r_poi is not None and r_poi.confidence == "exact_poi"
    assert r_centroid is not None and r_centroid.confidence == "street_centroid"


def _copy_real_db_and_patch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sao chép flood_route.db vào tmp_path theo đúng guard của tests/conftest.py."""
    source_db = Path(__file__).resolve().parents[1] / "data" / "processed" / "flood_route.db"
    test_db = tmp_path / "flood_route.db"
    shutil.copyfile(source_db, test_db)
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(test_db))
    SpatialService._SQLITE_STREET_CACHE.clear()
    SpatialService._SQLITE_EXACT_MAP.clear()
    SpatialService._SQLITE_ROAD_NAME_IDS_CACHE.clear()
    SpatialService._SQLITE_ALLEY_ANCHORS_CACHE.clear()
    SpatialService._SQLITE_PLACES_CACHE.clear()
    SpatialService._SQLITE_BACKBONE_CACHE.clear()
    SpatialService._SQLITE_PARITY_ANCHORS_CACHE.clear()
    SpatialService._SQLITE_ROAD_GEOM_CACHE.clear()
    return test_db


def test_real_sqlite_house_number_linear_interpolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Số nhà dọc các trục đường thực tế trong SQLite phải phân tách theo khoảng cách thật (> 300m)."""
    _copy_real_db_and_patch(tmp_path, monkeypatch)
    r15 = SpatialService.geocode_offline_with_metadata("15 Trần Xuân Soạn, Quận 7")
    r350 = SpatialService.geocode_offline_with_metadata("350 Trần Xuân Soạn, Quận 7")
    r800 = SpatialService.geocode_offline_with_metadata("800 Trần Xuân Soạn, Quận 7")

    for r in (r15, r350, r800):
        assert r is not None
        assert r.confidence == "interpolated_along_street"
        lat, lon = r.coords
        assert 10.745 <= lat <= 10.762 and 106.688 <= lon <= 106.726

    assert SpatialService.haversine_distance_m(r15.coords, r800.coords) > 300.0
    assert SpatialService.haversine_distance_m(r15.coords, r350.coords) > 300.0
    assert SpatialService.haversine_distance_m(r350.coords, r800.coords) > 300.0

    # Phạm Thế Hiển (Quận 8) & Huỳnh Tấn Phát (phân giải Quận 7 vs Nhà Bè)
    pth_low = SpatialService.geocode_offline_with_metadata("150 Phạm Thế Hiển, Quận 8")
    pth_high = SpatialService.geocode_offline_with_metadata("2400 Phạm Thế Hiển, Quận 8")
    assert pth_low is not None and pth_high is not None
    assert SpatialService.haversine_distance_m(pth_low.coords, pth_high.coords) > 300.0

    htp_q7 = SpatialService.geocode_offline_with_metadata("200 Huỳnh Tấn Phát, Quận 7")
    htp_nb = SpatialService.geocode_offline_with_metadata("2400 Huỳnh Tấn Phát, Nhà Bè")
    assert htp_q7 is not None and htp_nb is not None
    assert htp_q7.coords[0] > 10.73 and htp_nb.coords[0] < 10.72
    assert SpatialService.haversine_distance_m(htp_q7.coords, htp_nb.coords) > 1000.0

    # Hẻm mang đúng số nhà trong SQLite trả về exact_housenumber + kiểm chứng _interpolate_house_on_street đầy đủ nhánh
    r_alley = SpatialService.geocode_offline_with_metadata("517 Lê Văn Lương")
    assert r_alley is not None and r_alley.confidence == "exact_housenumber"
    assert SpatialService._interpolate_house_on_street("702", "nguyen van linh") is not None
    assert SpatialService._interpolate_house_on_street("1", "tran xuan soan") is not None
    assert SpatialService._interpolate_house_on_street("350", "tran xuan soan") is not None
    assert SpatialService._interpolate_house_on_street("9999", "tran xuan soan") is not None


def test_sqlite_places_and_backbone_interpolation_variants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kiểm thử bảng `places` tùy chọn và đủ các nhánh nội suy: 1-cạnh, không neo, 1 neo, đảo chiều neo."""
    db_file = tmp_path / "places_and_streets.db"
    with sqlite3.connect(db_file) as conn:
        conn.executescript(
            """
            CREATE TABLE road_master (road_id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE routing_edges (parent_road_id INTEGER, geom TEXT);
            CREATE TABLE places (name TEXT, addr_housenumber TEXT, addr_street TEXT, lat REAL, lon REAL);

            INSERT INTO road_master VALUES
                (1, 'Đường Thử Đơn'),
                (2, 'Đường Đảo Neo'),
                (3, 'Hẻm 20 Đường Đảo Neo'),
                (4, 'Hẻm 100 Đường Đảo Neo'),
                (5, 'Đường Một Neo'),
                (6, 'Hẻm 50 Đường Một Neo'),
                (7, 'Đường Vỡ Hình');

            INSERT INTO routing_edges VALUES
                (1, 'LINESTRING (106.7000 10.7400, 106.7200 10.7400)'),
                (2, 'LINESTRING (106.7000 10.7400, 106.7100 10.7400)'),
                (2, 'LINESTRING (106.7100 10.7400, 106.7200 10.7400)'),
                (2, 'LINESTRING (106.7200 10.7400, 106.7300 10.7400)'),
                (3, 'LINESTRING (106.7260 10.7400, 106.7265 10.7402)'),
                (4, 'LINESTRING (106.7040 10.7400, 106.7045 10.7402)'),
                (5, 'LINESTRING (106.7000 10.7300, 106.7150 10.7300)'),
                (5, 'LINESTRING (106.7150 10.7300, 106.7300 10.7300)'),
                (6, 'LINESTRING (106.7075 10.7300, 106.7078 10.7302)'),
                (7, 'INVALID_WKT');

            INSERT INTO places VALUES
                ('Quán Mẫu OSM', '88', 'Đường Thử Đơn', 10.7405, 106.7055),
                ('Cửa hàng Bình Minh', '', '', 10.7412, 106.7088);
            """
        )

    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(db_file))
    SpatialService._SQLITE_STREET_CACHE.clear()
    SpatialService._SQLITE_EXACT_MAP.clear()
    SpatialService._SQLITE_ROAD_NAME_IDS_CACHE.clear()
    SpatialService._SQLITE_ALLEY_ANCHORS_CACHE.clear()
    SpatialService._SQLITE_PLACES_CACHE.clear()
    SpatialService._SQLITE_BACKBONE_CACHE.clear()
    SpatialService._SQLITE_ROAD_GEOM_CACHE.clear()

    # 1. Tra cứu trực tiếp từ bảng `places`
    r_poi = SpatialService.geocode_offline_with_metadata("Quán Mẫu OSM")
    assert isinstance(r_poi, GeocodeResult)
    assert r_poi.confidence == "exact_poi" and r_poi.source == "sqlite_places"
    assert r_poi.coords == pytest.approx((10.7405, 106.7055))

    r_hn = SpatialService.geocode_offline_with_metadata("88 Đường Thử Đơn")
    assert r_hn is not None and r_hn.confidence == "exact_housenumber"
    assert r_hn.coords == pytest.approx((10.7405, 106.7055))

    # 2. Nhánh đường không neo (1-cạnh): số nhỏ đứng phía Tây, số lớn tiến về Đông
    r_small = SpatialService.geocode_offline_with_metadata("10 Đường Thử Đơn")
    r_big = SpatialService.geocode_offline_with_metadata("600 Đường Thử Đơn")
    assert r_small is not None and r_big is not None
    assert r_small.confidence == "interpolated_along_street"
    assert r_small.coords[1] < r_big.coords[1]

    # 3. Nhánh >= 2 neo đảo chiều: Hẻm 20 ở Đông (106.726), Hẻm 100 ở Tây (106.704) -> ngoại suy đầu/giữa/cuối
    r_inv_10 = SpatialService.geocode_offline_with_metadata("10 Đường Đảo Neo")
    r_inv_60 = SpatialService.geocode_offline_with_metadata("60 Đường Đảo Neo")
    r_inv_180 = SpatialService.geocode_offline_with_metadata("180 Đường Đảo Neo")
    assert r_inv_10 is not None and r_inv_60 is not None and r_inv_180 is not None
    assert r_inv_10.coords[1] > r_inv_60.coords[1] > r_inv_180.coords[1]

    # 4. Nhánh đúng 1 neo (Hẻm 50): kiểm tra số < 50 và > 50
    r_one_low = SpatialService.geocode_offline_with_metadata("15 Đường Một Neo")
    r_one_high = SpatialService.geocode_offline_with_metadata("150 Đường Một Neo")
    assert r_one_low is not None and r_one_high is not None
    assert r_one_low.coords[1] < r_one_high.coords[1]

    # 5. Nhánh WKT lỗi -> không crash + kiểm thử _interpolate_house_on_street trực tiếp
    assert SpatialService.geocode_offline_with_metadata("12 Đường Vỡ Hình") is None
    assert SpatialService.geocode_with_metadata("") is None
    assert SpatialService._interpolate_house_on_street("", "duong thu don", db_path=str(db_file)) is None
    assert SpatialService._interpolate_house_on_street("120", "duong dao neo", db_path=str(db_file)) is None

    # 6. AddressAutocompleteService đọc được cả bảng `places` của SQLite
    ac = AddressAutocompleteService(db_path=str(db_file))
    place_sugs = ac.suggest("Bình Minh", limit=4)
    assert any("Cửa hàng Bình Minh" in s.display_text and s.confidence == "exact_poi" for s in place_sugs)


def test_geocode_with_metadata_online_fallback_mocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm tra `geocode_with_metadata` gọi Google Maps / Nominatim giả lập đúng độ tin cậy."""
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.setattr(
        SpatialService, "_geocode_nominatim_bounded", classmethod(lambda cls, q: (10.7391, 106.7011))
    )
    res = SpatialService.geocode_with_metadata("zz địa điểm mới chưa có offline")
    assert res is not None
    assert res.source == "nominatim" and res.confidence == "exact_poi"
    assert res.coords == (10.7391, 106.7011)


def test_geocode_with_metadata_upgrades_interpolated_and_rejects_far_online(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """111 Nguyễn Văn Linh phải là mốc verified; nội suy được nâng cấp nếu online nằm gần trục đường."""
    _copy_real_db_and_patch(tmp_path, monkeypatch)
    res_111 = SpatialService.geocode_offline_with_metadata("111 Nguyễn Văn Linh")
    assert res_111 is not None and res_111.confidence == "exact_housenumber"
    assert SpatialService.haversine_distance_m(res_111.coords, (10.745775, 106.721618)) <= 40.0

    offline_15 = SpatialService.geocode_offline_with_metadata("15 Trần Xuân Soạn")
    assert offline_15 is not None and offline_15.confidence == "interpolated_along_street"

    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)

    # 1. Online hợp lệ gần điểm nội suy (cách ~50m) -> nâng cấp lên nominatim
    near_pt = (offline_15.coords[0] + 0.0004, offline_15.coords[1])
    monkeypatch.setattr(SpatialService, "_geocode_nominatim_bounded", classmethod(lambda cls, q: near_pt))
    upgraded = SpatialService.geocode_with_metadata("15 Trần Xuân Soạn")
    assert upgraded is not None and upgraded.source == "nominatim" and upgraded.coords == near_pt

    # 2. Online trả điểm lệch quá xa (> 2.5km) -> từ chối, giữ điểm nội suy nội vùng
    far_pt = (10.695228, 106.612781)
    monkeypatch.setattr(SpatialService, "_geocode_nominatim_bounded", classmethod(lambda cls, q: far_pt))
    kept = SpatialService.geocode_with_metadata("15 Trần Xuân Soạn")
    assert kept is not None and kept.source == "offline" and kept.coords == offline_15.coords


def test_real_sqlite_numbered_street_district_and_slope_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Đường mang số (4F, 15, 17) đúng Quận 7 và đường có neo ngắn (Lâm Văn Bền) không tụ về cuối đường."""
    _copy_real_db_and_patch(tmp_path, monkeypatch)

    r4f_so = SpatialService.geocode_offline_with_metadata("22F Đường Số 4F, Quận 7")
    r4f_plain = SpatialService.geocode_offline_with_metadata("22f Đường 4F, Quận 7")
    assert r4f_so is not None and r4f_plain is not None
    assert r4f_so.confidence == "interpolated_along_street"
    assert r4f_plain.confidence == "interpolated_along_street"
    assert r4f_so.coords == r4f_plain.coords
    assert 10.748 <= r4f_so.coords[0] <= 10.752 and 106.715 <= r4f_so.coords[1] <= 106.718

    q7_lat_lo, q7_lat_hi, q7_lon_lo, q7_lon_hi = DISTRICT_BOUNDS["quan 7"]
    for addr in ("45 Đường số 15, Quận 7", "120 Đường số 17, Quận 7"):
        res = SpatialService.geocode_offline_with_metadata(addr)
        assert res is not None
        assert res.confidence == "interpolated_along_street"
        assert q7_lat_lo <= res.coords[0] <= q7_lat_hi
        assert q7_lon_lo <= res.coords[1] <= q7_lon_hi

    lvb_150 = SpatialService.geocode_offline_with_metadata("150 Lâm Văn Bền, Quận 7")
    lvb_450 = SpatialService.geocode_offline_with_metadata("450 Lâm Văn Bền, Quận 7")
    assert lvb_150 is not None and lvb_450 is not None
    assert SpatialService.haversine_distance_m(lvb_150.coords, lvb_450.coords) > 100.0


def test_geocode_with_metadata_upgrades_interpolated_when_google_rooftop_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nâng cấp kết quả nội suy lên rooftop Google Maps khi có API key; fallback offline khi vắng key."""
    _copy_real_db_and_patch(tmp_path, monkeypatch)
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)

    monkeypatch.setattr(
        GoogleMapsService,
        "geocode_verified_house_number",
        classmethod(lambda cls, addr, api_key=None: (10.738912, 106.709715)),
    )
    upgraded = SpatialService.geocode_with_metadata("262 Đường Nguyễn Thị Thập, Quận 7")
    assert upgraded is not None
    assert upgraded.source == "google_maps"
    assert upgraded.confidence == "exact_housenumber"
    assert upgraded.coords == (10.738912, 106.709715)

    monkeypatch.setattr(
        GoogleMapsService,
        "geocode_verified_house_number",
        classmethod(lambda cls, addr, api_key=None: None),
    )
    monkeypatch.setattr(
        GoogleMapsService,
        "geocode",
        classmethod(lambda cls, addr, api_key=None, use_fallback=False: None),
    )
    fallback_none = SpatialService.geocode_with_metadata("262 Đường Nguyễn Thị Thập, Quận 7")
    assert fallback_none is not None
    assert fallback_none.source == "offline"
    assert fallback_none.confidence == "interpolated_along_street"

    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setattr(
        GoogleMapsService,
        "geocode_verified_house_number",
        classmethod(lambda cls, addr, api_key=None: (10.738912, 106.709715)),
    )
    offline_only = SpatialService.geocode_with_metadata("262 Đường Nguyễn Thị Thập, Quận 7")
    assert offline_only is not None
    assert offline_only.source == "offline"
    assert offline_only.confidence == "interpolated_along_street"


# =====================================================================
# 2. KIỂM THỬ ADDRESS AUTOCOMPLETE VỚI SỐ NHÀ NỘI SUY
# =====================================================================


def test_autocomplete_house_number_interpolation_and_poi_matching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Autocomplete giữ nguyên format chuẩn nhưng gắn tọa độ nội suy riêng biệt từng số nhà."""
    test_db = _copy_real_db_and_patch(tmp_path, monkeypatch)
    ac = AddressAutocompleteService(db_path=str(test_db))

    default_sugs = ac.suggest("", limit=3)
    assert len(default_sugs) == 3 and all(s.confidence == "exact_poi" for s in default_sugs)

    sugs_15 = ac.suggest("15 trần xuân", limit=4)
    sugs_800 = ac.suggest("800 trần xuân", limit=4)
    assert sugs_15[0].display_text == "15 Đường Trần Xuân Soạn, Quận 7"
    assert sugs_800[0].display_text == "800 Đường Trần Xuân Soạn, Quận 7"
    assert sugs_15[0].confidence == "interpolated_along_street"
    assert sugs_800[0].confidence == "interpolated_along_street"
    assert (
        SpatialService.haversine_distance_m(
            (sugs_15[0].lat, sugs_15[0].lon), (sugs_800[0].lat, sugs_800[0].lon)
        )
        > 300.0
    )

    sugs_469 = ac.suggest("469 nguyễn hữu", limit=4)
    assert any(
        s.display_text == "Lotte Mart Quận 7" and s.confidence == "exact_housenumber" for s in sugs_469
    )


# =====================================================================
# 3. KIỂM THỬ ĐỒ THỊ 3D ĐƯỜNG QUANH CO & MẶT CẮT DỌC ORS + PATHFINDER
# =====================================================================


def test_3d_terrain_follows_winding_route_and_differs_by_region() -> None:
    """
    Chứng minh đồ thị 3D mới:
    - Hai lộ trình P_short và P_safe uốn lượn theo đúng tọa độ thật (X, Y đều biến thiên, không còn Y = const).
    - Không còn cột giả Cao ốc / Nhà thấp tầng.
    - Hai khu vực khác nhau tạo ra bề mặt địa hình Z(X, Y) khác nhau.
    """
    pf = FloodAwarePathfinder()
    comp_a = pf.compute_routes(
        (10.746123, 106.701978),
        (10.728704, 106.694347),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    comp_b = pf.compute_routes(
        (10.729720, 106.720830),
        (10.739800, 106.682500),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )

    fig_a = _build_3d_terrain_surface_figure(comp_a, "Cầu Kênh Tẻ", "RMIT")
    fig_b = _build_3d_terrain_surface_figure(comp_b, "Crescent Mall", "Parc Mall")

    assert fig_a.layout.scene.camera.eye.x == 1.6
    assert fig_a.layout.scene.camera.eye.y == 1.6
    assert fig_a.layout.scene.camera.eye.z == 0.9

    trace_names = [t.name for t in fig_a.data]
    assert "🏢 Cao ốc" not in trace_names
    assert "🏠 Nhà thấp tầng" not in trace_names
    assert "🔴 Tuyến ngắn (Ngập)" in trace_names
    assert "🟢 Tuyến an toàn" in trace_names

    safe_trace = next(t for t in fig_a.data if t.name == "🟢 Tuyến an toàn")
    assert len(safe_trace.x) == len(comp_a.flood_aware_path.coordinates)
    assert len({round(float(y), 1) for y in safe_trace.y}) > 5
    assert len({round(float(x), 1) for x in safe_trace.x}) > 5

    # Địa hình 3D của 2 lộ trình ở 2 khu vực khác nhau phải khác nhau
    assert fig_a.data[0].z != fig_b.data[0].z

    # Khi mực nước thấp hơn mọi ô địa hình, không vẽ mặt nước ngập giả tạo
    fig_dry = _build_3d_terrain_surface_figure(comp_a, "A", "B", water_surface_m=0.2)
    assert all("Mặt nước" not in (t.name or "") for t in fig_dry.data)


def test_3d_and_ors_fallback_with_synthetic_winding_and_missing_coords() -> None:
    """Kiểm thử ORS turn markers (provenance, turn_by_turn_steps, hình học góc cua) & 3D fallback."""
    pf = FloodAwarePathfinder()
    comp_real = pf.compute_routes(
        (10.746123, 106.701978),
        (10.728704, 106.694347),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    wps = comp_real.data_provenance_summary.get("route_turn_waypoints")
    assert isinstance(wps, dict) and len(wps["flood_aware"]) >= 2

    fig_ors_prov = build_ors_elevation_chart(comp_real, vehicle_type=VehicleType.SCOOTER)
    assert any(t.name == "📍 Mốc giao lộ / Khúc rẽ" for t in fig_ors_prov.data)
    assert len(fig_ors_prov.layout.annotations) >= 1

    # Fallback 1: không có provenance route_turn_waypoints nhưng có turn_by_turn_steps
    winding_coords = [
        (10.7400, 106.7000),
        (10.7400, 106.7040),
        (10.7440, 106.7040),
        (10.7440, 106.7090),
    ]
    prof_short = PathSegmentProfile(
        path_type="shortest",
        node_ids=[1, 2, 3, 4],
        coordinates=winding_coords,
        total_length_m=1200.0,
        average_risk_score=0.6,
        max_sink_depth_m=0.9,
        elevation_profile=[
            ElevationPoint(cumulative_distance_m=0.0, elevation_m=2.3, sink_depth_m=0.2),
            ElevationPoint(cumulative_distance_m=450.0, elevation_m=1.4, sink_depth_m=0.9),
            ElevationPoint(cumulative_distance_m=900.0, elevation_m=2.1, sink_depth_m=0.3),
            ElevationPoint(cumulative_distance_m=1200.0, elevation_m=2.4, sink_depth_m=0.1),
        ],
        turn_by_turn_steps=[
            "1. ⬆️ Chặng 1: Từ A, đi thẳng theo Đường A (450m).",
            "2. ↱ Chặng 2: Rẽ vào Đường B, đi tiếp (450m).",
            "3. 🏁 Chặng 3: Rẽ vào Đường C (300m) → Đến D.",
        ],
    )
    prof_safe = prof_short.model_copy(
        deep=True,
        update={
            "path_type": "flood_aware",
            "turn_by_turn_steps": [],
            "elevation_profile": [
                ElevationPoint(cumulative_distance_m=0.0, elevation_m=2.4, sink_depth_m=0.1),
                ElevationPoint(cumulative_distance_m=450.0, elevation_m=2.5, sink_depth_m=0.05),
                ElevationPoint(cumulative_distance_m=900.0, elevation_m=2.45, sink_depth_m=0.08),
                ElevationPoint(cumulative_distance_m=1200.0, elevation_m=2.5, sink_depth_m=0.05),
            ],
        },
    )
    comp_synth = ComputationResult(
        route_status=RouteStatus.MEETS_THRESHOLD,
        shortest_path=prof_short,
        flood_aware_path=prof_safe,
        distance_overhead_m=0.0,
        distance_overhead_percent=0.0,
        risk_reduction_percent=50.0,
        data_provenance_summary={},
    )
    # Không có turn_by_turn_steps -> Fallback góc bẻ hình học >= 35 độ vẫn phát hiện khúc cua trên 3D & 2D ORS
    fig_ors_geom = build_ors_elevation_chart(comp_synth, vehicle_type=VehicleType.CAR)
    assert any(t.name == "📍 Mốc giao lộ / Khúc rẽ" for t in fig_ors_geom.data)

    # Kiểm tra nhánh synthetic không có coordinates
    comp_no_coords = comp_synth.model_copy(
        deep=True,
        update={
            "shortest_path": prof_short.model_copy(update={"coordinates": []}),
            "flood_aware_path": prof_safe.model_copy(update={"coordinates": []}),
        },
    )
    fig_3d_fallback = _build_3d_terrain_surface_figure(comp_no_coords, "Start", "End")
    assert len(fig_3d_fallback.data) >= 3


def test_pathfinder_uses_real_dem_elevation_on_sqlite_graph() -> None:
    """Khi đồ thị không phải corridor có `elevation_m != 2.5`, `_build_path_profile` phải giữ nguyên cao độ DEM thật."""
    g = nx.DiGraph()
    g.add_node("N1", y=10.7400, x=106.7000)
    g.add_node("N2", y=10.7405, x=106.7010)
    g.add_edge("N1", "N2", length_m=120.0, elevation_m=3.15, sink_depth_m=0.10, risk_score=0.05, name="Đường DEM Thật")

    pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False)
    res = pf.compute_routes((10.7400, 106.7000), (10.7405, 106.7010), rain_level=RainLevel.NONE)
    assert res.flood_aware_path.elevation_profile[0].elevation_m == pytest.approx(3.15)


def test_sqlite_detail_snaps_to_bidirectional_main_road_not_back_alley(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Hồi quy bug 22/11: Trên đồ thị chi tiết SQLite, nút nội suy 2 chiều trên đại lộ (>100m như Phạm Thế Hiển / Cầu Mật)
    phải được phép bắt điểm để Dijkstra đi thẳng trục chính (~2.17km), không bị hút vào hẻm cụt 154 Âu Dương Lân.
    """
    test_db = _copy_real_db_and_patch(tmp_path, monkeypatch)
    db_key = str(test_db)
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)
    try:
        pf_detail = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_key)
        assert pf_detail is not None

        orig_res = SpatialService.geocode_offline_with_metadata("357 Đường Hưng Phú, Quận 8")
        dest_res = SpatialService.geocode_offline_with_metadata("500 Phạm Thế Hiển, Quận 8")
        assert orig_res is not None and dest_res is not None

        res = pf_detail.compute_routes(
            orig_res.coords,
            dest_res.coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        steps_text = " ".join(res.shortest_path.turn_by_turn_steps)
        assert "Phạm Thế Hiển" in steps_text or "Cầu Mật" in steps_text
        assert "Hẻm 90" not in steps_text
        assert "Hẻm 154 Âu Dương Lân" not in steps_text
        assert res.shortest_path.total_length_m <= 2260.0
        assert "điểm xuất phát" in steps_text and "điểm đến" in steps_text
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)


def test_undirected_interpolated_node_snapping_behavior() -> None:
    """Đồ thị vô hướng giữ nút nội suy degree >= 2 và fallback khi toàn bộ nút là dead-end nội suy."""
    ug = nx.Graph()
    ug.add_node("A", y=10.7400, x=106.7000, is_interpolated=True)
    ug.add_node("MID", y=10.7410, x=106.7010, is_interpolated=True)
    ug.add_node("B", y=10.7420, x=106.7020, is_interpolated=True)
    ug.add_edge("A", "MID", length_m=150.0)
    ug.add_edge("MID", "B", length_m=150.0)

    pf = FloodAwarePathfinder(graph=ug, enable_edge_splitting=False, optimize_ram=False)
    assert pf.find_nearest_node((10.7411, 106.7011)) == "MID"
    assert pf.find_nearest_node((10.7401, 106.7001), exclude_node="MID") in ("A", "B")

    # Trường hợp chỉ có các nút nội suy bậc 1 -> nhánh fallback trong find_nearest_node vẫn trả về nút hợp lệ
    ug_deg1 = nx.Graph()
    ug_deg1.add_node("D1", y=10.7400, x=106.7000, is_interpolated=True)
    ug_deg1.add_node("D2", y=10.7410, x=106.7010, is_interpolated=True)
    ug_deg1.add_edge("D1", "D2", length_m=150.0)
    pf_deg1 = FloodAwarePathfinder(graph=ug_deg1, enable_edge_splitting=False, optimize_ram=False)
    assert pf_deg1.find_nearest_node((10.7401, 106.7001), exclude_node="D2") == "D1"


def test_sqlite_detail_respects_oneway_streets_xom_cui_tung_thien_vuong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Hồi quy bug 22/11 #2: Đồ thị chi tiết SQLite phải tôn trọng road_master.oneway = 1 (không thêm cạnh ngược
    cho các tuyến một chiều như Tùng Thiện Vương, Xóm Củi, Cầu Chà Và, Cầu Chánh Hưng) và giữ Largest SCC
    để đi đúng chiều lưu thông tới khu vực Phạm Thế Hiển gần Cầu Nhị Thiên Đường.
    """
    test_db = _copy_real_db_and_patch(tmp_path, monkeypatch)
    db_key = str(test_db)
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)
    try:
        pf_detail = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_key)
        assert pf_detail is not None
        assert nx.is_strongly_connected(pf_detail.graph)

        # Không được tồn tại cạnh ngược nhân tạo (*_rev) trên các cạnh oneway=True
        ow_rev_edges = [
            (u, v)
            for u, v, d in pf_detail.graph.edges(data=True)
            if d.get("oneway") and str(d.get("sub_edge_id", "")).endswith("_rev")
        ]
        assert ow_rev_edges == []

        # Xác nhận các phân đoạn một chiều trên Tùng Thiện Vương không bị gắn cạnh ngược chiều trái phép
        ttv_oneway = [
            (u, v)
            for u, v, d in pf_detail.graph.edges(data=True)
            if d.get("oneway") and "Tùng Thiện Vương" in str(d.get("name", "")) and not pf_detail.graph.has_edge(v, u)
        ]
        assert len(ttv_oneway) > 0

        orig_res = SpatialService.geocode_offline_with_metadata("357 Đường Hưng Phú, Quận 8")
        dest_1300 = SpatialService.geocode_offline_with_metadata("1300 Phạm Thế Hiển, Quận 8")
        dest_1400 = SpatialService.geocode_offline_with_metadata("1400 Phạm Thế Hiển, Quận 8")
        dest_1436 = SpatialService.geocode_offline_with_metadata("1436B Phạm Thế Hiển, Quận 8")
        dest_1450 = SpatialService.geocode_offline_with_metadata("1450 Phạm Thế Hiển, Quận 8")
        dest_1500 = SpatialService.geocode_offline_with_metadata("1500 Phạm Thế Hiển, Quận 8")
        dest_2400 = SpatialService.geocode_offline_with_metadata("2400 Phạm Thế Hiển, Quận 8")
        dest_500 = SpatialService.geocode_offline_with_metadata("500 Phạm Thế Hiển, Quận 8")
        assert all(
            r is not None for r in (orig_res, dest_1300, dest_1400, dest_1436, dest_1450, dest_1500, dest_2400, dest_500)
        )
        # Tuyến trục đường chính Phạm Thế Hiển không bị kéo xuống nhánh rẽ cầu vượt một chiều
        assert dest_1436.coords[0] >= 10.7406 and dest_1436.confidence == "exact_housenumber"
        assert dest_1450.coords[0] >= 10.7406

        # 357 Hưng Phú -> 1436B Phạm Thế Hiển đi đúng hướng Tây trên Hưng Phú -> đường nối -> Bến Ba Đình -> Cầu Chánh Hưng (Snap-to-Edge tách cạnh tại 357)
        res_1436 = pf_detail.compute_routes(
            orig_res.coords, dest_1436.coords, rain_level=RainLevel.NONE, vehicle_type=VehicleType.SCOOTER
        )
        wpts_1436 = res_1436.data_provenance_summary["route_turn_waypoints"]["shortest"]
        assert wpts_1436[0]["road_name"] == "Đường Hưng Phú" and wpts_1436[0]["leg_length_m"] > 0.0
        assert res_1436.shortest_path.total_length_m < 3350.0

        # 357 Hưng Phú -> 1300/1400/1436B/1450/1500 Phạm Thế Hiển: đi đường hợp pháp qua Cầu Chánh Hưng (cả khô & mưa lớn)
        for dest_res, max_len in (
            (dest_1300, 3300.0),
            (dest_1400, 3400.0),
            (dest_1436, 3350.0),
            (dest_1450, 3500.0),
            (dest_1500, 3600.0),
        ):
            for rain in (RainLevel.NONE, RainLevel.HEAVY):
                res_pth = pf_detail.compute_routes(
                    orig_res.coords,
                    dest_res.coords,
                    rain_level=rain,
                    vehicle_type=VehicleType.SCOOTER,
                )
                short_steps_txt = " ".join(res_pth.shortest_path.turn_by_turn_steps)
                steps_txt = " ".join(res_pth.flood_aware_path.turn_by_turn_steps)
                assert "Cầu Chánh Hưng" in short_steps_txt
                assert "Cầu Chà Và" not in short_steps_txt
                assert "Tùng Thiện Vương" not in short_steps_txt
                assert "Đường Vạn Kiếp" not in steps_txt
                if "Cầu Chánh Hưng" in steps_txt:
                    assert "Cầu Chà Và" not in steps_txt
                    assert "Tùng Thiện Vương" not in steps_txt
                else:
                    assert rain == RainLevel.HEAVY and "Cầu Nhị Thiên Đường" in steps_txt
                assert res_pth.shortest_path.total_length_m < max_len

        # Tuyến đi xa về phía Tây (2400 Phạm Thế Hiển): qua Cầu Nhị Thiên Đường đúng chiều một chiều
        res_2400 = pf_detail.compute_routes(
            orig_res.coords,
            dest_2400.coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        steps_2400 = " ".join(res_2400.shortest_path.turn_by_turn_steps)
        assert "Cầu Nhị Thiên Đường" in steps_2400 or "Cầu Chánh Hưng" in steps_2400
        _, _, raw_path_2400 = pf_detail._shortest_path_multi_candidate(orig_res.coords, dest_2400.coords)
        assert len(raw_path_2400) >= 2
        for u, v in zip(raw_path_2400, raw_path_2400[1:]):
            edge_data = pf_detail.graph[u][v]
            assert not (edge_data.get("oneway") and str(edge_data.get("sub_edge_id", "")).endswith("_rev"))

        # Không hồi quy chuyến 357 Hưng Phú -> 500 Phạm Thế Hiển
        res_500 = pf_detail.compute_routes(
            orig_res.coords,
            dest_500.coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        assert res_500.shortest_path.total_length_m <= 2260.0
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)


def test_multi_candidate_snapping_avoids_oneway_ramp_trap() -> None:
    """Bắt điểm đa ứng viên phải né được nhánh rẽ cầu vượt một chiều và vẫn có fallback khi ở ngoài bán kính 90m."""
    g = nx.DiGraph()
    g.add_node("O", y=10.74000, x=106.66000)
    g.add_node("MAIN_END", y=10.74100, x=106.65620)
    g.add_node("RAMP_NEAR", y=10.74060, x=106.65600)
    g.add_node("RAMP_LOOP", y=10.73950, x=106.65500)

    g.add_edge("O", "MAIN_END", length_m=420.0, effective_length_m=420.0, oneway=False, name="Phạm Thế Hiển")
    g.add_edge("MAIN_END", "O", length_m=420.0, effective_length_m=420.0, oneway=False, name="Phạm Thế Hiển")
    g.add_edge("O", "RAMP_LOOP", length_m=950.0, effective_length_m=950.0, oneway=True, name="Cầu Nhị Thiên Đường")
    g.add_edge("RAMP_LOOP", "RAMP_NEAR", length_m=150.0, effective_length_m=150.0, oneway=True, name="Cầu Nhị Thiên Đường")
    g.add_edge("RAMP_NEAR", "O", length_m=900.0, effective_length_m=900.0, oneway=True, name="Phạm Thế Hiển")

    pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    pf._use_road_tier_cost = True
    # Điểm đích gần RAMP_NEAR (~20m) nhưng sát MAIN_END (~45m) -> chọn đường thẳng 420m thay vì đi vòng 1100m
    res = pf.compute_routes((10.74000, 106.66000), (10.74065, 106.65605), rain_level=RainLevel.NONE)
    assert res.shortest_path.total_length_m == pytest.approx(420.0)
    assert pf._compute_turn_penalty(None, (1.0, 0.0)) == 0.0
    assert pf._compute_turn_penalty((1.0, 0.0), (-0.9, 0.0)) == 120.0
    assert pf._compute_turn_penalty((1.0, 0.0), (-0.5, 0.866)) == 65.0
    assert pf._compute_turn_penalty((1.0, 0.0), (0.0, 1.0)) == 8.0
    assert pf._compute_turn_penalty((1.0, 0.0), (0.9, 0.4)) == 0.0
    # Điểm ngoài bán kính 90m vẫn rơi về nhánh fallback best_any an toàn
    far_cands = pf._find_candidate_nodes((10.76000, 106.68000))
    assert len(far_cands) == 1
    # Đồ thị trống không có nút để bắt điểm -> trả về đường rỗng an toàn từ _shortest_path_multi_candidate
    pf_empty = FloodAwarePathfinder(graph=nx.DiGraph(), enable_edge_splitting=False, optimize_ram=False)
    assert pf_empty._shortest_path_multi_candidate((10.74, 106.66), (10.75, 106.67)) == ("", "", [])
    assert pf_empty._find_candidate_nodes((10.74, 106.66)) == []


def test_astar_and_bidirectional_astar_match_dijkstra_exactness_and_sla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Lưới không gian O(1) + Turn-Aware A* (Pass 1) + Turn-Aware Bidirectional A* (Pass 2) phải cho
    kết quả chính xác tuyệt đối tương đương Dijkstra có phạt rẽ trên cùng hàm trọng số, kể cả khi
    có phản hồi ngập cộng đồng hoặc triều cường cắt toàn bộ cạnh phải nới lỏng (RELAXED_FALLBACK).
    """
    test_db = _copy_real_db_and_patch(tmp_path, monkeypatch)
    db_key = str(test_db)
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)
    try:
        pf_detail = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_key)
        assert pf_detail is not None
        assert pf_detail._is_geographic_admissible is True
        assert len(pf_detail._spatial_grid) > 500

        od_pairs = [
            ("357 Đường Hưng Phú, Quận 8", "1436B Phạm Thế Hiển, Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "ĐH RMIT"),
            ("150 Phạm Thế Hiển, Quận 8", "2400 Phạm Thế Hiển, Quận 8"),
            ("Lotte Mart Quận 7", "2400 Huỳnh Tấn Phát, Nhà Bè"),
        ]
        for oq, dq in od_pairs:
            ores = SpatialService.geocode_offline_with_metadata(oq)
            dres = SpatialService.geocode_offline_with_metadata(dq)
            assert ores is not None and dres is not None
            for rain in (RainLevel.NONE, RainLevel.HEAVY):
                res_fast = pf_detail.compute_routes(
                    ores.coords, dres.coords, rain_level=rain, vehicle_type=VehicleType.SCOOTER
                )
                # Tắt heuristic (h = 0.0 -> Dijkstra tham chiếu thuần) để kiểm chứng A* và BiA* khớp 100%
                monkeypatch.setattr(pf_detail, "ASTAR_HEURISTIC_SCALE", 0.0)
                res_ref = pf_detail.compute_routes(
                    ores.coords, dres.coords, rain_level=rain, vehicle_type=VehicleType.SCOOTER
                )
                monkeypatch.setattr(pf_detail, "ASTAR_HEURISTIC_SCALE", 0.98)
                assert res_fast.shortest_path.total_length_m == pytest.approx(res_ref.shortest_path.total_length_m)
                assert res_fast.flood_aware_path.total_length_m == pytest.approx(
                    res_ref.flood_aware_path.total_length_m
                )

        # Cảnh báo ngập cộng đồng 40cm trên Phạm Thế Hiển phải kích hoạt né ngập đúng qua Bidirectional A* kể cả RainLevel.NONE
        o_hp = SpatialService.geocode_offline_with_metadata("357 Đường Hưng Phú, Quận 8")
        d_1436 = SpatialService.geocode_offline_with_metadata("1436B Phạm Thế Hiển, Quận 8")
        assert o_hp is not None and d_1436 is not None
        updated = pf_detail.apply_community_feedback_to_graph("Phạm Thế Hiển", "deep", water_depth_cm=40.0)
        assert updated > 0
        res_fb = pf_detail.compute_routes(
            o_hp.coords, d_1436.coords, rain_level=RainLevel.NONE, vehicle_type=VehicleType.SCOOTER
        )
        assert len(res_fb.flood_aware_path.coordinates) >= 5
        assert res_fb.shortest_path.total_length_m > 0

        # Triều cường dâng rất cao (1.75m) làm STRICT_PRUNED không có đường -> Bidirectional A* nâng NetworkXNoPath -> RELAXED_FALLBACK
        res_tide = pf_detail.compute_routes(
            o_hp.coords,
            d_1436.coords,
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
            tide_level=1.75,
        )
        assert res_tide.data_provenance_summary.get("pruning_status") == "RELAXED_FALLBACK"
        assert res_tide.flood_aware_path.total_length_m > 1000.0

        # Edge cases cho _bidirectional_astar_flood: start == end và node không tồn tại
        some_node = next(iter(pf_detail.graph.nodes))
        assert pf_detail._bidirectional_astar_flood(
            some_node, some_node, {}, lambda a: (100.0, 0.0, 0.0), 4.5, 1.0, False, {}, RainLevel.NONE, VehicleType.SCOOTER, None
        ) == [some_node]
        with pytest.raises(nx.NodeNotFound):
            pf_detail._bidirectional_astar_flood(
                "MISSING_NODE", some_node, {}, lambda a: (100.0, 0.0, 0.0), 4.5, 1.0, False, {}, RainLevel.NONE, VehicleType.SCOOTER, None
            )
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)


def test_comprehensive_q7_q8_nhabe_routing_optimality_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Kiểm thử ma trận 20 lộ trình thực tế (khô & mưa lớn) khắp Q7, Q8, Nhà Bè:
    không lệch tim đường khi nội suy PCA, không bị hút vào hẻm cụt, không quay đầu ngoằn ngoèo (>= 115 độ)
    và không vi phạm đường một chiều.
    """
    test_db = _copy_real_db_and_patch(tmp_path, monkeypatch)
    db_key = str(test_db)
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)
    try:
        pf_detail = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_key)
        assert pf_detail is not None
        g = pf_detail.graph
        edge_vecs = pf_detail._edge_unit_vectors

        # 1. Xác nhận sửa lỗi lệch PCA & lệch danh bạ trọng điểm: 2400 HTP, Bệnh viện Q8, 187A LVL bám đúng trục chính
        htp_2400 = SpatialService.geocode_offline_with_metadata("2400 Huỳnh Tấn Phát, Nhà Bè")
        bv_q8 = SpatialService.geocode_offline_with_metadata("Bệnh viện Quận 8")
        lvl_187a = SpatialService.geocode_offline_with_metadata("187A Lê Văn Lương, Nhà Bè")
        assert htp_2400 is not None and bv_q8 is not None and lvl_187a is not None
        cands_htp = pf_detail._find_candidate_nodes(htp_2400.coords)
        assert cands_htp[0][0] < 35.0
        assert any(g[cands_htp[0][1]][v]["name"] == "Huỳnh Tấn Phát" for v in g.successors(cands_htp[0][1]))

        # 2. Kiểm tra 20 lộ trình đa dạng toàn khu vực
        matrix_pairs = [
            ("357 Đường Hưng Phú, Quận 8", "500 Phạm Thế Hiển, Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "1300 Phạm Thế Hiển, Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "1436B Phạm Thế Hiển, Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "1500 Phạm Thế Hiển, Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "Chợ Bình Tây"),
            ("357 Đường Hưng Phú, Quận 8", "Bến xe Quận 8"),
            ("357 Đường Hưng Phú, Quận 8", "ĐH RMIT"),
            ("357 Đường Hưng Phú, Quận 8", "Lotte Mart Quận 7"),
            ("500 Phạm Thế Hiển, Quận 8", "357 Đường Hưng Phú, Quận 8"),
            ("1436B Phạm Thế Hiển, Quận 8", "357 Đường Hưng Phú, Quận 8"),
            ("547 Tạ Quang Bửu, Quận 8", "Lotte Mart Quận 7"),
            ("180 Cao Lỗ, Quận 8", "ĐH Tôn Đức Thắng"),
            ("180 Cao Lỗ, Quận 8", "Crescent Mall"),
            ("15 Trần Xuân Soạn, Quận 7", "800 Trần Xuân Soạn, Quận 7"),
            ("800 Trần Xuân Soạn, Quận 7", "15 Trần Xuân Soạn, Quận 7"),
            ("Lotte Mart Quận 7", "2400 Huỳnh Tấn Phát, Nhà Bè"),
            ("200 Huỳnh Tấn Phát, Quận 7", "2400 Huỳnh Tấn Phát, Nhà Bè"),
            ("187A Lê Văn Lương, Nhà Bè", "Lotte Mart Quận 7"),
            ("Công viên Hồ Bán Nguyệt", "Bệnh viện Quận 8"),
            ("Chợ Rạch Ông", "Bến xe Quận 8"),
        ]
        for oq, dq in matrix_pairs:
            ores = SpatialService.geocode_offline_with_metadata(oq)
            dres = SpatialService.geocode_offline_with_metadata(dq)
            assert ores is not None and dres is not None
            res = pf_detail.compute_routes(
                ores.coords, dres.coords, rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER
            )
            assert res.flood_aware_path.total_length_m >= res.shortest_path.total_length_m
            _, _, raw_path = pf_detail._shortest_path_multi_candidate(ores.coords, dres.coords)
            assert len(raw_path) >= 2
            # Kiểm tra mọi cạnh đều hợp lệ, đúng chiều một chiều và không có khúc cua gắt >= 115 độ giữa 2 cạnh >= 15m
            last_vec = None
            for u, v in zip(raw_path, raw_path[1:]):
                assert g.has_edge(u, v)
                ed = g[u][v]
                assert not (ed.get("oneway") and str(ed.get("sub_edge_id", "")).endswith("_rev"))
                ev = edge_vecs.get((u, v))
                if ev is not None:
                    if last_vec is not None:
                        dot = last_vec[0] * ev[0] + last_vec[1] * ev[1]
                        assert dot > -0.422, f"Khúc cua gắt bất thường trên tuyến {oq} -> {dq}"
                    last_vec = ev

        # 3. Xác nhận các tuyến sửa hẻm không còn chui hẻm ngoằn ngoèo
        res_htp = pf_detail.compute_routes(
            SpatialService.geocode_offline_with_metadata("Lotte Mart Quận 7").coords,
            htp_2400.coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        steps_htp = " ".join(res_htp.shortest_path.turn_by_turn_steps)
        assert res_htp.shortest_path.total_length_m < 10000.0
        assert "Lô Đất" not in steps_htp and "Hẻm 2581/53" not in steps_htp

        res_bv = pf_detail.compute_routes(
            SpatialService.geocode_offline_with_metadata("Công viên Hồ Bán Nguyệt").coords,
            bv_q8.coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        steps_bv = " ".join(res_bv.shortest_path.turn_by_turn_steps)
        assert "Cao Lỗ" in steps_bv and "Hẻm 154/51 Âu Dương Lân" not in steps_bv

        res_lvl = pf_detail.compute_routes(
            lvl_187a.coords,
            SpatialService.geocode_offline_with_metadata("Lotte Mart Quận 7").coords,
            rain_level=RainLevel.NONE,
            vehicle_type=VehicleType.SCOOTER,
        )
        assert "Hẻm 938" not in " ".join(res_lvl.shortest_path.turn_by_turn_steps)
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)

