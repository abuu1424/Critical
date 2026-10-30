"""
src/deterministic/pathfinder.py
Thuật toán tìm đường Dijkstra đa mục tiêu trên đồ thị giao thông OpenStreetMap.
Tìm song song 2 tuyến đường:
1. Tuyến ngắn nhất truyền thống (P_short): tối ưu thuần túy theo chiều dài vật lý L_e.
2. Tuyến tránh ngập an toàn (P_safe): tối ưu theo hàm trọng số vật lý kết hợp:
   - Điểm rủi ro ngập địa hình (R_e) & Độ trũng lòng chảo (sink_depth_m),
   - Hệ số khuếch đại lượng mưa (gamma_rain) & Đỉnh triều cường (tide_level),
   - Ngưỡng gầm xe / chiều cao ống pô an toàn (VehicleType.safe_clearance_m).
"""

import os
from typing import List, Optional, Tuple
import networkx as nx

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RainLevel,
    VehicleType,
)
from src.deterministic.spatial_utils import SpatialService
from src.deterministic.edge_splitter import EdgeSplitter


class FloodAwarePathfinder:
    """Bộ tìm đường Dijkstra đa mục tiêu trên đồ thị OpenStreetMap (tích hợp cắt cạnh 50-100m)."""

    RAIN_GAMMA_MAP = {
        RainLevel.NONE: 0.0,
        RainLevel.LIGHT: 0.5,
        RainLevel.MEDIUM: 1.0,
        RainLevel.HEAVY: 2.0,
    }

    def __init__(
        self,
        graph_path: str = "data/processed/road_graph_q7.graphml",
        enable_edge_splitting: bool = True,
    ):
        if not os.path.exists(graph_path):
            raise FileNotFoundError(f"Không tìm thấy file đồ thị: {graph_path}")

        raw_graph = nx.read_graphml(graph_path)
        self.graph = raw_graph
        self._enrich_interconnected_corridors()
        self._assign_default_flood_risks()

        if enable_edge_splitting:
            splitter = EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)
            self.graph = splitter.subdivide_graph(self.graph)

    def _enrich_interconnected_corridors(self) -> None:
        """
        Bổ sung các nút giao và hành lang song song (Đường trũng ngắn vs Đại lộ cao ráo)
        cho Quận 7, Quận 8, Nhà Bè để mọi cặp địa danh đều có phương án thay thế tránh ngập.
        """
        extra_nodes = {
            "PHAM_THE_HIEN_Q8": {"y": 10.7435, "x": 106.6795, "name": "Duong Pham The Hien (Quan 8)"},
            "TA_QUANG_BUU_Q8": {"y": 10.7390, "x": 106.6745, "name": "Dai lo Ta Quang Buu (Cao rao)"},
            "LE_VAN_LINH_Q4": {"y": 10.7545, "x": 106.7035, "name": "Duong Le Van Linh"},
            "HUYNH_TAN_PHAT_Q7": {"y": 10.7395, "x": 106.7280, "name": "Duong Huynh Tan Phat (Doan trung)"},
            "CAU_PHU_MY_NODE": {"y": 10.7412, "x": 106.7425, "name": "Chan Cau Phu My"},
            "NHA_BE_LE_VAN_LUONG": {"y": 10.7150, "x": 106.6965, "name": "Duong Le Van Luong (Nha Be)"},
        }
        for nid, attrs in extra_nodes.items():
            if nid not in self.graph:
                self.graph.add_node(nid, **attrs)

        # Cặp cạnh 2 chiều: (u, v, length_m, name)
        bidirectional_edges = [
            # Hành lang Q8 -> Q7/Q4: Đi thẳng Trần Xuân Soạn ven kênh (trũng ngập) vs Đi vòng Tạ Quang Bửu - Him Lam (cao ráo)
            ("PHAM_THE_HIEN_Q8", "KENH_TE_FOOT", 1800, "Duong Tran Xuan Soan (Ven kenh de ngap)"),
            ("PHAM_THE_HIEN_Q8", "TA_QUANG_BUU_Q8", 650, "Duong Ta Quang Buu (Cao rao)"),
            ("TA_QUANG_BUU_Q8", "NGUYEN_THI_THAP_LE_VAN_LUONG", 1650, "Duong Duong Ba Trac - Khu Trung Son (Cao rao)"),
            ("KENH_TE_FOOT", "LE_VAN_LINH_Q4", 800, "Cau Kenh Te - Le Van Linh (Cao rao)"),
            ("HIM_LAM_D1", "LE_VAN_LINH_Q4", 1250, "Tuyen tranh Kenh Te - Le Van Linh (Cao rao)"),
            # Hành lang Phú Mỹ Hưng / Crescent Mall <-> Huỳnh Tấn Phát <-> Cầu Phú Mỹ
            ("CRESCENT_MALL", "HUYNH_TAN_PHAT_Q7", 1400, "Duong Huynh Tan Phat (Ron ngap trieu cuong)"),
            ("HUYNH_TAN_PHAT_Q7", "CAU_PHU_MY_NODE", 1350, "Duong Huynh Tan Phat (Ron ngap trieu cuong)"),
            ("CRESCENT_MALL", "NGUYEN_THI_THAP_LAM_VAN_BEN", 1600, "Dai lo Nguyen Luong Bang - Lam Van Ben (Cao rao)"),
            ("NGUYEN_THI_THAP_LAM_VAN_BEN", "HUYNH_TAN_PHAT_Q7", 1500, "Duong Nguyen Thi Thap noi dai (Cao rao)"),
            ("NGUYEN_THI_THAP_LAM_VAN_BEN", "CAU_PHU_MY_NODE", 2100, "Duong Vo Chi Cong - Cau Phu My (Cao rao)"),
            # Hành lang Nhà Bè (Lê Văn Lương) <-> Quận 7 / Huỳnh Tấn Phát
            ("NHA_BE_LE_VAN_LUONG", "TDTU_GATE", 1500, "Duong Nguyen Huu Tho - Nha Be (Khu vuc de ngap)"),
            ("NHA_BE_LE_VAN_LUONG", "LE_VAN_LUONG_RACH_DIA", 1450, "Duong Le Van Luong"),
        ]
        for u, v, length_m, road_name in bidirectional_edges:
            if not self.graph.has_edge(u, v):
                self.graph.add_edge(u, v, length_m=length_m, name=road_name, oneway=False)
            if not self.graph.has_edge(v, u):
                self.graph.add_edge(v, u, length_m=length_m, name=road_name, oneway=False)

    def _assign_default_flood_risks(self) -> None:
        """
        Gán điểm rủi ro ngập R_e và độ trũng sink_depth_m dựa trên đặc điểm địa hình thực tế:
        - Nguyễn Hữu Thọ, Huỳnh Tấn Phát, Trần Xuân Soạn (Rốn ngập): R_e = 0.85, sink_depth = 1.20m
        - Lê Văn Lương (Đoạn ven kênh): R_e = 0.20, sink_depth = 0.35m
        - Nguyễn Thị Thập, Nguyễn Văn Linh, Nguyễn Lương Bằng, Tạ Quang Bửu (Cao ráo): R_e = 0.05, sink_depth = 0.10m
        """
        for _, _, data in self.graph.edges(data=True):
            name = str(data.get("name", "")).lower()
            if any(k in name for k in ["nguyen huu tho", "huynh tan phat", "tran xuan soan"]):
                data["risk_score"] = 0.85
                data["sink_depth_m"] = 1.20
            elif "le van luong" in name:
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
        """Tìm nút giao thông (Node) trên đồ thị gần nhất với tọa độ GPS cho trước."""
        min_dist = float("inf")
        nearest_node = None

        for node_id, data in self.graph.nodes(data=True):
            str_id = str(node_id)
            if exclude_node and str_id == exclude_node:
                continue
            node_coords = (float(data["y"]), float(data["x"]))
            dist = SpatialService.haversine_distance_m(coords, node_coords)
            if dist < min_dist:
                min_dist = dist
                nearest_node = str_id

        return str(nearest_node)

    def _compute_edge_weight(
        self,
        edge_data: dict,
        rain_level: RainLevel,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
        beta: float = 4.5,
    ) -> float:
        """
        Công thức tính trọng số cạnh vật lý đa biến:
          W_safe(e) = L_e * (1 + penalty)
        Trong đó penalty kết hợp:
          - Mức độ mưa (gamma_rain) & Rủi ro địa hình (R_e)
          - Độ sâu ngập ước lượng so với chiều cao gầm xe an toàn (vehicle_type.safe_clearance_m)
          - Mực nước đỉnh triều (tide_level) nếu có
        """
        length = float(edge_data.get("length_m", 100.0))
        risk = float(edge_data.get("risk_score", 0.0))
        sink_depth = float(edge_data.get("sink_depth_m", 0.0))

        gamma = self.RAIN_GAMMA_MAP.get(rain_level, 1.0)
        if gamma <= 0.0 and (tide_level is None or tide_level < 1.40):
            return length

        # Ước lượng độ sâu cột nước trên đoạn đường (m)
        tidal_surge = max(0.0, (tide_level - 1.35) * 0.5) if tide_level else 0.0
        estimated_water_depth_m = max(0.0, (sink_depth * 0.25 * gamma) + tidal_surge)

        # Chỉ phạt thêm hệ số phương tiện khi độ sâu nước vượt ngưỡng gầm xe an toàn
        safe_clearance_m = max(0.10, vehicle_type.safe_clearance_m)
        if estimated_water_depth_m > safe_clearance_m:
            over_ratio = (estimated_water_depth_m - safe_clearance_m) / safe_clearance_m
            vehicle_factor = 1.0 + min(2.0, over_ratio * 0.5)
        else:
            vehicle_factor = 1.0

        penalty = gamma * min(4.0, beta * risk) * vehicle_factor
        return length * (1.0 + penalty)

    def compute_routes(
        self,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        rain_level: RainLevel = RainLevel.MEDIUM,
        vehicle_type: VehicleType = VehicleType.SCOOTER,
        tide_level: Optional[float] = None,
    ) -> ComputationResult:
        """
        Chạy thuật toán Dijkstra tìm song song 2 tuyến:
        - shortest_path (P_short): Ngắn nhất về khoảng cách
        - flood_aware_path (P_safe): An toàn nhất theo mức mưa và loại xe
        """
        start_node = self.find_nearest_node(origin_coords)
        end_node = self.find_nearest_node(dest_coords)

        # Nếu 2 địa điểm gần nhau cùng rơi vào 1 nút trên đồ thị, tự động chọn nút kế cận
        if start_node == end_node:
            end_node = self.find_nearest_node(dest_coords, exclude_node=start_node)

        def shortest_weight(u, v, d):
            return float(d.get("length_m", 100.0))

        def flood_weight(u, v, d):
            return self._compute_edge_weight(
                edge_data=d,
                rain_level=rain_level,
                vehicle_type=vehicle_type,
                tide_level=tide_level,
            )

        shortest_node_ids = nx.shortest_path(
            self.graph, source=start_node, target=end_node, weight=shortest_weight
        )
        flood_node_ids = nx.shortest_path(
            self.graph, source=start_node, target=end_node, weight=flood_weight
        )

        shortest_profile = self._build_path_profile("shortest", shortest_node_ids)
        flood_profile = self._build_path_profile("flood_aware", flood_node_ids)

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
            shortest_path=shortest_profile,
            flood_aware_path=flood_profile,
            distance_overhead_m=round(distance_overhead, 1),
            distance_overhead_percent=round(overhead_percent, 1),
            risk_reduction_percent=round(max(0.0, risk_reduction_pct), 1),
            data_provenance_summary={
                "network_source": "OpenStreetMap Road Graph (Q7, Q8, Nhà Bè)",
                "flood_model": "3D Elevation & Vehicle Clearance Penalty Model",
                "rain_level_applied": rain_level.value,
                "vehicle_type_applied": f"{vehicle_type.value} ({int(vehicle_type.safe_clearance_m * 100)}cm)",
            },
        )

    def _build_path_profile(self, path_type: str, node_ids: List[str]) -> PathSegmentProfile:
        """Xây dựng hồ sơ tọa độ, chiều dài, điểm rủi ro và mặt cắt dọc 3D cho một tuyến đường."""
        coords: List[Tuple[float, float]] = []
        total_len = 0.0
        total_risk = 0.0
        max_sink = 0.0
        elevation_points: List[ElevationPoint] = []
        cum_dist = 0.0

        for i, node_id in enumerate(node_ids):
            data = self.graph.nodes[node_id]
            lat, lon = float(data["y"]), float(data["x"])
            coords.append((lat, lon))

            if i > 0:
                prev_node = node_ids[i - 1]
                edge_data = self.graph.get_edge_data(prev_node, node_id) or {}
                edge_len = float(edge_data.get("length_m", 100.0))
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

        avg_risk = total_risk / total_len if total_len > 0 else 0.0

        return PathSegmentProfile(
            path_type=path_type,
            node_ids=[hash(nid) % 10000000 for nid in node_ids],
            coordinates=coords,
            total_length_m=round(total_len, 1),
            average_risk_score=round(avg_risk, 2),
            max_sink_depth_m=round(max_sink, 2),
            elevation_profile=elevation_points,
        )
