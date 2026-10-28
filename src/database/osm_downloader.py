"""
src/database/osm_downloader.py
Module tai mang luoi duong bo OpenStreetMap (OSM) bang OSMnx cho Quan 7 va Nha Be.
Phu trach boi: Nguyen Van Hai (Data Engineer) - Nhiem vu Thu Hai

Chuc nang:
- Tai toan bo mang luoi duong o to / xe may (network_type='drive' hoac custom_filter)
- Khu vuc: Quan 7 & Huyen Nha Be (TP.HCM)
- Luu tru do thi thuc te vao data/raw/ va data/processed/ duoi dinh dang GraphML
- Ho tro che do cache ngoai tuyen (offline) va synthetic fallback khi mat ket noi mang
"""

import os
import sys
import argparse
from typing import Tuple, Optional, Dict, Any
import networkx as nx

try:
    import osmnx as ox
except ImportError:
    ox = None

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Khung bounding box chuan cua khu vuc Quan 7, Quan 8 & Huyen Nha Be, TP.HCM
DEFAULT_Q7_Q8_NHABE_BBOX: Dict[str, float] = {
    "min_lat": 10.6500,  # Nam Nha Be
    "max_lat": 10.7700,  # Bac Quan 8 & Quan 7 (Kenh Tau Hu / Kenh Te)
    "min_lon": 106.6100, # Tay Quan 8 (giap Binh Chanh / Binh Tan)
    "max_lon": 106.7700  # Dong (Song Sai Gon / Nha Be)
}

DEFAULT_Q7_NHABE_BBOX = DEFAULT_Q7_Q8_NHABE_BBOX

DEFAULT_RAW_OUTPUT_PATH = "data/raw/osm_road_graph_q7_q8_nhabe.graphml"
DEFAULT_PROCESSED_OUTPUT_PATH = "data/processed/road_graph_q7_q8.graphml"


