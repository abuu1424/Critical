"""Kiểm thử khối "Nếu mưa to hơn thì sao?": lõi so sánh 4 mức mưa và phần chữ hiển thị (không gọi mạng)."""

from types import SimpleNamespace as NS

import pytest

from src.planning.rain_sensitivity import RAIN_LEVELS, compare_rain_levels, first_level
from src.schemas.pipeline_schemas import RainLevel, RouteStatus, VehicleType
from src.ui import rain_sensitivity_panel as panel

GAMMA = {RainLevel.NONE: 0.0, RainLevel.LIGHT: 0.5, RainLevel.MEDIUM: 1.0, RainLevel.HEAVY: 2.0}


class _Profile:  # path_max_water_depth_cm chỉ cần mặt cắt độ trũng khi không có node_ids
    def __init__(self, sink_cm, length_m):
        self.node_ids = []
        self.elevation_profile = [NS(sink_depth_m=sink_cm / 100.0)]
        self.total_length_m = length_m


class _Pathfinder:
    """Nước = độ trũng × 0,25 × hệ số mưa; tuyến ngắn trũng 120 cm, tuyến an toàn trũng 60 cm."""

    graph = None

    def __init__(self, fail_on=(), unverified_on=()):
        self.calls = []
        self.fail_on = set(fail_on)
        self.unverified_on = set(unverified_on)

    def estimate_edge_water_depth_m(self, data, rain, tide):
        return data["sink_depth_m"] * 0.25 * GAMMA[rain]

    def compute_routes(self, o, d, rain, vehicle, tide):
        self.calls.append((rain, vehicle, tide))
        if rain in self.fail_on:
            raise RuntimeError("đồ thị đứt")
        status = RouteStatus.REFERENCE_ONLY if rain in self.unverified_on else RouteStatus.MEETS_THRESHOLD
        return NS(route_status=status, distance_overhead_percent=12.34,
                  shortest_path=_Profile(120, 2000.0), flood_aware_path=_Profile(60, 2250.0))


def _compare(vehicle=VehicleType.SCOOTER, **kw):
    pf = _Pathfinder(**kw)
    rows = compare_rain_levels(pf, (10.74, 106.70), (10.73, 106.69), vehicle, 1.2, current_level=RainLevel.MEDIUM)
    return rows, pf


def test_runs_every_level_in_order_with_same_vehicle_and_tide():
    rows, pf = _compare()
    assert [r.rain_level for r in rows] == list(RAIN_LEVELS)
    assert [c[0] for c in pf.calls] == list(RAIN_LEVELS)
    assert all(c[1] == VehicleType.SCOOTER and c[2] == 1.2 for c in pf.calls)
    assert [r.is_current for r in rows] == [False, False, True, False]
    assert rows[0].short_length_m == 2000.0 and rows[0].safe_length_m == 2250.0
    assert rows[0].detour_pct == 12.3


def test_passable_follows_vehicle_clearance():
    # Xe tay ga ngưỡng 15 cm: tuyến ngắn 0 / 15 / 30 / 60 cm → hỏng từ mưa nhỏ (15 không còn < 15).
    rows, _ = _compare()
    assert [r.short_depth_cm for r in rows] == pytest.approx([0, 15, 30, 60])
    assert [r.short_passable for r in rows] == [True, False, False, False]
    assert [r.safe_passable for r in rows] == [True, True, False, False]
    assert first_level(rows, short=True) == RainLevel.LIGHT
    assert first_level(rows, short=False) == RainLevel.MEDIUM


def test_car_has_higher_limit():
    # Ô tô ngưỡng 45 cm: tuyến ngắn chỉ hỏng khi mưa lớn (60 cm), tuyến an toàn (tối đa 30 cm) luôn qua.
    rows, _ = _compare(vehicle=VehicleType.CAR)
    assert first_level(rows, short=True) == RainLevel.HEAVY
    assert first_level(rows, short=False) is None


def test_failed_level_leaves_empty_row_and_others_continue():
    rows, _ = _compare(fail_on={RainLevel.LIGHT})
    assert not rows[1].found and rows[1].safe_depth_cm is None
    assert rows[0].found and rows[2].found and rows[3].found
    # dòng trống không được tính là "hỏng từ mức này"
    assert first_level(rows, short=False) == RainLevel.MEDIUM


