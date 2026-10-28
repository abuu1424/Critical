"""
src/database/db_manager.py
Quan ly co so du lieu SQLite 1-N cho Flood-Aware Route Assistant.
Phu trach boi: Nguyen Van Hai (Data Engineer)

Thiet ke schema theo tieu chuan:
1. [Thu Ba] Bang road_master(road_id, osmid, name, type):
   - Danh muc cac con duong OSM da duoc lam sach thuoc tinh.
2. [Thu Tu] Bang routing_edges:
   - Luu tung doan cat 50m - 100m, do dai, cao do (z_min, z_max, elevation),
   - Khoa ngoai parent_road_id tham chieu toi road_master(road_id),
   - Chi muc (Index) bat buoc: idx_routing_edges_parent_road_id.
"""

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple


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
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

    def get_connection(self) -> sqlite3.Connection:
        """
        Mo ket noi toi SQLite va kich hoat kiem tra Khoa ngoai (Foreign Keys).
        """
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")  # Toi uu hieu nang doc ghi dong thoi
        conn.execute("PRAGMA synchronous = NORMAL;")
        return conn

    def init_db(self, drop_existing: bool = False) -> None:
        """
        Khoi tao toan bo schema CSDL theo kien truc:
        - road_master: Bang danh muc tuyen duong (1)
        - routing_edges: Bang cac phan doan cat nho 50-100m (N)
        - tide_schedule & user_feedback: Cac bang ho tro mo rong
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()

            if drop_existing:
                cursor.execute("DROP TABLE IF EXISTS routing_edges;")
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

            # -------------------------------------------------------------
            # 2. BANG routing_edges (Nhiem vu Thu Tu)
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

            # -------------------------------------------------------------
            # 3. CAC BANG MO RONG (Lich trieu & Phan hoi cong dong)
            # -------------------------------------------------------------
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS tide_schedule (
                schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                thoi_diem TEXT UNIQUE NOT NULL,
                muc_nuoc_hon_dau REAL NOT NULL,
                muc_nuoc_egm2008 REAL NOT NULL
            );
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

            conn.commit()

    def insert_road_master_batch(self, roads: List[Dict[str, Any]]) -> Dict[Tuple[str, str, str], int]:
        """
        Nap danh sach tuyen duong vao bang road_master.
        Tra ve mapping tu (osmid, name, type) -> road_id de phuc vu gan parent_road_id.
        """
        if not roads:
            return {}

        mapping: Dict[Tuple[str, str, str], int] = {}
        with self.get_connection() as conn:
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
                key = (str(r["osmid"]), str(r["name"]), str(r["type"]))
                mapping[key] = new_id

            conn.commit()
        return mapping

    def insert_routing_edges_batch(self, edges: List[Dict[str, Any]]) -> int:
        """
        Nap hang loat cac phan doan cat con 50-100m vao bang routing_edges.
        :return: So ban ghi da duoc them moi.
        """
        if not edges:
            return 0

        with self.get_connection() as conn:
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
            conn.commit()
            return len(rows)

    def reverse_lookup_road(self, sub_edge_id: str) -> Optional[Dict[str, Any]]:
        """
        Hao SQL JOIN giua routing_edges va road_master:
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
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, (sub_edge_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_routing_edges_by_parent(self, parent_road_id: int) -> List[Dict[str, Any]]:
        """
        Truy van tat ca cac phan doan con cua mot con duong thong qua chi muc parent_road_id.
        """
        query = """
        SELECT * FROM routing_edges
        WHERE parent_road_id = ?
        ORDER BY seg_idx ASC
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, (parent_road_id,))
            return [dict(r) for r in cursor.fetchall()]

    def load_graph_edges_fast(self) -> List[Dict[str, Any]]:
        """
        Truy van nhat quan toan bo mang luoi do thi de nap vao RAM duoi 100ms.
        """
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
        FROM routing_edges r
        JOIN road_master m ON r.parent_road_id = m.road_id
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query)
            rows = [dict(r) for r in cursor.fetchall()]

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return rows, elapsed_ms

    def get_db_stats(self) -> Dict[str, int]:
        """
        Thong ke so luong ban ghi trong cac bang chinh.
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM road_master")
            total_roads = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM routing_edges")
            total_segments = cursor.fetchone()[0]

            return {
                "total_roads_in_master": total_roads,
                "total_routing_sub_edges": total_segments
            }

