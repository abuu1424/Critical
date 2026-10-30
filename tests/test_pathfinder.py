"""
tests/test_pathfinder.py
Unit test độc lập cho module tìm đường Dijkstra 2 tuyến và hàm phạt chi phí ngập W_e
(src/deterministic/pathfinder.py).
Phụ trách bởi: Nguyễn Hoàng Nhật (Core Engine & Thuật toán - Nhiệm vụ Thứ Sáu).
"""

import unittest
import networkx as nx
from src.deterministic.pathfinder import (
    compute_flood_penalty_weight,
    FloodAwarePathfinder,
)
from src.schemas.pipeline_schemas import RainLevel, VehicleType


class TestFloodAwarePathfinder(unittest.TestCase):
    """Bộ kiểm thử thuật toán Dijkstra 2 tuyến (P_short, P_safe) và hàm phạt ngập W_e."""

    def test_flood_penalty_weight_formula_and_upper_bound(self):
        """
        [Nhiệm vụ Thứ Sáu] Kiểm tra công thức W_e = L_e * (1 + min(4, beta * R_e)):
        - Khi R_e = 0 (không ngập) hoặc gamma_rain = 0 (trời nắng): W_e = L_e.
        - Khi beta * R_e <= 4: W_e = L_e * (1 + beta * R_e).
        - Khi beta * R_e > 4 (ví dụ beta=10, R_e=0.9 -> 9.0 > 4.0): bị chặn đúng ở min(4, 9.0) = 4.0 -> W_e = 5 * L_e.
        """
        # 1. Trời không mưa -> W_e = L_e
        w_dry = compute_flood_penalty_weight(length_m=100.0, risk_score=0.8, beta=4.5, gamma_rain=0.0)
        self.assertAlmostEqual(w_dry, 100.0, places=2)

        # 2. Mưa vừa (gamma=1.0), R_e = 0.5, beta = 4.0 -> min(4, 2.0) = 2.0 -> W_e = 100 * (1 + 2.0) = 300m
        w_med = compute_flood_penalty_weight(length_m=100.0, risk_score=0.5, beta=4.0, gamma_rain=1.0)
        self.assertAlmostEqual(w_med, 300.0, places=2)

        # 3. Kiểm tra chốt chặn cận trên min(4.0, beta * R_e): beta=10.0, R_e=1.0 -> min(4.0, 10.0) = 4.0 -> W_e = 500m
        w_capped = compute_flood_penalty_weight(length_m=100.0, risk_score=1.0, beta=10.0, gamma_rain=1.0)
        self.assertAlmostEqual(w_capped, 500.0, places=2)

    def test_two_route_graph_short_flooded_vs_detour_safe(self):
        """
        [Nhiệm vụ Thứ Sáu - HUONG_DAN_THANH_VIEN.md]
        Đồ thị 2 đường từ A đến B:
        - Đường 1 (A -> B trực tiếp): Ngắn hơn (1000m) nhưng bị ngập nặng (R_e = 0.85, sink_depth = 1.2m).
        - Đường 2 (A -> C -> B đi vòng): Dài hơn (1400m) nhưng cao ráo an toàn (R_e = 0.05, sink_depth = 0.1m).
        Kiểm tra Dijkstra tìm ra:
        - P_short chọn đường ngắn (1000m).
        - P_safe chọn đường vòng an toàn (1400m) với rủi ro thấp hơn hẳn.
        """
        g = nx.DiGraph()
        g.add_node("A", y=10.7420, x=106.7012)  # Điểm xuất phát
        g.add_node("B", y=10.7325, x=106.6992)  # Điểm đích
        g.add_node("C", y=10.7380, x=106.6950)  # Đỉnh trung gian cao ráo

        # Đường 1: Ngắn (1000m) nhưng ngập nặng
        g.add_edge(
            "A", "B",
            length_m=1000.0,
            name="Duong Nguyen Huu Tho (Ngap sau)",
            risk_score=0.85,
            sink_depth_m=1.20,
        )
        # Đường 2: Đi vòng qua C (700m + 700m = 1400m) nhưng cao ráo
        g.add_edge(
            "A", "C",
            length_m=700.0,
            name="Duong Nguyen Thi Thap (Cao rao)",
            risk_score=0.05,
            sink_depth_m=0.10,
        )
        g.add_edge(
            "C", "B",
            length_m=700.0,
            name="Duong Le Van Luong (Cao rao)",
            risk_score=0.05,
            sink_depth_m=0.10,
        )

        pathfinder = FloodAwarePathfinder(graph=g, enable_edge_splitting=True)
        result = pathfinder.compute_routes(
            origin_coords=(10.7420, 106.7012),
            dest_coords=(10.7325, 106.6992),
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
        )

        # Tuyến ngắn nhất phải là đường 1000m
        self.assertAlmostEqual(result.shortest_path.total_length_m, 1000.0, places=0)
        self.assertAlmostEqual(result.shortest_path.average_risk_score, 0.85, places=2)

        # Tuyến tránh ngập phải chọn đường vòng 1400m có rủi ro chỉ 0.05
        self.assertAlmostEqual(result.flood_aware_path.total_length_m, 1400.0, places=0)
        self.assertAlmostEqual(result.flood_aware_path.average_risk_score, 0.05, places=2)
        self.assertGreater(result.risk_reduction_percent, 90.0)

    def test_default_district7_corridor_routing(self):
        """Kiểm tra chạy Dijkstra trên mạng lưới Quận 7 mặc định (Lotte Mart -> ĐH Tôn Đức Thắng)."""
        pathfinder = FloodAwarePathfinder(enable_edge_splitting=True)
        res = pathfinder.compute_routes(
            origin_coords=(10.7420, 106.7012),  # Lotte Mart Q7
            dest_coords=(10.7325, 106.6992),    # ĐH Tôn Đức Thắng
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
        )
        self.assertGreater(res.shortest_path.total_length_m, 0.0)
        self.assertGreaterEqual(res.flood_aware_path.total_length_m, res.shortest_path.total_length_m)
        self.assertGreater(res.risk_reduction_percent, 50.0)


if __name__ == "__main__":
    unittest.main()