class OSMNetworkDownloader:
    """
    Lop phu trach tai va quan ly du lieu mang luoi duong bo OSMnx.
    """

    def __init__(self, bbox: Optional[Dict[str, float]] = None):
        """
        Khoi tao bo tai du lieu mang luoi duong.
        :param bbox: Dict chua min_lat, max_lat, min_lon, max_lon
        """
        self.bbox = bbox or DEFAULT_Q7_NHABE_BBOX

    def get_bbox_tuple(self) -> Tuple[float, float, float, float]:
        """
        Tra ve tuple bbox theo chuan OSMnx 2.x: (left, bottom, right, top)
        tuong duong (min_lon, min_lat, max_lon, max_lat).
        """
        return (
            self.bbox["min_lon"],
            self.bbox["min_lat"],
            self.bbox["max_lon"],
            self.bbox["max_lat"]
        )

    def download_graph(
        self,
        network_type: str = "drive",
        custom_filter: Optional[str] = None,
        simplify: bool = True,
        save_path: Optional[str] = DEFAULT_RAW_OUTPUT_PATH,
        use_cache: bool = True
    ) -> nx.MultiDiGraph:
        """
        Tai mang luoi duong tu OpenStreetMap Overpass API thong qua OSMnx.
        :param network_type: 'drive' phuc vu o to va xe may tren duong pho
        :param custom_filter: Tuy chon bo loc Overpass QL tuy bien
        :param simplify: Rut gon hinh hoc cac nut trung gian don gian
        :param save_path: Duong dan luu file GraphML
        :param use_cache: Neu True va file da ton tai, load truc tiep tu dia
        :return: NetworkX MultiDiGraph
        """
        if use_cache and save_path and os.path.exists(save_path):
            print(f"[OSMDownloader] Da tim thay file cache tai: {save_path}. Dang doc do thi tu file...")
            return nx.read_graphml(save_path)

        # Kiem tra thu vien osmnx
        if ox is None:
            raise ImportError(
                "Thu vien 'osmnx' chua duoc cai dat trong moi truong Python dang su dung. "
                "Vui long chon Python Interpreter cua Anaconda hoac cai dat: pip install osmnx"
            )

        bbox_tuple = self.get_bbox_tuple()
        print(f"[OSMDownloader] Dang tai mang luoi duong (network_type='{network_type}')")
        print(f" -> Bounding Box (W, S, E, N): {bbox_tuple}")

        # Thiet lap timeout va user_agent cho OSMnx
        try:
            ox.settings.requests_timeout = 60
            ox.settings.log_console = False
        except AttributeError:
            pass

        # Goi ham tai graph tu bbox theo OSMnx 2.x
        try:
            graph = ox.graph_from_bbox(
                bbox=bbox_tuple,
                network_type=network_type,
                simplify=simplify,
                custom_filter=custom_filter
            )
        except Exception as e:
            print(f"[OSMDownloader] Canh bao khi tai tu OSM API: {e}")
            raise RuntimeError(f"Khong the tai du lieu mang luoi duong tu OSM: {e}") from e

        print(f"[OSMDownloader] Tai thanh cong! So nut (nodes): {len(graph.nodes)}, so canh (edges): {len(graph.edges)}")

        # Luu file GraphML neu co yeu cau
        if save_path:
            out_dir = os.path.dirname(save_path)
            if out_dir:
                os.makedirs(out_dir, exist_ok=True)
            ox.save_graphml(graph, filepath=save_path)
            print(f"[OSMDownloader] Da luu do thi vao: {save_path}")

        return graph

    @staticmethod
    def create_synthetic_q7_graph() -> nx.MultiDiGraph:
        """
        Tao do thi mo phong chuan xac mang luoi duong chinh tai Quan 7 & Nha Be.
        Dung cho che do offline, kiem thu tu dong pytest va chay khi mat ket noi mang.
        Bao gom cac truc duong trong yeu:
        - Nguyen Huu Tho, Nguyen Van Linh, Nguyen Thi Thap, Le Van Luong, Huynh Tan Phat.
        """
        G = nx.MultiDiGraph()
        G.graph["crs"] = "epsg:4326"
        G.graph["name"] = "Synthetic Road Graph District 7 & Nha Be"

        # Cac nut giao thong thuc te (lat = y, lon = x) tai Q7, Q8 va Nha Be
        nodes = {
            # Quan 7
            "n_kenhte": {"y": 10.7485, "x": 106.7018, "name": "Cau Kenh Te (Q7)"},
            "n_lotte": {"y": 10.7420, "x": 106.7012, "name": "Lotte Mart Q7"},
            "n_himlam": {"y": 10.7445, "x": 106.6960, "name": "KDC Him Lam (Q7)"},
            "n_nguyenthithap": {"y": 10.7425, "x": 106.6960, "name": "Nguyen Thi Thap - Le Van Luong"},
            "n_tdtu": {"y": 10.7325, "x": 106.6992, "name": "Dai hoc Ton Duc Thang"},
            "n_rmit": {"y": 10.7295, "x": 106.6945, "name": "Dai hoc RMIT"},
            "n_nguyenvanlinh": {"y": 10.7310, "x": 106.7005, "name": "Nguyen Huu Tho - Nguyen Van Linh"},
            "n_rachdia": {"y": 10.7280, "x": 106.6955, "name": "Cau Rach Dia (Q7 - Nha Be)"},
            "n_phumyhung": {"y": 10.7290, "x": 106.7215, "name": "Crescent Mall Phu My Hung"},
            # Nha Be
            "n_nhabe_center": {"y": 10.6950, "x": 106.7050, "name": "Trung tam Nha Be (Huynh Tan Phat)"},
            # Quan 8 (Ket noi truc tiep voi Quan 7 qua Duong Ba Trac va Nguyen Van Linh)
            "n_cauchuy": {"y": 10.7510, "x": 106.6850, "name": "Cau Chu Y (Q8)"},
            "n_duongbatrac": {"y": 10.7460, "x": 106.6890, "name": "Duong Ba Trac (Q8)"},
            "n_phamthehien": {"y": 10.7420, "x": 106.6780, "name": "Pham The Hien (Q8)"},
            "n_taquangbuu": {"y": 10.7380, "x": 106.6720, "name": "Ta Quang Buu (Q8)"},
            "n_quoclo50": {"y": 10.7320, "x": 106.6630, "name": "Quoc Lo 50 (Q8)"}
        }

        for nid, attrs in nodes.items():
            G.add_node(nid, **attrs)

        # Cac doan duong lien ket hai chieu (u, v, length_m, highway_type, name, osmid, maxspeed)
        edges = [
            # Nguyen Huu Tho (Q7)
            ("n_kenhte", "n_lotte", 750.0, "primary", "Nguyen Huu Tho", "osm_nht_1", 60),
            ("n_lotte", "n_nguyenvanlinh", 1250.0, "primary", "Nguyen Huu Tho", "osm_nht_2", 60),
            ("n_nguyenvanlinh", "n_tdtu", 450.0, "primary", "Nguyen Huu Tho", "osm_nht_3", 60),
            ("n_tdtu", "n_rachdia", 600.0, "primary", "Nguyen Huu Tho", "osm_nht_4", 60),
            # Nguyen Thi Thap (Q7)
            ("n_lotte", "n_nguyenthithap", 600.0, "secondary", "Nguyen Thi Thap", "osm_ntt_1", 50),
            ("n_himlam", "n_nguyenthithap", 350.0, "secondary", "Nguyen Thi Thap", "osm_ntt_2", 50),
            # Le Van Luong (Q7)
            ("n_himlam", "n_kenhte", 650.0, "tertiary", "Le Van Luong", "osm_lvl_1", 40),
            ("n_nguyenthithap", "n_rmit", 1450.0, "tertiary", "Le Van Luong", "osm_lvl_2", 40),
            ("n_rmit", "n_rachdia", 350.0, "tertiary", "Le Van Luong", "osm_lvl_3", 40),
            # Nguyen Van Linh (Truc dai lo xuyen Q7 - Q8)
            ("n_rmit", "n_nguyenvanlinh", 700.0, "trunk", "Nguyen Van Linh", "osm_nvl_1", 70),
            ("n_nguyenvanlinh", "n_phumyhung", 2200.0, "trunk", "Nguyen Van Linh", "osm_nvl_2", 70),
            ("n_quoclo50", "n_rmit", 2800.0, "trunk", "Nguyen Van Linh", "osm_nvl_q8", 70),
            # Huynh Tan Phat xuong Nha Be
            ("n_phumyhung", "n_nhabe_center", 4000.0, "primary", "Huynh Tan Phat", "osm_htp_1", 50),
            ("n_rachdia", "n_nhabe_center", 3800.0, "secondary", "Le Van Luong Nha Be", "osm_lvl_nb_1", 40),
            # Quan 8: Duong Ba Trac - Pham The Hien - Ta Quang Buu - Quoc Lo 50
            ("n_cauchuy", "n_duongbatrac", 800.0, "primary", "Duong Ba Trac", "osm_dbt_1", 50),
            ("n_duongbatrac", "n_himlam", 700.0, "secondary", "Duong Ba Trac", "osm_dbt_q7", 50),
            ("n_duongbatrac", "n_phamthehien", 1100.0, "secondary", "Pham The Hien", "osm_pth_1", 40),
            ("n_phamthehien", "n_taquangbuu", 950.0, "secondary", "Ta Quang Buu", "osm_tqb_1", 40),
            ("n_taquangbuu", "n_quoclo50", 1200.0, "primary", "Quoc Lo 50", "osm_ql50_1", 60)
        ]

        for u, v, length, htype, name, osmid, speed in edges:
            G.add_edge(
                u, v,
                key=0,
                length_m=length,
                highway=htype,
                name=name,
                osmid=osmid,
                maxspeed=speed,
                oneway=False
            )
            G.add_edge(
                v, u,
                key=0,
                length_m=length,
                highway=htype,
                name=name,
                osmid=osmid,
                maxspeed=speed,
                oneway=False
            )

        return G


