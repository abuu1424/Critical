"""
tests/test_snap_edge_and_astar.py
Kiểm thử toàn diện 3 nâng cấp kỹ thuật trọng tâm của Nguyễn Hoàng Nhật:
1. Snap-to-Edge (shapely.STRtree + Dynamic Virtual Splitting trên overlay tách biệt, sạch crow-flies).
2. Corridor Bounding Subgraph (nx.subgraph_view + fallback an toàn) & A* admissible (nx.astar_path).
3. Mô hình Địa hình 3D DEM uốn lượn theo đường cong thật (origin = (0, 0), không còn y hằng số -110 / +120).
"""

import json
import os
from pathlib import Path
import shutil
import sys
import time
import urllib.request

import networkx as nx
import pytest

from src.deterministic.pathfinder import FloodAwarePathfinder
from src.deterministic.route_verifier import verify_selected_edges
from src.deterministic.spatial_utils import SpatialService
from src.schemas.pipeline_schemas import RainLevel, RouteStatus, VehicleType
from src.ui.charts import _build_3d_terrain_surface_figure


def _copy_real_db_and_clear_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sao chép CSDL flood_route.db vào tmp_path theo quy tắc sandbox tests/conftest.py."""
    source_db = Path(__file__).resolve().parents[1] / "data" / "processed" / "flood_route.db"
    test_db = tmp_path / "flood_route.db"
    shutil.copyfile(source_db, test_db)
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(test_db))
    for cache_attr in (
        "_SQLITE_STREET_CACHE",
        "_SQLITE_EXACT_MAP",
        "_SQLITE_ROAD_NAME_IDS_CACHE",
        "_SQLITE_ALLEY_ANCHORS_CACHE",
        "_SQLITE_PLACES_CACHE",
        "_SQLITE_BACKBONE_CACHE",
        "_SQLITE_ROAD_GEOM_CACHE",
    ):
        getattr(SpatialService, cache_attr).clear()
    return test_db


# =====================================================================
# 1. SNAP-TO-EDGE + TÁCH CẠNH ĐỘNG + XÁC THỰC ROUTE STATUS
# =====================================================================


def test_mid_edge_virtual_split_preserves_length_risk_and_verification() -> None:
    """
    Điểm xuất phát giữa 1 cạnh dài 1000m tách đôi đúng 2 đoạn có tổng chiều dài = 1000m,
    giữ nguyên risk_score/sink_depth_m/water_depth_m/sub_edge_id để verify_selected_edges()
    trả đúng meets_threshold / reference_only (không bị UNKNOWN_DEPTH), đồng thời self.graph sạch 100%.
    """
    g = nx.DiGraph()
    g.add_node("U", y=10.74000, x=106.70000)
    g.add_node("V", y=10.74000, x=106.70900)
    g.add_edge(
        "U",
        "V",
        sub_edge_id="EDGE_NVL_1000",
        length_m=1000.0,
        risk_score=0.35,
        sink_depth_m=0.20,
        water_depth_m=0.10,
        elevation_m=2.35,
        name="Đại lộ Nguyễn Văn Linh",
        geometry="LINESTRING (106.70000 10.74000, 106.70900 10.74000)",
        oneway=True,
    )

    pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    orig_nodes_before = pf.graph.number_of_nodes()
    orig_edges_before = pf.graph.number_of_edges()

    # Điểm chiếu 25m phía Bắc lệch giữa cạnh (tỷ lệ ~0.40) -> không được nối thẳng chim bay xuyên nhà
    mid_offroad_origin = (10.74022, 106.70360)
    seg1, seg2, snap_xy, ratio = pf.split_edge_at_point("U", "V", mid_offroad_origin)

    assert 0.35 <= ratio <= 0.45
    assert snap_xy[0] == pytest.approx(10.74000, abs=1e-5)
    assert seg1["length_m"] + seg2["length_m"] == pytest.approx(1000.0, abs=1e-4)
    assert seg1["risk_score"] == pytest.approx(0.35)
    assert seg2["risk_score"] == pytest.approx(0.35)
    assert seg1["sink_depth_m"] == pytest.approx(0.20)
    assert seg2["water_depth_m"] == pytest.approx(0.10)
    assert seg1["sub_edge_id"] == "EDGE_NVL_1000__split_a"
    assert seg2["sub_edge_id"] == "EDGE_NVL_1000__split_b"

    # Kiểm thử định tuyến thực sự từ điểm giữa cạnh (lệch lề 25m) tới điểm cuối V
    res_safe = pf.compute_routes(
        origin_coords=mid_offroad_origin,
        dest_coords=(10.74000, 106.70900),
        rain_level=RainLevel.MEDIUM,
        vehicle_type=VehicleType.SCOOTER,
    )
    assert pf.graph.number_of_nodes() == orig_nodes_before
    assert pf.graph.number_of_edges() == orig_edges_before
    assert pf.VIRTUAL_ORIGIN not in pf.graph and pf.VIRTUAL_DEST not in pf.graph
    assert res_safe.data_provenance_summary["snap_mode"] == "strtree_virtual_split"
    assert res_safe.route_status is RouteStatus.MEETS_THRESHOLD
    assert res_safe.shortest_path.total_length_m == pytest.approx(600.0, abs=5.0)
    # Tuyệt đối không chèn điểm chim bay lệch tim đường vào coordinates chính
    assert all(abs(lat - 10.74000) < 1e-4 for lat, _ in res_safe.flood_aware_path.coordinates)
    ver = res_safe.data_provenance_summary["route_verification"]
    assert ver["connected"] is True
    assert all(not chk.startswith("UNKNOWN_DEPTH") for chk in ver["failed_checks"])
    assert any(edge.get("key") == "EDGE_NVL_1000__split_b" for edge in ver["selected_edges"])

    # Khi mực nước trên cạnh vượt gầm xe tay ga (0.30m > 0.15m) -> RELAXED_FALLBACK & reference_only
    pf.graph["U"]["V"]["water_depth_m"] = 0.30
    res_flooded = pf.compute_routes(
        origin_coords=mid_offroad_origin,
        dest_coords=(10.74000, 106.70900),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    assert res_flooded.route_status is RouteStatus.REFERENCE_ONLY
    assert res_flooded.data_provenance_summary["pruning_status"] == "RELAXED_FALLBACK"
    assert res_flooded.flood_aware_path.turn_by_turn_steps == []

    # Kiểm chứng trực tiếp verify_selected_edges với chuỗi phân đoạn cắt
    direct_ver = verify_selected_edges(
        [
            {"u": "U", "v": "__V_SNAP__", "key": seg1["sub_edge_id"], "water_depth_m": seg1["water_depth_m"]},
            {"u": "__V_SNAP__", "v": "V", "key": seg2["sub_edge_id"], "water_depth_m": seg2["water_depth_m"]},
        ],
        clearance_m=0.15,
    )
    assert direct_ver["route_status"] == "meets_threshold"


def test_dual_carriageway_top4_selects_correct_travel_lane_without_uturn() -> None:
    """
    Đường đôi có 2 làn một chiều ngược hướng nhau (Làn Đông đi Đông, Làn Tây đi Tây cách 18m):
    Xuất phát sát tim đường giữa (gần làn đi Đông hơn nhưng đích nằm về hướng Tây) phải bắt vào đúng
    làn thuận chiều Tây thay vì đi ngược hướng tới cuối đại lộ mới quay đầu.
    """
    g = nx.DiGraph()
    # Làn hướng Đông (trên Bắc một chút): W_E -> M_E -> E_E
    g.add_node("W_E", y=10.74005, x=106.69000)
    g.add_node("M_E", y=10.74005, x=106.69500)
    g.add_node("E_E", y=10.74005, x=106.70000)
    # Làn hướng Tây (cách ~18m về Nam): E_W -> M_W -> W_W
    g.add_node("E_W", y=10.73988, x=106.70000)
    g.add_node("M_W", y=10.73988, x=106.69500)
    g.add_node("W_W", y=10.73988, x=106.69000)

    for u, v, d_name in [
        ("W_E", "M_E", "Nguyễn Văn Linh Làn Đông"),
        ("M_E", "E_E", "Nguyễn Văn Linh Làn Đông"),
        ("E_W", "M_W", "Nguyễn Văn Linh Làn Tây"),
        ("M_W", "W_W", "Nguyễn Văn Linh Làn Tây"),
    ]:
        g.add_edge(u, v, length_m=550.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, oneway=True, name=d_name)
    # Khúc quay đầu chữ U rất xa ở đầu Đông (nếu bắt nhầm làn Đông sẽ bị cộng thêm > 1100m vòng ngược)
    g.add_edge("E_E", "E_W", length_m=40.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, oneway=True, name="Chỗ quay đầu")
    g.add_edge("W_W", "W_E", length_m=40.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, oneway=True, name="Chỗ quay đầu")

    pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    # Điểm xuất phát ở giữa tim (hơi lệch gần Làn Đông 7m, cách Làn Tây 12m), đích ở giữa Làn Tây phía Tây
    orig = (10.73999, 106.69750)
    dest = (10.73988, 106.69250)

    cands = pf._find_snap_candidate_edges(orig, max_radius_m=80.0, top_k=4)
    assert len(cands) >= 2
    assert any("Làn Tây" in c["edge_data"]["name"] for c in cands)

    res = pf.compute_routes(orig, dest, rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.SCOOTER)
    steps_txt = " ".join(res.flood_aware_path.turn_by_turn_steps)
    assert "Làn Tây" in steps_txt
    assert "Làn Đông" not in steps_txt
    assert all(lat <= 10.73990 for lat, _ in res.flood_aware_path.coordinates)
    assert res.flood_aware_path.total_length_m == pytest.approx(550.0, abs=15.0)
    assert res.route_status is RouteStatus.MEETS_THRESHOLD


def test_multigraph_and_undirected_overlay_and_strtree_rebuild() -> None:
    """Hỗ trợ MultiDiGraph, đồ thị vô hướng Graph, điểm ngoài 80m fallback và xây lại STRtree khi dọn RAM."""
    ug = nx.Graph()
    ug.add_node("A", y=10.74000, x=106.70000)
    ug.add_node("B", y=10.74000, x=106.70600)
    ug.add_edge("A", "B", length_m=660.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, name="Đường 2 chiều")

    pf_u = FloodAwarePathfinder(graph=ug, enable_edge_splitting=False, optimize_ram=False)
    # Đi ngược chiều từ điểm 70% về điểm 20% trên đồ thị vô hướng
    res_rev = pf_u.compute_routes((10.74000, 106.70420), (10.74000, 106.70120), rain_level=RainLevel.NONE)
    assert res_rev.shortest_path.total_length_m == pytest.approx(330.0, abs=10.0)
    assert res_rev.route_status is RouteStatus.MEETS_THRESHOLD

    # Dọn RAM xóa geometry vẫn xây lại STRtree bằng 2 đầu nút an toàn
    pf_u.optimize_graph_memory(keep_geometry=False)
    assert pf_u._edge_strtree_graph_id == id(pf_u.graph)

    # Điểm cách > 80m rơi về fallback find_nearest_node
    assert pf_u._find_snap_candidate_edges((10.74300, 106.70000), max_radius_m=80.0) == []

    # MultiDiGraph với 2 cạnh song song
    mg = nx.MultiDiGraph()
    mg.add_node("X", y=10.74000, x=106.70000)
    mg.add_node("Y", y=10.74000, x=106.70500)
    mg.add_edge("X", "Y", key=0, length_m=550.0, risk_score=0.10, sink_depth_m=0.10, water_depth_m=0.05, name="Cầu chính")
    mg.add_edge("X", "Y", key=1, length_m=700.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.02, name="Đường song hành")
    pf_m = FloodAwarePathfinder(graph=mg, enable_edge_splitting=False, optimize_ram=False)
    res_m = pf_m.compute_routes((10.74000, 106.70050), (10.74000, 106.70450), rain_level=RainLevel.MEDIUM)
    assert res_m.shortest_path.total_length_m == pytest.approx(440.0, abs=10.0)
    assert res_m.route_status is RouteStatus.MEETS_THRESHOLD


# =====================================================================
# 2. CORRIDOR CLIPPING + A* + BENCHMARK ĐỘ TRỄ SQLITE < 80ms
# =====================================================================


def test_corridor_clipping_and_full_graph_fallback_with_astar() -> None:
    """
    Corridor Bounding Subgraph lọc trong biên đệm max(1200m, 0.40 * d),
    và tự động fallback ra toàn bộ self.graph khi nhánh nối vòng nằm ngoài hành lang.
    """
    g = nx.DiGraph()
    # Tạo > 510 nút trong lưới giả lập để kích hoạt chế độ corridor clipping đồ thị lớn
    for idx in range(520):
        g.add_node(f"PAD_{idx}", y=10.7300 + (idx % 20) * 0.0005, x=106.6900 + (idx // 20) * 0.0005)
    g.add_node("O", y=10.7400, x=106.7000)
    g.add_node("D", y=10.7400, x=106.7090)
    # Điểm nối vòng nằm rất xa về phía Bắc (~3500m, vượt quá margin 1200m)
    g.add_node("DETOUR_FAR", y=10.7720, x=106.7045)

    g.add_edge("O", "DETOUR_FAR", length_m=3800.0, effective_length_m=3800.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, name="Vành đai xa")
    g.add_edge("DETOUR_FAR", "D", length_m=3800.0, effective_length_m=3800.0, risk_score=0.05, sink_depth_m=0.05, water_depth_m=0.01, name="Vành đai xa")

    pf = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    corridor_view = pf._build_corridor_subgraph_view(g, (10.7400, 106.7000), (10.7400, 106.7090))
    assert "O" in corridor_view and "D" in corridor_view
    assert "DETOUR_FAR" not in corridor_view

    # Pass 1 trên corridor bị cụt -> tự động fallback ra full self.graph
    res = pf.compute_routes((10.7400, 106.7000), (10.7400, 106.7090), rain_level=RainLevel.NONE)
    assert res.shortest_path.total_length_m == pytest.approx(7600.0, abs=10.0)
    assert res.data_provenance_summary["corridor_clipping"] == "False"

    # Khi nhánh ngắn trong hành lang bị ngập vượt gầm xe -> Pass 2 pruned fallback ra DETOUR_FAR ngoài hành lang
    g.add_edge("O", "D", length_m=1000.0, effective_length_m=1000.0, risk_score=0.80, sink_depth_m=1.20, water_depth_m=0.45, name="Đường ngập")
    pf2 = FloodAwarePathfinder(graph=g, enable_edge_splitting=False, optimize_ram=False)
    res2 = pf2.compute_routes((10.7400, 106.7000), (10.7400, 106.7090), rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER)
    assert res2.shortest_path.total_length_m == pytest.approx(1000.0, abs=10.0)
    assert res2.flood_aware_path.total_length_m == pytest.approx(7600.0, abs=10.0)
    assert res2.data_provenance_summary["pruning_status"] == "STRICT_PRUNED"
    assert res2.data_provenance_summary["corridor_clipping"] == "False"


def test_sqlite_111_nvl_to_165_tqb_and_astar_optimality_under_80ms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Kiểm chứng trên đồ thị SQLite thật:
    - Ca 111 Nguyễn Văn Linh -> 165 Tạ Quang Bửu chạy < 120ms, bám tim đường từ p_snap, không vòng hẻm C13.
    - Độ trễ trung bình nhiều cặp tuyến trên SQLite < 80ms và A* khớp 100% tối ưu Dijkstra.
    """
    test_db = _copy_real_db_and_clear_caches(tmp_path, monkeypatch)
    db_key = str(test_db)
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)
    try:
        pf = FloodAwarePathfinder._get_sqlite_detail_pathfinder(db_key)
        assert pf is not None

        # 1. Ca trọng điểm 111 Nguyễn Văn Linh -> 165 Tạ Quang Bửu
        o_nvl = SpatialService.geocode_offline_with_metadata("111 Nguyễn Văn Linh")
        d_tqb = SpatialService.geocode_offline_with_metadata("165 Tạ Quang Bửu")
        assert o_nvl is not None and d_tqb is not None

        # Khởi động cache + đo trung bình
        import gc
        pf.compute_routes(o_nvl.coords, d_tqb.coords, rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.SCOOTER)
        gc.collect()
        lat_nvl = []
        res_nvl = None
        for _ in range(5):
            t0 = time.perf_counter()
            res_nvl = pf.compute_routes(
                o_nvl.coords, d_tqb.coords, rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.SCOOTER
            )
            lat_nvl.append((time.perf_counter() - t0) * 1000.0)
        avg_nvl_ms = sum(lat_nvl) / len(lat_nvl)

        under_coverage = sys.gettrace() is not None or bool(os.environ.get("COVERAGE_FILE"))
        assert res_nvl is not None
        if not under_coverage:
            assert avg_nvl_ms < 120.0
        assert res_nvl.data_provenance_summary["snap_mode"] == "strtree_virtual_split"
        assert res_nvl.data_provenance_summary["corridor_clipping"] == "True"
        assert res_nvl.route_status is RouteStatus.MEETS_THRESHOLD
        steps_nvl = " ".join(res_nvl.flood_aware_path.turn_by_turn_steps)
        assert steps_nvl.startswith("1.")
        assert "Nguyễn Văn Linh" in steps_nvl
        assert "C13" not in steps_nvl
        # Kiểm tra không có bước nhảy chim bay > 200m nào dọc tọa độ tuyến
        coords = res_nvl.flood_aware_path.coordinates
        assert all(
            SpatialService.haversine_distance_m(a, b) <= 150.0 for a, b in zip(coords, coords[1:])
        )

        # 2. Benchmark đa cặp tuyến thực tế: độ trễ trung bình < 80ms và khớp Dijkstra (ASTAR_HEURISTIC_SCALE=0)
        bench_pairs = [
            ("111 Nguyễn Văn Linh", "165 Tạ Quang Bửu"),
            ("357 Đường Hưng Phú, Quận 8", "1436B Phạm Thế Hiển, Quận 8"),
            ("Lotte Mart Quận 7", "ĐH RMIT"),
            ("15 Trần Xuân Soạn, Quận 7", "800 Trần Xuân Soạn, Quận 7"),
        ]
        all_ms = []
        for oq, dq in bench_pairs:
            oc = SpatialService.geocode_offline(oq)
            dc = SpatialService.geocode_offline(dq)
            assert oc is not None and dc is not None
            t0 = time.perf_counter()
            r_astar = pf.compute_routes(oc, dc, rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER)
            all_ms.append((time.perf_counter() - t0) * 1000.0)

            monkeypatch.setattr(pf, "ASTAR_HEURISTIC_SCALE", 0.0)
            r_dijk = pf.compute_routes(oc, dc, rain_level=RainLevel.HEAVY, vehicle_type=VehicleType.SCOOTER)
            monkeypatch.setattr(pf, "ASTAR_HEURISTIC_SCALE", 0.98)

            assert r_astar.shortest_path.total_length_m == pytest.approx(r_dijk.shortest_path.total_length_m)
            assert r_astar.flood_aware_path.total_length_m == pytest.approx(r_dijk.flood_aware_path.total_length_m)
        if not under_coverage:
            assert (sum(all_ms) / len(all_ms)) < 80.0

        # 3. Kiểm chứng tuyến từ Quận 8 / Trung Sơn (Đường số 9A) đi ĐH RMIT trên đại lộ đôi Nguyễn Văn Linh:
        # Không dừng ở làn đối diện phía Nam (lat ~ 10.72825), mà phải chạy lên qua điểm quay đầu (lon > 106.6955)
        # và đánh vòng lại về đúng cổng Bắc ĐH RMIT (10.728704, 106.694347).
        oc_q8 = SpatialService.geocode_offline("Đường Dương Bá Trạc, Quận 8")
        dc_rmit = SpatialService.geocode_offline("ĐH RMIT")
        assert oc_q8 is not None and dc_rmit is not None
        res_rmit = pf.compute_routes(oc_q8, dc_rmit, rain_level=RainLevel.NONE, vehicle_type=VehicleType.CAR)
        rmit_coords = res_rmit.flood_aware_path.coordinates
        assert res_rmit.route_status is RouteStatus.MEETS_THRESHOLD
        assert rmit_coords[-1][0] == pytest.approx(10.728704, abs=1e-4)
        assert rmit_coords[-1][1] == pytest.approx(10.728704 and 106.694347, abs=1e-4)
        assert max(c[1] for c in rmit_coords[-15:]) > 106.6955
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(db_key, None)


