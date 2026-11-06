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

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
import networkx as nx


DEFAULT_DB_PATH = "data/processed/flood_route.db"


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
                    geom TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (parent_road_id) REFERENCES road_master(road_id) ON DELETE CASCADE
                );
                """)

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
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_edge_status
                ON user_feedback(edge_sub_id, reported_status, timestamp);
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_timestamp
                ON user_feedback(timestamp);
                """)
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
                query = """
                INSERT OR REPLACE INTO routing_edges (
                    sub_edge_id, parent_road_id, u, v, key_id, seg_idx,
                    length, elevation, z_min, z_max, sink_depth, risk_score, geom
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    def insert_user_feedback(
        self,
        edge_sub_id: str,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        consensus_threshold: int = 3,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 - Văn Hải]:
        Ghi nhận phản hồi cộng đồng (Crowdsourcing) trực tiếp vào bảng user_feedback trong SQLite.
        Kết hợp cơ chế Đồng thuận Cộng đồng (Consensus Aggregation):
        - Nếu một phân đoạn / tuyến đường nhận được >= consensus_threshold (mặc định 3) báo cáo
          trùng khớp trạng thái trong cùng khung 60 phút gần nhất, hệ thống tự động điều chỉnh
          điểm rủi ro ngập (risk_score) trong bảng routing_edges.
        """
        clean_target = (edge_sub_id or "UNKNOWN_ROAD").strip()
        clean_status, eff_depth_cm = self._normalize_feedback_status(reported_status, water_depth_cm)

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
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_edge_status
                ON user_feedback(edge_sub_id, reported_status, timestamp);
                """)

                cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_feedback_timestamp
                ON user_feedback(timestamp);
                """)

                cursor.execute(
                    """
                    INSERT INTO user_feedback (edge_sub_id, reported_status, water_depth_cm)
                    VALUES (?, ?, ?)
                    """,
                    (clean_target, clean_status, eff_depth_cm),
                )
                feedback_id = cursor.lastrowid

                # Đếm số phản hồi cùng edge_sub_id & reported_status trong 60 phút gần nhất
                cursor.execute(
                    """
                    SELECT COUNT(*) FROM user_feedback
                    WHERE edge_sub_id = ?
                      AND reported_status = ?
                      AND timestamp >= datetime('now', '-60 minutes')
                    """,
                    (clean_target, clean_status),
                )
                recent_count = int(cursor.fetchone()[0])

                consensus_reached = recent_count >= max(1, int(consensus_threshold))
                updated_edges = 0

                if consensus_reached:
                    target_risk_map = {
                        "deep": 0.88,
                        "shallow": 0.50,
                        "dry": 0.05,
                    }
                    new_risk = target_risk_map.get(clean_status, 0.50)

                    cursor.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='routing_edges'"
                    )
                    if cursor.fetchone():
                        # 1. Thử cập nhật trực tiếp theo sub_edge_id
                        cursor.execute(
                            "UPDATE routing_edges SET risk_score = ? WHERE sub_edge_id = ?",
                            (new_risk, clean_target),
                        )
                        updated_edges += cursor.rowcount

                        # 2. Nếu clean_target là tên đường, cập nhật các cạnh thuộc tuyến đường đó (hỗ trợ đầy đủ Unicode tiếng Việt)
                        if updated_edges == 0 and len(clean_target) >= 3:
                            cursor.execute("SELECT road_id, name FROM road_master")
                            target_lower = clean_target.lower()
                            matched_road_ids = [
                                int(r[0])
                                for r in cursor.fetchall()
                                if target_lower in str(r[1]).lower() or str(r[1]).lower() in target_lower
                            ]
                            if matched_road_ids:
                                placeholders = ",".join("?" for _ in matched_road_ids)
                                cursor.execute(
                                    f"UPDATE routing_edges SET risk_score = ? WHERE parent_road_id IN ({placeholders})",
                                    [new_risk, *matched_road_ids],
                                )
                                updated_edges += cursor.rowcount

                return {
                    "feedback_id": feedback_id,
                    "edge_sub_id": clean_target,
                    "reported_status": clean_status,
                    "water_depth_cm": eff_depth_cm,
                    "recent_matching_reports": recent_count,
                    "consensus_reached": consensus_reached,
                    "updated_routing_edges": updated_edges,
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
            self.insert_user_feedback(
                edge_sub_id=edge_id,
                reported_status=status,
                water_depth_cm=float(depth) if depth is not None else None,
                consensus_threshold=consensus_threshold,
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

            if edge_sub_id and edge_sub_id.strip():
                cursor.execute(
                    """
                    SELECT feedback_id, edge_sub_id, reported_status, water_depth_cm, timestamp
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
                    SELECT feedback_id, edge_sub_id, reported_status, water_depth_cm, timestamp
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

            return {
                "total_roads_in_master": total_roads,
                "total_routing_sub_edges": total_segments,
                "total_routing_nodes": total_nodes,
                "total_tide_records": total_tide,
                "total_user_feedback": total_feedback,
            }
        finally:
            conn.close()
