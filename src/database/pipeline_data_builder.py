"""
src/database/pipeline_data_builder.py
Script tich hop toan dien cac nhiem vu Thu Hai, Thu Ba, Thu Tu, Thu Nam, Thu Sau cua Nguyen Van Hai.

Quy trinh thuc hien:
1. [Thu Hai]: Tai / Doc do thi OSMnx mang luoi o to va xe may Quan 7, Quan 8 & Nha Be.
2. [Thu Ba]: Loc sach thuoc tinh OSM, khoi tao va nap bang road_master(road_id, osmid, name, type).
3. [Thu Tu & Thu Nam]: Cat nho canh > 100m thanh 50-100m (EdgeSplitter), nap TOAN BO du lieu doan cat
   va nut giao vao SQLite (routing_edges & routing_nodes), va chay truy van nap do thi sieu nhe vao RAM < 100ms.
4. [Thu Sau]: Kiem tra tinh toan ven du lieu (Data Integrity) giua CSDL SQLite va do thi NetworkX.
"""

import os
import sys
import argparse
import networkx as nx

# Dam bao in tieng Viet UTF-8 an toan tren Windows Console
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from src.database.osm_downloader import (
    OSMNetworkDownloader,
    DEFAULT_RAW_OUTPUT_PATH
)
from src.database.osm_cleaner import OSMAttributeCleaner
from src.database.db_manager import (
    DatabaseManager,
    DEFAULT_DB_PATH,
    DEFAULT_SUBDIVIDED_GRAPH_PATH,
)
from src.database.data_integrity_checker import DataIntegrityChecker
from src.database.tide_lookup import TideScheduleManager, DEFAULT_TIDE_CSV_PATH


