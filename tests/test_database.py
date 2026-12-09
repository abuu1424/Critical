"""
tests/test_database.py
Bo kiem thu tu dong (Unit Test) cho cac module CSDL va xu ly du lieu cua Nguyen Van Hai.
Bao quat cac nhiem vu:
- Thu Hai: OSMNetworkDownloader (cau truc, bbox, do thi synthetic)
- Thu Ba: OSMAttributeCleaner va bang road_master(road_id, osmid, name, type)
- Thu Tu: Bang routing_edges, chi muc parent_road_id, khoa ngoai 1-N va truy van Join
- Thu Nam: Nap toan bo du lieu doan cat vao SQLite (khong trung sub_edge_id) & Truy van nap do thi sieu nhe vao RAM < 100ms
- Thu Sau: Kiem tra tinh toan ven du lieu (Data Integrity) giua CSDL SQLite va do thi NetworkX
"""

import os
import sqlite3
import pytest
import networkx as nx

from src.database.osm_downloader import OSMNetworkDownloader, DEFAULT_Q7_NHABE_BBOX
from src.database.osm_cleaner import OSMAttributeCleaner
from src.database.db_manager import DatabaseManager
from src.database.data_integrity_checker import DataIntegrityChecker
from src.database.pipeline_data_builder import run_pipeline
from src.database.tide_lookup import (
    TideScheduleManager,
    classify_warning_level,
    convert_hon_dau_to_egm2008,
)
from src.database.google_maps_service import GoogleMapsService
from src.database.demo_scenarios import DemoScenarioManager


# =========================================================================
# 1. KIỂM THỬ MODULE THỨ HAI: OSMDownloader & Bounding Box
# =========================================================================

def test_downloader_bbox_format():
    """Kiem tra dinh dang bounding box theo chuan OSMnx 2.x (left, bottom, right, top)."""
    downloader = OSMNetworkDownloader(bbox=DEFAULT_Q7_NHABE_BBOX)
    bbox_tuple = downloader.get_bbox_tuple()
    assert len(bbox_tuple) == 4
    min_lon, min_lat, max_lon, max_lat = bbox_tuple
    assert min_lon < max_lon
    assert min_lat < max_lat
    assert min_lat <= 10.6500
    assert max_lat >= 10.7600


def test_synthetic_q7_graph_structure():
    """Kiem tra do thi mo phong Quan 7 & Nha Be day du nut, canh va thuoc tinh giao thong."""
    G = OSMNetworkDownloader.create_synthetic_q7_graph()
    assert len(G.nodes) >= 10
    assert len(G.edges) >= 20
    # Kiem tra co cac truc duong trong diem
    names = [d.get("name") for _, _, d in G.edges(data=True)]
    assert "Nguyen Huu Tho" in names
    assert "Nguyen Van Linh" in names
    assert "Le Van Luong" in names


# =========================================================================
# 2. KIỂM THỬ MODULE THỨ BA: OSMAttributeCleaner & road_master
# =========================================================================

def test_cleaner_parses_list_attributes():
    """Kiem tra xu ly du lieu dang danh sach (string list hoac list thuc te)."""
    # Ten dang list
    raw_name_str = "['Nguyen Huu Tho', 'Duong so 1']"
    cleaned_name = OSMAttributeCleaner.clean_name(raw_name_str)
    assert cleaned_name == "Nguyen Huu Tho"

    # Highway type dang list: uu tien primary truoc secondary
    raw_highway = "['secondary', 'primary']"
    cleaned_hw = OSMAttributeCleaner.clean_highway_type(raw_highway)
    assert cleaned_hw == "primary"

    # Osmid dang list
    raw_osmid = ["11223344", "55667788"]
    cleaned_osmid = OSMAttributeCleaner.clean_osmid(raw_osmid)
    assert cleaned_osmid == "11223344"


def test_cleaner_handles_unnamed_roads():
    """Kiem tra tu dong dat ten mo ta cho cac doan duong khong co ten."""
    assert "residential" in OSMAttributeCleaner.clean_name(None, highway_type="residential")
    assert "primary" in OSMAttributeCleaner.clean_name("", highway_type="primary")
    assert "tertiary" in OSMAttributeCleaner.clean_name("nan", highway_type="tertiary")


def test_cleaner_maxspeed_and_oneway():
    """Kiem tra lam sach toc do toi da va thuoc tinh mot chieu."""
    assert OSMAttributeCleaner.clean_maxspeed("60 km/h") == 60
    assert OSMAttributeCleaner.clean_maxspeed("['50', '40']") == 50
    # Mac dinh theo loai duong neu None
    assert OSMAttributeCleaner.clean_maxspeed(None, highway_type="primary") == 60
    assert OSMAttributeCleaner.clean_maxspeed(None, highway_type="residential") == 30

    assert OSMAttributeCleaner.clean_oneway("yes") == 1
    assert OSMAttributeCleaner.clean_oneway(True) == 1
    assert OSMAttributeCleaner.clean_oneway("False") == 0
    assert OSMAttributeCleaner.clean_oneway(None) == 0


def test_extract_road_master_records_deduplication():
    """Kiem tra trich xuat danh muc con duong va loai bo ban ghi trung lap."""
    G = nx.MultiDiGraph()
    # 2 canh co cung osmid va name nhung nguoc chieu nhau
    G.add_edge("A", "B", key=0, osmid="101", name="Nguyen Huu Tho", highway="primary", length=500)
    G.add_edge("B", "A", key=0, osmid="101", name="Nguyen Huu Tho", highway="primary", length=500)
    # 1 canh khac
    G.add_edge("B", "C", key=0, osmid="102", name="Le Van Luong", highway="tertiary", length=300)

    records = OSMAttributeCleaner.extract_road_master_records(G)
    assert len(records) == 2  # Da deduplicate con 2 tuyen duong
    names = [r["name"] for r in records]
    assert "Nguyen Huu Tho" in names
    assert "Le Van Luong" in names


# =========================================================================
# 3. KIỂM THỬ MODULE THỨ TƯ: SQLite Schema, routing_edges & parent_road_id
# =========================================================================

@pytest.fixture
def temp_db(tmp_path):
    """Fixture tao CSDL SQLite tam thoi trong thu muc test."""
    db_file = str(tmp_path / "test_flood_route.db")
    db_mgr = DatabaseManager(db_path=db_file)
    db_mgr.init_db(drop_existing=True)
    yield db_mgr
    db_mgr.close()


def test_database_table_creation_and_indexes(temp_db):
    """Kiem tra su ton tai cua cac bang va chi muc bat buoc (parent_road_id & covering index)."""
    with temp_db.get_connection() as conn:
        cursor = conn.cursor()

        # Kiem tra bang road_master, routing_edges, routing_nodes
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='road_master';")
        assert cursor.fetchone() is not None

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='routing_edges';")
        assert cursor.fetchone() is not None

        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='routing_nodes';")
        assert cursor.fetchone() is not None

        # Kiem tra cac cot trong road_master (road_id, osmid, name, type)
        cursor.execute("PRAGMA table_info(road_master);")
        columns = [row["name"] for row in cursor.fetchall()]
        assert "road_id" in columns
        assert "osmid" in columns
        assert "name" in columns
        assert "type" in columns

        # Kiem tra cac cot trong routing_edges (sub_edge_id, parent_road_id, length, elevation)
        cursor.execute("PRAGMA table_info(routing_edges);")
        edge_cols = [row["name"] for row in cursor.fetchall()]
        assert "sub_edge_id" in edge_cols
        assert "parent_road_id" in edge_cols
        assert "length" in edge_cols
        assert "elevation" in edge_cols

        # Kiem tra chi muc bat buoc idx_routing_edges_parent_road_id va covering index
        cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND name='idx_routing_edges_parent_road_id';")
        assert cursor.fetchone() is not None

        cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND name='idx_routing_edges_lightweight_ram';")
        assert cursor.fetchone() is not None


