"""
tests/test_pathfinder.py
Unit test độc lập cho module tìm đường Dijkstra 2 tuyến, hàm phạt chi phí ngập W_e
và cơ chế Tỉa cạnh theo phương tiện (Edge Pruning).
Phụ trách bởi: Nguyễn Hoàng Nhật (Core Engine & Thuật toán).
"""

import unittest
import networkx as nx
from src.deterministic.pathfinder import (
    compute_flood_penalty_weight,
    FloodAwarePathfinder,
)
from src.schemas.pipeline_schemas import RainLevel, VehicleType


class TestFloodAwarePathfinder(unittest.TestCase):
    """Bộ kiểm thử thuật toán Dijkstra 2 tuyến (P_short, P_safe), hàm phạt W_e và Edge Pruning."""

    def test_flood_penalty_weight_formula_and_upper_bound(self):
        """
        [Nhiệm vụ Thứ Sáu] Kiểm tra công thức W_e = L_e * (1 + min(4, beta * R_e)):
        - Khi R_e = 0 (không ngập) hoặc gamma_rain = 0 (trời nắng): W_e = L_e.
        - Khi beta * R_e <= 4: W_e = L_e * (1 + beta * R_e).
        - Khi beta * R_e > 4 (ví dụ beta=10, R_e=0.9 -> 9.0 > 4.0): bị chặn đúng ở min(4, 9.0) = 4.0 -> W_e = 5 * L_e.
        """
        w_dry = compute_flood_penalty_weight(length_m=100.0, risk_score=0.8, beta=4.5, gamma_rain=0.0)
        self.assertAlmostEqual(w_dry, 100.0, places=2)

        w_med = compute_flood_penalty_weight(length_m=100.0, risk_score=0.5, beta=4.0, gamma_rain=1.0)
        self.assertAlmostEqual(w_med, 300.0, places=2)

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
        g.add_node("A", y=10.7420, x=106.7012)
        g.add_node("B", y=10.7325, x=106.6992)
        g.add_node("C", y=10.7380, x=106.6950)

        g.add_edge(
            "A", "B",
            length_m=1000.0,
            name="Duong Nguyen Huu Tho (Ngap sau)",
            risk_score=0.85,
            sink_depth_m=1.20,
        )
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

        self.assertAlmostEqual(result.shortest_path.total_length_m, 1000.0, places=0)
        self.assertAlmostEqual(result.shortest_path.average_risk_score, 0.85, places=2)
        self.assertAlmostEqual(result.flood_aware_path.total_length_m, 1400.0, places=0)
        self.assertAlmostEqual(result.flood_aware_path.average_risk_score, 0.05, places=2)
        self.assertGreater(result.risk_reduction_percent, 90.0)

    def test_edge_pruning_by_vehicle_clearance_scooter_motorbike_car(self):
        """
        [Nhiệm vụ Thứ Hai - Tuần 2] Kiểm tra cơ chế Tỉa cạnh (Edge Pruning):
        - Tuyến 1 (A -> B trực tiếp, 800m): ngập 30cm (0.30m) -> Chỉ Ô tô (45cm) đi qua được; Xe số (25cm) & Xe ga (15cm) bị tỉa.
        - Tuyến 2 (A -> M -> B, 1100m): ngập 20cm (0.20m) -> Xe số (25cm) đi qua được; Xe ga (15cm) bị tỉa.
        - Tuyến 3 (A -> S -> B, 1500m): ngập 10cm (0.10m) -> Xe tay ga (15cm) đi qua an toàn.
        """
        g = nx.DiGraph()
        g.add_node("A", y=10.7420, x=106.7012)
        g.add_node("B", y=10.7325, x=106.6992)
        g.add_node("M", y=10.7380, x=106.7050)
        g.add_node("S", y=10.7380, x=106.6950)

        # Tuyến 1 (800m): ngập 30cm (0.30m), risk_score thấp giả định (0.05) để chứng minh việc rẽ hướng là do PRUNING
        g.add_edge("A", "B", length_m=800.0, water_depth_m=0.30, risk_score=0.05, sink_depth_m=0.30)
        # Tuyến 2 (1100m): ngập 20cm (0.20m)
        g.add_edge("A", "M", length_m=550.0, water_depth_m=0.20, risk_score=0.05, sink_depth_m=0.20)
        g.add_edge("M", "B", length_m=550.0, water_depth_m=0.20, risk_score=0.05, sink_depth_m=0.20)
        # Tuyến 3 (1500m): ngập 10cm (0.10m)
        g.add_edge("A", "S", length_m=750.0, water_depth_m=0.10, risk_score=0.05, sink_depth_m=0.10)
        g.add_edge("S", "B", length_m=750.0, water_depth_m=0.10, risk_score=0.05, sink_depth_m=0.10)

        pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False)

        # 1. Ô tô (ngưỡng 45cm >= 30cm): Không bị tỉa Tuyến 1 -> Chọn Tuyến 1 (800m)
        res_car = pf.compute_routes(
            (10.7420, 106.7012), (10.7325, 106.6992),
            rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.CAR
        )
        self.assertAlmostEqual(res_car.flood_aware_path.total_length_m, 800.0, places=0)
        self.assertEqual(res_car.data_provenance_summary["pruning_status"], "STRICT_PRUNED")

        # 2. Xe số (ngưỡng 25cm): Tỉa bỏ Tuyến 1 (30cm), giữ Tuyến 2 (20cm) -> Chọn Tuyến 2 (1100m)
        res_moto = pf.compute_routes(
            (10.7420, 106.7012), (10.7325, 106.6992),
            rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.MOTORBIKE
        )
        self.assertAlmostEqual(res_moto.flood_aware_path.total_length_m, 1100.0, places=0)
        self.assertEqual(res_moto.data_provenance_summary["pruning_status"], "STRICT_PRUNED")

        # 3. Xe tay ga (ngưỡng 15cm): Tỉa bỏ cả Tuyến 1 (30cm) & Tuyến 2 (20cm) -> Chọn Tuyến 3 (1500m)
        res_scooter = pf.compute_routes(
            (10.7420, 106.7012), (10.7325, 106.6992),
            rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.SCOOTER
        )
        self.assertAlmostEqual(res_scooter.flood_aware_path.total_length_m, 1500.0, places=0)
        self.assertEqual(res_scooter.data_provenance_summary["pruning_status"], "STRICT_PRUNED")

    def test_edge_pruning_safety_relaxation_fallback(self):
        """
        Kiểm tra cơ chế Nới lỏng an toàn (Safety Relaxation):
        Khi mọi con đường đều ngập > 15cm đối với xe tay ga, thuật toán không bị văng lỗi NetworkXNoPath
        mà tự động chuyển sang RELAXED_FALLBACK.
        """
        g = nx.DiGraph()
        g.add_node("A", y=10.7420, x=106.7012)
        g.add_node("B", y=10.7325, x=106.6992)
        g.add_edge("A", "B", length_m=500.0, water_depth_m=0.35, risk_score=0.80, sink_depth_m=0.80)

        pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False)
        res = pf.compute_routes(
            (10.7420, 106.7012), (10.7325, 106.6992),
            rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER
        )
        self.assertAlmostEqual(res.flood_aware_path.total_length_m, 500.0, places=0)
        self.assertEqual(res.data_provenance_summary["pruning_status"], "RELAXED_FALLBACK")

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