def run_pipeline(
    raw_graph_path: str = DEFAULT_RAW_OUTPUT_PATH,
    db_path: str = DEFAULT_DB_PATH,
    tide_csv_path: str = DEFAULT_TIDE_CSV_PATH,
    use_synthetic_if_missing: bool = True,
    subdivided_graph_out_path: str = DEFAULT_SUBDIVIDED_GRAPH_PATH,
    save_subdivided_graph: bool = False,
) -> DatabaseManager:
    """
    Chay pipeline tu du lieu OSM tho -> Lam sach -> CSDL SQLite 1-N -> Kiem tra <100ms & Data Integrity.
    """
    print("=" * 80)
    print("FLOOD-AWARE ROUTE ASSISTANT: PIPELINE CSDL 1-N TOAN DIEN (NGUYEN VAN HAI)")
    print("=" * 80)

    # =========================================================================
    # BƯỚC 1: [THỨ HAI] MẠNG LƯỚI ĐƯỜNG OSMNX (QUẬN 7, QUẬN 8 & NHÀ BÈ)
    # =========================================================================
    print("\n[BƯỚC 1 - THỨ HAI] Tai / Kiem tra du lieu mang luoi duong OSMnx...")
    downloader = OSMNetworkDownloader()

    if os.path.exists(raw_graph_path):
        print(f" -> Da tim thay tep do thi OSM tho: {raw_graph_path}")
        G = nx.read_graphml(raw_graph_path)
    else:
        print(f" -> Khong tim thay {raw_graph_path}. Tien hanh tai moi qua OSMnx...")
        try:
            G = downloader.download_graph(save_path=raw_graph_path)
        except Exception as e:
            if use_synthetic_if_missing:
                print(f" -> Khong the tai online ({e}). Khoi tao do thi mau chuan Quan 7 & Nha Be...")
                G = OSMNetworkDownloader.create_synthetic_q7_graph()
                os.makedirs(os.path.dirname(raw_graph_path), exist_ok=True)
                nx.write_graphml(G, raw_graph_path)
            else:
                raise e

    print(f" -> Do thi goc: {len(G.nodes):,} nut (nodes) | {len(G.edges):,} canh (edges)")

    # =========================================================================
    # BƯỚC 2: [THỨ BA] LỌC SẠCH VÀ KHỞI TẠO BẢNG road_master
    # =========================================================================
    print("\n[BƯỚC 2 - THỨ BA] Loc sach thuoc tinh va khoi tao bang road_master...")
    cleaned_roads = OSMAttributeCleaner.extract_road_master_records(G)
    print(f" -> Da trich xuat va lam sach {len(cleaned_roads):,} tuyen duong duy nhat.")

    db_mgr = DatabaseManager(db_path=db_path)
    db_mgr.init_db(drop_existing=True)
    print(f" -> Da khoi tao CSDL SQLite (road_master, routing_nodes, routing_edges) tai: {db_path}")

    road_mapping = db_mgr.insert_road_master_batch(cleaned_roads)
    print(f" -> Da nap thanh cong {len(road_mapping):,} tuyen duong vao bang road_master.")

    osmid_fallback_map = {m_osmid: r_id for (m_osmid, _, _), r_id in road_mapping.items()}

    # Mau 3 tuyen duong tieu bieu
    sample_preview = list(cleaned_roads)[:3]
    for r in sample_preview:
        print(f"    * [{r['type'].upper()}] {r['name']} (osmid: {r['osmid']}, speed: {r['maxspeed']} km/h)")

    # =========================================================================
    # BƯỚC 3: [THỨ TƯ & THỨ NĂM] CẮT CẠNH 50-100m & NẠP TOÀN BỘ VÀO SQLITE
    # =========================================================================
    print("\n[BƯỚC 3 - THỨ TƯ & THỨ NĂM] Cat canh 50-100m va nap 100% du lieu doan cat vao SQLite...")
    sub_G = DataIntegrityChecker.build_expected_subdivided_graph(
        G, max_length_m=100.0, target_sub_length_m=75.0
    )

    # 3.1 Nap toan bo nut giao + nut cat trung gian vao bang routing_nodes
    nodes_payload = [
        {
            "node_id": str(node_id),
            "y": float(n_data.get("y", 10.74)),
            "x": float(n_data.get("x", 106.70)),
            "is_interpolated": bool(n_data.get("is_interpolated", False)),
        }
        for node_id, n_data in sub_G.nodes(data=True)
    ]
    total_nodes_inserted = db_mgr.insert_routing_nodes_batch(nodes_payload)
    print(f" -> Da nap thanh cong {total_nodes_inserted:,} nut (goc + trung gian) vao bang routing_nodes.")

    # 3.2 Nap toan bo phan doan cat 50-100m vao bang routing_edges (khong trung lap sub_edge_id)
    routing_edges_data = []
    sub_edges_iter = (
        sub_G.edges(data=True, keys=True)
        if sub_G.is_multigraph()
        else [(u, v, d.get("sub_edge_id", f"{u}_{v}"), d) for u, v, d in sub_G.edges(data=True)]
    )

    for u, v, key, e_data in sub_edges_iter:
        osmid_str = str(e_data.get("osmid", "unknown"))
        name_str = str(e_data.get("name", "Đường nội bộ"))
        type_str = str(e_data.get("type", e_data.get("highway", "residential")))

        parent_id = road_mapping.get((osmid_str, name_str, type_str))
        if not parent_id:
            parent_id = osmid_fallback_map.get(osmid_str, 1)

        sink_depth = float(e_data.get("sink_depth_m", 0.0))
        risk_score = max(0.0, min(1.0, float(e_data.get("risk_score", 0.0))))
        elevation_est = round(2.5 - sink_depth, 2)
        length_m = float(e_data.get("length_m", e_data.get("length", 10.0)))

        geom_wkt = e_data.get("geometry")
        if not geom_wkt or "LINESTRING" not in str(geom_wkt).upper():
            u_node = sub_G.nodes.get(u, {})
            v_node = sub_G.nodes.get(v, {})
            u_lat, u_lon = float(u_node.get("y", 10.74)), float(u_node.get("x", 106.70))
            v_lat, v_lon = float(v_node.get("y", 10.74)), float(v_node.get("x", 106.70))
            geom_wkt = f"LINESTRING ({u_lon} {u_lat}, {v_lon} {v_lat})"

        routing_edges_data.append({
            "sub_edge_id": str(e_data.get("sub_edge_id", key)),
            "parent_road_id": parent_id,
            "u": str(u),
            "v": str(v),
            "key_id": str(e_data.get("orig_key", "0")),
            "seg_idx": int(e_data.get("seg_index", 0)),
            "length": length_m,
            "elevation": elevation_est,
            "z_min": elevation_est,
            "z_max": round(elevation_est + 0.3, 2),
            "sink_depth": sink_depth,
            "risk_score": risk_score,
            "geom": str(geom_wkt),
        })

    total_inserted = db_mgr.insert_routing_edges_batch(routing_edges_data)
    print(f" -> Da nap thanh cong {total_inserted:,} phan doan con 50-100m vao bang routing_edges.")

    # 3.3 Nap du lieu diem ngap lich su (flood_observations.csv) & Spatial Join + DEM len toan bo canh
    obs_inserted = db_mgr.load_flood_observations_from_csv()
    dem_summary = db_mgr.apply_spatial_flood_and_dem_to_edges()
    print(
        f" -> Da nap {obs_inserted:,} diem ngap lich su va anh xa DEM/Spatial Join len "
        f"{dem_summary['updated_edges']:,} canh ({dem_summary['risk_nonzero_edges']:,} canh co rui ro ngap > 0)."
    )

    # 3.4 Nap danh muc Dia diem, POI va So nha OSM (places + places_fts FTS5)
    from src.database.osm_places_ingestor import OSMPlacesIngestor

    places_loaded = OSMPlacesIngestor.load_csv_to_sqlite(db_mgr)
    if places_loaded == 0:
        places_records = OSMPlacesIngestor.build_places_dataset_from_db(db_mgr, min_records=max(200, len(cleaned_roads) * 2))
        places_loaded = OSMPlacesIngestor.load_records_to_sqlite(db_mgr, places_records)
    print(f" -> Da nap thanh cong {places_loaded:,} dia diem/so nha vao bang places & FTS5 places_fts.")

    # =========================================================================
    # BƯỚC 4: NẠP DỰ BÁO LỊCH TRIỀU TRẠM PHÚ AN VÀO SQLITE (tide_schedule)
    # =========================================================================
    print("\n[BƯỚC 4] Nap du bao lich trieu tram Phu An vao bang tide_schedule...")
    tide_mgr = TideScheduleManager(csv_path=tide_csv_path)
    tide_csv = tide_mgr.ensure_csv_file_exists()
    inserted_tide_count = tide_mgr.load_csv_to_sqlite(db_mgr, csv_path=tide_csv)
    print(f" -> Da nap thanh cong {inserted_tide_count:,} ban ghi lich trieu gio tu '{tide_csv}' vao SQLite.")

    # =========================================================================
    # BƯỚC 5: [THỨ NĂM] TRUY VẤN NẠP ĐỒ THỊ SIÊU NHẸ VÀO RAM DƯỚI 100ms
    # =========================================================================
    print("\n[BƯỚC 5 - THỨ NĂM] Kiem tra hieu nang truy van nap do thi sieu nhe vao RAM (< 100ms)...")
    stats = db_mgr.get_db_stats()
    print(f" -> Tong so tuyen duong trong road_master : {stats['total_roads_in_master']:,}")
    print(f" -> Tong so nut giao trong routing_nodes  : {stats['total_routing_nodes']:,}")
    print(f" -> Tong so doan cat trong routing_edges  : {stats['total_routing_sub_edges']:,}")
    print(f" -> Tong so ban ghi lich trieu tide_schedule: {stats.get('total_tide_records', 0):,}")

    # Warm-up cache va do toc do load do thi sieu nhe
    db_mgr.load_lightweight_graph_into_ram()
    ram_graph, ram_ms = db_mgr.load_lightweight_graph_into_ram()
    _, join_tuple_ms = db_mgr.load_graph_edges_fast(as_tuples=True)

    print(
        f" -> [Covering Index Scan] Nap do thi sieu nhe ({ram_graph['num_edges']:,} doan cat 50-100m) "
        f"vao RAM: {ram_ms:.2f} ms (Muc tieu < 100ms: {'DAT' if ram_ms < 100 else 'CHUA DAT'})"
    )
    print(
        f" -> [SQL JOIN Covering Index] Truy van 1-N ({ram_graph['num_edges']:,} canh kem ten duong): "
        f"{join_tuple_ms:.2f} ms (Muc tieu < 100ms: {'DAT' if join_tuple_ms < 100 else 'CHUA DAT'})"
    )

    # =========================================================================
    # BƯỚC 6: [THỨ SÁU] KIỂM TRA TÍNH TOÀN VẸN DỮ LIỆU (DATA INTEGRITY)
    # =========================================================================
    print("\n[BƯỚC 6 - THỨ SÁU] Chay kiem tra Data Integrity giua SQLite va NetworkX...")
    checker = DataIntegrityChecker(db_manager=db_mgr)
    report = checker.verify_all(sub_G)
    DataIntegrityChecker.print_report(report)

    if save_subdivided_graph and subdivided_graph_out_path:
        print("\n[BƯỚC 7 - THỨ SÁU TUẦN 2] Sao luu CSDL SQLite va file do thi da cat canh vao data/processed/...")
        graph_info = db_mgr.export_subdivided_graph(
            graph=sub_G,
            output_graph_path=subdivided_graph_out_path,
        )
        print(
            f" -> Da luu do thi da cat canh ({graph_info['num_nodes']:,} nut, "
            f"{graph_info['num_edges']:,} canh): {graph_info['graph_path']}"
        )

    return db_mgr


def main():
    parser = argparse.ArgumentParser(description="Chay pipeline CSDL 1-N cho Nguyen Van Hai")
    parser.add_argument("--graph", default=DEFAULT_RAW_OUTPUT_PATH, help="File do thi OSM tho")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="File SQLite output")
    parser.add_argument("--tide-csv", default=DEFAULT_TIDE_CSV_PATH, help="File CSV du bao lich trieu tram Phu An")
    args = parser.parse_args()

    run_pipeline(raw_graph_path=args.graph, db_path=args.db, tide_csv_path=args.tide_csv)


if __name__ == "__main__":
    main()