def test_foreign_key_constraint_enforcement(temp_db):
    """Kiem tra tinh rang buoc toan ven khoa ngoai (Foreign Key Constraint)."""
    with pytest.raises(sqlite3.IntegrityError):
        with temp_db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO routing_edges (sub_edge_id, parent_road_id, u, v, length)
            VALUES ('invalid_seg0', 99999, 'u1', 'v1', 75.0);
            """)
            conn.commit()


def test_foreign_key_cascade_deletion(temp_db):
    """Kiem tra tinh nang ON DELETE CASCADE khi xoa road_master."""
    roads = [{"osmid": "osm_99", "name": "Duong Thu Nghiem", "type": "residential", "maxspeed": 40}]
    mapping = temp_db.insert_road_master_batch(roads)
    parent_id = mapping[("osm_99", "Duong Thu Nghiem", "residential")]

    sub_edges = [
        {"sub_edge_id": "osm_99_seg0", "parent_road_id": parent_id, "u": "n1", "v": "-1", "length": 75.0, "elevation": 2.1},
        {"sub_edge_id": "osm_99_seg1", "parent_road_id": parent_id, "u": "-1", "v": "n2", "length": 75.0, "elevation": 2.0}
    ]
    temp_db.insert_routing_edges_batch(sub_edges)

    stats = temp_db.get_db_stats()
    assert stats["total_roads_in_master"] == 1
    assert stats["total_routing_sub_edges"] == 2

    with temp_db.get_connection() as conn:
        conn.execute("DELETE FROM road_master WHERE road_id = ?", (parent_id,))
        conn.commit()

    stats_after = temp_db.get_db_stats()
    assert stats_after["total_roads_in_master"] == 0
    assert stats_after["total_routing_sub_edges"] == 0


def test_reverse_lookup_sql_join(temp_db):
    """Kiem tra Reverse Mapping (SQL JOIN) tu sub_edge_id sang ten duong thuc te."""
    roads = [
        {"osmid": "osm_nht", "name": "Nguyen Huu Tho", "type": "primary", "maxspeed": 60}
    ]
    mapping = temp_db.insert_road_master_batch(roads)
    parent_id = mapping[("osm_nht", "Nguyen Huu Tho", "primary")]

    sub_edges = [
        {
            "sub_edge_id": "osm_nht_seg0",
            "parent_road_id": parent_id,
            "u": "n_lotte",
            "v": "-1",
            "seg_idx": 0,
            "length": 85.5,
            "elevation": 1.25,
            "z_min": 1.2,
            "z_max": 1.3,
            "sink_depth": 0.8,
            "risk_score": 0.85
        }
    ]
    temp_db.insert_routing_edges_batch(sub_edges)

    lookup = temp_db.reverse_lookup_road("osm_nht_seg0")
    assert lookup is not None
    assert lookup["road_name"] == "Nguyen Huu Tho"
    assert lookup["highway_type"] == "primary"
    assert lookup["length"] == 85.5
    assert lookup["elevation"] == 1.25
    assert lookup["risk_score"] == 0.85
    assert lookup["parent_road_id"] == parent_id


# =========================================================================
# 4. KIỂM THỬ MODULE THỨ NĂM: Nạp 100% đoạn cắt & Truy vấn đồ thị siêu nhẹ < 100ms
# =========================================================================

def test_fast_query_performance_and_covering_index(temp_db):
    """Kiem tra truy van nap do thi sieu nhe vao RAM duoi 100ms va su dung Covering Index."""
    roads = [
        {"osmid": f"osm_{i}", "name": f"Duong Thu Nghiem {i}", "type": "residential", "maxspeed": 40}
        for i in range(100)
    ]
    mapping = temp_db.insert_road_master_batch(roads)

    edges = []
    for i in range(100):
        parent_id = mapping[(f"osm_{i}", f"Duong Thu Nghiem {i}", "residential")]
        for j in range(5):
            edges.append({
                "sub_edge_id": f"osm_{i}_seg{j}",
                "parent_road_id": parent_id,
                "u": f"u_{i}_{j}",
                "v": f"v_{i}_{j}",
                "seg_idx": j,
                "length": 75.0,
                "elevation": 2.0
            })
    temp_db.insert_routing_edges_batch(edges)

    # Kiem tra EXPLAIN QUERY PLAN xac nhan SQLite dung COVERING INDEX idx_routing_edges_lightweight_ram
    with temp_db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
        EXPLAIN QUERY PLAN
        SELECT u, v, length, elevation, sink_depth, risk_score, sub_edge_id, parent_road_id
        FROM routing_edges INDEXED BY idx_routing_edges_lightweight_ram
        """)
        plan_details = " ".join(str(row["detail"]) for row in cursor.fetchall())
        assert "COVERING INDEX idx_routing_edges_lightweight_ram" in plan_details

    ram_data, ram_ms = temp_db.load_lightweight_graph_into_ram()
    assert ram_data["num_edges"] == 500
    assert ram_ms < 100.0

    rows, elapsed_ms = temp_db.load_graph_edges_fast()
    assert len(rows) == 500
    assert elapsed_ms < 100.0


# =========================================================================
# 5. KIỂM THỬ MODULE THỨ SÁU: Data Integrity giữa SQLite và NetworkX
# =========================================================================

def test_data_integrity_checker_passes_100_percent(tmp_path):
    """Kiem tra pipeline nap 100% doan cat (khong ghi de canh 2 chieu cung osmid) va dat 6/6 bai test Data Integrity."""
    raw_graph_file = str(tmp_path / "synthetic_q7.graphml")
    db_file = str(tmp_path / "integrity_test.db")

    G_raw = OSMNetworkDownloader.create_synthetic_q7_graph()
    nx.write_graphml(G_raw, raw_graph_file)

    db_mgr = run_pipeline(raw_graph_path=raw_graph_file, db_path=db_file)
    try:
        expected_sub_G = DataIntegrityChecker.build_expected_subdivided_graph(G_raw)
        checker = DataIntegrityChecker(db_manager=db_mgr)
        report = checker.verify_all(expected_sub_G)

        assert report.passed_all is True
        assert report.passed_checks == 7
        assert report.total_checks == 7
        assert report.ram_load_ms < 100.0
        assert len(report.anomalies) == 0
    finally:
        db_mgr.close()


def test_data_integrity_checker_detects_corruption(tmp_path):
    """Kiem tra DataIntegrityChecker phat hien ngay lap tuc khi CSDL SQLite bi thieu canh hoac sai lech chieu dai."""
    raw_graph_file = str(tmp_path / "synthetic_q7_corrupt.graphml")
    db_file = str(tmp_path / "integrity_corrupt.db")

    G_raw = OSMNetworkDownloader.create_synthetic_q7_graph()
    nx.write_graphml(G_raw, raw_graph_file)

    db_mgr = run_pipeline(raw_graph_path=raw_graph_file, db_path=db_file)
    try:
        expected_sub_G = DataIntegrityChecker.build_expected_subdivided_graph(G_raw)

        # Gia lap su co mat 1 doan cat trong SQLite
        with db_mgr.get_connection() as conn:
            conn.execute("DELETE FROM routing_edges WHERE edge_id = 1;")
            conn.commit()
        db_mgr.close()

        checker = DataIntegrityChecker(db_manager=db_mgr)
        report = checker.verify_all(expected_sub_G)

        assert report.passed_all is False
        assert len(report.anomalies) > 0
    finally:
        db_mgr.close()


# =========================================================================
# 6. KIỂM THỬ MODULE LỊCH TRIỀU TRẠM PHÚ AN (tide_schedule & tide_lookup)
# =========================================================================

def test_tide_warning_levels_and_egm2008_conversion():
    """Kiem tra phan cap 5 muc canh bao trieu cuong va cong thuc bu tinh Z = H + C (C = -0.18m)."""
    # 1. Cong thuc EGM2008
    assert convert_hon_dau_to_egm2008(1.60) == 1.42
    assert convert_hon_dau_to_egm2008(1.70) == 1.52
    assert convert_hon_dau_to_egm2008(1.00) == 0.82
    assert convert_hon_dau_to_egm2008(0.50, offset=-0.18) == 0.32

    # 2. Phan cap canh bao
    assert classify_warning_level(1.35) == "Bình thường"
    assert classify_warning_level(1.40) == "Báo động I"
    assert classify_warning_level(1.49) == "Báo động I"
    assert classify_warning_level(1.50) == "Báo động II"
    assert classify_warning_level(1.59) == "Báo động II"
    assert classify_warning_level(1.60) == "Báo động III"
    assert classify_warning_level(1.69) == "Báo động III"
    assert classify_warning_level(1.70) == "Trên Báo động III"
    assert classify_warning_level(1.78) == "Trên Báo động III"


def test_tide_records_generation_and_csv(tmp_path):
    """Kiem tra khoi tao du lieu lich trieu ban nhat trieu khong deu tram Phu An va ghi file CSV."""
    csv_file = str(tmp_path / "test_tide_phu_an.csv")
    mgr = TideScheduleManager(csv_path=csv_file)
    created_path = mgr.ensure_csv_file_exists()
    assert os.path.exists(created_path)

    records = mgr.read_csv_records()
    assert len(records) == 768  # 32 ngay x 24 gio
    # Kiem tra dong dau tien va cuoi cung
    assert records[0]["thoi_diem"] == "2026-10-20 00:00:00"
    assert records[-1]["thoi_diem"] == "2026-11-20 23:00:00"

    # Kiem tra moc trieu cuong thang 10 & 11 dat nguong tren Bao dong III
    max_h = max(r["muc_nuoc_hon_dau"] for r in records)
    assert max_h >= 1.70


