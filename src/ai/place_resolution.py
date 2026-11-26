"""Resolve user-quoted place typos against existing, locatable names."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.guardrails import normalize_for_security
from src.deterministic.spatial_utils import SpatialService


@dataclass(frozen=True)
class PlaceResolution:
    """A confirmed place, an ambiguous spelling, or an invalid model claim."""

    value: str | None = None
    correction: tuple[str, str] | None = None
    ambiguous: bool = False


def _distance(left: str, right: str, *, limit: int | None = None) -> int:
    """Count edits including adjacent swaps, returning limit + 1 above the limit."""
    budget = max(len(left), len(right)) if limit is None else limit
    outside = budget + 1
    if abs(len(left) - len(right)) > budget:
        return outside
    previous = [min(j, outside) for j in range(len(right) + 1)]
    two_rows_back = previous
    for i, a in enumerate(left, 1):
        row = [outside] * (len(right) + 1)
        row[0] = min(i, outside)
        # A prefix length difference alone costs at least that many edits.
        for j in range(max(1, i - budget), min(len(right), i + budget) + 1):
            row[j] = min(previous[j] + 1, row[j - 1] + 1,
                         previous[j - 1] + (a != right[j - 1]))
            if i > 1 and j > 1 and a == right[j - 2] and left[i - 2] == right[j - 1]:
                row[j] = min(row[j], two_rows_back[j - 2] + 1)
        if min(row) > budget:
            return outside
        two_rows_back, previous = previous, row
    return min(previous[-1], outside)


@lru_cache(maxsize=1)
def _candidates() -> tuple[tuple[str, str, tuple[float, float]], ...]:
    """Index existing POIs and route roads without modifying their data."""
    names = list(StaticFallbackExtractor.KNOWN_LOCATIONS)
    roads, _ = SpatialService._get_sqlite_cache(SpatialService.DEFAULT_SQLITE_PATH)
    names.extend(name for name, _ in roads)
    result = []
    seen: set[str] = set()
    for name in names:
        norm = normalize_for_security(name)
        if norm in seen or len(norm) < 4:
            continue
        coords = SpatialService.geocode_offline(name)
        if coords is not None:
            seen.add(norm)
            result.append((name, norm, coords))
    return tuple(result)


def resolve_place(span: str, proposed: str) -> PlaceResolution:
    """Accept a model's place only when it matches the user's quoted words."""
    source = normalize_for_security(span)
    claim = normalize_for_security(proposed)
    if not source or not claim:
        return PlaceResolution()
    locatable_as_written = (
        source == claim and SpatialService.geocode_offline(span) is not None
    )
    candidates = _candidates()
    # A bare area name can refer to a road, bridge, market, or industrial zone.
    # Check those competing landmarks before accepting an exact road spelling.
    suffix = [(name, coords) for name, norm, coords in candidates
              if len(source) >= 6 and norm.endswith(f" {source}")]
    if source not in {"quan 7", "quan 8", "nha be"} and len({coords for _, coords in suffix}) > 1:
        return PlaceResolution(ambiguous=True)
    exact = [(name, coords) for name, norm, coords in candidates if norm == source]
    if exact:
        allowed = {coords for _, coords in exact}
        if source == claim or SpatialService.geocode_offline(proposed) in allowed:
            return PlaceResolution(value=span)
        return PlaceResolution()

    # Initialisms such as "FV" may have several spellings for one physical POI.
    if span.isupper() and len(source) >= 2:
        initials = [(name, coords) for name, norm, coords in candidates
                    if norm.endswith(f" {source}")]
        if len({coords for _, coords in initials}) == 1 and initials:
            claimed = next((name for name, _ in initials
                            if normalize_for_security(name) == claim), None)
            if claimed is not None or source == claim:
                canonical = claimed or max((name for name, _ in initials), key=len)
                return PlaceResolution(value=canonical, correction=(span, canonical))

    # A shortened name such as "Tân Thuận" may denote several distinct places.
    limit = 1 if len(source) <= 7 else 2
    src_digits = tuple(c for c in source if c.isdigit())
    ranked = [
        (name, coords, _distance(source, norm, limit=limit))
        for name, norm, coords in candidates
        if abs(len(source) - len(norm)) <= limit
        and (not src_digits or src_digits == tuple(c for c in norm if c.isdigit()))
    ]
    if not ranked:
        return PlaceResolution(value=span) if locatable_as_written else PlaceResolution()
    best = min(score for _, _, score in ranked)
    if best > limit:
        return PlaceResolution(value=span) if locatable_as_written else PlaceResolution()
    winners = [(name, coords) for name, coords, score in ranked if score == best]
    if len({coords for _, coords in winners}) != 1:
        return PlaceResolution(ambiguous=True)
    name, coords = winners[0]
    if source != claim and SpatialService.geocode_offline(proposed) != coords:
        return PlaceResolution()
    return PlaceResolution(value=name, correction=(span, name))
