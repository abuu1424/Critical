"""Offline regression checks for the main/Quoc integration contracts."""

import networkx as nx
import pytest
from streamlit.testing.v1 import AppTest

from src.deterministic.pathfinder import FloodAwarePathfinder
from src.schemas.pipeline_schemas import RainLevel


@pytest.mark.parametrize("split", [False, True])
def test_memory_pruning_preserves_unknown_depth(split: bool) -> None:
    """Visualization defaults must never become depth evidence after pruning."""
    graph = nx.DiGraph()
    graph.add_node("A", y=10.74, x=106.70)
    graph.add_node("B", y=10.741, x=106.701)
    graph.add_edge("A", "B", length_m=200, risk_score=0.05)
    router = FloodAwarePathfinder(graph=graph, enable_edge_splitting=split)
    assert all(data.get("_depth_unknown") for _, _, data in router.graph.edges(data=True))
    result = router.compute_routes((10.74, 106.70), (10.741, 106.701), rain_level=RainLevel.NONE)
    assert result.route_status == "unverified"
    assert not result.flood_aware_path.turn_by_turn_steps


def _run_app() -> None:
    """Run the application inside Streamlit's offline test runtime."""
    import app
    app.main()


def test_all_four_tabs_start_offline() -> None:
    """Render real widgets and callbacks, including the new result-card kwargs."""
    app = AppTest.from_function(_run_app).run(timeout=30)
    assert not app.exception
    for page in ("PAGE_AI_REPORT", "PAGE_HYDROLOGY", "PAGE_VERIFICATION"):
        app.radio(key="ui_top_page_nav").set_value(page).run(timeout=30)
        assert not app.exception


@pytest.mark.parametrize("status", ["reference_only", "unverified", "meets_threshold"])
def test_new_timeline_obeys_route_status(status: str) -> None:
    """Even a stale direction string must not leak for a reference route."""
    app = AppTest.from_function(_run_app).run(timeout=30)
    assert not app.exception
    trace = app.session_state["last_trace"]
    trace.computation = trace.computation.model_copy(deep=True)
    trace.computation.route_status = status
    trace.computation.data_provenance_summary["pruning_status"] = "STRICT_PRUNED"
    trace.computation.data_provenance_summary["route_verification"]["route_status"] = status
    trace.computation.flood_aware_path.turn_by_turn_steps = ["TEST_DIRECTION_SENTINEL"]
    app.session_state["last_trace"] = trace
    app.run(timeout=30)
    assert not app.exception
    rendered = " ".join(item.value for item in app.markdown)
    assert ("TEST_DIRECTION_SENTINEL" in rendered) == (status == "meets_threshold")
    assert bool(app.get("link_button")) == (status == "meets_threshold")
