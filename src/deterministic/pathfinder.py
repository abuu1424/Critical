"""
src/deterministic/pathfinder.py
Thuật toán tìm đường Dijkstra đa mục tiêu trên đồ thị giao thông OpenStreetMap.
Tìm song song 2 tuyến đường:
1. Tuyến ngắn nhất truyền thống (P_short): tối ưu thuần túy theo chiều dài vật lý L_e.
2. Tuyến tránh ngập an toàn (P_safe): tối ưu theo hàm trọng số vật lý kết hợp:
   - Công thức phạt ngập chuẩn (Thứ Sáu): W_e = L_e * (1 + min(4, beta * R_e))
   - Điểm rủi ro ngập địa hình (R_e) & Độ trũng lòng chảo (sink_depth_m),
   - Hệ số khuếch đại lượng mưa (gamma_rain) & Đỉnh triều cường (tide_level),
   - Ngưỡng gầm xe / chiều cao ống pô an toàn (VehicleType.safe_clearance_m).
3. Bám khít lòng đường thật 100% (WKT LineString geometry) và xuất bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation).
"""

from collections.abc import Mapping
from functools import lru_cache
import heapq
import math
import os
import re
import time
import zlib
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple
import networkx as nx
from shapely import STRtree, wkt
from shapely.affinity import scale
from shapely.geometry import LineString, Point, box
from shapely.ops import substring

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RainLevel,
    VehicleType,
)
from src.deterministic.spatial_utils import SpatialService, strip_vietnamese_accents
from src.deterministic.route_verifier import estimate_water_depth, verify_selected_edges
from src.deterministic.edge_splitter import (
    EdgeSplitter,
    prune_bloated_graph_attributes,
)
from src.deterministic.osm_corridor_geometries import (
    OSM_CORRIDOR_NODES,
    OSM_BASE_EDGES,
    OSM_EXTRA_EDGES,
)

# [Nhiệm vụ Tuần 3] Hằng số chuẩn cho mô hình rủi ro thủy văn toàn diện
DEFAULT_W_RAIN: float = 0.60
DEFAULT_W_TIDE: float = 0.40
DEFAULT_ROAD_CAMBER_DELTA_H_M: float = 0.10


class _OverlayNodeMap(Mapping):
    """Chỉ mục nút read-only hợp nhất giữa đồ thị gốc và các nút cắt cạnh ảo theo truy vấn."""

    __slots__ = ("_base", "_extra")

    def __init__(self, base: Mapping, extra: Dict[Any, Dict[str, Any]]) -> None:
        self._base = base
        self._extra = extra

    def __contains__(self, key: Any) -> bool:
        return key in self._extra or key in self._base

    def __getitem__(self, key: Any) -> Dict[str, Any]:
        if key in self._extra:
            return self._extra[key]
        return self._base[key]

    def get(self, key: Any, default: Any = None) -> Any:
        if key in self._extra:
            return self._extra[key]
        return self._base.get(key, default)

    def __iter__(self):
        yield from self._extra
        for key in self._base:
            if key not in self._extra:
                yield key

    def __len__(self) -> int:
        return len(self._base) + sum(1 for key in self._extra if key not in self._base)

    def __call__(self, data: bool = False):
        if data:
            for key in self:
                yield (key, self[key])
        else:
            yield from self


class _MergedNbrMap(Mapping):
    """Ánh xạ kề read-only hợp nhất cạnh gốc và cạnh tách động cho cùng một đỉnh u."""

    __slots__ = ("_base_nbrs", "_extra_nbrs")

    def __init__(self, base_nbrs: Mapping, extra_nbrs: Dict[Any, Any]) -> None:
        self._base_nbrs = base_nbrs
        self._extra_nbrs = extra_nbrs

    def __contains__(self, key: Any) -> bool:
        return key in self._extra_nbrs or key in self._base_nbrs

    def __getitem__(self, key: Any) -> Any:
        if key in self._extra_nbrs:
            return self._extra_nbrs[key]
        return self._base_nbrs[key]

    def __iter__(self):
        yield from self._extra_nbrs
        for key in self._base_nbrs:
            if key not in self._extra_nbrs:
                yield key

    def __len__(self) -> int:
        return len(self._base_nbrs) + sum(1 for key in self._extra_nbrs if key not in self._base_nbrs)

    def items(self):
        for key, val in self._extra_nbrs.items():
            yield key, val
        for key, val in self._base_nbrs.items():
            if key not in self._extra_nbrs:
                yield key, val


class _OverlayAdjMap(Mapping):
    """Danh sách kề read-only O(1) theo truy vấn, không sao chép hay làm biến đổi đồ thị gốc."""

    __slots__ = (
        "_base_adj",
        "_extra_adj",
        "_extra_nodes",
        "_nbr_cache",
        "_fast_raw_adj",
        "_fast_node_ok",
        "_fast_edge_ok",
    )

    def __init__(
        self,
        base_graph: Any,
        extra_adj: Dict[Any, Dict[Any, Any]],
        extra_nodes: Dict[Any, Dict[str, Any]],
    ) -> None:
        self._base_adj = base_graph._adj
        self._extra_adj = extra_adj
        self._extra_nodes = extra_nodes
        self._nbr_cache: Dict[Any, Mapping] = {}
        root_g = getattr(base_graph, "_graph", None)
        if (
            root_g is not None
            and not base_graph.is_multigraph()
            and hasattr(base_graph, "_NODE_OK")
            and hasattr(base_graph, "_EDGE_OK")
        ):
            self._fast_raw_adj = root_g._adj
            self._fast_node_ok = base_graph._NODE_OK
            self._fast_edge_ok = base_graph._EDGE_OK
        else:
            self._fast_raw_adj = None
            self._fast_node_ok = None
            self._fast_edge_ok = None

    def __contains__(self, u: Any) -> bool:
        return u in self._extra_adj or u in self._extra_nodes or u in self._base_adj

    def __getitem__(self, u: Any) -> Mapping:
        cached = self._nbr_cache.get(u)
        if cached is not None:
            return cached
        if self._fast_raw_adj is not None:
            in_extra = u in self._extra_adj
            if u in self._fast_raw_adj and self._fast_node_ok(u):
                node_ok = self._fast_node_ok
                edge_ok = self._fast_edge_ok
                nbrs = {
                    v: d
                    for v, d in self._fast_raw_adj[u].items()
                    if node_ok(v) and edge_ok(u, v)
                }
                if in_extra:
                    nbrs.update(self._extra_adj[u])
                self._nbr_cache[u] = nbrs
                return nbrs
            if in_extra:
                res = self._extra_adj[u]
                self._nbr_cache[u] = res
                return res
            if u in self._extra_nodes:
                return {}
            raise KeyError(u)
        in_extra = u in self._extra_adj
        in_base = u in self._base_adj
        if in_extra and in_base:
            res = _MergedNbrMap(self._base_adj[u], self._extra_adj[u])
            self._nbr_cache[u] = res
            return res
        if in_extra:
            return self._extra_adj[u]
        if in_base:
            return self._base_adj[u]
        if u in self._extra_nodes:
            return {}
        raise KeyError(u)

    def __iter__(self):
        yield from self._extra_nodes
        for u in self._base_adj:
            if u not in self._extra_nodes:
                yield u

    def __len__(self) -> int:
        return len(self._base_adj) + sum(1 for u in self._extra_nodes if u not in self._base_adj)


class _QueryOverlayGraph:
    """Lớp phủ đồ thị tạm thời theo từng truy vấn cho Snap-to-Edge & Dynamic Virtual Splitting."""

    def __init__(
        self,
        base_graph: nx.Graph,
        extra_nodes: Dict[Any, Dict[str, Any]],
        extra_adj: Dict[Any, Dict[Any, Any]],
    ) -> None:
        self._base = base_graph
        self._extra_nodes = extra_nodes
        self._extra_adj = extra_adj
        extra_pred: Dict[Any, Dict[Any, Any]] = {}
        for u_k, nbrs in extra_adj.items():
            for v_k, ed_v in nbrs.items():
                extra_pred.setdefault(v_k, {})[u_k] = ed_v
        self._extra_pred = extra_pred
        self._node = _OverlayNodeMap(base_graph._node, extra_nodes)
        self._adj = _OverlayAdjMap(base_graph, extra_adj, extra_nodes)
        self.graph = base_graph.graph

    def is_directed(self) -> bool:
        return self._base.is_directed()

    def is_multigraph(self) -> bool:
        return self._base.is_multigraph()

    def __contains__(self, node: Any) -> bool:
        return node in self._node

    def __getitem__(self, node: Any) -> Mapping:
        return self._adj[node]

    def __iter__(self):
        return iter(self._node)

    def __len__(self) -> int:
        return len(self._node)

    def number_of_nodes(self) -> int:
        return len(self._node)

    @property
    def nodes(self) -> _OverlayNodeMap:
        return self._node

    def has_edge(self, u: Any, v: Any) -> bool:
        return u in self._adj and v in self._adj[u]

    def get_edge_data(self, u: Any, v: Any, default: Any = None) -> Any:
        try:
            return self._adj[u][v]
        except KeyError:
            return default


@dataclass(frozen=True)
class RoutingEngineConfig:
    """
    [Nhiệm vụ Thứ Sáu - Tuần 2] Cấu hình chuẩn hóa cho API nội bộ của bộ định tuyến tránh ngập.

    Attributes:
        beta (float): Hệ số phạt rủi ro ngập địa hình (mặc định 4.5).
        max_detour_ratio (float): Tỷ lệ đi vòng tối đa cho phép so với P_short (mặc định 0.50 = 50%).
        enable_pruning (bool): Bật/tắt cơ chế tỉa cạnh vượt ngưỡng gầm xe (mặc định True).
        w_rain (float): Trọng số thành phần nước mưa trong mô hình thủy văn Tuần 3 (mặc định 0.60).
        w_tide (float): Trọng số thành phần triều cường trong mô hình thủy văn Tuần 3 (mặc định 0.40).
        road_camber_delta_h_m (float): Độ dốc ngang mặt đường chuẩn TCVN (mặc định 0.10m).
    """

    beta: float = 4.5
    max_detour_ratio: float = 0.50
    enable_pruning: bool = True
    w_rain: float = DEFAULT_W_RAIN
    w_tide: float = DEFAULT_W_TIDE
    road_camber_delta_h_m: float = DEFAULT_ROAD_CAMBER_DELTA_H_M


# // Pattern A3: Tide + Rain — Kết hợp lượng mưa, đỉnh triều (> 1.35m) và độ dốc ngang mặt đường
def compute_comprehensive_flood_risk(
    sink_depth_m: float,
    topographic_risk_score: float,
    rain_level: RainLevel = RainLevel.MEDIUM,
    tide_level: Optional[float] = None,
    w_rain: float = DEFAULT_W_RAIN,
    w_tide: float = DEFAULT_W_TIDE,
    road_camber_delta_h_m: float = DEFAULT_ROAD_CAMBER_DELTA_H_M,
    measured_water_depth_m: Optional[float] = None,
) -> Dict[str, float]:
    """
    [Nhiệm vụ Tuần 3] Công thức tính rủi ro ngập thủy văn toàn diện tách bạch 3 yếu tố vật lý:
      1. Thành phần nước mưa (w_rain = 0.60): phụ thuộc độ trũng lòng chảo (sink_depth_m) và cường độ mưa (gamma_rain).
      2. Thành phần triều cường (w_tide = 0.40): phụ thuộc mực nước trạm Phú An (tide_level so với ngưỡng báo động 1.35m).
      3. Độ dốc ngang mặt đường (Road Camber Delta_h = 0.10m): mặt đường vồng ở tim và dốc về 2 rãnh thoát nước
         giúp 10cm nước ban đầu thoát về hai bên mép vỉa hè trước khi gây ngập phần tim đường xe chạy.

    Công thức toán học:
      - Chuẩn hóa trọng số: w_r = w_rain / (w_rain + w_tide), w_t = w_tide / (w_rain + w_tide)
      - Độ thoát nước nhờ độ dốc ngang mặt đường:
            Delta_h_relief = road_camber_delta_h_m * max(0.20, 1.0 - R_topo) * 0.50
      - Độ sâu ngập do mưa (m):
            h_rain = max(0.0, sink_depth_m * 0.25 * gamma_rain - Delta_h_relief)
      - Độ sâu ngập do triều (m):
            h_tide = max(0.0, (tide_level - 1.35) * 0.50)  (nếu tide_level > 1.35m)
      - Điểm rủi ro thành phần mưa & triều:
            R_rain = min(1.0, R_topo * (gamma_rain / 1.5) + h_rain / 0.45)
            R_tide = min(1.0, max(0.0, tide_level - 1.35) / 0.35)
      - Điểm rủi ro tổng hợp (kèm cộng hưởng phi tuyến khi vừa mưa vừa triều >= 1.40m):
            R_comprehensive = clamp(w_r * R_rain + w_t * R_tide + R_synergy - camber_risk_discount, 0.0, 1.0)

    Input:
        - sink_depth_m (float): Độ trũng tương đối của phân đoạn đường (mét, >= 0).
        - topographic_risk_score (float): Chỉ số rủi ro địa hình cơ sở R_topo thuộc [0.0, 1.0].
        - rain_level (RainLevel): Cấp độ mưa (NONE, LIGHT, MEDIUM, HEAVY).
        - tide_level (Optional[float]): Mực nước triều trạm Phú An (mét), ví dụ 1.50.
        - w_rain (float): Trọng số thành phần nước mưa (mặc định 0.60).
        - w_tide (float): Trọng số thành phần thủy triều (mặc định 0.40).
        - road_camber_delta_h_m (float): Độ dốc ngang mặt đường (mặc định 0.10m).
        - measured_water_depth_m (Optional[float]): Độ sâu nước thực đo từ cảm biến/cộng đồng (nếu có).
    Output:
        - Dict[str, float]: Từ điển chứa đầy đủ các chỉ số thủy văn tách bạch:
          {
              "rain_depth_m": float,
              "tide_depth_m": float,
              "camber_relief_m": float,
              "effective_water_depth_m": float,
              "rain_risk": float,
              "tide_risk": float,
              "synergy_bonus": float,
              "comprehensive_risk_score": float,
              "w_rain": float,
              "w_tide": float,
              "road_camber_delta_h_m": float,
          }
    """
    rain_gamma_map = {
        RainLevel.NONE: 0.0,
        RainLevel.LIGHT: 0.5,
        RainLevel.MEDIUM: 1.0,
        RainLevel.HEAVY: 2.0,
    }
    gamma_rain = rain_gamma_map.get(rain_level, 1.0)

    weight_sum = max(1e-6, float(w_rain) + float(w_tide))
    norm_w_rain = float(w_rain) / weight_sum
    norm_w_tide = float(w_tide) / weight_sum
    camber_h = max(0.0, float(road_camber_delta_h_m))

    sink_m = max(0.0, float(sink_depth_m))
    r_topo = max(0.0, min(1.0, float(topographic_risk_score)))

    # 1. Lượng nước giảm nhẹ ở tim đường nhờ độ dốc ngang mặt đường (Delta_h = 0.10m)
    camber_relief_m = round(camber_h * max(0.20, 1.0 - r_topo) * 0.50, 4) if gamma_rain > 0.0 else 0.0

    # 2. Độ sâu nước mưa tích tụ và độ sâu nước dâng do triều cường
    raw_rain_depth_m = sink_m * 0.25 * gamma_rain
    rain_depth_m = max(0.0, round(raw_rain_depth_m - camber_relief_m, 3))
    tide_depth_m = max(0.0, round((float(tide_level) - 1.35) * 0.50, 3)) if (tide_level is not None and tide_level > 1.35) else 0.0

    if measured_water_depth_m is not None:
        effective_water_depth_m = max(0.0, round(float(measured_water_depth_m), 3))
    else:
        effective_water_depth_m = round(rain_depth_m + tide_depth_m, 3)

    # 3. Điểm rủi ro thành phần mưa (R_rain) và thành phần triều (R_tide)
    if gamma_rain <= 0.0:
        rain_risk = 0.0
    else:
        rain_risk = min(1.0, round(0.65 * r_topo * min(1.5, gamma_rain) + 0.35 * min(1.0, rain_depth_m / 0.35), 3))

    if tide_level is not None and tide_level > 1.35:
        tide_factor = min(1.0, (float(tide_level) - 1.35) / 0.35)
        # Những đoạn trũng (r_topo cao) chịu tác động triều mạnh hơn đường cao ráo
        tide_risk = min(1.0, round(tide_factor * (0.40 + 0.60 * r_topo), 3))
    else:
        tide_risk = 0.0

    # 4. Hiệu ứng cộng hưởng phi tuyến (Tidal-Rain Superposition) khi đỉnh triều >= 1.40m gặp mưa
    if gamma_rain > 0.0 and tide_level is not None and tide_level >= 1.40:
        synergy_bonus = round(min(0.20, 0.12 * rain_risk * tide_risk + 0.05 * r_topo), 3)
    else:
        synergy_bonus = 0.0

    # 5. Giảm nhẹ điểm rủi ro nhờ độ dốc ngang mặt đường thoát nước tốt trên các đường ít trũng
    camber_risk_discount = round(min(0.08, camber_h * 0.40 * (1.0 - r_topo)), 3) if (gamma_rain > 0.0 or tide_risk > 0.0) else 0.0

    raw_comp_risk = norm_w_rain * rain_risk + norm_w_tide * tide_risk + synergy_bonus - camber_risk_discount
    if gamma_rain <= 0.0 and tide_risk <= 0.0 and measured_water_depth_m is None:
        comprehensive_risk = 0.0
    else:
        comprehensive_risk = max(0.02, min(1.0, round(raw_comp_risk, 3)))

    return {
        "rain_depth_m": rain_depth_m,
        "tide_depth_m": tide_depth_m,
        "camber_relief_m": round(camber_relief_m, 3),
        "effective_water_depth_m": effective_water_depth_m,
        "rain_risk": rain_risk,
        "tide_risk": tide_risk,
        "synergy_bonus": synergy_bonus,
        "comprehensive_risk_score": comprehensive_risk,
        "w_rain": round(norm_w_rain, 2),
        "w_tide": round(norm_w_tide, 2),
        "road_camber_delta_h_m": round(camber_h, 3),
    }


# // Pattern A1: Shortest-path trap — Hàm cộng chi phí phạt rủi ro ngập beta * R(s)
def compute_flood_penalty_weight(
    length_m: float,
    risk_score: float,
    beta: float = 4.5,
    gamma_rain: float = 1.0,
    vehicle_factor: float = 1.0,
) -> float:
    """
    [Nhiệm vụ Thứ Sáu | Pattern A1: Shortest-path trap]
    Hàm tính trọng số phạt ngập cho một đoạn đường e:
        W_e = L_e * (1 + gamma_rain * min(4.0, beta * R_e) * vehicle_factor)
    Ở điều kiện chuẩn (gamma_rain = 1.0, vehicle_factor = 1.0):
        W_e = L_e * (1 + min(4.0, beta * R_e))
    Chốt chặn min(4.0, beta * R_e) đảm bảo chi phí phạt địa hình không vượt quá 400%,
    giúp lộ trình an toàn không bị vòng quá xa bất hợp lý.
    """
    L_e = max(0.0, float(length_m))
    R_e = max(0.0, float(risk_score))
    if gamma_rain <= 0.0 or R_e <= 0.0:
        return L_e

    capped_risk_penalty = min(4.0, float(beta) * R_e)
    total_penalty = float(gamma_rain) * capped_risk_penalty * max(1.0, float(vehicle_factor))
    return L_e * (1.0 + total_penalty)


