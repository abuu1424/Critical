import pytest

from src.database.demo_scenarios import (
    SCENARIO_1_DRY_WEATHER,
    SCENARIO_2_HEAVY_RAIN,
    SCENARIO_3_HEAVY_RAIN_HIGH_TIDE,
)
from src.schemas.pipeline_schemas import VehicleType
from src.ui import map_page


def test_apply_demo_scenario_keeps_existing_route_and_persists_high_tide(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_state = {
        "origin_input": "Cầu Kênh Tẻ",
        "dest_input": "ĐH RMIT",
        "vehicle_select": "car",
        "rain_select": "medium",
    }
    monkeypatch.setattr(map_page.st, "session_state", fake_state)
    monkeypatch.setattr(map_page, "reset_searchbox", lambda *_a, **_kw: None)

    tide, dep_time, override_veh = map_page._apply_demo_scenario(
        "heavy", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE, keep_existing_route=True
    )

    assert tide == pytest.approx(1.78)
    assert dep_time == SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.departure_time
    assert override_veh is None
    assert fake_state["origin_input"] == "Cầu Kênh Tẻ"
    assert fake_state["dest_input"] == "ĐH RMIT"
    assert fake_state["vehicle_select"] == "car"
    assert fake_state["rain_select"] == "heavy"
    assert fake_state[map_page._DEMO_TIDE_KEY] == pytest.approx(1.78)
    assert fake_state[map_page._DEMO_RAIN_KEY] == "heavy"

    # Chuyển sang kịch bản khô ráo hoặc mưa không triều cường thì phải xóa triều giả lập cũ.
    map_page._apply_demo_scenario("none", SCENARIO_1_DRY_WEATHER, keep_existing_route=True)
    assert map_page._DEMO_TIDE_KEY not in fake_state

    map_page._apply_demo_scenario("heavy", SCENARIO_2_HEAVY_RAIN, keep_existing_route=True)
    assert map_page._DEMO_TIDE_KEY not in fake_state


def test_apply_demo_scenario_fills_defaults_when_inputs_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_state = {
        "origin_input": "",
        "dest_input": "",
        "vehicle_select": "car",
        "rain_select": "none",
    }
    monkeypatch.setattr(map_page.st, "session_state", fake_state)
    monkeypatch.setattr(map_page, "reset_searchbox", lambda *_a, **_kw: None)

    tide, _, override_veh = map_page._apply_demo_scenario(
        "heavy", SCENARIO_3_HEAVY_RAIN_HIGH_TIDE, keep_existing_route=True
    )

    assert tide == pytest.approx(1.78)
    assert override_veh == VehicleType.SCOOTER
    assert fake_state["origin_input"] == SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.origin
    assert fake_state["dest_input"] == SCENARIO_3_HEAVY_RAIN_HIGH_TIDE.destination
    assert fake_state["vehicle_select"] == "scooter"


def test_resolve_active_tide_preserves_demo_tide_and_falls_back_after_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_state = {
        map_page._DEMO_TIDE_KEY: 1.78,
        map_page._DEMO_DEP_TIME_KEY: "2026-10-28 17:00:00",
        map_page._DEMO_RAIN_KEY: "heavy",
    }
    monkeypatch.setattr(map_page, "tide_now", lambda _db: {"muc_nuoc_hon_dau": 1.12})

    tide, dep_time = map_page._resolve_active_tide(None, None, fake_state, db_manager=object())
    assert tide == pytest.approx(1.78)
    assert dep_time == "2026-10-28 17:00:00"

    map_page._clear_demo_tide(fake_state)
    tide_after, dep_after = map_page._resolve_active_tide(None, None, fake_state, db_manager=object())
    assert tide_after == pytest.approx(1.12)
    assert dep_after is not None
