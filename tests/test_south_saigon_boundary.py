"""Kiểm thử khóa chặt địa giới hành chính Quận 7, Quận 8 và Huyện Nhà Bè (Polygon + Router + Autocomplete)."""

import csv
from pathlib import Path
import shutil

import pytest

from src.deterministic.boundary import detect_explicit_outside_district, is_within_south_saigon
from src.deterministic.router import DeterministicRouter
from src.deterministic.spatial_utils import SpatialService
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import ExtractedIntent, RouteBranch
from src.ui.address_autocomplete import AddressAutocompleteService
from src.ui.address_searchbox import suggestion_options

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def boundary_orchestrator(tmp_path_factory: pytest.TempPathFactory):
    """Khởi tạo Orchestrator dùng bản sao CSDL tạm trong tmp_path theo đúng quy ước offline test."""
    tmp_db = tmp_path_factory.mktemp("boundary-db") / "flood_route.db"
    shutil.copyfile(ROOT / "data/processed/flood_route.db", tmp_db)
    SpatialService._SQLITE_PLACES_CACHE.clear()
    SpatialService._SQLITE_STREET_CACHE.clear()
    SpatialService._SQLITE_EXACT_MAP.clear()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(tmp_db))
        yield FloodPipelineOrchestrator(
            graph_path=str(ROOT / "data/processed/road_graph_q7.graphml"),
            db_path=str(tmp_db),
        )


def test_all_100_flood_observations_lie_within_supported_polygon():
    with (ROOT / "data/raw/flood_observations.csv").open(encoding="utf-8-sig", newline="") as fp:
        rows = list(csv.DictReader(fp))
    assert len(rows) == 100
    for row in rows:
        lat, lon = float(row["lat"]), float(row["lon"])
        assert is_within_south_saigon(lat, lon), (row.get("road_name"), lat, lon)


@pytest.mark.parametrize(
    ("label", "lat", "lon", "expected"),
    [
        ("Lotte Mart Q7", 10.740447, 106.700887, True),
        ("ĐH Tôn Đức Thắng Q7", 10.733051, 106.699864, True),
        ("165 Tạ Quang Bửu Q8", 10.739045, 106.674580, True),
        ("UBND Huyện Nhà Bè", 10.695000, 106.738000, True),
        ("Cầu Kênh Tẻ", 10.746123, 106.701978, True),
        ("Cầu Tân Thuận", 10.756200, 106.711500, True),
        ("182 Đường Lạc Long Quân (Q11)", 10.758671, 106.637119, False),
        ("698 Đường Hậu Giang (Q6)", 10.747643, 106.633029, False),
        ("Bến Vân Đồn (Q4)", 10.755537, 106.689902, False),
        ("Bến Chương Dương (Q1)", 10.758226, 106.691225, False),
        ("Hẻm 100 Thái Phiên (Q11)", 10.757302, 106.645680, False),
        ("ĐH Bách Khoa TP.HCM (Q10)", 10.759927, 106.662153, False),
        ("Chợ Bến Thành (Q1)", 10.772500, 106.698000, False),
        ("Sân bay Tân Sơn Nhất", 10.818500, 106.658800, False),
        ("Landmark 81 (Bình Thạnh)", 10.795000, 106.721800, False),
    ],
)
def test_polygon_accepts_south_saigon_and_rejects_other_districts(label, lat, lon, expected):
    assert is_within_south_saigon(lat, lon) is expected, label


