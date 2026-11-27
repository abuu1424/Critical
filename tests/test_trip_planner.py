"""Kiểm thử lõi lập kế hoạch lộ trình theo mưa và triều (không cần Streamlit, không gọi mạng)."""

from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from src.database.tide_lookup import synthetic_tide_height
from src.planning import trip_planner as tp
from src.schemas.pipeline_schemas import RainLevel, RouteStatus, VehicleType

NOW = datetime(2026, 11, 25, 7, 0)


def test_effective_rain_adds_carryover_of_previous_three_hours():
    assert tp.effective_rain_mm_h(2.0, [4.0, 4.0, 4.0]) == 5.0
    assert tp.effective_rain_mm_h(None, [None, None]) == 0.0
    assert tp.effective_rain_mm_h(1.0, [100.0, 4.0, 4.0, 4.0]) == 4.0  # chỉ 3 giờ gần nhất


def test_rain_level_bands_and_carryover_can_raise_level():
    assert tp.rain_level_for_slot(0.0, [0, 0, 0]) == RainLevel.NONE
    assert tp.rain_level_for_slot(1.0, []) == RainLevel.LIGHT
    assert tp.rain_level_for_slot(0.0, [8.0, 8.0, 8.0]) == RainLevel.MEDIUM  # tạnh mưa nhưng nước còn tích
    assert tp.rain_level_for_slot(0.0, [12.0, 12.0, 12.0]) == RainLevel.HEAVY
    assert tp.rain_level_for_slot(8.0, []) == RainLevel.HEAVY


def test_bulletin_peaks_drive_tide_curve_on_covered_days_only(tmp_path):
    f = tmp_path / "b.csv"
    f.write_text("thoi_diem,muc_nuoc_hon_dau,ghi_chu\n2026-11-25 05:00:00,1.66,x\nbad,row,x\n", encoding="utf-8")
    peaks = tp.load_bulletin_peaks(str(f))
    assert len(peaks) == 1
    level, source = tp.tide_at(datetime(2026, 11, 25, 5, 0), peaks)
    assert (level, source) == (1.66, tp.TIDE_BULLETIN)
    mate, _ = tp.tide_at(datetime(2026, 11, 25, 17, 25), peaks)  # đỉnh suy ra, cách nửa chu kỳ
    assert mate >= 1.64
    trough, _ = tp.tide_at(datetime(2026, 11, 25, 11, 15), peaks)
    assert trough < 1.0
    assert tp.tide_at(datetime(2026, 11, 28, 5, 0), peaks) == (synthetic_tide_height(datetime(2026, 11, 28, 5, 0)), tp.TIDE_SIMULATED)


def test_missing_bulletin_file_is_not_an_error(tmp_path):
    assert tp.load_bulletin_peaks(str(tmp_path / "none.csv")) == []


def test_tide_lookup_used_before_formula_and_failure_falls_back():
    moment = datetime(2026, 11, 3, 10, 0)
    assert tp.tide_at(moment, (), lambda m: 1.23) == (1.23, tp.TIDE_SIMULATED)
    assert tp.tide_at(moment, (), lambda m: 1 / 0) == (synthetic_tide_height(moment), tp.TIDE_SIMULATED)


def test_confidence_drops_with_lead_time():
    assert [tp.confidence_for_lead(h) for h in (0, 6, 7, 24, 25)] == ["high", "high", "medium", "medium", "low"]


def _slot(hour, depth, passable=True, level=RainLevel.NONE, detour=0.0):
    s = tp.SlotPlan(NOW + timedelta(hours=hour), 0.0, None, level, 1.0, tp.TIDE_SIMULATED, depth, depth, detour,
                    passable, passable, "high")
    s.score = tp.slot_score(depth, detour, level, passable)
    return s


def test_best_slot_is_lowest_score_and_earliest_on_tie():
    slots = [_slot(0, 20.0), _slot(1, 5.0), _slot(2, 5.0), _slot(3, 0.0, passable=False)]
    assert tp.pick_best(slots) == 1
    assert [s.is_best for s in slots] == [False, True, False, False]
    assert tp.pick_best([]) is None


def test_impassable_slot_never_beats_passable_one():
    assert tp.slot_score(0.0, 0.0, RainLevel.NONE, False) > tp.slot_score(40.0, 50.0, RainLevel.HEAVY, True)


def test_avoid_ranges_group_consecutive_hours():
    slots = [_slot(0, 1), _slot(1, 30, False), _slot(2, 30, False), _slot(3, 1), _slot(5, 30, False)]
    ranges = tp.PlanResult(slots, 0, None, "ok").avoid_ranges()
    assert ranges == [(NOW + timedelta(hours=1), NOW + timedelta(hours=2)), (NOW + timedelta(hours=5), NOW + timedelta(hours=5))]


# ---- plan_trip với đồ giả: kiểm tra việc nối các phần, không phụ thuộc dữ liệu đồ thị

class _Profile:  # path_max_water_depth_cm chỉ cần mặt cắt độ trũng
    def __init__(self, sink_cm):
        self.node_ids = []
        self.elevation_profile = [NS(sink_depth_m=sink_cm / 100.0)]


