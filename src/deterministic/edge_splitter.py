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
import sys
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Any, Optional, Set, FrozenSet
import networkx as nx
from shapely import wkt
from shapely import wkt as shapely_wkt
from shapely.geometry import LineString
from shapely.ops import substring

# [Nhiệm vụ Thứ Năm - Tuần 2] Tập thuộc tính thiết yếu cần giữ lại trong RAM cho thuật toán tìm đường & hiển thị
ESSENTIAL_NODE_ATTRS: FrozenSet[str] = frozenset({
    "y",
    "x",
    "name",
    "is_interpolated",
    "virtual_id",
    "elevation_m",
})

ESSENTIAL_EDGE_ATTRS: FrozenSet[str] = frozenset({
    "length_m",
    "name",
    "risk_score",
    "sink_depth_m",
    "elevation_m",
    "water_depth_m",
    "geometry",
    "sub_edge_id",
    "parent_edge_id",
    "is_subsegment",
    "seg_index",
    "key_id",
    "orig_key",
    "oneway",
})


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
    fraction: float,
    line_geom: Optional[LineString] = None
) -> Tuple[float, float]:
    """
    Nội suy tọa độ GPS giữa 2 điểm theo tỉ lệ fraction in [0, 1] bằng Shapely LineString.
    Nếu có line_geom (đường cong WKT từ OSM), nội suy dọc theo đường cong thực tế.
    Trả về: (lat, lon).
    """
    fraction = max(0.0, min(1.0, float(fraction)))
    if line_geom is not None and not line_geom.is_empty:
        pt = line_geom.interpolate(fraction, normalized=True)
        return (float(pt.y), float(pt.x))

    lat1, lon1 = start_coord
    lat2, lon2 = end_coord
    line = LineString([(lon1, lat1), (lon2, lat2)])
    pt = line.interpolate(fraction, normalized=True)
    return (float(pt.y), float(pt.x))


def parse_edge_linestring(
    u_coords: Tuple[float, float],
    v_coords: Tuple[float, float],
    edge_data: Dict[str, Any]
) -> LineString:
    """
    Trích xuất đối tượng Shapely LineString (lon, lat) từ thuộc tính 'geometry' hoặc 'geom'
    của cạnh OSM; nếu không có thì khởi tạo đoạn thẳng nối u_coords -> v_coords.
    """
    raw_geom = edge_data.get("geometry") or edge_data.get("geom")
    if isinstance(raw_geom, LineString) and not raw_geom.is_empty:
        return raw_geom
    if isinstance(raw_geom, str) and "LINESTRING" in raw_geom.upper():
        try:
            parsed = shapely_wkt.loads(raw_geom)
            if isinstance(parsed, LineString) and not parsed.is_empty:
                return parsed
        except Exception:
            pass
    lat1, lon1 = u_coords
    lat2, lon2 = v_coords
    return LineString([(lon1, lat1), (lon2, lat2)])


# // Pattern A2: Local sink — Xác định hố trũng cục bộ trên từng phân đoạn 50-100m
def compute_relative_sink_depth(
    junction_start_elev_m: float,
    junction_end_elev_m: float,
    segment_elev_m: float,
    fraction: float = 0.5,
    max_reference_depth_m: float = 1.50
) -> Tuple[float, float]:
    """
    [Nhiệm vụ Thứ Năm | Pattern A2: Local sink]
    Tính độ trũng tương đối (Delta h) giữa giao lộ và đoạn đường con:
        Delta_h = max(0.0, h_giao_lo - h_doan_con)
    trong đó h_giao_lo được nội suy tuyến tính giữa cao độ đầu đường (h_u) và cuối đường (h_v)
    tại vị trí tương đối fraction in [0, 1].
    Trả về: (sink_depth_m, risk_score).
    """
    frac = max(0.0, min(1.0, float(fraction)))
    h_u = float(junction_start_elev_m)
    h_v = float(junction_end_elev_m)
    h_giao_lo = h_u + (h_v - h_u) * frac

    delta_h = max(0.0, round(h_giao_lo - float(segment_elev_m), 3))
    if delta_h <= 0.0:
        risk_score = 0.05
    else:
        ref_depth = max(0.10, float(max_reference_depth_m))
        risk_score = min(1.0, max(0.05, round(delta_h / ref_depth, 2)))

    return (delta_h, risk_score)


