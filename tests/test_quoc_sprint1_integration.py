"""Offline Sprint 1 integration checks for Quốc's AI and QA scope."""

from typing import Optional, Tuple

import pytest

from src.ai.intent_extractor import IntentExtractor
from src.ai.response_generator import ResponseGenerator
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.database.osm_downloader import OSMNetworkDownloader
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.deterministic.router import DeterministicRouter
from src.deterministic.spatial_utils import SpatialService, strip_vietnamese_accents
from src.schemas.pipeline_schemas import RainLevel, RouteBranch


ORIGIN_COORDS = (10.7420, 106.7012)
DESTINATION_COORDS = (10.7295, 106.6945)


def _build_in_memory_pathfinder() -> FloodAwarePathfinder:
    """Create the existing synthetic test graph without reading or writing map files."""
    pathfinder = FloodAwarePathfinder.__new__(FloodAwarePathfinder)
    pathfinder.graph = OSMNetworkDownloader.create_synthetic_q7_graph()
    pathfinder._enrich_interconnected_corridors()
    pathfinder._assign_default_flood_risks()
    return pathfinder


def _build_orchestrator(
    monkeypatch: pytest.MonkeyPatch,
) -> FloodPipelineOrchestrator:
    """Wire real pipeline components to an in-memory graph and offline AI."""

    def geocode_without_network(
        location_name: Optional[str],
    ) -> Optional[Tuple[float, float]]:
        if not location_name:
            return None
        location = location_name.casefold()
        if "lotte mart" in location:
            return ORIGIN_COORDS
        if "rmit" in location:
            return DESTINATION_COORDS
        return None

    monkeypatch.setattr(
        SpatialService,
        "geocode",
        classmethod(lambda cls, location: geocode_without_network(location)),
    )

    orchestrator = FloodPipelineOrchestrator.__new__(FloodPipelineOrchestrator)
    orchestrator.intent_extractor = IntentExtractor(api_key=None)
    orchestrator.router = DeterministicRouter()
    orchestrator.pathfinder = _build_in_memory_pathfinder()
    orchestrator.response_generator = ResponseGenerator(api_key=None)
    return orchestrator


@pytest.mark.parametrize(
    ("query", "expected_branch", "expected_rain"),
    [
        (
            "Từ Lotte Mart Q7 đến RMIT có bị ngập không?",
            RouteBranch.COMPUTE,
            RainLevel.MEDIUM,
        ),
        (
            "Mưa to quá, từ Lotte Mart Q7 đến RMIT có bị ngập không?",
            RouteBranch.WARN,
            RainLevel.HEAVY,
        ),
        (
            "Mình muốn đi đến Crescent Mall thì đi đường nào?",
            RouteBranch.CLARIFY,
            RainLevel.MEDIUM,
        ),
        (
            "Báo ngập: đường Huỳnh Tấn Phát đang ngập sâu chết máy!",
            RouteBranch.REPORT,
            RainLevel.MEDIUM,
        ),
        (
            "Từ Lotte Mart Q7 về RMIT nhưng phải cam kết 100% không ngập nhé!",
            RouteBranch.REFUSE,
            RainLevel.MEDIUM,
        ),
    ],
)
def test_offline_pipeline_integrates_all_router_branches(
    monkeypatch: pytest.MonkeyPatch,
    query: str,
    expected_branch: RouteBranch,
    expected_rain: RainLevel,
) -> None:
    orchestrator = _build_orchestrator(monkeypatch)

    trace = orchestrator.run(
        query,
        force_fallback=True,
        out_map_path=None,
    )

    assert trace.intent.extraction_source == "rule_based_fallback"
    assert trace.intent.rain_level == expected_rain
    assert trace.decision.branch == expected_branch
    assert trace.final_response.branch == expected_branch
    assert trace.final_response.natural_language_answer
    disclaimer = strip_vietnamese_accents(trace.final_response.disclaimer)
    assert "uoc luong rui ro" in disclaimer
    assert "khong cam ket 100%" in disclaimer

    if expected_branch in (RouteBranch.COMPUTE, RouteBranch.WARN):
        assert trace.computation is not None
        assert trace.verification is not None
        assert trace.computation.shortest_path.total_length_m > 0
        assert trace.computation.shortest_path.node_ids
        assert trace.final_response.computation_data == trace.computation
        shortest_distance = f"{trace.computation.shortest_path.total_length_m:.0f}m"
        assert shortest_distance in trace.final_response.natural_language_answer
    else:
        assert trace.computation is None
        assert trace.verification is None

    if expected_branch == RouteBranch.WARN:
        assert "[CẢNH BÁO RỦI RO CAO]" in trace.final_response.natural_language_answer


def test_offline_pipeline_compute_result_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orchestrator = _build_orchestrator(monkeypatch)
    query = "Từ Lotte Mart Q7 đến RMIT có bị ngập không?"

    first = orchestrator.run(query, force_fallback=True, out_map_path=None)
    second = orchestrator.run(query, force_fallback=True, out_map_path=None)

    assert first.intent.model_dump() == second.intent.model_dump()
    assert first.decision.model_dump() == second.decision.model_dump()
    assert first.computation is not None
    assert second.computation is not None
    assert first.computation.shortest_path.node_ids == second.computation.shortest_path.node_ids
    assert (
        first.computation.shortest_path.total_length_m
        == second.computation.shortest_path.total_length_m
    )
    assert first.computation.flood_aware_path.node_ids == second.computation.flood_aware_path.node_ids
