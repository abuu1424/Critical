"""
tests/test_clean_layout.py
Kiểm thử giao diện gọn `src/ui/clean_layout.py` (Phạm Thành Lâm):
thẻ kết quả, chú giải theo ngưỡng xe, bản đồ 2D, mặt cắt dọc và chạy toàn bộ app.py không lỗi.
"""

import os

import plotly.graph_objects as go
import pytest

from src.schemas.pipeline_schemas import (
    ComputationResult,
    ElevationPoint,
    PathSegmentProfile,
    RouteBranch,
    RoutingDecision,
    VehicleType,
)
from src.ui import clean_layout as cl


def _path(kind: str, length: float, elev: float, sinks: list, risk: float) -> PathSegmentProfile:
    step = length / len(sinks)
    return PathSegmentProfile(
        path_type=kind,
        node_ids=[1, 2, 3],
        coordinates=[(10.740, 106.700), (10.736, 106.699), (10.732, 106.699)],
        total_length_m=length,
        average_risk_score=risk,
        max_sink_depth_m=max(sinks),
        elevation_profile=[
            ElevationPoint(cumulative_distance_m=(i + 1) * step, elevation_m=elev, sink_depth_m=s)
            for i, s in enumerate(sinks)
        ],
        turn_by_turn_steps=["1. Đi thẳng"],
    )


@pytest.fixture
def computation() -> ComputationResult:
    short = _path("shortest", 850.0, 1.3, [0.0, 0.3, 1.2, 0.0], 0.85)
    safe = _path("flood_aware", 1480.0, 2.4, [0.0, 0.1, 0.0, 0.0], 0.05)
    return ComputationResult(
        shortest_path=short,
        flood_aware_path=safe,
        distance_overhead_m=630.0,
        distance_overhead_percent=74.1,
        risk_reduction_percent=94.1,
    )


def test_format_distance_vietnamese():
    assert cl.format_distance(850) == "850 m"
    assert cl.format_distance(1480) == "1,48 km"


def test_route_card_shows_both_routes_and_warning(computation):
    decision = RoutingDecision(
        branch=RouteBranch.WARN, reason_code="X", warning_messages=["Đi vòng xa <b>hơn</b>"]
    )
    html = cl.route_card_html(computation, decision, VehicleType.SCOOTER)
    assert "Tuyến an toàn" in html and "Tuyến ngắn nhất" in html
    assert "fa-card warn" in html and "Cảnh báo" in html
    assert "giảm 94%" in html
    assert "&lt;b&gt;hơn&lt;/b&gt;" in html  # văn bản từ backend luôn được escape
    assert 'class="over">120 cm' in html      # 120 cm vượt ngưỡng 15 cm của xe tay ga
    assert "ngưỡng 15 cm" in html


def test_route_card_same_route_has_single_row(computation):
    same = computation.model_copy(
        update={"flood_aware_path": computation.shortest_path, "distance_overhead_m": 0.0}
    )
    html = cl.route_card_html(same, None, VehicleType.CAR)
    assert html.count("<tr>") == 2  # 1 dòng tiêu đề + 1 dòng tuyến
    assert "cũng là tuyến an toàn" in html


@pytest.mark.parametrize(
    "branch, title",
    [
        (RouteBranch.CLARIFY, "Cần thêm thông tin"),
        (RouteBranch.REFUSE, "Ngoài phạm vi hỗ trợ"),
        (RouteBranch.REPORT, "Đã ghi nhận báo cáo ngập"),
    ],
)
def test_decision_card_titles(branch, title):
    d = RoutingDecision(branch=branch, reason_code="X", clarification_prompt="<i>Bạn ở đâu?</i>")
    html = cl.decision_card_html(d, "")
    assert title in html and "&lt;i&gt;" in html


@pytest.mark.parametrize("vehicle, limit", [(VehicleType.SCOOTER, 15), (VehicleType.MOTORBIKE, 25), (VehicleType.CAR, 45)])
def test_legend_uses_vehicle_threshold(vehicle, limit):
    html = cl.legend_html(cl.map_legend_items(vehicle))
    assert f"Ngập dưới {limit} cm" in html


def test_flood_spots_one_per_flooded_stretch(computation):
    spots = cl.flood_spots(computation.shortest_path)
    assert len(spots) == 1  # 0.3 m và 1.2 m liền nhau -> một đoạn ngập
    assert spots[0]["depth_cm"] == pytest.approx(120)
    safe_spots = cl.flood_spots(computation.flood_aware_path)
    assert len(safe_spots) == 1 and safe_spots[0]["depth_cm"] == pytest.approx(10)


def test_route_map_draws_two_routes(computation):
    m = cl.build_route_map_2d(computation, (10.741, 106.701), (10.732, 106.699), "A", "B", VehicleType.SCOOTER)
    html = cl.map_html(m)
    assert cl.SHORT in html and cl.SAFE in html
    assert "Đi: A" in html and "Đến: B" in html
    assert "openstreetmap" in html.lower()


def test_profile_figure(computation):
    fig = cl.build_profile_figure(computation, VehicleType.SCOOTER)
    assert isinstance(fig, go.Figure)
    names = [t.name for t in fig.data]
    assert "Tuyến ngắn nhất" in names and "Tuyến an toàn" in names
    assert fig.layout.hovermode == "x unified"
    assert any(s.line.dash == "dot" for s in fig.layout.shapes)  # vạch ngưỡng xe


def test_escape_markdown_dollars():
    assert cl.escape_markdown_dollars("$P_{short}$") == "\\$P_{short}\\$"


def test_app_runs_offline_with_clean_layout():
    """Chạy toàn bộ app.py ở chế độ offline (không gọi mạng) cho cả 4 chế độ hiển thị."""
    from streamlit.testing.v1 import AppTest

    app_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")
    for view in ["2D", "3D", "PROFILE", "TIDE"]:
        at = AppTest.from_file(app_path, default_timeout=120)
        at.session_state["force_offline_mode"] = True
        at.session_state["ui_view"] = view
        at.run()
        assert not at.exception, view
        assert any('class="fa-card' in m.value for m in at.markdown)
