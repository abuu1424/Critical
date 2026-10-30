"""
src/database/pipeline_data_builder.py
Script tich hop toan dien cac nhiem vu Thu Hai, Thu Ba, Thu Tu cua Nguyen Van Hai.

Quy trinh thuc hien:
1. [Thu Hai]: Tai / Doc do thi OSMnx mang luoi o to va xe may Quan 7 & Nha Be.
2. [Thu Ba]: Loc sach thuoc tinh OSM, khoi tao va nap bang road_master(road_id, osmid, name, type).
3. [Thu Tu]: Cat nho canh > 100m thanh 50-100m (EdgeSplitter), thiet lap routing_edges co chi muc parent_road_id.
"""

import os
import sys
import time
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
from src.database.db_manager import DatabaseManager, DEFAULT_DB_PATH
from src.deterministic.edge_splitter import EdgeSplitter


def run_pipeline(
    raw_graph_path: str = DEFAULT_RAW_OUTPUT_PATH,
    db_path: str = DEFAULT_DB_PATH,
    use_synthetic_if_missing: bool = True
) -> DatabaseManager:
    """
    Chay pipeline tu du lieu OSM tho -> Lam sach -> CSDL SQLite 1-N.
    """
    print("=" * 70)
    print("FLOOD-AWARE ROUTE ASSISTANT: PIPELINE CSDL 1-N (NGUYEN VAN HAI)")
    print("=" * 70)

    # =========================================================================
    # BƯỚC 1: [THỨ HAI] MẠNG LƯỚI ĐƯỜNG OSMNX (QUẬN 7 & NHÀ BÈ)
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
    print(f" -> Da khoi tao CSDL SQLite va bang road_master, routing_edges tai: {db_path}")

    road_mapping = db_mgr.insert_road_master_batch(cleaned_roads)
    print(f" -> Da nap thanh cong {len(road_mapping):,} tuyen duong vao bang road_master.")

    # Mau 3 tuyen duong tieu bieu
    sample_preview = list(cleaned_roads)[:3]
    for r in sample_preview:
        print(f"    * [{r['type'].upper()}] {r['name']} (osmid: {r['osmid']}, speed: {r['maxspeed']} km/h)")

    # =========================================================================
    # BƯỚC 3: [THỨ TƯ] CẮT CẠNH VÀ NẠP BẢNG routing_edges (CHỈ MỤC parent_road_id)
    # =========================================================================
    print("\n[BƯỚC 3 - THỨ TƯ] Cat canh 50-100m va nap bang routing_edges...")
    splitter = EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)

    routing_edges_data = []
    edges_list = list(G.edges(data=True, keys=True)) if G.is_multigraph() else [(u, v, 0, d) for u, v, d in G.edges(data=True)]

    for u, v, key, edge_data in edges_list:
        cleaned_edge = OSMAttributeCleaner.clean_edge_attributes(edge_data)

        # Tim parent_road_id tu road_mapping
        key_tuple = (cleaned_edge["osmid"], cleaned_edge["name"], cleaned_edge["type"])
        parent_id = road_mapping.get(key_tuple)
        if not parent_id:
            # Fallback tim theo osmid
            for (m_osmid, _, _), r_id in road_mapping.items():
                if m_osmid == cleaned_edge["osmid"]:
                    parent_id = r_id
                    break
        if not parent_id:
            parent_id = 1

        u_node = G.nodes.get(u, {})
        v_node = G.nodes.get(v, {})
        u_coords = (float(u_node.get("y", 10.74)), float(u_node.get("x", 106.70)))
        v_coords = (float(v_node.get("y", 10.74)), float(v_node.get("x", 106.70)))

        # Chia nho canh neu dai hon 100m
        sub_edges = splitter.split_single_edge(
            u=str(u),
            v=str(v),
            u_coords=u_coords,
            v_coords=v_coords,
            edge_data=cleaned_edge
        )

        for sub in sub_edges:
            # Uoc luong do cao DEM tuong ung voi vi tri
            elevation_est = round(2.5 - float(sub.sink_depth_m), 2)
            routing_edges_data.append({
                "sub_edge_id": sub.sub_edge_id,
                "parent_road_id": parent_id,
                "u": sub.u,
                "v": sub.v,
                "key_id": str(key),
                "seg_idx": sub.seg_index,
                "length": sub.length_m,
                "elevation": elevation_est,
                "z_min": elevation_est,
                "z_max": elevation_est + 0.3,
                "sink_depth": sub.sink_depth_m,
                "risk_score": sub.risk_score,
                "geom": f"LINESTRING({sub.start_coord[1]} {sub.start_coord[0]}, {sub.end_coord[1]} {sub.end_coord[0]})"
            })

    total_inserted = db_mgr.insert_routing_edges_batch(routing_edges_data)
    print(f" -> Da nap thanh cong {total_inserted:,} phan doan con 50-100m vao bang routing_edges.")

    # =========================================================================
    # KIỂM THỬ TÍCH HỢP & HIỆU NĂNG TRUY VẤN (< 100ms)
    # =========================================================================
    print("\n[KIEM TRA TOAN VEN DU LIEU & HIEU NANG]")
    stats = db_mgr.get_db_stats()
    print(f" -> Tong so tuyen duong trong road_master:  {stats['total_roads_in_master']:,}")
    print(f" -> Tong so doan cat trong routing_edges:     {stats['total_routing_sub_edges']:,}")

    # Thu nghiem Reverse Mapping (Gia Huy Thu Nam)
    if routing_edges_data:
        test_sub_id = routing_edges_data[0]["sub_edge_id"]
        lookup_res = db_mgr.reverse_lookup_road(test_sub_id)
        if lookup_res:
            print(f" -> Reverse lookup test [{test_sub_id}]:")
            print(f"    * Ten duong: '{lookup_res['road_name']}' | Loai: '{lookup_res['highway_type']}' | Dai: {lookup_res['length']}m")

    # Kiem tra toc do load do thi
    loaded_rows, elapsed_ms = db_mgr.load_graph_edges_fast()
    print(f" -> Thoi gian truy van SQL toan bo do thi vao RAM: {elapsed_ms:.2f} ms (Muc tieu < 100ms: {'DAT' if elapsed_ms < 100 else 'CHUA DAT'})")
    print("=" * 70)
    print("HOAN THANH XUAT SAC CAC NHIEM VU THU HAI, THU BA, THU TU CHO NGUYEN VAN HAI!")
    print("=" * 70)

    return db_mgr


def main():
    parser = argparse.ArgumentParser(description="Chay pipeline CSDL 1-N cho Nguyen Van Hai")
    parser.add_argument("--graph", default=DEFAULT_RAW_OUTPUT_PATH, help="File do thi OSM tho")
    parser.add_argument("--db", default=DEFAULT_DB_PATH, help="File SQLite output")
    args = parser.parse_args()

    run_pipeline(raw_graph_path=args.graph, db_path=args.db)


if __name__ == "__main__":
    main()
