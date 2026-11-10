"""Kiểm thử phần giao diện & trực quan hóa (Phạm Thành Lâm).

Chạy:  pytest tests/frontend -q
"""

from __future__ import annotations

import json
from datetime import time
from pathlib import Path

import folium
import plotly.graph_objects as go
import pytest

from src.frontend import backend_adapter, styles
from src.frontend.demo_data import (
    DEMO_SCENARIOS,
    demo_answer,
    demo_tide_level_m,
    find_places,
    strip_accents,
)
from src.frontend.elevation_profile import build_elevation_figure, water_level_m
from src.frontend.kpi import compute_kpis, detour_is_acceptable
from src.frontend.map_view import build_route_map, flood_hotspots
from src.frontend.view_models import (
    FeedbackLevel,
    ProfilePoint,
    RainLevel,
    RouterStatus,
    RouteView,
    UiRequest,
    Vehicle,
)


@pytest.fixture(autouse=True)
def _force_demo(monkeypatch):
    monkeypatch.setenv("FAR_FORCE_DEMO", "1")


def scenario(name: str):
    return demo_answer(UiRequest(**DEMO_SCENARIOS[name]))


def make_route(kind: str, depths_cm: list[float], length: float = 400.0, eta: float = 1.0, risk: float = 0.5) -> RouteView:
    step = length / (len(depths_cm) - 1)
    profile = [
        ProfilePoint(distance_m=i * step, ground_z_m=1.5, water_z_m=1.5 + d / 100, road_name="Đường A")
        for i, d in enumerate(depths_cm)
    ]
    return RouteView(
        kind=kind,
        coords=[(10.73, 106.70), (10.74, 106.71)],
        length_m=length,
        eta_min=eta,
        risk_score=risk,
        profile=profile,
    )


# ---------------------------------------------------------------- view models


def test_vehicle_thresholds_match_plan():
    assert Vehicle.SCOOTER.max_depth_cm == 15
    assert Vehicle.MANUAL_BIKE.max_depth_cm == 25
    assert Vehicle.CAR.max_depth_cm == 45


def test_profile_point_depth_never_negative():
    p = ProfilePoint(distance_m=0, ground_z_m=2.0, water_z_m=1.0)
    assert p.depth_cm == 0


def test_route_view_rejects_unsorted_profile():
    with pytest.raises(ValueError):
        RouteView(
            kind="safe",
            coords=[(0, 0), (1, 1)],
            length_m=10,
            eta_min=1,
            risk_score=0,
            profile=[
                ProfilePoint(distance_m=5, ground_z_m=1, water_z_m=1),
                ProfilePoint(distance_m=1, ground_z_m=1, water_z_m=1),
            ],
        )


def test_flooded_length():
    r = make_route("short", [0, 10, 0, 0, 0], length=400)  # mỗi đoạn 100 m
    assert r.flooded_length_m == 200
    assert r.max_depth_cm == pytest.approx(10)


# ---------------------------------------------------------------- KPI


def test_kpis_basic():
    short = make_route("short", [0, 30, 0], length=1000, eta=3.0, risk=0.8)
    safe = make_route("safe", [0, 5, 0], length=1200, eta=3.6, risk=0.2)
    k = compute_kpis(short, safe)
    assert k.extra_length_m == 200
    assert k.extra_length_pct == 20.0
    assert k.extra_time_min == pytest.approx(0.6)
    assert k.risk_reduction_pct == 75
    assert not k.same_route
    assert detour_is_acceptable(k)


def test_kpis_zero_risk_does_not_divide_by_zero():
    short = make_route("short", [0, 0, 0], risk=0)
    safe = make_route("safe", [0, 0, 0], risk=0)
    k = compute_kpis(short, safe)
    assert k.risk_reduction_pct == 0
    assert k.same_route


# ---------------------------------------------------------------- demo engine


def test_strip_accents():
    assert strip_accents("Cầu Kênh Tẻ") == "cau kenh te"
    assert strip_accents("Đường") == "duong"


def test_find_places_keeps_order():
    places = find_places("Từ RMIT về Cầu Kênh Tẻ")
    assert [p.name for p in places] == ["RMIT Nam Sài Gòn", "Cầu Kênh Tẻ"]


