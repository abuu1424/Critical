"""Kiểm thử phân loại & tô màu Vàng (<= gầm xe) / Đỏ (> gầm xe) trên toàn bộ tầng UI."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import streamlit as st

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RainLevel,
    RouteStatus,
    VehicleType,
)
from src.ui import flood_overview as fo
from src.ui.charts import build_ors_elevation_chart
from src.ui.maps import (
    FLOOD_COLOR_OVER_HEX,
    FLOOD_COLOR_UNDER_HEX,
    ROUTE_DRY_SHORT_HEX,
    ROUTE_SAFE_HEX,
    _thin_route_flood_points,
    flood_clearance_tier,
    render_2d_route_map,
    render_3d_map,
    render_flood_depth_scale_bar,
    segment_route_by_clearance,
)


def _sample_computation(route_status: RouteStatus = RouteStatus.MEETS_THRESHOLD) -> ComputationResult:
    """Tạo ComputationResult giả lập gồm 3 khúc trên tuyến ngắn nhất: khô -> dưới gầm xe (10cm) -> vượt gầm xe (26cm)."""
    short_profile = PathSegmentProfile(
        path_type="shortest",
        node_ids=[1, 2, 3, 4, 5],
        coordinates=[
            (10.7400, 106.6600),
            (10.7400, 106.6630),
            (10.7400, 106.6660),
            (10.7400, 106.6690),
            (10.7400, 106.6720),
        ],
        total_length_m=1200.0,
        average_risk_score=0.45,
        max_sink_depth_m=0.26,
        edge_water_depths_m=[0.0, 0.10, 0.12, 0.26],
        elevation_profile=[
            ElevationPoint(cumulative_distance_m=300.0, elevation_m=2.40, sink_depth_m=0.0),
            ElevationPoint(cumulative_distance_m=600.0, elevation_m=1.50, sink_depth_m=0.10),
            ElevationPoint(cumulative_distance_m=900.0, elevation_m=1.48, sink_depth_m=0.12),
            ElevationPoint(cumulative_distance_m=1200.0, elevation_m=1.34, sink_depth_m=0.26),
        ],
    )
    safe_depths = [0.0, 0.08, 0.22] if route_status == RouteStatus.REFERENCE_ONLY else [0.0, 0.08, 0.0]
    safe_sinks = [0.0, 0.08, 0.22] if route_status == RouteStatus.REFERENCE_ONLY else [0.0, 0.08, 0.0]
    safe_profile = PathSegmentProfile(
        path_type="flood_aware",
        node_ids=[1, 10, 11, 5],
        coordinates=[
            (10.7400, 106.6600),
            (10.7425, 106.6640),
            (10.7425, 106.6685),
            (10.7400, 106.6720),
        ],
        total_length_m=1450.0,
        average_risk_score=0.15,
        max_sink_depth_m=max(safe_sinks),
        edge_water_depths_m=safe_depths,
        elevation_profile=[
            ElevationPoint(cumulative_distance_m=480.0, elevation_m=1.90, sink_depth_m=safe_sinks[0]),
            ElevationPoint(cumulative_distance_m=960.0, elevation_m=1.52, sink_depth_m=safe_sinks[1]),
            ElevationPoint(cumulative_distance_m=1450.0, elevation_m=1.60 - safe_sinks[2], sink_depth_m=safe_sinks[2]),
        ],
    )
    return ComputationResult(
        route_status=route_status,
        shortest_path=short_profile,
        flood_aware_path=safe_profile,
        distance_overhead_m=250.0,
        distance_overhead_percent=20.8,
        risk_reduction_percent=66.7,
        data_provenance_summary={"rain_level_applied": "heavy", "effective_water_surface_m": 1.60},
    )


@pytest.mark.parametrize(
    ("depth_m", "clearance_m", "expected"),
    [
        (0.0, 0.15, "dry"),
        (0.005, 0.15, "dry"),
        (0.01, 0.15, "under"),
        (0.15, 0.15, "under"),
        (0.151, 0.15, "over"),
        (0.25, 0.25, "under"),
        (0.26, 0.25, "over"),
        (0.45, 0.45, "under"),
        (0.46, 0.45, "over"),
    ],
)
def test_flood_clearance_tier_boundaries(depth_m, clearance_m, expected):
    assert flood_clearance_tier(depth_m, clearance_m) == expected


def test_segment_route_by_clearance_merges_and_splits_by_vehicle():
    comp = _sample_computation()
    # Xe ga (15 cm): [0.0 -> dry, 0.10 & 0.12 -> merged into under, 0.26 -> over]
    segs_scooter = segment_route_by_clearance(comp.shortest_path, comp.shortest_path.edge_water_depths_m, 0.15)
    assert [s["tier"] for s in segs_scooter] == ["dry", "under", "over"]
    assert segs_scooter[1]["max_depth_cm"] == 12.0
    assert segs_scooter[2]["max_depth_cm"] == 26.0
    # Các đoạn nối liền mạch từ đầu tới cuối
    assert segs_scooter[0]["coords"][0] == pytest.approx(comp.shortest_path.coordinates[0], abs=1e-6)
    assert segs_scooter[-1]["coords"][-1] == pytest.approx(comp.shortest_path.coordinates[-1], abs=1e-6)

    # Ô tô (45 cm): toàn bộ đoạn ngập 10..26 cm đều nằm dưới ngưỡng gầm xe -> [dry, under]
    segs_car = segment_route_by_clearance(comp.shortest_path, comp.shortest_path.edge_water_depths_m, 0.45)
    assert [s["tier"] for s in segs_car] == ["dry", "under"]


def test_segment_route_handles_empty_elevation_profile():
    path = PathSegmentProfile(
        path_type="shortest",
        node_ids=[1, 2],
        coordinates=[(10.74, 106.66), (10.741, 106.661)],
        total_length_m=150.0,
        average_risk_score=0.2,
        max_sink_depth_m=0.12,
        edge_water_depths_m=[0.12],
        elevation_profile=[],
    )
    segs = segment_route_by_clearance(path, [0.12], 0.15)
    assert len(segs) == 1
    assert segs[0]["tier"] == "under"


def test_flood_overview_clearance_aware_colors():
    # Truyền clearance_cm=None vẫn giữ thang 4 màu cũ
    assert fo.depth_color(20.0) == "#C9A227"
    assert fo.depth_color(40.0) == "#DD7A2B"

    # Với clearance_cm: 20 cm là Đỏ cho Xe ga (15 cm), Vàng cho Xe số (25 cm) & Ô tô (45 cm)
    assert fo.depth_color(0.0, clearance_cm=15.0) == "#2F7EC1"
    assert fo.depth_color(15.0, clearance_cm=15.0) == FLOOD_COLOR_UNDER_HEX
    assert fo.depth_color(20.0, clearance_cm=15.0) == FLOOD_COLOR_OVER_HEX
    assert fo.depth_color(20.0, clearance_cm=25.0) == FLOOD_COLOR_UNDER_HEX
    assert fo.depth_color(20.0, clearance_cm=45.0) == FLOOD_COLOR_UNDER_HEX

    rec = SimpleNamespace(
        obs_id="OBS1",
        road_name="Đường Tạ Quang Bửu",
        segment_desc="Đoạn 20cm",
        lat=10.739,
        lon=106.675,
        impact_radius_m=150,
        typical_depth_cm=20.0,
        max_depth_cm=25.0,
        active_time_window="",
        recorded_period="2025",
        source_name="Test",
    )
    (pt_scooter,) = fo.history_points([rec], clearance_cm=15.0)
    (pt_car,) = fo.history_points([rec], clearance_cm=45.0)
    assert pt_scooter.color == FLOOD_COLOR_OVER_HEX
    assert pt_car.color == FLOOD_COLOR_UNDER_HEX

    now = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
    ts = (now - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    rows = [{"latitude": 10.74, "longitude": 106.67, "routing_eligible": 1, "timestamp": ts, "water_depth_cm": 20.0}]
    assert fo.report_points(rows, now=now, clearance_cm=15.0)[0].color == FLOOD_COLOR_OVER_HEX
    assert fo.report_points(rows, now=now, clearance_cm=45.0)[0].color == FLOOD_COLOR_UNDER_HEX


def test_render_2d_route_map_colors_segments_and_markers(monkeypatch):
    captured_html = []
    legend_calls = []
    monkeypatch.setattr("src.ui.maps.st_folium", None)
    monkeypatch.setattr("src.ui.maps.embed_html", lambda html_str, height, **kw: captured_html.append(html_str))
    monkeypatch.setattr(st, "markdown", lambda body, **kw: legend_calls.append(body))

    comp_ref = _sample_computation(RouteStatus.REFERENCE_ONLY)
    obs = [{
        "lat": 10.7405,
        "lon": 106.6650,
        "road_name": "Hậu Giang",
        "segment_desc": "Đoạn 22cm",
        "typical_depth_cm": 22.0,
        "max_depth_cm": 30.0,
    }]

    # 1. Xe ga (15 cm): tuyến ngắn nhất có cả Xám (khô), Vàng (10-12cm), Đỏ (26cm);
    # tuyến đề xuất có nền Xanh lá + lõi Vàng (8cm) + lõi Đỏ (22cm); obs 22cm -> Đỏ.
    render_2d_route_map(
        comp_ref,
        (10.7400, 106.6600),
        (10.7400, 106.6720),
        "A",
        "B",
        vehicle_type=VehicleType.SCOOTER,
        flood_observations=obs,
    )
    html_scooter = captured_html[-1]
    lower_scooter = html_scooter.lower()
    assert ROUTE_DRY_SHORT_HEX.lower() in lower_scooter
    assert FLOOD_COLOR_UNDER_HEX.lower() in lower_scooter
    assert FLOOD_COLOR_OVER_HEX.lower() in lower_scooter
    assert ROUTE_SAFE_HEX.lower() in lower_scooter
    # Tuyến xanh lá phải nằm SAU chấm ngập và lớp màu phụ (vẽ đè lên trên cùng)
    last_marker_idx = lower_scooter.rfind("l.circlemarker(")
    safe_green_idx = lower_scooter.rfind(ROUTE_SAFE_HEX.lower())
    assert last_marker_idx != -1 and safe_green_idx > last_marker_idx
    assert "15 cm" in legend_calls[-1]

    # 2. Ô tô (45 cm): cùng tuyến và obs 22cm, tất cả 8..26cm <= 45cm -> KHÔNG có phân đoạn/điểm ngập Đỏ,
    # toàn bộ đoạn ngập dùng Vàng (#EAB308). (Lưu ý icon cờ đích mặc định của folium vẫn có color red riêng).
    render_2d_route_map(
        comp_ref,
        (10.7400, 106.6600),
        (10.7400, 106.6720),
        "A",
        "B",
        vehicle_type=VehicleType.CAR,
        flood_observations=obs,
    )
    html_car = captured_html[-1]
    assert FLOOD_COLOR_UNDER_HEX.lower() in html_car.lower()
    assert FLOOD_COLOR_OVER_HEX.lower() not in html_car.lower()
    assert "45 cm" in legend_calls[-1]


def test_thin_route_flood_points_clusters_and_keeps_deepest():
    # 20 điểm cách nhau ~100m dọc trục kinh độ; lọc thưa ~320m phải giữ <= 8 điểm và giữ điểm sâu nhất mỗi cụm
    pts_pos = [(10.7400, 106.6600 + i * 0.0009, SimpleNamespace(elevation_m=1.40)) for i in range(20)]
    depths_m = [0.10 + (0.20 if i == 1 else 0.0) for i in range(20)]
    thinned = _thin_route_flood_points(pts_pos, depths_m, min_depth_m=0.05, min_spacing_m=320.0)
    assert 4 <= len(thinned) <= 8
    # Điểm đầu cụm 0 (0..300m) phải cập nhật sang điểm sâu 0.30m (i=1)
    assert thinned[0][3] == pytest.approx(0.30)


def test_render_3d_map_segments_and_scale_bar(monkeypatch):
    captured_decks = []
    legend_calls = []
    monkeypatch.setattr(st, "pydeck_chart", lambda deck, **kw: captured_decks.append(deck))
    monkeypatch.setattr(st, "markdown", lambda body, **kw: legend_calls.append(body))

    comp = _sample_computation(RouteStatus.MEETS_THRESHOLD)
    render_3d_map(
        comp,
        (10.7400, 106.6600),
        (10.7400, 106.6720),
        "A",
        "B",
        vehicle_type=VehicleType.SCOOTER,
    )
    deck = captured_decks[-1]
    path_layers = [lyr for lyr in deck.layers if lyr.type == "PathLayer"]
    # short_layer (đoạn dry/under/over), safe_underlay_layer (lót vàng 8cm bên dưới), safe_layer (xanh lá trên cùng)
    assert len(path_layers) == 3
    short_colors = [row["color"] for row in path_layers[0].data]
    assert [100, 116, 139, 175] in short_colors
    assert [234, 179, 8, 235] in short_colors
    assert [200, 56, 46, 235] in short_colors
    assert path_layers[1].data[0]["color"] == [234, 179, 8, 215]
    assert path_layers[2].data[0]["color"] == [22, 163, 74, 255]
    assert "15 cm" in legend_calls[-1]


def test_render_flood_depth_scale_bar_outputs_vehicle_limits(monkeypatch):
    out = []
    monkeypatch.setattr(st, "markdown", lambda body, **kw: out.append(body))
    render_flood_depth_scale_bar(VehicleType.SCOOTER)
    render_flood_depth_scale_bar(VehicleType.CAR)
    render_flood_depth_scale_bar(None)
    assert "Xe ga" in out[0] and "≤ 15 cm" in out[0] and "&gt; 15 cm" in out[0]
    assert "Ô tô" in out[1] and "≤ 45 cm" in out[1] and "&gt; 45 cm" in out[1]
    assert "Ngập dưới ngưỡng gầm xe" in out[2] and "Ngập vượt ngưỡng gầm xe" in out[2]


def test_elevation_chart_bottom_band_uses_yellow_and_red():
    comp = _sample_computation(RouteStatus.MEETS_THRESHOLD)
    comp.shortest_path.elevation_profile[1].elevation_m = 1.54
    comp.shortest_path.elevation_profile[2].elevation_m = 1.45
    fig = build_ors_elevation_chart(
        comp,
        VehicleType.SCOOTER,
        water_surface_m=1.66,
    )
    band_colors = {s.fillcolor for s in (fig.layout.shapes or []) if getattr(s, "type", "") == "rect"}
    # i=0 (2.40m -> khô #2F7EC1), i=1 (1.54m -> ngập 12cm <= 15cm -> Vàng #EAB308),
    # i=2 (1.45m -> ngập 21cm > 15cm -> Đỏ #C8382E)
    assert band_colors == {"#2F7EC1", FLOOD_COLOR_UNDER_HEX, FLOOD_COLOR_OVER_HEX}