class FloodAwarePathfinder:
    """Bộ tìm đường Dijkstra đa mục tiêu trên đồ thị OpenStreetMap (tích hợp cắt cạnh 50-100m & Turn-by-Turn GPS)."""

    RAIN_GAMMA_MAP = {
        RainLevel.NONE: 0.0,
        RainLevel.LIGHT: 0.5,
        RainLevel.MEDIUM: 1.0,
        RainLevel.HEAVY: 2.0,
    }

    # // Pattern A1: Shortest-path trap — Hệ số phạt rủi ro ngập tối ưu Pareto beta = 4.5
    DEFAULT_BETA_PENALTY: float = 4.5
    # // Pattern B1: Detour tolerance — Ngưỡng khống chế độ đi vòng tối đa <= 50% (0.50)
    MAX_DETOUR_OVERHEAD_RATIO: float = 0.50
    TARGET_ROUTING_SLA_MS: float = 50.0
    # Lưới 7x4 = 28 tổ hợp (trừ 1 tổ hợp gốc (4.5, 1.0) còn đúng 27 lần chạy thử lại Recalibration)
    MAX_RECALIBRATION_TRIALS: int = 27
    BETA_CALIBRATION_CANDIDATES: Tuple[float, ...] = (4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5)
    GAMMA_SCALE_CANDIDATES: Tuple[float, ...] = (1.0, 0.75, 0.5, 0.3)

    SHORT_NODE_LABELS = {
        "KENH_TE_FOOT": "Chân Cầu Kênh Tẻ",
        "HIM_LAM_D1": "Ngã tư KDC Him Lam",
        "LOTTE_MART": "Lotte Mart Quận 7",
        "NGUYEN_THI_THAP_LE_VAN_LUONG": "Ngã tư Nguyễn Thị Thập - Lê Văn Lương",
        "NGUYEN_THI_THAP_LAM_VAN_BEN": "Ngã tư Nguyễn Thị Thập - Lâm Văn Bền",
        "TDTU_GATE": "ĐH Tôn Đức Thắng",
        "RMIT_GATE": "ĐH RMIT",
        "NVL_NHT_INTERSECTION": "Ngã tư Nguyễn Văn Linh - Nguyễn Hữu Thọ",
        "LE_VAN_LUONG_RACH_DIA": "Nút giao Lê Văn Lương - Rạch Đĩa",
        "CRESCENT_MALL": "Crescent Mall (Phú Mỹ Hưng)",
        "PHAM_THE_HIEN_Q8": "Đường Phạm Thế Hiển (Quận 8)",
        "TA_QUANG_BUU_Q8": "Đường Tạ Quang Bửu (Quận 8)",
        "LE_VAN_LINH_Q4": "Đường Lê Văn Linh (Quận 4)",
        "HUYNH_TAN_PHAT_Q7": "Đường Huỳnh Tấn Phát (Quận 7)",
        "CAU_PHU_MY_NODE": "Chân Cầu Phú Mỹ",
        "NHA_BE_LE_VAN_LUONG": "Đường Lê Văn Lương (Nhà Bè)",
        "NTT_LE_VAN_LUONG_BRIDGE": "Ngã tư Nguyễn Thị Thập - Lê Văn Lương",
        "LE_VAN_LUONG_DUONG_SO_3": "Ngã ba Lê Văn Lương - Đường Số 3",
    }
    SQLITE_ROAD_TIER_FACTORS: Dict[str, float] = {
        "motorway": 1.00,
        "trunk": 1.00,
        "primary": 1.00,
        "secondary": 1.00,
        "tertiary": 1.02,
        "primary_link": 1.04,
        "trunk_link": 1.04,
        "secondary_link": 1.05,
        "tertiary_link": 1.06,
        "motorway_link": 1.05,
        "unclassified": 1.08,
        "residential": 1.08,
        "living_street": 1.15,
    }
    SPATIAL_GRID_CELL_DEG: float = 0.002
    ASTAR_HEURISTIC_SCALE: float = 0.98
    SNAP_MAX_RADIUS_M: float = 80.0
    SNAP_TOP_K_EDGES: int = 4
    VIRTUAL_ORIGIN: str = "__VIRTUAL_ORIGIN__"
    VIRTUAL_DEST: str = "__VIRTUAL_DEST__"
    CORRIDOR_MIN_MARGIN_M: float = 1200.0
    CORRIDOR_DISTANCE_RATIO: float = 0.40
    _is_corridor_graph: bool = False
    _use_road_tier_cost: bool = False
    _is_geographic_admissible: bool = False
    _SQLITE_DETAIL_PATHFINDER_CACHE: Dict[str, "FloodAwarePathfinder"] = {}

    def __init__(
        self,
        graph_path: str = "data/processed/road_graph_q7.graphml",
        enable_edge_splitting: bool = True,
        graph: Optional[nx.Graph] = None,
        optimize_ram: bool = True,
        copy_graph: bool = True,
    ):
        self._is_corridor_graph = False
        self._use_road_tier_cost = False
        self._is_geographic_admissible = False
        self._node_snap_flags: Dict[str, Tuple[bool, bool, bool]] = {}
        self._spatial_grid: Dict[Tuple[int, int], List[Tuple[str, float, float, bool, bool, bool]]] = {}
        self._edge_unit_vectors: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
        self._last_pruned_view: Optional[nx.Graph] = None
        self._edge_strtree: Optional[STRtree] = None
        self._edge_records: List[Tuple[Any, Any, Any, LineString, float]] = []
        self._edge_strtree_graph_id: int = -1
        self._admissible_h_scale: float = 0.0
        if graph is not None:
            self.graph = graph.copy() if copy_graph else graph
            self._assign_default_flood_risks(preserve_existing=True)
        elif os.path.exists(graph_path):
            raw_graph = nx.read_graphml(graph_path)
            self.graph = raw_graph
            self._enrich_interconnected_corridors()
            self._assign_default_flood_risks(preserve_existing=True)
            self._is_corridor_graph = graph_path == "data/processed/road_graph_q7.graphml"
        elif graph_path == "data/processed/road_graph_q7.graphml":
            # Khởi tạo đồ thị chuẩn Quận 7 - Quận 8 - Nhà Bè khi file .graphml bị gitignore
            self.graph = self._build_default_q7_corridor_graph()
            self._enrich_interconnected_corridors()
            self._assign_default_flood_risks(preserve_existing=True)
            self._is_corridor_graph = True
        else:
            raise FileNotFoundError(f"Không tìm thấy file đồ thị: {graph_path}")

        if enable_edge_splitting:
            # // Pattern A2: Local sink — Thuật toán cắt cạnh 50-100m trong edge_splitter.py
            splitter = EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)
            self.graph = splitter.subdivide_graph(self.graph)

        self.memory_optimization_stats: Dict[str, Any] = {}
        if optimize_ram:
            self.memory_optimization_stats = self.optimize_graph_memory(keep_geometry=True)
        else:
            self._intersection_nodes_index: List[Tuple[str, float, float]] = []
            self._rebuild_intersection_index()

    @classmethod
    def _get_sqlite_detail_pathfinder(
        cls, db_path: str = "data/processed/flood_route.db"
    ) -> Optional["FloodAwarePathfinder"]:
        """
        Nạp và lưu đệm đồ thị chi tiết 20.174 nút & 45.761 cạnh WKT LineString từ CSDL SQLite flood_route.db
        để dẫn đường bám sát 100% từng con đường/ngã rẽ thực tế cho mọi địa điểm ngoài trục hành lang chính.
        """
        if db_path in cls._SQLITE_DETAIL_PATHFINDER_CACHE:
            return cls._SQLITE_DETAIL_PATHFINDER_CACHE[db_path]
        if not db_path or not os.path.exists(db_path):
            return None
        try:
            import sqlite3
            g = nx.DiGraph()
            with sqlite3.connect(db_path) as conn:
                cur = conn.cursor()
                cur.execute("SELECT node_id, y, x, is_interpolated FROM routing_nodes")
                for nid, y_val, x_val, is_interp in cur.fetchall():
                    g.add_node(
                        str(nid),
                        y=float(y_val),
                        x=float(x_val),
                        is_interpolated=bool(is_interp),
                    )
                cur.execute(
                    """
                    SELECT r.sub_edge_id, r.u, r.v, r.length, r.elevation, r.sink_depth, r.risk_score, r.geom,
                           m.name, COALESCE(m.oneway, 0), COALESCE(m.type, 'residential')
                    FROM routing_edges r
                    JOIN road_master m ON r.parent_road_id = m.road_id
                    WHERE r.geom IS NOT NULL
                    """
                )
                for (
                    sub_id,
                    u_id,
                    v_id,
                    length_val,
                    elev_val,
                    sink_val,
                    risk_val,
                    geom_wkt,
                    road_name,
                    oneway_val,
                    road_type_val,
                ) in cur.fetchall():
                    u_s, v_s = str(u_id), str(v_id)
                    if u_s not in g or v_s not in g:
                        continue
                    is_oneway = bool(int(oneway_val or 0))
                    l_m = max(1.0, float(length_val or 50.0))
                    r_sc = max(0.02, float(risk_val or 0.05))
                    s_m = max(0.0, float(sink_val or 0.05))
                    el_m = float(elev_val or 2.0)
                    r_name = str(road_name or "Đường nội bộ")
                    r_type = str(road_type_val or "residential").lower()
                    tier_factor = cls.SQLITE_ROAD_TIER_FACTORS.get(r_type, 1.08)
                    if r_name.lower().startswith(("hẻm", "hem ")):
                        tier_factor = max(tier_factor, 1.15)
                    eff_len_m = round(l_m * tier_factor, 3)
                    g.add_edge(
                        u_s,
                        v_s,
                        sub_edge_id=str(sub_id),
                        length_m=l_m,
                        effective_length_m=eff_len_m,
                        road_type=r_type,
                        elevation_m=el_m,
                        sink_depth_m=s_m,
                        risk_score=r_sc,
                        name=r_name,
                        geometry=str(geom_wkt),
                        oneway=is_oneway,
                    )
                    if not is_oneway and not g.has_edge(v_s, u_s):
                        g.add_edge(
                            v_s,
                            u_s,
                            sub_edge_id=f"{sub_id}_rev",
                            length_m=l_m,
                            effective_length_m=eff_len_m,
                            road_type=r_type,
                            elevation_m=el_m,
                            sink_depth_m=s_m,
                            risk_score=r_sc,
                            name=r_name,
                            geometry=str(geom_wkt),
                            oneway=False,
                        )
            if g.number_of_edges() == 0:
                return None
            # Bổ sung chiều quay đầu (U-turn bay) và nhánh nhập làn song hành phía Đông cổng ĐH RMIT trên Đại lộ Nguyễn Văn Linh
            if g.has_edge("11133674884", "11133674892") and not g.has_edge("11133674892", "11133674884"):
                uturn_attrs = dict(g["11133674884"]["11133674892"])
                uturn_attrs["geometry"] = (
                    "LINESTRING (106.6962147 10.7283315, 106.6961637 10.7283886, 106.6961307 10.7284315, "
                    "106.6961106 10.7284779, 106.6961086 10.7284986, 106.6961079 10.7285238, "
                    "106.6961128 10.7285457, 106.6961189 10.7285694, 106.6961436 10.7286077, "
                    "106.6961814 10.7286494, 106.6962263 10.7286862)"
                )
                g.add_edge("11133674892", "11133674884", **uturn_attrs)
            if (
                "9478180042" in g
                and g.has_edge("11133674884", "11133674884_2209413913_sub_1")
                and not g.has_edge("11133674884", "9478180042")
            ):
                merge_attrs = dict(g["11133674884"]["11133674884_2209413913_sub_1"])
                merge_attrs["length_m"] = 73.3
                merge_attrs["effective_length_m"] = 73.3
                merge_attrs["geometry"] = "LINESTRING (106.6962263 10.7286862, 106.695557 10.7287343)"
                g.add_edge("11133674884", "9478180042", **merge_attrs)
            # Giữ thành phần liên thông mạnh lớn nhất (Largest SCC) để mọi điểm bắt trên đồ thị một chiều đều đi tới nhau được
            largest_scc = max(nx.strongly_connected_components(g), key=len)
            if len(largest_scc) > 1:
                g = g.subgraph(largest_scc).copy()
            # g đã là đồ thị mới độc lập sau subgraph.copy(); __init__ sẽ tự dựng STRtree 1 lần duy nhất
            detail_pf = cls(graph=g, enable_edge_splitting=False, optimize_ram=False, copy_graph=False)
            detail_pf._is_corridor_graph = False
            detail_pf._use_road_tier_cost = True
            detail_pf._is_geographic_admissible = True
            cls._SQLITE_DETAIL_PATHFINDER_CACHE[db_path] = detail_pf
            return detail_pf
        except Exception:
            return None

    def optimize_graph_memory(self, keep_geometry: bool = True) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Năm - Tuần 2] Tối ưu hóa bộ nhớ RAM của đồ thị hiện tại bằng cách
        xóa bỏ các thuộc tính OSM cồng kềnh, dư thừa trên toàn bộ đỉnh và cạnh, đồng thời
        xây dựng lại chỉ mục tọa độ nút giao trong RAM.

        Input:
            - keep_geometry (bool): Giữ lại thuộc tính WKT 'geometry' phục vụ vẽ bản đồ (mặc định True).
        Output:
            - Dict[str, Any]: Từ điển thống kê số lượng thuộc tính đã xóa và lượng RAM tiết kiệm được.
        """
        stats = prune_bloated_graph_attributes(self.graph, keep_geometry=keep_geometry)
        self._intersection_nodes_index = []
        self._rebuild_intersection_index()
        self.memory_optimization_stats = stats
        return stats

    def _is_snappable_node(self, node_id: Any, data: Dict[str, Any]) -> bool:
        """Giữ các nút giao chính và các nút nội suy hợp lệ (bậc >= 2 trên đồ thị hành lang, >= 1 trên đồ thị chi tiết có hướng)."""
        if "y" not in data or "x" not in data:
            return False
        if not data.get("is_interpolated"):
            return True
        if self.graph.is_directed():
            min_deg = 2 if self._is_corridor_graph else 1
            return self.graph.out_degree(node_id) >= min_deg and self.graph.in_degree(node_id) >= min_deg
        return self.graph.degree(node_id) >= 2

    def _rebuild_intersection_index(self) -> None:
        """Tạo chỉ mục tọa độ, lưới không gian O(1), vector hướng cạnh và cờ một chiều/hẻm trong RAM."""
        idx: List[Tuple[str, float, float]] = []
        flags: Dict[str, Tuple[bool, bool, bool]] = {}
        grid: Dict[Tuple[int, int], List[Tuple[str, float, float, bool, bool, bool]]] = {}
        edge_vecs: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
        is_directed = self.graph.is_directed()
        cell_deg = self.SPATIAL_GRID_CELL_DEG
        nodes = self.graph._node
        for node_id, data in self.graph.nodes(data=True):
            if not self._is_snappable_node(node_id, data):
                continue
            sid = str(node_id)
            lat_v = float(data["y"])
            lon_v = float(data["x"])
            idx.append((sid, lat_v, lon_v))
            if is_directed:
                all_e = [d for _, _, d in self.graph.in_edges(node_id, data=True)] + [
                    d for _, _, d in self.graph.out_edges(node_id, data=True)
                ]
                is_ow_only = bool(all_e) and all(bool(e.get("oneway")) for e in all_e)
                is_ow_bridge = is_ow_only and all(str(e.get("name", "")).lower().startswith("cầu ") for e in all_e)
                is_alley_only = bool(all_e) and all(
                    str(e.get("name", "")).lower().startswith(("hẻm", "hem "))
                    or str(e.get("road_type", "")).lower() == "living_street"
                    for e in all_e
                )
            else:
                is_ow_only = False
                is_ow_bridge = False
                is_alley_only = False
            flags[sid] = (is_ow_only, is_ow_bridge, is_alley_only)
            cell_key = (int(math.floor(lat_v / cell_deg)), int(math.floor(lon_v / cell_deg)))
            grid.setdefault(cell_key, []).append((sid, lat_v, lon_v, is_ow_only, is_ow_bridge, is_alley_only))

        if is_directed and not self.graph.is_multigraph():
            for u, v, d in self.graph.edges(data=True):
                if float(d.get("length_m", d.get("length", 100.0))) < 15.0:
                    edge_vecs[(str(u), str(v))] = None
                    continue
                nu = nodes.get(u, {})
                nv = nodes.get(v, {})
                if "y" not in nu or "x" not in nu or "y" not in nv or "x" not in nv:
                    edge_vecs[(str(u), str(v))] = None
                    continue
                uy, ux = float(nu["y"]), float(nu["x"])
                vy, vx = float(nv["y"]), float(nv["x"])
                dy = (vy - uy) * 111320.0
                dx = (vx - ux) * 111320.0 * math.cos(math.radians(uy))
                mag = math.hypot(dx, dy)
                edge_vecs[(str(u), str(v))] = (dx / mag, dy / mag) if mag > 1e-6 else None

        self._intersection_nodes_index = idx
        self._node_snap_flags = flags
        self._spatial_grid = grid
        self._edge_unit_vectors = edge_vecs
        self._indexed_graph_id = id(self.graph)
        self._rebuild_edge_spatial_index()

    def _rebuild_edge_spatial_index(self) -> None:
        """
        Xây dựng chỉ mục không gian cạnh shapely.STRtree (LineString lon, lat) trong RAM
        gắn theo id(self.graph) để truy vấn Snap-to-Edge đạt độ trễ < 1 ms.
        Tối ưu cache chuỗi WKT để cặp cạnh thuận/ngược (_rev) chỉ parse WKT đúng 1 lần duy nhất.
        """
        geoms: List[LineString] = []
        records: List[Tuple[Any, Any, Any, LineString, float]] = []
        nodes = self.graph._node
        is_multi = self.graph.is_multigraph()
        edges_iter = (
            self.graph.edges(keys=True, data=True)
            if is_multi
            else ((u, v, None, ed) for u, v, ed in self.graph.edges(data=True))
        )
        wkt_parse_cache: Dict[str, Optional[Tuple[LineString, List[Tuple[float, float]], Tuple[Tuple[float, float], ...]]]] = {}
        wkt_rev_cache: Dict[str, Tuple[LineString, Tuple[Tuple[float, float], ...]]] = {}
        min_h_ratio = float("inf")
        for u, v, key, ed in edges_iter:
            nu = nodes.get(u)
            nv = nodes.get(v)
            if not nu or not nv or "y" not in nu or "x" not in nu or "y" not in nv or "x" not in nv:
                continue
            uy, ux = float(nu["y"]), float(nu["x"])
            vy, vx = float(nv["y"]), float(nv["x"])
            raw_geom = ed.get("geometry")
            line: Optional[LineString] = None
            oriented_coords: Optional[Tuple[Tuple[float, float], ...]] = None

            if isinstance(raw_geom, str) and "LINESTRING" in raw_geom.upper():
                parsed = wkt_parse_cache.get(raw_geom)
                if parsed is None and raw_geom not in wkt_parse_cache:
                    try:
                        geom_obj = wkt.loads(raw_geom)
                        if isinstance(geom_obj, LineString):
                            pts = list(geom_obj.coords)
                            if len(pts) >= 2:
                                fwd_coords = tuple((round(float(py), 6), round(float(px), 6)) for px, py in pts)
                                parsed = (geom_obj, pts, fwd_coords)
                    except Exception:
                        parsed = None
                    wkt_parse_cache[raw_geom] = parsed
                if parsed is not None:
                    geom_obj, pts, fwd_coords = parsed
                    p0x, p0y = pts[0][0], pts[0][1]
                    p1x, p1y = pts[-1][0], pts[-1][1]
                    d_fwd = (p0x - ux) ** 2 + (p0y - uy) ** 2 + (p1x - vx) ** 2 + (p1y - vy) ** 2
                    d_rev = (p1x - ux) ** 2 + (p1y - uy) ** 2 + (p0x - vx) ** 2 + (p0y - vy) ** 2
                    if d_rev < d_fwd:
                        rev_entry = wkt_rev_cache.get(raw_geom)
                        if rev_entry is None:
                            rev_entry = (LineString(list(reversed(pts))), tuple(reversed(fwd_coords)))
                            wkt_rev_cache[raw_geom] = rev_entry
                        line, oriented_coords = rev_entry
                    else:
                        line, oriented_coords = geom_obj, fwd_coords
            elif isinstance(raw_geom, LineString) and not raw_geom.is_empty:
                line = EdgeSplitter._orient_linestring(raw_geom, (uy, ux), (vy, vx))
                if line is not None:
                    oriented_coords = tuple(
                        (round(float(lat_v), 6), round(float(lon_v), 6)) for lon_v, lat_v in line.coords
                    )

            if line is None:
                line = LineString([(ux, uy), (vx, vy)])
                oriented_coords = ((round(uy, 6), round(ux, 6)), (round(vy, 6), round(vx, 6)))
            if line.is_empty or line.length <= 1e-12:
                continue
            length_m = float(ed.get("length_m", ed.get("length", 100.0)))
            eff_len_m = float(ed.get("effective_length_m", length_m))
            dh = SpatialService.haversine_distance_m((uy, ux), (vy, vx))
            if dh > 1.0:
                min_h_ratio = min(min_h_ratio, eff_len_m / dh)
            ed["_oriented_coords"] = oriented_coords
            geoms.append(line)
            records.append((u, v, key, line, length_m))

        coords_yx: Dict[Any, Tuple[float, float]] = {}
        coords_list: List[Tuple[Any, float, float]] = []
        for nid, nd in nodes.items():
            if "y" in nd and "x" in nd:
                yf, xf = float(nd["y"]), float(nd["x"])
                coords_yx[nid] = (yf, xf)
                coords_list.append((nid, yf, xf))
        self._node_coords_yx = coords_yx
        self._node_coords_list = coords_list
        self._snap_cand_cache: Dict[Tuple[Tuple[float, float], float, int], List[Dict[str, Any]]] = {}
        self._edge_records = records
        self._edge_strtree = STRtree(geoms) if geoms else None
        self._edge_strtree_graph_id = id(self.graph)
        if min_h_ratio == float("inf") or min_h_ratio < 0.50:
            self._admissible_h_scale = 0.0
        else:
            self._admissible_h_scale = min(0.98, round(min_h_ratio * 0.995, 4))

    @staticmethod
    def _compute_turn_penalty(
        v_in: Optional[Tuple[float, float]],
        v_out: Optional[Tuple[float, float]],
    ) -> float:
        """Phạt góc rẽ gắt / quay đầu chữ U theo hướng hình học thực (micro-stub < 15m không bị phạt kép)."""
        if v_in is None or v_out is None:
            return 0.0
        dot = v_in[0] * v_out[0] + v_in[1] * v_out[1]
        if dot < -0.766:
            return 120.0
        if dot < -0.342:
            return 65.0
        if dot < 0.25:
            return 8.0
        return 0.0

    def _find_candidate_nodes(
        self,
        coords: Tuple[float, float],
        k: int = 4,
    ) -> List[Tuple[float, str, bool]]:
        """
        Tra cứu O(1) qua lưới không gian 3x3 các ứng viên nút gần tọa độ nhất nhằm tránh
        bẫy bắt điểm vào nhánh rẽ cầu vượt một chiều hoặc hẻm cụt khi đường chính kề bên.
        """
        if getattr(self, "_indexed_graph_id", None) != id(self.graph) or not hasattr(self, "_intersection_nodes_index"):
            self._rebuild_intersection_index()

        lat0, lon0 = float(coords[0]), float(coords[1])
        cos_lat = math.cos(math.radians(lat0))
        flags = getattr(self, "_node_snap_flags", {})
        grid = getattr(self, "_spatial_grid", {})
        cell_deg = self.SPATIAL_GRID_CELL_DEG
        cy0 = int(math.floor(lat0 / cell_deg))
        cx0 = int(math.floor(lon0 / cell_deg))

        near: List[Tuple[float, str, bool, bool, bool]] = []
        for dy_c in (-1, 0, 1):
            for dx_c in (-1, 0, 1):
                for str_id, lat_val, lon_val, is_ow_only, is_ow_bridge, is_alley_only in grid.get(
                    (cy0 + dy_c, cx0 + dx_c), ()
                ):
                    dy = (lat_val - lat0) * 111320.0
                    dx = (lon_val - lon0) * 111320.0 * cos_lat
                    d2 = dx * dx + dy * dy
                    if d2 <= 90.0 * 90.0:
                        near.append((math.sqrt(d2), str_id, is_ow_only, is_ow_bridge, is_alley_only))

        if not near:
            best_any: Optional[Tuple[float, str, bool, bool, bool]] = None
            for str_id, lat_val, lon_val in self._intersection_nodes_index:
                dy = (lat_val - lat0) * 111320.0
                dx = (lon_val - lon0) * 111320.0 * cos_lat
                d2 = dx * dx + dy * dy
                is_ow_only, is_ow_bridge, is_alley_only = flags.get(str_id, (False, False, False))
                if best_any is None or d2 < best_any[0]:
                    best_any = (d2, str_id, is_ow_only, is_ow_bridge, is_alley_only)
            if best_any is None:
                return [] if self.graph.number_of_nodes() == 0 else [(0.0, self.find_nearest_node(coords), False)]
            return [(math.sqrt(best_any[0]), best_any[1], best_any[2])]

        near.sort()
        non_bridge = [c for c in near if not c[3]]
        pool = non_bridge if (non_bridge and non_bridge[0][0] <= 65.0) else near
        d_min = pool[0][0]
        picked = [c for c in pool if c[0] <= d_min + 25.0][:k]
        if picked[0][2] or picked[0][4]:
            main_cands = [c for c in pool if not c[2] and not c[4] and c[0] <= 80.0]
            for mc in main_cands[:2]:
                if mc not in picked:
                    picked.append(mc)
        return [(dm, nid, is_ow) for dm, nid, is_ow, _, _ in picked]

    def _shortest_path_multi_candidate(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
    ) -> Tuple[str, str, List[str]]:
        """Turn-Aware A* (admissible) đa nguồn / đa đích chọn cặp nút bắt tối ưu và tránh bẻ lái quay ngược."""
        start_cands = self._find_candidate_nodes(origin_coords)
        end_cands = self._find_candidate_nodes(dest_coords)
        if not start_cands or not end_cands:
            return ("", "", [])
        target_pen = {n: dm * 2.5 + (25.0 if is_ow else 0.0) for dm, n, is_ow in end_cands}

        adj = self.graph._adj
        nodes = self.graph._node
        use_h = bool(getattr(self, "_is_geographic_admissible", False))
        edge_vecs = getattr(self, "_edge_unit_vectors", {}) if use_h else {}
        if use_h and float(self.ASTAR_HEURISTIC_SCALE) > 0.0:
            t_lats = [float(nodes[n]["y"]) for _, n, _ in end_cands]
            t_lons = [float(nodes[n]["x"]) for _, n, _ in end_cands]
            ty_min, ty_max = min(t_lats), max(t_lats)
            tx_min, tx_max = min(t_lons), max(t_lons)
            scale_x = 111320.0 * math.cos(math.radians(float(dest_coords[0])))
            h_scale = float(self.ASTAR_HEURISTIC_SCALE)

            def _h(nid: str) -> float:
                nd = nodes[nid]
                vy = float(nd["y"])
                vx = float(nd["x"])
                dy = (ty_min - vy if vy < ty_min else (vy - ty_max if vy > ty_max else 0.0)) * 111320.0
                dx = (tx_min - vx if vx < tx_min else (vx - tx_max if vx > tx_max else 0.0)) * scale_x
                return h_scale * math.hypot(dx, dy)
        else:
            def _h(nid: str) -> float:
                return 0.0

        dist: Dict[Tuple[Optional[str], str], float] = {}
        prev_st: Dict[Tuple[Optional[str], str], Optional[Tuple[Optional[str], str]]] = {}
        st_dir: Dict[Tuple[Optional[str], str], Optional[Tuple[float, float]]] = {}
        pq: List[Tuple[float, float, Optional[str], str]] = []

        for dm, nid, is_ow in start_cands:
            init_cost = dm * 2.5 + (25.0 if is_ow else 0.0)
            st0 = (None, nid)
            if init_cost < dist.get(st0, float("inf")):
                dist[st0] = init_cost
                prev_st[st0] = None
                st_dir[st0] = None
                heapq.heappush(pq, (init_cost + _h(nid), init_cost, None, nid))

        best_total = float("inf")
        best_st: Optional[Tuple[Optional[str], str]] = None
        while pq:
            f_u, d_u, p_u, u = heapq.heappop(pq)
            if f_u > best_total:
                break
            st = (p_u, u)
            if d_u > dist.get(st, float("inf")):
                continue
            if u in target_pen and p_u is not None:
                tot = d_u + target_pen[u]
                if tot < best_total:
                    best_total = tot
                    best_st = st
            v_in = st_dir.get(st)
            for v, ed in adj[u].items():
                if v == p_u:
                    continue
                w = float(ed.get("effective_length_m", ed.get("length_m", ed.get("length", 100.0))))
                v_out = edge_vecs.get((u, v))
                turn_pen = self._compute_turn_penalty(v_in, v_out) if use_h else 0.0
                nd_cost = d_u + w + turn_pen
                nst = (u, v)
                if nd_cost < dist.get(nst, float("inf")) and nd_cost < best_total:
                    f_v = nd_cost + _h(v)
                    if f_v < best_total:
                        dist[nst] = nd_cost
                        prev_st[nst] = st
                        st_dir[nst] = v_out if v_out is not None else v_in
                        heapq.heappush(pq, (f_v, nd_cost, u, v))

        if best_st is None:
            return ("", "", [])
        path: List[str] = []
        cur: Optional[Tuple[Optional[str], str]] = best_st
        while cur is not None:
            path.append(cur[1])
            cur = prev_st.get(cur)
        path.reverse()
        return (path[0], path[-1], path)

    def _bidirectional_astar_flood(
        self,
        start_node: str,
        end_node: str,
        edge_fast_factors: Dict[Tuple[Any, Any], Tuple[float, float, float]],
        extract_static_fn: Any,
        beta_val: float,
        g_scale: float,
        enforce_passable: bool,
        passable_cache: Dict[Tuple[Any, Any], bool],
        rain_level: RainLevel,
        vehicle_type: VehicleType,
        tide_level: Optional[float],
    ) -> List[str]:
        """Turn-Aware A* hai chiều (Goldberg-Harrelson consistent potential) cho tìm đường tránh ngập."""
        nodes = self.graph._node
        if start_node not in nodes or end_node not in nodes:
            raise nx.NodeNotFound(f"Either source {start_node} or target {end_node} is not in G")
        if start_node == end_node:
            return [start_node]

        adj = self.graph._adj
        pred = self.graph._pred
        edge_vecs = getattr(self, "_edge_unit_vectors", {})
        b_float = float(beta_val)
        g_float = max(0.0, float(g_scale))

        sy, sx = float(nodes[start_node]["y"]), float(nodes[start_node]["x"])
        ty, tx = float(nodes[end_node]["y"]), float(nodes[end_node]["x"])
        scale_x = 111320.0 * math.cos(math.radians(0.5 * (sy + ty)))
        h_scale = float(self.ASTAR_HEURISTIC_SCALE)
        pot_cache: Dict[str, float] = {}

        def _pot_f(nid: str) -> float:
            if h_scale <= 0.0:
                return 0.0
            val = pot_cache.get(nid)
            if val is None:
                nd = nodes[nid]
                ny, nx_v = float(nd["y"]), float(nd["x"])
                ht = h_scale * math.hypot((nx_v - tx) * scale_x, (ny - ty) * 111320.0)
                hs = h_scale * math.hypot((nx_v - sx) * scale_x, (ny - sy) * 111320.0)
                val = 0.5 * (ht - hs)
                pot_cache[nid] = val
            return val

        def _edge_cost(u_id: str, v_id: str, ed: dict) -> Optional[float]:
            key_uv = (u_id, v_id)
            if enforce_passable:
                ok = passable_cache.get(key_uv)
                if ok is None:
                    ok = self.is_edge_passable_for_vehicle(
                        edge_data=ed,
                        rain_level=rain_level,
                        vehicle_type=vehicle_type,
                        tide_level=tide_level,
                    )
                    passable_cache[key_uv] = ok
                if not ok:
                    return None
            cached = edge_fast_factors.get(key_uv)
            if cached is None:
                cached = extract_static_fn(ed)
                edge_fast_factors[key_uv] = cached
            l_e, r_e, static_mult = cached
            if r_e <= 0.0 or g_float <= 0.0 or static_mult <= 0.0:
                return l_e
            return l_e * (1.0 + g_float * static_mult * min(4.0, b_float * r_e))

        df: Dict[Tuple[Optional[str], str], float] = {(None, start_node): 0.0}
        db: Dict[Tuple[str, Optional[str]], float] = {(end_node, None): 0.0}
        pf_prev: Dict[Tuple[Optional[str], str], Optional[Tuple[Optional[str], str]]] = {(None, start_node): None}
        pb_next: Dict[Tuple[str, Optional[str]], Optional[Tuple[str, Optional[str]]]] = {(end_node, None): None}
        dir_f: Dict[Tuple[Optional[str], str], Optional[Tuple[float, float]]] = {(None, start_node): None}
        dir_b: Dict[Tuple[str, Optional[str]], Optional[Tuple[float, float]]] = {(end_node, None): None}
        at_f: Dict[str, List[Tuple[Optional[str], str]]] = {start_node: [(None, start_node)]}
        at_b: Dict[str, List[Tuple[str, Optional[str]]]] = {end_node: [(end_node, None)]}
        pqf: List[Tuple[float, float, Optional[str], str]] = [(_pot_f(start_node), 0.0, None, start_node)]
        pqb: List[Tuple[float, float, str, Optional[str]]] = [(-_pot_f(end_node), 0.0, end_node, None)]
        sf: set = set()
        sb: set = set()
        mu = float("inf")
        meet: Optional[Tuple[Tuple[Optional[str], str], Tuple[str, Optional[str]]]] = None

        while pqf and pqb:
            while pqf and (pqf[0][2], pqf[0][3]) in sf:
                heapq.heappop(pqf)
            while pqb and (pqb[0][2], pqb[0][3]) in sb:
                heapq.heappop(pqb)
            if not pqf or not pqb:
                break
            if pqf[0][0] + pqb[0][0] >= mu:
                break

            if len(pqf) <= len(pqb):
                _, d_u, p_u, u = heapq.heappop(pqf)
                st = (p_u, u)
                sf.add(st)
                v_in = dir_f[st]
                for v, ed in adj[u].items():
                    if v == p_u:
                        continue
                    w = _edge_cost(u, v, ed)
                    if w is None:
                        continue
                    v_out = edge_vecs.get((u, v))
                    nd_cost = d_u + w + self._compute_turn_penalty(v_in, v_out)
                    nst = (u, v)
                    if nst in sf or nd_cost >= df.get(nst, float("inf")):
                        continue
                    df[nst] = nd_cost
                    pf_prev[nst] = st
                    eff_d = v_out if v_out is not None else v_in
                    dir_f[nst] = eff_d
                    at_f.setdefault(v, []).append(nst)
                    heapq.heappush(pqf, (nd_cost + _pot_f(v), nd_cost, u, v))
                    if v in at_b:
                        for bst in at_b[v]:
                            if bst[1] == u:
                                continue
                            tot = nd_cost + self._compute_turn_penalty(eff_d, dir_b[bst]) + db[bst]
                            if tot < mu:
                                mu = tot
                                meet = (nst, bst)
            else:
                _, d_u, u, n_u = heapq.heappop(pqb)
                st_b = (u, n_u)
                sb.add(st_b)
                v_out = dir_b[st_b]
                for v, ed in pred[u].items():
                    if v == n_u:
                        continue
                    w = _edge_cost(v, u, ed)
                    if w is None:
                        continue
                    v_in = edge_vecs.get((v, u))
                    nd_cost = d_u + w + self._compute_turn_penalty(v_in, v_out)
                    nst_b = (v, u)
                    if nst_b in sb or nd_cost >= db.get(nst_b, float("inf")):
                        continue
                    db[nst_b] = nd_cost
                    pb_next[nst_b] = st_b
                    eff_d = v_in if v_in is not None else v_out
                    dir_b[nst_b] = eff_d
                    at_b.setdefault(v, []).append(nst_b)
                    heapq.heappush(pqb, (nd_cost - _pot_f(v), nd_cost, v, u))
                    if v in at_f:
                        for fst in at_f[v]:
                            if fst[0] == u:
                                continue
                            tot = df[fst] + self._compute_turn_penalty(dir_f[fst], eff_d) + nd_cost
                            if tot < mu:
                                mu = tot
                                meet = (fst, nst_b)

        if meet is None:
            raise nx.NetworkXNoPath(f"No path between {start_node} and {end_node}.")
        fst, bst = meet
        path: List[str] = []
        cur_f: Optional[Tuple[Optional[str], str]] = fst
        while cur_f is not None:
            path.append(cur_f[1])
            cur_f = pf_prev.get(cur_f)
        path.reverse()
        cur_b: Optional[Tuple[str, Optional[str]]] = pb_next.get(bst)
        while cur_b is not None:
            path.append(cur_b[0])
            cur_b = pb_next.get(cur_b)
        return path

    @staticmethod
    def _build_default_q7_corridor_graph() -> nx.DiGraph:
        """
        Khởi tạo đồ thị lõi Quận 7 (Lotte Mart, Cầu Kênh Tẻ, Him Lam, Nguyễn Thị Thập,
        Lê Văn Lương, TDTU, RMIT, Crescent Mall) phục vụ chạy độc lập khi chưa có file cache.
        """
        g = nx.DiGraph()
        core_nodes = {
            "KENH_TE_FOOT": {"y": 10.7485, "x": 106.7018, "name": "Chan Cau Kenh Te"},
            "LOTTE_MART_Q7": {"y": 10.7420, "x": 106.7012, "name": "Lotte Mart Quan 7"},
            "HIM_LAM_D1": {"y": 10.7445, "x": 106.6985, "name": "KDC Him Lam"},
            "NGUYEN_THI_THAP_LE_VAN_LUONG": {"y": 10.7425, "x": 106.6960, "name": "Nguyen Thi Thap - Le Van Luong"},
            "NGUYEN_THI_THAP_LAM_VAN_BEN": {"y": 10.7430, "x": 106.7160, "name": "Nguyen Thi Thap - Lam Van Ben"},
            "TDTU_GATE": {"y": 10.7325, "x": 106.6992, "name": "Dai hoc Ton Duc Thang"},
            "RMIT_GATE": {"y": 10.7295, "x": 106.6945, "name": "Dai hoc RMIT"},
            "LE_VAN_LUONG_RACH_DIA": {"y": 10.7280, "x": 106.6955, "name": "Cau Rach Dia - Le Van Luong"},
            "CRESCENT_MALL": {"y": 10.7290, "x": 106.7215, "name": "Crescent Mall Phu My Hung"},
        }
        for nid, attrs in core_nodes.items():
            g.add_node(nid, **attrs)

        core_edges = [
            # Tuyến ngắn nhưng trũng ngập: Nguyễn Hữu Thọ (Lotte Mart <-> TDTU)
            ("KENH_TE_FOOT", "LOTTE_MART_Q7", 750.0, "Duong Nguyen Huu Tho"),
            ("LOTTE_MART_Q7", "TDTU_GATE", 1100.0, "Duong Nguyen Huu Tho (Ron ngap)"),
            ("TDTU_GATE", "RMIT_GATE", 650.0, "Dai lo Nguyen Van Linh"),
            ("TDTU_GATE", "CRESCENT_MALL", 2400.0, "Dai lo Nguyen Van Linh"),
            # Tuyến vòng cao ráo: Nguyễn Thị Thập -> Lê Văn Lương -> TDTU / RMIT
            ("KENH_TE_FOOT", "HIM_LAM_D1", 550.0, "Duong D1 Him Lam (Cao rao)"),
            ("LOTTE_MART_Q7", "NGUYEN_THI_THAP_LE_VAN_LUONG", 580.0, "Duong Nguyen Thi Thap (Cao rao)"),
            ("HIM_LAM_D1", "NGUYEN_THI_THAP_LE_VAN_LUONG", 350.0, "Duong D1 - Nguyen Thi Thap (Cao rao)"),
            ("NGUYEN_THI_THAP_LE_VAN_LUONG", "TDTU_GATE", 980.0, "Duong Le Van Luong - Cau Ong Lon (Cao rao)"),
            ("NGUYEN_THI_THAP_LE_VAN_LUONG", "RMIT_GATE", 1350.0, "Duong Le Van Luong"),
            ("RMIT_GATE", "LE_VAN_LUONG_RACH_DIA", 350.0, "Duong Le Van Luong"),
            ("LOTTE_MART_Q7", "NGUYEN_THI_THAP_LAM_VAN_BEN", 1600.0, "Duong Nguyen Thi Thap (Cao rao)"),
        ]
        for u, v, length_m, name in core_edges:
            g.add_edge(u, v, length_m=length_m, name=name, oneway=False)
            g.add_edge(v, u, length_m=length_m, name=name, oneway=False)

        return g

    def _enrich_interconnected_corridors(self) -> None:
        """
        Đồng bộ hóa tọa độ mặt đường thật từ OpenStreetMap (WKT LineString) và bổ sung
        các nút giao / hành lang song song (Đường trũng ngắn vs Đại lộ cao ráo) cho Quận 7, Quận 8, Nhà Bè.
        """
        for nid, attrs in OSM_CORRIDOR_NODES.items():
            if nid not in self.graph:
                self.graph.add_node(nid, **attrs)
            else:
                self.graph.nodes[nid]["y"] = float(attrs["y"])
                self.graph.nodes[nid]["x"] = float(attrs["x"])
                if not self.graph.nodes[nid].get("name"):
                    self.graph.nodes[nid]["name"] = attrs["name"]

        # Đảm bảo các cạnh cơ sở và cạnh mở rộng đều có đầy đủ WKT LineString bám khít lòng đường
        for edge_list in (OSM_BASE_EDGES, OSM_EXTRA_EDGES):
            for u, v, length_m, elev, sink, hist, road_name, fwd_wkt, rev_wkt in edge_list:
                if not self.graph.has_edge(u, v):
                    self.graph.add_edge(
                        u,
                        v,
                        length_m=float(length_m),
                        elevation_m=float(elev),
                        sink_depth_m=float(sink),
                        historical_flood_Dynamic=float(hist),
                        name=road_name,
                        geometry=fwd_wkt,
                        oneway=False,
                    )
                else:
                    ed_uv = self._get_single_edge_dict(u, v)
                    if not ed_uv.get("geometry"):
                        ed_uv["geometry"] = fwd_wkt

                if not self.graph.has_edge(v, u):
                    self.graph.add_edge(
                        v,
                        u,
                        length_m=float(length_m),
                        elevation_m=float(elev),
                        sink_depth_m=float(sink),
                        historical_flood_Dynamic=float(hist),
                        name=road_name,
                        geometry=rev_wkt,
                        oneway=False,
                    )
                else:
                    ed_vu = self._get_single_edge_dict(v, u)
                    if not ed_vu.get("geometry"):
                        ed_vu["geometry"] = rev_wkt

    def _get_single_edge_dict(
        self,
        u: Any,
        v: Any,
        key: Any = None,
        graph_ref: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Trả về dict thuộc tính của cạnh (u, v) hỗ trợ DiGraph, MultiDiGraph và _QueryOverlayGraph."""
        target_graph = graph_ref if graph_ref is not None else self.graph
        raw_ed = target_graph.get_edge_data(u, v) or {}
        if (
            raw_ed
            and "length_m" not in raw_ed
            and "geometry" not in raw_ed
            and isinstance(next(iter(raw_ed.values()), None), dict)
        ):
            if key is not None and key in raw_ed and isinstance(raw_ed[key], dict):
                return raw_ed[key]
            return next(iter(raw_ed.values()))
        return raw_ed

    def _assign_default_flood_risks(self, preserve_existing: bool = True) -> None:
        """
        Gán điểm rủi ro ngập R_e và độ trũng sink_depth_m dựa trên đặc điểm địa hình thực tế:
        - Nguyễn Hữu Thọ (trũng Lotte/trục chính), Huỳnh Tấn Phát, Trần Xuân Soạn, Khánh Hội (Rốn ngập):
          R_e = 0.85, sink_depth = 1.20m
        - Lê Văn Lương (Trục tránh ngập / đoạn ven kênh):
          R_e = 0.20, sink_depth = 0.35m
        - Đường D1 Him Lam, Nguyễn Văn Linh, Nguyễn Lương Bằng, Tạ Quang Bửu, Đầu cầu Kênh Tẻ (Cao ráo):
          R_e = 0.05, sink_depth = 0.10m
        """
        for _, _, data in self.graph.edges(data=True):
            if preserve_existing and "risk_score" in data and float(data["risk_score"]) > 0.0:
                if "sink_depth_m" not in data:
                    data["sink_depth_m"] = round(float(data["risk_score"]) * 1.2, 2)
                continue

            name_norm = strip_vietnamese_accents(str(data.get("name", "")))
            if "dau cau" in name_norm or "cao rao" in name_norm:
                data["risk_score"] = 0.05
                data["sink_depth_m"] = 0.10
            elif any(
                k in name_norm
                for k in [
                    "nguyen huu tho",
                    "huynh tan phat",
                    "tran xuan soan",
                    "khanh hoi",
                    "ron ngap",
                ]
            ):
                data["risk_score"] = 0.85
                data["sink_depth_m"] = 1.20
            elif "le van luong" in name_norm or "doan tay" in name_norm:
                data["risk_score"] = 0.20
                data["sink_depth_m"] = 0.35
            else:
                data["risk_score"] = 0.05
                data["sink_depth_m"] = 0.10

    def find_nearest_node(
        self,
        coords: Tuple[float, float],
        exclude_node: Optional[str] = None,
    ) -> str:
        """
        Tìm nút giao hoặc nút nội suy 2 chiều trên đồ thị gần nhất với tọa độ GPS cho trước
        bằng khoảng cách phẳng cục bộ trên chỉ mục RAM _intersection_nodes_index.
        """
        if getattr(self, "_indexed_graph_id", None) != id(self.graph) or not hasattr(self, "_intersection_nodes_index"):
            self._rebuild_intersection_index()

        lat0, lon0 = float(coords[0]), float(coords[1])
        cos_lat = math.cos(math.radians(lat0))
        min_dist2 = float("inf")
        nearest_node = None

        for str_id, lat_val, lon_val in self._intersection_nodes_index:
            if exclude_node and str_id == exclude_node:
                continue
            d2 = (lat_val - lat0) ** 2 + ((lon_val - lon0) * cos_lat) ** 2
            if d2 < min_dist2:
                min_dist2 = d2
                nearest_node = str_id

        if nearest_node is not None:
            return nearest_node

        for node_id, data in self.graph.nodes(data=True):
            if not data.get("is_interpolated") or "y" not in data or "x" not in data:
                continue
            str_id = str(node_id)
            if exclude_node and str_id == exclude_node:
                continue
            d2 = (float(data["y"]) - lat0) ** 2 + ((float(data["x"]) - lon0) * cos_lat) ** 2
            if d2 < min_dist2:
                min_dist2 = d2
                nearest_node = str_id

        if nearest_node is not None:
            return nearest_node
        if exclude_node and exclude_node in self.graph:
            return str(exclude_node)
        return ""

    def apply_community_feedback_at_point(
        self,
        road_name: str,
        latitude: float,
        longitude: float,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        max_distance_m: float = 60.0,
    ) -> int:
        """
        Update the closest named graph segment (and its reverse pair `_rev` on two-way roads)
        to a confirmed report point using STRtree when indexed.
        """
        if not (10.64 <= latitude <= 10.77 and 106.61 <= longitude <= 106.77):
            return 0

        def road_key(value: str) -> str:
            value = re.sub(r"\([^)]*\)", "", (value or "").split(",", 1)[0])
            value = strip_vietnamese_accents(value).casefold()
            value = re.sub(r"^\s*(?:\d+[a-z]?\s+)?(?:duong\s+)?", "", value)
            return " ".join(re.findall(r"[a-z0-9]+", value))

        target = road_key(road_name)
        if len(target) < 5:
            return 0
        cos_lat = max(1e-6, math.cos(math.radians(float(latitude))))
        lon_scale = 111_320.0 * cos_lat
        point = Point(longitude * lon_scale, latitude * 111_320.0)
        closest: tuple[float, Optional[str]] = (float("inf"), None)

        if getattr(self, "_edge_strtree", None) is not None and getattr(self, "_edge_strtree_graph_id", -1) == id(self.graph):
            search_radius_m = float(max_distance_m) + 5.0
            dlat = search_radius_m / 111_320.0
            dlon = search_radius_m / lon_scale
            q_box = box(longitude - dlon, latitude - dlat, longitude + dlon, latitude + dlat)
            for idx in self._edge_strtree.query(q_box):
                u, v, key, line, _ = self._edge_records[int(idx)]
                data = self._get_single_edge_dict(u, v, key=key)
                if road_key(str(data.get("name", ""))) != target:
                    continue
                edge_id = data.get("sub_edge_id")
                if not edge_id:
                    continue
                try:
                    distance = point.distance(scale(line, xfact=lon_scale, yfact=111_320.0, origin=(0, 0)))
                except (ValueError, TypeError):
                    continue
                if distance < closest[0]:
                    closest = (distance, str(edge_id))
        else:
            for u, v, data in self.graph.edges(data=True):
                if road_key(str(data.get("name", ""))) != target:
                    continue
                edge_id = data.get("sub_edge_id")
                if not edge_id:
                    continue
                try:
                    geometry = data.get("geometry")
                    line = wkt.loads(geometry) if isinstance(geometry, str) else geometry
                    if line is None:
                        start, end = self.graph.nodes[u], self.graph.nodes[v]
                        line = LineString([(float(start["x"]), float(start["y"])),
                                           (float(end["x"]), float(end["y"]))])
                    distance = point.distance(scale(line, xfact=lon_scale, yfact=111_320.0, origin=(0, 0)))
                except (ValueError, TypeError, KeyError):
                    continue
                if distance < closest[0]:
                    closest = (distance, str(edge_id))

        updated_local = 0
        if closest[0] <= max_distance_m and closest[1] is not None:
            updated_local = self.apply_community_feedback_to_graph(
                location_or_road_name=closest[1],
                reported_status=reported_status,
                water_depth_cm=water_depth_cm,
                strict_edge_id=True,
                _propagate_detail=False,
                sync_reverse_pair=True,
            )

        if self._is_corridor_graph:
            for detail_pf in list(FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.values()):
                if detail_pf is not None and detail_pf is not self:
                    updated_local = max(
                        updated_local,
                        detail_pf.apply_community_feedback_at_point(
                            road_name=road_name,
                            latitude=latitude,
                            longitude=longitude,
                            reported_status=reported_status,
                            water_depth_cm=water_depth_cm,
                            max_distance_m=max_distance_m,
                        ),
                    )
        return updated_local

    # // Pattern B2: Noisy reports — Hàm làm mượt EWMA alpha = 0.35 lọc nhiễu báo cáo cộng đồng
    def apply_community_feedback_to_graph(
        self,
        location_or_road_name: str,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        alpha_ewma: float = 0.35,
        strict_edge_id: bool = False,
        _propagate_detail: bool = True,
        sync_reverse_pair: bool = False,
    ) -> int:
        """
        [Pattern B2: Noisy reports]
        Cập nhật trực tiếp phản hồi cộng đồng vào đồ thị trong bộ nhớ theo công thức làm mượt EWMA:
            h_new(e) = (1 - alpha) * h_old(e) + alpha * h_reported   (với alpha = 0.35)
        Trả về số phân đoạn đường đã được cập nhật trọng số rủi ro.
        """
        target_norm = strip_vietnamese_accents(location_or_road_name or "")
        if not target_norm:
            return 0
        target_ids = {target_norm}
        if strict_edge_id and sync_reverse_pair:
            if target_norm.endswith("_rev"):
                target_ids.add(target_norm[:-4])
            else:
                target_ids.add(f"{target_norm}_rev")

        status_clean = (reported_status or "shallow").strip().lower()
        target_risk_map = {
            "deep": 0.90,
            "shallow": 0.50,
            "dry": 0.05,
        }
        reported_risk = target_risk_map.get(status_clean, 0.50)

        if water_depth_cm is not None:
            reported_depth_m = max(0.0, float(water_depth_cm) / 100.0)
        else:
            default_depth_m = {"deep": 0.45, "shallow": 0.20, "dry": 0.0}
            reported_depth_m = default_depth_m.get(status_clean, 0.20)

        alpha = max(0.05, min(1.0, float(alpha_ewma)))
        updated_count = 0

        for _, _, data in self.graph.edges(data=True):
            edge_name_norm = strip_vietnamese_accents(str(data.get("name", "")))
            sub_id_norm = strip_vietnamese_accents(str(data.get("sub_edge_id", "")))
            if (sub_id_norm and sub_id_norm in target_ids) or (
                not strict_edge_id and target_norm in edge_name_norm
            ):
                old_risk = float(data.get("risk_score", 0.10))
                old_depth_m = float(data.get("water_depth_m", float(data.get("sink_depth_m", 0.10)) * 0.25))
                data["risk_score"] = round((1.0 - alpha) * old_risk + alpha * reported_risk, 3)
                data["water_depth_m"] = round((1.0 - alpha) * old_depth_m + alpha * reported_depth_m, 3)
                updated_count += 1

        if updated_count > 0 and hasattr(self, "_snap_cand_cache"):
            self._snap_cand_cache.clear()

        if _propagate_detail and self._is_corridor_graph:
            for detail_pf in list(FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.values()):
                if detail_pf is not None and detail_pf is not self:
                    detail_pf.apply_community_feedback_to_graph(
                        location_or_road_name=location_or_road_name,
                        reported_status=reported_status,
                        water_depth_cm=water_depth_cm,
                        alpha_ewma=alpha_ewma,
                        strict_edge_id=strict_edge_id,
                        _propagate_detail=False,
                        sync_reverse_pair=sync_reverse_pair,
                    )
        return updated_count

    # // Pattern A3: Tide + Rain — Hàm tính độ sâu ngập kết hợp đỉnh triều > 1.35m và lượng mưa
    def estimate_edge_water_depth_m(
        self,
        edge_data: dict,
        rain_level: RainLevel,
        tide_level: Optional[float] = None,
    ) -> float:
        """
        [Nhiệm vụ Thứ Hai - Tuần 2 | Pattern A3: Tide + Rain]
        Ước lượng độ sâu cột nước ngập thực tế (mét) trên đoạn đường:
        - Nếu cạnh có sẵn số đo 'water_depth_m' thực tế thì ưu tiên sử dụng.
        - Ngược lại, tính từ độ trũng lòng chảo (sink_depth_m), hệ số mưa (gamma) và đỉnh triều (> 1.35m).
        """
        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if gamma <= 0.0 and (tide_level is None or tide_level <= 1.35) and "water_depth_m" not in edge_data:
            return 0.0

        if "water_depth_m" in edge_data and edge_data["water_depth_m"] is not None:
            return max(0.0, float(edge_data["water_depth_m"]))

        sink_depth = float(edge_data.get("sink_depth_m", 0.0))
        tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
        return max(0.0, (sink_depth * 0.25 * gamma) + tidal_surge)

    def is_edge_passable_for_vehicle(
        self,
        edge_data: dict,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
    ) -> bool:
        """
        [Nhiệm vụ Thứ Hai - Tuần 2] Kiểm tra đoạn đường có an toàn cho phương tiện đi qua không:
        - Xe tay ga (SCOOTER):   <= 0.15m (15cm)
        - Xe số (MOTORBIKE):     <= 0.25m (25cm)
        - Ô tô (CAR):            <= 0.45m (45cm)
        Trả về True nếu giữ lại cạnh, False nếu phải tỉa bỏ (Prune).
        """
        wd = edge_data.get("water_depth_m")
        if wd is not None:
            water_depth_m = max(0.0, float(wd))
        else:
            gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
            if gamma <= 0.0 and (tide_level is None or tide_level <= 1.35):
                water_depth_m = 0.0
            else:
                sink_depth = float(edge_data.get("sink_depth_m", 0.0))
                tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
                water_depth_m = max(0.0, (sink_depth * 0.25 * gamma) + tidal_surge)
        return water_depth_m <= vehicle_type.safe_clearance_m

    def get_pruned_graph_view(
        self,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        base_graph: Optional[nx.Graph] = None,
    ) -> nx.Graph:
        """
        [Nhiệm vụ Thứ Hai - Tuần 2] Tạo đồ thị con (Read-only Subgraph View, O(1) bộ nhớ)
        đã tỉa bỏ toàn bộ các đoạn đường có mực nước vượt ngưỡng phương tiện.
        Sử dụng bộ nhớ đệm passable_cache theo truy vấn để khi vòng lặp Recalibration
        chạy 27 lần liên tiếp, mỗi cạnh chỉ cần kiểm tra ngưỡng ngập đúng 1 lần duy nhất.
        """
        target_graph = base_graph if base_graph is not None else self.graph
        is_multi = target_graph.is_multigraph()
        passable_cache: Dict[Any, bool] = {}

        if is_multi:
            def filter_multi_edge(u, v, key):
                cache_key = (u, v, key)
                res = passable_cache.get(cache_key)
                if res is None:
                    edge_data = target_graph[u][v][key]
                    res = self.is_edge_passable_for_vehicle(
                        edge_data=edge_data,
                        rain_level=rain_level,
                        vehicle_type=vehicle_type,
                        tide_level=tide_level,
                    )
                    passable_cache[cache_key] = res
                return res
            view = nx.subgraph_view(target_graph, filter_edge=filter_multi_edge)
            if target_graph is self.graph:
                self._last_pruned_view = view
            return view
        else:
            root_graph = getattr(target_graph, "_graph", target_graph)
            node_ok = getattr(target_graph, "_NODE_OK", nx.classes.filters.no_filter)
            raw_adj = root_graph._adj
            safe_c = vehicle_type.safe_clearance_m
            gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
            tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
            water_mult = 0.25 * gamma
            dry_fast = gamma <= 0.0 and (tide_level is None or tide_level <= 1.35)
            sink_ok_cache: Dict[Any, bool] = {}

            def filter_single_edge(u, v):
                edge_data = raw_adj[u][v]
                wd = edge_data.get("water_depth_m")
                if wd is not None:
                    return max(0.0, float(wd)) <= safe_c
                if dry_fast:
                    return True
                s_val = edge_data.get("sink_depth_m", 0.0)
                res = sink_ok_cache.get(s_val)
                if res is None:
                    depth = max(0.0, float(s_val) * water_mult + tidal_surge)
                    res = depth <= safe_c
                    sink_ok_cache[s_val] = res
                return res

            view = nx.subgraph_view(root_graph, filter_node=node_ok, filter_edge=filter_single_edge)
            corridor_nodes = getattr(target_graph, "_corridor_allowed_nodes", None)
            if corridor_nodes is not None:
                view._corridor_allowed_nodes = corridor_nodes
            view._is_pruned_view = True
            view._pruned_params = (rain_level, vehicle_type, tide_level)
            if target_graph is self.graph:
                self._last_pruned_view = view
            return view

    # // Pattern A1: Shortest-path trap — Phạt rủi ro beta * R(s) để tránh bẫy đường ngắn nhất bị ngập
    def _compute_edge_weight(
        self,
        edge_data: dict,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        beta: float = 4.5,
        gamma_scale: float = 1.0,
    ) -> float:
        """
        [Pattern A1: Shortest-path trap]
        Công thức tính trọng số cạnh vật lý đa biến:
          W_safe(e) = L_e * (1 + gamma_rain * min(4.0, beta * R_e) * vehicle_factor)
        Trong đó penalty kết hợp:
          - Mức độ mưa (gamma_rain) & Rủi ro địa hình (R_e) có chốt chặn min(4.0, beta * R_e)
          - Độ sâu ngập ước lượng so với chiều cao gầm xe an toàn (vehicle_type.safe_clearance_m)
          - Mực nước đỉnh triều (tide_level) nếu có
        """
        length = float(edge_data.get("effective_length_m", edge_data.get("length_m", edge_data.get("length", 100.0))))
        risk = float(edge_data.get("risk_score", 0.0))

        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if gamma <= 0.0 and (tide_level is None or tide_level <= 1.35) and "water_depth_m" not in edge_data:
            return length

        # Ước lượng độ sâu cột nước trên đoạn đường (m)
        estimated_water_depth_m = self.estimate_edge_water_depth_m(
            edge_data=edge_data,
            rain_level=rain_level,
            tide_level=tide_level,
        )

        # Kết hợp Tỉa cứng (h_e > C_v) và Phạt mềm theo tỷ lệ h_e / C_v:
        safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
        depth_ratio = estimated_water_depth_m / safe_clearance_m
        if estimated_water_depth_m > safe_clearance_m:
            over_ratio = depth_ratio - 1.0
            vehicle_factor = 1.0 + min(2.0, over_ratio * 0.5)
            clearance_scale = 1.0
        else:
            vehicle_factor = 1.0
            # Khi h_e <= C_v: xe gầm cao (Xe số 25cm, Ô tô 45cm) chịu phạt mềm theo tỷ lệ h_e / C_v
            if safe_clearance_m > 0.15:
                clearance_scale = min(1.0, (0.15 / safe_clearance_m) * (0.4 + 0.6 * depth_ratio))
            else:
                clearance_scale = 1.0

        base_gamma = max(gamma, 0.5) if (tide_level and tide_level > 1.35) else gamma
        eff_gamma = max(0.0, base_gamma * float(gamma_scale) * clearance_scale)
        return compute_flood_penalty_weight(
            length_m=length,
            risk_score=risk,
            beta=beta,
            gamma_rain=eff_gamma,
            vehicle_factor=vehicle_factor,
        )

    def _evaluate_path_length_and_risk(
        self,
        node_ids: List[Any],
        graph_ref: Optional[Any] = None,
    ) -> Tuple[float, float]:
        """
        Tính nhanh tổng chiều dài vật lý (m) và điểm rủi ro ngập trung bình có trọng số
        của một lộ trình (node_ids) trong O(|P|) để phục vụ tinh chỉnh tham số beta & gamma_rain.
        Bỏ qua các cạnh kết nối ảo Snap-to-Edge (_is_virtual_connector).
        """
        if len(node_ids) < 2:
            return (0.0, 0.0)
        total_len = 0.0
        weighted_risk = 0.0
        for i in range(1, len(node_ids)):
            edge_data = self._get_single_edge_dict(node_ids[i - 1], node_ids[i], graph_ref=graph_ref)
            if edge_data.get("_is_virtual_connector"):
                continue
            seg_len = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
            seg_risk = float(edge_data.get("risk_score", 0.0))
            total_len += seg_len
            weighted_risk += seg_risk * seg_len
        avg_risk = weighted_risk / total_len if total_len > 0 else 0.0
        return (total_len, avg_risk)

    def _find_snap_candidate_edges(
        self,
        coords: Tuple[float, float],
        max_radius_m: float = SNAP_MAX_RADIUS_M,
        top_k: int = SNAP_TOP_K_EDGES,
        edge_filter_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Truy vấn shapely.STRtree để lấy tối đa `top_k` cạnh gần tọa độ GPS nhất trong bán kính `max_radius_m` (m).
        Bảo đảm giữ đại diện làn ngược chiều cho đường đôi 2 làn tách biệt (như Đại lộ Nguyễn Văn Linh)
        và loại bỏ các đầu nối trùng đỉnh nút để nhường chỗ cho các hướng cạnh phân biệt.
        """
        if getattr(self, "_edge_strtree_graph_id", -1) != id(self.graph):
            self._rebuild_edge_spatial_index()
        if self._edge_strtree is None or not self._edge_records:
            return []

        snap_cache_key = (
            (round(float(coords[0]), 7), round(float(coords[1]), 7)),
            float(max_radius_m),
            int(top_k),
        )
        snap_cache = getattr(self, "_snap_cand_cache", None)
        if edge_filter_fn is None and isinstance(snap_cache, dict):
            cached_cands = snap_cache.get(snap_cache_key)
            if cached_cands is not None:
                return cached_cands

        lat0, lon0 = float(coords[0]), float(coords[1])
        cos_lat = max(1e-6, math.cos(math.radians(lat0)))
        dlat = max_radius_m / 111320.0
        dlon = max_radius_m / (111320.0 * cos_lat)
        query_box = box(lon0 - dlon, lat0 - dlat, lon0 + dlon, lat0 + dlat)
        pt = Point(lon0, lat0)

        hit_indices = self._edge_strtree.query(query_box)
        if len(hit_indices) == 0:
            return []

        nodes_map = self.graph._node
        near: List[Dict[str, Any]] = []
        for idx in hit_indices:
            u, v, key, line, length_m = self._edge_records[int(idx)]
            d_proj = float(line.project(pt))
            p_snap_geom = line.interpolate(d_proj)
            snap_lat = float(p_snap_geom.y)
            snap_lon = float(p_snap_geom.x)
            snap_dist_m = math.hypot(
                (snap_lat - lat0) * 111320.0,
                (snap_lon - lon0) * 111320.0 * cos_lat,
            )
            if snap_dist_m > max_radius_m:
                continue

            ratio = max(0.0, min(1.0, d_proj / line.length)) if line.length > 0.0 else 0.0
            edge_data = self._get_single_edge_dict(u, v, key=key)
            if edge_filter_fn is not None and not edge_filter_fn(edge_data):
                continue

            # Vector hướng tổng thể của đoạn cạnh để nhận diện 2 làn ngược chiều trên đại lộ đôi
            nu, nv = nodes_map.get(u, {}), nodes_map.get(v, {})
            if "y" in nu and "x" in nu and "y" in nv and "x" in nv:
                dy_m = (float(nv["y"]) - float(nu["y"])) * 111320.0
                dx_m = (float(nv["x"]) - float(nu["x"])) * 111320.0 * cos_lat
                mag = math.hypot(dx_m, dy_m)
                dir_vec = (dx_m / mag, dy_m / mag) if mag > 1e-6 else (0.0, 0.0)
            else:
                dir_vec = (0.0, 0.0)

            near.append(
                {
                    "u": u,
                    "v": v,
                    "key": key,
                    "line": line,
                    "length_m": length_m,
                    "d_proj": d_proj,
                    "ratio": ratio,
                    "p_snap": (round(snap_lat, 6), round(snap_lon, 6)),
                    "p_snap_exact": (snap_lat, snap_lon),
                    "snap_dist_m": snap_dist_m,
                    "dir_vec": dir_vec,
                    "edge_data": edge_data,
                }
            )

        if not near:
            return []

        near.sort(key=lambda c: (round(c["snap_dist_m"], 4), str(c["u"]), str(c["v"]), str(c["key"])))
        if near[0]["snap_dist_m"] <= 15.0 and bool(near[0]["edge_data"].get("oneway")):
            max_carriageway_gap_m = near[0]["snap_dist_m"] + 28.0
            near = [
                c
                for c in near
                if not bool(c["edge_data"].get("oneway")) or c["snap_dist_m"] <= max_carriageway_gap_m
            ]

        if self._is_corridor_graph:
            for cand in near:
                if cand["snap_dist_m"] <= 1.0 and (cand["ratio"] <= 1e-4 or cand["ratio"] >= 1.0 - 1e-4):
                    ep = cand["u"] if cand["ratio"] <= 1e-4 else cand["v"]
                    if not self.graph.nodes[ep].get("is_interpolated"):
                        return [cand]

        def _snap_signature(cand: Dict[str, Any]) -> Any:
            r_val = cand["ratio"]
            if r_val <= 1e-4:
                return ("NODE", cand["u"])
            if r_val >= 1.0 - 1e-4:
                return ("NODE", cand["v"])
            return ("EDGE", cand["u"], cand["v"], cand["key"])

        selected: List[Dict[str, Any]] = []
        used_sigs: set = set()
        used_edges: set = set()

        # Ưu tiên giữ 1 ứng viên gần nhất làm mốc chính
        first = near[0]
        selected.append(first)
        used_sigs.add(_snap_signature(first))
        used_edges.add((first["u"], first["v"], first["key"]))

        # Bảo đảm đại diện làn ngược chiều gần nhất (dot < -0.5) trong Top-K cho đại lộ đôi
        v0 = first["dir_vec"]
        if v0 != (0.0, 0.0) and top_k >= 2:
            for cand in near[1:]:
                vc = cand["dir_vec"]
                if vc == (0.0, 0.0):
                    continue
                if v0[0] * vc[0] + v0[1] * vc[1] < -0.5:
                    sig = _snap_signature(cand)
                    edge_id = (cand["u"], cand["v"], cand["key"])
                    if sig not in used_sigs and edge_id not in used_edges:
                        selected.append(cand)
                        used_sigs.add(sig)
                        used_edges.add(edge_id)
                        break

        # Bảo đảm 1 đại diện đường giao cắt khác tên (ngã tư / nhánh khô ráo không bị che bởi cạnh song song)
        first_road = strip_vietnamese_accents(
            self._clean_road_display_name(str(first["edge_data"].get("name", "")))[0]
        )
        if len(selected) < top_k and top_k >= 3:
            for cand in near[1:]:
                cand_road = strip_vietnamese_accents(
                    self._clean_road_display_name(str(cand["edge_data"].get("name", "")))[0]
                )
                if cand_road == first_road:
                    continue
                sig = _snap_signature(cand)
                edge_id = (cand["u"], cand["v"], cand["key"])
                if sig not in used_sigs and edge_id not in used_edges:
                    selected.append(cand)
                    used_sigs.add(sig)
                    used_edges.add(edge_id)
                    break

        # Bổ sung các cạnh khác biệt gần nhất còn lại cho đủ Top-K
        for cand in near[1:]:
            if len(selected) >= top_k:
                break
            sig = _snap_signature(cand)
            edge_id = (cand["u"], cand["v"], cand["key"])
            if sig not in used_sigs and edge_id not in used_edges:
                selected.append(cand)
                used_sigs.add(sig)
                used_edges.add(edge_id)

        # Nếu vẫn thiếu (nhiều cạnh cùng chạm một nút), nới lỏng trùng nút nhưng vẫn giữ khác cạnh
        if len(selected) < top_k:
            for cand in near[1:]:
                if len(selected) >= top_k:
                    break
                edge_id = (cand["u"], cand["v"], cand["key"])
                if edge_id not in used_edges:
                    selected.append(cand)
                    used_edges.add(edge_id)

        result_cands = selected[:top_k]
        if edge_filter_fn is None and isinstance(snap_cache, dict):
            snap_cache[snap_cache_key] = result_cands
        return result_cands

    def split_edge_at_point(
        self,
        u: Any,
        v: Any,
        coords: Tuple[float, float],
        key: Any = None,
        line: Optional[LineString] = None,
        d_proj: Optional[float] = None,
        ratio: Optional[float] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any], Tuple[float, float], float]:
        """
        Tách động một cạnh (u, v) tại điểm chiếu vuông góc gần `coords` nhất bằng `shapely.ops.substring`.
        Bảo toàn toàn bộ risk_score, sink_depth_m, water_depth_m, name, sub_edge_id để
        verify_selected_edges() xác thực được từng phân đoạn cắt (không bị UNKNOWN_DEPTH).
        Không làm biến đổi self.graph trong RAM.
        """
        edge_data = self._get_single_edge_dict(u, v, key=key)
        nu = self.graph.nodes[u]
        nv = self.graph.nodes[v]
        u_coords = (float(nu["y"]), float(nu["x"]))
        v_coords = (float(nv["y"]), float(nv["x"]))

        if line is None:
            line = EdgeSplitter._orient_linestring(edge_data.get("geometry"), u_coords, v_coords)
            if line is None:
                line = LineString([(u_coords[1], u_coords[0]), (v_coords[1], v_coords[0])])

        if d_proj is None:
            pt = Point(float(coords[1]), float(coords[0]))
            d_proj = float(line.project(pt))
        p_snap_geom = line.interpolate(d_proj)
        snap_coords = (float(p_snap_geom.y), float(p_snap_geom.x))

        if ratio is None:
            ratio = max(0.0, min(1.0, d_proj / line.length)) if line.length > 0.0 else 0.0
        ratio = max(0.0, min(1.0, float(ratio)))

        len_orig = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
        len1 = round(len_orig * ratio, 4)
        len2 = round(max(0.0, len_orig - len1), 4)

        has_eff = "effective_length_m" in edge_data
        eff_orig = float(edge_data.get("effective_length_m", len_orig))
        eff1 = round(eff_orig * ratio, 4)
        eff2 = round(max(0.0, eff_orig - eff1), 4)

        seg1_geom = substring(line, 0.0, d_proj) if d_proj > 1e-12 else LineString([(u_coords[1], u_coords[0]), (snap_coords[1], snap_coords[0])])
        seg2_geom = substring(line, d_proj, line.length) if (line.length - d_proj) > 1e-12 else LineString([(snap_coords[1], snap_coords[0]), (v_coords[1], v_coords[0])])
        if not isinstance(seg1_geom, LineString) or len(seg1_geom.coords) < 2:
            seg1_geom = LineString([(u_coords[1], u_coords[0]), (snap_coords[1], snap_coords[0])])
        if not isinstance(seg2_geom, LineString) or len(seg2_geom.coords) < 2:
            seg2_geom = LineString([(snap_coords[1], snap_coords[0]), (v_coords[1], v_coords[0])])

        base_sub_id = str(edge_data.get("sub_edge_id") or f"{u}_{v}_{key if key is not None else 0}")

        seg1_attrs = dict(edge_data)
        seg1_attrs["length_m"] = len1
        if has_eff:
            seg1_attrs["effective_length_m"] = eff1
        seg1_attrs["sub_edge_id"] = f"{base_sub_id}__split_a"
        seg1_attrs["parent_sub_edge_id"] = base_sub_id
        seg1_attrs["geometry"] = seg1_geom.wkt
        seg1_attrs["_oriented_coords"] = tuple(
            (round(float(lat_v), 6), round(float(lon_v), 6)) for lon_v, lat_v in seg1_geom.coords
        )
        seg1_attrs["is_virtual_split"] = True

        seg2_attrs = dict(edge_data)
        seg2_attrs["length_m"] = len2
        if has_eff:
            seg2_attrs["effective_length_m"] = eff2
        seg2_attrs["sub_edge_id"] = f"{base_sub_id}__split_b"
        seg2_attrs["parent_sub_edge_id"] = base_sub_id
        seg2_attrs["geometry"] = seg2_geom.wkt
        seg2_attrs["_oriented_coords"] = tuple(
            (round(float(lat_v), 6), round(float(lon_v), 6)) for lon_v, lat_v in seg2_geom.coords
        )
        seg2_attrs["is_virtual_split"] = True

        return seg1_attrs, seg2_attrs, snap_coords, ratio

    def _build_corridor_subgraph_view(
        self,
        target_graph: nx.Graph,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
    ) -> nx.Graph:
        """
        Tạo cửa sổ hành lang đồ thị nx.subgraph_view bao quanh (origin_coords, dest_coords)
        với biên đệm margin = max(1200 m, 0.40 * haversine(origin, dest)) để thu hẹp không gian tìm kiếm.
        """
        dist_od_m = SpatialService.haversine_distance_m(origin_coords, dest_coords)
        margin_m = max(self.CORRIDOR_MIN_MARGIN_M, self.CORRIDOR_DISTANCE_RATIO * dist_od_m)
        ref_lat = 0.5 * (float(origin_coords[0]) + float(dest_coords[0]))
        cos_lat = max(1e-6, math.cos(math.radians(ref_lat)))
        dlat = margin_m / 111320.0
        dlon = margin_m / (111320.0 * cos_lat)

        lat_min = min(float(origin_coords[0]), float(dest_coords[0])) - dlat
        lat_max = max(float(origin_coords[0]), float(dest_coords[0])) + dlat
        lon_min = min(float(origin_coords[1]), float(dest_coords[1])) - dlon
        lon_max = max(float(origin_coords[1]), float(dest_coords[1])) + dlon

        if getattr(self, "_edge_strtree_graph_id", -1) != id(self.graph):
            self._rebuild_edge_spatial_index()

        coords_list = (
            self._node_coords_list
            if target_graph is self.graph
            else [
                (nid, float(nd["y"]), float(nd["x"]))
                for nid, nd in target_graph._node.items()
                if "y" in nd and "x" in nd
            ]
        )
        allowed_nodes = {
            nid for nid, y, x in coords_list if lat_min <= y <= lat_max and lon_min <= x <= lon_max
        }
        view = nx.subgraph_view(target_graph, filter_node=allowed_nodes.__contains__)
        view._corridor_allowed_nodes = allowed_nodes
        return view

    @staticmethod
    def _compute_static_flood_mult(
        est_depth_m: float, safe_clearance_m: float, base_gamma: float
    ) -> float:
        """Tính hệ số khuếch đại ngập tĩnh theo độ sâu ước lượng, khoảng sáng gầm xe và gamma nền."""
        est_d = max(0.0, est_depth_m)
        d_rat = est_d / safe_clearance_m
        if est_d > safe_clearance_m:
            vf = 1.0 + min(2.0, (d_rat - 1.0) * 0.5)
            cs = 1.0
        else:
            vf = 1.0
            cs = min(1.0, (0.15 / safe_clearance_m) * (0.4 + 0.6 * d_rat)) if safe_clearance_m > 0.15 else 1.0
        return max(0.0, base_gamma * cs) * max(1.0, vf)

    def _unwrap_fast_directed_search(
        self, search_graph: Any
    ) -> Optional[
        Tuple[
            Any,
            Any,
            Dict[Any, Dict[Any, Any]],
            Dict[Any, Dict[Any, Any]],
            Dict[Any, Dict[str, Any]],
            Optional[set],
            Optional[Tuple[RainLevel, VehicleType, Optional[float]]],
        ]
    ]:
        """
        Tách lớp phủ _QueryOverlayGraph / corridor view / pruned view về trực tiếp _adj/_pred
        của self.graph để chạy Bidirectional A* gốc không qua overhead NetworkX subgraph_view.
        Trả về None nếu đồ thị không phải DiGraph chuẩn hoặc dùng bộ lọc tùy chỉnh bên ngoài.
        """
        if not search_graph.is_directed() or search_graph.is_multigraph():
            return None
        if isinstance(search_graph, _QueryOverlayGraph):
            extra_adj = search_graph._extra_adj
            extra_pred = search_graph._extra_pred
            extra_nodes = search_graph._extra_nodes
            base = search_graph._base
        else:
            extra_adj = {}
            extra_pred = {}
            extra_nodes = {}
            base = search_graph

        if base is self.graph:
            return (self.graph._adj, self.graph._pred, extra_adj, extra_pred, extra_nodes, None, None)

        if getattr(base, "_graph", None) is self.graph:
            allowed_nodes = getattr(base, "_corridor_allowed_nodes", None)
            is_pruned = bool(getattr(base, "_is_pruned_view", False))
            if allowed_nodes is None and getattr(base, "_NODE_OK", None) is not nx.classes.filters.no_filter:
                return None
            if not is_pruned and getattr(base, "_EDGE_OK", None) is not nx.classes.filters.no_filter:
                return None
            pruned_params = getattr(base, "_pruned_params", None) if is_pruned else None
            return (
                self.graph._adj,
                self.graph._pred,
                extra_adj,
                extra_pred,
                extra_nodes,
                allowed_nodes,
                pruned_params,
            )
        return None

    def _fast_bidirectional_astar(
        self,
        search_graph: Any,
        start_node: Any,
        end_node: Any,
        shortest_only: bool = False,
        beta_val: float = DEFAULT_BETA_PENALTY,
        g_scale: float = 1.0,
        rain_level: RainLevel = RainLevel.MEDIUM,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        unwrapped: Optional[Tuple[Any, ...]] = None,
    ) -> List[Any]:
        """
        Bidirectional A* (thế năng nhất quán Goldberg-Harrelson) chạy trực tiếp trên _adj/_pred
        của đồ thị gốc kết hợp lớp phủ _QueryOverlayGraph, cửa sổ hành lang và bộ lọc gầm xe nội tuyến.
        Bảo toàn 100% tính tối ưu toán học tương đương Dijkstra/nx.astar_path trên cùng hàm trọng số.
        """
        spec = unwrapped if unwrapped is not None else self._unwrap_fast_directed_search(search_graph)
        if spec is None:
            raise ValueError("search_graph không tương thích với _fast_bidirectional_astar.")

        raw_adj, raw_pred, extra_adj, extra_pred, extra_nodes, allowed_nodes, pruned_params = spec

        start_ok = (start_node in extra_nodes) or (
            start_node in raw_adj and (allowed_nodes is None or start_node in allowed_nodes)
        )
        end_ok = (end_node in extra_nodes) or (
            end_node in raw_adj and (allowed_nodes is None or end_node in allowed_nodes)
        )
        if not start_ok or not end_ok:
            raise nx.NodeNotFound(f"Either source {start_node} or target {end_node} is not in G")
        if start_node == end_node:
            return [start_node]

        if getattr(self, "_edge_strtree_graph_id", -1) != id(self.graph):
            self._rebuild_edge_spatial_index()

        eff_scale = min(float(getattr(self, "_admissible_h_scale", 0.0)), float(self.ASTAR_HEURISTIC_SCALE))
        base_coords_yx = self._node_coords_yx
        extra_yx: Dict[Any, Tuple[float, float]] = (
            {
                ex_id: (float(ex_nd["y"]), float(ex_nd["x"]))
                for ex_id, ex_nd in extra_nodes.items()
                if "y" in ex_nd and "x" in ex_nd
            }
            if extra_nodes
            else {}
        )
        s_yx = extra_yx.get(start_node) if start_node in extra_yx else base_coords_yx.get(start_node)
        t_yx = extra_yx.get(end_node) if end_node in extra_yx else base_coords_yx.get(end_node)
        use_pot = eff_scale > 0.0 and s_yx is not None and t_yx is not None
        if use_pot:
            sy, sx = s_yx
            ty, tx = t_yx
            lat_k = eff_scale * 111000.0
            lon_k = eff_scale * 111000.0 * math.cos(math.radians(0.5 * (sy + ty)))
        else:
            sy = sx = ty = tx = lat_k = lon_k = 0.0

        enforce_passable = pruned_params is not None
        if enforce_passable:
            p_rain, p_veh, p_tide = pruned_params
            p_safe_c = p_veh.safe_clearance_m
            p_gamma = self.RAIN_GAMMA_MAP.get(p_rain, 1.0)
            p_tidal_surge = max(0.0, (p_tide - 1.35) * 0.5) if p_tide else 0.0
            p_water_mult = 0.25 * p_gamma
            p_dry_fast = p_gamma <= 0.0 and (p_tide is None or p_tide <= 1.35)
            p_sink_ok_cache: Dict[Any, bool] = {}
        else:
            p_safe_c = 0.0
            p_tidal_surge = 0.0
            p_water_mult = 0.0
            p_dry_fast = True
            p_sink_ok_cache = {}

        b_float = float(beta_val)
        g_float = 0.0 if shortest_only else max(0.0, float(g_scale))
        use_flood_weight = g_float > 0.0
        if use_flood_weight:
            base_gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
            if tide_level and tide_level > 1.35:
                base_gamma = max(base_gamma, 0.5)
            raw_gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
            safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
            w_tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
            w_water_mult = 0.25 * raw_gamma
            w_dry_skip = base_gamma <= 0.0 and (tide_level is None or tide_level <= 1.35)
            sink_mult_cache: Dict[Any, float] = {}
        else:
            base_gamma = 0.0
            safe_clearance_m = 0.15
            w_tidal_surge = 0.0
            w_water_mult = 0.0
            w_dry_skip = True
            sink_mult_cache = {}

        hypot = math.hypot
        heappush = heapq.heappush
        heappop = heapq.heappop
        inf = float("inf")
        pot_cache: Dict[Any, float] = {}
        pot_get = pot_cache.get
        coords_get = base_coords_yx.get
        extra_yx_get = extra_yx.get if extra_yx else None

        if use_pot:
            pot_s = 0.5 * hypot((sy - ty) * lat_k, (sx - tx) * lon_k)
            pot_t = -pot_s
            pot_cache[start_node] = pot_s
            pot_cache[end_node] = pot_t
        else:
            pot_s = 0.0
            pot_t = 0.0

        dist_f: Dict[Any, float] = {start_node: 0.0}
        dist_b: Dict[Any, float] = {end_node: 0.0}
        dist_f_get = dist_f.get
        dist_b_get = dist_b.get
        prev_f: Dict[Any, Any] = {start_node: None}
        next_b: Dict[Any, Any] = {end_node: None}
        settled_f: set = set()
        settled_b: set = set()
        pq_f: List[Tuple[float, int, float, Any]] = [(pot_s, 0, 0.0, start_node)]
        pq_b: List[Tuple[float, int, float, Any]] = [(-pot_t, 1, 0.0, end_node)]
        seq = 2
        mu = inf
        meet: Any = None
        has_extra_adj = bool(extra_adj)
        has_extra_pred = bool(extra_pred)
        extra_adj_get = extra_adj.get
        extra_pred_get = extra_pred.get
        raw_adj_get = raw_adj.get
        raw_pred_get = raw_pred.get
        p_sink_get = p_sink_ok_cache.get
        s_mult_get = sink_mult_cache.get
        has_allowed = allowed_nodes is not None

        compute_sm = self._compute_static_flood_mult

        while pq_f and pq_b:
            while pq_f and pq_f[0][3] in settled_f:
                heappop(pq_f)
            while pq_b and pq_b[0][3] in settled_b:
                heappop(pq_b)
            if not pq_f or not pq_b:
                break
            if pq_f[0][0] + pq_b[0][0] >= mu:
                break

            expand_fwd = len(pq_f) <= len(pq_b)
            if expand_fwd:
                _, _, d_u, u = heappop(pq_f)
                settled_f.add(u)
                ex_map = extra_adj_get(u) if has_extra_adj else None
                base_map = raw_adj_get(u)
                settled_cur = settled_f
                dist_cur = dist_f
                dist_cur_get = dist_f_get
                dist_other_get = dist_b_get
                parent_cur = prev_f
                pq_cur = pq_f
            else:
                _, _, d_u, u = heappop(pq_b)
                settled_b.add(u)
                ex_map = extra_pred_get(u) if has_extra_pred else None
                base_map = raw_pred_get(u)
                settled_cur = settled_b
                dist_cur = dist_b
                dist_cur_get = dist_b_get
                dist_other_get = dist_f_get
                parent_cur = next_b
                pq_cur = pq_b

            if ex_map is None:
                if base_map is None:
                    continue
                iter_groups = ((base_map.items(), has_allowed, None),)
            elif base_map is None:
                iter_groups = ((ex_map.items(), False, None),)
            else:
                iter_groups = (
                    (ex_map.items(), False, None),
                    (base_map.items(), has_allowed, ex_map),
                )

            for items_iter, check_allowed, skip_set in iter_groups:
                for v, ed in items_iter:
                    if (skip_set is not None and v in skip_set) or (check_allowed and v not in allowed_nodes) or v in settled_cur:
                        continue

                    wd = ed.get("water_depth_m") if (enforce_passable or use_flood_weight) else None
                    s_val = None
                    if enforce_passable:
                        if wd is not None:
                            if max(0.0, float(wd)) > p_safe_c:
                                continue
                        elif not p_dry_fast:
                            s_val = ed.get("sink_depth_m", 0.0)
                            ok = p_sink_get(s_val)
                            if ok is None:
                                ok = max(0.0, float(s_val) * p_water_mult + p_tidal_surge) <= p_safe_c
                                p_sink_ok_cache[s_val] = ok
                            if not ok:
                                continue

                    l_raw = ed.get("effective_length_m")
                    if l_raw is None:
                        l_raw = ed.get("length_m", ed.get("length", 100.0))
                    w = float(l_raw)

                    if use_flood_weight and not ed.get("_is_virtual_connector"):
                        r_raw = ed.get("risk_score")
                        if r_raw and not (w_dry_skip and wd is None):
                            r_e = float(r_raw)
                            if wd is not None:
                                sm = compute_sm(float(wd), safe_clearance_m, base_gamma)
                            else:
                                if s_val is None:
                                    s_val = ed.get("sink_depth_m", 0.0)
                                sm = s_mult_get(s_val)
                                if sm is None:
                                    sm = compute_sm(
                                        float(s_val) * w_water_mult + w_tidal_surge,
                                        safe_clearance_m,
                                        base_gamma,
                                    )
                                    sink_mult_cache[s_val] = sm
                            if sm > 0.0 and r_e > 0.0:
                                br = b_float * r_e
                                w *= 1.0 + g_float * sm * (4.0 if br > 4.0 else br)

                    nd = d_u + w
                    if nd < dist_cur_get(v, inf):
                        dist_cur[v] = nd
                        parent_cur[v] = u
                        if use_pot:
                            pv = pot_get(v)
                            if pv is None:
                                yx = coords_get(v)
                                if yx is None and extra_yx_get is not None:
                                    yx = extra_yx_get(v)
                                pv = (
                                    0.5
                                    * (
                                        hypot((yx[0] - ty) * lat_k, (yx[1] - tx) * lon_k)
                                        - hypot((yx[0] - sy) * lat_k, (yx[1] - sx) * lon_k)
                                    )
                                    if yx is not None
                                    else 0.0
                                )
                                pot_cache[v] = pv
                            heappush(pq_cur, (nd + pv if expand_fwd else nd - pv, seq, nd, v))
                        else:
                            heappush(pq_cur, (nd, seq, nd, v))
                        seq += 1
                        other_d = dist_other_get(v)
                        if other_d is not None:
                            cand = nd + other_d
                            if cand < mu:
                                mu = cand
                                meet = v

        if meet is None:
            raise nx.NetworkXNoPath(f"No path between {start_node} and {end_node}.")

        path: List[Any] = []
        cur = meet
        while cur is not None:
            path.append(cur)
            cur = prev_f.get(cur)
        path.reverse()
        cur = next_b.get(meet)
        while cur is not None:
            path.append(cur)
            cur = next_b.get(cur)
        return path

    def _make_astar_heuristic(
        self,
        graph_ref: Any,
        target_node: Any,
        h_cache: Optional[Dict[Any, float]] = None,
    ) -> Callable[[Any, Any], float]:
        """
        Tạo hàm heuristic A* admissible h(u, v) theo khoảng cách Haversine.
        Mọi trọng số W_e >= L_e và L_e >= h_scale * haversine nên nghiệm hoàn toàn tối ưu như Dijkstra.
        """
        if getattr(self, "_edge_strtree_graph_id", -1) != id(self.graph):
            self._rebuild_edge_spatial_index()
        eff_scale = min(float(getattr(self, "_admissible_h_scale", 0.0)), float(self.ASTAR_HEURISTIC_SCALE))
        if eff_scale <= 0.0 or target_node not in graph_ref:
            return lambda _u, _v: 0.0
        t_data = graph_ref.nodes[target_node]
        if "y" not in t_data or "x" not in t_data:
            return lambda _u, _v: 0.0

        ty, tx = float(t_data["y"]), float(t_data["x"])
        lat_scale = 111000.0
        lon_scale = 111000.0 * math.cos(math.radians(ty))
        base_coords_yx = getattr(self, "_node_coords_yx", {})
        extra_yx = {
            ex_id: (float(ex_nd["y"]), float(ex_nd["x"]))
            for ex_id, ex_nd in getattr(graph_ref, "_extra_nodes", {}).items()
            if "y" in ex_nd and "x" in ex_nd
        }
        cache = h_cache if h_cache is not None else {}

        def _heuristic(u: Any, _v: Any) -> float:
            val = cache.get(u)
            if val is None:
                yx = base_coords_yx.get(u) or extra_yx.get(u)
                val = (
                    eff_scale * math.hypot((yx[0] - ty) * lat_scale, (yx[1] - tx) * lon_scale)
                    if yx is not None
                    else 0.0
                )
                cache[u] = val
            return val

        return _heuristic

    def _build_snap_overlay(
        self,
        base_graph: nx.Graph,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        origin_cands: List[Dict[str, Any]],
        dest_cands: List[Dict[str, Any]],
        edge_filter_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
    ) -> Optional[_QueryOverlayGraph]:
        """
        Tạo lớp phủ đồ thị tạm thời không làm thay đổi self.graph, tiêm nút ảo VIRTUAL_ORIGIN,
        VIRTUAL_DEST và các nút tách cạnh v_snap cho Top-K cạnh ứng viên gần điểm đi/đến.
        """
        if not origin_cands or not dest_cands:
            return None
        if edge_filter_fn is not None:
            if not any(edge_filter_fn(c["edge_data"]) for c in origin_cands) or not any(
                edge_filter_fn(c["edge_data"]) for c in dest_cands
            ):
                return None

        is_dir = base_graph.is_directed()
        is_multi = base_graph.is_multigraph()
        base_adj = base_graph._adj

        extra_nodes: Dict[Any, Dict[str, Any]] = {
            self.VIRTUAL_ORIGIN: {
                "y": float(origin_coords[0]),
                "x": float(origin_coords[1]),
                "name": "Điểm xuất phát",
            },
            self.VIRTUAL_DEST: {
                "y": float(dest_coords[0]),
                "x": float(dest_coords[1]),
                "name": "Điểm đến",
            },
        }
        extra_adj: Dict[Any, Dict[Any, Any]] = {
            self.VIRTUAL_ORIGIN: {},
            self.VIRTUAL_DEST: {},
        }

        def _add_overlay_edge(a: Any, b: Any, attrs: Dict[str, Any]) -> None:
            if is_multi:
                extra_adj.setdefault(a, {}).setdefault(b, {})[0] = attrs
                if not is_dir:
                    extra_adj.setdefault(b, {}).setdefault(a, {})[0] = attrs
            else:
                extra_adj.setdefault(a, {})[b] = attrs
                if not is_dir:
                    extra_adj.setdefault(b, {})[a] = attrs

        def _make_connector_attrs(
            snap_dist_m: float,
            node_coord: Tuple[float, float],
            endpoint_coord: Tuple[float, float],
            parent_edge_data: Dict[str, Any],
            has_non_bridge_near: bool,
        ) -> Dict[str, Any]:
            name_low = str(parent_edge_data.get("name", "")).lower()
            is_ow_bridge = bool(parent_edge_data.get("oneway")) and name_low.startswith("cầu ")
            is_alley = name_low.startswith(("hẻm", "hem ")) or str(
                parent_edge_data.get("road_type", "")
            ).lower() == "living_street"
            bridge_pen = 60.0 if (is_ow_bridge and has_non_bridge_near and snap_dist_m > 10.0) else 0.0
            alley_pen = 15.0 if is_alley else 0.0
            hav_m = SpatialService.haversine_distance_m(node_coord, endpoint_coord)
            access_cost = round(max(snap_dist_m * 6.0, hav_m) + bridge_pen + alley_pen, 4)
            return {
                "length_m": 0.0,
                "effective_length_m": access_cost,
                "_is_virtual_connector": True,
                "risk_score": 0.0,
                "sink_depth_m": 0.0,
                "water_depth_m": 0.0,
            }

        has_non_bridge_orig = any(
            not (bool(c["edge_data"].get("oneway")) and str(c["edge_data"].get("name", "")).lower().startswith("cầu "))
            and c["snap_dist_m"] <= 30.0
            for c in origin_cands
        )
        has_non_bridge_dest = any(
            not (bool(c["edge_data"].get("oneway")) and str(c["edge_data"].get("name", "")).lower().startswith("cầu "))
            and c["snap_dist_m"] <= 30.0
            for c in dest_cands
        )

        # Lưu thông tin điểm cắt nội bộ trên từng cạnh để xử lý trường hợp origin & dest cùng 1 cạnh
        orig_splits: List[Tuple[Dict[str, Any], Any, Tuple[float, float], Dict[str, Any], Dict[str, Any]]] = []
        dest_splits: List[Tuple[Dict[str, Any], Any, Tuple[float, float], Dict[str, Any], Dict[str, Any]]] = []
        linked_orig_endpoints: Dict[Any, float] = {}
        linked_dest_endpoints: Dict[Any, float] = {}

        for idx, cand in enumerate(origin_cands):
            u, v, key, ratio = cand["u"], cand["v"], cand["key"], cand["ratio"]
            ed = cand["edge_data"]
            if edge_filter_fn is not None and not edge_filter_fn(ed):
                continue
            if ratio <= 1e-4 or ratio >= 1.0 - 1e-4:
                snap_node = u if ratio <= 1e-4 else v
                if snap_node not in base_adj:
                    continue
                nd = base_graph.nodes[snap_node]
                conn_attrs = _make_connector_attrs(
                    cand["snap_dist_m"],
                    (float(nd["y"]), float(nd["x"])),
                    origin_coords,
                    ed,
                    has_non_bridge_orig,
                )
                prev_cost = linked_orig_endpoints.get(snap_node, float("inf"))
                if conn_attrs["effective_length_m"] < prev_cost:
                    linked_orig_endpoints[snap_node] = conn_attrs["effective_length_m"]
                    _add_overlay_edge(self.VIRTUAL_ORIGIN, snap_node, conn_attrs)
                continue

            if v not in base_adj and (is_dir or u not in base_adj):
                continue

            split_cached = cand.get("_split_tuple")
            if split_cached is None:
                split_cached = self.split_edge_at_point(
                    u=u,
                    v=v,
                    coords=origin_coords,
                    key=key,
                    line=cand["line"],
                    d_proj=cand["d_proj"],
                    ratio=ratio,
                )
                cand["_split_tuple"] = split_cached
            seg1, seg2, snap_xy, _ = split_cached
            seg2_ok = v in base_adj and (edge_filter_fn is None or edge_filter_fn(seg2))
            seg1_ok = (not is_dir) and (u in base_adj) and (edge_filter_fn is None or edge_filter_fn(seg1))
            if not seg2_ok and not seg1_ok:
                continue

            v_snap_o = f"__V_SNAP_O_{idx}__"
            extra_nodes[v_snap_o] = {"y": snap_xy[0], "x": snap_xy[1], "is_virtual_snap": True}
            extra_adj[v_snap_o] = {}
            conn_attrs = _make_connector_attrs(
                cand["snap_dist_m"], snap_xy, origin_coords, ed, has_non_bridge_orig
            )
            _add_overlay_edge(self.VIRTUAL_ORIGIN, v_snap_o, conn_attrs)
            if seg2_ok:
                _add_overlay_edge(v_snap_o, v, seg2)
            if seg1_ok:
                _add_overlay_edge(v_snap_o, u, seg1)
            orig_splits.append((cand, v_snap_o, snap_xy, seg1, seg2))

        for idx, cand in enumerate(dest_cands):
            u, v, key, ratio = cand["u"], cand["v"], cand["key"], cand["ratio"]
            ed = cand["edge_data"]
            if edge_filter_fn is not None and not edge_filter_fn(ed):
                continue
            if ratio <= 1e-4 or ratio >= 1.0 - 1e-4:
                snap_node = u if ratio <= 1e-4 else v
                if snap_node not in base_adj:
                    continue
                nd = base_graph.nodes[snap_node]
                conn_attrs = _make_connector_attrs(
                    cand["snap_dist_m"],
                    (float(nd["y"]), float(nd["x"])),
                    dest_coords,
                    ed,
                    has_non_bridge_dest,
                )
                prev_cost = linked_dest_endpoints.get(snap_node, float("inf"))
                if conn_attrs["effective_length_m"] < prev_cost:
                    linked_dest_endpoints[snap_node] = conn_attrs["effective_length_m"]
                    _add_overlay_edge(snap_node, self.VIRTUAL_DEST, conn_attrs)
                continue

            if u not in base_adj and (is_dir or v not in base_adj):
                continue

            split_cached = cand.get("_split_tuple")
            if split_cached is None:
                split_cached = self.split_edge_at_point(
                    u=u,
                    v=v,
                    coords=dest_coords,
                    key=key,
                    line=cand["line"],
                    d_proj=cand["d_proj"],
                    ratio=ratio,
                )
                cand["_split_tuple"] = split_cached
            seg1, seg2, snap_xy, _ = split_cached
            seg1_ok = u in base_adj and (edge_filter_fn is None or edge_filter_fn(seg1))
            seg2_ok = (not is_dir) and (v in base_adj) and (edge_filter_fn is None or edge_filter_fn(seg2))
            if not seg1_ok and not seg2_ok:
                continue

            v_snap_d = f"__V_SNAP_D_{idx}__"
            extra_nodes[v_snap_d] = {"y": snap_xy[0], "x": snap_xy[1], "is_virtual_snap": True}
            extra_adj[v_snap_d] = {}
            conn_attrs = _make_connector_attrs(
                cand["snap_dist_m"], snap_xy, dest_coords, ed, has_non_bridge_dest
            )
            _add_overlay_edge(v_snap_d, self.VIRTUAL_DEST, conn_attrs)
            if seg1_ok:
                _add_overlay_edge(u, v_snap_d, seg1)
            if seg2_ok:
                _add_overlay_edge(v, v_snap_d, seg2)
            dest_splits.append((cand, v_snap_d, snap_xy, seg1, seg2))

        # Nối trực tiếp nếu điểm đi & điểm đến nằm trên cùng một cạnh nội bộ hợp lệ chiều đi
        for oc, v_snap_o, o_xy, _, _ in orig_splits:
            for dc, v_snap_d, d_xy, _, _ in dest_splits:
                if oc["u"] == dc["u"] and oc["v"] == dc["v"] and oc["key"] == dc["key"]:
                    o_rat, d_rat = oc["ratio"], dc["ratio"]
                    if not is_dir or o_rat <= d_rat + 1e-9:
                        lo_d = min(oc["d_proj"], dc["d_proj"])
                        hi_d = max(oc["d_proj"], dc["d_proj"])
                        line_geom = oc["line"]
                        mid_geom = (
                            substring(line_geom, lo_d, hi_d)
                            if (hi_d - lo_d) > 1e-12
                            else LineString([(o_xy[1], o_xy[0]), (d_xy[1], d_xy[0])])
                        )
                        if not isinstance(mid_geom, LineString) or len(mid_geom.coords) < 2:
                            mid_geom = LineString([(o_xy[1], o_xy[0]), (d_xy[1], d_xy[0])])
                        span_ratio = abs(d_rat - o_rat) if o_rat != d_rat else 0.0
                        ed = oc["edge_data"]
                        base_sub_id = str(ed.get("sub_edge_id") or f"{oc['u']}_{oc['v']}_{oc['key'] or 0}")
                        mid_attrs = dict(ed)
                        mid_attrs["length_m"] = max(1.0, round(oc["length_m"] * span_ratio, 4))
                        if "effective_length_m" in ed:
                            mid_attrs["effective_length_m"] = max(
                                1.0, round(float(ed["effective_length_m"]) * span_ratio, 4)
                            )
                        mid_attrs["sub_edge_id"] = f"{base_sub_id}__split_mid"
                        mid_attrs["parent_sub_edge_id"] = base_sub_id
                        mid_attrs["geometry"] = mid_geom.wkt
                        mid_attrs["is_virtual_split"] = True
                        if edge_filter_fn is None or edge_filter_fn(mid_attrs):
                            _add_overlay_edge(v_snap_o, v_snap_d, mid_attrs)

        if not extra_adj[self.VIRTUAL_ORIGIN]:
            return None
        has_dest_incoming = bool(linked_dest_endpoints) or bool(dest_splits)
        if not has_dest_incoming:
            return None

        return _QueryOverlayGraph(base_graph=base_graph, extra_nodes=extra_nodes, extra_adj=extra_adj)

    # // Pattern B1: Detour tolerance — Ngưỡng khống chế độ đi vòng <= 50% & Vòng lặp Recalibration 27 cặp (beta, gamma)
    def calibrate_beta_and_gamma(
        self,
        start_node: str,
        end_node: str,
        search_graph: nx.Graph,
        shortest_node_ids: List[str],
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        initial_beta: float = DEFAULT_BETA_PENALTY,
        max_detour_ratio: float = MAX_DETOUR_OVERHEAD_RATIO,
    ) -> Tuple[List[str], float, float, str]:
        """
        [Nhiệm vụ Thứ Tư - Tuần 2 | Pattern B1: Detour tolerance]
        Tinh chỉnh tham số phạt beta (từ 4.5 về 0.5) và hệ số mưa gamma_rain (từ 1.0 về 0.3)
        qua tối đa 27 cặp ứng viên Recalibration (7x4 - 1 = 27) để lộ trình an toàn P_safe
        giảm thiểu rủi ro ngập nhưng không bị vòng quá ngưỡng 50% so với P_short
        (tức L(P_safe) <= (1 + max_detour_ratio) * L(P_short)).

        Chuẩn hóa 3 trạng thái đầu ra (Slide 33):
          1. OPTIMAL_WITHIN_BOUND:         Detour <= 50% ngay ở bộ tham số gốc (beta=4.5, gamma=1.0).
          2. CALIBRATED_WITHIN_BOUND:      Tìm được nghiệm Pareto mới có Detour <= 50% sau khi quét 27 cặp (beta, gamma).
          3. SAFETY_PRIORITIZED_OVER_BOUND: Mọi đường tránh ngập đều > 50% -> Ưu tiên giữ tuyến an toàn nhất (Safety First).

        Trả về: (best_node_ids, applied_beta, applied_gamma_rain, calibration_status)
        """
        shortest_len_m, shortest_risk = self._evaluate_path_length_and_risk(
            shortest_node_ids, graph_ref=search_graph
        )
        base_gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if tide_level and tide_level > 1.35:
            base_gamma = max(base_gamma, 0.5)

        # Tiền tính toán hệ số tĩnh của từng cạnh (L_e, R_e, static_factor) một lần duy nhất
        # để toàn bộ 27 lần quét (beta, gamma) của A* 2-pass chạy trong < 5ms.
        is_multi = search_graph.is_multigraph()
        safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
        raw_gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
        water_mult = 0.25 * raw_gamma
        edge_fast_factors: Dict[Tuple[Any, Any], Tuple[float, float, float]] = {}
        sink_mult_cache: Dict[Any, float] = {}

        def _compute_static_mult_for_depth(est_depth_m: float) -> float:
            return self._compute_static_flood_mult(est_depth_m, safe_clearance_m, base_gamma)

        def _extract_edge_static_tuple(attr: dict) -> Tuple[float, float, float]:
            length_val = float(attr.get("effective_length_m", attr.get("length_m", attr.get("length", 100.0))))
            if attr.get("_is_virtual_connector"):
                return (length_val, 0.0, 0.0)
            risk_val = float(attr.get("risk_score", 0.0))
            if risk_val <= 0.0 or (
                base_gamma <= 0.0 and (tide_level is None or tide_level <= 1.35) and "water_depth_m" not in attr
            ):
                return (length_val, 0.0, 0.0)
            wd_override = attr.get("water_depth_m")
            if wd_override is not None:
                static_mult = _compute_static_mult_for_depth(max(0.0, float(wd_override)))
            else:
                s_val = attr.get("sink_depth_m", 0.0)
                static_mult = sink_mult_cache.get(s_val)
                if static_mult is None:
                    est_depth_m = max(0.0, float(s_val) * water_mult + tidal_surge)
                    static_mult = _compute_static_mult_for_depth(est_depth_m)
                    sink_mult_cache[s_val] = static_mult
            return (length_val, risk_val, static_mult)

        def make_weight_fn(beta_val: float, g_scale: float):
            b_float = float(beta_val)
            g_float = max(0.0, float(g_scale))

            def weight_fn(u, v, d):
                key_uv = (u, v)
                cached = edge_fast_factors.get(key_uv)
                if cached is None:
                    if is_multi and d and isinstance(next(iter(d.values())), dict):
                        # Chọn cạnh song song có chi phí cơ sở nhỏ nhất
                        best_tuple = min(
                            (_extract_edge_static_tuple(attr) for attr in d.values()),
                            key=lambda t: t[0] * (1.0 + t[2] * min(4.0, b_float * t[1])),
                        )
                        edge_fast_factors[key_uv] = best_tuple
                        cached = best_tuple
                    else:
                        cached = _extract_edge_static_tuple(d)
                        edge_fast_factors[key_uv] = cached
                l_e, r_e, static_mult = cached
                if r_e <= 0.0 or g_float <= 0.0 or static_mult <= 0.0:
                    return l_e
                return l_e * (1.0 + g_float * static_mult * min(4.0, b_float * r_e))

            return weight_fn

        use_bidir_astar = (
            bool(getattr(self, "_is_geographic_admissible", False))
            and not is_multi
            and (search_graph is self.graph or search_graph is getattr(self, "_last_pruned_view", None))
        )
        unwrapped_fast = None if use_bidir_astar else self._unwrap_fast_directed_search(search_graph)
        enforce_passable = search_graph is not self.graph
        is_pruned_search = enforce_passable and (
            unwrapped_fast is None or unwrapped_fast[6] is not None
        )
        passable_cache: Dict[Tuple[Any, Any], bool] = {}
        shared_h_cache: Dict[Any, float] = {}
        pass2_heuristic = (
            None
            if (use_bidir_astar or unwrapped_fast is not None)
            else self._make_astar_heuristic(search_graph, end_node, h_cache=shared_h_cache)
        )

        def _run_pass2(b_val: float, g_sc: float) -> List[str]:
            if use_bidir_astar:
                return self._bidirectional_astar_flood(
                    start_node=start_node,
                    end_node=end_node,
                    edge_fast_factors=edge_fast_factors,
                    extract_static_fn=_extract_edge_static_tuple,
                    beta_val=b_val,
                    g_scale=g_sc,
                    enforce_passable=enforce_passable,
                    passable_cache=passable_cache,
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                )
            if unwrapped_fast is not None:
                return self._fast_bidirectional_astar(
                    search_graph=search_graph,
                    start_node=start_node,
                    end_node=end_node,
                    shortest_only=(g_sc <= 0.0),
                    beta_val=b_val,
                    g_scale=g_sc,
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                    unwrapped=unwrapped_fast,
                )
            return nx.astar_path(
                search_graph,
                source=start_node,
                target=end_node,
                heuristic=pass2_heuristic,
                weight=make_weight_fn(b_val, g_sc),
            )

        # Bước 1 (Pass 2 Initial): Tìm đường với bộ tham số chuẩn (initial_beta=4.5, gamma_scale=1.0)
        initial_path = _run_pass2(initial_beta, 1.0)
        init_len_m, init_risk = self._evaluate_path_length_and_risk(
            initial_path, graph_ref=search_graph
        )

        if shortest_len_m <= 0.0:
            return (initial_path, round(initial_beta, 2), round(base_gamma, 2), "OPTIMAL_WITHIN_BOUND")

        init_detour_ratio = (init_len_m - shortest_len_m) / shortest_len_m
        if init_detour_ratio <= max_detour_ratio + 1e-6:
            return (initial_path, round(initial_beta, 2), round(base_gamma, 2), "OPTIMAL_WITHIN_BOUND")

        # Kiểm tra cận dưới bất khả thi (chính xác 100%): trên đồ thị đã tỉa, nếu ngay cả tuyến
        # ngắn nhất thuần độ dài (g_scale=0) cũng vượt ngưỡng max_detour_ratio thì không một cặp
        # (beta, gamma) nào trong 27 lần thử có thể đạt detour <= max_detour_ratio.
        if is_pruned_search and not use_bidir_astar:
            min_len_path = _run_pass2(0.0, 0.0)
            min_len_m, _ = self._evaluate_path_length_and_risk(min_len_path, graph_ref=search_graph)
            if (min_len_m - shortest_len_m) / shortest_len_m > max_detour_ratio + 1e-6:
                return (
                    initial_path,
                    round(initial_beta, 2),
                    round(base_gamma, 2),
                    "SAFETY_PRIORITIZED_OVER_BOUND",
                )

        # Bước 2 (Recalibrate - Tối đa 27 lần chạy, có dừng sớm khi đã đạt nghiệm khô ráo tối ưu):
        # Nếu Detour > 50%, tự động quét lưới giảm dần (beta từ 4.5 -> 0.5, gamma_scale từ 1.0 -> 0.3)
        # để tìm tuyến trung gian có rủi ro thấp nhất thỏa mãn Detour <= max_detour_ratio (50%).
        best_bounded_path: Optional[List[str]] = None
        best_bounded_risk: float = float("inf")
        best_bounded_beta: float = initial_beta
        best_bounded_gamma: float = base_gamma
        trials_run = 0
        early_stop_risk_target = max(init_risk, 0.08) + 1e-6
        stop_search = False

        for g_scale in self.GAMMA_SCALE_CANDIDATES:
            for beta_cand in self.BETA_CALIBRATION_CANDIDATES:
                if abs(beta_cand - initial_beta) < 1e-9 and abs(g_scale - 1.0) < 1e-9:
                    continue
                if trials_run >= self.MAX_RECALIBRATION_TRIALS:
                    stop_search = True
                    break
                trials_run += 1
                cand_path = _run_pass2(beta_cand, g_scale)
                cand_len_m, cand_risk = self._evaluate_path_length_and_risk(
                    cand_path, graph_ref=search_graph
                )
                detour_ratio = (cand_len_m - shortest_len_m) / shortest_len_m

                if detour_ratio <= max_detour_ratio + 1e-6 and cand_risk < shortest_risk - 1e-6:
                    if cand_risk < best_bounded_risk:
                        best_bounded_risk = cand_risk
                        best_bounded_path = cand_path
                        best_bounded_beta = beta_cand
                        best_bounded_gamma = base_gamma * g_scale
                    if best_bounded_risk <= early_stop_risk_target:
                        stop_search = True
                        break
            if stop_search:
                break

        if best_bounded_path is not None:
            return (
                best_bounded_path,
                round(best_bounded_beta, 2),
                round(best_bounded_gamma, 2),
                "CALIBRATED_WITHIN_BOUND",
            )

        # Bước 3 (Safety First): Nếu đã quét hết 27 cặp tham số mà vẫn > 50%
        # (do đường ngắn hơn đã bị tỉa vì ngập quá gầm xe), ưu tiên giữ tuyến an toàn nhất.
        return (
            initial_path,
            round(initial_beta, 2),
            round(base_gamma, 2),
            "SAFETY_PRIORITIZED_OVER_BOUND",
        )

    def compute_routes(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        rain_level: RainLevel = RainLevel.MEDIUM,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        enable_pruning: bool = True,
        beta: float = DEFAULT_BETA_PENALTY,
        max_detour_ratio: float = MAX_DETOUR_OVERHEAD_RATIO,
    ) -> ComputationResult:
        """
        [Nhiệm vụ Thứ Ba & Thứ Tư - Tuần 2 | Snap-to-Edge + Corridor Clipping + A*]
        Tìm đồng thời 2 tuyến P_short và P_safe bằng A* kết hợp:
        - Snap-to-Edge qua STRtree + Tách cạnh ảo động (không nối đường chim bay qua nhà dân),
        - Cắt hành lang đồ thị nx.subgraph_view cho đồ thị chi tiết SQLite (fallback ra toàn đồ thị),
        - Edge Pruning theo gầm xe và Recalibration 27 cặp (beta, gamma_rain).
        """
        t_start = time.perf_counter()

        for coord_label, coord in (("origin_coords", origin_coords), ("dest_coords", dest_coords)):
            if (
                not isinstance(coord, (tuple, list))
                or len(coord) != 2
                or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
                    for v in coord
                )
            ):
                raise ValueError(f"Tọa độ {coord_label} không hợp lệ (chứa NaN/Inf).")

        if self.graph.number_of_nodes() == 0:
            raise nx.NetworkXNoPath("Đồ thị không có nút hợp lệ để định tuyến.")

        origin_cands = self._find_snap_candidate_edges(origin_coords)
        dest_cands = self._find_snap_candidate_edges(dest_coords)

        # Điều hướng từ đồ thị hành lang thưa sang đồ thị chi tiết SQLite khi điểm cách xa cạnh hành lang > 60m
        if self._is_corridor_graph and os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
            o_gap = float(origin_cands[0]["snap_dist_m"]) if origin_cands else float("inf")
            d_gap = float(dest_cands[0]["snap_dist_m"]) if dest_cands else float("inf")
            if o_gap > 60.0 or d_gap > 60.0:
                detail_pf = self._get_sqlite_detail_pathfinder()
                if detail_pf is not None:
                    try:
                        return detail_pf.compute_routes(
                            origin_coords=origin_coords,
                            dest_coords=dest_coords,
                            rain_level=rain_level,
                            vehicle_type=vehicle_type,
                            tide_level=tide_level,
                            enable_pruning=enable_pruning,
                            beta=beta,
                            max_detour_ratio=max_detour_ratio,
                        )
                    except Exception:
                        pass

        is_multi_graph = self.graph.is_multigraph()

        def shortest_weight(_u: Any, _v: Any, d: Dict[Any, Any]) -> float:
            if is_multi_graph and d and isinstance(next(iter(d.values())), dict):
                return min(
                    float(attr.get("effective_length_m", attr.get("length_m", attr.get("length", 100.0))))
                    for attr in d.values()
                )
            return float(d.get("effective_length_m", d.get("length_m", d.get("length", 100.0))))

        use_snap_edge = bool(origin_cands and dest_cands)

        use_corridor_clipping = (not self._is_corridor_graph) and self.graph.number_of_nodes() > 500
        primary_base: nx.Graph = (
            self._build_corridor_subgraph_view(self.graph, origin_coords, dest_coords)
            if use_corridor_clipping
            else self.graph
        )
        corridor_active = use_corridor_clipping

        # Fallback cặp nút giao lộ khi nằm ngoài bán kính Snap-to-Edge 80m
        fallback_start_node = ""
        fallback_end_node = ""
        if not use_snap_edge:
            fallback_start_node = self.find_nearest_node(origin_coords)
            fallback_end_node = self.find_nearest_node(dest_coords)
            if not fallback_start_node or not fallback_end_node:
                raise nx.NetworkXNoPath("Không tìm thấy nút giao thông hợp lệ cho điểm đi hoặc điểm đến.")
            if fallback_start_node == fallback_end_node and SpatialService.haversine_distance_m(origin_coords, dest_coords) > 5.0:
                alt_end = self.find_nearest_node(dest_coords, exclude_node=fallback_start_node)
                alt_start = self.find_nearest_node(origin_coords, exclude_node=fallback_end_node)
                if alt_end and alt_start and alt_end != fallback_start_node and alt_start != fallback_end_node:
                    s_data = self.graph.nodes.get(fallback_start_node, {})
                    ae_data = self.graph.nodes.get(alt_end, {})
                    as_data = self.graph.nodes.get(alt_start, {})
                    cost_keep_start = SpatialService.haversine_distance_m(
                        origin_coords, (float(s_data.get("y", 0.0)), float(s_data.get("x", 0.0)))
                    ) + SpatialService.haversine_distance_m(
                        dest_coords, (float(ae_data.get("y", 0.0)), float(ae_data.get("x", 0.0)))
                    )
                    cost_keep_end = SpatialService.haversine_distance_m(
                        origin_coords, (float(as_data.get("y", 0.0)), float(as_data.get("x", 0.0)))
                    ) + SpatialService.haversine_distance_m(
                        dest_coords, (float(s_data.get("y", 0.0)), float(s_data.get("x", 0.0)))
                    )
                    if cost_keep_end < cost_keep_start and nx.has_path(
                        self.graph, alt_start, fallback_end_node
                    ):
                        fallback_start_node = alt_start
                    else:
                        fallback_end_node = alt_end
                elif alt_end:
                    fallback_end_node = alt_end

        def _prepare_pass1(base_g: nx.Graph) -> Tuple[Any, Any, Any, List[Any]]:
            if use_snap_edge:
                overlay_g = self._build_snap_overlay(
                    base_graph=base_g,
                    origin_coords=origin_coords,
                    dest_coords=dest_coords,
                    origin_cands=origin_cands,
                    dest_cands=dest_cands,
                )
                if overlay_g is not None:
                    fast_spec = self._unwrap_fast_directed_search(overlay_g)
                    if fast_spec is not None:
                        path_raw = self._fast_bidirectional_astar(
                            search_graph=overlay_g,
                            start_node=self.VIRTUAL_ORIGIN,
                            end_node=self.VIRTUAL_DEST,
                            shortest_only=True,
                            unwrapped=fast_spec,
                        )
                    else:
                        h_fn = self._make_astar_heuristic(overlay_g, self.VIRTUAL_DEST)
                        path_raw = nx.astar_path(
                            overlay_g,
                            source=self.VIRTUAL_ORIGIN,
                            target=self.VIRTUAL_DEST,
                            heuristic=h_fn,
                            weight=shortest_weight,
                        )
                    return overlay_g, self.VIRTUAL_ORIGIN, self.VIRTUAL_DEST, path_raw
            if not fallback_start_node or not fallback_end_node:
                fb_s = fallback_start_node or self.find_nearest_node(origin_coords)
                fb_e = fallback_end_node or self.find_nearest_node(dest_coords)
                if not fb_s or not fb_e:
                    raise nx.NetworkXNoPath("Không tìm thấy nút giao thông hợp lệ cho điểm đi hoặc điểm đến.")
            else:
                fb_s, fb_e = fallback_start_node, fallback_end_node
            if fb_s == fb_e:
                if fb_s not in base_g:
                    raise nx.NodeNotFound(f"Source {fb_s} is not in G")
                return base_g, fb_s, fb_e, [fb_s]
            fast_spec = self._unwrap_fast_directed_search(base_g)
            if fast_spec is not None:
                path_raw = self._fast_bidirectional_astar(
                    search_graph=base_g,
                    start_node=fb_s,
                    end_node=fb_e,
                    shortest_only=True,
                    unwrapped=fast_spec,
                )
            else:
                h_fn = self._make_astar_heuristic(base_g, fb_e)
                path_raw = nx.astar_path(
                    base_g,
                    source=fb_s,
                    target=fb_e,
                    heuristic=h_fn,
                    weight=shortest_weight,
                )
            return base_g, fb_s, fb_e, path_raw

        try:
            short_overlay, p1_start, p1_end, shortest_raw_ids = _prepare_pass1(primary_base)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            if primary_base is self.graph:
                raise
            primary_base = self.graph
            corridor_active = False
            short_overlay, p1_start, p1_end, shortest_raw_ids = _prepare_pass1(self.graph)

        virtual_sentinels = {self.VIRTUAL_ORIGIN, self.VIRTUAL_DEST}
        shortest_node_ids = [n for n in shortest_raw_ids if n not in virtual_sentinels]

        pruning_status = "DISABLED"
        flood_overlay: Any = short_overlay

        def _prepare_pass2_graph(base_g: nx.Graph, pruned: bool) -> Any:
            target_g = (
                self.get_pruned_graph_view(
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                    base_graph=base_g,
                )
                if pruned
                else base_g
            )
            if use_snap_edge:
                flt_fn = (
                    (lambda ed: self.is_edge_passable_for_vehicle(ed, rain_level, vehicle_type, tide_level))
                    if pruned
                    else None
                )
                ov = self._build_snap_overlay(
                    base_graph=target_g,
                    origin_coords=origin_coords,
                    dest_coords=dest_coords,
                    origin_cands=origin_cands,
                    dest_cands=dest_cands,
                    edge_filter_fn=flt_fn,
                )
                if ov is None:
                    raise nx.NetworkXNoPath("Snap-to-Edge overlay has no passable route.")
                return ov
            if pruned and p1_start != p1_end:
                if (
                    p1_start not in target_g
                    or p1_end not in target_g
                    or not any(True for _ in target_g.neighbors(p1_start))
                    or (target_g.is_directed() and not any(True for _ in target_g.predecessors(p1_end)))
                ):
                    raise nx.NetworkXNoPath("Fallback endpoints have no passable incident edges.")
            return target_g

        def _run_pass2_calibration(search_g: Any) -> Tuple[List[Any], float, float, str]:
            if use_snap_edge and len(shortest_node_ids) >= 2:
                p_snap_o = shortest_node_ids[0]
                p_snap_d = shortest_node_ids[-1]
                # Chỉ khóa vào p_snap_o / p_snap_d khi cạnh đầu/cuối của Pass 1 có rủi ro thấp (<= 0.25)
                # hoặc chỉ có duy nhất 1 ứng viên snap; nếu cạnh đầu/cuối ngập rủi ro cao (> 0.25),
                # mở khóa từ VIRTUAL_ORIGIN -> VIRTUAL_DEST để Pass 2 tự do chuyển sang đường khô song song.
                first_edge_risk = float(
                    self._get_single_edge_dict(shortest_node_ids[0], shortest_node_ids[1], graph_ref=short_overlay).get("risk_score", 0.0)
                )
                last_edge_risk = float(
                    self._get_single_edge_dict(shortest_node_ids[-2], shortest_node_ids[-1], graph_ref=short_overlay).get("risk_score", 0.0)
                )
                lock_endpoints = (
                    (first_edge_risk <= 0.25 and last_edge_risk <= 0.25)
                    or (len(origin_cands) <= 1 and len(dest_cands) <= 1)
                )
                if lock_endpoints and p_snap_o in search_g and p_snap_d in search_g:
                    try:
                        return self.calibrate_beta_and_gamma(
                            start_node=p_snap_o,
                            end_node=p_snap_d,
                            search_graph=search_g,
                            shortest_node_ids=shortest_node_ids,
                            rain_level=rain_level,
                            vehicle_type=vehicle_type,
                            tide_level=tide_level,
                            initial_beta=beta,
                            max_detour_ratio=max_detour_ratio,
                        )
                    except (nx.NetworkXNoPath, nx.NodeNotFound):
                        extra_a = getattr(search_g, "_extra_adj", None)
                        if isinstance(extra_a, dict):
                            orig_out = extra_a.get(self.VIRTUAL_ORIGIN, {})
                            dest_in_cnt = sum(
                                1 for u_k, nbrs in extra_a.items() if u_k != self.VIRTUAL_ORIGIN and self.VIRTUAL_DEST in nbrs
                            )
                            if len(orig_out) <= 1 and dest_in_cnt <= 1:
                                raise
            if p1_start == p1_end:
                return ([p1_start], round(beta, 2), round(self.RAIN_GAMMA_MAP.get(rain_level, 1.0), 2), "OPTIMAL_WITHIN_BOUND")
            return self.calibrate_beta_and_gamma(
                start_node=p1_start,
                end_node=p1_end,
                search_graph=search_g,
                shortest_node_ids=shortest_raw_ids,
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
                initial_beta=beta,
                max_detour_ratio=max_detour_ratio,
            )

        endpoints_globally_isolated = False

        def _try_passable_snap_overlay(base_g: nx.Graph) -> Tuple[Any, List[Any], float, float, str]:
            nonlocal endpoints_globally_isolated

            def _passable_fn(ed: Dict[str, Any]) -> bool:
                return self.is_edge_passable_for_vehicle(ed, rain_level, vehicle_type, tide_level)

            p_orig = self._find_snap_candidate_edges(origin_coords, edge_filter_fn=_passable_fn)
            p_dest = self._find_snap_candidate_edges(dest_coords, edge_filter_fn=_passable_fn)
            if not p_orig or not p_dest:
                endpoints_globally_isolated = True
                raise nx.NetworkXNoPath("No passable snap candidates within radius.")
            prev_o_keys = {
                (c["u"], c["v"], c["key"])
                for c in origin_cands
                if _passable_fn(c["edge_data"])
            }
            prev_d_keys = {
                (c["u"], c["v"], c["key"])
                for c in dest_cands
                if _passable_fn(c["edge_data"])
            }
            new_o_keys = {(c["u"], c["v"], c["key"]) for c in p_orig}
            new_d_keys = {(c["u"], c["v"], c["key"]) for c in p_dest}
            if new_o_keys.issubset(prev_o_keys) and new_d_keys.issubset(prev_d_keys):
                raise nx.NetworkXNoPath("Passable snap candidates already tested in initial pruned overlay.")
            target_pruned = self.get_pruned_graph_view(
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
                base_graph=base_g,
            )
            ov_p = self._build_snap_overlay(
                base_graph=target_pruned,
                origin_coords=origin_coords,
                dest_coords=dest_coords,
                origin_cands=p_orig,
                dest_cands=p_dest,
                edge_filter_fn=_passable_fn,
            )
            if ov_p is None:
                raise nx.NetworkXNoPath("No passable snap overlay route.")
            ids, b_val, g_val, cal_st = self.calibrate_beta_and_gamma(
                start_node=self.VIRTUAL_ORIGIN,
                end_node=self.VIRTUAL_DEST,
                search_graph=ov_p,
                shortest_node_ids=shortest_raw_ids,
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
                initial_beta=beta,
                max_detour_ratio=max_detour_ratio,
            )
            return ov_p, ids, b_val, g_val, cal_st

        def _solve_pruned_on_base(base_g: nx.Graph) -> Tuple[Any, List[Any], float, float, str]:
            nonlocal endpoints_globally_isolated
            try:
                ov = _prepare_pass2_graph(base_g, pruned=True)
                ids, b_val, g_val, cal_st = _run_pass2_calibration(ov)
                return ov, ids, b_val, g_val, cal_st
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                if use_snap_edge:
                    return _try_passable_snap_overlay(base_g)
                # Kiểm tra O(1) theo bậc nút trên toàn đồ thị gốc khi không dùng Snap-to-Edge
                if p1_start != p1_end and not is_multi_graph and self.graph.is_directed():
                    has_out = any(
                        self.is_edge_passable_for_vehicle(ed, rain_level, vehicle_type, tide_level)
                        for ed in self.graph._adj.get(p1_start, {}).values()
                    )
                    has_in = any(
                        self.is_edge_passable_for_vehicle(ed, rain_level, vehicle_type, tide_level)
                        for ed in self.graph._pred.get(p1_end, {}).values()
                    )
                    if not has_out or not has_in:
                        endpoints_globally_isolated = True
                raise

        if enable_pruning:
            try:
                flood_overlay, flood_raw_ids, applied_beta, applied_gamma, calibration_status = (
                    _solve_pruned_on_base(primary_base)
                )
                pruning_status = "STRICT_PRUNED"
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                if primary_base is not self.graph and not endpoints_globally_isolated:
                    try:
                        # Hành lang hẹp cắt nhầm nhánh tránh ngập -> fallback ra toàn đồ thị đã tỉa trước
                        flood_overlay, flood_raw_ids, applied_beta, applied_gamma, calibration_status = (
                            _solve_pruned_on_base(self.graph)
                        )
                        pruning_status = "STRICT_PRUNED"
                        corridor_active = False
                    except (nx.NetworkXNoPath, nx.NodeNotFound):
                        flood_overlay = short_overlay
                        flood_raw_ids, applied_beta, applied_gamma, calibration_status = _run_pass2_calibration(
                            short_overlay
                        )
                        pruning_status = "RELAXED_FALLBACK"
                else:
                    flood_overlay = short_overlay
                    flood_raw_ids, applied_beta, applied_gamma, calibration_status = _run_pass2_calibration(
                        short_overlay
                    )
                    pruning_status = "RELAXED_FALLBACK"
        else:
            flood_overlay = short_overlay
            flood_raw_ids, applied_beta, applied_gamma, calibration_status = _run_pass2_calibration(
                short_overlay
            )

        flood_node_ids = [n for n in flood_raw_ids if n not in virtual_sentinels]

        short_turn_waypoints: List[Dict[str, Any]] = []
        shortest_profile = self._build_path_profile(
            "shortest",
            shortest_node_ids,
            origin_coords=origin_coords,
            dest_coords=dest_coords,
            turn_waypoints_out=short_turn_waypoints,
            graph_ref=short_overlay,
            rain_level=rain_level,
            tide_level=tide_level,
        )
        if flood_node_ids == shortest_node_ids:
            flood_profile = shortest_profile.model_copy(deep=True, update={"path_type": "flood_aware"})
            safe_turn_waypoints = list(short_turn_waypoints)
        else:
            safe_turn_waypoints: List[Dict[str, Any]] = []
            flood_profile = self._build_path_profile(
                "flood_aware",
                flood_node_ids,
                origin_coords=origin_coords,
                dest_coords=dest_coords,
                turn_waypoints_out=safe_turn_waypoints,
                graph_ref=flood_overlay,
                rain_level=rain_level,
                tide_level=tide_level,
            )
            if 0.0 < flood_profile.total_length_m < shortest_profile.total_length_m:
                shortest_node_ids = list(flood_node_ids)
                shortest_profile = flood_profile.model_copy(deep=True, update={"path_type": "shortest"})
                short_turn_waypoints = list(safe_turn_waypoints)

        # Verify the same edges used to build the displayed route (including virtual split edges).
        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        selected_edges = []
        for u, v in zip(flood_node_ids, flood_node_ids[1:]):
            edge = self._get_single_edge_dict(u, v, graph_ref=flood_overlay)
            selected_edges.append({
                "u": u,
                "v": v,
                "key": edge.get("sub_edge_id"),
                "water_depth_m": estimate_water_depth(edge, gamma, tide_level),
            })
        if not selected_edges and len(flood_node_ids) == 1:
            only_n = flood_node_ids[0]
            ref_edge: Dict[str, Any] = origin_cands[0]["edge_data"] if origin_cands else {}
            selected_edges.append({
                "u": only_n,
                "v": only_n,
                "key": ref_edge.get("sub_edge_id", f"{only_n}__same_node"),
                "water_depth_m": estimate_water_depth(ref_edge, gamma, tide_level) if ref_edge else 0.0,
            })
        route_verification = verify_selected_edges(
            selected_edges,
            vehicle_type.safe_clearance_m,
            relaxed_fallback=pruning_status == "RELAXED_FALLBACK",
        )
        if not route_verification["is_valid"]:
            flood_profile.turn_by_turn_steps = []

        routing_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 3)

        distance_overhead = flood_profile.total_length_m - shortest_profile.total_length_m
        overhead_percent = (
            (distance_overhead / shortest_profile.total_length_m) * 100.0
            if shortest_profile.total_length_m > 0
            else 0.0
        )

        risk_diff = shortest_profile.average_risk_score - flood_profile.average_risk_score
        risk_reduction_pct = (
            (risk_diff / shortest_profile.average_risk_score) * 100.0
            if shortest_profile.average_risk_score > 0
            else 0.0
        )

        return ComputationResult(
            route_status=route_verification["route_status"],
            shortest_path=shortest_profile,
            flood_aware_path=flood_profile,
            distance_overhead_m=round(distance_overhead, 1),
            distance_overhead_percent=round(overhead_percent, 1),
            risk_reduction_percent=round(max(0.0, risk_reduction_pct), 1),
            data_provenance_summary={
                "route_verification": route_verification,
                "network_source": "OpenStreetMap Road Graph (Q7, Q8, Nhà Bè) - 100% LineString Geometry",
                "flood_model": "3D Elevation & Vehicle Clearance Penalty Model",
                "rain_level_applied": rain_level.value,
                "tide_level_applied": round(float(tide_level), 3) if tide_level is not None else None,
                "vehicle_type_applied": f"{vehicle_type.value} ({int(vehicle_type.safe_clearance_m * 100)}cm)",
                "pruning_status": pruning_status,
                "applied_beta": str(applied_beta),
                "applied_gamma_rain": str(applied_gamma),
                "calibration_status": calibration_status,
                "snap_mode": "strtree_virtual_split" if use_snap_edge else "nearest_node_fallback",
                "corridor_clipping": str(corridor_active),
                "routing_latency_ms": f"{routing_latency_ms:.3f}",
                "meets_50ms_sla": str(routing_latency_ms < self.TARGET_ROUTING_SLA_MS),
                "route_turn_waypoints": {
                    "shortest": short_turn_waypoints,
                    "flood_aware": safe_turn_waypoints,
                },
            },
        )

    def benchmark_dual_dijkstra_latency(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        rain_level: RainLevel = RainLevel.HEAVY,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        iterations: int = 10,
    ) -> Dict[str, Any]:
        """
        [Nhiệm vụ Thứ Ba - Tuần 2] Đo thời gian thực thi (Benchmark Latency) của thuật toán
        Dijkstra tìm đồng thời 2 tuyến P_short và P_safe qua nhiều lần chạy lặp.
        Mục tiêu SLA: thời gian trung bình < 50ms.
        """
        import gc

        runs = max(1, int(iterations))
        latencies_ms: List[float] = []
        last_result: Optional[ComputationResult] = None

        gc_was_enabled = gc.isenabled()
        gc.collect()
        if gc_was_enabled:
            gc.disable()
        try:
            for _ in range(runs):
                t0 = time.perf_counter()
                last_result = self.compute_routes(
                    origin_coords=origin_coords,
                    dest_coords=dest_coords,
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(elapsed_ms)
        finally:
            if gc_was_enabled:
                gc.enable()

        avg_ms = sum(latencies_ms) / len(latencies_ms)
        max_ms = max(latencies_ms)
        min_ms = min(latencies_ms)

        return {
            "iterations": runs,
            "avg_latency_ms": round(avg_ms, 3),
            "min_latency_ms": round(min_ms, 3),
            "max_latency_ms": round(max_ms, 3),
            "target_sla_ms": self.TARGET_ROUTING_SLA_MS,
            "meets_sla": avg_ms < self.TARGET_ROUTING_SLA_MS,
            "shortest_path_length_m": last_result.shortest_path.total_length_m if last_result else 0.0,
            "safe_path_length_m": last_result.flood_aware_path.total_length_m if last_result else 0.0,
        }

    @staticmethod
    @lru_cache(maxsize=2048)
    def _clean_road_display_name(raw_name: str) -> Tuple[str, str]:
        """
        Chuẩn hóa tên đường để gộp các đoạn cắt liên tiếp cùng tên và trích xuất ghi chú địa hình.
        Trả về: (canonical_road_name, terrain_note)
        """
        if not raw_name:
            return ("Đường nội bộ", "")

        terrain_note = ""
        norm = strip_vietnamese_accents(raw_name)
        if "cao rao" in norm and "d1" in norm:
            terrain_note = "Đường cao ráo"
        elif "ron ngap" in norm or "trung" in norm:
            terrain_note = "Qua đoạn trũng ngập"
        elif "cao rao" in norm or "tranh ngap" in norm:
            terrain_note = "Đường cao ráo"

        # Loại bỏ phần chú thích trong ngoặc (...) hoặc sau dấu gạch ngang trạng thái
        clean = re.sub(r"\s*\([^)]*\)\s*", "", raw_name).strip()
        clean = re.sub(r"\s*-\s*Trục tránh ngập.*$", "", clean, flags=re.IGNORECASE).strip()
        clean = clean.replace("Đường D1 - KDC Him Lam", "Đường D1 – KDC Him Lam")
        return (clean or raw_name, terrain_note)

    def _build_turn_by_turn_instructions(
        self,
        node_ids: List[Any],
        grouped_legs: List[Dict[str, Any]],
        graph_ref: Optional[Any] = None,
    ) -> List[str]:
        """
        Sinh danh sách chỉ dẫn lộ trình từng bước (Turn-by-Turn GPS Navigation) giống Google Maps:
        1. ⬆️ Chặng 1: Từ Chân Cầu Kênh Tẻ, đi thẳng theo Đường Nguyễn Hữu Thọ (450m).
        2. ↱ Chặng 2: Rẽ vào Đường D1 – KDC Him Lam, đi tiếp (650m – Đường cao ráo).
        3. ↰ Chặng 3: Rẽ trái vào Đường Lê Văn Lương, đi thẳng (1600m).
        4. 🏁 Chặng 4: Rẽ vào Đại lộ Nguyễn Văn Linh (400m) → Đến ĐH RMIT.
        """
        if not grouped_legs:
            return []

        g_ref = graph_ref if graph_ref is not None else self.graph
        raw_start_node = node_ids[0] if node_ids else ""
        raw_end_node = node_ids[-1] if node_ids else ""
        start_id = str(raw_start_node)
        end_id = str(raw_end_node)
        raw_start_name = (g_ref.nodes.get(raw_start_node) or {}).get("name")
        raw_end_name = (g_ref.nodes.get(raw_end_node) or {}).get("name")
        start_label = self.SHORT_NODE_LABELS.get(
            start_id,
            str(raw_start_name) if raw_start_name else "điểm xuất phát",
        )
        end_label = self.SHORT_NODE_LABELS.get(
            end_id,
            str(raw_end_name) if raw_end_name else "điểm đến",
        )

        steps: List[str] = []
        total_legs = len(grouped_legs)

        for idx, leg in enumerate(grouped_legs):
            step_num = idx + 1
            road_name = leg["road_name"]
            dist_m = int(round(leg["length_m"]))
            note = leg.get("terrain_note", "")
            road_norm = strip_vietnamese_accents(road_name)

            if total_legs == 1:
                dist_str = f"{dist_m}m – {note}" if note else f"{dist_m}m"
                steps.append(
                    f"1. 🏁 Chặng 1: Từ {start_label}, đi thẳng theo {road_name} ({dist_str}) → Đến {end_label}."
                )
                continue

            if idx == 0:
                steps.append(
                    f"{step_num}. ⬆️ Chặng {step_num}: Từ {start_label}, đi thẳng theo {road_name} ({dist_m}m)."
                )
            elif idx == total_legs - 1:
                steps.append(
                    f"{step_num}. 🏁 Chặng {step_num}: Rẽ vào {road_name} ({dist_m}m) → Đến {end_label}."
                )
            else:
                if "le van luong" in road_norm:
                    icon = "↰"
                    verb = f"Rẽ trái vào {road_name}, đi thẳng ({dist_m}m)."
                elif note:
                    icon = "↱"
                    verb = f"Rẽ vào {road_name}, đi tiếp ({dist_m}m – {note})."
                else:
                    icon = "↱"
                    verb = f"Rẽ vào {road_name}, đi tiếp ({dist_m}m)."
                steps.append(f"{step_num}. {icon} Chặng {step_num}: {verb}")

        return steps

    def _build_path_profile(
        self,
        path_type: str,
        node_ids: List[Any],
        origin_coords: Optional[Tuple[float, float]] = None,
        dest_coords: Optional[Tuple[float, float]] = None,
        turn_waypoints_out: Optional[List[Dict[str, Any]]] = None,
        graph_ref: Optional[Any] = None,
        rain_level: Optional[RainLevel] = None,
        tide_level: Optional[float] = None,
    ) -> PathSegmentProfile:
        """
        Xây dựng hồ sơ tọa độ bám sát mặt đường (100% LineString geometry từ p_snap đầu tới p_snap cuối),
        tuyệt đối không nối thẳng chim bay từ origin_coords/dest_coords xuyên qua công trình.
        """
        _ = (origin_coords, dest_coords)
        g_ref = graph_ref if graph_ref is not None else self.graph
        coords: List[Tuple[float, float]] = []
        total_len = 0.0
        total_risk = 0.0
        max_sink = 0.0
        elevation_points: List[ElevationPoint] = []
        edge_water_depths_m: List[float] = []
        cum_dist = 0.0
        grouped_legs: List[Dict[str, Any]] = []

        for i, node_id in enumerate(node_ids):
            data = g_ref.nodes[node_id]
            curr_coord = (round(float(data["y"]), 6), round(float(data["x"]), 6))

            if i == 0:
                if not coords or coords[-1] != curr_coord:
                    coords.append(curr_coord)
                continue

            prev_node = node_ids[i - 1]
            prev_data = g_ref.nodes[prev_node]
            prev_coord = (round(float(prev_data["y"]), 6), round(float(prev_data["x"]), 6))
            edge_data = self._get_single_edge_dict(prev_node, node_id, graph_ref=g_ref)

            # 1. Trích xuất toàn bộ điểm uốn (waypoints) dọc theo WKT LineString của đoạn đường / đoạn tách ảo
            oriented_pts = edge_data.get("_oriented_coords")
            if oriented_pts is None:
                line_geom = EdgeSplitter._orient_linestring(
                    edge_data.get("geometry"), prev_coord, curr_coord
                )
                oriented_pts = (
                    tuple((round(float(lat_v), 6), round(float(lon_v), 6)) for lon_v, lat_v in line_geom.coords)
                    if line_geom is not None
                    else (prev_coord, curr_coord)
                )
            for pt in oriented_pts:
                if not coords or coords[-1] != pt:
                    coords.append(pt)

            # 2. Cộng dồn chiều dài, rủi ro và mặt cắt độ cao 3D
            edge_len = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
            edge_risk = float(edge_data.get("risk_score", 0.0))
            edge_sink = float(edge_data.get("sink_depth_m", 0.0))

            if not self._is_corridor_graph and edge_data.get("elevation_m") is not None:
                raw_elev = float(edge_data["elevation_m"])
                # Dùng cao độ DEM thật nếu khác giá trị mặc định tĩnh 2.5m
                edge_elev = raw_elev if abs(raw_elev - 2.5) > 1e-3 else (2.5 - edge_sink)
            else:
                edge_elev = 2.5 - edge_sink

            seg_start_dist = cum_dist
            total_len += edge_len
            total_risk += edge_risk * edge_len
            max_sink = max(max_sink, edge_sink)
            cum_dist += edge_len

            elevation_points.append(
                ElevationPoint(
                    cumulative_distance_m=round(cum_dist, 1),
                    elevation_m=round(edge_elev, 2),
                    sink_depth_m=round(edge_sink, 2),
                )
            )
            if rain_level is not None or tide_level is not None:
                eff_rain = rain_level if rain_level is not None else RainLevel.MEDIUM
                edge_depth_m = self.estimate_edge_water_depth_m(edge_data, eff_rain, tide_level)
                edge_water_depths_m.append(round(float(edge_depth_m), 4))

            # 3. Gom các phân đoạn liên tiếp có cùng tên đường để tạo Turn-by-Turn GPS Navigation & mốc rẽ
            raw_road_name = str(edge_data.get("name", "Đường nội bộ"))
            clean_name, terrain_note = self._clean_road_display_name(raw_road_name)
            if grouped_legs and grouped_legs[-1]["road_name"] == clean_name:
                grouped_legs[-1]["length_m"] += edge_len
                if terrain_note and not grouped_legs[-1]["terrain_note"]:
                    grouped_legs[-1]["terrain_note"] = terrain_note
            else:
                grouped_legs.append(
                    {
                        "road_name": clean_name,
                        "length_m": edge_len,
                        "terrain_note": terrain_note,
                        "start_dist_m": round(seg_start_dist, 1),
                        "start_coord": prev_coord,
                        "elevation_m": round(edge_elev, 2),
                        "sink_depth_m": round(edge_sink, 2),
                    }
                )

        if turn_waypoints_out is not None:
            for idx, leg in enumerate(grouped_legs):
                turn_waypoints_out.append(
                    {
                        "step_index": idx + 1,
                        "road_name": leg["road_name"],
                        "distance_m": leg["start_dist_m"],
                        "leg_length_m": round(leg["length_m"], 1),
                        "elevation_m": leg["elevation_m"],
                        "sink_depth_m": leg["sink_depth_m"],
                        "lat": leg["start_coord"][0],
                        "lon": leg["start_coord"][1],
                    }
                )

        avg_risk = total_risk / total_len if total_len > 0 else 0.0
        turn_by_turn_steps = self._build_turn_by_turn_instructions(
            node_ids, grouped_legs, graph_ref=g_ref
        )
        if not coords:
            fallback_pt = origin_coords or dest_coords or (10.7324, 106.6993)
            coords = [fallback_pt, fallback_pt]
        elif len(coords) == 1:
            coords.append(coords[0])
        if not elevation_points:
            elevation_points.append(
                ElevationPoint(
                    cumulative_distance_m=1.0,
                    elevation_m=2.4,
                    sink_depth_m=round(max_sink, 2),
                )
            )
        if not turn_by_turn_steps:
            turn_by_turn_steps = ["1. 🏁 Điểm xuất phát trùng với điểm đến (1m) → Đã đến nơi."]

        raw_node_strs = [str(nid) for nid in node_ids] if node_ids else []
        stable_node_ints = [zlib.crc32(nid.encode("utf-8")) % 10000000 for nid in raw_node_strs] or [0]

        return PathSegmentProfile(
            path_type=path_type,
            node_ids=stable_node_ints,
            raw_node_ids=raw_node_strs,
            coordinates=coords,
            total_length_m=max(1.0, round(total_len, 0)),
            average_risk_score=round(avg_risk, 2),
            max_sink_depth_m=round(max_sink, 2),
            edge_water_depths_m=edge_water_depths_m,
            elevation_profile=elevation_points,
            turn_by_turn_steps=turn_by_turn_steps,
        )

    def compute_comprehensive_edge_hydrology(
        self,
        edge_data: Dict[str, Any],
        rain_level: RainLevel = RainLevel.MEDIUM,
        tide_level: Optional[float] = None,
        w_rain: float = DEFAULT_W_RAIN,
        w_tide: float = DEFAULT_W_TIDE,
        road_camber_delta_h_m: float = DEFAULT_ROAD_CAMBER_DELTA_H_M,
    ) -> Dict[str, float]:
        """
        [Nhiệm vụ Tuần 3] Đánh giá toàn diện rủi ro thủy văn của một cạnh đồ thị dựa trên
        tách biệt thành phần nước mưa (w_rain), thủy triều (w_tide) và độ dốc ngang mặt đường (Delta_h = 0.10m).

        Input:
            - edge_data (Dict[str, Any]): Từ điển thuộc tính của đoạn đường (sink_depth_m, risk_score, water_depth_m).
            - rain_level (RainLevel): Cấp độ mưa hiện tại.
            - tide_level (Optional[float]): Mực nước triều trạm Phú An (m).
            - w_rain (float): Trọng số thành phần nước mưa (mặc định 0.60).
            - w_tide (float): Trọng số thành phần thủy triều (mặc định 0.40).
            - road_camber_delta_h_m (float): Độ dốc ngang mặt đường chuẩn (mặc định 0.10m).
        Output:
            - Dict[str, float]: Hồ sơ chỉ số thủy văn toàn diện của đoạn đường.
        """
        sink_depth = float(edge_data.get("sink_depth_m", 0.0))
        topo_risk = float(edge_data.get("risk_score", 0.05))
        measured_depth = (
            float(edge_data["water_depth_m"])
            if ("water_depth_m" in edge_data and edge_data["water_depth_m"] is not None)
            else None
        )
        return compute_comprehensive_flood_risk(
            sink_depth_m=sink_depth,
            topographic_risk_score=topo_risk,
            rain_level=rain_level,
            tide_level=tide_level,
            w_rain=w_rain,
            w_tide=w_tide,
            road_camber_delta_h_m=road_camber_delta_h_m,
            measured_water_depth_m=measured_depth,
        )

    def route(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        rain_level: RainLevel = RainLevel.MEDIUM,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        config: Optional[RoutingEngineConfig] = None,
    ) -> ComputationResult:
        """
        [Nhiệm vụ Thứ Sáu - Tuần 2] Phương thức API nội bộ chuẩn hóa nhận đối tượng
        RoutingEngineConfig và trả về ComputationResult (tuyến ngắn nhất & tuyến tránh ngập).

        Input:
            - origin_coords (Tuple[float, float]): Tọa độ GPS điểm đi (lat, lon).
            - dest_coords (Tuple[float, float]): Tọa độ GPS điểm đến (lat, lon).
            - rain_level (RainLevel): Cấp độ mưa (NONE, LIGHT, MEDIUM, HEAVY).
            - vehicle_type (VehicleType): Loại phương tiện (SCOOTER, MOTORBIKE, CAR).
            - tide_level (Optional[float]): Mực nước triều trạm Phú An (m).
            - config (Optional[RoutingEngineConfig]): Cấu hình tham số định tuyến.
        Output:
            - ComputationResult: Kết quả lộ trình P_short, P_safe và thống kê đánh đổi rủi ro.
        """
        cfg = config or RoutingEngineConfig()
        return self.compute_routes(
            origin_coords=origin_coords,
            dest_coords=dest_coords,
            rain_level=rain_level,
            vehicle_type=vehicle_type,
            tide_level=tide_level,
            enable_pruning=cfg.enable_pruning,
            beta=cfg.beta,
            max_detour_ratio=cfg.max_detour_ratio,
        )


def find_optimal_flood_aware_routes(
    origin_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    rain_level: RainLevel = RainLevel.MEDIUM,
    vehicle_type: VehicleType = VehicleType.SCOOTER,
    tide_level: Optional[float] = None,
    config: Optional[RoutingEngineConfig] = None,
    pathfinder: Optional[FloodAwarePathfinder] = None,
) -> ComputationResult:
    """
    [Nhiệm vụ Thứ Sáu - Tuần 2] Hàm API nội bộ cấp cao (Clean Internal Routing API)
    dành cho các module Orchestrator / UI / Benchmark gọi trực tiếp bằng 1 lời gọi hàm duy nhất.

    Input:
        - origin_coords (Tuple[float, float]): Tọa độ GPS điểm xuất phát (lat, lon).
        - dest_coords (Tuple[float, float]): Tọa độ GPS điểm đích (lat, lon).
        - rain_level (RainLevel): Cường độ mưa.
        - vehicle_type (VehicleType): Loại phương tiện giao thông.
        - tide_level (Optional[float]): Mực nước triều trạm Phú An (m).
        - config (Optional[RoutingEngineConfig]): Đối tượng cấu hình tham số (beta, max_detour_ratio, w_rain, w_tide).
        - pathfinder (Optional[FloodAwarePathfinder]): Thực thể FloodAwarePathfinder tái sử dụng (nếu có).
    Output:
        - ComputationResult: Đối tượng Pydantic chứa 2 lộ trình P_short, P_safe và dữ liệu kiểm toán.
    """
    engine = pathfinder if pathfinder is not None else FloodAwarePathfinder()
    return engine.route(
        origin_coords=origin_coords,
        dest_coords=dest_coords,
        rain_level=rain_level,
        vehicle_type=vehicle_type,
        tide_level=tide_level,
        config=config,
    )


__all__ = [
    "DEFAULT_W_RAIN",
    "DEFAULT_W_TIDE",
    "DEFAULT_ROAD_CAMBER_DELTA_H_M",
    "RoutingEngineConfig",
    "compute_flood_penalty_weight",
    "compute_comprehensive_flood_risk",
    "find_optimal_flood_aware_routes",
    "FloodAwarePathfinder",
]
