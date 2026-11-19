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

import os
import re
import time
from dataclasses import dataclass
from typing import Dict, Any, List, Optional, Tuple
import networkx as nx
from shapely import wkt
from shapely.affinity import scale
from shapely.geometry import LineString, Point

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
    _is_corridor_graph: bool = False
    _SQLITE_DETAIL_PATHFINDER_CACHE: Dict[str, "FloodAwarePathfinder"] = {}

    def __init__(
        self,
        graph_path: str = "data/processed/road_graph_q7.graphml",
        enable_edge_splitting: bool = True,
        graph: Optional[nx.Graph] = None,
        optimize_ram: bool = True,
    ):
        self._is_corridor_graph = False
        if graph is not None:
            self.graph = graph.copy()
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
                    SELECT r.sub_edge_id, r.u, r.v, r.length, r.elevation, r.sink_depth, r.risk_score, r.geom, m.name
                    FROM routing_edges r
                    JOIN road_master m ON r.parent_road_id = m.road_id
                    WHERE r.geom IS NOT NULL
                    """
                )
                for sub_id, u_id, v_id, length_val, elev_val, sink_val, risk_val, geom_wkt, road_name in cur.fetchall():
                    u_s, v_s = str(u_id), str(v_id)
                    if u_s not in g or v_s not in g:
                        continue
                    l_m = max(1.0, float(length_val or 50.0))
                    r_sc = max(0.02, float(risk_val or 0.05))
                    s_m = max(0.0, float(sink_val or 0.05))
                    el_m = float(elev_val or 2.0)
                    r_name = str(road_name or "Đường nội bộ")
                    g.add_edge(
                        u_s,
                        v_s,
                        sub_edge_id=str(sub_id),
                        length_m=l_m,
                        elevation_m=el_m,
                        sink_depth_m=s_m,
                        risk_score=r_sc,
                        name=r_name,
                        geometry=str(geom_wkt),
                    )
                    if not g.has_edge(v_s, u_s):
                        g.add_edge(
                            v_s,
                            u_s,
                            sub_edge_id=f"{sub_id}_rev",
                            length_m=l_m,
                            elevation_m=el_m,
                            sink_depth_m=s_m,
                            risk_score=r_sc,
                            name=r_name,
                            geometry=str(geom_wkt),
                        )
            if g.number_of_edges() == 0:
                return None
            detail_pf = cls(graph=g, enable_edge_splitting=False, optimize_ram=False)
            detail_pf._is_corridor_graph = False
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

    def _rebuild_intersection_index(self) -> None:
        """Tạo chỉ mục tọa độ các nút giao chính trong RAM để tăng tốc find_nearest_node."""
        idx: List[Tuple[str, float, float]] = []
        for node_id, data in self.graph.nodes(data=True):
            if data.get("is_interpolated"):
                continue
            if "y" not in data or "x" not in data:
                continue
            idx.append((str(node_id), float(data["y"]), float(data["x"])))
        self._intersection_nodes_index = idx
        self._indexed_graph_id = id(self.graph)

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

    def _get_single_edge_dict(self, u: str, v: str) -> Dict[str, Any]:
        """Trả về dict thuộc tính của cạnh (u, v) hỗ trợ cả DiGraph và MultiDiGraph."""
        raw_ed = self.graph.get_edge_data(u, v) or {}
        if (
            raw_ed
            and "length_m" not in raw_ed
            and "geometry" not in raw_ed
            and isinstance(next(iter(raw_ed.values()), None), dict)
        ):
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
        Tìm nút giao thông chính (Intersection Node) trên đồ thị gần nhất với tọa độ GPS cho trước.
        Sử dụng chỉ mục RAM _intersection_nodes_index và bỏ qua các nút con nội suy (is_interpolated=True)
        để đảm bảo liên thông 2 chiều tại điểm xuất phát/đích với độ trễ O(V_main).
        """
        min_dist = float("inf")
        nearest_node = None

        if getattr(self, "_indexed_graph_id", None) != id(self.graph) or not hasattr(self, "_intersection_nodes_index"):
            self._rebuild_intersection_index()

        if self._intersection_nodes_index:
            for str_id, lat_val, lon_val in self._intersection_nodes_index:
                if exclude_node and str_id == exclude_node:
                    continue
                dist = SpatialService.haversine_distance_m(coords, (lat_val, lon_val))
                if dist < min_dist:
                    min_dist = dist
                    nearest_node = str_id
            if nearest_node is not None:
                return nearest_node

        for node_id, data in self.graph.nodes(data=True):
            if data.get("is_interpolated"):
                continue
            if "y" not in data or "x" not in data:
                continue
            str_id = str(node_id)
            if exclude_node and str_id == exclude_node:
                continue
            node_coords = (float(data["y"]), float(data["x"]))
            dist = SpatialService.haversine_distance_m(coords, node_coords)
            if dist < min_dist:
                min_dist = dist
                nearest_node = str_id

        return str(nearest_node)

    def apply_community_feedback_at_point(
        self,
        road_name: str,
        latitude: float,
        longitude: float,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        max_distance_m: float = 60.0,
    ) -> int:
        """Update only the closest named graph segment to a confirmed report point."""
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
        lon_scale = 111_320.0 * 0.982
        point = Point(longitude * lon_scale, latitude * 111_320.0)
        closest: tuple[float, Optional[str]] = (float("inf"), None)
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
        if closest[0] > max_distance_m or closest[1] is None:
            return 0
        return self.apply_community_feedback_to_graph(
            location_or_road_name=closest[1], reported_status=reported_status,
            water_depth_cm=water_depth_cm, strict_edge_id=True,
        )

    # // Pattern B2: Noisy reports — Hàm làm mượt EWMA alpha = 0.35 lọc nhiễu báo cáo cộng đồng
    def apply_community_feedback_to_graph(
        self,
        location_or_road_name: str,
        reported_status: str,
        water_depth_cm: Optional[float] = None,
        alpha_ewma: float = 0.35,
        strict_edge_id: bool = False,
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
            if (sub_id_norm and target_norm == sub_id_norm) or (
                not strict_edge_id and target_norm in edge_name_norm
            ):
                old_risk = float(data.get("risk_score", 0.10))
                old_depth_m = float(data.get("water_depth_m", float(data.get("sink_depth_m", 0.10)) * 0.25))
                data["risk_score"] = round((1.0 - alpha) * old_risk + alpha * reported_risk, 3)
                data["water_depth_m"] = round((1.0 - alpha) * old_depth_m + alpha * reported_depth_m, 3)
                updated_count += 1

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
        if gamma <= 0.0 and (tide_level is None or tide_level < 1.40) and "water_depth_m" not in edge_data:
            return 0.0

        if "water_depth_m" in edge_data and edge_data["water_depth_m"] is not None:
            return max(0.0, float(edge_data["water_depth_m"]))

        sink_depth = float(edge_data.get("sink_depth_m", 0.0))
        tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
        return round(max(0.0, (sink_depth * 0.25 * gamma) + tidal_surge), 3)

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
        water_depth_m = self.estimate_edge_water_depth_m(edge_data, rain_level, tide_level)
        return water_depth_m <= vehicle_type.safe_clearance_m

    def get_pruned_graph_view(
        self,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
    ) -> nx.Graph:
        """
        [Nhiệm vụ Thứ Hai - Tuần 2] Tạo đồ thị con (Read-only Subgraph View, O(1) bộ nhớ)
        đã tỉa bỏ toàn bộ các đoạn đường có mực nước vượt ngưỡng phương tiện.
        Sử dụng bộ nhớ đệm passable_cache theo truy vấn để khi vòng lặp Recalibration
        chạy 27 lần liên tiếp, mỗi cạnh chỉ cần kiểm tra ngưỡng ngập đúng 1 lần duy nhất.
        """
        is_multi = self.graph.is_multigraph()
        passable_cache: Dict[Any, bool] = {}

        if is_multi:
            def filter_multi_edge(u, v, key):
                cache_key = (u, v, key)
                res = passable_cache.get(cache_key)
                if res is None:
                    edge_data = self.graph[u][v][key]
                    res = self.is_edge_passable_for_vehicle(
                        edge_data=edge_data,
                        rain_level=rain_level,
                        vehicle_type=vehicle_type,
                        tide_level=tide_level,
                    )
                    passable_cache[cache_key] = res
                return res
            return nx.subgraph_view(self.graph, filter_edge=filter_multi_edge)
        else:
            def filter_single_edge(u, v):
                cache_key = (u, v)
                res = passable_cache.get(cache_key)
                if res is None:
                    edge_data = self.graph[u][v]
                    res = self.is_edge_passable_for_vehicle(
                        edge_data=edge_data,
                        rain_level=rain_level,
                        vehicle_type=vehicle_type,
                        tide_level=tide_level,
                    )
                    passable_cache[cache_key] = res
                return res
            return nx.subgraph_view(self.graph, filter_edge=filter_single_edge)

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
        length = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
        risk = float(edge_data.get("risk_score", 0.0))

        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if gamma <= 0.0 and (tide_level is None or tide_level < 1.40) and "water_depth_m" not in edge_data:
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

        base_gamma = max(gamma, 0.5) if (tide_level and tide_level >= 1.40) else gamma
        eff_gamma = max(0.0, base_gamma * float(gamma_scale) * clearance_scale)
        return compute_flood_penalty_weight(
            length_m=length,
            risk_score=risk,
            beta=beta,
            gamma_rain=eff_gamma,
            vehicle_factor=vehicle_factor,
        )

    def _evaluate_path_length_and_risk(self, node_ids: List[str]) -> Tuple[float, float]:
        """
        Tính nhanh tổng chiều dài vật lý (m) và điểm rủi ro ngập trung bình có trọng số
        của một lộ trình (node_ids) trong O(|P|) để phục vụ tinh chỉnh tham số beta & gamma_rain.
        """
        if len(node_ids) < 2:
            return (0.0, 0.0)
        total_len = 0.0
        weighted_risk = 0.0
        for i in range(1, len(node_ids)):
            edge_data = self._get_single_edge_dict(node_ids[i - 1], node_ids[i])
            seg_len = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
            seg_risk = float(edge_data.get("risk_score", 0.0))
            total_len += seg_len
            weighted_risk += seg_risk * seg_len
        avg_risk = weighted_risk / total_len if total_len > 0 else 0.0
        return (total_len, avg_risk)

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
        shortest_len_m, shortest_risk = self._evaluate_path_length_and_risk(shortest_node_ids)
        base_gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if tide_level and tide_level >= 1.40:
            base_gamma = max(base_gamma, 0.5)

        # Tiền tính toán hệ số tĩnh của từng cạnh (L_e, R_e, static_factor) một lần duy nhất
        # để toàn bộ 27 lần quét (beta, gamma) của Dijkstra 2-pass chạy trong < 5ms.
        is_multi = self.graph.is_multigraph()
        safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
        edge_fast_factors: Dict[Tuple[Any, Any], Tuple[float, float, float]] = {}

        def _extract_edge_static_tuple(attr: dict) -> Tuple[float, float, float]:
            length_val = float(attr.get("length_m", attr.get("length", 100.0)))
            risk_val = float(attr.get("risk_score", 0.0))
            if risk_val <= 0.0 or (
                base_gamma <= 0.0 and (tide_level is None or tide_level < 1.40) and "water_depth_m" not in attr
            ):
                return (length_val, 0.0, 0.0)
            est_depth_m = self.estimate_edge_water_depth_m(
                edge_data=attr,
                rain_level=rain_level,
                tide_level=tide_level,
            )
            depth_ratio = est_depth_m / safe_clearance_m
            if est_depth_m > safe_clearance_m:
                over_ratio = depth_ratio - 1.0
                v_factor = 1.0 + min(2.0, over_ratio * 0.5)
                c_scale = 1.0
            else:
                v_factor = 1.0
                if safe_clearance_m > 0.15:
                    c_scale = min(1.0, (0.15 / safe_clearance_m) * (0.4 + 0.6 * depth_ratio))
                else:
                    c_scale = 1.0
            static_mult = max(0.0, base_gamma * c_scale) * max(1.0, v_factor)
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

        # Bước 1 (Pass 2 Initial): Tìm đường với bộ tham số chuẩn (initial_beta=4.5, gamma_scale=1.0)
        initial_path = nx.shortest_path(
            search_graph,
            source=start_node,
            target=end_node,
            weight=make_weight_fn(initial_beta, 1.0),
        )
        init_len_m, init_risk = self._evaluate_path_length_and_risk(initial_path)

        if shortest_len_m <= 0.0:
            return (initial_path, round(initial_beta, 2), round(base_gamma, 2), "OPTIMAL_WITHIN_BOUND")

        init_detour_ratio = (init_len_m - shortest_len_m) / shortest_len_m
        if init_detour_ratio <= max_detour_ratio + 1e-6:
            return (initial_path, round(initial_beta, 2), round(base_gamma, 2), "OPTIMAL_WITHIN_BOUND")

        # Bước 2 (Recalibrate - Tối đa 27 lần chạy):
        # Nếu Detour > 50%, tự động quét lưới giảm dần (beta từ 4.5 -> 0.5, gamma_scale từ 1.0 -> 0.3)
        # để tìm tuyến trung gian có rủi ro thấp nhất thỏa mãn Detour <= max_detour_ratio (50%).
        best_bounded_path: Optional[List[str]] = None
        best_bounded_risk: float = float("inf")
        best_bounded_beta: float = initial_beta
        best_bounded_gamma: float = base_gamma
        trials_run = 0

        for g_scale in self.GAMMA_SCALE_CANDIDATES:
            for beta_cand in self.BETA_CALIBRATION_CANDIDATES:
                if abs(beta_cand - initial_beta) < 1e-9 and abs(g_scale - 1.0) < 1e-9:
                    continue
                if trials_run >= self.MAX_RECALIBRATION_TRIALS:
                    break
                trials_run += 1
                cand_path = nx.shortest_path(
                    search_graph,
                    source=start_node,
                    target=end_node,
                    weight=make_weight_fn(beta_cand, g_scale),
                )
                cand_len_m, cand_risk = self._evaluate_path_length_and_risk(cand_path)
                detour_ratio = (cand_len_m - shortest_len_m) / shortest_len_m

                if detour_ratio <= max_detour_ratio + 1e-6 and cand_risk < shortest_risk - 1e-6:
                    if cand_risk < best_bounded_risk:
                        best_bounded_risk = cand_risk
                        best_bounded_path = cand_path
                        best_bounded_beta = beta_cand
                        best_bounded_gamma = base_gamma * g_scale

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
        [Nhiệm vụ Thứ Ba & Thứ Tư - Tuần 2]
        Chạy thuật toán Dijkstra tìm đồng thời 2 tuyến (mục tiêu thời gian chạy < 50ms):
        - shortest_path (P_short): Ngắn nhất về khoảng cách trên đồ thị gốc.
        - flood_aware_path (P_safe): Áp dụng Tỉa cạnh (Edge Pruning) theo ngưỡng gầm xe + Trọng số phạt W_e
          kèm cơ chế Tinh chỉnh (beta, gamma_rain) để hạn chế đường vòng vượt quá 30% - 50%.
        """
        t_start = time.perf_counter()

        start_node = self.find_nearest_node(origin_coords)
        end_node = self.find_nearest_node(dest_coords)

        if self._is_corridor_graph and os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
            s_node_data = self.graph.nodes.get(start_node, {})
            e_node_data = self.graph.nodes.get(end_node, {})
            s_gap = SpatialService.haversine_distance_m(
                origin_coords, (float(s_node_data.get("y", 0.0)), float(s_node_data.get("x", 0.0)))
            )
            e_gap = SpatialService.haversine_distance_m(
                dest_coords, (float(e_node_data.get("y", 0.0)), float(e_node_data.get("x", 0.0)))
            )
            if s_gap > 60.0 or e_gap > 60.0:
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

        # Nếu 2 địa điểm gần nhau cùng rơi vào 1 nút trên đồ thị, chọn cặp nút (u, v) bám sát hướng di chuyển nhất
        if start_node == end_node:
            alt_end = self.find_nearest_node(dest_coords, exclude_node=start_node)
            alt_start = self.find_nearest_node(origin_coords, exclude_node=end_node)
            if alt_end and alt_start and alt_end != start_node and alt_start != end_node:
                s_data = self.graph.nodes.get(start_node, {})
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
                if cost_keep_end < cost_keep_start and nx.has_path(self.graph, alt_start, end_node):
                    start_node = alt_start
                else:
                    end_node = alt_end
            else:
                end_node = alt_end

        def shortest_weight(u, v, d):
            if self.graph.is_multigraph() and d and isinstance(next(iter(d.values())), dict):
                return min(float(attr.get("length_m", attr.get("length", 100.0))) for attr in d.values())
            return float(d.get("length_m", d.get("length", 100.0)))

        shortest_node_ids = nx.shortest_path(
            self.graph, source=start_node, target=end_node, weight=shortest_weight
        )

        pruning_status = "DISABLED"
        active_search_graph: nx.Graph = self.graph

        if enable_pruning:
            pruned_graph = self.get_pruned_graph_view(
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
            )
            try:
                # Kiểm tra tính liên thông trên đồ thị đã tỉa và tinh chỉnh (beta, gamma_rain)
                flood_node_ids, applied_beta, applied_gamma, calibration_status = self.calibrate_beta_and_gamma(
                    start_node=start_node,
                    end_node=end_node,
                    search_graph=pruned_graph,
                    shortest_node_ids=shortest_node_ids,
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                    initial_beta=beta,
                    max_detour_ratio=max_detour_ratio,
                )
                pruning_status = "STRICT_PRUNED"
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                # Cơ chế Nới lỏng an toàn (Safety Relaxation): khi mọi nhánh đều vượt ngưỡng gầm xe
                flood_node_ids, applied_beta, applied_gamma, calibration_status = self.calibrate_beta_and_gamma(
                    start_node=start_node,
                    end_node=end_node,
                    search_graph=self.graph,
                    shortest_node_ids=shortest_node_ids,
                    rain_level=rain_level,
                    vehicle_type=vehicle_type,
                    tide_level=tide_level,
                    initial_beta=beta,
                    max_detour_ratio=max_detour_ratio,
                )
                pruning_status = "RELAXED_FALLBACK"
        else:
            flood_node_ids, applied_beta, applied_gamma, calibration_status = self.calibrate_beta_and_gamma(
                start_node=start_node,
                end_node=end_node,
                search_graph=active_search_graph,
                shortest_node_ids=shortest_node_ids,
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
                initial_beta=beta,
                max_detour_ratio=max_detour_ratio,
            )

        shortest_profile = self._build_path_profile(
            "shortest", shortest_node_ids, origin_coords=origin_coords, dest_coords=dest_coords
        )
        if flood_node_ids == shortest_node_ids:
            flood_profile = shortest_profile.model_copy(deep=True, update={"path_type": "flood_aware"})
        else:
            flood_profile = self._build_path_profile(
                "flood_aware", flood_node_ids, origin_coords=origin_coords, dest_coords=dest_coords
            )

        # Verify the same edges used to build the displayed route. Missing depth
        # evidence stays unknown rather than becoming an implicit dry road.
        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        selected_edges = []
        for u, v in zip(flood_node_ids, flood_node_ids[1:]):
            edge = self._get_single_edge_dict(u, v)
            selected_edges.append({
                "u": u,
                "v": v,
                "key": edge.get("sub_edge_id"),
                "water_depth_m": estimate_water_depth(edge, gamma, tide_level),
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
                "vehicle_type_applied": f"{vehicle_type.value} ({int(vehicle_type.safe_clearance_m * 100)}cm)",
                "pruning_status": pruning_status,
                "applied_beta": str(applied_beta),
                "applied_gamma_rain": str(applied_gamma),
                "calibration_status": calibration_status,
                "routing_latency_ms": f"{routing_latency_ms:.3f}",
                "meets_50ms_sla": str(routing_latency_ms < self.TARGET_ROUTING_SLA_MS),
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
        runs = max(1, int(iterations))
        latencies_ms: List[float] = []
        last_result: Optional[ComputationResult] = None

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
        node_ids: List[str],
        grouped_legs: List[Dict[str, Any]],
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

        start_id = str(node_ids[0]) if node_ids else ""
        end_id = str(node_ids[-1]) if node_ids else ""
        start_label = self.SHORT_NODE_LABELS.get(
            start_id,
            str(self.graph.nodes.get(start_id, {}).get("name", start_id)),
        )
        end_label = self.SHORT_NODE_LABELS.get(
            end_id,
            str(self.graph.nodes.get(end_id, {}).get("name", end_id)),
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
        node_ids: List[str],
        origin_coords: Optional[Tuple[float, float]] = None,
        dest_coords: Optional[Tuple[float, float]] = None,
    ) -> PathSegmentProfile:
        """
        Xây dựng hồ sơ tọa độ bám sát mặt đường (100% LineString geometry),
        chiều dài, điểm rủi ro, mặt cắt dọc 3D và bảng Chỉ dẫn từng chặng (Turn-by-Turn GPS).
        """
        coords: List[Tuple[float, float]] = []
        total_len = 0.0
        total_risk = 0.0
        max_sink = 0.0
        elevation_points: List[ElevationPoint] = []
        cum_dist = 0.0
        grouped_legs: List[Dict[str, Any]] = []

        for i, node_id in enumerate(node_ids):
            data = self.graph.nodes[node_id]
            curr_coord = (round(float(data["y"]), 6), round(float(data["x"]), 6))

            if i == 0:
                if origin_coords is not None:
                    o_pt = (round(float(origin_coords[0]), 6), round(float(origin_coords[1]), 6))
                    if 1.0 < SpatialService.haversine_distance_m(o_pt, curr_coord) <= 150.0:
                        coords.append(o_pt)
                if not coords or coords[-1] != curr_coord:
                    coords.append(curr_coord)
                continue

            prev_node = node_ids[i - 1]
            prev_data = self.graph.nodes[prev_node]
            prev_coord = (round(float(prev_data["y"]), 6), round(float(prev_data["x"]), 6))
            edge_data = self._get_single_edge_dict(prev_node, node_id)

            # 1. Trích xuất toàn bộ điểm uốn (waypoints) dọc theo WKT LineString của đoạn đường
            line_geom = EdgeSplitter._orient_linestring(
                edge_data.get("geometry"), prev_coord, curr_coord
            )
            if line_geom is not None:
                for lon_val, lat_val in line_geom.coords:
                    pt = (round(float(lat_val), 6), round(float(lon_val), 6))
                    if not coords or coords[-1] != pt:
                        coords.append(pt)
            else:
                if not coords or coords[-1] != prev_coord:
                    coords.append(prev_coord)
                if not coords or coords[-1] != curr_coord:
                    coords.append(curr_coord)

            # 2. Cộng dồn chiều dài, rủi ro và mặt cắt độ cao 3D
            edge_len = float(edge_data.get("length_m", edge_data.get("length", 100.0)))
            edge_risk = float(edge_data.get("risk_score", 0.0))
            edge_sink = float(edge_data.get("sink_depth_m", 0.0))

            total_len += edge_len
            total_risk += edge_risk * edge_len
            max_sink = max(max_sink, edge_sink)
            cum_dist += edge_len

            elevation_points.append(
                ElevationPoint(
                    cumulative_distance_m=round(cum_dist, 1),
                    elevation_m=round(2.5 - edge_sink, 2),
                    sink_depth_m=round(edge_sink, 2),
                )
            )

            # 3. Gom các phân đoạn liên tiếp có cùng tên đường để tạo Turn-by-Turn GPS Navigation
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
                    }
                )

        if dest_coords is not None and coords:
            d_pt = (round(float(dest_coords[0]), 6), round(float(dest_coords[1]), 6))
            if 1.0 < SpatialService.haversine_distance_m(coords[-1], d_pt) <= 150.0:
                coords.append(d_pt)

        avg_risk = total_risk / total_len if total_len > 0 else 0.0
        turn_by_turn_steps = self._build_turn_by_turn_instructions(node_ids, grouped_legs)

        return PathSegmentProfile(
            path_type=path_type,
            node_ids=[hash(nid) % 10000000 for nid in node_ids],
            coordinates=coords,
            total_length_m=round(total_len, 0),
            average_risk_score=round(avg_risk, 2),
            max_sink_depth_m=round(max_sink, 2),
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
