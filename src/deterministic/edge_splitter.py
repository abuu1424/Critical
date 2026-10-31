"""
src/deterministic/edge_splitter.py
Module chia nhỏ cạnh đồ thị (Edge Splitting / Subdivision) - 100% Deterministic.

Mục đích:
- Giải quyết góp ý của giảng viên: "Trên 1 con đường có khúc ngập khúc không".
- Cắt các đoạn đường dài (> 100m) thành các phân đoạn nhỏ 50m - 100m.
- Nội suy chính xác dọc theo hình học mặt đường thật (LineString WKT geometry) bằng shapely.ops.substring.
- Giúp ánh xạ chuẩn xác Zonal DEM và rủi ro ngập cục bộ dọc tuyến đường.
- Tuân thủ Hard Constraints: hàm tất định, không gọi LLM hay mạng ngoài.
"""

import math
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Any, Optional
import networkx as nx
from shapely import wkt
from shapely.geometry import LineString
from shapely.ops import substring


def haversine_distance(coord1: Tuple[float, float], coord2: Tuple[float, float]) -> float:
    """
    Tính khoảng cách mặt cầu lớn giữa 2 tọa độ GPS (lat, lon) bằng công thức Haversine.
    Đơn vị trả về: mét (m).
    """
    lat1, lon1 = coord1
    lat2, lon2 = coord2
    r_earth = 6371000.0  # Bán kính Trái Đất (m)

    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r_earth * c


def interpolate_segment_points(
    start_coord: Tuple[float, float],
    end_coord: Tuple[float, float],
    fraction: float
) -> Tuple[float, float]:
    """
    Nội suy tuyến tính tọa độ GPS giữa 2 điểm theo tỉ lệ fraction in [0, 1].
    Trả về: (lat, lon).
    """
    lat1, lon1 = start_coord
    lat2, lon2 = end_coord
    interp_lat = lat1 + (lat2 - lat1) * fraction
    interp_lon = lon1 + (lon2 - lon1) * fraction
    return (interp_lat, interp_lon)


@dataclass
class SubEdgeInfo:
    """
    Lưu trữ thông tin của một phân đoạn đường con (Sub-edge) sau khi chia nhỏ.
    """
    sub_edge_id: str
    parent_edge_id: str
    u: str
    v: str
    seg_index: int
    length_m: float
    start_coord: Tuple[float, float]
    end_coord: Tuple[float, float]
    sink_depth_m: float = 0.0
    risk_score: float = 0.0
    attributes: Dict[str, Any] = field(default_factory=dict)