@pytest.mark.parametrize(
    "question, expected",
    [
        ("Từ RMIT về Lotte đi đường nào?", RouterStatus.COMPUTE),
        ("Đi tới Lotte", RouterStatus.CLARIFY),
        ("Hôm nay ăn gì?", RouterStatus.REFUSE),
        ("Từ Thủ Đức về Lotte", RouterStatus.REFUSE),
        ("Đường Nguyễn Hữu Thọ đang ngập 30cm", RouterStatus.REPORT),
    ],
)
def test_router_branches(question, expected):
    assert demo_answer(UiRequest(question=question)).status == expected


def test_demo_is_deterministic():
    a = scenario("Mưa lớn")
    b = scenario("Mưa lớn")
    assert a.model_dump() == b.model_dump()


def test_dry_scenario_has_no_water():
    r = scenario("Trời khô ráo")
    assert r.status == RouterStatus.COMPUTE
    assert r.p_short.max_depth_cm == 0 and r.p_safe.max_depth_cm == 0


def test_heavy_rain_safe_route_within_scooter_limit():
    r = scenario("Mưa lớn")
    assert r.status == RouterStatus.COMPUTE
    assert r.p_safe.max_depth_cm <= Vehicle.SCOOTER.max_depth_cm
    assert r.p_safe.max_depth_cm < r.p_short.max_depth_cm


def test_tide_scenario_warns_scooter():
    r = scenario("Mưa lớn kèm triều cường")
    assert r.status == RouterStatus.WARN
    assert r.tide_level_m >= 1.0
    assert r.warnings


@pytest.mark.parametrize("vehicle", list(Vehicle))
@pytest.mark.parametrize("rain", list(RainLevel))
def test_compute_status_means_safe_route_within_limit(vehicle, rain):
    """Nếu trả COMPUTE thì tuyến an toàn không được vượt ngưỡng của xe."""
    r = demo_answer(UiRequest(question="Từ RMIT về Cầu Kênh Tẻ", vehicle=vehicle, rain=rain, depart_time=time(18, 0)))
    if r.status == RouterStatus.COMPUTE:
        assert r.p_safe.max_depth_cm <= vehicle.max_depth_cm


def test_text_overrides_form():
    r = demo_answer(UiRequest(question="Đi ô tô từ RMIT về Lotte lúc mưa to", vehicle=Vehicle.SCOOTER, rain=RainLevel.DRY))
    assert r.vehicle == Vehicle.CAR and r.rain == RainLevel.HEAVY


def test_tide_peaks_in_evening():
    assert demo_tide_level_m(time(18, 0)) > demo_tide_level_m(time(12, 0))


# ---------------------------------------------------------------- map


def test_map_without_result_shows_study_area():
    m = build_route_map(None)
    html = m.get_root().render()
    assert "Khu vực thử nghiệm" in html


def test_map_draws_two_routes_with_plan_colors():
    r = scenario("Mưa lớn")
    m = build_route_map(r)
    html = m.get_root().render()
    assert "#C8352E" in html and "#1F8A5B" in html
    lines = [c for c in _walk(m) if isinstance(c, folium.PolyLine)]
    assert len(lines) == 4  # mỗi tuyến 1 viền trắng + 1 đường màu


def test_hotspots_on_flooded_route():
    r = scenario("Mưa lớn")
    spots = flood_hotspots(r.p_short)
    assert spots and all(s["depth_cm"] > 0 for s in spots)
    assert max(s["depth_cm"] for s in spots) == pytest.approx(r.p_short.max_depth_cm, abs=0.2)
    assert flood_hotspots(scenario("Trời khô ráo").p_short) == []


def _walk(element):
    for child in element._children.values():
        yield child
        yield from _walk(child)


# ---------------------------------------------------------------- elevation profile


def test_elevation_figure_has_both_routes_and_water_line():
    r = scenario("Mưa lớn")
    fig = build_elevation_figure(r)
    assert isinstance(fig, go.Figure)
    names = [t.name for t in fig.data]
    assert "Tuyến ngắn nhất" in names and "Tuyến an toàn" in names
    hlines = [s for s in fig.layout.shapes if s.type == "line"]
    assert len(hlines) == 2  # mực nước + ngưỡng xe
    assert any(s.line.color == "#B3261E" for s in hlines)


def test_elevation_figure_hover_shows_depth():
    fig = build_elevation_figure(scenario("Mưa lớn"))
    ground = next(t for t in fig.data if t.name == "Tuyến an toàn")
    assert "độ sâu nước" in ground.hovertemplate and "cao độ mặt đất" in ground.hovertemplate


