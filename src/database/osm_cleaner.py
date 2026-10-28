"""
src/database/osm_cleaner.py
Module loc sach thuoc tinh do thi OpenStreetMap (OSM).
Phu trach boi: Nguyen Van Hai (Data Engineer) - Nhiem vu Thu Ba

Muc dich:
- Xu ly cac gia tri dang danh sach (lists) thuong gap trong OSMnx (vd: ['Nguyen Huu Tho', 'Duong so 1'], ['primary', 'secondary'])
- Chuan hoa ten duong, loai duong (highway type), toc do toi da (maxspeed), he thong mot chieu (oneway)
- Dat ten dai dien hop ly cho cac doan duong chua co ten (unnamed/connectors)
- Chuan bi bo du lieu sach 100% cho bang danh muc road_master(road_id, osmid, name, type)
"""

import ast
import re
from typing import Any, Dict, List, Optional, Tuple
import networkx as nx

# Danh muc phan cap loai duong OSM chuan va thu tu uu tien
HIGHWAY_PRIORITY: Dict[str, int] = {
    "motorway": 1,
    "motorway_link": 2,
    "trunk": 3,
    "trunk_link": 4,
    "primary": 5,
    "primary_link": 6,
    "secondary": 7,
    "secondary_link": 8,
    "tertiary": 9,
    "tertiary_link": 10,
    "unclassified": 11,
    "residential": 12,
    "living_street": 13,
    "service": 14
}

# Toc do mac dinh theo loai duong tai do thi Viet Nam (km/h)
DEFAULT_MAXSPEED_MAP: Dict[str, int] = {
    "motorway": 80,
    "trunk": 70,
    "primary": 60,
    "secondary": 50,
    "tertiary": 40,
    "residential": 30,
    "living_street": 20,
    "service": 20,
    "unclassified": 30
}