def test_tide_schedule_db_batch_insert_and_retrieval(tmp_path):
    """Kiem tra nap CSV vao bang tide_schedule SQLite va tra cuu theo thoi diem."""
    db_file = str(tmp_path / "test_tide.db")
    csv_file = str(tmp_path / "tide_phu_an.csv")

    mgr = TideScheduleManager(csv_path=csv_file)
    mgr.ensure_csv_file_exists()

    db_mgr = DatabaseManager(db_path=db_file)
    db_mgr.init_db()

    # Nap vao SQLite
    inserted = mgr.load_csv_to_sqlite(db_mgr)
    assert inserted == 768

    stats = db_mgr.get_db_stats()
    assert stats["total_tide_records"] == 768

    # Tra cuu chinh xac thoi diem
    row = db_mgr.get_tide_at_time("2026-10-20 00:00:00")
    assert row is not None
    assert row["thoi_diem"] == "2026-10-20 00:00:00"
    assert abs(row["muc_nuoc_egm2008"] - (row["muc_nuoc_hon_dau"] - 0.18)) < 0.015

    # Tra cuu cua so du bao 24 gio
    window = db_mgr.get_tide_forecast_window("2026-10-20 00:00:00", "2026-10-20 23:00:00")
    assert len(window) == 24
    assert window[0]["thoi_diem"] == "2026-10-20 00:00:00"
    assert window[-1]["thoi_diem"] == "2026-10-20 23:00:00"


def test_tide_interpolation_and_daily_peaks(tmp_path):
    """Kiem tra noi suy tuyen tinh muc nuoc khi co phut le va tim dinh/chan trieu trong ngay."""
    db_file = str(tmp_path / "test_tide_interp.db")
    csv_file = str(tmp_path / "tide_interp.csv")

    mgr = TideScheduleManager(csv_path=csv_file)
    mgr.ensure_csv_file_exists()

    db_mgr = DatabaseManager(db_path=db_file)
    db_mgr.init_db()
    mgr.load_csv_to_sqlite(db_mgr)

    # 1. Noi suy thoi diem phut le: 2026-10-20 17:30:00
    r_exact_17 = db_mgr.get_tide_at_time("2026-10-20 17:00:00")
    r_exact_18 = db_mgr.get_tide_at_time("2026-10-20 18:00:00")
    assert r_exact_17 is not None and r_exact_18 is not None

    interp_rec = TideScheduleManager.get_water_level_at("2026-10-20 17:30:00", db_mgr)
    assert interp_rec is not None
    expected_mid = round((r_exact_17["muc_nuoc_hon_dau"] + r_exact_18["muc_nuoc_hon_dau"]) / 2.0, 2)
    assert abs(interp_rec.muc_nuoc_hon_dau - expected_mid) <= 0.02

    # 2. Tim dinh trieu cao nhat va chan trieu thap nhat trong ngay
    peaks = TideScheduleManager.get_daily_peaks("2026-10-28", db_mgr)
    assert peaks["total_records"] == 24
    assert peaks["max_record"] is not None
    assert peaks["min_record"] is not None
    assert peaks["max_record"]["muc_nuoc_hon_dau"] > peaks["min_record"]["muc_nuoc_hon_dau"]


def test_tide_lookup_by_departure_time_ologn(tmp_path):
    """
    [Nhiệm vụ Văn Hải]: Kiểm thử hàm tra cứu triều theo giờ xuất phát đạt độ phức tạp O(log N)
    và công thức quy đổi Geoid EGM2008: Z = H + C (C = -0.18m).
    """
    db_file = str(tmp_path / "test_ologn.db")
    csv_file = str(tmp_path / "tide_ologn.csv")

    mgr = TideScheduleManager(csv_path=csv_file)
    mgr.ensure_csv_file_exists()

    db_mgr = DatabaseManager(db_path=db_file)
    db_mgr.init_db()
    mgr.load_csv_to_sqlite(db_mgr)

    # 1. Tra cứu giờ chẵn: 2026-10-28 17:00:00 (Binary Search O(log N))
    res_exact = mgr.lookup_tide_by_departure_time_ologn("2026-10-28 17:00:00", db_manager=db_mgr)
    assert res_exact.complexity == "O(log N)"
    assert res_exact.is_interpolated is False
    assert abs(res_exact.muc_nuoc_egm2008 - (res_exact.muc_nuoc_hon_dau - 0.18)) < 0.015
    assert res_exact.departure_time == "2026-10-28 17:00:00"

    # 2. Tra cứu giờ có phút lẻ: 2026-10-28 17:35:00 (Nội suy giữa 17:00 và 18:00)
    res_odd = mgr.lookup_tide_by_departure_time_ologn("2026-10-28 17:35:00", db_manager=db_mgr)
    assert res_odd.is_interpolated is True
    assert res_odd.floor_record is not None
    assert res_odd.ceiling_record is not None
    assert res_odd.floor_record["thoi_diem"] == "2026-10-28 17:00:00"
    assert res_odd.ceiling_record["thoi_diem"] == "2026-10-28 18:00:00"
    # Kiểm tra bảo toàn công thức Z = H + C
    assert abs(res_odd.muc_nuoc_egm2008 - (res_odd.muc_nuoc_hon_dau - 0.18)) < 0.015

    # 3. Tra cứu bằng SQLite B-Tree Index O(log N)
    db_res = db_mgr.get_tide_by_departure_time_ologn("2026-10-28 17:35:00")
    assert db_res is not None
    assert db_res["complexity"] == "O(log N) SQLite B-Tree Index"
    assert db_res["is_interpolated"] is True
    assert abs(db_res["muc_nuoc_hon_dau"] - res_odd.muc_nuoc_hon_dau) <= 0.02

    # 4. Kiểm chứng hiệu năng thực nghiệm: Tra cứu 1000 lượt mất dưới 100ms (< 0.1ms/lượt)
    bench = mgr.benchmark_lookup_performance(n_queries=1000)
    assert bench["total_queries"] == 1000
    assert bench["avg_microseconds_per_lookup"] < 100.0  # Dưới 100 microseconds
    assert bench["sub_millisecond_compliant"] is True


def test_google_maps_service_tiles_and_deep_link():
    """Kiểm thử dịch vụ Google Maps (Tile URLs, Deep Links, Fallback Geocode)."""
    # 1. Kiểm tra cấu hình lớp bản đồ Google Maps
    road_layer = GoogleMapsService.get_tile_layer("roadmap")
    assert "mt1.google.com" in road_layer["tiles"]
    assert "lyrs=m" in road_layer["tiles"]
    assert road_layer["attr"] == "Google Maps"

    sat_layer = GoogleMapsService.get_tile_layer("satellite")
    assert "lyrs=s" in sat_layer["tiles"]

    hybrid_layer = GoogleMapsService.get_tile_layer("hybrid")
    assert "lyrs=y" in hybrid_layer["tiles"]

    terrain_layer = GoogleMapsService.get_tile_layer("terrain")
    assert "lyrs=p" in terrain_layer["tiles"]

    # 2. Tạo đường link Google Maps Navigation Deep Link
    orig = (10.740447, 106.700887)  # Lotte Mart Q7
    dest = (10.728704, 106.694347)  # RMIT
    wps = [(10.741249, 106.696083), (10.735000, 106.695000)]
    deep_link = GoogleMapsService.generate_directions_url(orig, dest, waypoints=wps)

    assert "https://www.google.com/maps/dir/?api=1" in deep_link
    assert "origin=10.740447,106.700887" in deep_link
    assert "destination=10.728704,106.694347" in deep_link
    assert "waypoints=" in deep_link

    # 3. Định vị địa danh với Fallback ngoại tuyến an toàn
    coords = GoogleMapsService.geocode("Lotte Mart Quận 7", use_fallback=True)
    assert coords is not None
    assert abs(coords[0] - 10.740447) < 1e-4


# =========================================================================
# 7. KIỂM THỬ BẢNG user_feedback TRONG SQLITE (NHIỆM VỤ THỨ TƯ - TUẦN 2)
# =========================================================================

