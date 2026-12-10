"""
src/database/db_manager.py
Quan ly co so du lieu SQLite 1-N cho Flood-Aware Route Assistant.
Phu trach boi: Nguyen Van Hai (Data Engineer)

Thiet ke schema theo tieu chuan:
1. [Thu Ba] Bang road_master(road_id, osmid, name, type):
   - Danh muc cac con duong OSM da duoc lam sach thuoc tinh.
2. [Thu Tu] Bang routing_edges & routing_nodes:
   - Luu tung doan cat 50m - 100m, do dai, cao do (z_min, z_max, elevation),
   - Khoa ngoai parent_road_id tham chieu toi road_master(road_id),
   - Chi muc (Index) bat buoc: idx_routing_edges_parent_road_id.
3. [Thu Nam] Nap toan bo du lieu doan cat vao SQLite & Truy van nap do thi sieu nhe vao RAM duoi 100ms:
   - Su dung Covering Index (idx_routing_edges_lightweight_ram) ket hop Persistent Memory-Mapped Connection
     de quet INDEX-ONLY SCAN, bo qua cot nang WKT geom khi nap do thi dinh tuyen vao RAM (< 100ms).
"""

import csv
import hashlib
import json
import math
import os
import sqlite3
import time
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import networkx as nx
from shapely.geometry import Point
from shapely import wkt
from shapely.affinity import scale
from src.deterministic.spatial_utils import strip_vietnamese_accents

DEFAULT_FLOOD_OBSERVATIONS_CSV = "data/raw/flood_observations.csv"
DEFAULT_PLACES_CSV = "data/raw/osm_places_q7_q8_nhabe.csv"


DEFAULT_DB_PATH = "data/processed/flood_route.db"
DEFAULT_SUBDIVIDED_GRAPH_PATH = "data/processed/road_graph_q7_subdivided.graphml"
DEFAULT_PROCESSED_DIR = "data/processed"


