"""Acceptance tests for 3D route geometry and directory-to-route state."""

import math
import shutil
from collections.abc import Iterator
from itertools import combinations
from pathlib import Path

import numpy as np
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.deterministic.pathfinder import FloodAwarePathfinder
from src.deterministic.spatial_utils import SpatialService
from src.schemas.pipeline_schemas import ComputationResult
from src.ui import map_page
from src.ui.charts import _build_3d_terrain_surface_figure


DESTINATIONS = {
    "q7": ("Lotte Mart Quận 7", "ĐH Tôn Đức Thắng", "RMIT", "Crescent Mall", "Bệnh viện FV"),
    "q8": ("Bến Bình Đông", "Bến xe Quận 8", "STU", "Cầu Chánh Hưng", "Parc Mall"),
    "nha-be": ("UBND Nhà Bè", "Cầu Phú Xuân", "Hoàng Anh Gold House", "Sunrise Riverside", "Cầu Long Kiểng"),
}
ROUTES = [
    pytest.param(origin, dest, id=f"{area}-{index:02d}")
    for area, names in DESTINATIONS.items()
    for index, (origin, dest) in enumerate(combinations(names, 2), start=1)
]


@pytest.fixture(scope="module")
def detailed_engine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[FloodAwarePathfinder]:
    """Use the shipped road geometry and elevation with the offline detailed pathfinder."""
    source = Path(__file__).resolve().parents[1] / "data/processed/flood_route.db"
    copy = tmp_path_factory.mktemp("route-geometry") / "flood_route.db"
    shutil.copyfile(source, copy)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(copy))
        engine = FloodAwarePathfinder._get_sqlite_detail_pathfinder(str(copy))
        assert engine is not None, "Could not load the detailed graph"
        yield engine


def _find_route(engine: FloodAwarePathfinder, origin: str, dest: str) -> ComputationResult:
    """Resolve two known endpoints and compute on the versioned road graph."""
    start = SpatialService.geocode_offline(origin)
    end = SpatialService.geocode_offline(dest)
    assert start is not None and end is not None, (origin, dest)
    return engine.route(start, end)


@pytest.mark.parametrize(("origin", "dest"), ROUTES)
def test_3d_routes_follow_curved_road_coordinates(
    origin: str, dest: str, detailed_engine: FloodAwarePathfinder,
) -> None:
    """Both route traces must preserve the ordered east/north geometry, including bends."""
    computation = _find_route(detailed_engine, origin, dest)
    figure = _build_3d_terrain_surface_figure(computation, origin, dest)
    traces = [trace for trace in figure.data if trace.type == "scatter3d" and "Tuyến" in trace.name]
    assert len(traces) == 2

    for path, trace in zip((computation.shortest_path, computation.flood_aware_path), traces, strict=True):
        lat, lon = np.asarray(path.coordinates).T
        assert len(lat) >= 3 and np.ptp(lat) > 1e-5 and np.ptp(lon) > 1e-5
        x, y, z = (np.asarray(axis, dtype=float) for axis in (trace.x, trace.y, trace.z))
        assert np.ptp(y) > 1, f"{origin} → {dest}: {path.path_type} is a flat line on the Y axis"
        assert len(x) == len(y) == len(z) == len(lat)
        assert np.isfinite(z).all()
        # Compare displacement from the first vertex, independently of the chart origin.
        east = (lon - lon[0]) * 111_320 * math.cos(math.radians(float(lat.mean())))
        north = (lat - lat[0]) * 111_132
        np.testing.assert_allclose(x - x[0], east, rtol=0.005, atol=1.0)
        np.testing.assert_allclose(y - y[0], north, rtol=0.005, atol=1.0)


def test_terrain_surfaces_differ_between_real_route_regions(detailed_engine: FloodAwarePathfinder) -> None:
    """Different corridors must show different elevation samples on the DEM surface."""
    meshes = []
    for origin, dest in (("Lotte Mart Quận 7", "RMIT"), ("UBND Nhà Bè", "Cầu Phú Xuân")):
        result = _find_route(detailed_engine, origin, dest)
        chart = _build_3d_terrain_surface_figure(result, origin, dest)
        terrain = next(trace for trace in chart.data if trace.type == "surface" and "DEM" in trace.name)
        z = np.asarray(terrain.z, dtype=float)
        assert z.ndim == 2 and min(z.shape) > 1 and np.isfinite(z).all()
        meshes.append(z)
    assert meshes[0].shape == meshes[1].shape
    assert not np.allclose(meshes[0], meshes[1]), "The DEM surface is identical across distinct regions"