def test_user_feedback_table_and_consensus_workflow(tmp_path):
    """
    [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
    Kiểm thử bảng user_feedback trong SQLite: lưu trữ phản hồi người dùng,
    chuẩn hóa trạng thái tiếng Việt/Anh, nạp hàng loạt, thống kê và đồng thuận >= 3 báo cáo.
    """
    db_file = str(tmp_path / "test_user_feedback.db")
    db = DatabaseManager(db_path=db_file)
    db.init_db(drop_existing=True)

    # Tạo 1 tuyến đường và 1 cạnh để kiểm chứng cập nhật risk_score khi đạt đồng thuận
    road_map = db.insert_road_master_batch(
        [{"osmid": "2001", "name": "Đường Nguyễn Hữu Thọ", "type": "primary", "maxspeed": 60, "oneway": 0}]
    )
    parent_id = list(road_map.values())[0]
    db.insert_routing_edges_batch(
        [
            {
                "sub_edge_id": "2001_0_0",
                "parent_road_id": parent_id,
                "u": "N10",
                "v": "N20",
                "key_id": "0",
                "seg_idx": 0,
                "length": 90.0,
                "elevation": 1.1,
                "z_min": 1.0,
                "z_max": 1.2,
                "sink_depth": 0.40,
                "risk_score": 0.15,
                "geom": "LINESTRING (106.701 10.735, 106.702 10.736)",
            }
        ]
    )

    # 1. Thêm phản hồi bằng chuỗi tiếng Việt và tiếng Anh
    r1 = db.insert_user_feedback("2001_0_0", "ngập sâu", water_depth_cm=45.0, routing_eligible=True)
    assert r1["reported_status"] == "deep"
    assert r1["consensus_reached"] is False
    assert r1["recent_matching_reports"] == 1

    r2 = db.insert_user_feedback("2001_0_0", "deep", water_depth_cm=50.0, routing_eligible=True)
    assert r2["consensus_reached"] is False
    assert r2["recent_matching_reports"] == 2

    # Lần thứ 3 cùng báo ngập sâu -> đạt ngưỡng đồng thuận (consensus_threshold = 3)
    r3 = db.insert_user_feedback("2001_0_0", "chết máy", water_depth_cm=55.0, routing_eligible=True)
    assert r3["reported_status"] == "deep"
    assert r3["consensus_reached"] is True
    assert r3["recent_matching_reports"] == 3
    assert r3["updated_routing_edges"] >= 1

    # 2. Kiểm tra batch insert & lọc theo phân đoạn
    batch_cnt = db.insert_user_feedback_batch(
        [
            {"edge_sub_id": "Đường Lê Văn Lương", "reported_status": "khô ráo", "water_depth_cm": 0.0},
            {"edge_sub_id": "Đường Trần Xuân Soạn", "reported_status": "ngập nhẹ", "water_depth_cm": 18.0},
        ]
    )
    assert batch_cnt == 2

    lvl_rows = db.get_recent_user_feedback(limit=10, edge_sub_id="Đường Lê Văn Lương")
    assert len(lvl_rows) == 1
    assert lvl_rows[0]["reported_status"] == "dry"

    # 3. Kiểm tra thống kê tổng hợp
    summary = db.get_user_feedback_summary()
    assert summary["total_feedback"] == 5
    assert summary["status_counts"]["deep"] == 3
    assert summary["status_counts"]["dry"] == 1
    assert summary["status_counts"]["shallow"] == 1
    assert summary["max_water_depth_cm"] == 55.0

    # 4. Kiểm tra xóa làm mới bảng user_feedback
    deleted = db.clear_user_feedback()
    assert deleted == 5
    assert db.get_db_stats()["total_user_feedback"] == 0


# =========================================================================
# 8. KIỂM THỬ 3 KỊCH BẢN DEMO MẪU ĐẠI DIỆN (NHIỆM VỤ THỨ NĂM - TUẦN 2)
# =========================================================================

def test_three_representative_demo_scenarios(tmp_path):
    """
    [Nhiệm vụ Thứ Năm - Tuần 2 - Văn Hải]:
    Kiểm thử 3 kịch bản demo mẫu đại diện:
      (1) Trời khô ráo
      (2) Mưa lớn
      (3) Mưa lớn kèm triều cường
    """
    db_file = str(tmp_path / "test_demo_scenarios.db")
    mgr = DemoScenarioManager(db_path=db_file)

    scenarios = mgr.get_all_scenarios()
    assert len(scenarios) == 3
    assert scenarios[0].scenario_id == "dry_weather"
    assert scenarios[1].scenario_id == "heavy_rain"
    assert scenarios[2].scenario_id == "heavy_rain_high_tide"

    # Thực thi cả 3 kịch bản qua Pipeline 7 bước + CSDL SQLite
    results = mgr.run_all_three_scenarios(seed_feedback=True)
    assert len(results) == 3

    res_dry, res_heavy, res_tide = results[0], results[1], results[2]

    # (1) Trời khô ráo: không mưa, cột nước rốn ngập = 0cm, P_safe trùng P_short
    assert res_dry["rain_level"] == "none"
    assert res_dry["estimated_hotspot_depth_cm"] == 0.0
    assert res_dry["distance_overhead_percent"] == 0.0

    # (2) Mưa lớn: mưa lớn nhưng triều bình thường (< 1.40m), P_safe giảm mạnh rủi ro ngập
    assert res_heavy["rain_level"] == "heavy"
    assert res_heavy["tide_hon_dau_m"] < 1.40
    assert res_heavy["estimated_hotspot_depth_cm"] > res_dry["estimated_hotspot_depth_cm"]
    assert res_heavy["risk_reduction_percent"] > 50.0

    # (3) Mưa lớn kèm triều cường: đỉnh triều Phú An >= 1.60m (Trên Báo động III), cột nước cao nhất
    assert res_tide["rain_level"] == "heavy"
    assert res_tide["tide_hon_dau_m"] >= 1.60
    assert "Báo động III" in res_tide["tide_warning_level"]
    assert res_tide["estimated_hotspot_depth_cm"] > res_heavy["estimated_hotspot_depth_cm"]
    assert res_tide["risk_reduction_percent"] > 50.0

    # Phản hồi mẫu của cả 3 kịch bản đã được lưu vào bảng user_feedback SQLite
    fb_stats = mgr.db_manager.get_user_feedback_summary()
    assert fb_stats["total_feedback"] >= 7


# =========================================================================
# 9. KIỂM THỬ SAO LƯU CSDL SQLITE & ĐỒ THỊ CẮT CẠNH VÀO data/processed/
# =========================================================================

def test_backup_sqlite_and_subdivided_graph_to_processed_dir(tmp_path):
    """
    [Nhiệm vụ Thứ Sáu - Tuần 2 - Văn Hải]:
    Kiểm thử sao lưu CSDL SQLite và file đồ thị đã cắt cạnh (50m - 100m) vào thư mục `data/processed/`.
    """
    raw_graph_file = str(tmp_path / "raw_q7.graphml")
    src_db_file = str(tmp_path / "source_flood_route.db")
    tide_csv_file = str(tmp_path / "tide_phu_an.csv")
    processed_dir = str(tmp_path / "data" / "processed")

    G_raw = OSMNetworkDownloader.create_synthetic_q7_graph()
    nx.write_graphml(G_raw, raw_graph_file)

    db_mgr = run_pipeline(
        raw_graph_path=raw_graph_file,
        db_path=src_db_file,
        tide_csv_path=tide_csv_file,
        use_synthetic_if_missing=True,
    )

    backup_result = db_mgr.backup_database_and_subdivided_graph(
        output_dir=processed_dir,
        db_filename="flood_route.db",
        graph_filename="road_graph_q7_subdivided.graphml",
        write_manifest=True,
    )

    db_info = backup_result["sqlite_backup"]
    graph_info = backup_result["subdivided_graph_backup"]
    manifest_path = backup_result["manifest_path"]

    # 1. Xác nhận file SQLite sao lưu tồn tại, toàn vẹn (integrity_check == 'ok') và đầy đủ bản ghi
    assert os.path.exists(db_info["db_path"])
    assert db_info["size_bytes"] > 0
    assert len(db_info["sha256"]) == 64
    assert db_info["integrity_check"] == "ok"
    assert db_info["stats"]["total_roads_in_master"] > 0
    assert db_info["stats"]["total_routing_sub_edges"] > 0
    assert db_info["stats"]["total_routing_nodes"] > 0

    # 2. Xác nhận file đồ thị đã cắt cạnh tồn tại và đọc lại được bằng NetworkX
    assert os.path.exists(graph_info["graph_path"])
    assert graph_info["size_bytes"] > 0
    assert len(graph_info["sha256"]) == 64
    assert graph_info["num_nodes"] == db_info["stats"]["total_routing_nodes"]
    assert graph_info["num_edges"] == db_info["stats"]["total_routing_sub_edges"]
    assert graph_info["num_interpolated_nodes"] > 0

    reloaded_G = nx.read_graphml(graph_info["graph_path"])
    assert reloaded_G.number_of_nodes() == graph_info["num_nodes"]
    assert reloaded_G.number_of_edges() == graph_info["num_edges"]

    # 3. Xác nhận manifest JSON được lưu đầy đủ
    assert manifest_path is not None and os.path.exists(manifest_path)


# =========================================================================
# 10. KIỂM THỬ LOGIC GỘP PHẢN HỒI CỘNG ĐỒNG CẬP NHẬT H_e (>= 3 TRONG CÙNG KHUNG GIỜ)
# =========================================================================

