"""Pure, conservative verification of the actual edges selected by routing."""

import math
from typing import Any, Mapping, Optional, Sequence


def finite_nonnegative(value: Any) -> Optional[float]:
    """Return a finite nonnegative measurement, or None for unknown/invalid data."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def estimate_water_depth(
    edge: Mapping[str, Any], gamma_rain: float, tide_level: Optional[float] = None,
) -> Optional[float]:
    """Prefer measured depth; otherwise estimate sink * rain / 4 + tidal surge."""
    if "water_depth_m" in edge:
        return finite_nonnegative(edge["water_depth_m"])
    if edge.get("_depth_unknown"):
        return None
    sink = finite_nonnegative(edge.get("sink_depth_m"))
    gamma = finite_nonnegative(gamma_rain)
    tide = finite_nonnegative(tide_level) if tide_level is not None else 0.0
    if sink is None or gamma is None or tide is None:
        return None
    return sink * 0.25 * gamma + max(0.0, (tide - 1.35) * 0.5)


def verify_selected_edges(
    selected_edges: Sequence[Mapping[str, Any]],
    clearance_m: float,
    *,
    relaxed_fallback: bool = False,
) -> dict[str, Any]:
    """Check each selected edge, never aggregate risk or a pruning success flag.

    Input records carry u, v, key and estimated/measured water_depth_m. A known
    violation is reference_only; missing evidence is unverified; a relaxed
    search is never endorsed. The returned JSON-compatible report is also the
    ComputationResult.data_provenance_summary['route_verification'] contract.
    """
    clearance = finite_nonnegative(clearance_m)
    edges = [dict(edge) for edge in selected_edges]
    failed: list[str] = []
    passed: list[str] = []
    exceeded = False
    unknown = not edges or clearance is None
    connected = bool(edges) and all(
        edge.get("u") is not None and edge.get("v") is not None for edge in edges
    ) and all(left["v"] == right["u"] for left, right in zip(edges, edges[1:]))
    if connected:
        passed.append("SELECTED_EDGES_CONNECTED")
    else:
        unknown = True
        failed.append("SELECTED_EDGES_DISCONNECTED")
    if not edges:
        failed.append("NO_SELECTED_EDGES")
    if clearance is None:
        failed.append("INVALID_CLEARANCE")
    for index, edge in enumerate(edges):
        depth = finite_nonnegative(edge.get("water_depth_m"))
        edge["water_depth_m"] = depth
        if depth is None:
            unknown = True
            failed.append(f"UNKNOWN_DEPTH:{index}")
        elif clearance is not None and depth > clearance:
            exceeded = True
            failed.append(f"CLEARANCE_EXCEEDED:{index}")
        elif clearance is not None:
            passed.append(f"WITHIN_CLEARANCE:{index}")
    if relaxed_fallback:
        failed.append("RELAXED_FALLBACK")
    status = (
        "reference_only" if exceeded else
        "unverified" if unknown else
        "reference_only" if relaxed_fallback else "meets_threshold"
    )
    return {
        "route_status": status,
        "is_valid": status == "meets_threshold",
        "clearance_m": clearance,
        "connected": connected,
        "relaxed_fallback": relaxed_fallback,
        "selected_edges": edges,
        "passed_checks": passed,
        "failed_checks": failed,
    }