def main():
    parser = argparse.ArgumentParser(description="Script tai mang luoi duong OpenStreetMap Quan 7 & Nha Be.")
    parser.add_argument("--network-type", default="drive", help="Loai mang luoi: 'drive' cho o to va xe may")
    parser.add_argument("--output", default=DEFAULT_RAW_OUTPUT_PATH, help="Duong dan luu file GraphML")
    parser.add_argument("--force-download", action="store_true", help="Bo qua cache, bat buoc tai lai tu OSM")
    parser.add_argument("--synthetic", action="store_true", help="Tao do thi mo phong chuan de kiem thu offline")
    args = parser.parse_args()

    downloader = OSMNetworkDownloader()

    if args.synthetic:
        print("[OSMDownloader] Dang khoi tao do thi mo phong Quan 7 & Nha Be...")
        G = OSMNetworkDownloader.create_synthetic_q7_graph()
        os.makedirs(os.path.dirname(args.output), exist_ok=True)
        nx.write_graphml(G, args.output)
        print(f"[OSMDownloader] Da luu do thi mo phong vao: {args.output}")
        return

    try:
        downloader.download_graph(
            network_type=args.network_type,
            save_path=args.output,
            use_cache=not args.force_download
        )
    except Exception as e:
        print(f"[OSMDownloader] Loi: {e}")
        print("[OSMDownloader] Tu dong chuyen sang khoi tao do thi mo phong de tiep tuc quy trinh...")
        G = OSMNetworkDownloader.create_synthetic_q7_graph()
        os.makedirs(os.path.dirname(args.output), exist_ok=True)
        nx.write_graphml(G, args.output)
        print(f"[OSMDownloader] Da luu do thi du phong vao: {args.output}")


if __name__ == "__main__":
    main()