def test_elevation_figure_dry_has_no_water_line():
    fig = build_elevation_figure(scenario("Trời khô ráo"))
    assert not [s for s in fig.layout.shapes if s.type == "line"]
    assert water_level_m(scenario("Trời khô ráo").p_short) is None


def test_elevation_requires_routes():
    with pytest.raises(ValueError):
        build_elevation_figure(demo_answer(UiRequest(question="Hôm nay ăn gì?")))


# ---------------------------------------------------------------- HTML blocks


def test_result_card_escapes_text():
    r = demo_answer(UiRequest(question="Đi tới Lotte"))
    r = r.model_copy(update={"message": "<script>alert(1)</script>", "warnings": ["<b>x</b>"]})
    html = styles.result_card_html(r)
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_result_card_has_three_kpis_and_status_style():
    r = scenario("Mưa lớn kèm triều cường")
    html = styles.result_card_html(r, compute_kpis(r.p_short, r.p_safe))
    assert html.count('class="far-kpi"') == 3
    assert 'far-card warn' in html and "Cảnh báo" in html


def test_result_card_without_routes_has_no_kpis():
    r = demo_answer(UiRequest(question="Đi tới Lotte"))
    html = styles.result_card_html(r, None)
    assert "far-kpi" not in html and "Cần thêm thông tin" in html


def test_dry_kpis_say_dry():
    r = scenario("Trời khô ráo")
    cells = styles.kpi_cells(compute_kpis(r.p_short, r.p_safe), r.p_short.eta_min)
    assert cells[0][0] == "Khô ráo"


def test_legend_html():
    html = styles.legend_html([("Tuyến an toàn", "#1F8A5B", "solid"), ("Điểm ngập", "#B3261E", "dot")])
    assert "Tuyến an toàn" in html and 'class="dot"' in html


# ---------------------------------------------------------------- adapter


def test_adapter_falls_back_to_demo():
    r = backend_adapter.run_query(UiRequest(**DEMO_SCENARIOS["Mưa lớn"]))
    assert r.source == "demo" and r.latency_ms is not None


def test_adapter_maps_pipeline_output(monkeypatch):
    demo = scenario("Mưa lớn").model_dump()
    demo["route"] = demo.pop("status")
    demo["answer"] = demo.pop("message")
    demo.pop("source")
    monkeypatch.delenv("FAR_FORCE_DEMO")
    monkeypatch.setattr(backend_adapter, "get_pipeline", lambda: (lambda payload: demo))
    r = backend_adapter.run_query(UiRequest(question="x"))
    assert r.source == "pipeline" and r.status == RouterStatus.COMPUTE


def test_adapter_survives_pipeline_crash(monkeypatch):
    def boom(payload):
        raise RuntimeError("mất kết nối")

    monkeypatch.delenv("FAR_FORCE_DEMO")
    monkeypatch.setattr(backend_adapter, "get_pipeline", lambda: boom)
    r = backend_adapter.run_query(UiRequest(**DEMO_SCENARIOS["Mưa lớn"]))
    assert r.source == "demo"


def test_payload_shape():
    p = backend_adapter.build_pipeline_payload(UiRequest(question="a", depart_time=time(6, 5)))
    assert p == {"question": "a", "vehicle": "xe_ga", "rain_level": "kho", "depart_time": "06:05"}


def test_feedback_written_to_fallback_file(tmp_path, monkeypatch):
    target = tmp_path / "fb.jsonl"
    monkeypatch.setattr(backend_adapter, "FALLBACK_FEEDBACK_FILE", target)
    where = backend_adapter.submit_feedback(scenario("Mưa lớn"), FeedbackLevel.STALLED)
    assert where == "local-file"
    rec = json.loads(target.read_text(encoding="utf-8").strip())
    assert rec["level"] == "STALLED" and rec["approx_depth_cm"] == 40


# ---------------------------------------------------------------- whole app


@pytest.mark.parametrize("idx", ["1", "2", "3"])
def test_app_runs_each_scenario(idx):
    """Chạy toàn bộ app (không cần trình duyệt) cho từng kịch bản demo."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app.py"), default_timeout=60)
    at.query_params["scenario"] = idx
    at.run()
    assert not at.exception
    result = at.session_state["result"]
    assert result is not None and result.has_routes
    assert len(at.tabs) == 3


def test_app_empty_state_runs():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app.py"), default_timeout=60).run()
    assert not at.exception
    assert at.session_state["result"] is None