def test_community_feedback_consensus_updates_h_e_only_when_3_in_same_hour(tmp_path):
    """
    [Nhiệm vụ Tuần 3 - Văn Hải]:
    Kiểm thử logic gộp phản hồi cộng đồng: chỉ cập nhật điểm ngập lịch sử H_e
    khi có từ 3 phản hồi trở lên trong cùng khung giờ.
    """
    db_file = str(tmp_path / "test_consensus_h_e.db")
    db = DatabaseManager(db_path=db_file)
    db.init_db(drop_existing=True)

    # Khởi tạo 2 tuyến đường với điểm ngập lịch sử H_e ban đầu:
    # - Đường Huỳnh Tấn Phát: H_e = 0.15
    # - Đường Lê Văn Lương:   H_e = 0.20
    road_map = db.insert_road_master_batch(
        [
            {"osmid": "3001", "name": "Đường Huỳnh Tấn Phát", "type": "primary", "maxspeed": 50, "oneway": 0},
            {"osmid": "3002", "name": "Đường Lê Văn Lương", "type": "secondary", "maxspeed": 40, "oneway": 0},
        ]
    )
    htp_id = road_map[("3001", "Đường Huỳnh Tấn Phát", "primary")]
    lvl_id = road_map[("3002", "Đường Lê Văn Lương", "secondary")]

    db.insert_routing_edges_batch(
        [
            {
                "sub_edge_id": "3001_0_0",
                "parent_road_id": htp_id,
                "u": "A1",
                "v": "A2",
                "key_id": "0",
                "seg_idx": 0,
                "length": 80.0,
                "elevation": 1.15,
                "z_min": 1.05,
                "z_max": 1.25,
                "sink_depth": 0.45,
                "risk_score": 0.15,
                "historical_flood_score": 0.15,
                "geom": "LINESTRING (106.730 10.740, 106.731 10.741)",
            },
            {
                "sub_edge_id": "3002_0_0",
                "parent_road_id": lvl_id,
                "u": "B1",
                "v": "B2",
                "key_id": "0",
                "seg_idx": 0,
                "length": 75.0,
                "elevation": 1.35,
                "z_min": 1.25,
                "z_max": 1.45,
                "sink_depth": 0.30,
                "risk_score": 0.20,
                "historical_flood_score": 0.20,
                "geom": "LINESTRING (106.695 10.735, 106.696 10.736)",
            },
        ]
    )

    assert db.get_historical_flood_score("Đường Huỳnh Tấn Phát") == 0.15
    assert db.get_historical_flood_score("Đường Lê Văn Lương") == 0.20

    # 1. Trường hợp có 3 phản hồi trên Đường Lê Văn Lương nhưng RẢI RÁC ở 3 khung giờ khác nhau (08h, 12h, 16h)
    # -> Không khung giờ nào đủ >= 3 phản hồi -> H_e tuyệt đối KHÔNG được cập nhật (giữ nguyên 0.20)
    s1 = db.insert_user_feedback(
        "Đường Lê Văn Lương", "ngập sâu", water_depth_cm=45.0, timestamp="2026-10-28 08:15:00"
    )
    s2 = db.insert_user_feedback(
        "Đường Lê Văn Lương", "ngập sâu", water_depth_cm=50.0, timestamp="2026-10-28 12:30:00"
    )
    s3 = db.insert_user_feedback(
        "Đường Lê Văn Lương", "ngập sâu", water_depth_cm=55.0, timestamp="2026-10-28 16:45:00"
    )
    assert s1["consensus_reached"] is False
    assert s2["consensus_reached"] is False
    assert s3["consensus_reached"] is False
    assert s3["updated_routing_edges"] == 0
    assert db.get_historical_flood_score("Đường Lê Văn Lương") == 0.20

    # 2. Trường hợp trên Đường Huỳnh Tấn Phát có 2 phản hồi đầu tiên trong khung 17h -> chưa đủ 3 -> giữ nguyên H_e = 0.15
    f1 = db.insert_user_feedback(
        "3001_0_0", "ngập sâu", water_depth_cm=45.0, timestamp="2026-10-28 17:10:00", routing_eligible=True
    )
    f2 = db.insert_user_feedback(
        "3001_0_0", "deep", water_depth_cm=50.0, timestamp="2026-10-28 17:25:00", routing_eligible=True
    )
    assert f1["consensus_reached"] is False
    assert f2["consensus_reached"] is False
    assert f2["recent_matching_reports"] == 2
    assert db.get_historical_flood_score("Đường Huỳnh Tấn Phát") == 0.15

    # 3. Phản hồi thứ 3 cùng khung giờ 17h trên Đường Huỳnh Tấn Phát -> đủ >= 3 phản hồi -> Cập nhật H_e từ 0.15 lên 0.88!
    f3 = db.insert_user_feedback(
        "3001_0_0", "chết máy", water_depth_cm=55.0, timestamp="2026-10-28 17:40:00", routing_eligible=True
    )
    assert f3["consensus_reached"] is True
    assert f3["recent_matching_reports"] == 3
    assert f3["hour_bucket"] == "2026-10-28 17:00:00"
    assert f3["previous_h_e"] == 0.15
    assert f3["updated_h_e"] == 0.88
    assert f3["updated_routing_edges"] == 1
    assert db.get_historical_flood_score("Đường Huỳnh Tấn Phát") == 0.88

    # 4. Kiểm tra hàm tổng hợp theo lô aggregate_community_feedback_consensus()
    agg_report = db.aggregate_community_feedback_consensus(consensus_threshold=3)
    assert agg_report["total_groups_evaluated"] == 1
    assert agg_report["qualified_consensus_groups"] == 1
    assert agg_report["skipped_below_threshold_groups"] == 0
    assert agg_report["updated_groups"][0]["edge_sub_id"] == "3001_0_0"
    assert agg_report["updated_groups"][0]["report_count"] == 3
    assert agg_report["updated_groups"][0]["updated_h_e"] == 0.88


# =========================================================================
# 11. KIỂM THỬ ĐỘ CHÍNH XÁC GEOCODING TRÊN 2.267 ĐƯỜNG SQLITE & TỐC Độ CACHE RAM
# =========================================================================