# =====================================================================
# 3. ĐỒ THỊ ĐỊA HÌNH 3D THEO ĐƯỜNG CONG THẬT & GỐC (0, 0) TẠI ORIGIN
# =====================================================================


def test_3d_terrain_figure_origin_zero_and_true_curve_no_constant_y() -> None:
    """
    _build_3d_terrain_surface_figure() phải đặt origin tại (0, 0) trong hệ (East_m, North_m)
    và uốn lượn theo đúng hình học chữ L/S của tuyến, tuyệt đối không ép s_y=-110 / f_y=+120.
    """
    pf = FloodAwarePathfinder(enable_edge_splitting=True)
    comp = pf.compute_routes(
        origin_coords=(10.746123, 106.701978),
        dest_coords=(10.728704, 106.694347),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    fig = _build_3d_terrain_surface_figure(comp, "Cầu Kênh Tẻ", "RMIT")

    short_trace = next(t for t in fig.data if t.name == "🔴 Tuyến ngắn (Ngập)")
    safe_trace = next(t for t in fig.data if t.name == "🟢 Tuyến an toàn")

    assert float(safe_trace.x[0]) == pytest.approx(0.0, abs=1e-3)
    assert float(safe_trace.y[0]) == pytest.approx(0.0, abs=1e-3)
    assert set(round(float(y), 1) for y in short_trace.y) != {-110.0}
    assert set(round(float(y), 1) for y in safe_trace.y) != {120.0}
    assert len({round(float(y), 1) for y in short_trace.y}) > 5
    assert len({round(float(y), 1) for y in safe_trace.y}) > 5


def test_saigon_wonderland_and_random_non_fixed_places_geocoding() -> None:
    """
    Kiểm chứng:
    1. 'Công viên saigonWonderland' và 'Công viên Saigon Wonderland' định vị đúng về Đại lộ Nguyễn Văn Linh
       (10.72875, 106.7115), tuyệt đối không bị cắt nhầm hậu tố 'Saigon' thành 'cong vien' rồi nhảy sang
       Công viên Hồ Bán Nguyệt.
    2. Địa điểm lạ kèm tên Quận/Huyện không bị khớp nhầm về tâm hành chính Quận 7 / Quận 8 / Nhà Bè.
    """
    for q in ("Công viên saigonWonderland", "Công viên Saigon Wonderland", "Công viên Sài Gòn Wonderland"):
        res = SpatialService.geocode_offline_with_metadata(q)
        assert res is not None
        assert res.matched_name != "cong vien ho ban nguyet"
        assert res.coords == pytest.approx((10.72875, 106.7115), abs=1e-4)

    res_ssr = SpatialService.geocode_offline_with_metadata("Chung cư Saigon South Residences")
    assert res_ssr is not None
    assert res_ssr.matched_name != "chung cu hoang anh thanh binh"
    assert res_ssr.coords == pytest.approx((10.720704, 106.70364), abs=1e-4)

    # Địa danh hoàn toàn lạ kèm ', Quận 7' phải trả về None ở tầng offline (để chuyển sang Nominatim/ArcGIS),
    # không được bắt nhầm vào tâm 'quan 7'
    assert SpatialService.geocode_offline_with_metadata("Quán Cà Phê Ảo Không Tồn Tại XYZ, Quận 7") is None


def test_geocode_nominatim_and_arcgis_bounded_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Kiểm thử offline nhánh dự phòng Nominatim + ArcGIS World Geocoder giới hạn Nam Sài Gòn
    (mock urllib.request.urlopen): chấp nhận kết quả cụ thể trong khung Q7/Q8/Nhà Bè, dùng cache
    ở lần gọi lặp và loại bỏ kết quả chung chung cỡ thành phố/quận.
    """
    monkeypatch.setattr(SpatialService, "_NOMINATIM_CACHE", {})
    calls: list[str] = []

    class _FakeResponse:
        def __init__(self, payload: object) -> None:
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> "_FakeResponse":
            return self

        def __exit__(self, exc_type, exc, tb) -> bool:
            return False

    def _fake_urlopen(req, timeout: float = 2.5):
        del timeout
        url = req.full_url
        calls.append(url)
        if "nominatim.openstreetmap.org" in url:
            if "Dia+Diem+Chung+Chung" in url:
                raise OSError("network disabled in unit test")
            return _FakeResponse([])
        if "geocode.arcgis.com" in url:
            if "Dia+Diem+Chung+Chung" in url:
                return _FakeResponse(
                    {
                        "candidates": [
                            {
                                "address": "Hồ Chí Minh",
                                "score": 85.0,
                                "location": {"y": 10.72, "x": 106.72},
                            }
                        ]
                    }
                )
            return _FakeResponse(
                {
                    "candidates": [
                        {
                            "address": "Long Hoa Cổ Tự",
                            "score": 88.0,
                            "location": {"y": 10.717753, "x": 106.735645},
                        }
                    ]
                }
            )
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    # Ca 1: Nominatim rỗng -> ArcGIS trả về địa danh hợp lệ & cache lần 2 không gọi lại urlopen
    coords_ok = SpatialService._geocode_nominatim_bounded("Chùa Long Hoa Mới")
    assert coords_ok == pytest.approx((10.717753, 106.735645), abs=1e-6)
    calls_after_first = len(calls)
    assert calls_after_first == 2
    assert SpatialService._geocode_nominatim_bounded("Chùa Long Hoa Mới") == coords_ok
    assert len(calls) == calls_after_first

    # Ca 2: Nominatim lỗi kết nối & ArcGIS trả về tâm 'Hồ Chí Minh' -> bị lọc loại, trả None
    assert SpatialService._geocode_nominatim_bounded("Dia Diem Chung Chung") is None

    # Ca 3: Truy vấn địa danh ảo không khớp token đặc trưng -> bị lọc loại, trả None
    assert SpatialService._geocode_nominatim_bounded("Quán Cà Phê Ảo Không Tồn Tại XYZ, Quận 7") is None

    # Ca 4: Chuỗi ngắn < 3 ký tự -> trả None ngay không gọi mạng
    calls_before_short = len(calls)
    assert SpatialService._geocode_nominatim_bounded("ab") is None
    assert len(calls) == calls_before_short


def test_routing_edge_cases_and_bugfixes() -> None:
    """
    Kiểm thử hồi quy toàn bộ 6 ca biên & lỗ hổng thuật toán đã vá:
    1. Origin == Dest (trùng tọa độ / trùng ratio / đồ thị 1 nút) không crash ValidationError (total_length_m >= 1.0).
    2. Bẫy khóa cứng p_snap_o: Khi điểm xuất phát gần cạnh ngập rủi ro cao (R=0.90, depth=0.14m) hơn cạnh khô
       song song cách 25m (R=0.05, depth=0.02m), Pass 2 tự mở khóa về VIRTUAL_ORIGIN để chọn đường khô.
    3. Đồng bộ mốc triều [1.35m, 1.40m) giữa pathfinder.estimate_edge_water_depth_m và route_verifier.estimate_water_depth,
       đồng thời get_pruned_graph_view() gán _last_pruned_view.
    4. Đồ thị 0 nút ném NetworkXNoPath gọn gàng; đồ thị 1 nút không lỗi 'Target None is not in G'.
    5. Đồng bộ EWMA phản hồi cộng đồng từ đồ thị hành lang sang _SQLITE_DETAIL_PATHFINDER_CACHE.
    """
    from src.deterministic.route_verifier import estimate_water_depth

    pf = FloodAwarePathfinder(enable_edge_splitting=True)

    # 1. Origin == Dest trên đồ thị thật (Snap-to-Edge trùng điểm)
    p_lotte = (10.740864, 106.701164)
    res_same = pf.compute_routes(p_lotte, p_lotte, rain_level=RainLevel.MEDIUM, vehicle_type=VehicleType.SCOOTER)
    assert res_same.route_status is RouteStatus.MEETS_THRESHOLD
    assert res_same.shortest_path.total_length_m >= 1.0
    assert res_same.flood_aware_path.total_length_m >= 1.0
    assert len(res_same.flood_aware_path.coordinates) >= 2
    assert len(res_same.flood_aware_path.elevation_profile) >= 1
    assert len(res_same.flood_aware_path.turn_by_turn_steps) >= 1

    # 2. Bẫy khóa cứng p_snap_o trên hai đường song song (đường ngập gần 5m vs đường khô cách 25m)
    g_trap = nx.DiGraph()
    g_trap.add_node("A1", y=10.73000, x=106.70000)
    g_trap.add_node("B1", y=10.73000, x=106.70500)
    g_trap.add_node("A2", y=10.73025, x=106.70000)
    g_trap.add_node("B2", y=10.73025, x=106.70500)
    g_trap.add_edge(
        "A1",
        "B1",
        sub_edge_id="flooded_near",
        name="Đường Ngập Gần",
        length_m=550.0,
        effective_length_m=550.0,
        risk_score=0.90,
        sink_depth_m=0.35,
        water_depth_m=0.14,
        geometry="LINESTRING (106.70000 10.73000, 106.70500 10.73000)",
    )
    g_trap.add_edge(
        "A2",
        "B2",
        sub_edge_id="dry_parallel",
        name="Đường Khô Song Song",
        length_m=555.0,
        effective_length_m=555.0,
        risk_score=0.05,
        sink_depth_m=0.02,
        water_depth_m=0.02,
        geometry="LINESTRING (106.70000 10.73025, 106.70500 10.73025)",
    )
    pf_trap = FloodAwarePathfinder(graph=g_trap, enable_edge_splitting=False)
    res_trap = pf_trap.compute_routes(
        origin_coords=(10.73004, 106.70100),
        dest_coords=(10.73004, 106.70400),
        rain_level=RainLevel.HEAVY,
        vehicle_type=VehicleType.SCOOTER,
    )
    assert res_trap.shortest_path.average_risk_score >= 0.85
    assert res_trap.flood_aware_path.average_risk_score <= 0.10
    assert res_trap.risk_reduction_percent >= 80.0

    # 3. Đồng bộ mốc triều [1.35m, 1.40m) và _last_pruned_view
    sample_edge = {"sink_depth_m": 0.20, "risk_score": 0.40}
    d_pf = pf.estimate_edge_water_depth_m(sample_edge, RainLevel.NONE, tide_level=1.38)
    d_rv = estimate_water_depth(sample_edge, 0.0, 1.38)
    assert d_pf == pytest.approx(0.015, abs=1e-4)
    assert d_pf == pytest.approx(d_rv, abs=1e-4)
    pruned_view = pf.get_pruned_graph_view(RainLevel.NONE, VehicleType.SCOOTER, tide_level=1.38)
    assert pf._last_pruned_view is pruned_view

    # 4. Đồ thị 1 nút và đồ thị 0 nút
    g_one = nx.DiGraph()
    g_one.add_node("ONLY_1", y=10.73000, x=106.70000)
    pf_one = FloodAwarePathfinder(graph=g_one, enable_edge_splitting=False)
    assert pf_one.find_nearest_node((10.73, 106.70), exclude_node="ONLY_1") == "ONLY_1"
    res_one = pf_one.compute_routes((10.73000, 106.70000), (10.73100, 106.70100))
    assert res_one.shortest_path.total_length_m >= 1.0
    assert res_one.route_status is RouteStatus.MEETS_THRESHOLD

    g_zero = nx.DiGraph()
    pf_zero = FloodAwarePathfinder(graph=g_zero, enable_edge_splitting=False)
    assert pf_zero.find_nearest_node((10.73, 106.70)) == ""
    with pytest.raises(nx.NetworkXNoPath):
        pf_zero.compute_routes((10.73000, 106.70000), (10.73100, 106.70100))

    # 5. Đồng bộ EWMA phản hồi cộng đồng sang _SQLITE_DETAIL_PATHFINDER_CACHE
    pf._is_corridor_graph = True
    g_detail_mock = nx.DiGraph()
    g_detail_mock.add_node("D1", y=10.7400, x=106.7010)
    g_detail_mock.add_node("D2", y=10.7410, x=106.7012)
    g_detail_mock.add_edge(
        "D1",
        "D2",
        sub_edge_id="detail_nht_1",
        name="Đường Nguyễn Hữu Thọ",
        length_m=120.0,
        risk_score=0.10,
        sink_depth_m=0.10,
        geometry="LINESTRING (106.7010 10.7400, 106.7012 10.7410)",
    )
    pf_detail_mock = FloodAwarePathfinder(graph=g_detail_mock, enable_edge_splitting=False)
    cache_key = "__test_ewma_sync__"
    FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE[cache_key] = pf_detail_mock
    try:
        updated_cnt = pf.apply_community_feedback_to_graph(
            location_or_road_name="Nguyễn Hữu Thọ",
            reported_status="deep",
            water_depth_cm=45.0,
        )
        assert updated_cnt > 0
        assert pf_detail_mock.graph["D1"]["D2"]["risk_score"] > 0.10
        assert pf_detail_mock.graph["D1"]["D2"]["water_depth_m"] > 0.15

        pt_updated = pf.apply_community_feedback_at_point(
            road_name="Đường Nguyễn Hữu Thọ",
            latitude=10.7405,
            longitude=106.7011,
            reported_status="dry",
            water_depth_cm=0.0,
        )
        assert pt_updated >= 1
        assert pf_detail_mock.graph["D1"]["D2"]["water_depth_m"] < 0.15
    finally:
        FloodAwarePathfinder._SQLITE_DETAIL_PATHFINDER_CACHE.pop(cache_key, None)

    # 6. Ca biên làm tròn 0.15025m (> 0.15m), triều 1.38m phạt rủi ro khi Rain=NONE,
    #    _last_pruned_view không bị ghi đè bởi subgraph view, và guard tọa độ NaN/Inf.
    boundary_edge = {"sink_depth_m": 0.601, "risk_score": 0.70}
    assert pf.is_edge_passable_for_vehicle(boundary_edge, RainLevel.MEDIUM, VehicleType.SCOOTER) is False
    assert estimate_water_depth(boundary_edge, pf.RAIN_GAMMA_MAP[RainLevel.MEDIUM], None) > VehicleType.SCOOTER.safe_clearance_m

    g_bnd = nx.DiGraph()
    g_bnd.add_node("X", y=10.7420, x=106.7012)
    g_bnd.add_node("Y", y=10.7325, x=106.6992)
    g_bnd.add_node("Z", y=10.7380, x=106.6980)
    g_bnd.add_edge("X", "Y", length_m=1000.0, effective_length_m=1000.0, risk_score=0.80, sink_depth_m=0.601)
    g_bnd.add_edge("X", "Z", length_m=600.0, effective_length_m=600.0, risk_score=0.10, sink_depth_m=0.05)
    g_bnd.add_edge("Z", "Y", length_m=600.0, effective_length_m=600.0, risk_score=0.10, sink_depth_m=0.05)
    pf_bnd = FloodAwarePathfinder(graph=g_bnd, enable_edge_splitting=False)
    pv_bnd = pf_bnd.get_pruned_graph_view(RainLevel.MEDIUM, VehicleType.SCOOTER)
    assert not pv_bnd.has_edge("X", "Y")
    assert pf_bnd._last_pruned_view is pv_bnd

    sub_clip = g_bnd.subgraph(["X", "Z", "Y"])
    _ = pf_bnd.get_pruned_graph_view(RainLevel.MEDIUM, VehicleType.SCOOTER, base_graph=sub_clip)
    assert pf_bnd._last_pruned_view is pv_bnd

    r_tide138 = pf_bnd.compute_routes(
        (10.7420, 106.7012),
        (10.7325, 106.6992),
        rain_level=RainLevel.NONE,
        vehicle_type=VehicleType.SCOOTER,
        tide_level=1.38,
    )
    assert r_tide138.shortest_path.total_length_m == pytest.approx(1000.0, abs=1.0)
    assert r_tide138.flood_aware_path.total_length_m == pytest.approx(1200.0, abs=1.0)
    assert r_tide138.risk_reduction_percent >= 80.0

    with pytest.raises(ValueError, match="NaN/Inf"):
        pf_bnd.compute_routes((float("nan"), 106.70), (10.73, 106.70))
    with pytest.raises(ValueError, match="NaN/Inf"):
        pf_bnd.compute_routes((10.74, 106.70), (float("inf"), 106.70))


def test_clean_address_preserves_duong_surname_and_duong_so() -> None:
    """
    Kiểm thử hồi quy clean_address_query & extract_house_number_and_street:
    - Giữ nguyên họ 'Dương' (VD: 'Dương Quang Đông', '4 Dương Quang Đông', 'Đường Dương Quang Đông', 'Dương Bá Trạc').
    - Giữ nguyên 'Đường số X' và vẫn loại bỏ tiền tố 'đường' ở các đường thông thường.
    """
    from src.deterministic.spatial_utils import clean_address_query, extract_house_number_and_street

    assert clean_address_query("Dương Quang Đông") == "duong quang dong"
    assert clean_address_query("Đường Dương Quang Đông") == "duong quang dong"
    assert clean_address_query("4 Dương Quang Đông, Quận 8") == "duong quang dong"
    assert clean_address_query("4 Đường Dương Quang Đông, Quận 8") == "duong quang dong"
    assert clean_address_query("duong quang dong") == "duong quang dong"
    assert clean_address_query("Dương Bá Trạc, Quận 8") == "duong ba trac"
    assert clean_address_query("Đường Trần Xuân Soạn, Quận 7") == "tran xuan soan"
    assert clean_address_query("28 đường Phạm Thế Hiển") == "pham the hien"
    assert clean_address_query("Đường số 7, Quận 7") == "duong so 7"

    assert extract_house_number_and_street("4 duong quang dong")[:3] == ("4", 4, "duong quang dong")
    assert extract_house_number_and_street("4 Dương Quang Đông, Quận 8")[:3] == ("4", 4, "duong quang dong")
    assert extract_house_number_and_street("4 Đường Dương Quang Đông, Quận 8")[:3] == ("4", 4, "duong quang dong")



