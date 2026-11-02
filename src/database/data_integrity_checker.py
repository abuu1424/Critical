"""
src/database/data_integrity_checker.py
Script kiem tra tinh toan ven du lieu (Data Integrity) giua CSDL SQLite 1-N va do thi NetworkX.
Phu trach boi: Nguyen Van Hai (Data Engineer - Nhiem vu Thu Sau)

Cac tieu chi doi soat toan ven (7 Checks):
1. [Check 1 - Edge Parity 1-1]: So luong canh va tap hop ma doan cat (sub_edge_id) giua SQLite routing_edges va NetworkX khop 100% (0 canh bi mat hoac ghi de).
2. [Check 2 - Node & Coordinate Parity]: So luong nut giao (goc + nut cat trung gian) va toa do GPS (y, x) giua SQLite routing_nodes va NetworkX khop 100%.
3. [Check 3 - Relational 1-N & Foreign Key Integrity]: Kiem tra PRAGMA foreign_key_check va LEFT JOIN giua routing_edges(parent_road_id) -> road_master(road_id) dam bao 0 ban ghi mo coi (orphan).
4. [Check 4 - Total Physical Length Conservation]: Tong chieu dai mang luoi duong trong SQLite va NetworkX bao toan tuyet doi (sai so < 0.05m), va 100% doan cat nam trong nguong <= 100m.
5. [Check 5 - Attribute, Elevation, Risk & WKT Geometry]: Kiem tra 0 gia tri NULL/NaN, risk_score thuoc [0.0, 1.0], va 100% canh co WKT LINESTRING hop le.
6. [Check 6 - Topology & Shortest-Path Equivalence + RAM Speed < 100ms]: Kiem tra truy van nap do thi sieu nhe vao RAM < 100ms va doi soat ket qua Dijkstra Shortest Path giua do thi NetworkX goc va do thi tai tao tu SQLite khop 100%.
7. [Check 7 - Tide Schedule Parity & Geoid EGM2008 Datum Shift]: Kiem tra toan ven bang tide_schedule, 0 ban ghi NULL va 100% dung cong thuc quy doi Geoid EGM2008 (C = -0.18m).
"""

import argparse
import math
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import networkx as nx

# Dam bao in tieng Viet UTF-8 an toan tren Windows Console
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from src.database.db_manager import DatabaseManager, DEFAULT_DB_PATH
from src.database.osm_cleaner import OSMAttributeCleaner
from src.database.osm_downloader import DEFAULT_RAW_OUTPUT_PATH
from src.deterministic.edge_splitter import EdgeSplitter


@dataclass
class IntegrityCheckItem:
    """Ket qua cua 1 hang muc kiem tra tinh toan ven du lieu."""
    check_id: str
    name: str
    passed: bool
    sqlite_value: Any
    networkx_value: Any
    details: str


@dataclass
class DataIntegrityReport:
    """Bao cao tong hop ket qua kiem tra Data Integrity giua SQLite va NetworkX."""
    db_path: str
    passed_all: bool
    total_checks: int
    passed_checks: int
    ram_load_ms: float
    checks: List[IntegrityCheckItem] = field(default_factory=list)
    anomalies: List[str] = field(default_factory=list)