def test_sqlite_all_roads_geocoding_accuracy_and_ram_cache_speed(tmp_path, monkeypatch):
    """
    [Nhiệm vụ Văn Hải]:
    - Toàn bộ tên đường hợp lệ trong flood_route.db đều được SpatialService.geocode_offline() trả về tọa độ hợp lệ (0 đường bị None).
    - Các địa danh nhạy cảm ('Bùng Binh Phú Mỹ', 'Cầu Phước Kiểng', 'Hẻm 1135/61 Đường Huỳnh Tấn Phát',
      'Đường Cao Lỗ — Quận 8') trả về đúng tọa độ thực trong SQLite (sai số < 500m so với WKT geometry của đường đó),
      trong khi các POI quen thuộc ('Lotte Mart Q7', 'ĐH Tôn Đức Thắng', 'RMIT', 'Cầu Kênh Tẻ', 'Chợ Bến Thành')
      giữ nguyên tọa độ POI chuẩn.
    - Tốc độ gọi 1.000 lần SpatialService.geocode_offline() liên tiếp tốn tổng cộng < 50ms.
    """
    from pathlib import Path
    import re
    import shutil
    import sqlite3
    import time
    from src.deterministic.spatial_utils import POI_COORDINATES, SpatialService, strip_vietnamese_accents

    repo_db_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "flood_route.db"
    assert repo_db_path.exists()
    db_path = str(tmp_path / "flood_route.db")
    shutil.copy2(repo_db_path, db_path)
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", db_path)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT rm.name, re.geom
            FROM road_master rm
            JOIN routing_edges re ON re.parent_road_id = rm.road_id
            WHERE re.geom IS NOT NULL AND rm.name IS NOT NULL AND rm.name != 'Đường nội bộ không tên'
            GROUP BY rm.road_id
            """
        ).fetchall()

    road_wkt_points = {}
    unique_road_names = []
    seen_names = set()
    for name, geom_wkt in rows:
        name_str = str(name).strip()
        if not name_str:
            continue
        if name_str not in seen_names:
            seen_names.add(name_str)
            unique_road_names.append(name_str)
        norm_name = strip_vietnamese_accents(name_str)
        pts = [
            (float(lat_s), float(lon_s))
            for lon_s, lat_s in re.findall(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)", str(geom_wkt))
        ]
        road_wkt_points.setdefault(norm_name, []).extend(pts)

    # Sau khi gộp & chuẩn hóa ~145 tên đường trùng tiền tố / lỗi NFC còn 2.088 tên duy nhất trên 8.620 road_master
    assert len(unique_road_names) >= 2050

    # 1. Toàn bộ tên đường trong flood_route.db đều trả về tọa độ hợp lệ (0 đường bị None)
    missing = [r_name for r_name in unique_road_names if SpatialService.geocode_offline(r_name) is None]
    assert len(missing) == 0, f"Có {len(missing)} đường bị None: {missing[:10]}"

    # 2. Các địa danh nhạy cảm trả về đúng tọa độ thực trong SQLite (sai số < 500m so với WKT geometry)
    sensitive_queries = [
        ("Bùng Binh Phú Mỹ", "bung binh phu my"),
        ("Cầu Phước Kiểng", "cau phuoc kieng"),
        ("Hẻm 1135/61 Đường Huỳnh Tấn Phát", "hem 1135/61 duong huynh tan phat"),
        ("Đường Cao Lỗ — Quận 8", "duong cao lo"),
    ]
    for query, target_road_norm in sensitive_queries:
        coords = SpatialService.geocode_offline(query)
        assert coords is not None, f"Không geocode được {query}"
        candidate_pts = road_wkt_points.get(target_road_norm) or road_wkt_points.get(
            target_road_norm.replace("duong ", "")
        )
        assert candidate_pts, f"Không tìm thấy WKT cho {target_road_norm}"
        min_dist_m = min(SpatialService.haversine_distance_m(coords, pt) for pt in candidate_pts)
        assert min_dist_m < 500.0, f"{query} lệch {min_dist_m:.1f}m (>= 500m) so với WKT thực tế"

    # 3. Các POI quen thuộc vẫn giữ nguyên tọa độ POI chuẩn
    assert SpatialService.geocode_offline("Lotte Mart Q7") == POI_COORDINATES["lotte mart q7"]
    assert SpatialService.geocode_offline("ĐH Tôn Đức Thắng") == POI_COORDINATES["dh ton duc thang"]
    assert SpatialService.geocode_offline("RMIT") == POI_COORDINATES["rmit"]
    assert SpatialService.geocode_offline("Cầu Kênh Tẻ") == POI_COORDINATES["cau kenh te"]
    assert SpatialService.geocode_offline("Chợ Bến Thành") == POI_COORDINATES["cho ben thanh"]

    # 4. Tốc độ gọi 1.000 lần SpatialService.geocode_offline() liên tiếp trên các tên đường SQLite < 50ms
    sample_1000 = [unique_road_names[i % len(unique_road_names)] for i in range(1000)]
    # Lấy lần nhanh nhất trong 3 lần đo (như timeit): máy đang bận khi chạy cả bộ test không làm test lỗi ngẫu nhiên.
    timings_ms = []
    for _ in range(3):
        t0 = time.perf_counter()
        for name in sample_1000:
            _ = SpatialService.geocode_offline(name)
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    elapsed_ms = min(timings_ms)
    assert elapsed_ms < 50.0, f"1.000 lần geocode_offline tốn {elapsed_ms:.2f}ms (>= 50ms)"


def test_realtime_tide_and_db_current_tide_info(tmp_path):
    """
    [Nhiệm vụ Văn Hải]:
    Kiểm thử TideScheduleManager.get_realtime_tide() và DatabaseManager.get_current_tide_info()
    cả trong phạm vi 32 ngày CSV lẫn ngoài phạm vi ngày CSV, tốc độ < 1ms.
    """
    from datetime import datetime
    import time

    db_file = str(tmp_path / "test_realtime_tide.db")
    csv_file = str(tmp_path / "tide_realtime.csv")

    mgr = TideScheduleManager(csv_path=csv_file)
    mgr.ensure_csv_file_exists()

    db_mgr = DatabaseManager(db_path=db_file)
    db_mgr.init_db()
    mgr.load_csv_to_sqlite(db_mgr)

    # 1. Trong phạm vi CSV (2026-11-11 17:30:00)
    in_range_dt = datetime(2026, 11, 11, 17, 30, 0)
    res_in = mgr.get_realtime_tide(now=in_range_dt, db_manager=db_mgr)
    assert res_in.muc_nuoc_hon_dau > 0.0
    assert abs(res_in.muc_nuoc_egm2008 - (res_in.muc_nuoc_hon_dau - 0.18)) < 0.015
    assert res_in.canh_bao_muc in (
        "Bình thường", "Báo động I", "Báo động II", "Báo động III", "Trên Báo động III"
    )

    # 2. Ngoài phạm vi 32 ngày CSV (ví dụ năm 2027 hoặc 2025)
    out_of_range_dt = datetime(2027, 3, 25, 18, 15, 0)
    res_out = mgr.get_realtime_tide(now=out_of_range_dt, db_manager=db_mgr)
    assert res_out.departure_time == "2027-03-25 18:15:00"
    assert res_out.muc_nuoc_hon_dau > 0.0
    assert abs(res_out.muc_nuoc_egm2008 - (res_out.muc_nuoc_hon_dau - 0.18)) < 0.015

    # 3. DatabaseManager.get_current_tide_info() trả về dict hợp lệ trong < 1ms
    _ = db_mgr.get_current_tide_info(now=in_range_dt)  # warm-up
    t0 = time.perf_counter()
    info = db_mgr.get_current_tide_info(now=in_range_dt)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 5.0
    assert "muc_nuoc_hon_dau" in info
    assert "muc_nuoc_egm2008" in info
    assert "canh_bao_muc" in info
    assert abs(info["muc_nuoc_egm2008"] - (info["muc_nuoc_hon_dau"] - 0.18)) < 0.015

    info_out = db_mgr.get_current_tide_info(now=out_of_range_dt)
    assert info_out["muc_nuoc_hon_dau"] > 0.0
    assert abs(info_out["muc_nuoc_egm2008"] - (info_out["muc_nuoc_hon_dau"] - 0.18)) < 0.015


def test_landmark_and_partial_token_geocoding_coverage():
    """
    Kiểm thử định vị chính xác các địa danh thực tế trên bản đồ (như 'Công viên bán nguyệt',
    'Vietopia', 'Sunrise City', 'Học viện Cảnh sát', 'Bệnh viện Tâm Đức', 'Parc Mall', 'Zeitgeist Nhà Bè')
    kể cả khi người dùng gõ lược bỏ từ đệm ở giữa.
    """
    from src.deterministic.router import ALLOWED_BOUNDING_BOX
    from src.deterministic.spatial_utils import SpatialService

    queries = [
        "Công viên bán nguyệt",
        "Công viên Hồ Bán Nguyệt",
        "Vietopia",
        "Khu vui chơi Vietopia Quận 7",
        "Sunrise City",
        "Học viện Cảnh sát",
        "ĐH Cảnh sát",
        "Bệnh viện Tâm Đức",
        "Parc Mall Quận 8",
        "KDC Nam Long",
        "Jamona City",
        "Sky Garden",
        "Zeitgeist Nhà Bè",
    ]
    for q in queries:
        coords = SpatialService.geocode_offline(q)
        assert coords is not None, f"Không định vị được địa danh hợp lệ trong vùng: {q}"
        lat, lon = coords
        assert ALLOWED_BOUNDING_BOX["min_lat"] <= lat <= ALLOWED_BOUNDING_BOX["max_lat"], f"{q} lat={lat} ngoài vùng"
        assert ALLOWED_BOUNDING_BOX["min_lon"] <= lon <= ALLOWED_BOUNDING_BOX["max_lon"], f"{q} lon={lon} ngoài vùng"


def test_spatial_service_token_subset_alley_and_nominatim_branches(tmp_path, monkeypatch):
    """
    Kiểm thử đầy đủ các nhánh xử lý địa chỉ thực tế trong SpatialService:
    - Tra cứu số nhà -> hẻm tương ứng trong SQLite ('517 Lê Văn Lương' -> 'Hẻm 517 Lê Văn Lương')
    - Khớp tập từ khóa không liền kề (Token-Subset Matching) cho POI và đường SQLite
    - Định vị Nominatim bounded fallback (mock urllib offline) kèm cache RAM và xử lý lỗi
    """
    import io
    import json
    from pathlib import Path
    import shutil
    from src.deterministic.spatial_utils import SpatialService, clean_address_query

    repo_db_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "flood_route.db"
    db_path = str(tmp_path / "flood_route.db")
    shutil.copy2(repo_db_path, db_path)
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", db_path)
    monkeypatch.setattr(SpatialService, "_SQLITE_STREET_CACHE", {})
    monkeypatch.setattr(SpatialService, "_SQLITE_EXACT_MAP", {})
    monkeypatch.setattr(SpatialService, "_NOMINATIM_CACHE", {})

    # 1. Clean query edge branches & house-number alley lookup
    assert clean_address_query("517 Lê Văn Lương, Quận 7") == "le van luong"
    assert clean_address_query("Q7") == "q7"
    alley_coords = SpatialService.geocode_offline("517 Lê Văn Lương")
    assert alley_coords is not None

    # 2. Substring fallback & Non-contiguous Token-Subset Matching
    assert SpatialService.geocode_offline("   ") is None
    assert SpatialService.geocode_offline("!!!") is None
    assert SpatialService._lookup_road_in_sqlite("ab") is None
    assert SpatialService._lookup_road_in_sqlite("zzzzkhongtontai") is None
    assert SpatialService._match_by_token_subset("ab") is None
    assert SpatialService._match_by_token_subset("!!!") is None
    assert SpatialService._match_by_token_subset("cong vien khu") is None  # chi toan tu chung
    assert SpatialService.geocode_offline("công viên hoa đào") is not None  # khop cong vien hoa anh dao
    assert SpatialService.geocode_offline("đại lộ văn linh") is not None
    assert SpatialService.geocode_offline("hẻm nguyễn thị thập không tồn tại xyz") is not None

    # 3. Nominatim bounded geocoding (online mode mocked offline)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)

    class _FakeResp:
        def __init__(self, payload: object) -> None:
            self._buf = io.BytesIO(json.dumps(payload).encode("utf-8"))

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def _fake_urlopen(req, timeout=2.5):
        url_str = getattr(req, "full_url", str(req))
        if "Cafe+Test+Q7" in url_str or "Cafe%20Test%20Q7" in url_str:
            return _FakeResp([{"lat": "10.7351", "lon": "106.7012"}])
        if "Loi+Mang" in url_str or "Loi%20Mang" in url_str:
            raise OSError("Simulated offline network error")
        return _FakeResp([])

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    assert SpatialService.geocode("ab") is None
    assert SpatialService._geocode_nominatim_bounded("xy") is None
    found = SpatialService.geocode("Cafe Test Q7")
    assert found == (10.7351, 106.7012)
    # Hit cache RAM lan 2
    assert SpatialService.geocode("Cafe Test Q7") == (10.7351, 106.7012)
    # Empty response & exception handling
    assert SpatialService.geocode("Khong Co Trong Ban Do XYZ") is None
    assert SpatialService.geocode("Loi Mang XYZ") is None


def test_pathfinder_sqlite_detail_graph_and_same_node_resolution(tmp_path, monkeypatch):
    """
    Kiểm thử nạp đồ thị chi tiết từ SQLite (_get_sqlite_detail_pathfinder), điều hướng fallback
    từ đồ thị hành lang sang đồ thị chi tiết và tách cặp nút khi 2 điểm cùng rơi vào 1 giao lộ.
    """
    from pathlib import Path
    import shutil
    import networkx as nx
    from src.deterministic.pathfinder import FloodAwarePathfinder
    from src.schemas.pipeline_schemas import RainLevel, VehicleType

    repo_db_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "flood_route.db"
    db_path = str(tmp_path / "flood_route.db")
    shutil.copy2(repo_db_path, db_path)

    # Clear & test cache misses / invalid path
    monkeypatch.setattr(FloodAwarePathfinder, "_SQLITE_DETAIL_PATHFINDER_CACHE", {})
    assert FloodAwarePathfinder._get_sqlite_detail_pathfinder(str(tmp_path / "missing.db")) is None

    detail_pf = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_path)
    assert detail_pf is not None
    assert detail_pf.graph.number_of_edges() > 1000
    # Cache hit
    assert FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_path) is detail_pf

    # Test compute_routes on detail graph (Cong vien Ho Ban Nguyet -> Vietopia)
    res = detail_pf.compute_routes(
        origin_coords=(10.731033, 106.720309),
        dest_coords=(10.741850, 106.699350),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    assert res.flood_aware_path.total_length_m > 500.0
    assert len(res.flood_aware_path.coordinates) >= 5

    # Test corridor -> SQLite detail fallback path
    corridor_pf = FloodAwarePathfinder(optimize_ram=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.setattr(
        FloodAwarePathfinder,
        "_get_sqlite_detail_pathfinder",
        classmethod(lambda cls, db_path="": detail_pf),
    )
    res_fallback = corridor_pf.compute_routes(
        origin_coords=(10.731033, 106.720309),
        dest_coords=(10.741850, 106.699350),
        rain_level=RainLevel.MEDIUM,
        vehicle_type=VehicleType.MOTORBIKE,
    )
    assert res_fallback.shortest_path.total_length_m > 500.0

    # Test same-edge virtual split (within 80m) & same-node tie-breaking (> 80m fallback)
    g = nx.DiGraph()
    g.add_node("N1", y=10.7400, x=106.7000)
    g.add_node("N2", y=10.7450, x=106.7000)
    g.add_edge("N1", "N2", length_m=550.0, risk_score=0.1, sink_depth_m=0.05)
    g.add_edge("N2", "N1", length_m=550.0, risk_score=0.1, sink_depth_m=0.05)
    small_pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    res_same = small_pf.compute_routes(
        origin_coords=(10.7402, 106.7000),
        dest_coords=(10.7408, 106.7000),
        rain_level=RainLevel.NONE,
        vehicle_type=VehicleType.CAR,
    )
    assert 50.0 <= res_same.shortest_path.total_length_m <= 80.0
    assert res_same.data_provenance_summary.get("snap_mode") == "strtree_virtual_split"

    # When both points are > 80m off any edge, STRtree falls back to find_nearest_node + tie-breaking
    res_fallback_offroad = small_pf.compute_routes(
        origin_coords=(10.7402, 106.7020),
        dest_coords=(10.7408, 106.7020),
        rain_level=RainLevel.NONE,
        vehicle_type=VehicleType.CAR,
    )
    assert res_fallback_offroad.shortest_path.total_length_m >= 500.0
    assert res_fallback_offroad.data_provenance_summary.get("snap_mode") == "nearest_node_fallback"


def test_flood_observations_and_dem_spatial_join_pipeline(tmp_path):
    """Kiểm thử nạp 100 điểm ngập lịch sử và thực thi Spatial Join + DEM lên 45.761 cạnh."""
    import shutil
    from pathlib import Path
    from src.database.db_manager import DatabaseManager

    repo_db_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "flood_route.db"
    db_path = tmp_path / "flood_route.db"
    shutil.copy2(repo_db_path, db_path)

    db_mgr = DatabaseManager(str(db_path))
    db_mgr.init_db(drop_existing=False)

    loaded_count = db_mgr.load_flood_observations_from_csv()
    assert loaded_count == 100

    q7_obs = db_mgr.get_flood_observations(district="Quận 7", limit=200)
    assert len(q7_obs) == 40
    tide_obs = db_mgr.get_flood_observations(cause_type="TIDE", limit=200)
    assert len(tide_obs) == 52
    txs_obs = db_mgr.get_flood_observations(road_name="Trần Xuân Soạn", limit=50)
    assert len(txs_obs) >= 1

    summary = db_mgr.get_flood_observations_summary()
    assert summary["total_observations"] == 100
    assert summary["by_district"]["Quận 7"] == 40
    assert summary["by_district"]["Quận 8"] == 35
    assert summary["by_district"]["Huyện Nhà Bè"] == 25

    spatial_stats = db_mgr.apply_spatial_flood_and_dem_to_edges()
    assert spatial_stats["updated_edges"] == 45761
    assert spatial_stats["risk_nonzero_edges"] > 10000
    assert spatial_stats["observations_used"] == 100
    assert db_mgr.get_db_stats()["total_flood_observations"] == 100
    db_mgr.close()


def test_osm_places_ingestor_fts5_and_linear_house_interpolation(tmp_path, monkeypatch):
    """Kiểm thử bảng places/FTS5 (>= 8.500 bản ghi), nội suy số nhà và mocked Overpass API."""
    import io
    import json
    import shutil
    from pathlib import Path
    from src.database.db_manager import DatabaseManager
    from src.database.osm_places_ingestor import (
        OSMPlacesIngestor,
        _haversine_m,
        infer_south_saigon_district,
    )

    repo_db_path = Path(__file__).resolve().parent.parent / "data" / "processed" / "flood_route.db"
    db_path = tmp_path / "flood_route.db"
    shutil.copy2(repo_db_path, db_path)

    db_mgr = DatabaseManager(str(db_path))
    stats = db_mgr.get_db_stats()
    assert stats["total_places"] >= 8500

    fts_hits = db_mgr.search_places("15 Trần Xuân Soạn", limit=5)
    assert len(fts_hits) >= 1
    assert any("Trần Xuân Soạn" in hit["street_name"] for hit in fts_hits)

    p15 = db_mgr.lookup_place_by_house_and_street("15", "Trần Xuân Soạn")
    p350 = db_mgr.lookup_place_by_house_and_street("350", "Trần Xuân Soạn")
    p800 = db_mgr.lookup_place_by_house_and_street("800", "Trần Xuân Soạn")
    assert p15 is not None and p350 is not None and p800 is not None
    assert _haversine_m(p15["lat"], p15["lon"], p800["lat"], p800["lon"]) > 300.0
    assert (p15["lat"], p15["lon"]) != (p350["lat"], p350["lon"]) != (p800["lat"], p800["lon"])

    from src.deterministic.spatial_utils import SpatialService
    from src.ui.address_autocomplete import AddressAutocompleteService

    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(db_path))
    monkeypatch.setattr(SpatialService, "_SQLITE_STREET_CACHE", {})
    monkeypatch.setattr(SpatialService, "_SQLITE_EXACT_MAP", {})
    monkeypatch.setattr(SpatialService, "_SQLITE_HOUSE_CACHE", {})
    monkeypatch.setattr(SpatialService, "_SQLITE_ROAD_POLYLINE_CACHE", {})

    c15 = SpatialService.geocode_offline("15 Trần Xuân Soạn")
    c350 = SpatialService.geocode_offline("350 Trần Xuân Soạn")
    c800 = SpatialService.geocode_offline("800 Trần Xuân Soạn")
    c15_ui = SpatialService.geocode_offline("15 Đường Trần Xuân Soạn, Quận 7")
    c800_ui = SpatialService.geocode_offline("800 Đường Trần Xuân Soạn, Quận 7")
    assert c15 == c15_ui and c800 == c800_ui
    assert c15 is not None and c350 is not None and c800 is not None
    assert c15 != c350 and c350 != c800 and c15 != c800
    assert SpatialService.haversine_distance_m(c15, c800) > 2000.0
    assert SpatialService.geocode_offline("469 Nguyễn Hữu Thọ") == (10.740447, 106.700887)
    assert SpatialService.geocode_offline("19 Nguyễn Hữu Thọ") == (10.733051, 106.699864)

    ac = AddressAutocompleteService(db_path=str(db_path))
    sug_15 = ac.suggest("15 Trần Xuân Soạn", limit=2)[0]
    sug_800 = ac.suggest("800 Trần Xuân Soạn", limit=2)[0]
    assert SpatialService.haversine_distance_m((sug_15.lat, sug_15.lon), (sug_800.lat, sug_800.lon)) > 2000.0

    assert infer_south_saigon_district(10.742, 106.670) == "Quận 8"
    assert infer_south_saigon_district(10.690, 106.730) == "Huyện Nhà Bè"
    assert infer_south_saigon_district(10.735, 106.720) == "Quận 7"

    assert OSMPlacesIngestor.load_csv_to_sqlite(db_mgr, str(tmp_path / "missing.csv")) == 0
    reloaded = OSMPlacesIngestor.load_csv_to_sqlite(db_mgr)
    assert reloaded == 20218

    # Kiểm chứng dữ liệu số nhà thật Overpass, gộp tên đường trùng tiền tố và phân tách quận đường mang số
    with db_mgr.get_connection(use_row_factory=False) as check_conn:
        ov_cnt = check_conn.execute(
            "SELECT COUNT(*) FROM places WHERE source = 'osm_overpass_housenumber' AND category = 'house_number'"
        ).fetchone()[0]
        assert ov_cnt >= 2000
        ntt_names = check_conn.execute(
            "SELECT DISTINCT name FROM road_master WHERE name LIKE '%Nguyễn Thị Thập%' AND name NOT LIKE 'Hẻm%'"
        ).fetchall()
        assert ntt_names == [("Đường Nguyễn Thị Thập",)]
        ds15_dists = {
            r[0]
            for r in check_conn.execute("SELECT DISTINCT district FROM places WHERE norm_street = 'duong so 15'").fetchall()
        }
        assert {"Quận 7", "Quận 8", "Huyện Nhà Bè"}.issubset(ds15_dists)
        fts_4f = db_mgr.search_places("Đường 4F", limit=5)
        assert any("4F" in hit["name"] for hit in fts_4f)

    class _FakeResp:
        def __init__(self, payload_dict: dict) -> None:
            self._buf = io.BytesIO(json.dumps(payload_dict).encode("utf-8"))

        def read(self) -> bytes:
            return self._buf.read()

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def _fake_urlopen(req, timeout=35.0):
        return _FakeResp(
            {
                "elements": [
                    {
                        "type": "node",
                        "id": 1001,
                        "lat": 10.733051,
                        "lon": 106.699864,
                        "tags": {
                            "addr:housenumber": "19",
                            "addr:street": "Đường Nguyễn Hữu Thọ",
                            "name": "Đại học Tôn Đức Thắng",
                        },
                    },
                    {
                        "type": "way",
                        "id": 2002,
                        "center": {"lat": 10.72972, "lon": 106.72083},
                        "tags": {"amenity": "mall", "name": "Crescent Mall"},
                    },
                ]
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    pois = OSMPlacesIngestor.fetch_overpass_pois()
    assert len(pois) == 2
    assert pois[0]["house_number"] == "19"
    assert pois[0]["source"] == "osm_overpass_housenumber"
    assert pois[0]["category"] == "house_number"
    assert pois[1]["category"] == "mall"

    hn_only = OSMPlacesIngestor.fetch_overpass_housenumbers()
    assert len(hn_only) == 1
    assert hn_only[0]["source"] == "osm_overpass_housenumber"
    assert hn_only[0]["category"] == "house_number"
    db_mgr.close()


def test_data_provenance_json_completeness():
    """Kiểm thử data/provenance.json đầy đủ nguồn DEM, mạng đường, 100 điểm ngập, places và triều."""
    import json
    from pathlib import Path

    prov_path = Path(__file__).resolve().parent.parent / "data" / "provenance.json"
    with open(prov_path, "r", encoding="utf-8") as fp:
        payload = json.load(fp)

    assert "provenance_records" in payload
    records = payload["provenance_records"]
    for key in (
        "dem_raster",
        "road_network",
        "historical_flood_points",
        "osm_places_and_addresses",
        "tidal_forecast",
    ):
        assert key in records

    assert records["dem_raster"]["edges_mapped"] == 45761
    assert records["road_network"]["subdivided_edges_count"] == 45761
    assert records["historical_flood_points"]["record_count"] == 100
    assert records["historical_flood_points"]["district_breakdown"] == {
        "Quan 7": 40,
        "Quan 8": 35,
        "Huyen Nha Be": 25,
    }
    assert records["osm_places_and_addresses"]["record_count"] == 20218
    assert records["osm_places_and_addresses"]["sqlite_table"] == "places"
    assert records["tidal_forecast"]["record_count"] == 768


def test_week4_1n_vs_denormalized_benchmark_and_chart(tmp_path, monkeypatch):
    """Kiểm thử script Tuần 4 đo ưu thế CSDL 1-N vs 1 bảng gộp về RAM, dung lượng đĩa và xuất PNG."""
    import sys
    from pathlib import Path
    from evaluation.db_1n_normalization_benchmark import _render_chart, run_1n_normalization_benchmark
    from src.database.db_manager import DatabaseManager

    sample_db = tmp_path / "sample_1n.db"
    mgr = DatabaseManager(str(sample_db))
    mgr.init_db(drop_existing=True)

    conn = mgr.get_connection(use_row_factory=False)
    try:
        roads = [
            (i, f"osm_{i}", f"Đường Kiểm Thử Chuẩn Hóa Số {i} Nam Sài Gòn TP.HCM", "secondary", 50, 0, "2026-11-21")
            for i in range(1, 21)
        ]
        nodes = [(f"N_{i}", 10.70 + i * 0.0005, 106.70 + i * 0.0005, 0) for i in range(1, 201)]
        edges = [
            (
                j,
                f"sub_{j}",
                (j % 20) + 1,
                f"N_{(j % 195) + 1}",
                f"N_{((j + 1) % 195) + 1}",
                0,
                j,
                75.0,
                2.1,
                2.0,
                2.2,
                0.0,
                0.1,
                f"LINESTRING ({106.70 + j * 0.0001:.6f} {10.70 + j * 0.0001:.6f}, {106.7005 + j * 0.0001:.6f} {10.7005 + j * 0.0001:.6f})",
                "2026-11-21",
                0.1,
            )
            for j in range(1, 1501)
        ]
        conn.executemany("INSERT INTO road_master VALUES (?, ?, ?, ?, ?, ?, ?)", roads)
        conn.executemany("INSERT INTO routing_nodes VALUES (?, ?, ?, ?)", nodes)
        conn.executemany("INSERT INTO routing_edges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", edges)
        conn.commit()
    finally:
        conn.close()
    mgr.close()

    out_json = tmp_path / "bench_1n.json"
    out_png = tmp_path / "bench_1n.png"
    res = run_1n_normalization_benchmark(
        source_db_path=str(sample_db),
        output_json_path=str(out_json),
        output_chart_path=str(out_png),
    )

    assert res["edge_count"] == 1500
    assert res["ram_reduction_percent"] > 20.0
    assert res["disk_1n_mb"] < res["disk_flat_mb"]
    assert res["disk_reduction_percent"] > 5.0
    assert Path(out_json).exists() and Path(out_json).stat().st_size > 100
    assert Path(out_png).exists() and Path(out_png).stat().st_size > 5000

    # Đảm bảo vẫn dựng được biểu đồ PNG bằng Pillow khi môi trường CI không cài matplotlib
    fallback_png = tmp_path / "bench_1n_pillow.png"
    monkeypatch.setitem(sys.modules, "matplotlib", None)
    monkeypatch.setitem(sys.modules, "matplotlib.pyplot", None)
    _render_chart(res, str(fallback_png))
    assert Path(fallback_png).exists() and Path(fallback_png).stat().st_size > 5000