@dataclass
class SubEdgeInfo:
    """
    Lưu trữ thông tin của một phân đoạn đường con (Sub-edge) sau khi chia nhỏ.
    Bộ định danh duy nhất: unique_id = (u, v, key, seg_index).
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
    key: int = 0
    virtual_u_id: Optional[int] = None
    virtual_v_id: Optional[int] = None
    geom_wkt: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)

    @property
    def unique_id(self) -> Tuple[str, str, int, int]:
        """Bộ định danh duy nhất (u, v, key, seg_idx) cho từng đoạn cắt."""
        return (str(self.u), str(self.v), int(self.key), int(self.seg_index))


class EdgeSplitter:
    """
    Bộ chia nhỏ cạnh đồ thị giao thông dựa trên ngưỡng chiều dài tối đa (Shapely LineString).
    """

    def __init__(
        self,
        max_length_m: float = 100.0,
        target_sub_length_m: float = 75.0,
        use_negative_virtual_ids: bool = False
    ):
        """
        Khởi tạo EdgeSplitter.
        :param max_length_m: Chiều dài tối đa của 1 cạnh trước khi bị chia nhỏ (mặc định 100.0 m theo yêu cầu).
        :param target_sub_length_m: Độ dài kỳ vọng của phân đoạn con (khoảng 50m - 100m, mặc định 75.0 m).
        :param use_negative_virtual_ids: Nếu True, đặt tên đỉnh giả trực tiếp là '-1', '-2',...
        """
        if max_length_m <= 0 or target_sub_length_m <= 0:
            raise ValueError("Độ dài ngưỡng phải lớn hơn 0.")
        self.max_length_m = max_length_m
        self.target_sub_length_m = target_sub_length_m
        self.use_negative_virtual_ids = use_negative_virtual_ids
        self._next_virtual_node_id: int = -1
        self._used_sub_edge_ids: Set[str] = set()

    def reset_state(self) -> None:
        """Đặt lại bộ đếm ID nút giả âm (-1, -2,...) và tập khóa sub_edge_id."""
        self._next_virtual_node_id = -1
        self._used_sub_edge_ids.clear()

    def _allocate_virtual_node_id(self) -> int:
        """Cấp phát ID số nguyên âm (-1, -2, -3,...) cho nút giả trung gian."""
        vid = self._next_virtual_node_id
        self._next_virtual_node_id -= 1
        return vid

    def _make_unique_sub_edge_id(
        self,
        parent_id: str,
        u: str,
        v: str,
        key: int,
        seg_index: int,
        include_uv_in_id: bool = False
    ) -> str:
        """
        Tạo mã định danh sub_edge_id duy nhất, tránh ghi đè khi nhiều cạnh OSM
        cùng chia sẻ chung một osmid (hoặc cạnh 2 chiều u->v và v->u).
        """
        base_id = (
            f"{parent_id}_{u}_{v}_{key}_seg{seg_index}"
            if include_uv_in_id
            else f"{parent_id}_seg{seg_index}"
        )
        if base_id not in self._used_sub_edge_ids:
            self._used_sub_edge_ids.add(base_id)
            return base_id

        # Nếu base_id đã tồn tại (do nhiều cạnh có cùng osmid), gắn thêm (u, v, key)
        disambiguated_id = f"{parent_id}_{u}_{v}_{key}_seg{seg_index}"
        if disambiguated_id not in self._used_sub_edge_ids:
            self._used_sub_edge_ids.add(disambiguated_id)
            return disambiguated_id

        counter = 1
        while f"{disambiguated_id}_{counter}" in self._used_sub_edge_ids:
            counter += 1
        final_id = f"{disambiguated_id}_{counter}"
        self._used_sub_edge_ids.add(final_id)
        return final_id

    @staticmethod
    def _extract_edge_length_m(
        u_coords: Tuple[float, float],
        v_coords: Tuple[float, float],
        edge_data: Dict[str, Any]
    ) -> float:
        """
        Đọc chiều dài cạnh (m) từ 'length_m' hoặc 'length' (chuẩn OSMnx).
        Nếu không có hoặc không hợp lệ thì tính bằng khoảng cách Haversine.
        """
        for attr_key in ("length_m", "length"):
            raw_val = edge_data.get(attr_key)
            if raw_val is not None:
                try:
                    val = float(raw_val)
                    if val > 0:
                        return val
                except (ValueError, TypeError):
                    continue
        return haversine_distance(u_coords, v_coords)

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

    # // Pattern A2: Local sink — Thuật toán cắt cạnh dài > 100m thành các đoạn con 50-100m bằng Shapely
    def split_single_edge(
        self,
        u: str,
        v: str,
        u_coords: Tuple[float, float],
        v_coords: Tuple[float, float],
        edge_data: Dict[str, Any],
        key: int = 0,
        include_uv_in_id: bool = False,
        edge_key: Optional[Any] = None
    ) -> List[SubEdgeInfo]:
        """
        [Pattern A2: Local sink] Chia nhỏ một cạnh đơn lẻ u -> v thành danh sách các SubEdgeInfo
        nếu cạnh dài hơn max_length_m (50-100m) để định vị chính xác hố trũng cục bộ giữa đường.
        Sử dụng shapely.ops.substring và interpolate trên LineString để bám sát hình học đường cong.
        """
        u_str, v_str = str(u), str(v)
        effective_key = edge_key if edge_key is not None else key
        key_int = int(effective_key) if str(effective_key).lstrip("-").isdigit() else 0
        length_m = self._extract_edge_length_m(u_coords, v_coords, edge_data)
        raw_osmid = edge_data.get("osmid")
        if isinstance(raw_osmid, (list, tuple)) and raw_osmid:
            parent_id = str(raw_osmid[0])
        elif raw_osmid is not None and str(raw_osmid).strip() != "":
            parent_id = str(raw_osmid)
        else:
            parent_id = f"{u_str}_{v_str}"

        edge_uid = str(edge_data.get("edge_uid", parent_id))
        oriented_geom = self._orient_linestring(edge_data.get("geometry"), u_coords, v_coords)
        line_geom = oriented_geom if oriented_geom is not None else parse_edge_linestring(u_coords, v_coords, edge_data)
        num_segments = self.calculate_num_segments(length_m)

        if num_segments == 1:
            sub_id = self._make_unique_sub_edge_id(
                parent_id=edge_uid,
                u=u_str,
                v=v_str,
                key=key_int,
                seg_index=0,
                include_uv_in_id=include_uv_in_id
            )
            single_attrs = dict(edge_data)
            single_attrs.pop("key", None)
            single_attrs.update({
                "parent_edge_id": parent_id,
                "sub_edge_id": sub_id,
                "is_subsegment": False,
                "seg_index": 0,
                "key_id": key_int,
                "unique_id": f"({u_str}, {v_str}, {key_int}, 0)",
                "length_m": round(length_m, 2),
                "geometry": line_geom.wkt
            })
            return [
                SubEdgeInfo(
                    sub_edge_id=sub_id,
                    parent_edge_id=parent_id,
                    u=u_str,
                    v=v_str,
                    seg_index=0,
                    length_m=round(length_m, 2),
                    start_coord=u_coords,
                    end_coord=v_coords,
                    sink_depth_m=float(edge_data.get("sink_depth_m", 0.0)),
                    risk_score=float(edge_data.get("risk_score", 0.0)),
                    key=key_int,
                    virtual_u_id=None,
                    virtual_v_id=None,
                    geom_wkt=line_geom.wkt,
                    attributes=single_attrs
                )
            ]

        # Cạnh dài > max_length_m: Chia thành num_segments đoạn con bằng shapely.ops.substring
        sub_edges: List[SubEdgeInfo] = []
        sub_len = length_m / num_segments
        current_u = u_str
        current_u_coord = u_coords
        current_virtual_u: Optional[int] = None

        for i in range(num_segments):
            frac_start = i / num_segments
            frac_next = (i + 1) / num_segments
            sub_line = substring(line_geom, frac_start, frac_next, normalized=True)

            if i == num_segments - 1:
                next_v = v_str
                next_v_coord = v_coords
                next_virtual_v: Optional[int] = None
            else:
                next_virtual_v = self._allocate_virtual_node_id()
                if self.use_negative_virtual_ids:
                    next_v = str(next_virtual_v)
                else:
                    key_suffix = f"_k{key_int}" if key_int != 0 else ""
                    next_v = f"{u_str}_{v_str}{key_suffix}_sub_{i+1}"
                next_v_coord = interpolate_segment_points(
                    u_coords, v_coords, frac_next, line_geom=line_geom
                )

            sub_id = self._make_unique_sub_edge_id(
                parent_id=edge_uid,
                u=u_str,
                v=v_str,
                key=key_int,
                seg_index=i,
                include_uv_in_id=include_uv_in_id
            )
            sub_wkt = sub_line.wkt if isinstance(sub_line, LineString) else line_geom.wkt

            sub_attrs = dict(edge_data)
            sub_attrs.pop("key", None)
            sub_attrs.update({
                "parent_edge_id": parent_id,
                "sub_edge_id": sub_id,
                "is_subsegment": True,
                "seg_index": i,
                "key_id": key_int,
                "unique_id": f"({current_u}, {next_v}, {key_int}, {i})",
                "virtual_u_id": current_virtual_u if current_virtual_u is not None else "",
                "virtual_v_id": next_virtual_v if next_virtual_v is not None else "",
                "length_m": round(sub_len, 2),
                "geometry": sub_wkt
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
                    key=key_int,
                    virtual_u_id=current_virtual_u,
                    virtual_v_id=next_virtual_v,
                    geom_wkt=sub_wkt,
                    attributes=sub_attrs
                )
            )

            current_u = next_v
            current_u_coord = next_v_coord
            current_virtual_u = next_virtual_v

        if "u_elev_m" in edge_data and "v_elev_m" in edge_data and "segment_elevations_m" in edge_data:
            self.update_adjacent_relative_sink_depths(
                sub_edges=sub_edges,
                junction_start_elev_m=float(edge_data["u_elev_m"]),
                junction_end_elev_m=float(edge_data["v_elev_m"]),
                segment_elevations_m=list(edge_data["segment_elevations_m"])
            )

        return sub_edges

    @staticmethod
    def update_adjacent_relative_sink_depths(
        sub_edges: List[SubEdgeInfo],
        junction_start_elev_m: float,
        junction_end_elev_m: float,
        segment_elevations_m: List[float]
    ) -> List[SubEdgeInfo]:
        """
        [Nhiệm vụ Thứ Năm] Cập nhật độ trũng tương đối (Delta h = h_giao_lo - h_doan_con)
        và điểm rủi ro R_e cho danh sách các đoạn đường liền kề dọc theo tuyến đường.
        """
        n = len(sub_edges)
        if n == 0 or not segment_elevations_m:
            return sub_edges

        for idx, seg in enumerate(sub_edges):
            seg_elev = float(segment_elevations_m[min(idx, len(segment_elevations_m) - 1)])
            mid_fraction = (idx + 0.5) / n
            sink_m, risk = compute_relative_sink_depth(
                junction_start_elev_m=junction_start_elev_m,
                junction_end_elev_m=junction_end_elev_m,
                segment_elev_m=seg_elev,
                fraction=mid_fraction
            )
            seg.sink_depth_m = sink_m
            seg.risk_score = risk
            seg.attributes["sink_depth_m"] = sink_m
            seg.attributes["risk_score"] = risk
            seg.attributes["elevation_m"] = round(seg_elev, 3)

        return sub_edges

    def subdivide_graph(self, original_graph: nx.Graph) -> nx.Graph:
        """
        Nhận vào một đồ thị NetworkX (hoặc OSMnx Graph) và trả về đồ thị mới đã được
        chia nhỏ các cạnh dài hơn max_length_m thành các đoạn con 50m - 100m.
        Tọa độ các node nội suy được gán vào thuộc tính 'y' (lat), 'x' (lon) và 'virtual_id' (số âm).
        Đảm bảo mỗi phân đoạn con có sub_edge_id duy nhất toàn cục (không bị trùng khi nhiều cạnh dùng chung osmid).
        """
        self.reset_state()
        is_directed = original_graph.is_directed()
        is_multigraph = original_graph.is_multigraph()

        if is_multigraph:
            new_graph = nx.MultiDiGraph() if is_directed else nx.MultiGraph()
        else:
            new_graph = nx.DiGraph() if is_directed else nx.Graph()

        # Sao chép thuộc tính đồ thị
        new_graph.graph.update(original_graph.graph)

        # Ánh xạ chuẩn hóa ID nút về str để tránh trùng lặp giữa int và str
        for node, data in original_graph.nodes(data=True):
            node_attrs = dict(data)
            node_attrs["y"] = float(node_attrs.get("y", 10.74))
            node_attrs["x"] = float(node_attrs.get("x", 106.70))
            node_attrs.setdefault("is_interpolated", False)
            new_graph.add_node(str(node), **node_attrs)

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
                key=key,
                edge_key=key
            )

            for seg in sub_segments:
                # Đảm bảo các node trung gian được thêm vào đồ thị kèm tọa độ (lat, lon) và virtual_id âm
                if seg.u not in new_graph:
                    node_attrs_u: Dict[str, Any] = {
                        "y": seg.start_coord[0],
                        "x": seg.start_coord[1],
                        "is_interpolated": True,
                    }
                    if seg.virtual_u_id is not None:
                        node_attrs_u["virtual_id"] = seg.virtual_u_id
                    new_graph.add_node(seg.u, **node_attrs_u)

                if seg.v not in new_graph:
                    node_attrs_v: Dict[str, Any] = {
                        "y": seg.end_coord[0],
                        "x": seg.end_coord[1],
                        "is_interpolated": True,
                    }
                    if seg.virtual_v_id is not None:
                        node_attrs_v["virtual_id"] = seg.virtual_v_id
                    new_graph.add_node(seg.v, **node_attrs_v)

                seg_attrs = dict(seg.attributes)
                seg_attrs["orig_key"] = str(key)
                if is_multigraph:
                    new_graph.add_edge(seg.u, seg.v, key=seg.sub_edge_id, **seg_attrs)
                else:
                    new_graph.add_edge(seg.u, seg.v, **seg_attrs)

        return new_graph


def estimate_graph_attribute_bytes(graph: nx.Graph) -> int:
    """
    [Nhiệm vụ Thứ Năm - Tuần 2] Ước lượng dung lượng bộ nhớ RAM (bytes) của toàn bộ
    từ điển thuộc tính đỉnh (nodes) và cạnh (edges) trong đồ thị NetworkX.

    Input:
        - graph (nx.Graph): Đồ thị NetworkX cần đo dung lượng thuộc tính.
    Output:
        - int: Tổng dung lượng bộ nhớ xấp xỉ (tính theo bytes).
    """
    total_bytes = sys.getsizeof(graph.graph)
    for node_id, n_attrs in graph.nodes(data=True):
        total_bytes += sys.getsizeof(node_id) + sys.getsizeof(n_attrs)
        for k, v in n_attrs.items():
            total_bytes += sys.getsizeof(k) + sys.getsizeof(v)

    for _, _, e_attrs in graph.edges(data=True):
        total_bytes += sys.getsizeof(e_attrs)
        for k, v in e_attrs.items():
            total_bytes += sys.getsizeof(k) + sys.getsizeof(v)

    return total_bytes


def prune_bloated_graph_attributes(
    graph: nx.Graph,
    keep_geometry: bool = True,
    extra_allowed_edge_keys: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    [Nhiệm vụ Thứ Năm - Tuần 2] Tối ưu hóa bộ nhớ RAM bằng cách xóa bỏ các thuộc tính
    OSM cồng kềnh, dư thừa khỏi các đỉnh và cạnh của đồ thị trong bộ nhớ (in-place).

    Các thuộc tính rác thường gặp từ OSMnx như: 'highway', 'lanes', 'ref', 'bridge',
    'tunnel', 'access', 'service', 'width', 'maxspeed', 'reversed', 'osmid', 'edge_uid',
    'unique_id', 'virtual_u_id', 'virtual_v_id', 'historical_flood_Dynamic'... sẽ bị
    dọn sạch sau khi đã chuẩn hóa thành các chỉ số cốt lõi (length_m, risk_score, sink_depth_m).

    Input:
        - graph (nx.Graph): Đồ thị NetworkX trong RAM cần thu gọn thuộc tính.
        - keep_geometry (bool): Nếu True (mặc định), giữ lại chuỗi WKT 'geometry' để vẽ bản đồ;
          nếu False, xóa luôn 'geometry' để tiết kiệm RAM tối đa cho chế độ thuần tìm đường.
        - extra_allowed_edge_keys (Optional[Set[str]]): Tập khóa thuộc tính cạnh bổ sung muốn giữ lại.
    Output:
        - Dict[str, Any]: Báo cáo thống kê kết quả tối ưu hóa bộ nhớ gồm:
          {
              "removed_node_attr_count": int,
              "removed_edge_attr_count": int,
              "bytes_before": int,
              "bytes_after": int,
              "memory_saved_bytes": int,
              "memory_saved_percent": float,
          }
    """
    bytes_before = estimate_graph_attribute_bytes(graph)

    allowed_edge_keys: Set[str] = set(ESSENTIAL_EDGE_ATTRS)
    if not keep_geometry:
        allowed_edge_keys.discard("geometry")
    if extra_allowed_edge_keys:
        allowed_edge_keys.update(extra_allowed_edge_keys)

    removed_node_attrs = 0
    for _, n_attrs in graph.nodes(data=True):
        stale_keys = [k for k in list(n_attrs.keys()) if k not in ESSENTIAL_NODE_ATTRS]
        for k in stale_keys:
            n_attrs.pop(k, None)
            removed_node_attrs += 1

    removed_edge_attrs = 0
    for _, _, e_attrs in graph.edges(data=True):
        # Đảm bảo length_m đã được chuẩn hóa trước khi xóa 'length'
        if "length_m" not in e_attrs and "length" in e_attrs:
            try:
                e_attrs["length_m"] = round(float(e_attrs["length"]), 2)
            except (ValueError, TypeError):
                pass

        stale_e_keys = [k for k in list(e_attrs.keys()) if k not in allowed_edge_keys]
        for k in stale_e_keys:
            e_attrs.pop(k, None)
            removed_edge_attrs += 1

    bytes_after = estimate_graph_attribute_bytes(graph)
    saved_bytes = max(0, bytes_before - bytes_after)
    saved_pct = (saved_bytes / bytes_before * 100.0) if bytes_before > 0 else 0.0

    return {
        "removed_node_attr_count": removed_node_attrs,
        "removed_edge_attr_count": removed_edge_attrs,
        "bytes_before": bytes_before,
        "bytes_after": bytes_after,
        "memory_saved_bytes": saved_bytes,
        "memory_saved_percent": round(saved_pct, 2),
    }


__all__ = [
    "ESSENTIAL_NODE_ATTRS",
    "ESSENTIAL_EDGE_ATTRS",
    "haversine_distance",
    "interpolate_segment_points",
    "parse_edge_linestring",
    "compute_relative_sink_depth",
    "estimate_graph_attribute_bytes",
    "prune_bloated_graph_attributes",
    "SubEdgeInfo",
    "EdgeSplitter",
]
