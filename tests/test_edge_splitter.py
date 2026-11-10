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
    compute_relative_sink_depth,
    prune_bloated_graph_attributes,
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

    def test_unique_sub_edge_id_same_osmid_no_collision(self):
        """Kiểm tra 2 cạnh ngược chiều hoặc khác nút có chung osmid không bị đè sub_edge_id."""
        edge_data = {"length_m": 160.0, "osmid": "10101"}
        segs_forward = self.splitter.split_single_edge(
            u="NodeA", v="NodeB",
            u_coords=(10.730, 106.700), v_coords=(10.730, 106.702),
            edge_data=edge_data
        )
        segs_backward = self.splitter.split_single_edge(
            u="NodeB", v="NodeA",
            u_coords=(10.730, 106.702), v_coords=(10.730, 106.700),
            edge_data=edge_data
        )
        all_ids = [s.sub_edge_id for s in segs_forward + segs_backward]
        # Không có bất kỳ sub_edge_id nào bị trùng nhau
        self.assertEqual(len(all_ids), len(set(all_ids)))
        # Kiểm tra thuộc tính unique_id chuẩn (u, v, key, seg_idx)
        self.assertEqual(segs_forward[0].unique_id[3], 0)
        self.assertEqual(segs_backward[0].unique_id[3], 0)
        self.assertNotEqual(segs_forward[0].unique_id, segs_backward[0].unique_id)

    def test_negative_virtual_node_ids(self):
        """Kiểm tra đánh chỉ mục ID nút giả bằng số nguyên âm (-1, -2, ...)."""
        neg_splitter = EdgeSplitter(
            max_length_m=100.0,
            target_sub_length_m=75.0,
            use_negative_virtual_ids=True
        )
        edge_data = {"length_m": 225.0, "osmid": "88888"}
        segments = neg_splitter.split_single_edge(
            u="100", v="200",
            u_coords=(10.730, 106.700), v_coords=(10.730, 106.703),
            edge_data=edge_data
        )
        self.assertEqual(len(segments), 3)
        self.assertEqual(segments[0].v, "-1")
        self.assertEqual(segments[0].virtual_v_id, -1)
        self.assertEqual(segments[1].u, "-1")
        self.assertEqual(segments[1].v, "-2")
        self.assertEqual(segments[1].virtual_v_id, -2)
        self.assertEqual(segments[2].u, "-2")
        self.assertEqual(segments[2].v, "200")

    def test_shapely_curved_linestring_splitting(self):
        """Kiểm tra cắt cạnh bám sát đường cong WKT LINESTRING bằng Shapely."""
        # Đường cong đi vòng qua điểm (lon=106.705, lat=10.740) thay vì đi thẳng (lat=10.730)
        curved_wkt = "LINESTRING (106.700 10.730, 106.705 10.740, 106.710 10.730)"
        edge_data = {"length_m": 180.0, "osmid": "curve_1", "geometry": curved_wkt}
        segments = self.splitter.split_single_edge(
            u="U1", v="V1",
            u_coords=(10.730, 106.700), v_coords=(10.730, 106.710),
            edge_data=edge_data
        )
        self.assertEqual(len(segments), 3)
        # Điểm cắt nội suy trên đường cong phải có vĩ độ > 10.730 (khác với đường thẳng nối 2 đầu mút)
        self.assertGreater(segments[0].end_coord[0], 10.731)
        self.assertTrue(segments[0].geom_wkt.startswith("LINESTRING"))

    def test_osmnx_length_attribute_fallback(self):
        """Kiểm tra đọc đúng chiều dài từ khóa 'length' mặc định của đồ thị OSMnx."""
        edge_data = {"length": "240.0", "osmid": "osm_len_test"}
        segments = self.splitter.split_single_edge(
            u="U", v="V",
            u_coords=(10.730, 106.700), v_coords=(10.7301, 106.7001),
            edge_data=edge_data
        )
        self.assertEqual(len(segments), 4)
        self.assertAlmostEqual(sum(s.length_m for s in segments), 240.0, places=1)

    def test_subdivide_multidigraph_and_int_node_ids(self):
        """Kiểm tra chia nhỏ MultiDiGraph có nút kiểu int và 2 cạnh song song không bị chập đỉnh."""
        mg = nx.MultiDiGraph()
        mg.add_node(1, y=10.730, x=106.700)
        mg.add_node(2, y=10.730, x=106.702)
        mg.add_edge(1, 2, key=0, length=180.0, osmid="parallel_road")
        mg.add_edge(1, 2, key=1, length=180.0, osmid="parallel_road")

        sub_mg = self.splitter.subdivide_graph(mg)
        # Không bị nhân đôi nút int(1) và str("1")
        self.assertIn("1", sub_mg.nodes)
        self.assertNotIn(1, sub_mg.nodes)
        # 2 cạnh song song mỗi cạnh chia thành 3 đoạn -> tổng cộng 6 cạnh con
        self.assertEqual(sub_mg.number_of_edges(), 6)
        self.assertTrue(nx.has_path(sub_mg, "1", "2"))

    def test_compute_relative_sink_depth_thursday_task(self):
        """[Nhiệm vụ Thứ Năm] Kiểm tra tính độ trũng tương đối Delta h = h_giao_lo - h_doan_con."""
        # Giao lộ đầu 2.5m, giao lộ cuối 2.5m, đoạn giữa võng xuống 1.3m -> Delta h = 1.2m
        sink_m, risk = compute_relative_sink_depth(
            junction_start_elev_m=2.50,
            junction_end_elev_m=2.50,
            segment_elev_m=1.30,
            fraction=0.5
        )
        self.assertAlmostEqual(sink_m, 1.20, places=2)
        self.assertAlmostEqual(risk, 0.80, places=2)

        # Đoạn đường gồ cao hơn giao lộ (2.8m > 2.5m) -> Không đọng nước (Delta h = 0.0m, risk = 0.05)
        sink_high, risk_high = compute_relative_sink_depth(2.50, 2.50, 2.80, 0.5)
        self.assertAlmostEqual(sink_high, 0.0, places=2)
        self.assertAlmostEqual(risk_high, 0.05, places=2)

    def test_update_adjacent_relative_sink_depths(self):
        """[Nhiệm vụ Thứ Năm] Kiểm tra cập nhật độ trũng dọc theo các đoạn cắt liền kề."""
        edge_data = {
            "length_m": 225.0,
            "osmid": "road_sink_profile",
            "u_elev_m": 2.40,
            "v_elev_m": 2.40,
            "segment_elevations_m": [2.25, 1.20, 2.10],  # Khúc giữa (seg 1) là rốn ngập sâu nhất
        }
        segments = self.splitter.split_single_edge(
            u="J1", v="J2",
            u_coords=(10.740, 106.700), v_coords=(10.742, 106.700),
            edge_data=edge_data
        )
        self.assertEqual(len(segments), 3)
        # Đoạn giữa (index 1) có cao độ 1.20m so với giao lộ 2.40m -> sink_depth = 1.20m
        self.assertAlmostEqual(segments[1].sink_depth_m, 1.20, places=2)
        self.assertGreater(segments[1].risk_score, segments[0].risk_score)
        self.assertGreater(segments[1].risk_score, segments[2].risk_score)

    def test_thursday_week2_prune_bloated_graph_attributes_saves_ram(self):
        """[Nhiệm vụ Thứ Năm - Tuần 2] Kiểm tra xóa thuộc tính OSM cồng kềnh giúp giảm dung lượng RAM."""
        g = nx.DiGraph()
        g.add_node("N1", y=10.7420, x=106.7012, highway="traffic_signals", ref="QL50", street_count=4)
        g.add_node("N2", y=10.7450, x=106.7050, highway="crossing", ref="NVL")
        g.add_edge(
            "N1", "N2",
            length=350.0,
            name="Đường Nguyễn Hữu Thọ",
            risk_score=0.85,
            sink_depth_m=1.20,
            highway="primary",
            lanes="4",
            maxspeed="60",
            bridge="no",
            access="yes",
            raw_osm_tags="x" * 2048,
        )
        stats = prune_bloated_graph_attributes(g, keep_geometry=True)
        self.assertGreater(stats["removed_node_attr_count"], 0)
        self.assertGreater(stats["removed_edge_attr_count"], 0)
        self.assertGreater(stats["memory_saved_bytes"], 0)
        # Các thuộc tính cốt lõi phải còn nguyên
        edge_attrs = g["N1"]["N2"]
        self.assertIn("length_m", edge_attrs)
        self.assertIn("risk_score", edge_attrs)
        self.assertNotIn("raw_osm_tags", edge_attrs)
        self.assertNotIn("maxspeed", edge_attrs)


if __name__ == "__main__":
    unittest.main()