class EdgeSplitter:
    """
    Bộ chia nhỏ cạnh đồ thị giao thông dựa trên ngưỡng chiều dài tối đa.
    """

    def __init__(self, max_length_m: float = 100.0, target_sub_length_m: float = 75.0):
        """
        Khởi tạo EdgeSplitter.
        :param max_length_m: Chiều dài tối đa của 1 cạnh trước khi bị chia nhỏ (mặc định 100.0 m theo yêu cầu).
        :param target_sub_length_m: Độ dài kỳ vọng của phân đoạn con (khoảng 50m - 100m, mặc định 75.0 m).
        """
        if max_length_m <= 0 or target_sub_length_m <= 0:
            raise ValueError("Độ dài ngưỡng phải lớn hơn 0.")
        self.max_length_m = max_length_m
        self.target_sub_length_m = target_sub_length_m

    def calculate_num_segments(self, length_m: float) -> int:
        """
        Xác định số đoạn con cần chia dựa trên chiều dài cạnh.
        - Nếu length_m <= max_length_m: giữ nguyên (1 đoạn).
        - Nếu length_m > max_length_m: chia thành n đoạn sao cho mỗi đoạn ~ 50-100m.
        """
        if length_m <= self.max_length_m:
            return 1
        num_segs = max(2, math.ceil(length_m / self.target_sub_length_m))
        return num_segs

    @staticmethod
    def _orient_linestring(
        geom_wkt: Optional[str],
        u_coords: Tuple[float, float],
        v_coords: Tuple[float, float]
    ) -> Optional[LineString]:
        """
        Đọc WKT LineString (lon, lat) và đảm bảo hướng đi từ u_coords (lat, lon) -> v_coords (lat, lon).
        """
        if not geom_wkt or not isinstance(geom_wkt, str) or "LINESTRING" not in geom_wkt.upper():
            return None
        try:
            geom = wkt.loads(geom_wkt)
            if not isinstance(geom, LineString) or len(geom.coords) < 2:
                return None
            pts = list(geom.coords)
            u_lat, u_lon = u_coords
            v_lat, v_lon = v_coords
            # So sánh khoảng cách bình phương từ đầu/cuối LineString tới u và v
            d_forward = (pts[0][0] - u_lon) ** 2 + (pts[0][1] - u_lat) ** 2 + (pts[-1][0] - v_lon) ** 2 + (pts[-1][1] - v_lat) ** 2
            d_reverse = (pts[-1][0] - u_lon) ** 2 + (pts[-1][1] - u_lat) ** 2 + (pts[0][0] - v_lon) ** 2 + (pts[0][1] - v_lat) ** 2
            if d_reverse < d_forward:
                return LineString(list(reversed(pts)))
            return geom
        except Exception:
            return None

    def split_single_edge(
        self,
        u: str,
        v: str,
        u_coords: Tuple[float, float],
        v_coords: Tuple[float, float],
        edge_data: Dict[str, Any],
        edge_key: Optional[Any] = None
    ) -> List[SubEdgeInfo]:
        """
        Chia nhỏ một cạnh đơn lẻ u -> v thành danh sách các SubEdgeInfo nếu cạnh dài hơn max_length_m.
        Nếu edge_data có thuộc tính 'geometry' (WKT LineString), cắt chính xác dọc theo đường cong mặt đường.
        """
        length_m = float(edge_data.get("length_m", edge_data.get("length", haversine_distance(u_coords, v_coords))))
        parent_id = str(edge_data.get("osmid", f"{u}_{v}"))
        edge_uid = str(edge_data.get("edge_uid", parent_id))
        key_suffix = f"_{edge_key}" if (edge_key is not None and str(edge_key) != "0") else ""
        line_geom = self._orient_linestring(edge_data.get("geometry"), u_coords, v_coords)

        num_segments = self.calculate_num_segments(length_m)
        if num_segments == 1:
            sub_id = f"{edge_uid}_seg0"
            attrs = dict(edge_data)
            attrs.update({
                "parent_edge_id": parent_id,
                "sub_edge_id": sub_id,
                "is_subsegment": False,
                "seg_index": 0,
                "length_m": round(length_m, 2)
            })
            if line_geom is not None:
                attrs["geometry"] = line_geom.wkt
            return [
                SubEdgeInfo(
                    sub_edge_id=sub_id,
                    parent_edge_id=parent_id,
                    u=u,
                    v=v,
                    seg_index=0,
                    length_m=round(length_m, 2),
                    start_coord=u_coords,
                    end_coord=v_coords,
                    sink_depth_m=float(edge_data.get("sink_depth_m", 0.0)),
                    risk_score=float(edge_data.get("risk_score", 0.0)),
                    attributes=attrs
                )
            ]

        # Cạnh dài > max_length_m: Chia thành num_segments đoạn con
        sub_edges: List[SubEdgeInfo] = []
        sub_len = length_m / num_segments
        current_u = u
        current_u_coord = u_coords

        for i in range(num_segments):
            frac_start = i / num_segments
            frac_next = (i + 1) / num_segments
            sub_wkt: Optional[str] = None

            if line_geom is not None:
                sub_geom = substring(line_geom, frac_start, frac_next, normalized=True)
                if isinstance(sub_geom, LineString) and len(sub_geom.coords) >= 2:
                    sub_wkt = sub_geom.wkt
                    end_lon, end_lat = sub_geom.coords[-1][0], sub_geom.coords[-1][1]
                    geom_next_coord = (round(float(end_lat), 6), round(float(end_lon), 6))
                else:
                    geom_next_coord = interpolate_segment_points(u_coords, v_coords, frac_next)
            else:
                geom_next_coord = interpolate_segment_points(u_coords, v_coords, frac_next)

            if i == num_segments - 1:
                next_v = v
                next_v_coord = v_coords
            else:
                next_v = f"{u}_{v}{key_suffix}_sub_{i+1}"
                next_v_coord = geom_next_coord

            sub_id = f"{edge_uid}_seg{i}"
            sub_attrs = dict(edge_data)
            sub_attrs.update({
                "parent_edge_id": parent_id,
                "sub_edge_id": sub_id,
                "is_subsegment": True,
                "seg_index": i,
                "length_m": round(sub_len, 2)
            })
            if sub_wkt is not None:
                sub_attrs["geometry"] = sub_wkt

            sub_edges.append(
                SubEdgeInfo(
                    sub_edge_id=sub_id,
                    parent_edge_id=parent_id,
                    u=current_u,
                    v=next_v,
                    seg_index=i,
                    length_m=round(sub_len, 2),
                    start_coord=current_u_coord,
                    end_coord=next_v_coord,
                    sink_depth_m=float(edge_data.get("sink_depth_m", 0.0)),
                    risk_score=float(edge_data.get("risk_score", 0.0)),
                    attributes=sub_attrs
                )
            )

            current_u = next_v
            current_u_coord = next_v_coord

        return sub_edges

    def subdivide_graph(self, original_graph: nx.Graph) -> nx.Graph:
        """
        Nhận vào một đồ thị NetworkX (hoặc OSMnx Graph) và trả về đồ thị mới đã được
        chia nhỏ các cạnh dài hơn max_length_m thành các đoạn con 50m - 100m.
        Tọa độ các node nội suy được gán vào thuộc tính 'y' (lat) và 'x' (lon).
        Đảm bảo mỗi phân đoạn con có sub_edge_id duy nhất toàn cục (không bị trùng khi nhiều cạnh dùng chung osmid).
        """
        is_directed = original_graph.is_directed()
        is_multigraph = original_graph.is_multigraph()

        if is_multigraph:
            new_graph = nx.MultiDiGraph() if is_directed else nx.MultiGraph()
        else:
            new_graph = nx.DiGraph() if is_directed else nx.Graph()

        # Sao chép thuộc tính đồ thị
        new_graph.graph.update(original_graph.graph)

        # Sao chép các nút ban đầu
        for node, data in original_graph.nodes(data=True):
            node_attrs = dict(data)
            node_attrs["y"] = float(node_attrs.get("y", 10.74))
            node_attrs["x"] = float(node_attrs.get("x", 106.70))
            node_attrs.setdefault("is_interpolated", False)
            new_graph.add_node(str(node) if isinstance(node, str) else node, **node_attrs)

        # Duyệt qua các cạnh để phân tách
        edges_list = (
            list(original_graph.edges(data=True, keys=True))
            if is_multigraph
            else [(u, v, 0, data) for u, v, data in original_graph.edges(data=True)]
        )

        # Đếm tần suất xuất hiện của osmid để phát hiện trường hợp nhiều cạnh OSM dùng chung osmid
        osmid_counts: Dict[str, int] = {}
        for u, v, key, data in edges_list:
            raw_osmid = str(data.get("osmid", f"{u}_{v}"))
            osmid_counts[raw_osmid] = osmid_counts.get(raw_osmid, 0) + 1

        used_edge_uids: set = set()

        for u, v, key, data in edges_list:
            u_node = original_graph.nodes[u]
            v_node = original_graph.nodes[v]
            u_coord = (float(u_node.get("y", 10.74)), float(u_node.get("x", 106.70)))
            v_coord = (float(v_node.get("y", 10.74)), float(v_node.get("x", 106.70)))

            raw_osmid = str(data.get("osmid", f"{u}_{v}"))
            edge_data_copy = dict(data)
            if "edge_uid" not in edge_data_copy:
                if osmid_counts.get(raw_osmid, 0) > 1 or str(key) != "0":
                    candidate_uid = f"{raw_osmid}_{u}_{v}" if str(key) == "0" else f"{raw_osmid}_{u}_{v}_{key}"
                else:
                    candidate_uid = raw_osmid
                if candidate_uid in used_edge_uids:
                    candidate_uid = f"{raw_osmid}_{u}_{v}_{key}"
                used_edge_uids.add(candidate_uid)
                edge_data_copy["edge_uid"] = candidate_uid

            sub_segments = self.split_single_edge(
                u=str(u),
                v=str(v),
                u_coords=u_coord,
                v_coords=v_coord,
                edge_data=edge_data_copy,
                edge_key=key
            )

            for seg in sub_segments:
                # Đảm bảo các node trung gian được thêm vào đồ thị kèm tọa độ (lat, lon)
                if seg.u not in new_graph:
                    new_graph.add_node(seg.u, y=seg.start_coord[0], x=seg.start_coord[1], is_interpolated=True)
                if seg.v not in new_graph:
                    new_graph.add_node(seg.v, y=seg.end_coord[0], x=seg.end_coord[1], is_interpolated=True)

                seg_attrs = dict(seg.attributes)
                seg_attrs["orig_key"] = str(key)
                if is_multigraph:
                    new_graph.add_edge(seg.u, seg.v, key=seg.sub_edge_id, **seg_attrs)
                else:
                    new_graph.add_edge(seg.u, seg.v, **seg_attrs)

        return new_graph