def test_unverified_route_is_not_counted_as_safe():
    rows, _ = _compare(vehicle=VehicleType.CAR, unverified_on={RainLevel.HEAVY})
    assert rows[3].safe_passable is False
    assert first_level(rows, short=False) == RainLevel.HEAVY


# ---- phần chữ hiển thị (tiếng Việt mặc định, không cần Streamlit chạy)

def test_table_rows_mark_current_and_over_limit_cells():
    rows, _ = _compare()
    table = panel.table_rows(rows)
    assert [t["Mức mưa"] for t in table] == ["Không mưa", "Mưa nhỏ", "Mưa vừa · đang chọn", "Mưa lớn"]
    assert table[0]["Tuyến ngắn nhất"] == "0 cm"
    assert table[1]["Tuyến ngắn nhất"] == "15 cm ⚠"
    assert table[1]["Tuyến an toàn"] == "8 cm"
    assert [t["Kết luận"] for t in table] == ["Đi được", "Đi được", "Không an toàn", "Không an toàn"]
    assert table[0]["Đi vòng"] == "+12%"


def test_summary_names_first_failing_levels():
    rows, _ = _compare()
    lines = panel.summary_lines(rows, 15.0)
    assert lines[0] == "Tuyến ngắn nhất có chỗ nước vượt ngưỡng xe (15 cm) từ mức: mưa nhỏ."
    assert lines[1].startswith("Từ mức mưa vừa, cả tuyến an toàn cũng không đạt")
    pf = _Pathfinder()
    car_rows = compare_rain_levels(pf, (10.74, 106.70), (10.73, 106.69), VehicleType.CAR, None,
                                   levels=(RainLevel.NONE, RainLevel.LIGHT, RainLevel.MEDIUM))
    assert panel.summary_lines(car_rows, 45.0) == [
        "Tuyến ngắn nhất vẫn dưới ngưỡng an toàn của xe ở cả 3 mức mưa.",
        "Tuyến an toàn đi được ở mọi mức mưa.",
    ]


def test_summary_when_no_level_has_a_route():
    rows, _ = _compare(fail_on=set(RAIN_LEVELS))
    assert panel.summary_lines(rows, 15.0) == ["Không tìm được tuyến ở mức mưa nào. Hãy thử điểm đi, điểm đến khác."]


def test_inputs_need_a_computed_route_with_coordinates():
    assert panel.sensitivity_inputs(None, VehicleType.SCOOTER) is None
    no_route = NS(computation=None)
    assert panel.sensitivity_inputs(no_route, VehicleType.SCOOTER) is None
    trace = NS(
        computation=object(),
        decision=NS(resolved_origin_coords=[10.74, 106.70], resolved_dest_coords=(10.73, 106.69)),
        intent=NS(tide_level=1.1, rain_level=RainLevel.HEAVY),
    )
    key = panel.sensitivity_inputs(trace, VehicleType.CAR)
    assert key == ((10.74, 106.70), (10.73, 106.69), VehicleType.CAR, 1.1, RainLevel.HEAVY)
    # đổi xe thì khóa đổi, kết quả cũ bị coi là lỗi thời
    assert panel.sensitivity_inputs(trace, VehicleType.SCOOTER) != key


# ---- đồ thị thật: cùng một cặp điểm, tuyến ngắn nhất không đổi theo mưa nên nước trên đó phải tăng dần

def test_real_graph_shortest_route_gets_deeper_as_rain_increases():
    from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator

    orch = FloodPipelineOrchestrator()
    trace = orch.run("Trời mưa vừa, từ Lotte Mart Q7 đến ĐH Tôn Đức Thắng đi đường nào?",
                     force_fallback=True, out_map_path=None)
    origin, dest, vehicle, tide, current = panel.sensitivity_inputs(trace, VehicleType.SCOOTER)
    rows = compare_rain_levels(orch.pathfinder, origin, dest, vehicle, tide, current)
    assert all(r.found for r in rows)
    assert len({r.short_length_m for r in rows}) == 1
    depths = [r.short_depth_cm or 0.0 for r in rows]
    assert depths == sorted(depths)
    assert rows[2].is_current
