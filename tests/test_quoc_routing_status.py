"""Contract tests for the separate calibration and route verification statuses."""

import pytest
from pydantic import ValidationError

from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import ComputationResult, RouteStatus, RoutingStatus


def _legacy_result_data() -> dict[str, object]:
    """Build a computation record that predates the routing_status field."""
    shortest = {
        "path_type": "shortest",
        "node_ids": [1, 2],
        "total_length_m": 100.0,
        "average_risk_score": 0.2,
        "max_sink_depth_m": 0.0,
    }
    return {
        "route_status": "reference_only",
        "shortest_path": shortest,
        "flood_aware_path": {**shortest, "path_type": "flood_aware"},
        "distance_overhead_m": 0.0,
        "distance_overhead_percent": 0.0,
        "risk_reduction_percent": 0.0,
    }


@pytest.mark.parametrize("status", list(RoutingStatus))
def test_known_calibration_status_is_derived_without_changing_verification(status: RoutingStatus) -> None:
    """Normalize each existing pathfinder status independently of route_status."""
    data = _legacy_result_data()
    data["data_provenance_summary"] = {"calibration_status": status.value}

    result = ComputationResult.model_validate(data)

    assert result.routing_status is status
    assert result.route_status is RouteStatus.REFERENCE_ONLY
    assert ComputationResult.model_validate(result.model_dump(mode="json")) == result


@pytest.mark.parametrize("raw_status", ["UNKNOWN", "", None, ["OPTIMAL_WITHIN_BOUND"]])
def test_unknown_legacy_calibration_status_remains_none(raw_status: object) -> None:
    """Ignore unrecognized values from provenance in older records."""
    data = _legacy_result_data()
    data["data_provenance_summary"] = {"calibration_status": raw_status}

    result = ComputationResult.model_validate(data)

    assert result.routing_status is None
    assert result.route_status is RouteStatus.REFERENCE_ONLY


def test_old_record_without_provenance_keeps_default_status() -> None:
    """Read and serialize records created before calibration status existed."""
    result = ComputationResult.model_validate(_legacy_result_data())

    assert result.routing_status is None
    assert result.route_status is RouteStatus.REFERENCE_ONLY
    assert ComputationResult.model_validate(result.model_dump(mode="json")) == result


def test_explicit_routing_status_overrides_provenance_and_rejects_bad_value() -> None:
    """Treat the explicit field as authoritative and validate it as an enum."""
    data = _legacy_result_data()
    data["data_provenance_summary"] = {"calibration_status": "OPTIMAL_WITHIN_BOUND"}
    data["routing_status"] = RoutingStatus.CALIBRATED_WITHIN_BOUND.value

    result = ComputationResult.model_validate(data)
    assert result.routing_status is RoutingStatus.CALIBRATED_WITHIN_BOUND
    assert result.route_status is RouteStatus.REFERENCE_ONLY

    data["routing_status"] = None
    assert ComputationResult.model_validate(data).routing_status is None

    data["routing_status"] = "UNKNOWN"
    with pytest.raises(ValidationError):
        ComputationResult.model_validate(data)


def test_real_pathfinder_result_exposes_both_statuses() -> None:
    """Check that existing routing output gains the status without pathfinder edits."""
    trace = FloodPipelineOrchestrator().run(
        "Mưa to, từ Cầu Kênh Tẻ đến Đại học RMIT đi đường nào đỡ ngập?",
        force_fallback=True,
        out_map_path=None,
    )

    result = trace.computation
    assert result is not None
    assert result.routing_status is RoutingStatus(result.data_provenance_summary["calibration_status"])
    assert result.route_status == result.data_provenance_summary["route_verification"]["route_status"]
    assert result.shortest_path.total_length_m == 2250.0
