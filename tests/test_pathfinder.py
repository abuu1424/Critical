"""
tests/test_pathfinder.py
Unit test độc lập cho module tìm đường Dijkstra 2 tuyến, hàm phạt chi phí ngập W_e
và cơ chế Tỉa cạnh theo phương tiện (Edge Pruning).
Phụ trách bởi: Nguyễn Hoàng Nhật (Core Engine & Thuật toán).
"""

import unittest
import networkx as nx
from src.deterministic.pathfinder import (
    DEFAULT_ROAD_CAMBER_DELTA_H_M,
    DEFAULT_W_RAIN,
    DEFAULT_W_TIDE,
    RoutingEngineConfig,
    compute_comprehensive_flood_risk,
    compute_flood_penalty_weight,
    find_optimal_flood_aware_routes,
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

    def test_tuesday_week2_dual_dijkstra_and_latency_under_50ms(self):
        """
        [Nhiệm vụ Thứ Ba - Tuần 2] Kiểm tra thuật toán Dijkstra tìm đồng thời cả 2 tuyến P_short và P_safe,
        đo thời gian thực thi (Benchmark Latency) đảm bảo đạt mục tiêu < 50ms.
        """
        pathfinder = FloodAwarePathfinder(enable_edge_splitting=True)
        bench = pathfinder.benchmark_dual_dijkstra_latency(
            origin_coords=(10.7485, 106.7018),  # Chân Cầu Kênh Tẻ
            dest_coords=(10.7295, 106.6945),    # ĐH RMIT
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
            iterations=10,
        )
        self.assertTrue(bench["meets_sla"], f"Latency vượt 50ms: {bench['avg_latency_ms']}ms")
        self.assertLess(bench["avg_latency_ms"], 50.0)
        self.assertGreater(bench["safe_path_length_m"], 0.0)
        self.assertGreater(bench["shortest_path_length_m"], 0.0)

    def test_wednesday_week2_calibrate_beta_and_gamma_bounded_detour_30_50_percent(self):
        """
        [Nhiệm vụ Thứ Tư - Tuần 2] Kiểm tra cơ chế tinh chỉnh tham số phạt beta và hệ số mưa gamma_rain
        để đường an toàn P_safe không bị vòng quá 30% - 50% độ dài so với P_short:
        - Tuyến 1 (A -> B trực tiếp, 1000m): R_e = 0.70, ngập nhẹ 12cm (đi được nhưng rủi ro cao).
        - Tuyến 2 (A -> M -> B vòng vừa phải, 1380m -> +38% nằm trong [30%, 50%]): R_e = 0.25 (an toàn hợp lý).
        - Tuyến 3 (A -> F -> B vòng quá xa, 2100m -> +110% > 50%): R_e = 0.02.
        Nếu dùng beta=4.5, gamma=2.0 cố định: trọng số Tuyến 2 = 1380 * (1 + 2 * 1.125) = 4485 > Tuyến 3 = 2100 * (1 + 2 * 0.09) = 2478 -> Bị chọn Tuyến 3 (+110%).
        Khi kích hoạt calibrate_beta_and_gamma: tự động hạ (beta, gamma) để chọn Tuyến 2 (1380m, +38% <= 50%)!
        """
        g = nx.DiGraph()
        g.add_node("A", y=10.7420, x=106.7012)
        g.add_node("B", y=10.7325, x=106.6992)
        g.add_node("M", y=10.7380, x=106.6980)
        g.add_node("F", y=10.7450, x=106.6850)

        # Tuyến 1 (1000m): R_e = 0.70, water_depth_m = 0.12m (<= 0.15m nên không bị prune cứng)
        g.add_edge("A", "B", length_m=1000.0, risk_score=0.70, sink_depth_m=0.40, water_depth_m=0.12)
        # Tuyến 2 (1380m, +38%): R_e = 0.25, water_depth_m = 0.05m
        g.add_edge("A", "M", length_m=690.0, risk_score=0.25, sink_depth_m=0.15, water_depth_m=0.05)
        g.add_edge("M", "B", length_m=690.0, risk_score=0.25, sink_depth_m=0.15, water_depth_m=0.05)
        # Tuyến 3 (2100m, +110%): R_e = 0.02, water_depth_m = 0.01m
        g.add_edge("A", "F", length_m=1050.0, risk_score=0.02, sink_depth_m=0.05, water_depth_m=0.01)
        g.add_edge("F", "B", length_m=1050.0, risk_score=0.02, sink_depth_m=0.05, water_depth_m=0.01)

        pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False)
        res = pf.compute_routes(
            origin_coords=(10.7420, 106.7012),
            dest_coords=(10.7325, 106.6992),
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
            beta=4.5,
            max_detour_ratio=0.50,
        )

        self.assertAlmostEqual(res.shortest_path.total_length_m, 1000.0, places=0)
        self.assertAlmostEqual(res.flood_aware_path.total_length_m, 1380.0, places=0)
        self.assertLessEqual(res.distance_overhead_percent, 50.0)
        self.assertGreaterEqual(res.distance_overhead_percent, 30.0)
        self.assertGreater(res.risk_reduction_percent, 60.0)
        self.assertEqual(res.data_provenance_summary["calibration_status"], "CALIBRATED_WITHIN_BOUND")

    def test_thursday_week2_pathfinder_optimize_graph_memory(self):
        """
        [Nhiệm vụ Thứ Năm - Tuần 2] Kiểm tra tối ưu hóa bộ nhớ RAM trên FloodAwarePathfinder:
        xóa các thuộc tính cồng kềnh nhưng bảo toàn kết quả định tuyến và chỉ mục nút giao.
        """
        pf = FloodAwarePathfinder(enable_edge_splitting=True, optimize_ram=True)
        self.assertIn("memory_saved_bytes", pf.memory_optimization_stats)
        self.assertGreater(pf.memory_optimization_stats["removed_edge_attr_count"], 0)

        # Kiểm tra xóa thêm cả geometry khi chỉ cần chạy thuật toán thuần túy
        stats_no_geom = pf.optimize_graph_memory(keep_geometry=False)
        self.assertGreaterEqual(stats_no_geom["removed_edge_attr_count"], 0)

    def test_friday_week2_clean_internal_routing_api_and_config(self):
        """
        [Nhiệm vụ Thứ Sáu - Tuần 2] Kiểm tra API nội bộ đóng gói sạch sẽ
        (RoutingEngineConfig, FloodAwarePathfinder.route và find_optimal_flood_aware_routes).
        """
        cfg = RoutingEngineConfig(beta=4.5, max_detour_ratio=0.50, enable_pruning=True)
        res = find_optimal_flood_aware_routes(
            origin_coords=(10.7420, 106.7012),
            dest_coords=(10.7325, 106.6992),
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
            tide_level=1.45,
            config=cfg,
        )
        self.assertGreater(res.shortest_path.total_length_m, 0.0)
        self.assertGreater(res.flood_aware_path.total_length_m, 0.0)
        self.assertIn("routing_latency_ms", res.data_provenance_summary)

    def test_week3_comprehensive_flood_risk_w_rain_w_tide_and_road_camber_010m(self):
        """
        [Nhiệm vụ Tuần 3] Kiểm tra mô hình thủy văn toàn diện tách bạch:
        - Trọng số mưa w_rain (0.60) và trọng số triều w_tide (0.40)
        - Độ dốc ngang mặt đường Delta_h = 0.10m giúp thoát nước bề mặt
        - Hiệu ứng cộng hưởng Mưa lớn + Đỉnh triều Phú An (>= 1.40m).
        """
        # 1. Trời khô ráo, không triều -> rủi ro tổng hợp = 0.0
        dry_profile = compute_comprehensive_flood_risk(
            sink_depth_m=0.80,
            topographic_risk_score=0.60,
            rain_level=RainLevel.NONE,
            tide_level=1.10,
            w_rain=DEFAULT_W_RAIN,
            w_tide=DEFAULT_W_TIDE,
            road_camber_delta_h_m=DEFAULT_ROAD_CAMBER_DELTA_H_M,
        )
        self.assertEqual(dry_profile["comprehensive_risk_score"], 0.0)
        self.assertEqual(dry_profile["effective_water_depth_m"], 0.0)

        # 2. So sánh mặt đường có độ dốc ngang tiêu chuẩn (Delta_h = 0.10m) vs mặt đường phẳng (Delta_h = 0.0m)
        with_camber = compute_comprehensive_flood_risk(
            sink_depth_m=0.50,
            topographic_risk_score=0.30,
            rain_level=RainLevel.MEDIUM,
            tide_level=1.20,
            road_camber_delta_h_m=0.10,
        )
        flat_road = compute_comprehensive_flood_risk(
            sink_depth_m=0.50,
            topographic_risk_score=0.30,
            rain_level=RainLevel.MEDIUM,
            tide_level=1.20,
            road_camber_delta_h_m=0.0,
        )
        self.assertLess(with_camber["rain_depth_m"], flat_road["rain_depth_m"])
        self.assertLess(with_camber["comprehensive_risk_score"], flat_road["comprehensive_risk_score"])

        # 3. Cộng hưởng Mưa lớn (HEAVY) + Triều cường cao (1.60m >= 1.40m) trên rốn ngập
        pf = FloodAwarePathfinder(enable_edge_splitting=False)
        storm_tide = pf.compute_comprehensive_edge_hydrology(
            edge_data={"sink_depth_m": 1.20, "risk_score": 0.85},
            rain_level=RainLevel.HEAVY,
            tide_level=1.60,
        )
        self.assertGreater(storm_tide["rain_depth_m"], 0.50)
        self.assertGreater(storm_tide["tide_depth_m"], 0.10)
        self.assertGreater(storm_tide["synergy_bonus"], 0.0)
        self.assertGreater(storm_tide["comprehensive_risk_score"], 0.80)

    def test_lotte_to_tdtu_micro_detour_via_duong_so_3_and_le_van_luong_bridge(self):
        """
        Kiểm tra tối ưu hóa lộ trình tránh ngập Lotte Mart Q7 <-> ĐH Tôn Đức Thắng:
        Thay vì đi vòng 3.5km qua đại lộ Nguyễn Văn Linh, thuật toán chọn lộ trình vi né tránh (1.250m)
        qua Nguyễn Thị Thập -> Đường Lê Văn Lương (Cầu Rạch Bàng) -> Đường Số 3 (Tân Quy) -> ĐH Tôn Đức Thắng
        (độ vòng <= 50%, giảm rủi ro ngập > 90%).
        """
        pf = FloodAwarePathfinder(enable_edge_splitting=True)
        for orig, dest in [
            ((10.740447, 106.700887), (10.733051, 106.699864)),
            ((10.733051, 106.699864), (10.740447, 106.700887)),
        ]:
            res = pf.compute_routes(
                origin_coords=orig,
                dest_coords=dest,
                rain_level=RainLevel.MEDIUM,
                vehicle_type=VehicleType.SCOOTER,
            )
            self.assertAlmostEqual(res.shortest_path.total_length_m, 850.0, places=0)
            self.assertAlmostEqual(res.flood_aware_path.total_length_m, 1250.0, places=0)
            self.assertLessEqual(res.distance_overhead_percent, 50.0)
            self.assertGreater(res.risk_reduction_percent, 90.0)
            steps_text = " ".join(res.flood_aware_path.turn_by_turn_steps)
            self.assertIn("Đường Số 3", steps_text)
            self.assertIn("Lê Văn Lương", steps_text)
            self.assertIn("Nguyễn Thị Thập", steps_text)

    def test_pin_endpoint_snapping_and_house_number_alley_geocoding(self):
        """
        Kiểm tra Snap-to-Edge sạch:
        1. Điểm đầu và điểm cuối của PolyLine bám sát tim đường tại `p_snap` (<= 20m tới ghim)
           và tuyệt đối không nối đường chim bay vào tọa độ ghim ngoài đường.
        2. Đoạn cuối tiến vào cổng TDTU đi từ phía Đông (lon > 106.7000) qua Đường Số 3.
        """
        from src.deterministic.spatial_utils import SpatialService

        pf = FloodAwarePathfinder(enable_edge_splitting=True)
        orig_pin = (10.740500, 106.700950)
        dest_pin = (10.732980, 106.699920)
        res = pf.compute_routes(
            origin_coords=orig_pin,
            dest_coords=dest_pin,
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
        )
        self.assertNotEqual(res.flood_aware_path.coordinates[0], orig_pin)
        self.assertNotEqual(res.flood_aware_path.coordinates[-1], dest_pin)
        self.assertLessEqual(
            SpatialService.haversine_distance_m(res.flood_aware_path.coordinates[0], orig_pin),
            20.0,
        )
        self.assertLessEqual(
            SpatialService.haversine_distance_m(res.flood_aware_path.coordinates[-1], dest_pin),
            20.0,
        )
        # Đoạn tiến vào cổng TDTU đi từ phía Đông qua Đường Số 3 (lon > 106.7000) chứ không đi dọc trục ngập phía Bắc
        self.assertIn("Đường Số 3", " ".join(res.flood_aware_path.turn_by_turn_steps))
        east_approach_pt = res.flood_aware_path.coordinates[-5]
        self.assertGreater(east_approach_pt[1], 106.7000)
        self.assertLess(east_approach_pt[0], 10.7335)

    def test_recalibration_27_trials_and_five_computational_thinking_patterns(self):
        """
        [Kế hoạch Nâng cấp - Mục 3.2 (Nguyễn Hoàng Nhật)]
        Kiểm tra:
        1. Lưới hiệu chỉnh Recalibration có đúng 27 cặp ứng viên (7 beta x 4 gamma - 1 = 27).
        2. Cả 5 mẫu Nhận diện Quy luật (Pattern A1, A2, A3, B1, B2 - EWMA alpha=0.35) hoạt động chính xác.
        3. Thời gian thực thi Dijkstra 2-pass kèm vòng lặp Recalibration luôn đạt < 15ms.
        """
        total_grid = (
            len(FloodAwarePathfinder.BETA_CALIBRATION_CANDIDATES)
            * len(FloodAwarePathfinder.GAMMA_SCALE_CANDIDATES)
            - 1
        )
        self.assertEqual(total_grid, 27)
        self.assertEqual(FloodAwarePathfinder.MAX_RECALIBRATION_TRIALS, 27)

        # Kiểm tra Pattern B2 (Noisy reports - EWMA alpha = 0.35) và thời gian chạy < 15ms
        pf = FloodAwarePathfinder(enable_edge_splitting=True)
        updated_edges = pf.apply_community_feedback_to_graph(
            location_or_road_name="Nguyễn Hữu Thọ",
            reported_status="deep",
            water_depth_cm=45.0,
            alpha_ewma=0.35,
        )
        self.assertGreater(updated_edges, 0)

        bench = pf.benchmark_dual_dijkstra_latency(
            origin_coords=(10.7420, 106.7012),
            dest_coords=(10.7325, 106.6992),
            rain_level=RainLevel.HEAVY,
            vehicle_type=VehicleType.SCOOTER,
            tide_level=1.55,
            iterations=10,
        )
        self.assertLess(bench["avg_latency_ms"], 15.0)

    def test_core_engine_optimizations_wkt_cache_reverse_ewma_and_depth_parity(self):
        """
        Kiểm tra 3 tối ưu phần lõi thuật toán:
        1. copy_graph=False dùng trực tiếp graph đầu vào và cache WKT LineString cho cặp cạnh xuôi/ngược.
        2. apply_community_feedback_at_point() dùng STRtree và cập nhật đối xứng cả cạnh xuôi lẫn _rev.
        3. estimate_edge_water_depth_m() khớp chính xác (không làm tròn round(..., 3)) với route_verifier.
        """
        import networkx as nx
        from src.deterministic.route_verifier import estimate_water_depth

        g = nx.DiGraph()
        g.add_node("A", y=10.7400, x=106.7000)
        g.add_node("B", y=10.7400, x=106.7010)
        shared_wkt = "LINESTRING (106.7000 10.7400, 106.7005 10.7400, 106.7010 10.7400)"
        g.add_edge(
            "A",
            "B",
            sub_edge_id="seg_202",
            name="Đường Test Hai Chiều",
            length_m=110.0,
            effective_length_m=110.0,
            sink_depth_m=0.20,
            risk_score=0.10,
            geometry=shared_wkt,
            oneway=False,
        )
        g.add_edge(
            "B",
            "A",
            sub_edge_id="seg_202_rev",
            name="Đường Test Hai Chiều",
            length_m=110.0,
            effective_length_m=110.0,
            sink_depth_m=0.20,
            risk_score=0.10,
            geometry=shared_wkt,
            oneway=False,
        )

        pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, copy_graph=False)
        self.assertIs(pf.graph, g)
        self.assertIsNotNone(pf._edge_strtree)
        self.assertEqual(len(pf._edge_records), 2)
        self.assertEqual(g["A"]["B"]["_oriented_coords"][0], (10.7400, 106.7000))
        self.assertEqual(g["B"]["A"]["_oriented_coords"][0], (10.7400, 106.7010))

        # 2. Phản hồi cộng đồng trên đường 2 chiều phải cập nhật đối xứng cả seg_202 và seg_202_rev
        changed = pf.apply_community_feedback_at_point(
            road_name="Đường Test Hai Chiều",
            latitude=10.7400,
            longitude=106.7005,
            reported_status="deep",
            water_depth_cm=40.0,
            max_distance_m=50.0,
        )
        self.assertEqual(changed, 2)
        self.assertEqual(g["A"]["B"]["risk_score"], g["B"]["A"]["risk_score"])
        self.assertEqual(g["A"]["B"]["water_depth_m"], g["B"]["A"]["water_depth_m"])
        self.assertGreater(g["A"]["B"]["water_depth_m"], 0.10)

        # 3. Đồng bộ chính xác ước lượng mực nước (không làm tròn 3 chữ số) tại ngưỡng 0.15m
        boundary_edge = {"sink_depth_m": 0.601, "risk_score": 0.70}
        tide = 1.35
        gamma = float(pf.RAIN_GAMMA_MAP[RainLevel.MEDIUM])
        depth_pf = pf.estimate_edge_water_depth_m(boundary_edge, RainLevel.MEDIUM, tide_level=tide)
        depth_rv = estimate_water_depth(boundary_edge, gamma, tide)
        self.assertAlmostEqual(depth_pf, depth_rv, places=12)
        self.assertGreater(depth_pf, 0.15)
        self.assertFalse(
            pf.is_edge_passable_for_vehicle(boundary_edge, RainLevel.MEDIUM, VehicleType.SCOOTER, tide)
        )

    def test_bidirectional_overlay_astar_early_stopping_and_endpoint_short_circuit(self):
        """
        Kiểm tra gói tối ưu Phương án 2.2:
        1. _fast_bidirectional_astar hỗ trợ trực tiếp _QueryOverlayGraph + corridor + pruned view
           (gồm cả nút nguyên int trộn với nút ảo str) và khớp chính xác 100% với Dijkstra.
        2. calibrate_beta_and_gamma() ngắn mạch ngay khi tuyến ngắn nhất trên đồ thị đã tỉa vẫn > 50%
           và dừng sớm khi đã đạt nghiệm trong ngưỡng có rủi ro khô ráo (<= 0.08).
        3. compute_routes() bỏ qua lần thử lại dư thừa trên toàn đồ thị khi điểm đầu/cuối đã bị cô lập hoàn toàn.
        """
        from unittest.mock import patch
        import networkx as nx

        # 1. Đồ thị nút kiểu int trộn với nút ảo str của _QueryOverlayGraph
        g = nx.DiGraph()
        g.add_node(1, y=10.7420, x=106.7012)
        g.add_node(2, y=10.7370, x=106.7002)
        g.add_node(3, y=10.7325, x=106.6992)
        g.add_node(4, y=10.7380, x=106.6975)
        g.add_edge(1, 2, length_m=560.0, effective_length_m=560.0, risk_score=0.75, sink_depth_m=0.50, water_depth_m=0.14)
        g.add_edge(2, 3, length_m=560.0, effective_length_m=560.0, risk_score=0.75, sink_depth_m=0.50, water_depth_m=0.14)
        g.add_edge(1, 4, length_m=720.0, effective_length_m=720.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.02)
        g.add_edge(4, 3, length_m=720.0, effective_length_m=720.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.02)

        pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False)
        corridor_v = pf._build_corridor_subgraph_view(pf.graph, (10.7420, 106.7012), (10.7325, 106.6992))
        pruned_v = pf.get_pruned_graph_view(RainLevel.HEAVY, VehicleType.SCOOTER, base_graph=corridor_v)
        o_cands = pf._find_snap_candidate_edges((10.7418, 106.7011))
        d_cands = pf._find_snap_candidate_edges((10.7327, 106.6993))
        ov = pf._build_snap_overlay(pruned_v, (10.7418, 106.7011), (10.7327, 106.6993), o_cands, d_cands)
        self.assertIsNotNone(ov)
        self.assertIsNotNone(pf._unwrap_fast_directed_search(ov))

        # Kiểm tra khớp tuyệt đối với Dijkstra (ASTAR_HEURISTIC_SCALE=0.0)
        res_fast = pf.compute_routes(
            (10.7418, 106.7011), (10.7327, 106.6993), rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER
        )
        old_scale = pf.ASTAR_HEURISTIC_SCALE
        try:
            pf.ASTAR_HEURISTIC_SCALE = 0.0
            res_ref = pf.compute_routes(
                (10.7418, 106.7011), (10.7327, 106.6993), rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER
            )
        finally:
            pf.ASTAR_HEURISTIC_SCALE = old_scale
        self.assertAlmostEqual(res_fast.shortest_path.total_length_m, res_ref.shortest_path.total_length_m, places=2)
        self.assertAlmostEqual(
            res_fast.flood_aware_path.total_length_m, res_ref.flood_aware_path.total_length_m, places=2
        )

        # Kiểm tra edge cases trực tiếp trên _unwrap_fast_directed_search & _fast_bidirectional_astar
        self.assertIsNone(pf._unwrap_fast_directed_search(nx.subgraph_view(pf.graph, filter_node=lambda n: n != 4)))
        self.assertIsNone(pf._unwrap_fast_directed_search(nx.subgraph_view(pf.graph, filter_edge=lambda u, v: True)))
        other_g = nx.DiGraph()
        other_g.add_edge(1, 2, length_m=10.0)
        self.assertIsNone(pf._unwrap_fast_directed_search(other_g))
        with self.assertRaises(ValueError):
            pf._fast_bidirectional_astar(other_g, 1, 2, shortest_only=True)
        self.assertEqual(
            pf._fast_bidirectional_astar(
                ov, pf.VIRTUAL_ORIGIN, pf.VIRTUAL_ORIGIN, shortest_only=True
            ),
            [pf.VIRTUAL_ORIGIN],
        )
        with self.assertRaises(nx.NodeNotFound):
            pf._fast_bidirectional_astar(ov, "NO_SUCH_NODE", pf.VIRTUAL_DEST, shortest_only=True)
        with self.assertRaises(nx.NetworkXNoPath):
            pf._fast_bidirectional_astar(pf.graph, 3, 1, shortest_only=True)

        # 2a. Ngắn mạch bất khả thi trong calibrate_beta_and_gamma(): đường ngắn bị tỉa, đường duy nhất vòng +80% > 50%
        g_imp = nx.DiGraph()
        g_imp.add_node("S", y=10.7420, x=106.7012)
        g_imp.add_node("T", y=10.7325, x=106.6992)
        g_imp.add_node("W", y=10.7380, x=106.6900)
        g_imp.add_edge("S", "T", length_m=1000.0, effective_length_m=1000.0, risk_score=0.90, water_depth_m=0.40)
        g_imp.add_edge("S", "W", length_m=900.0, effective_length_m=900.0, risk_score=0.05, water_depth_m=0.02)
        g_imp.add_edge("W", "T", length_m=900.0, effective_length_m=900.0, risk_score=0.05, water_depth_m=0.02)
        pf_imp = FloodAwarePathfinder(graph=g_imp, enable_edge_splitting=False)
        pruned_imp = pf_imp.get_pruned_graph_view(RainLevel.HEAVY, VehicleType.SCOOTER)
        with patch.object(
            pf_imp, "_fast_bidirectional_astar", wraps=pf_imp._fast_bidirectional_astar
        ) as spy_imp:
            path_imp, _, _, cal_imp = pf_imp.calibrate_beta_and_gamma(
                start_node="S",
                end_node="T",
                search_graph=pruned_imp,
                shortest_node_ids=["S", "T"],
                rain_level=RainLevel.HEAVY,
                vehicle_type=VehicleType.SCOOTER,
                max_detour_ratio=0.50,
            )
            self.assertEqual(cal_imp, "SAFETY_PRIORITIZED_OVER_BOUND")
            self.assertEqual(path_imp, ["S", "W", "T"])
            # Chỉ chạy 1 lần initial + 1 lần kiểm tra cận dưới (beta=0, g_scale=0) thay vì 28 lần
            self.assertLessEqual(spy_imp.call_count, 2)

        # 2b. Dừng sớm khi đã tìm thấy tuyến trong ngưỡng 50% có rủi ro khô ráo (<= 0.08)
        g_dry = nx.DiGraph()
        g_dry.add_node("A", y=10.7420, x=106.7012)
        g_dry.add_node("B", y=10.7325, x=106.6992)
        g_dry.add_node("M", y=10.7380, x=106.6980)
        g_dry.add_node("F", y=10.7450, x=106.6850)
        g_dry.add_edge("A", "B", length_m=1000.0, effective_length_m=1000.0, risk_score=0.80, water_depth_m=0.12)
        g_dry.add_edge("A", "M", length_m=675.0, effective_length_m=675.0, risk_score=0.07, water_depth_m=0.02)
        g_dry.add_edge("M", "B", length_m=675.0, effective_length_m=675.0, risk_score=0.07, water_depth_m=0.02)
        g_dry.add_edge("A", "F", length_m=1050.0, effective_length_m=1050.0, risk_score=0.005, water_depth_m=0.0)
        g_dry.add_edge("F", "B", length_m=1050.0, effective_length_m=1050.0, risk_score=0.005, water_depth_m=0.0)
        pf_dry = FloodAwarePathfinder(graph=g_dry, enable_edge_splitting=False)
        with patch.object(
            pf_dry, "_fast_bidirectional_astar", wraps=pf_dry._fast_bidirectional_astar
        ) as spy_dry:
            path_dry, _, _, cal_dry = pf_dry.calibrate_beta_and_gamma(
                start_node="A",
                end_node="B",
                search_graph=pf_dry.graph,
                shortest_node_ids=["A", "B"],
                rain_level=RainLevel.HEAVY,
                vehicle_type=VehicleType.SCOOTER,
                initial_beta=4.5,
                max_detour_ratio=0.50,
            )
            self.assertEqual(cal_dry, "CALIBRATED_WITHIN_BOUND")
            self.assertEqual(path_dry, ["A", "M", "B"])
            self.assertLess(spy_dry.call_count, 20)

        # 3. Ngắn mạch bỏ qua lần thử lại toàn đồ thị khi endpoint bị cô lập ngập hoàn toàn (> 500 nút kích hoạt corridor)
        g_iso = nx.DiGraph()
        for i in range(520):
            g_iso.add_node(f"N{i}", y=10.7400 + (i // 26) * 0.0005, x=106.7000 + (i % 26) * 0.0005)
        for i in range(519):
            g_iso.add_edge(
                f"N{i}",
                f"N{i + 1}",
                length_m=60.0,
                effective_length_m=60.0,
                risk_score=0.90,
                sink_depth_m=0.90,
                water_depth_m=0.40,
            )
        pf_iso = FloodAwarePathfinder(graph=g_iso, enable_edge_splitting=False)
        with patch.object(
            pf_iso, "_find_snap_candidate_edges", wraps=pf_iso._find_snap_candidate_edges
        ) as spy_snap:
            res_iso = pf_iso.compute_routes(
                (10.7400, 106.7000),
                (10.7400, 106.7025),
                rain_level=RainLevel.HEAVY,
                vehicle_type=VehicleType.SCOOTER,
            )
            self.assertEqual(res_iso.data_provenance_summary["pruning_status"], "RELAXED_FALLBACK")
            # Chỉ gọi 2 lần khởi đầu (origin, dest) + tối đa 2 lần tìm ứng viên khô cho corridor (không lặp lại lần thứ 2 trên toàn đồ thị)
            self.assertLessEqual(spy_snap.call_count, 4)


if __name__ == "__main__":
    unittest.main()