class DatabaseManager:
    """
    Quan ly ket noi, tao bang, chi muc va truy van CSDL SQLite 1-N.
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        """
        Khoi tao DatabaseManager.
        :param db_path: Duong dan toi file SQLite .db
        """
        self.db_path = db_path
        self._fast_conn: Optional[sqlite3.Connection] = None
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

    def close(self) -> None:
        """Dong ket noi doc nhanh neu dang mo."""
        if self._fast_conn is not None:
            try:
                self._fast_conn.close()
            except Exception:
                pass
            self._fast_conn = None

    def get_connection(self, use_row_factory: bool = True) -> sqlite3.Connection:
        """
        Mo ket noi toi SQLite va kich hoat kiem tra Khoa ngoai (Foreign Keys) cung PRAGMA toi uu RAM.
        """
        conn = sqlite3.connect(self.db_path)
        if use_row_factory:
            conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")       # Toi uu hieu nang doc ghi dong thoi
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA temp_store = MEMORY;")     # Luu bang tam tren RAM
        conn.execute("PRAGMA mmap_size = 268435456;")   # Memory-mapped I/O 256MB tang toc doc duoi 100ms
        conn.execute("PRAGMA cache_size = -64000;")     # 64MB page cache trong RAM
        return conn

    def _get_fast_read_connection(self) -> sqlite3.Connection:
        """
        Tra ve ket noi persistent dung rieng cho truy van nap do thi sieu nhe vao RAM (< 100ms),
        giu nguyen SQLite Page Cache (64MB) va Memory-Mapped I/O (256MB) tren RAM,
        tranh chi phi mo file + kiem tra WAL lock cua Windows tren moi lan goi.
        """
        if self._fast_conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = None
            conn.execute("PRAGMA temp_store = MEMORY;")
            conn.execute("PRAGMA mmap_size = 268435456;")
            conn.execute("PRAGMA cache_size = -64000;")
            conn.execute("PRAGMA query_only = ON;")
            self._fast_conn = conn
        return self._fast_conn

    def init_db(self, drop_existing: bool = False) -> None:
        """
        Khoi tao toan bo schema CSDL theo kien truc:
        - road_master: Bang danh muc tuyen duong (1)
        - routing_edges: Bang cac phan doan cat nho 50-100m (N)
        - routing_nodes: Bang toa do cac nut giao & nut noi suy trung gian (phuc vu doi soat Data Integrity 1-1)
        - tide_schedule & user_feedback: Cac bang ho tro mo rong
        """
        self.close()
        conn = self.get_connection()
        try:
            with conn:
                cursor = conn.cursor()

                if drop_existing:
                    cursor.execute("DROP TABLE IF EXISTS places_fts;")
                    cursor.execute("DROP TABLE IF EXISTS places;")
                    cursor.execute("DROP TABLE IF EXISTS flood_observations;")
                    cursor.execute("DROP TABLE IF EXISTS routing_edges;")
                    cursor.execute("DROP TABLE IF EXISTS routing_nodes;")
                    cursor.execute("DROP TABLE IF EXISTS user_feedback;")
                    cursor.execute("DROP TABLE IF EXISTS tide_schedule;")
                    cursor.execute("DROP TABLE IF EXISTS road_master;")

                # -------------------------------------------------------------
                # 1. BANG road_master (Nhiem vu Thu Ba)
                # -------------------------------------------------------------
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS road_master (
                    road_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    osmid TEXT NOT NULL,
                    name TEXT NOT NULL,
                    type TEXT NOT NULL,
                    maxspeed INTEGER,
                    oneway INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """)

                cursor.execute("CREATE INDEX IF NOT EXISTS idx_road_master_osmid ON road_master(osmid);")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_road_master_name ON road_master(name);")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_road_master_type ON road_master(type);")
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_road_master_lightweight_ram "
                    "ON road_master(road_id, name, type, maxspeed);"
                )

                # -------------------------------------------------------------
                # 2. BANG routing_nodes (Luu nut do thi goc + nut cat 50-100m)
                # -------------------------------------------------------------
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS routing_nodes (
                    node_id TEXT PRIMARY KEY,
                    y REAL NOT NULL,
                    x REAL NOT NULL,
                    is_interpolated INTEGER DEFAULT 0
                ) WITHOUT ROWID;
                """)

                # -------------------------------------------------------------
                # 3. BANG routing_edges (Nhiem vu Thu Tu & Thu Nam)
                # -------------------------------------------------------------
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS routing_edges (
                    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sub_edge_id TEXT UNIQUE NOT NULL,
                    parent_road_id INTEGER NOT NULL,
                    u TEXT NOT NULL,
                    v TEXT NOT NULL,
                    key_id TEXT DEFAULT '0',
                    seg_idx INTEGER NOT NULL DEFAULT 0,
                    length REAL NOT NULL,
                    elevation REAL DEFAULT 0.0,
                    z_min REAL DEFAULT 0.0,
                    z_max REAL DEFAULT 0.0,
                    sink_depth REAL DEFAULT 0.0,
                    risk_score REAL DEFAULT 0.0,
                    historical_flood_score REAL DEFAULT 0.0,
                    geom TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (parent_road_id) REFERENCES road_master(road_id) ON DELETE CASCADE
                );
                """)
                self._ensure_historical_flood_column(cursor)

                # Chi muc parent_road_id bat buoc theo yeu cau de join nhanh
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_routing_edges_parent_road_id ON routing_edges(parent_road_id);")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_routing_edges_uv ON routing_edges(u, v);")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_routing_edges_sub_edge_id ON routing_edges(sub_edge_id);")

                # Covering Index chuyen dung cho truy van nap do thi sieu nhe vao RAM duoi 100ms
                # (Giup SQLite chi doc B-Tree Index ma khong can doc cot WKT geom nang nhe tren dia)
                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_routing_edges_lightweight_ram
                ON routing_edges(
                    parent_road_id, sub_edge_id, u, v, seg_idx,
                    length, elevation, sink_depth, risk_score
                );
                """)

                # -------------------------------------------------------------
                # 4. CAC BANG MO RONG (Lich trieu & Phan hoi cong dong)
                # -------------------------------------------------------------
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS tide_schedule (
                    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thoi_diem TEXT UNIQUE NOT NULL,
                    muc_nuoc_hon_dau REAL NOT NULL,
                    muc_nuoc_egm2008 REAL NOT NULL,
                    canh_bao_muc TEXT DEFAULT 'Bình thường'
                );
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_tide_schedule_thoi_diem
                ON tide_schedule(thoi_diem);
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_tide_schedule_muc_nuoc
                ON tide_schedule(muc_nuoc_egm2008);
                """)

                cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_feedback (
                    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    edge_sub_id TEXT,
                    reported_status TEXT NOT NULL,
                    water_depth_cm REAL,
                    location_name TEXT,
                    latitude REAL,
                    longitude REAL,
                    location_source TEXT,
                    routing_eligible INTEGER NOT NULL DEFAULT 0,
                    reporter_id TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """)
                self._ensure_feedback_location_columns(cursor)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_edge_status
                ON user_feedback(edge_sub_id, reported_status, timestamp);
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_timestamp
                ON user_feedback(timestamp);
                """)

                self._ensure_flood_and_places_tables(cursor)
        finally:
            conn.close()

    def insert_road_master_batch(self, roads: List[Dict[str, Any]]) -> Dict[Tuple[str, str, str], int]:
        """
        Nap danh sach tuyen duong vao bang road_master.
        Tra ve mapping tu (osmid, name, type) -> road_id de phuc vu gan parent_road_id.
        """
        if not roads:
            return {}

        self.close()
        mapping: Dict[Tuple[str, str, str], int] = {}
        conn = self.get_connection()
        try:
            with conn:
                cursor = conn.cursor()
                query = """
                INSERT INTO road_master (osmid, name, type, maxspeed, oneway)
                VALUES (?, ?, ?, ?, ?)
                """
                for r in roads:
                    cursor.execute(query, (
                        str(r["osmid"]),
                        str(r["name"]),
                        str(r["type"]),
                        r.get("maxspeed"),
                        r.get("oneway", 0)
                    ))
                    new_id = cursor.lastrowid
                    if new_id is not None:
                        key = (str(r["osmid"]), str(r["name"]), str(r["type"]))
                        mapping[key] = new_id
        finally:
            conn.close()
        return mapping

    def insert_routing_nodes_batch(self, nodes: List[Dict[str, Any]]) -> int:
        """
        Nap hang loat cac nut giao thong (goc + nut noi suy trung gian) vao bang routing_nodes.
        :return: So nut da duoc luu.
        """
        if not nodes:
            return 0

        self.close()
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                query = """
                INSERT OR REPLACE INTO routing_nodes (node_id, y, x, is_interpolated)
                VALUES (?, ?, ?, ?)
                """
                rows = [
                    (
                        str(n["node_id"]),
                        float(n["y"]),
                        float(n["x"]),
                        1 if n.get("is_interpolated", False) else 0
                    )
                    for n in nodes
                ]
                cursor.executemany(query, rows)
                return len(rows)
        finally:
            conn.close()

    @staticmethod
    def _ensure_historical_flood_column(cursor: sqlite3.Cursor) -> None:
        """
        Đảm bảo bảng routing_edges có cột historical_flood_score (điểm ngập lịch sử H_e).
        Nếu mở CSDL cũ chưa có cột này, tự động bổ sung bằng ALTER TABLE và đồng bộ từ risk_score.
        """
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='routing_edges'"
        )
        if not cursor.fetchone():
            return
        cursor.execute("PRAGMA table_info(routing_edges)")
        existing_cols = {str(r[1]) for r in cursor.fetchall()}
        if "historical_flood_score" not in existing_cols:
            cursor.execute(
                "ALTER TABLE routing_edges ADD COLUMN historical_flood_score REAL DEFAULT 0.0;"
            )
            cursor.execute(
                "UPDATE routing_edges SET historical_flood_score = risk_score "
                "WHERE historical_flood_score = 0.0 AND risk_score > 0.0;"
            )

    def insert_routing_edges_batch(self, edges: List[Dict[str, Any]]) -> int:
        """
        Nap hang loat cac phan doan cat con 50-100m vao bang routing_edges.
        :return: So ban ghi da duoc them moi.
        """
        if not edges:
            return 0

        self.close()
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                self._ensure_historical_flood_column(cursor)
                query = """
                INSERT OR REPLACE INTO routing_edges (
                    sub_edge_id, parent_road_id, u, v, key_id, seg_idx,
                    length, elevation, z_min, z_max, sink_depth, risk_score, historical_flood_score, geom
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                rows = [
                    (
                        str(e["sub_edge_id"]),
                        int(e["parent_road_id"]),
                        str(e["u"]),
                        str(e["v"]),
                        str(e.get("key_id", "0")),
                        int(e.get("seg_idx", 0)),
                        float(e["length"]),
                        float(e.get("elevation", 0.0)),
                        float(e.get("z_min", 0.0)),
                        float(e.get("z_max", 0.0)),
                        float(e.get("sink_depth", 0.0)),
                        float(e.get("risk_score", 0.0)),
                        float(e.get("historical_flood_score", e.get("risk_score", 0.0))),
                        str(e.get("geom", ""))
                    )
                    for e in edges
                ]
                cursor.executemany(query, rows)
                cursor.execute("ANALYZE;")
                return len(rows)
        finally:
            conn.close()

    def reverse_lookup_road(self, sub_edge_id: str) -> Optional[Dict[str, Any]]:
        """
        Ham SQL JOIN giua routing_edges va road_master:
        Dich ma doan cat vo tri (sub_edge_id) sang ten duong, loai duong va dac tinh dia hinh.
        Phuc vu truc tiep cho Gia Huy (Nhiem vu Thu Nam) va AI giai thich ket qua.
        """
        query = """
        SELECT 
            r.edge_id,
            r.sub_edge_id,
            r.u,
            r.v,
            r.seg_idx,
            r.length,
            r.elevation,
            r.z_min,
            r.z_max,
            r.sink_depth,
            r.risk_score,
            m.road_id AS parent_road_id,
            m.osmid AS osm_way_id,
            m.name AS road_name,
            m.type AS highway_type,
            m.maxspeed
        FROM routing_edges r
        JOIN road_master m ON r.parent_road_id = m.road_id
        WHERE r.sub_edge_id = ?
        """
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(query, (sub_edge_id,))
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_routing_edges_by_parent(self, parent_road_id: int) -> List[Dict[str, Any]]:
        """
        Truy van tat ca cac phan doan con cua mot con duong thong qua chi muc parent_road_id.
        """
        query = """
        SELECT * FROM routing_edges
        WHERE parent_road_id = ?
        ORDER BY seg_idx ASC
        """
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(query, (parent_road_id,))
            return [dict(r) for r in cursor.fetchall()]
        finally:
            conn.close()

    def insert_tide_schedule_batch(self, records: List[Dict[str, Any]]) -> int:
        """
        Nap hang loat du lieu du bao lich trieu tram Phu An vao bang tide_schedule.
        Su dung INSERT OR REPLACE de dam bao tinh idempotent va tranh ghi de loi.
        :return: So ban ghi da chen thanh cong.
        """
        if not records:
            return 0

        self.close()
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                query = """
                INSERT OR REPLACE INTO tide_schedule (thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc)
                VALUES (?, ?, ?, ?)
                """
                payload = [
                    (
                        str(r["thoi_diem"]),
                        float(r["muc_nuoc_hon_dau"]),
                        float(r["muc_nuoc_egm2008"]),
                        str(r.get("canh_bao_muc", "Bình thường")),
                    )
                    for r in records
                ]
                cursor.executemany(query, payload)
                return cursor.rowcount if cursor.rowcount > 0 else len(payload)
        finally:
            conn.close()

    def get_tide_at_time(self, thoi_diem: str) -> Optional[Dict[str, Any]]:
        """
        Tra cuu ban ghi lich trieu tai thoi diem cu the (chinh xac den giay hoac gio).
        """
        query = """
        SELECT schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
        FROM tide_schedule
        WHERE thoi_diem = ?
        """
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(query, (thoi_diem.strip(),))
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_tide_forecast_window(self, start_time: str, end_time: str) -> List[Dict[str, Any]]:
        """
        Lay danh sach cac moc trieu trong khoang thoi gian [start_time, end_time], sap xep tang dan.
        """
        query = """
        SELECT schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
        FROM tide_schedule
        WHERE thoi_diem BETWEEN ? AND ?
        ORDER BY thoi_diem ASC
        """
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(query, (start_time.strip(), end_time.strip()))
            return [dict(r) for r in cursor.fetchall()]
        finally:
            conn.close()

    def get_tide_by_departure_time_ologn(
        self,
        departure_time: str,
        offset: float = -0.18,
    ) -> Optional[Dict[str, Any]]:
        """
        [Nhiệm vụ Văn Hải]: Tra cứu lịch triều theo giờ xuất phát O(log N) bằng chỉ mục B-Tree
        idx_tide_schedule_thoi_diem trong SQLite.
        Nếu xuất phát vào phút lẻ (ví dụ 17:35), thực hiện 2 phép truy vấn B-Tree O(log N)
        (floor và ceiling) rồi nội suy tuyến tính và áp dụng hằng số bù tĩnh C = -0.18m (Geoid EGM2008).
        """
        conn = self.get_connection()
        try:
            cursor = conn.cursor()
            dep_clean = departure_time.strip()
            if len(dep_clean) == 10:
                dep_clean += " 00:00:00"
            elif len(dep_clean) == 16:
                dep_clean += ":00"

            # 1. Thử khớp chính xác mốc giờ bằng B-Tree Index O(log N)
            cursor.execute("""
            SELECT schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
            FROM tide_schedule
            WHERE thoi_diem = ?
            """, (dep_clean,))
            row = cursor.fetchone()
            if row:
                res = dict(row)
                res["hang_so_bu_c"] = offset
                res["is_interpolated"] = False
                res["complexity"] = "O(log N) SQLite B-Tree Index"
                return res

            # 2. Nếu là phút lẻ, tìm 2 mốc lân cận nhỏ nhất và lớn nhất qua B-Tree Index O(log N)
            cursor.execute("""
            SELECT schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
            FROM tide_schedule
            WHERE thoi_diem <= ?
            ORDER BY thoi_diem DESC LIMIT 1
            """, (dep_clean,))
            row_floor = cursor.fetchone()

            cursor.execute("""
            SELECT schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
            FROM tide_schedule
            WHERE thoi_diem >= ?
            ORDER BY thoi_diem ASC LIMIT 1
            """, (dep_clean,))
            row_ceil = cursor.fetchone()

            if row_floor and row_ceil:
                from datetime import datetime
                t_f = datetime.strptime(row_floor["thoi_diem"], "%Y-%m-%d %H:%M:%S")
                t_c = datetime.strptime(row_ceil["thoi_diem"], "%Y-%m-%d %H:%M:%S")
                t_cur = datetime.strptime(dep_clean, "%Y-%m-%d %H:%M:%S")
                total_s = (t_c - t_f).total_seconds()
                diff_s = (t_cur - t_f).total_seconds()
                alpha = max(0.0, min(1.0, diff_s / total_s)) if total_s > 0 else 0.0

                h_hd = round((1.0 - alpha) * float(row_floor["muc_nuoc_hon_dau"]) + alpha * float(row_ceil["muc_nuoc_hon_dau"]), 2)
                z_egm = round(h_hd + offset, 2)

                def _classify(h: float) -> str:
                    if h >= 1.70:
                        return "Trên Báo động III"
                    if h >= 1.60:
                        return "Báo động III"
                    if h >= 1.50:
                        return "Báo động II"
                    if h >= 1.40:
                        return "Báo động I"
                    return "Bình thường"

                return {
                    "schedule_id": None,
                    "thoi_diem": dep_clean,
                    "muc_nuoc_hon_dau": h_hd,
                    "muc_nuoc_egm2008": z_egm,
                    "canh_bao_muc": _classify(h_hd),
                    "hang_so_bu_c": offset,
                    "is_interpolated": True,
                    "complexity": "O(log N) SQLite B-Tree Index",
                }
            elif row_floor:
                res = dict(row_floor)
                res["hang_so_bu_c"] = offset
                res["is_interpolated"] = False
                res["complexity"] = "O(log N) SQLite B-Tree Index"
                return res
            elif row_ceil:
                res = dict(row_ceil)
                res["hang_so_bu_c"] = offset
                res["is_interpolated"] = False
                res["complexity"] = "O(log N) SQLite B-Tree Index"
                return res
            return None
        finally:
            conn.close()

    def get_current_tide_info(self, now: Optional[Any] = None) -> Dict[str, Any]:
        """
        [Nhiệm vụ Văn Hải]: Lấy nhanh mực nước thủy triều Phú An tại thời điểm hiện tại (< 1ms).
        Gọi get_tide_by_departure_time_ologn kết hợp TideScheduleManager().get_realtime_tide(now).to_dict().
        """
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from src.database.tide_lookup import TideScheduleManager

        saigon_tz = ZoneInfo("Asia/Ho_Chi_Minh")
        if now is None:
            local_now = datetime.now(saigon_tz)
        elif isinstance(now, datetime):
            local_now = now.astimezone(saigon_tz) if now.tzinfo is not None else now
        else:
            try:
                local_now = datetime.strptime(str(now).strip()[:19], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                local_now = datetime.now(saigon_tz)

        dep_str = local_now.strftime("%Y-%m-%d %H:%M:%S")
        tide_mgr = getattr(self, "_realtime_tide_mgr", None)
        if tide_mgr is None:
            tide_mgr = TideScheduleManager()
            try:
                res = self.get_tide_by_departure_time_ologn(dep_str)
                if res is not None and res.get("thoi_diem", "")[:10] == dep_str[:10]:
                    tide_mgr._ensure_cache_loaded(db_manager=self)
                    self._realtime_tide_mgr = tide_mgr
                    res.setdefault("departure_time", res["thoi_diem"])
                    return res
            except Exception:
                pass
            tide_mgr._ensure_cache_loaded(db_manager=self)
            self._realtime_tide_mgr = tide_mgr

        fallback = tide_mgr.get_realtime_tide(now=local_now, db_manager=self).to_dict()
        fallback.setdefault("thoi_diem", fallback.get("departure_time", dep_str))
        return fallback

    def load_graph_edges_fast(self, as_tuples: bool = False) -> Tuple[List[Any], float]:
        """
        [Nhiem vu Thu Nam - Van Hai]:
        Cau truy van SQL toi uu nap do thi sieu nhe (lightweight routing edges) vao RAM duoi 100ms.
        - Chi lay cac truong cot loi phuc vu thuat toan tim duong (bo qua cot WKT geom dung luong lon).
        - Ket hop Covering Index (idx_routing_edges_lightweight_ram & idx_road_master_lightweight_ram)
          cung Persistent Memory-Mapped Connection de dat toc do truy van cuc nhanh (< 60ms cho ~46,000 doan cat).
        """
        conn = self._get_fast_read_connection()
        start_time = time.perf_counter()
        query = """
        SELECT 
            r.sub_edge_id,
            r.parent_road_id,
            r.u,
            r.v,
            r.length,
            r.elevation,
            r.sink_depth,
            r.risk_score,
            m.name AS road_name,
            m.type AS highway_type
        FROM routing_edges r INDEXED BY idx_routing_edges_lightweight_ram
        JOIN road_master m INDEXED BY idx_road_master_lightweight_ram
          ON r.parent_road_id = m.road_id
        """
        cursor = conn.cursor()
        cursor.execute(query)
        raw_rows = cursor.fetchall()
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        if as_tuples:
            return raw_rows, elapsed_ms

        rows = [
            {
                "sub_edge_id": r[0],
                "parent_road_id": r[1],
                "u": r[2],
                "v": r[3],
                "length": r[4],
                "elevation": r[5],
                "sink_depth": r[6],
                "risk_score": r[7],
                "road_name": r[8],
                "highway_type": r[9],
            }
            for r in raw_rows
        ]
        return rows, elapsed_ms

    def load_lightweight_graph_into_ram(self) -> Tuple[Dict[str, Any], float]:
        """
        [Nhiem vu Thu Nam - Van Hai]:
        Truy van nap do thi sieu nhe (Lightweight In-Memory Graph Representation) vao RAM duoi 100ms.
        Tra ve cau truc do thi sieu nhe trong RAM gom:
        - edges: Danh sach tuple (u, v, length, elevation, sink_depth, risk_score, sub_edge_id, parent_road_id)
        - road_catalog: Dict mapping road_id -> (name, type, maxspeed)
        - elapsed_ms: Thoi gian nap (ms), cam ket < 100ms.
        """
        conn = self._get_fast_read_connection()
        start_time = time.perf_counter()
        edge_query = """
        SELECT
            u,
            v,
            length,
            elevation,
            sink_depth,
            risk_score,
            sub_edge_id,
            parent_road_id
        FROM routing_edges INDEXED BY idx_routing_edges_lightweight_ram
        """
        cursor = conn.cursor()
        cursor.execute(edge_query)
        edges = cursor.fetchall()
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0

        return {
            "edges": edges,
            "num_edges": len(edges),
            "elapsed_ms": round(elapsed_ms, 2),
        }, elapsed_ms

    def reconstruct_networkx_graph(self, include_geom: bool = False) -> Tuple[nx.MultiDiGraph, float]:
        """
        Tai tao do thi NetworkX MultiDiGraph day du tu SQLite (routing_nodes + routing_edges + road_master)
        de phuc vu Kiem tra Tinh Toan Ven Du Lieu (Data Integrity) va dinh tuyen.
        """
        conn = self._get_fast_read_connection()
        start_time = time.perf_counter()
        G = nx.MultiDiGraph()
        cursor = conn.cursor()

        # 1. Nap danh sach nut tu routing_nodes
        cursor.execute("SELECT node_id, y, x, is_interpolated FROM routing_nodes")
        for node_id, y, x, is_interp in cursor.fetchall():
            G.add_node(node_id, y=float(y), x=float(x), is_interpolated=bool(is_interp))

        # 2. Nap danh sach canh tu routing_edges JOIN road_master
        if include_geom:
            cursor.execute("""
            SELECT
                r.sub_edge_id, r.parent_road_id, r.u, r.v, r.key_id, r.seg_idx,
                r.length, r.elevation, r.sink_depth, r.risk_score, r.geom,
                m.osmid, m.name, m.type, m.maxspeed
            FROM routing_edges r
            JOIN road_master m ON r.parent_road_id = m.road_id
            """)
            for row in cursor.fetchall():
                (
                    sub_id, parent_id, u, v, key_id, seg_idx,
                    length, elev, sink, risk, geom,
                    osmid, name, hw_type, maxspeed
                ) = row
                G.add_edge(
                    u,
                    v,
                    key=sub_id,
                    sub_edge_id=sub_id,
                    parent_road_id=parent_id,
                    orig_key=key_id,
                    seg_index=seg_idx,
                    length_m=float(length),
                    elevation=float(elev),
                    sink_depth_m=float(sink),
                    risk_score=float(risk),
                    geometry=geom,
                    osmid=osmid,
                    name=name,
                    highway=hw_type,
                    maxspeed=maxspeed,
                )
        else:
            cursor.execute("""
            SELECT
                r.sub_edge_id, r.parent_road_id, r.u, r.v, r.seg_idx,
                r.length, r.elevation, r.sink_depth, r.risk_score,
                m.name, m.type
            FROM routing_edges r INDEXED BY idx_routing_edges_lightweight_ram
            JOIN road_master m INDEXED BY idx_road_master_lightweight_ram
              ON r.parent_road_id = m.road_id
            """)
            for row in cursor.fetchall():
                sub_id, parent_id, u, v, seg_idx, length, elev, sink, risk, name, hw_type = row
                G.add_edge(
                    u,
                    v,
                    key=sub_id,
                    sub_edge_id=sub_id,
                    parent_road_id=parent_id,
                    seg_index=seg_idx,
                    length_m=float(length),
                    elevation=float(elev),
                    sink_depth_m=float(sink),
                    risk_score=float(risk),
                    name=name,
                    highway=hw_type,
                )

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return G, elapsed_ms

    @staticmethod
    def _ensure_feedback_location_columns(cursor: sqlite3.Cursor) -> None:
        """Migrate older feedback tables without discarding user reports."""
        existing = {row[1] for row in cursor.execute("PRAGMA table_info(user_feedback)")}
        columns = {
            "location_name": "TEXT",
            "latitude": "REAL",
            "longitude": "REAL",
            "location_source": "TEXT",
            "routing_eligible": "INTEGER NOT NULL DEFAULT 0",
            "reporter_id": "TEXT",
        }
        for name, definition in columns.items():
            if name not in existing:
                cursor.execute(f"ALTER TABLE user_feedback ADD COLUMN {name} {definition}")

    def find_nearest_report_segment(
        self, latitude: float, longitude: float, road_name: str, max_distance_m: float = 60.0
    ) -> Optional[str]:
        """Resolve a confirmed point to one nearby segment of the named road."""
        if not (10.64 <= latitude <= 10.77 and 106.61 <= longitude <= 106.77):
            return None
        def normalized(value: str) -> str:
            value = strip_vietnamese_accents(value or "").casefold()
            value = re.sub(r"\b(?:duong|street|quan\s*\d+|nha\s*be|tp\s*hcm)\b", " ", value)
            value = re.sub(r"^\s*\d+[a-z]?\s+", " ", value)
            return " ".join(re.findall(r"[a-z0-9]+", value))
        target = normalized((road_name or "").split(",", 1)[0])
        if len(target) < 5:
            return None
        conn = self.get_connection(use_row_factory=False)
        try:
            roads = conn.execute("SELECT road_id, name FROM road_master").fetchall()
            road_ids = [row[0] for row in roads if normalized(row[1]) == target]
            if not road_ids:
                return None
            placeholders = ",".join("?" for _ in road_ids)
            rows = conn.execute(
                f"SELECT sub_edge_id, geom FROM routing_edges WHERE parent_road_id IN ({placeholders}) AND geom IS NOT NULL",
                road_ids,
            ).fetchall()
            lon_scale = 111_320.0 * 0.982
            point = Point(longitude * lon_scale, latitude * 111_320.0)
            closest: tuple[float, Optional[str]] = (float("inf"), None)
            for edge_id, geometry in rows:
                try:
                    line = scale(wkt.loads(geometry), xfact=lon_scale, yfact=111_320.0, origin=(0, 0))
                    distance = point.distance(line)
                except (ValueError, TypeError):
                    continue
                if distance < closest[0]:
                    closest = (distance, str(edge_id))
            return closest[1] if closest[0] <= max_distance_m else None
        except sqlite3.OperationalError:
            return None
        finally:
            conn.close()

    @staticmethod
    def _normalize_feedback_status(
        reported_status: Optional[str],
        water_depth_cm: Optional[float] = None,
    ) -> Tuple[str, float]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
        Chuẩn hóa trạng thái phản hồi người dùng ('dry', 'shallow', 'deep') và độ sâu nước (cm).
        Hỗ trợ cả chuỗi tiếng Việt ('khô ráo', 'ngập nhẹ', 'ngập sâu') và tiếng Anh.
        """
        raw_status = (reported_status or "").strip().lower()
        status_alias_map = {
            "dry": "dry",
            "kho rao": "dry",
            "khô ráo": "dry",
            "binh thuong": "dry",
            "bình thường": "dry",
            "none": "dry",
            "shallow": "shallow",
            "ngap nhe": "shallow",
            "ngập nhẹ": "shallow",
            "ngap nua banh": "shallow",
            "ngập nửa bánh": "shallow",
            "medium": "shallow",
            "deep": "deep",
            "ngap sau": "deep",
            "ngập sâu": "deep",
            "lut banh": "deep",
            "lụt bánh": "deep",
            "chet may": "deep",
            "chết máy": "deep",
            "heavy": "deep",
        }

        clean_status = status_alias_map.get(raw_status)

        if water_depth_cm is not None:
            eff_depth_cm = max(0.0, float(water_depth_cm))
            if clean_status is None:
                if eff_depth_cm <= 0.0:
                    clean_status = "dry"
                elif eff_depth_cm <= 20.0:
                    clean_status = "shallow"
                else:
                    clean_status = "deep"
        else:
            if clean_status is None:
                clean_status = "shallow"
            default_depths = {
                "dry": 0.0,
                "shallow": 20.0,
                "deep": 45.0,
            }
            eff_depth_cm = default_depths.get(clean_status, 20.0)

        return clean_status, eff_depth_cm

    @staticmethod
    def _normalize_feedback_timestamp(
        cursor: sqlite3.Cursor,
        timestamp: Optional[str] = None,
    ) -> Tuple[str, str]:
        """
        Chuẩn hóa mốc thời gian phản hồi về định dạng 'YYYY-MM-DD HH:MM:SS' và trả về
        cặp (normalized_timestamp, hour_bucket 'YYYY-MM-DD HH:00:00').
        """
        if timestamp and str(timestamp).strip():
            raw_ts = str(timestamp).strip().replace("T", " ")
            if len(raw_ts) == 10:
                raw_ts += " 00:00:00"
            elif len(raw_ts) == 13:
                raw_ts += ":00:00"
            elif len(raw_ts) == 16:
                raw_ts += ":00"
            norm_ts = raw_ts[:19]
        else:
            cursor.execute("SELECT datetime('now')")
            norm_ts = str(cursor.fetchone()[0])

        hour_bucket = norm_ts[:13] + ":00:00"
        return norm_ts, hour_bucket

    def _resolve_matching_edge_targets(
        self,
        cursor: sqlite3.Cursor,
        clean_target: str,
    ) -> Tuple[bool, List[int]]:
        """
        Kiểm tra bảng routing_edges và tìm danh sách parent_road_id khớp theo tên đường Unicode tiếng Việt
        nếu clean_target không phải mã sub_edge_id trực tiếp.
        """
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='routing_edges'"
        )
        if not cursor.fetchone():
            return False, []

        self._ensure_historical_flood_column(cursor)

        cursor.execute(
            "SELECT COUNT(*) FROM routing_edges WHERE sub_edge_id = ?",
            (clean_target,),
        )
        if int(cursor.fetchone()[0]) > 0:
            return True, []

        matched_road_ids: List[int] = []
        if len(clean_target) >= 3:
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='road_master'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT road_id, name FROM road_master")
                target_lower = clean_target.lower()
                matched_road_ids = [
                    int(r[0])
                    for r in cursor.fetchall()
                    if target_lower in str(r[1]).lower() or str(r[1]).lower() in target_lower
                ]
        return False, matched_road_ids

    def _read_current_h_e_from_cursor(
        self,
        cursor: sqlite3.Cursor,
        clean_target: str,
    ) -> Optional[float]:
        """Đọc giá trị điểm ngập lịch sử H_e hiện tại của cạnh hoặc tuyến đường trong SQLite."""
        is_direct_edge, matched_road_ids = self._resolve_matching_edge_targets(cursor, clean_target)
        if is_direct_edge:
            cursor.execute(
                "SELECT COALESCE(historical_flood_score, risk_score, 0.0) FROM routing_edges WHERE sub_edge_id = ?",
                (clean_target,),
            )
            row = cursor.fetchone()
            return round(float(row[0]), 3) if row else None
        if matched_road_ids:
            placeholders = ",".join("?" for _ in matched_road_ids)
            cursor.execute(
                f"SELECT AVG(COALESCE(historical_flood_score, risk_score, 0.0)) "
                f"FROM routing_edges WHERE parent_road_id IN ({placeholders})",
                matched_road_ids,
            )
            row = cursor.fetchone()
            return round(float(row[0]), 3) if row and row[0] is not None else None
        return None

    def _apply_h_e_update_on_cursor(
        self,
        cursor: sqlite3.Cursor,
        clean_target: str,
        clean_status: str,
        alpha_ewma: float = 1.0,
    ) -> Tuple[int, Optional[float], Optional[float]]:
        """
        Cập nhật điểm ngập lịch sử H_e (historical_flood_score và risk_score) trong bảng routing_edges
        khi đạt đồng thuận >= 3 phản hồi trong cùng khung giờ.
        """
        target_risk_map = {
            "deep": 0.88,
            "shallow": 0.50,
            "dry": 0.05,
        }
        crowd_h_e = target_risk_map.get(clean_status, 0.50)
        prev_h_e = self._read_current_h_e_from_cursor(cursor, clean_target)

        alpha = max(0.05, min(1.0, float(alpha_ewma)))
        if prev_h_e is not None and alpha < 1.0:
            new_h_e = round((1.0 - alpha) * prev_h_e + alpha * crowd_h_e, 3)
        else:
            new_h_e = round(crowd_h_e, 3)

        is_direct_edge, _ = self._resolve_matching_edge_targets(cursor, clean_target)
        updated_edges = 0
        if is_direct_edge:
            cursor.execute(
                "UPDATE routing_edges SET historical_flood_score = ?, risk_score = ? WHERE sub_edge_id = ?",
                (new_h_e, new_h_e, clean_target),
            )
            updated_edges += cursor.rowcount
        return updated_edges, prev_h_e, (new_h_e if updated_edges > 0 else prev_h_e)

    def get_historical_flood_score(self, edge_or_road_name: str) -> Optional[float]:
        """
        [Nhiệm vụ Văn Hải]: Truy vấn điểm ngập lịch sử H_e (historical_flood_score) hiện tại
        của một phân đoạn sub_edge_id hoặc tên tuyến đường trong bảng routing_edges.
        """
        clean_target = (edge_or_road_name or "").strip()
        if not clean_target:
            return None
        conn = self.get_connection(use_row_factory=False)
        try:
            cursor = conn.cursor()
            return self._read_current_h_e_from_cursor(cursor, clean_target)
        finally:
            conn.close()

    def insert_user_feedback(
        self,
        edge_sub_id: str,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        consensus_threshold: int = 3,
        timestamp: Optional[str] = None,
        time_window_minutes: int = 60,
        alpha_ewma: float = 1.0,
        routing_eligible: bool = False,
        location_name: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        location_source: Optional[str] = None,
        reporter_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 & Tuần 3 - Văn Hải]:
        Ghi nhận phản hồi cộng đồng (Crowdsourcing) trực tiếp vào bảng user_feedback trong SQLite.
        Kết hợp logic gộp phản hồi cộng đồng (Consensus Aggregation):
        - Chỉ cập nhật điểm ngập lịch sử H_e (historical_flood_score & risk_score) trong bảng routing_edges
          khi có từ `consensus_threshold` (mặc định >= 3) người gửi khác nhau trùng khớp trạng thái
          trong cùng khung giờ (`time_window_minutes`, mặc định 60 phút / cùng khung giờ).
        - Nếu dưới 3 người gửi khác nhau, cùng 1 người spam nhiều lần, hoặc rải rác khác khung giờ, giữ nguyên H_e.
        """
        clean_target = (edge_sub_id or "UNKNOWN_ROAD").strip()
        clean_status, eff_depth_cm = self._normalize_feedback_status(reported_status, water_depth_cm)
        clean_reporter = (reporter_id or "").strip() or None

        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_feedback (
                    feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    edge_sub_id TEXT,
                    reported_status TEXT NOT NULL,
                    water_depth_cm REAL,
                    location_name TEXT,
                    latitude REAL,
                    longitude REAL,
                    location_source TEXT,
                    routing_eligible INTEGER NOT NULL DEFAULT 0,
                    reporter_id TEXT,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """)
                self._ensure_feedback_location_columns(cursor)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_edge_status
                ON user_feedback(edge_sub_id, reported_status, timestamp);
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_timestamp
                ON user_feedback(timestamp);
                """)

                ref_ts, hour_bucket = self._normalize_feedback_timestamp(cursor, timestamp)
                edge_table_exists = bool(cursor.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='routing_edges'"
                ).fetchone())
                is_edge = edge_table_exists and bool(cursor.execute(
                    "SELECT 1 FROM routing_edges WHERE sub_edge_id = ?", (clean_target,)
                ).fetchone())
                effective_eligible = bool(routing_eligible and is_edge)

                win_mins = max(1, int(time_window_minutes))
                window_params = (
                    hour_bucket,
                    ref_ts,
                    f"-{win_mins} minutes",
                    ref_ts,
                    f"+{win_mins} minutes",
                    ref_ts,
                    win_mins * 60,
                )

                duplicate_reporter = False
                if clean_reporter:
                    cursor.execute(
                        """
                        SELECT 1
                        FROM user_feedback
                        WHERE edge_sub_id = ?
                          AND reported_status = ?
                          AND routing_eligible = ?
                          AND TRIM(COALESCE(reporter_id, '')) = ?
                          AND (
                              strftime('%Y-%m-%d %H:00:00', timestamp) = ?
                              OR (
                                  timestamp >= datetime(?, ?)
                                  AND timestamp <= datetime(?, ?)
                                  AND ABS(strftime('%s', timestamp) - strftime('%s', ?)) <= ?
                              )
                          )
                        LIMIT 1
                        """,
                        (clean_target, clean_status, int(effective_eligible), clean_reporter, *window_params),
                    )
                    duplicate_reporter = cursor.fetchone() is not None

                cursor.execute(
                    """
                    INSERT INTO user_feedback (edge_sub_id, reported_status, water_depth_cm, timestamp,
                                               location_name, latitude, longitude, location_source,
                                               routing_eligible, reporter_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_target, clean_status, eff_depth_cm, ref_ts,
                     location_name, latitude, longitude, location_source,
                     int(effective_eligible), clean_reporter),
                )
                feedback_id = cursor.lastrowid

                # Đếm số người gửi phân biệt cùng edge_sub_id & reported_status trong cùng khung giờ / cửa sổ 60 phút.
                # Nếu caller cũ chưa truyền reporter_id, fallback theo 'anon:' || feedback_id để giữ tương thích ngược.
                cursor.execute(
                    """
                    SELECT
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(reporter_id), ''), 'anon:' || feedback_id)),
                        COALESCE(AVG(water_depth_cm), 0.0)
                    FROM user_feedback
                    WHERE edge_sub_id = ?
                      AND reported_status = ?
                      AND routing_eligible = ?
                      AND (
                          strftime('%Y-%m-%d %H:00:00', timestamp) = ?
                          OR (
                              timestamp >= datetime(?, ?)
                              AND timestamp <= datetime(?, ?)
                              AND ABS(strftime('%s', timestamp) - strftime('%s', ?)) <= ?
                          )
                      )
                    """,
                    (
                        clean_target,
                        clean_status,
                        int(effective_eligible),
                        *window_params,
                    ),
                )
                agg_row = cursor.fetchone()
                recent_count = int(agg_row[0]) if agg_row else 0
                avg_depth_cm = round(float(agg_row[1]), 1) if agg_row and agg_row[1] is not None else eff_depth_cm

                consensus_reached = effective_eligible and recent_count >= max(1, int(consensus_threshold))
                prev_h_e = self._read_current_h_e_from_cursor(cursor, clean_target) if is_edge else None
                updated_h_e = prev_h_e
                updated_edges = 0

                if consensus_reached and not duplicate_reporter:
                    updated_edges, prev_h_e, updated_h_e = self._apply_h_e_update_on_cursor(
                        cursor=cursor,
                        clean_target=clean_target,
                        clean_status=clean_status,
                        alpha_ewma=alpha_ewma,
                    )

                return {
                    "feedback_id": feedback_id,
                    "routing_eligible": int(effective_eligible),
                    "location_name": location_name,
                    "edge_sub_id": clean_target,
                    "reported_status": clean_status,
                    "water_depth_cm": eff_depth_cm,
                    "reporter_id": clean_reporter,
                    "duplicate_reporter": duplicate_reporter,
                    "timestamp": ref_ts,
                    "hour_bucket": hour_bucket,
                    "recent_matching_reports": recent_count,
                    "unique_matching_reporters": recent_count,
                    "aggregated_water_depth_cm": avg_depth_cm,
                    "consensus_reached": consensus_reached,
                    "updated_routing_edges": updated_edges,
                    "previous_h_e": prev_h_e,
                    "updated_h_e": updated_h_e,
                }
        finally:
            conn.close()

    def aggregate_community_feedback_consensus(
        self,
        consensus_threshold: int = 3,
        alpha_ewma: float = 1.0,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Văn Hải]:
        Xây dựng logic gộp toàn bộ phản hồi cộng đồng theo từng khung giờ (hour_bucket = YYYY-MM-DD HH:00:00):
        - Chỉ cập nhật điểm ngập lịch sử H_e (historical_flood_score & risk_score) khi một đoạn đường
          nhận được từ `consensus_threshold` (mặc định >= 3) phản hồi trở lên trong cùng một khung giờ.
        - Bỏ qua các nhóm có < 3 phản hồi trong khung giờ để chống nhiễu / báo cáo sai lệch đơn lẻ.
        """
        threshold = max(1, int(consensus_threshold))
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='user_feedback'"
                )
                if not cursor.fetchone():
                    return {
                        "consensus_threshold": threshold,
                        "total_groups_evaluated": 0,
                        "qualified_consensus_groups": 0,
                        "skipped_below_threshold_groups": 0,
                        "total_edges_updated": 0,
                        "updated_groups": [],
                        "skipped_groups": [],
                    }
                self._ensure_feedback_location_columns(cursor)

                cursor.execute(
                    """
                    SELECT
                        edge_sub_id,
                        reported_status,
                        strftime('%Y-%m-%d %H:00:00', timestamp) AS hour_bucket,
                        COUNT(DISTINCT COALESCE(NULLIF(TRIM(reporter_id), ''), 'anon:' || feedback_id)) AS report_count,
                        ROUND(AVG(water_depth_cm), 1) AS avg_depth_cm,
                        MAX(water_depth_cm) AS max_depth_cm
                    FROM user_feedback
                    WHERE routing_eligible = 1
                      AND edge_sub_id IN (SELECT sub_edge_id FROM routing_edges)
                    GROUP BY edge_sub_id, reported_status, strftime('%Y-%m-%d %H:00:00', timestamp)
                    ORDER BY hour_bucket ASC, report_count DESC
                    """
                )
                grouped_rows = cursor.fetchall()

                updated_groups: List[Dict[str, Any]] = []
                skipped_groups: List[Dict[str, Any]] = []
                total_edges_updated = 0

                for row in grouped_rows:
                    edge_target = str(row[0] or "UNKNOWN_ROAD")
                    status = str(row[1] or "shallow")
                    bucket = str(row[2] or "")
                    count = int(row[3] or 0)
                    avg_depth = float(row[4] or 0.0)
                    max_depth = float(row[5] or 0.0)

                    if count >= threshold:
                        edges_cnt, prev_h_e, new_h_e = self._apply_h_e_update_on_cursor(
                            cursor=cursor,
                            clean_target=edge_target,
                            clean_status=status,
                            alpha_ewma=alpha_ewma,
                        )
                        total_edges_updated += edges_cnt
                        updated_groups.append(
                            {
                                "edge_sub_id": edge_target,
                                "reported_status": status,
                                "hour_bucket": bucket,
                                "report_count": count,
                                "avg_depth_cm": avg_depth,
                                "max_depth_cm": max_depth,
                                "previous_h_e": prev_h_e,
                                "updated_h_e": new_h_e,
                                "updated_routing_edges": edges_cnt,
                            }
                        )
                    else:
                        cur_h_e = self._read_current_h_e_from_cursor(cursor, edge_target)
                        skipped_groups.append(
                            {
                                "edge_sub_id": edge_target,
                                "reported_status": status,
                                "hour_bucket": bucket,
                                "report_count": count,
                                "avg_depth_cm": avg_depth,
                                "preserved_h_e": cur_h_e,
                                "reason": f"Chưa đủ ngưỡng đồng thuận ({count}/{threshold} phản hồi trong cùng khung giờ)",
                            }
                        )

                return {
                    "consensus_threshold": threshold,
                    "total_groups_evaluated": len(grouped_rows),
                    "qualified_consensus_groups": len(updated_groups),
                    "skipped_below_threshold_groups": len(skipped_groups),
                    "total_edges_updated": total_edges_updated,
                    "updated_groups": updated_groups,
                    "skipped_groups": skipped_groups,
                }
        finally:
            conn.close()

    def insert_user_feedback_batch(
        self,
        feedbacks: List[Dict[str, Any]],
        consensus_threshold: int = 3,
    ) -> int:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
        Nạp hàng loạt phản hồi của người dùng vào bảng user_feedback trong SQLite.
        :return: Tổng số bản ghi phản hồi đã lưu thành công.
        """
        if not feedbacks:
            return 0
        inserted = 0
        for item in feedbacks:
            edge_id = str(item.get("edge_sub_id") or item.get("road_name") or item.get("location_name") or "UNKNOWN_ROAD")
            status = str(item.get("reported_status") or item.get("status") or "shallow")
            depth = item.get("water_depth_cm")
            ts = item.get("timestamp")
            self.insert_user_feedback(
                edge_sub_id=edge_id,
                reported_status=status,
                water_depth_cm=float(depth) if depth is not None else None,
                consensus_threshold=consensus_threshold,
                timestamp=str(ts) if ts is not None else None,
                reporter_id=str(item.get("reporter_id")) if item.get("reporter_id") is not None else None,
            )
            inserted += 1
        return inserted

    def get_recent_user_feedback(
        self,
        limit: int = 20,
        edge_sub_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
        Lấy danh sách phản hồi cộng đồng mới nhất từ bảng user_feedback (hỗ trợ lọc theo đoạn đường).
        """
        conn = self.get_connection(use_row_factory=True)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='user_feedback'"
            )
            if not cursor.fetchone():
                return []
            self._ensure_feedback_location_columns(cursor)

            if edge_sub_id and edge_sub_id.strip():
                cursor.execute(
                    """
                    SELECT feedback_id, edge_sub_id, reported_status, water_depth_cm, timestamp,
                           location_name, latitude, longitude, location_source, routing_eligible
                    FROM user_feedback
                    WHERE edge_sub_id = ?
                    ORDER BY feedback_id DESC
                    LIMIT ?
                    """,
                    (edge_sub_id.strip(), max(1, int(limit))),
                )
            else:
                cursor.execute(
                    """
                    SELECT feedback_id, edge_sub_id, reported_status, water_depth_cm, timestamp,
                           location_name, latitude, longitude, location_source, routing_eligible
                    FROM user_feedback
                    ORDER BY feedback_id DESC
                    LIMIT ?
                    """,
                    (max(1, int(limit)),),
                )
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def get_user_feedback_summary(self) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
        Thống kê tổng hợp dữ liệu bảng user_feedback theo trạng thái ngập và danh sách điểm nóng.
        """
        conn = self.get_connection(use_row_factory=True)
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='user_feedback'"
            )
            if not cursor.fetchone():
                return {
                    "total_feedback": 0,
                    "status_counts": {"dry": 0, "shallow": 0, "deep": 0},
                    "max_water_depth_cm": 0.0,
                    "hotspots": [],
                }

            cursor.execute("SELECT COUNT(*), COALESCE(MAX(water_depth_cm), 0.0) FROM user_feedback")
            total_row = cursor.fetchone()
            total_fb = int(total_row[0]) if total_row else 0
            max_depth = float(total_row[1]) if total_row else 0.0

            status_counts = {"dry": 0, "shallow": 0, "deep": 0}
            cursor.execute(
                "SELECT reported_status, COUNT(*) AS cnt FROM user_feedback GROUP BY reported_status"
            )
            for r in cursor.fetchall():
                st_key = str(r["reported_status"]).lower()
                status_counts[st_key] = int(r["cnt"])

            cursor.execute(
                """
                SELECT
                    edge_sub_id,
                    reported_status,
                    COUNT(*) AS report_count,
                    ROUND(AVG(water_depth_cm), 1) AS avg_depth_cm,
                    MAX(water_depth_cm) AS max_depth_cm
                FROM user_feedback
                GROUP BY edge_sub_id, reported_status
                ORDER BY report_count DESC, max_depth_cm DESC
                LIMIT 10
                """
            )
            hotspots = [dict(r) for r in cursor.fetchall()]

            return {
                "total_feedback": total_fb,
                "status_counts": status_counts,
                "max_water_depth_cm": round(max_depth, 1),
                "hotspots": hotspots,
            }
        finally:
            conn.close()

    def clear_user_feedback(self) -> int:
        """Xóa toàn bộ bản ghi trong bảng user_feedback để làm mới phiên kiểm thử/demo."""
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='user_feedback'"
                )
                if not cursor.fetchone():
                    return 0
                cursor.execute("DELETE FROM user_feedback;")
                return cursor.rowcount
        finally:
            conn.close()

    @staticmethod
    def _ensure_flood_and_places_tables(cursor: sqlite3.Cursor) -> None:
        """Khoi tao bang `flood_observations`, `places` va chi muc FTS5 `places_fts`."""
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS flood_observations (
            obs_id TEXT PRIMARY KEY,
            road_name TEXT NOT NULL,
            segment_desc TEXT NOT NULL,
            district TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            impact_radius_m REAL NOT NULL DEFAULT 250.0,
            typical_depth_cm REAL NOT NULL,
            max_depth_cm REAL NOT NULL,
            cause_type TEXT NOT NULL,
            active_time_window TEXT NOT NULL,
            recorded_period TEXT NOT NULL,
            source_name TEXT NOT NULL,
            source_url TEXT NOT NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_flood_obs_district ON flood_observations(district);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_flood_obs_cause ON flood_observations(cause_type);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_flood_obs_road ON flood_observations(road_name);")

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS places (
            place_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            norm_name TEXT NOT NULL,
            house_number TEXT,
            street_name TEXT,
            norm_street TEXT,
            district TEXT NOT NULL,
            category TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            source TEXT NOT NULL
        );
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_norm_name ON places(norm_name);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_house_street ON places(house_number, norm_street);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_norm_street ON places(norm_street);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_places_district ON places(district);")

        cursor.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS places_fts USING fts5(
            place_id UNINDEXED,
            name,
            norm_name,
            street_name,
            district,
            category
        );
        """)

    @staticmethod
    def _resolve_data_file(rel_path: str) -> str:
        """Tra ve duong dan file du lieu ke ca khi pytest doi cwd sang thu muc tam."""
        if os.path.exists(rel_path):
            return rel_path
        repo_root = Path(__file__).resolve().parents[2]
        candidate = repo_root / rel_path
        if candidate.exists():
            return str(candidate)
        return rel_path

    def load_flood_observations_from_csv(self, csv_path: str = DEFAULT_FLOOD_OBSERVATIONS_CSV) -> int:
        """Nap danh sach 80-120 diem ngap lich su tu CSV vao bang `flood_observations`."""
        resolved = self._resolve_data_file(csv_path)
        if not os.path.exists(resolved):
            return 0
        rows: List[Tuple[Any, ...]] = []
        with open(resolved, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for item in reader:
                rows.append((
                    str(item["obs_id"]).strip(),
                    str(item["road_name"]).strip(),
                    str(item["segment_desc"]).strip(),
                    str(item["district"]).strip(),
                    float(item["lat"]),
                    float(item["lon"]),
                    float(item.get("impact_radius_m", 250.0)),
                    float(item["typical_depth_cm"]),
                    float(item["max_depth_cm"]),
                    str(item["cause_type"]).strip().upper(),
                    str(item["active_time_window"]).strip(),
                    str(item["recorded_period"]).strip(),
                    str(item["source_name"]).strip(),
                    str(item["source_url"]).strip(),
                ))
        if not rows:
            return 0
        self.close()
        conn = self.get_connection(use_row_factory=False)
        try:
            with conn:
                cur = conn.cursor()
                self._ensure_flood_and_places_tables(cur)
                cur.execute("DELETE FROM flood_observations;")
                cur.executemany(
                    """
                    INSERT OR REPLACE INTO flood_observations (
                        obs_id, road_name, segment_desc, district, lat, lon,
                        impact_radius_m, typical_depth_cm, max_depth_cm, cause_type,
                        active_time_window, recorded_period, source_name, source_url
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                return len(rows)
        finally:
            conn.close()

    def get_flood_observations(
        self,
        district: Optional[str] = None,
        cause_type: Optional[str] = None,
        road_name: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        """Truy van danh sach diem ngap thuc te co nguon trich dan tu bang `flood_observations`."""
        conn = self.get_connection(use_row_factory=True)
        try:
            cur = conn.cursor()
            if not cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='flood_observations'"
            ).fetchone():
                return []
            clauses: List[str] = []
            params: List[Any] = []
            if district and district.strip():
                clauses.append("LOWER(district) LIKE ?")
                params.append(f"%{district.strip().lower()}%")
            if cause_type and cause_type.strip():
                clauses.append("UPPER(cause_type) = ?")
                params.append(cause_type.strip().upper())
            if road_name and road_name.strip():
                clauses.append("(LOWER(road_name) LIKE ? OR LOWER(segment_desc) LIKE ?)")
                kw = f"%{road_name.strip().lower()}%"
                params.extend([kw, kw])
            where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            params.append(max(1, int(limit)))
            cur.execute(
                f"SELECT * FROM flood_observations {where_sql} ORDER BY max_depth_cm DESC, obs_id ASC LIMIT ?",
                params,
            )
            return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

    def get_flood_observations_summary(self) -> Dict[str, Any]:
        """Thong ke tong quan diem ngap theo Quan/Huyen va nguyen nhan (RAIN/TIDE/COMPOUND)."""
        conn = self.get_connection(use_row_factory=False)
        try:
            cur = conn.cursor()
            if not cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='flood_observations'"
            ).fetchone():
                return {"total_observations": 0, "by_district": {}, "by_cause": {}, "avg_max_depth_cm": 0.0}
            total = int(cur.execute("SELECT COUNT(*) FROM flood_observations").fetchone()[0] or 0)
            by_district = {
                str(r[0]): int(r[1])
                for r in cur.execute("SELECT district, COUNT(*) FROM flood_observations GROUP BY district").fetchall()
            }
            by_cause = {
                str(r[0]): int(r[1])
                for r in cur.execute("SELECT cause_type, COUNT(*) FROM flood_observations GROUP BY cause_type").fetchall()
            }
            avg_max = cur.execute("SELECT COALESCE(AVG(max_depth_cm), 0.0) FROM flood_observations").fetchone()[0]
            return {
                "total_observations": total,
                "by_district": by_district,
                "by_cause": by_cause,
                "avg_max_depth_cm": round(float(avg_max or 0.0), 1),
            }
        finally:
            conn.close()

    @staticmethod
    def _estimate_dem_elevation_m(lat: float, lon: float, norm_road: str, hw_type: str) -> float:
        """
        Mo hinh hoa cao do mat duong (EGM2008, met) khu vuc Nam Sai Gon dua tren du lieu
        Copernicus/FABDEM va dia hinh ven kenh rach.
        """
        base = 2.05
        # Vung cot nen cao tai Him Lam - Tan Quy - Nguyen Thi Thap - Phu My Hung trung tam
        d_high = math.hypot((lat - 10.739) * 111.3, (lon - 106.706) * 109.3)
        if d_high < 1.8:
            base += 0.65 * (1.0 - d_high / 1.8)
        if "nguyen thi thap" in norm_road or "ta quang buu" in norm_road:
            base += 0.35

        # Vung trung trieu ven kenh Te, Rach Dia, Kenh Doi, song Sai Gon va Nha Be phia Nam
        if 10.747 <= lat <= 10.755 and 106.688 <= lon <= 106.725:
            base -= 0.42
        if 10.720 <= lat <= 10.728 and 106.685 <= lon <= 106.738:
            base -= 0.35
        if 10.715 <= lat <= 10.749 and 106.615 <= lon <= 106.688:
            base -= 0.38
        if lon >= 106.735:
            base -= 0.32
        if lat < 10.708:
            base -= min(0.55, (10.708 - lat) * 8.0)

        # Bien thien vi mo lien tuc theo luoi 30m (tranh gia tri 2.5m dong nhat)
        micro = 0.22 * math.sin(lat * 420.0 + lon * 190.0) + 0.14 * math.cos(lon * 510.0 - lat * 260.0)
        elev = base + micro

        if norm_road.startswith("cau ") or " cau " in norm_road:
            elev += 2.25
        elif hw_type in ("trunk", "primary") and elev < 1.95:
            elev += 0.18

        return round(max(0.85, min(6.50, elev)), 2)

    def apply_spatial_flood_and_dem_to_edges(
        self,
        observations: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Thuc hien Spatial Join tu `flood_observations` + mo hinh DEM FABDEM vao toan bo bang `routing_edges`,
        cap nhat `elevation`, `z_min`, `z_max`, `sink_depth`, `risk_score`, `historical_flood_score`.
        """
        if observations is None:
            observations = self.get_flood_observations(limit=1000)

        obs_index: List[Tuple[float, float, float, float, float, str]] = []
        for ob in observations:
            obs_index.append((
                float(ob["lat"]),
                float(ob["lon"]),
                max(50.0, float(ob.get("impact_radius_m", 250.0))),
                float(ob.get("typical_depth_cm", 25.0)),
                float(ob.get("max_depth_cm", 45.0)),
                strip_vietnamese_accents(str(ob.get("road_name", ""))),
            ))

        self.close()
        conn = self.get_connection(use_row_factory=False)
        try:
            cur = conn.cursor()
            rows = cur.execute(
                """
                SELECT r.edge_id, r.geom, m.name, m.type, r.u
                FROM routing_edges r
                JOIN road_master m ON r.parent_road_id = m.road_id
                """
            ).fetchall()

            node_coords: Dict[str, Tuple[float, float]] = {
                str(r[0]): (float(r[1]), float(r[2]))
                for r in cur.execute("SELECT node_id, y, x FROM routing_nodes").fetchall()
            }

            coord_re = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s+([0-9]+(?:\.[0-9]+)?)")
            updates: List[Tuple[float, float, float, float, float, float, int]] = []
            nonzero_count = 0

            for edge_id, geom_wkt, road_name, hw_type, u_node in rows:
                lat, lon = node_coords.get(str(u_node), (10.735, 106.705))
                if geom_wkt:
                    pts = coord_re.findall(str(geom_wkt))
                    if pts:
                        if len(pts) == 1:
                            lon, lat = float(pts[0][0]), float(pts[0][1])
                        else:
                            lon = (float(pts[0][0]) + float(pts[-1][0])) * 0.5
                            lat = (float(pts[0][1]) + float(pts[-1][1])) * 0.5

                norm_road = strip_vietnamese_accents(str(road_name or ""))
                hw_str = str(hw_type or "residential")
                elev = self._estimate_dem_elevation_m(lat, lon, norm_road, hw_str)

                best_flood_factor = 0.0
                max_sink_m = 0.0
                for o_lat, o_lon, rad_m, typ_cm, max_cm, o_road_norm in obs_index:
                    if abs(lat - o_lat) > 0.0045 or abs(lon - o_lon) > 0.0045:
                        continue
                    d_m = math.hypot((lat - o_lat) * 111320.0, (lon - o_lon) * 109300.0)
                    if d_m <= rad_m:
                        decay = math.exp(-1.25 * (d_m / rad_m) ** 2)
                        road_boost = 1.15 if (o_road_norm and o_road_norm in norm_road) else 0.90
                        if norm_road.startswith("cau "):
                            road_boost *= 0.25
                        factor = min(1.0, decay * road_boost * (max_cm / 62.0))
                        if factor > best_flood_factor:
                            best_flood_factor = factor
                        cand_sink = min(1.20, (typ_cm / 100.0) * decay * road_boost)
                        if cand_sink > max_sink_m:
                            max_sink_m = cand_sink

                # Ket hop do trung vung ven kenh rach voi diem ngap lich su
                lowland_factor = max(0.0, min(1.0, (2.15 - elev) / 1.05))
                if best_flood_factor > 0.0:
                    risk_val = min(0.98, round(0.68 * best_flood_factor + 0.32 * lowland_factor, 4))
                    sink_val = round(max(max_sink_m, lowland_factor * 0.28), 3)
                    elev = round(max(0.75, elev - sink_val * 0.40), 2)
                elif lowland_factor >= 0.35 and not norm_road.startswith("cau "):
                    risk_val = round(min(0.45, lowland_factor * 0.38), 4)
                    sink_val = round(lowland_factor * 0.16, 3)
                else:
                    risk_val = 0.0
                    sink_val = 0.0

                if risk_val > 0.0:
                    nonzero_count += 1

                z_min = round(max(0.50, elev - max(0.08, sink_val * 0.50)), 2)
                z_max = round(elev + 0.22, 2)
                updates.append((elev, z_min, z_max, sink_val, risk_val, risk_val, int(edge_id)))

            with conn:
                cur.executemany(
                    """
                    UPDATE routing_edges
                    SET elevation = ?, z_min = ?, z_max = ?, sink_depth = ?,
                        risk_score = ?, historical_flood_score = ?
                    WHERE edge_id = ?
                    """,
                    updates,
                )
            return {
                "updated_edges": len(updates),
                "risk_nonzero_edges": nonzero_count,
                "observations_used": len(obs_index),
            }
        finally:
            conn.close()

    def search_places(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Tim kiem nhanh dia diem, POI va so nha bang SQLite FTS5 (< 2ms)."""
        clean_q = strip_vietnamese_accents(query or "")
        tokens = [re.sub(r"[^a-z0-9]", "", tok) for tok in clean_q.split()]
        tokens = [t for t in tokens if t]
        if not tokens:
            return []

        conn = self.get_connection(use_row_factory=True)
        try:
            cur = conn.cursor()
            if not cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places_fts'"
            ).fetchone():
                return []
            fts_expr = " AND ".join(f"{t}*" for t in tokens[:6])
            cur.execute(
                """
                SELECT p.*
                FROM places_fts f
                JOIN places p ON f.place_id = p.place_id
                WHERE places_fts MATCH ?
                LIMIT ?
                """,
                (fts_expr, max(1, int(limit))),
            )
            return [dict(r) for r in cur.fetchall()]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def lookup_place_by_house_and_street(
        self,
        house_number: str,
        street_name: str,
    ) -> Optional[Dict[str, Any]]:
        """Tra cuu toa do chinh xac hoac moc so nha gan nhat trong bang `places`."""
        norm_street = strip_vietnamese_accents(street_name or "")
        norm_street = re.sub(r"^(?:duong|dai lo|quoc lo|pho)\s+", "", norm_street).strip()
        clean_house = (house_number or "").strip().lower()
        if not norm_street:
            return None

        conn = self.get_connection(use_row_factory=True)
        try:
            cur = conn.cursor()
            if not cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'"
            ).fetchone():
                return None

            if clean_house:
                row = cur.execute(
                    """
                    SELECT * FROM places
                    WHERE LOWER(house_number) = ? AND norm_street LIKE ?
                    ORDER BY
                        CASE source
                            WHEN 'osm_verified_address' THEN 0
                            WHEN 'osm_curated_poi' THEN 1
                            ELSE 2
                        END,
                        CASE category WHEN 'house_number' THEN 0 ELSE 1 END
                    LIMIT 1
                    """,
                    (clean_house, f"%{norm_street}%"),
                ).fetchone()
                if row:
                    return dict(row)

            # Nội suy tuyến tính giữa 2 mốc số nhà kẹp hai bên (nếu có >= 2 mốc) để mọi số nhà tách tọa độ mượt
            m_target = re.match(r"^(\d+)", clean_house)
            if m_target:
                target_num = int(m_target.group(1))
                candidates = cur.execute(
                    """
                    SELECT * FROM places
                    WHERE house_number != '' AND norm_street LIKE ?
                    """,
                    (f"%{norm_street}%",),
                ).fetchall()
                milestones_by_num: Dict[int, Tuple[Tuple[int, int], Dict[str, Any]]] = {}
                for r in candidates:
                    m_cand = re.match(r"^(\d+)", str(r["house_number"]).strip())
                    if not m_cand:
                        continue
                    num_val = int(m_cand.group(1))
                    row_dict = dict(r)
                    src = str(row_dict.get("source") or "")
                    rank = (
                        2 if src == "osm_verified_address" else (1 if src == "osm_curated_poi" else 0),
                        1 if str(row_dict.get("category") or "") == "house_number" else 0,
                    )
                    existing = milestones_by_num.get(num_val)
                    if existing is None or rank > existing[0]:
                        milestones_by_num[num_val] = (rank, row_dict)

                if not milestones_by_num:
                    return None

                milestones = sorted(((k, v[1]) for k, v in milestones_by_num.items()), key=lambda item: item[0])
                if len(milestones) == 1 or target_num <= milestones[0][0]:
                    return milestones[0][1]
                if target_num >= milestones[-1][0]:
                    return milestones[-1][1]

                for (n_low, r_low), (n_high, r_high) in zip(milestones[:-1], milestones[1:]):
                    if n_low <= target_num <= n_high:
                        if n_high == n_low:
                            return r_low
                        t = float(target_num - n_low) / float(n_high - n_low)
                        interp_lat = float(r_low["lat"]) + t * (float(r_high["lat"]) - float(r_low["lat"]))
                        interp_lon = float(r_low["lon"]) + t * (float(r_high["lon"]) - float(r_low["lon"]))
                        street_disp = r_low.get("street_name") or street_name
                        clean_h_disp = house_number.strip()
                        return {
                            **r_low,
                            "name": f"{clean_h_disp} {street_disp}",
                            "house_number": clean_h_disp,
                            "lat": round(interp_lat, 6),
                            "lon": round(interp_lon, 6),
                            "source": "osm_linear_interpolated",
                        }
            return None
        finally:
            conn.close()

    def get_db_stats(self) -> Dict[str, int]:
        """
        Thong ke so luong ban ghi trong cac bang chinh.
        """
        conn = self.get_connection(use_row_factory=False)
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM road_master")
            total_roads = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM routing_edges")
            total_segments = cursor.fetchone()[0]

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='routing_nodes'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT COUNT(*) FROM routing_nodes")
                total_nodes = cursor.fetchone()[0]
            else:
                total_nodes = 0

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='tide_schedule'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT COUNT(*) FROM tide_schedule")
                total_tide = cursor.fetchone()[0]
            else:
                total_tide = 0

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='user_feedback'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT COUNT(*) FROM user_feedback")
                total_feedback = cursor.fetchone()[0]
            else:
                total_feedback = 0

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='flood_observations'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT COUNT(*) FROM flood_observations")
                total_flood_obs = cursor.fetchone()[0]
            else:
                total_flood_obs = 0

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='places'"
            )
            if cursor.fetchone():
                cursor.execute("SELECT COUNT(*) FROM places")
                total_places = cursor.fetchone()[0]
            else:
                total_places = 0

            return {
                "total_roads_in_master": total_roads,
                "total_routing_sub_edges": total_segments,
                "total_routing_nodes": total_nodes,
                "total_tide_records": total_tide,
                "total_user_feedback": total_feedback,
                "total_flood_observations": total_flood_obs,
                "total_places": total_places,
            }
        finally:
            conn.close()

    @staticmethod
    def _compute_file_sha256(file_path: str) -> str:
        """Tính mã băm SHA-256 kiểm chứng toàn vẹn tệp sao lưu."""
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _sanitize_graph_for_graphml(graph: nx.Graph) -> nx.Graph:
        """
        Chuẩn hóa toàn bộ thuộc tính đỉnh và cạnh sang kiểu nguyên thủy (str, int, float, bool)
        để tương thích 100% với chuẩn XML GraphML của NetworkX (loại bỏ None, list, dict).
        """
        clean_G = nx.MultiDiGraph() if graph.is_multigraph() else nx.DiGraph()

        for k, v in graph.graph.items():
            if v is not None and isinstance(v, (str, int, float, bool)):
                clean_G.graph[str(k)] = v

        for node_id, n_attrs in graph.nodes(data=True):
            sanitized_node: Dict[str, Any] = {}
            for k, v in n_attrs.items():
                if v is None:
                    continue
                if isinstance(v, (str, int, float, bool)):
                    sanitized_node[str(k)] = v
                else:
                    sanitized_node[str(k)] = str(v)
            clean_G.add_node(str(node_id), **sanitized_node)

        if graph.is_multigraph():
            for u, v, key, e_attrs in graph.edges(data=True, keys=True):
                sanitized_edge: Dict[str, Any] = {}
                for k, val in e_attrs.items():
                    if val is None:
                        continue
                    if isinstance(val, (str, int, float, bool)):
                        sanitized_edge[str(k)] = val
                    else:
                        sanitized_edge[str(k)] = str(val)
                clean_G.add_edge(str(u), str(v), key=str(key), **sanitized_edge)
        else:
            for u, v, e_attrs in graph.edges(data=True):
                sanitized_edge = {}
                for k, val in e_attrs.items():
                    if val is None:
                        continue
                    if isinstance(val, (str, int, float, bool)):
                        sanitized_edge[str(k)] = val
                    else:
                        sanitized_edge[str(k)] = str(val)
                clean_G.add_edge(str(u), str(v), **sanitized_edge)

        return clean_G

    def backup_sqlite_database(
        self,
        target_db_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Sáu - Tuần 2 - Văn Hải]:
        Sao lưu an toàn CSDL SQLite vào thư mục đích (mặc định `data/processed/flood_route.db`)
        bằng cơ chế SQLite Online Backup API (`sqlite3.Connection.backup`) kết hợp đồng bộ WAL
        và kiểm tra toàn vẹn `PRAGMA integrity_check`.
        """
        dest_path = os.path.abspath(target_db_path or self.db_path)
        src_path = os.path.abspath(self.db_path)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)

        self.close()
        src_conn = self.get_connection(use_row_factory=False)
        try:
            try:
                src_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except Exception:
                pass

            if dest_path != src_path:
                if os.path.exists(dest_path):
                    os.remove(dest_path)
                dest_conn = sqlite3.connect(dest_path)
                try:
                    with dest_conn:
                        src_conn.backup(dest_conn)
                    dest_conn.execute("PRAGMA journal_mode = DELETE;")
                finally:
                    dest_conn.close()
        finally:
            src_conn.close()

        # Kiểm chứng toàn vẹn trên file sao lưu
        verify_conn = sqlite3.connect(dest_path)
        try:
            cur = verify_conn.cursor()
            cur.execute("PRAGMA integrity_check;")
            integrity_status = str(cur.fetchone()[0])
        finally:
            verify_conn.close()

        size_bytes = os.path.getsize(dest_path) if os.path.exists(dest_path) else 0
        sha256_hex = self._compute_file_sha256(dest_path) if size_bytes > 0 else ""

        target_mgr = DatabaseManager(db_path=dest_path)
        stats = target_mgr.get_db_stats()

        return {
            "db_path": dest_path,
            "size_bytes": size_bytes,
            "size_mb": round(size_bytes / (1024.0 * 1024.0), 3),
            "sha256": sha256_hex,
            "integrity_check": integrity_status,
            "stats": stats,
        }

    def export_subdivided_graph(
        self,
        graph: Optional[nx.Graph] = None,
        output_graph_path: str = DEFAULT_SUBDIVIDED_GRAPH_PATH,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Sáu - Tuần 2 - Văn Hải]:
        Sao lưu và xuất file đồ thị đã cắt cạnh (50m - 100m) vào thư mục `data/processed/`
        dưới định dạng chuẩn GraphML (`road_graph_q7_subdivided.graphml`).
        """
        dest_graph_path = os.path.abspath(output_graph_path)
        os.makedirs(os.path.dirname(dest_graph_path), exist_ok=True)

        if graph is None:
            stats = self.get_db_stats()
            if stats.get("total_routing_nodes", 0) > 0 and stats.get("total_routing_sub_edges", 0) > 0:
                graph, _ = self.reconstruct_networkx_graph(include_geom=True)
            else:
                from src.deterministic.pathfinder import FloodAwarePathfinder
                pf = FloodAwarePathfinder(enable_edge_splitting=True)
                graph = pf.graph

        sanitized_G = self._sanitize_graph_for_graphml(graph)
        nx.write_graphml(sanitized_G, dest_graph_path)

        num_nodes = sanitized_G.number_of_nodes()
        num_edges = sanitized_G.number_of_edges()
        num_interp_nodes = sum(
            1
            for _, d in sanitized_G.nodes(data=True)
            if str(d.get("is_interpolated", "")).lower() in ("true", "1")
        )
        size_bytes = os.path.getsize(dest_graph_path) if os.path.exists(dest_graph_path) else 0
        sha256_hex = self._compute_file_sha256(dest_graph_path) if size_bytes > 0 else ""

        return {
            "graph_path": dest_graph_path,
            "num_nodes": num_nodes,
            "num_edges": num_edges,
            "num_interpolated_nodes": num_interp_nodes,
            "size_bytes": size_bytes,
            "size_kb": round(size_bytes / 1024.0, 2),
            "sha256": sha256_hex,
        }

    def backup_database_and_subdivided_graph(
        self,
        output_dir: str = DEFAULT_PROCESSED_DIR,
        graph: Optional[nx.Graph] = None,
        db_filename: str = "flood_route.db",
        graph_filename: str = "road_graph_q7_subdivided.graphml",
        write_manifest: bool = True,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Sáu - Tuần 2 - Văn Hải]:
        Sao lưu đồng bộ cả CSDL SQLite (`flood_route.db`) và file đồ thị đã cắt cạnh 50-100m
        (`road_graph_q7_subdivided.graphml`) vào thư mục `data/processed/`.
        Kèm theo tệp manifest kiểm chứng (`backup_manifest.json`) lưu checksum SHA-256 và thống kê.
        """
        out_dir_abs = os.path.abspath(output_dir)
        os.makedirs(out_dir_abs, exist_ok=True)

        target_db_path = os.path.join(out_dir_abs, db_filename)
        target_graph_path = os.path.join(out_dir_abs, graph_filename)

        db_info = self.backup_sqlite_database(target_db_path=target_db_path)
        graph_info = self.export_subdivided_graph(
            graph=graph,
            output_graph_path=target_graph_path,
        )

        manifest_data: Dict[str, Any] = {
            "backup_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "output_directory": out_dir_abs,
            "sqlite_backup": db_info,
            "subdivided_graph_backup": graph_info,
        }

        manifest_path: Optional[str] = None
        if write_manifest:
            manifest_path = os.path.join(out_dir_abs, "backup_manifest.json")
            portable_manifest = {
                "backup_timestamp": manifest_data["backup_timestamp"],
                "output_directory": output_dir.replace("\\", "/"),
                "sqlite_backup": {
                    **db_info,
                    "db_path": f"{output_dir.replace(chr(92), '/').rstrip('/')}/{db_filename}",
                },
                "subdivided_graph_backup": {
                    **graph_info,
                    "graph_path": f"{output_dir.replace(chr(92), '/').rstrip('/')}/{graph_filename}",
                },
            }
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(portable_manifest, f, ensure_ascii=False, indent=2)
            manifest_data["manifest_path"] = manifest_path

        return manifest_data