MAP_HARNESS = """
from types import SimpleNamespace
import streamlit as st
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.map_page import render_page_map
from src.ui.session_actions import init_session_state

init_session_state()
if not st.session_state.get("qa_seeded"):
    st.session_state["qa_seeded"] = True
    st.session_state["origin_input"] = "Cầu Kênh Tẻ"
    st.session_state["dest_input"] = "RMIT"
    st.session_state["last_trace"] = ("Cầu Kênh Tẻ", "RMIT")
render_page_map(
    SimpleNamespace(db_manager=None), {"auto": ("Tự động", None)},
    {"scooter": ("Xe ga", VehicleType.SCOOTER)}, RainLevel.MEDIUM, VehicleType.SCOOTER,
)
"""


@pytest.fixture
def map_view(monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """Exercise the actual Streamlit route inputs and directory without drawing map tiles."""
    for name in ("_render_map_viewport", "_render_route_comparison_and_rain_caption", "_render_turn_by_turn_timeline"):
        monkeypatch.setattr(map_page, name, lambda *_args, **_kwargs: None)
    monkeypatch.setattr(map_page, "tide_now", lambda _db: None)
    # AppTest không đọc được ô gợi ý (component streamlit-searchbox) nên kiểm tra nhánh ô nhập thường.
    monkeypatch.setattr(map_page, "HAS_SEARCHBOX", False)

    def record_route_search(*, origin_text: str, dest_text: str, **_kwargs: object) -> None:
        st.session_state["last_trace"] = (origin_text, dest_text)

    monkeypatch.setattr(map_page, "run_route_search_from_form", record_route_search)
    app = AppTest.from_string(MAP_HARNESS).run()
    assert not app.exception
    return app


def _assign_crescent_mall(app: AppTest, button: str) -> None:
    """Select a real directory entry and assign it to the requested endpoint."""
    picker = app.selectbox(key="ui_directory_picker")
    entry = next(option for option in picker.options if option.startswith("Crescent Mall ("))
    picker.select(entry).run()
    app.button(key=button).click().run()
    assert not app.exception


@pytest.mark.parametrize(
    ("button", "expected"),
    [
        ("btn_dir_set_orig", ("Crescent Mall", "RMIT")),
        ("btn_dir_set_dest", ("Cầu Kênh Tẻ", "Crescent Mall")),
    ],
)
def test_directory_updates_the_visible_endpoints(
    map_view: AppTest, button: str, expected: tuple[str, str],
) -> None:
    """Assign the selected address while retaining the other endpoint in both widget and state."""
    _assign_crescent_mall(map_view, button)
    state = map_view.session_state
    assert (state["origin_input"], state["dest_input"]) == expected
    assert (map_view.text_input(key="ui_origin_field").value, map_view.text_input(key="ui_dest_field").value) == expected


def test_directory_assignment_recomputes_the_route(map_view: AppTest) -> None:
    """Once both endpoints are present, the route result should refresh on directory assignment."""
    _assign_crescent_mall(map_view, "btn_dir_set_dest")
    assert map_view.session_state["last_trace"] == (
        "Cầu Kênh Tẻ", "Crescent Mall",
    ), "The directory changed the form but left the old route displayed"


def test_directory_selection_auto_fills_and_recomputes_without_button(map_view: AppTest) -> None:
    """Selecting an item from the directory dropdown must immediately fill Destination and recompute."""
    picker = map_view.selectbox(key="ui_directory_picker")
    entry = next(option for option in picker.options if option.startswith("Crescent Mall ("))
    picker.select(entry).run()
    assert not map_view.exception
    assert map_view.session_state["dest_input"] == "Crescent Mall"
    assert map_view.text_input(key="ui_dest_field").value == "Crescent Mall"
    assert map_view.session_state["last_trace"] == ("Cầu Kênh Tẻ", "Crescent Mall")