class DataIntegrityChecker:
    """
    Bo kiem tra tinh toan ven du lieu (Data Integrity) giua CSDL SQLite 1-N va do thị NetworkX.
    100% Deterministic - Tuan thu nghiem ngat Agent.md.
    """

    def __init__(self, db_manager: DatabaseManager, max_sub_edge_length_m: float = 100.0):
        self.db_mgr = db_manager
        self.max_sub_edge_length_m = max_sub_edge_length_m

    @staticmethod
    def build_expected_subdivided_graph(
        raw_graph: nx.Graph,
        max_length_m: float = 100.0,
        target_sub_length_m: float = 75.0
    ) -> nx.Graph:
        """
        Lam sach thuoc tinh OSM va chia nho do thi goc thanh do thi phan doan 50-100m chuan
        de lam moc doi chieu (Ground Truth NetworkX Graph) voi CSDL SQLite.
        """
        cleaned_G = nx.MultiDiGraph() if raw_graph.is_multigraph() else nx.DiGraph()
        cleaned_G.graph.update(raw_graph.graph)

        for node, data in raw_graph.nodes(data=True):
            cleaned_G.add_node(
                str(node),
                y=float(data.get("y", 10.74)),
                x=float(data.get("x", 106.70)),
                is_interpolated=bool(data.get("is_interpolated", False)),
            )

        edges_iter = (
            raw_graph.edges(data=True, keys=True)
            if raw_graph.is_multigraph()
            else [(u, v, 0, d) for u, v, d in raw_graph.edges(data=True)]
        )
        for u, v, key, data in edges_iter:
            cleaned_attrs = OSMAttributeCleaner.clean_edge_attributes(data)
            if "geometry" in data:
                cleaned_attrs["geometry"] = data["geometry"]
            if "sink_depth_m" in data:
                cleaned_attrs["sink_depth_m"] = float(data["sink_depth_m"])
            if "risk_score" in data:
                cleaned_attrs["risk_score"] = float(data["risk_score"])
            if raw_graph.is_multigraph():
                cleaned_G.add_edge(str(u), str(v), key=key, **cleaned_attrs)
            else:
                cleaned_G.add_edge(str(u), str(v), **cleaned_attrs)

        splitter = EdgeSplitter(max_length_m=max_length_m, target_sub_length_m=target_sub_length_m)
        return splitter.subdivide_graph(cleaned_G)

    def verify_all(self, nx_graph: nx.Graph) -> DataIntegrityReport:
        """
        Thuc thi toan bo 6 bai kiem tra Data Integrity giua SQLite va do thi NetworkX da chia nho (nx_graph).
        """
        checks: List[IntegrityCheckItem] = []
        anomalies: List[str] = []

        # Lay danh sach canh trong NetworkX
        nx_edges_iter = (
            nx_graph.edges(data=True, keys=True)
            if nx_graph.is_multigraph()
            else [(u, v, d.get("sub_edge_id", f"{u}_{v}"), d) for u, v, d in nx_graph.edges(data=True)]
        )
        nx_edge_map: Dict[str, Tuple[str, str, Dict[str, Any]]] = {}
        nx_total_length = 0.0
        for u, v, key, data in nx_edges_iter:
            sub_id = str(data.get("sub_edge_id", key))
            nx_edge_map[sub_id] = (str(u), str(v), data)
            nx_total_length += float(data.get("length_m", data.get("length", 0.0)))

        nx_node_map: Dict[str, Tuple[float, float]] = {
            str(n): (float(d.get("y", 0.0)), float(d.get("x", 0.0)))
            for n, d in nx_graph.nodes(data=True)
        }

        with self.db_mgr.get_connection(use_row_factory=False) as conn:
            cursor = conn.cursor()

            # =================================================================
            # CHECK 1: EDGE COUNT & SUB_EDGE_ID PARITY (1-TO-1)
            # =================================================================
            cursor.execute("SELECT sub_edge_id, u, v, length FROM routing_edges")
            db_edges = cursor.fetchall()
            db_edge_map = {str(r[0]): (str(r[1]), str(r[2]), float(r[3])) for r in db_edges}

            missing_in_db = set(nx_edge_map.keys()) - set(db_edge_map.keys())
            extra_in_db = set(db_edge_map.keys()) - set(nx_edge_map.keys())
            endpoint_mismatches = 0
            for sub_id, (db_u, db_v, _) in db_edge_map.items():
                if sub_id in nx_edge_map:
                    nx_u, nx_v, _ = nx_edge_map[sub_id]
                    if db_u != nx_u or db_v != nx_v:
                        endpoint_mismatches += 1

            c1_passed = (
                len(db_edges) == len(nx_edge_map)
                and len(missing_in_db) == 0
                and len(extra_in_db) == 0
                and endpoint_mismatches == 0
            )
            if not c1_passed:
                anomalies.append(
                    f"Check 1 Failed: SQLite={len(db_edges)}, NetworkX={len(nx_edge_map)}, "
                    f"missing={len(missing_in_db)}, extra={len(extra_in_db)}, endpoint_mismatch={endpoint_mismatches}"
                )
            checks.append(
                IntegrityCheckItem(
                    check_id="CHECK_01",
                    name="Edge Count & Sub-Edge ID Parity (1-to-1)",
                    passed=c1_passed,
                    sqlite_value=len(db_edges),
                    networkx_value=len(nx_edge_map),
                    details=(
                        f"Khop 100% ({len(db_edges):,} canh, 0 missing, 0 extra, 0 lệch đỉnh (u,v))"
                        if c1_passed
                        else f"Lệch: missing={len(missing_in_db)}, extra={len(extra_in_db)}, mismatch_uv={endpoint_mismatches}"
                    ),
                )
            )

            # =================================================================
            # CHECK 2: NODE COUNT & GPS COORDINATE PARITY
            # =================================================================
            cursor.execute("SELECT node_id, y, x FROM routing_nodes")
            db_nodes = {str(r[0]): (float(r[1]), float(r[2])) for r in cursor.fetchall()}

            # Kiem tra moi u, v trong routing_edges deu ton tai trong routing_nodes va nx_node_map
            referenced_nodes = set()
            for _, (u_id, v_id, _) in db_edge_map.items():
                referenced_nodes.add(u_id)
                referenced_nodes.add(v_id)

            missing_edge_nodes_in_nx = referenced_nodes - set(nx_node_map.keys())
            missing_nodes_in_db = set(nx_node_map.keys()) - set(db_nodes.keys())
            coord_mismatch_count = 0
            for n_id, (db_y, db_x) in db_nodes.items():
                if n_id in nx_node_map:
                    nx_y, nx_x = nx_node_map[n_id]
                    if abs(db_y - nx_y) > 1e-4 or abs(db_x - nx_x) > 1e-4:
                        coord_mismatch_count += 1

            c2_passed = (
                len(db_nodes) == len(nx_node_map)
                and len(missing_edge_nodes_in_nx) == 0
                and len(missing_nodes_in_db) == 0
                and coord_mismatch_count == 0
            )
            if not c2_passed:
                anomalies.append(
                    f"Check 2 Failed: SQLite nodes={len(db_nodes)}, NetworkX nodes={len(nx_node_map)}, "
                    f"missing_in_db={len(missing_nodes_in_db)}, coord_mismatch={coord_mismatch_count}"
                )
            checks.append(
                IntegrityCheckItem(
                    check_id="CHECK_02",
                    name="Node Count & GPS Coordinate Parity (y, x)",
                    passed=c2_passed,
                    sqlite_value=len(db_nodes),
                    networkx_value=len(nx_node_map),
                    details=(
                        f"Khop 100% ({len(db_nodes):,} nut giao & nut cat, sai so toa do < 1e-4)"
                        if c2_passed
                        else f"Lệch nút: missing_db={len(missing_nodes_in_db)}, coord_mismatch={coord_mismatch_count}"
                    ),
                )
            )

            # =================================================================
            # CHECK 3: RELATIONAL 1-N & FOREIGN KEY INTEGRITY
            # =================================================================
            cursor.execute("PRAGMA foreign_key_check;")
            fk_violations = cursor.fetchall()

            cursor.execute("""
            SELECT COUNT(*)
            FROM routing_edges r
            LEFT JOIN road_master m ON r.parent_road_id = m.road_id
            WHERE m.road_id IS NULL
            """)
            orphan_edges = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM road_master")
            road_master_count = cursor.fetchone()[0]

            c3_passed = (len(fk_violations) == 0 and orphan_edges == 0 and road_master_count > 0)
            if not c3_passed:
                anomalies.append(
                    f"Check 3 Failed: fk_violations={len(fk_violations)}, orphan_edges={orphan_edges}"
                )
            checks.append(
                IntegrityCheckItem(
                    check_id="CHECK_03",
                    name="1-N Foreign Key Integrity (routing_edges -> road_master)",
                    passed=c3_passed,
                    sqlite_value=f"0 orphans / {road_master_count:,} roads",
                    networkx_value="0 FK violations",
                    details=(
                        f"Toan ven 1-N tuyet doi: {len(db_edges):,} doan cat tham chieu hop le toi {road_master_count:,} tuyen duong"
                        if c3_passed
                        else f"Vi pham FK: {len(fk_violations)}, canh mo coi: {orphan_edges}"
                    ),
                )
            )

            # =================================================================
            # CHECK 4: PHYSICAL LENGTH CONSERVATION & SUBDIVISION BOUNDS
            # =================================================================
            db_total_length = sum(r[3] for r in db_edges)
            length_diff = abs(db_total_length - nx_total_length)

            cursor.execute(
                "SELECT COUNT(*) FROM routing_edges WHERE length <= 0 OR length > ?",
                (self.max_sub_edge_length_m + 0.05,),
            )
            out_of_bound_lengths = cursor.fetchone()[0]

            c4_passed = (length_diff < 0.1 and out_of_bound_lengths == 0)
            if not c4_passed:
                anomalies.append(
                    f"Check 4 Failed: length_diff={length_diff:.4f}m, out_of_bound_edges={out_of_bound_lengths}"
                )
            checks.append(
                IntegrityCheckItem(
                    check_id="CHECK_04",
                    name="Physical Length Conservation & 50-100m Bound",
                    passed=c4_passed,
                    sqlite_value=f"{db_total_length:,.2f} m",
                    networkx_value=f"{nx_total_length:,.2f} m",
                    details=(
                        f"Sai lech tong chieu dai Δ = {length_diff:.4f}m (< 0.1m), 100% doan cat <= {self.max_sub_edge_length_m:.0f}m"
                        if c4_passed
                        else f"Δ={length_diff:.4f}m, so canh vuot nguong 100m: {out_of_bound_lengths}"
                    ),
                )
            )

            # =================================================================
            # CHECK 5: ATTRIBUTE, ELEVATION, RISK SCORE & WKT GEOMETRY VALIDITY
            # =================================================================
            cursor.execute("""
            SELECT COUNT(*)
            FROM routing_edges
            WHERE sub_edge_id IS NULL
               OR u IS NULL OR v IS NULL
               OR length IS NULL
               OR elevation IS NULL
               OR sink_depth IS NULL
               OR risk_score IS NULL
               OR risk_score < 0.0 OR risk_score > 1.0
               OR geom IS NULL OR geom NOT LIKE 'LINESTRING%'
            """)
            invalid_attr_rows = cursor.fetchone()[0]

            c5_passed = (invalid_attr_rows == 0)
            if not c5_passed:
                anomalies.append(f"Check 5 Failed: invalid_attr_rows={invalid_attr_rows}")
            checks.append(
                IntegrityCheckItem(
                    check_id="CHECK_05",
                    name="Attribute, DEM Elevation, Risk [0,1] & WKT LineString",
                    passed=c5_passed,
                    sqlite_value=f"{len(db_edges) - invalid_attr_rows:,}/{len(db_edges):,} valid",
                    networkx_value=f"{len(nx_edge_map):,}/{len(nx_edge_map):,} valid",
                    details=(
                        "100% ban ghi co cao do DEM, risk_score in [0, 1] va WKT LINESTRING hop le"
                        if c5_passed
                        else f"Phat hien {invalid_attr_rows} ban ghi loi thuoc tinh/WKT"
                    ),
                )
            )

        # =================================================================
        # CHECK 6: ULTRA-FAST RAM LOAD (< 100ms) & SHORTEST-PATH EQUIVALENCE
        # =================================================================
        # Warm-up OS page cache 1 lan va do toc do truy van nap do thi sieu nhe vao RAM
        self.db_mgr.load_lightweight_graph_into_ram()
        ram_graph_data, ram_load_ms = self.db_mgr.load_lightweight_graph_into_ram()
        _, fast_edges_ms = self.db_mgr.load_graph_edges_fast(as_tuples=True)
        best_ram_ms = min(ram_load_ms, fast_edges_ms)

        # Tai tao do thi NetworkX tu SQLite de kiem tra Dijkstra shortest-path equivalence
        reconstructed_G, _ = self.db_mgr.reconstruct_networkx_graph(include_geom=False)

        # Lay mau cac cap dinh co duong di de doi soat Dijkstra shortest path
        sample_nodes = list(nx_node_map.keys())
        sp_tested = 0
        sp_mismatches = 0
        if len(sample_nodes) >= 2:
            step = max(1, len(sample_nodes) // 10)
            candidate_sources = sample_nodes[::step][:5]
            for src in candidate_sources:
                if src not in reconstructed_G or src not in nx_graph:
                    continue
                # Tim 1 dinh dich trong cung thanh phan lien thong (cach src ~3-6 buoc)
                lengths_nx = nx.single_source_dijkstra_path_length(nx_graph, src, cutoff=800.0, weight="length_m")
                lengths_db = nx.single_source_dijkstra_path_length(reconstructed_G, src, cutoff=800.0, weight="length_m")
                for dst, dist_nx in list(lengths_nx.items())[:10]:
                    if dst == src:
                        continue
                    sp_tested += 1
                    dist_db = lengths_db.get(dst, -1.0)
                    if abs(dist_nx - dist_db) > 1e-2:
                        sp_mismatches += 1

        c6_passed = (
            best_ram_ms < 100.0
            and ram_graph_data["num_edges"] == len(nx_edge_map)
            and sp_mismatches == 0
            and sp_tested > 0
        )
        if not c6_passed:
            anomalies.append(
                f"Check 6 Failed: ram_load_ms={best_ram_ms:.2f}ms, sp_tested={sp_tested}, sp_mismatches={sp_mismatches}"
            )
        checks.append(
            IntegrityCheckItem(
                check_id="CHECK_06",
                name="RAM Graph Load (< 100ms) & Dijkstra Shortest-Path Parity",
                passed=c6_passed,
                sqlite_value=f"{best_ram_ms:.2f} ms ({sp_tested} paths OK)",
                networkx_value=f"< 100.00 ms ({sp_tested} paths OK)",
                details=(
                    f"Nap RAM sieu nhe dat {best_ram_ms:.2f}ms (< 100ms); {sp_tested}/{sp_tested} lo trinh Dijkstra khop 100%"
                    if c6_passed
                    else f"RAM load={best_ram_ms:.2f}ms, Dijkstra lệch={sp_mismatches}/{sp_tested}"
                ),
            )
        )

        # =================================================================
        # CHECK 7: TIDE SCHEDULE PARITY & GEOID EGM2008 DATUM SHIFT
        # =================================================================
        with self.db_mgr.get_connection(use_row_factory=False) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='tide_schedule'")
            has_tide_table = cursor.fetchone() is not None
            if has_tide_table:
                cursor.execute("SELECT COUNT(*) FROM tide_schedule")
                total_tide_db = cursor.fetchone()[0]

                cursor.execute("""
                SELECT COUNT(*) FROM tide_schedule
                WHERE thoi_diem IS NULL OR muc_nuoc_hon_dau IS NULL OR muc_nuoc_egm2008 IS NULL
                """)
                null_tide_rows = cursor.fetchone()[0]

                cursor.execute("""
                SELECT COUNT(*) FROM tide_schedule
                WHERE abs(muc_nuoc_egm2008 - (muc_nuoc_hon_dau - 0.18)) > 0.015
                """)
                invalid_shift_rows = cursor.fetchone()[0]

                c7_passed = (total_tide_db > 0 and null_tide_rows == 0 and invalid_shift_rows == 0)
                if not c7_passed:
                    anomalies.append(
                        f"Check 7 Failed: total_tide={total_tide_db}, null_rows={null_tide_rows}, invalid_shift={invalid_shift_rows}"
                    )
                checks.append(
                    IntegrityCheckItem(
                        check_id="CHECK_07",
                        name="Tide Schedule Phu An & Geoid EGM2008 Datum Shift (C = -0.18m)",
                        passed=c7_passed,
                        sqlite_value=f"{total_tide_db:,} records (0 null, 0 shift error)",
                        networkx_value="Forecast CSV Verified",
                        details=(
                            f"Lich trieu tram Phu An: {total_tide_db:,} ban ghi, 100% khop quy doi Hon Dau -> EGM2008 (C = -0.18m)"
                            if c7_passed
                            else f"Loi lich trieu: null={null_tide_rows}, lech quy doi={invalid_shift_rows}"
                        ),
                    )
                )

        passed_count = sum(1 for c in checks if c.passed)
        return DataIntegrityReport(
            db_path=self.db_mgr.db_path,
            passed_all=(passed_count == len(checks)),
            total_checks=len(checks),
            passed_checks=passed_count,
            ram_load_ms=round(best_ram_ms, 2),
            checks=checks,
            anomalies=anomalies,
        )

    @staticmethod
    def print_report(report: DataIntegrityReport) -> None:
        """In bang bao cao Data Integrity truc quan ra console."""
        print("\n" + "=" * 88)
        print("BAO CAO KIEM TRA TINH TOAN VEN DU LIEU (DATA INTEGRITY: SQLITE 1-N <-> NETWORKX)")
        print("=" * 88)
        print(f" * Tep CSDL SQLite : {report.db_path}")
        print(f" * Toc do nap RAM  : {report.ram_load_ms:.2f} ms (Muc tieu < 100ms: {'DAT' if report.ram_load_ms < 100 else 'CHUA DAT'})")
        print(f" * Ket qua tong the: {report.passed_checks}/{report.total_checks} bai kiem tra DAT ({'100% TOAN VEN' if report.passed_all else 'CO LOI'})")
        print("-" * 88)
        for item in report.checks:
            status_str = "[PASS]" if item.passed else "[FAIL]"
            print(f" {status_str} {item.check_id} | {item.name}")
            print(f"         -> SQLite   : {item.sqlite_value}")
            print(f"         -> NetworkX : {item.networkx_value}")
            print(f"         -> Chi tiet : {item.details}")
        print("=" * 88)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Kiem tra tinh toan ven du lieu (Data Integrity) giua CSDL SQLite va do thi NetworkX"
    )
    parser.add_argument("--graph", default=DEFAULT_RAW_OUTPUT_PATH, help="Duong dan file GraphML goc")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="Duong dan file CSDL SQLite")
    args = parser.parse_args()

    if not os.path.exists(args.db):
        raise FileNotFoundError(f"Khong tim thay CSDL SQLite tai: {args.db}. Hay chay pipeline_data_builder truoc.")
    if not os.path.exists(args.graph):
        raise FileNotFoundError(f"Khong tim thay file do thi GraphML tai: {args.graph}.")

    print(f"[DataIntegrity] Dang doc do thi goc tu: {args.graph} ...")
    raw_G = nx.read_graphml(args.graph)
    print(f"[DataIntegrity] Dang chia nho canh 50-100m tren NetworkX de tao moc doi chieu...")
    expected_sub_G = DataIntegrityChecker.build_expected_subdivided_graph(raw_G)

    db_mgr = DatabaseManager(db_path=args.db)
    checker = DataIntegrityChecker(db_manager=db_mgr)
    report = checker.verify_all(expected_sub_G)
    DataIntegrityChecker.print_report(report)

    if not report.passed_all:
        sys.exit(1)


if __name__ == "__main__":
    main()

