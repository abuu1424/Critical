"""
src/deterministic/edge_splitter.py
Module chia nhỏ cạnh đồ thị (Edge Splitting / Subdivision) - 100% Deterministic.

Mục đích:
- Giải quyết góp ý của giảng viên: "Trên 1 con đường có khúc ngập khúc không".
- Cắt các đoạn đường dài (> 100m) thành các phân đoạn nhỏ 50m - 100m.
- Giúp ánh xạ chuẩn xác Zonal DEM và rủi ro ngập cục bộ dọc tuyến đường.
- Tuân thủ Hard Constraints: hàm tất định, không gọi LLM hay mạng ngoài.
"""

import math
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Any, Optional
import networkx as nx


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

    def split_single_edge(
        self,
        u: str,
        v: str,
        u_coords: Tuple[float, float],
        v_coords: Tuple[float, float],
        edge_data: Dict[str, Any]
    ) -> List[SubEdgeInfo]:
        """
        Chia nhỏ một cạnh đơn lẻ u -> v thành danh sách các SubEdgeInfo nếu cạnh dài hơn max_length_m.
        """
        length_m = float(edge_data.get("length_m", haversine_distance(u_coords, v_coords)))
        parent_id = str(edge_data.get("osmid", f"{u}_{v}"))

        num_segments = self.calculate_num_segments(length_m)
        if num_segments == 1:
            sub_id = f"{parent_id}_seg0"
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
                    attributes=dict(edge_data)
                )
            ]

        # Cạnh dài > max_length_m: Chia thành num_segments đoạn con
        sub_edges: List[SubEdgeInfo] = []
        sub_len = length_m / num_segments
        current_u = u
        current_u_coord = u_coords

        for i in range(num_segments):
            frac_next = (i + 1) / num_segments
            if i == num_segments - 1:
                next_v = v
                next_v_coord = v_coords
            else:
                next_v = f"{u}_{v}_sub_{i+1}"
                next_v_coord = interpolate_segment_points(u_coords, v_coords, frac_next)

            sub_id = f"{parent_id}_seg{i}"
            sub_attrs = dict(edge_data)
            sub_attrs.update({
                "parent_edge_id": parent_id,
                "sub_edge_id": sub_id,
                "is_subsegment": True,
                "seg_index": i,
                "length_m": round(sub_len, 2)
            })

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
            new_graph.add_node(node, **data)

        # Duyệt qua các cạnh để phân tách
        edges_to_process = (
            original_graph.edges(data=True, keys=True) 
            if is_multigraph 
            else original_graph.edges(data=True)
        )

        for item in edges_to_process:
            if is_multigraph:
                u, v, key, data = item
            else:
                u, v, data = item
                key = 0

            u_node = original_graph.nodes[u]
            v_node = original_graph.nodes[v]
            u_coord = (float(u_node.get("y", 0.0)), float(u_node.get("x", 0.0)))
            v_coord = (float(v_node.get("y", 0.0)), float(v_node.get("x", 0.0)))

            sub_segments = self.split_single_edge(
                u=str(u),
                v=str(v),
                u_coords=u_coord,
                v_coords=v_coord,
                edge_data=data
            )

            for seg in sub_segments:
                # Đảm bảo các node trung gian được thêm vào đồ thị kèm tọa độ (lat, lon)
                if seg.u not in new_graph:
                    new_graph.add_node(seg.u, y=seg.start_coord[0], x=seg.start_coord[1], is_interpolated=True)
                if seg.v not in new_graph:
                    new_graph.add_node(seg.v, y=seg.end_coord[0], x=seg.end_coord[1], is_interpolated=True)

                if is_multigraph:
                    new_graph.add_edge(seg.u, seg.v, key=seg.sub_edge_id, **seg.attributes)
                else:
                    new_graph.add_edge(seg.u, seg.v, **seg.attributes)

        return new_graph
