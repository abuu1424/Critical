"""
tests/test_database.py
Bo kiem thu tu dong (Unit Test) cho cac module CSDL va xu ly du lieu cua Nguyen Van Hai.
Bao quat cac nhiem vu:
- Thu Hai: OSMNetworkDownloader (cau truc, bbox, do thi synthetic)
- Thu Ba: OSMAttributeCleaner va bang road_master(road_id, osmid, name, type)
- Thu Tu: Bang routing_edges, chi muc parent_road_id, khoa ngoai 1-N va truy van Join
"""

import os
import sqlite3
import pytest
import networkx as nx

from src.database.osm_downloader import OSMNetworkDownloader, DEFAULT_Q7_NHABE_BBOX
from src.database.osm_cleaner import OSMAttributeCleaner
from src.database.db_manager import DatabaseManager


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
    return db_mgr


def test_database_table_creation_and_indexes(temp_db):
    """Kiem tra su ton tai cua cac bang va chi muc bat buoc (parent_road_id)."""
    with temp_db.get_connection() as conn:
        cursor = conn.cursor()

        # Kiem tra bang road_master
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='road_master';")
        assert cursor.fetchone() is not None

        # Kiem tra bang routing_edges
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='routing_edges';")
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

        # Kiem tra chi muc bat buoc idx_routing_edges_parent_road_id
        cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND name='idx_routing_edges_parent_road_id';")
        assert cursor.fetchone() is not None


def test_foreign_key_constraint_enforcement(temp_db):
    """Kiem tra tinh rang buoc toan ven khoa ngoai (Foreign Key Constraint)."""
    # Thu them routing_edges voi parent_road_id khong ton tai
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
    # 1. Them con duong vao road_master
    roads = [{"osmid": "osm_99", "name": "Duong Thu Nghiem", "type": "residential", "maxspeed": 40}]
    mapping = temp_db.insert_road_master_batch(roads)
    parent_id = mapping[("osm_99", "Duong Thu Nghiem", "residential")]

    # 2. Them phan doan con vao routing_edges
    sub_edges = [
        {"sub_edge_id": "osm_99_seg0", "parent_road_id": parent_id, "u": "n1", "v": "-1", "length": 75.0, "elevation": 2.1},
        {"sub_edge_id": "osm_99_seg1", "parent_road_id": parent_id, "u": "-1", "v": "n2", "length": 75.0, "elevation": 2.0}
    ]
    temp_db.insert_routing_edges_batch(sub_edges)

    stats = temp_db.get_db_stats()
    assert stats["total_roads_in_master"] == 1
    assert stats["total_routing_sub_edges"] == 2

    # 3. Xoa duong khoi road_master -> routing_edges tu dong bi xoa theo CASCADE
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

    # Thuc hien Reverse Lookup
    lookup = temp_db.reverse_lookup_road("osm_nht_seg0")
    assert lookup is not None
    assert lookup["road_name"] == "Nguyen Huu Tho"
    assert lookup["highway_type"] == "primary"
    assert lookup["length"] == 85.5
    assert lookup["elevation"] == 1.25
    assert lookup["risk_score"] == 0.85
    assert lookup["parent_road_id"] == parent_id


def test_fast_query_performance(temp_db):
    """Kiem tra hieu nang doc toan bo do thi vao RAM duoi 100ms."""
    # Tao 100 con duong va 500 doan cat con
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

    rows, elapsed_ms = temp_db.load_graph_edges_fast()
    assert len(rows) == 500
    assert elapsed_ms < 100.0  # Hieu nang cuc nhanh, < 100ms