class _Pathfinder:
    graph = None

    def __init__(self):
        self.calls = []

    def estimate_edge_water_depth_m(self, data, rain, tide):
        gamma = {RainLevel.NONE: 0, RainLevel.LIGHT: .5, RainLevel.MEDIUM: 1, RainLevel.HEAVY: 2}[rain]
        return data["sink_depth_m"] * 0.25 * gamma + (max(0.0, (tide - 1.35) * 0.5) if tide else 0.0)

    def compute_routes(self, o, d, rain, vehicle, tide):
        self.calls.append((rain, tide))
        return NS(route_status=RouteStatus.MEETS_THRESHOLD, distance_overhead_percent=10.0,
                  flood_aware_path=_Profile(80), shortest_path=_Profile(120))


def _hourly(values):
    return [NS(time=NOW + timedelta(hours=i), precipitation_mm=v, precipitation_probability=40) for i, v in enumerate(values)]


def _plan(values, **kw):
    pf = _Pathfinder()
    orch = NS(pathfinder=pf, db_manager=None)
    res = tp.plan_trip(orch, "A", "B", kw.pop("vehicle", VehicleType.SCOOTER), NOW, NOW + timedelta(hours=len(values) - 1),
                       now=NOW, geocode=lambda t: (10.74, 106.70), get_forecast=lambda a: NS(forecast=NS(hourly=_hourly(values)), message="ghi chú"),
                       bulletin_path="/không/có/file", **kw)
    return res, pf


def test_plan_trip_picks_dry_hour_and_reports_forecast_note():
    res, _ = _plan([10.0, 10.0, 0.0, 0.0, 0.0, 0.0])
    assert res.status == "ok" and res.forecast_note == "ghi chú"
    assert res.slots[0].rain_level == RainLevel.HEAVY
    assert res.best.rain_level in (RainLevel.NONE, RainLevel.LIGHT)
    assert res.best.start >= NOW + timedelta(hours=3)  # sau khi nước hết tích


def test_plan_trip_reuses_route_for_identical_rain_and_tide():
    res, pf = _plan([0.0] * 6, include_tide=False)
    assert len(pf.calls) == 1 and all(s.tide_m is None and s.tide_source == tp.TIDE_OFF for s in res.slots)


def test_tide_toggle_changes_tide_passed_to_router():
    with_tide, pf1 = _plan([0.0] * 4, include_tide=True)
    assert all(t is not None for _, t in pf1.calls)
    assert all(s.tide_m is not None for s in with_tide.slots)


def test_plan_trip_status_when_nothing_to_plan():
    orch = NS(pathfinder=_Pathfinder(), db_manager=None)
    kw = dict(now=NOW, geocode=lambda t: (10.74, 106.70), bulletin_path="/x")
    assert tp.plan_trip(orch, "A", "B", VehicleType.CAR, NOW, NOW + timedelta(hours=2),
                        get_forecast=lambda a: NS(forecast=None, message="offline"), **kw).status == "no_forecast"
    assert tp.plan_trip(orch, "A", "B", VehicleType.CAR, NOW + timedelta(days=9), NOW + timedelta(days=9, hours=2),
                        get_forecast=lambda a: NS(forecast=NS(hourly=_hourly([0.0] * 3)), message=""), **kw).status == "no_slots"
    assert tp.plan_trip(orch, "A", "B", VehicleType.CAR, NOW, NOW + timedelta(hours=2), geocode=lambda t: None,
                        now=NOW, bulletin_path="/x").status == "no_route"


def test_window_is_capped_at_48_hours_and_clipped_to_now():
    res, _ = _plan([0.0] * 60)
    assert len(res.slots) <= tp.MAX_SLOTS and res.slots[-1].start <= NOW + timedelta(hours=tp.MAX_HORIZON_H)


def test_nearest_area_picks_closest_ward():
    assert tp.nearest_area(10.6240, 106.7550).key == "hiep_phuoc"


def test_compare_departure_times_evaluates_half_hour_peak_windows(tmp_path):
    b_csv = tmp_path / "bulletin.csv"
    b_csv.write_text(
        "thoi_diem,muc_nuoc_hon_dau,ghi_chu\n2026-11-25 17:30:00,1.72,Dinh chieu\n",
        encoding="utf-8",
    )
    pf = _Pathfinder()
    orch = NS(pathfinder=pf, db_manager=None)
    hourly = [
        NS(time=NOW + timedelta(hours=i), precipitation_mm=(0.0 if i < 10 else 10.0), precipitation_probability=40)
        for i in range(24)
    ]
    res = tp.compare_departure_times(
        orch,
        "A",
        "B",
        VehicleType.SCOOTER,
        ("07:00", "17:30"),
        include_tide=True,
        now=NOW,
        geocode=lambda t: (10.74, 106.70),
        get_forecast=lambda a: NS(forecast=NS(hourly=hourly), message="ok"),
        bulletin_path=str(b_csv),
    )
    assert res.status == "ok" and len(res.slots) == 2
    assert res.slots[0].start.strftime("%H:%M") == "07:00"
    assert res.slots[1].start.strftime("%H:%M") == "17:30"
    assert res.slots[1].tide_source == tp.TIDE_BULLETIN and res.slots[1].tide_m == pytest.approx(1.72, abs=0.01)
    assert res.best is not None and res.best.start.strftime("%H:%M") == "07:00"