def test_detect_explicit_outside_district_without_false_positives():
    assert detect_explicit_outside_district("100 Nguyễn Huệ, Quận 1") == "Quận 1"
    assert detect_explicit_outside_district("182 Lạc Long Quân, Q11") == "Quận 11"
    assert detect_explicit_outside_district("50 Trường Chinh, Quận Tân Phú") == "Quận Tân Phú"
    assert detect_explicit_outside_district("20 Phan Xích Long, Phú Nhuận") == "Quận Phú Nhuận"
    assert detect_explicit_outside_district("Ngã tư Hàng Xanh, Bình Thạnh") == "Quận Bình Thạnh"

    # Không bắt nhầm Phường/Đường Tân Phú (Q7) hoặc đuôi số nhà 650/15Q / 22F
    assert detect_explicit_outside_district("7 Tân Phú, Phường Tân Phú, Quận 7") is None
    assert detect_explicit_outside_district("650/15Q Nguyễn Hữu Thọ") is None
    assert detect_explicit_outside_district("22F Đường Số 4F, Quận 7") is None
    assert detect_explicit_outside_district("15 Trần Xuân Soạn, Q7") is None
    assert detect_explicit_outside_district("Cầu Kênh Tẻ, Quận 7") is None


def test_autocomplete_excludes_outside_streets_and_searchbox_allows_refusal_test(boundary_orchestrator):
    svc = AddressAutocompleteService(db_path=SpatialService.DEFAULT_SQLITE_PATH)
    for outside_q in ("182 Đường Lạc Long Quân", "Bến Chương Dương", "Bến Vân Đồn", "Chợ Bến Thành"):
        assert svc.suggest(outside_q, limit=5) == [], f"Unexpected suggestion for {outside_q!r}"

    # Địa chỉ hợp lệ trong Q7/Q8 vẫn gợi ý bình thường
    assert svc.suggest("15 tran xuan", limit=5)
    assert svc.suggest("111 nguyen van linh", limit=5)
    assert svc.suggest("165 ta quang buu", limit=5)

    # Searchbox có mục passthrough để người dùng bấm gửi địa chỉ tự gõ cho router từ chối
    opts = suggestion_options("Chợ Bến Thành")
    assert len(opts) == 1 and opts[0][1] == "Chợ Bến Thành"


def test_router_refuses_explicit_outside_district_and_lac_long_quan_coords():
    router = DeterministicRouter()
    dec_llq = router.route(
        ExtractedIntent(origin="182 Đường Lạc Long Quân", destination="200 Tạ Quang Bửu"),
        geocoded_origin=(10.758671, 106.637119),
        geocoded_dest=(10.739045, 106.674580),
    )
    assert dec_llq.branch == RouteBranch.REFUSE
    assert dec_llq.reason_code == "ORIGIN_OUT_OF_BOUNDS"

    dec_q1 = router.route(
        ExtractedIntent(origin="111 Nguyễn Văn Linh", destination="100 Đường số 1, Quận 1"),
        geocoded_origin=(10.728905, 106.700323),
        geocoded_dest=None,
    )
    assert dec_q1.branch == RouteBranch.REFUSE
    assert dec_q1.reason_code == "DEST_OUT_OF_BOUNDS"


@pytest.mark.parametrize(
    ("query", "expected_code"),
    [
        ("Từ 182 Đường Lạc Long Quân đến 200 Đường Tạ Quang Bửu", "ORIGIN_OUT_OF_BOUNDS"),
        ("Từ 698 Đường Hậu Giang đến 165 Đường Tạ Quang Bửu", "ORIGIN_OUT_OF_BOUNDS"),
        ("Từ 111 Nguyễn Văn Linh đến Chợ Bến Thành", "DEST_OUT_OF_BOUNDS"),
        ("Từ 111 Nguyễn Văn Linh đến Sân bay Tân Sơn Nhất", "DEST_OUT_OF_BOUNDS"),
        ("Từ 111 Nguyễn Văn Linh đến 100 Đường số 1, Quận 1", "DEST_OUT_OF_BOUNDS"),
        ("Từ 111 Nguyễn Văn Linh đến Landmark 81", "DEST_OUT_OF_BOUNDS"),
    ],
)
def test_orchestrator_refuses_out_of_region_queries_end_to_end(boundary_orchestrator, query, expected_code):
    trace = boundary_orchestrator.run(query, force_fallback=True, out_map_path=None)
    assert trace.decision.branch == RouteBranch.REFUSE
    assert trace.decision.reason_code == expected_code
    assert trace.computation is None