class OSMAttributeCleaner:
    """
    Bo loc sach va chuan hoa thuoc tinh du lieu giao thong OpenStreetMap.
    """

    @staticmethod
    def _parse_possible_list(val: Any) -> Any:
        """
        Giai ma gia tri co the o dang list Python, string bieu dien list hoac gia tri don.
        Vi du: "['Nguyen Huu Tho', 'Duong so 1']" -> ['Nguyen Huu Tho', 'Duong so 1']
        """
        if val is None:
            return None
        if isinstance(val, (list, tuple, set)):
            return list(val)
        if isinstance(val, str):
            s = val.strip()
            if (s.startswith("[") and s.endswith("]")) or (s.startswith("(") and s.endswith(")")):
                try:
                    parsed = ast.literal_eval(s)
                    if isinstance(parsed, (list, tuple)):
                        return list(parsed)
                except (ValueError, SyntaxError):
                    # Neu eval khong duoc, tach chuoi theo dau phay
                    inner = s[1:-1]
                    parts = [p.strip().strip("'\"") for p in inner.split(",") if p.strip()]
                    if parts:
                        return parts
        return val

    @classmethod
    def clean_osmid(cls, raw_osmid: Any) -> str:
        """
        Chuan hoa osmid thanh chuoi ID duy nhat.
        Neu osmid la list, lay phan tu dau tien hoac ket hop co trat tu.
        """
        if raw_osmid is None:
            return "unknown_osm"
        parsed = cls._parse_possible_list(raw_osmid)
        if isinstance(parsed, list):
            # Lay osmid dau tien hoac chuoi hop nhat
            valid = [str(item).strip() for item in parsed if item]
            return valid[0] if valid else "unknown_osm"
        return str(raw_osmid).strip()

    @classmethod
    def clean_highway_type(cls, raw_highway: Any) -> str:
        """
        Chuan hoa loai duong OSM (highway) thanh mot gia tri chuoi duy nhat.
        Neu co nhieu loai, uu tien loai duong quan trong nhat (motorway > trunk > primary > ...).
        """
        if raw_highway is None:
            return "unclassified"
        parsed = cls._parse_possible_list(raw_highway)
        if isinstance(parsed, list):
            valid_types = [str(item).strip().lower() for item in parsed if item]
            if not valid_types:
                return "unclassified"
            # Sap xep theo do uu tien
            valid_types.sort(key=lambda t: HIGHWAY_PRIORITY.get(t, 99))
            return valid_types[0]
        
        htype = str(raw_highway).strip().lower()
        return htype if htype else "unclassified"

    @classmethod
    def clean_name(
        cls, 
        raw_name: Any, 
        highway_type: Optional[str] = None,
        default_prefix: str = "Đường nhánh"
    ) -> str:
        """
        Chuan hoa ten duong:
        - Loai bo list (lay ten pho bien / hop le nhat)
        - Loai bo ky tu rac, khoang trang thua
        - Neu ten rong / None: tao ten mang tinh mo ta theo loai duong (vd: 'Đường nội bộ (residential)')
        """
        htype = highway_type or "unclassified"
        if raw_name is None:
            return f"{default_prefix} ({htype})"

        parsed = cls._parse_possible_list(raw_name)
        if isinstance(parsed, list):
            valid_names = [str(item).strip() for item in parsed if item and str(item).strip()]
            if not valid_names:
                return f"{default_prefix} ({htype})"
            # Uu tien ten tieng Viet hoac ten dai hon
            name_candidate = valid_names[0]
        else:
            name_candidate = str(raw_name).strip()

        # Loai bo dau ngoac kep/ngoac don thua o dau cuoi
        name_candidate = name_candidate.strip("'\"` \t\r\n")

        # Kiem tra neu ten bi rong hoac la cac gia tri rac
        if not name_candidate or name_candidate.lower() in ("none", "nan", "null", "unnamed", "no name"):
            return f"{default_prefix} ({htype})"

        return name_candidate

    @classmethod
    def clean_maxspeed(cls, raw_maxspeed: Any, highway_type: str = "residential") -> int:
        """
        Chuan hoa toc do toi da ve so nguyen (km/h).
        Neu khong co, dien gia tri mac dinh theo loai duong.
        """
        if raw_maxspeed is not None:
            parsed = cls._parse_possible_list(raw_maxspeed)
            val_to_check = parsed[0] if isinstance(parsed, list) and parsed else parsed
            if val_to_check is not None:
                # Tim chuoi so dau tien
                match = re.search(r"\d+", str(val_to_check))
                if match:
                    speed = int(match.group(0))
                    if 10 <= speed <= 120:
                        return speed

        # Mac dinh theo loai duong
        clean_type = cls.clean_highway_type(highway_type)
        return DEFAULT_MAXSPEED_MAP.get(clean_type, 40)

    @classmethod
    def clean_oneway(cls, raw_oneway: Any) -> int:
        """
        Chuan hoa thuoc tinh duong mot chieu thanh 0 hoac 1.
        """
        if raw_oneway is None:
            return 0
        parsed = cls._parse_possible_list(raw_oneway)
        val = parsed[0] if isinstance(parsed, list) and parsed else parsed
        s = str(val).strip().lower()
        if s in ("true", "1", "yes", "-1"):
            return 1
        return 0

    @classmethod
    def clean_edge_attributes(cls, edge_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Chuan hoa toan bo thuoc tinh cua mot canh doan duong.
        """
        cleaned = dict(edge_data)

        htype = cls.clean_highway_type(edge_data.get("highway"))
        osmid = cls.clean_osmid(edge_data.get("osmid"))
        name = cls.clean_name(edge_data.get("name"), highway_type=htype)
        maxspeed = cls.clean_maxspeed(edge_data.get("maxspeed"), highway_type=htype)
        oneway = cls.clean_oneway(edge_data.get("oneway"))

        # Do dai canh (length)
        raw_len = edge_data.get("length") or edge_data.get("length_m") or 50.0
        try:
            length_m = round(float(raw_len), 2)
        except (ValueError, TypeError):
            length_m = 50.0

        cleaned.update({
            "osmid": osmid,
            "highway": htype,
            "type": htype,
            "name": name,
            "maxspeed": maxspeed,
            "oneway": oneway,
            "length_m": length_m
        })

        return cleaned

    @classmethod
    def extract_road_master_records(cls, graph: nx.Graph) -> List[Dict[str, Any]]:
        """
        Trich xuat danh muc cac tuyen duong duy nhat (Unique Roads) tu do thi OSMnx
        de nap vao bang road_master(road_id, osmid, name, type).
        Deduplication: Gom nhom theo (osmid, name, type) de tranh trung lap.
        """
        roads_map: Dict[str, Dict[str, Any]] = {}

        edges = graph.edges(data=True)
        for _, _, data in edges:
            cleaned = cls.clean_edge_attributes(data)
            osmid = cleaned["osmid"]
            name = cleaned["name"]
            htype = cleaned["type"]
            maxspeed = cleaned["maxspeed"]
            oneway = cleaned["oneway"]

            # Khoa dinh danh duy nhat cho con duong trong danh muc
            key = f"{osmid}::{name}::{htype}"
            if key not in roads_map:
                roads_map[key] = {
                    "osmid": osmid,
                    "name": name,
                    "type": htype,
                    "maxspeed": maxspeed,
                    "oneway": oneway
                }

        return list(roads_map.values())

    @classmethod
    def clean_graph_attributes(cls, graph: nx.Graph) -> nx.Graph:
        """
        Tra ve mot ban sao do thi voi 100% cac canh da duoc loc sach thuoc tinh.
        """
        cleaned_graph = graph.copy()
        for u, v, k, data in cleaned_graph.edges(keys=True, data=True) if cleaned_graph.is_multigraph() else [(u, v, 0, d) for u, v, d in cleaned_graph.edges(data=True)]:
            cleaned_attrs = cls.clean_edge_attributes(data)
            if cleaned_graph.is_multigraph():
                cleaned_graph[u][v][k].update(cleaned_attrs)
            else:
                cleaned_graph[u][v].update(cleaned_attrs)
        return cleaned_graph

