"""
tests/test_edge_splitter.py
Unit test cho module chia nhỏ cạnh đồ thị (src/deterministic/edge_splitter.py).
100% Deterministic - Đảm bảo tuân thủ tiêu chuẩn chất lượng và Agent.md.
"""

import unittest
import networkx as nx
from src.deterministic.edge_splitter import (
    haversine_distance,
    interpolate_segment_points,
    EdgeSplitter,
    SubEdgeInfo
)


class TestEdgeSplitter(unittest.TestCase):
    """Bộ kiểm thử đơn vị cho thuật toán chia nhỏ cạnh đường."""

    def setUp(self):
        self.splitter = EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)
        # Tọa độ mẫu tại Quận 7 (Lotte Mart và Cầu Kênh Tẻ)
        self.lotte_coords = (10.7420, 106.7012)
        self.kenhte_coords = (10.7485, 106.7018)

    def test_haversine_distance(self):
        """Kiểm tra khoảng cách Haversine tính ra giá trị dương hợp lý."""
        dist = haversine_distance(self.lotte_coords, self.kenhte_coords)
        self.assertGreater(dist, 700.0)
        self.assertLess(dist, 800.0)
        # Khoảng cách giữa 1 điểm với chính nó bằng 0
        self.assertAlmostEqual(haversine_distance(self.lotte_coords, self.lotte_coords), 0.0, places=3)

    def test_interpolate_segment_points(self):
        """Kiểm tra nội suy tuyến tính giữa 2 điểm GPS."""
        p0 = interpolate_segment_points(self.lotte_coords, self.kenhte_coords, 0.0)
        p1 = interpolate_segment_points(self.lotte_coords, self.kenhte_coords, 1.0)
        p_mid = interpolate_segment_points(self.lotte_coords, self.kenhte_coords, 0.5)

        self.assertAlmostEqual(p0[0], self.lotte_coords[0], places=5)
        self.assertAlmostEqual(p0[1], self.lotte_coords[1], places=5)
        self.assertAlmostEqual(p1[0], self.kenhte_coords[0], places=5)
        self.assertAlmostEqual(p1[1], self.kenhte_coords[1], places=5)
        self.assertAlmostEqual(p_mid[0], (self.lotte_coords[0] + self.kenhte_coords[0]) / 2.0, places=5)

    def test_split_single_edge_short(self):
        """Cạnh <= 100m không bị chia nhỏ (giữ nguyên 1 phân đoạn)."""
        edge_data = {"length_m": 85.0, "name": "Đường nhánh nhỏ", "osmid": 12345}
        segments = self.splitter.split_single_edge(
            u="A",
            v="B",
            u_coords=(10.740, 106.700),
            v_coords=(10.7405, 106.7005),
            edge_data=edge_data
        )
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].sub_edge_id, "12345_seg0")
        self.assertEqual(segments[0].length_m, 85.0)
        self.assertEqual(segments[0].u, "A")
        self.assertEqual(segments[0].v, "B")

    def test_split_single_edge_long(self):
        """Cạnh > 100m (ví dụ: 250m) phải được chia thành các đoạn 50-100m."""
        edge_data = {"length_m": 250.0, "name": "Đại lộ Nguyễn Văn Linh", "osmid": 99999}
        segments = self.splitter.split_single_edge(
            u="StartNode",
            v="EndNode",
            u_coords=(10.730, 106.700),
            v_coords=(10.730, 106.703),
            edge_data=edge_data
        )
        # 250m / 75m ~ 4 đoạn, mỗi đoạn 62.5m (nằm trong ngưỡng 50m - 100m)
        self.assertGreaterEqual(len(segments), 3)
        total_sub_len = sum(s.length_m for s in segments)
        self.assertAlmostEqual(total_sub_len, 250.0, places=1)

        # Kiểm tra tính liên tục của chuỗi đỉnh
        self.assertEqual(segments[0].u, "StartNode")
        self.assertEqual(segments[-1].v, "EndNode")
        for i in range(len(segments) - 1):
            self.assertEqual(segments[i].v, segments[i + 1].u)
            self.assertEqual(segments[i].sub_edge_id, f"99999_seg{i}")

    def test_split_single_edge_with_linestring_geometry(self):
        """Cạnh có WKT LineString uốn cong phải được cắt bám khít theo hình học mặt đường (shapely.ops.substring)."""
        curved_wkt = "LINESTRING (106.701271 10.742587, 106.696004 10.742735, 106.696083 10.741249)"
        edge_data = {
            "length_m": 650.0,
            "name": "Đường D1 - KDC Him Lam (Cao ráo)",
            "osmid": "himlam_d1",
            "geometry": curved_wkt,
        }
        segments = self.splitter.split_single_edge(
            u="HIM_LAM_D1",
            v="NGUYEN_THI_THAP_LE_VAN_LUONG",
            u_coords=(10.742587, 106.701271),
            v_coords=(10.741249, 106.696083),
            edge_data=edge_data,
        )
        self.assertGreaterEqual(len(segments), 8)
        for seg in segments:
            self.assertIn("LINESTRING", seg.attributes.get("geometry", ""))

    def test_subdivide_graph(self):
        """Kiểm tra chia nhỏ toàn bộ đồ thị NetworkX bảo toàn tính liên thông."""
        g = nx.DiGraph()
        g.add_node("N1", y=10.730, x=106.700)
        g.add_node("N2", y=10.730, x=106.703)  # Cạnh N1 -> N2 dài 300m
        g.add_node("N3", y=10.731, x=106.703)  # Cạnh N2 -> N3 dài 50m

        g.add_edge("N1", "N2", length_m=300.0, osmid="edge_1_2")
        g.add_edge("N2", "N3", length_m=50.0, osmid="edge_2_3")

        sub_g = self.splitter.subdivide_graph(g)

        # Cạnh ngắn N2 -> N3 vẫn giữ nguyên liên thông
        self.assertTrue(nx.has_path(sub_g, "N1", "N3"))

        # Đồ thị mới phải có nhiều nút và nhiều cạnh hơn do chia nhỏ N1 -> N2
        self.assertGreater(sub_g.number_of_nodes(), g.number_of_nodes())
        self.assertGreater(sub_g.number_of_edges(), g.number_of_edges())


if __name__ == "__main__":
    unittest.main()
