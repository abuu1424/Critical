"""Boundary and fallback contracts for deterministic routing and offline geocoding."""

from pathlib import Path
import sqlite3

import pytest

from src.deterministic.router import DeterministicRouter
from src.deterministic.spatial_utils import (
    SpatialService, clean_address_query, strip_vietnamese_accents,
)
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch


@pytest.mark.parametrize("coords,expected", [
    (None, False), ((10.64, 106.61), True), ((10.77, 106.77), True),
    ((10.63999, 106.7), False), ((10.77001, 106.7), False),
    ((10.7, 106.60999), False), ((10.7, 106.77001), False),
])
def test_router_inclusive_bounds(coords: tuple | None, expected: bool) -> None:
    """Both corners are inclusive; each coordinate outside either limit is refused."""
    assert DeterministicRouter()._is_within_bounds(coords) is expected


@pytest.mark.parametrize("tide,branch", [(None, RouteBranch.COMPUTE), (1.499, RouteBranch.COMPUTE), (1.5, RouteBranch.WARN)])
def test_router_tide_threshold(tide: float | None, branch: RouteBranch) -> None:
    """The warning starts exactly at 1.50m."""
    decision = DeterministicRouter().route(
        ExtractedIntent(origin="A", destination="B", tide_level=tide),
        (10.7, 106.7), (10.71, 106.71),
    )
    assert decision.branch == branch
    assert bool(decision.warning_messages) == (branch == RouteBranch.WARN)


def test_router_combines_warnings_and_preserves_refusal_priority() -> None:
    """Staleness, heavy rain and tide accumulate, but an invalid query wins."""
    intent = ExtractedIntent(origin="A", destination="B", rain_level=RainLevel.HEAVY, tide_level=1.6)
    router = DeterministicRouter()
    decision = router.route(intent, (10.7, 106.7), (10.71, 106.71), data_is_stale=True)
    assert len(decision.warning_messages) == 3
    intent.is_valid_traffic_query = False
    intent.is_community_report = True
    assert router.route(intent, data_is_stale=True).reason_code == "INVALID_QUERY_OR_INJECTION"


@pytest.mark.parametrize("query,expected", [
    ("", ""), ("  ĐƯỜNG   Nguyễn Hữu Thọ ", "nguyen huu tho"),
    ("số 14/2a Lê Văn Linh, Quận 4", "le van linh"),
    ("hẻm 20 Phạm Thế Hiển Q.8", "pham the hien"),
    ("Nhà Bè", "nha be"), ("ở A, Quận 7", "a, quan 7"),
])
def test_address_normalization(query: str, expected: str) -> None:
    """Strip numbers and administrative suffixes without erasing short place names."""
    assert clean_address_query(query) == expected
    assert strip_vietnamese_accents("Đặng  THỊ\tHồng") == "dang thi hong"


@pytest.mark.parametrize("query", [None, "", "   ", "xy", "zzzz unknown road"])
def test_unknown_and_empty_locations(query: str | None) -> None:
    """Unknown input remains unresolved with no database or API key."""
    assert SpatialService.geocode_offline(query) is None
    assert SpatialService.geocode(query) is None


def test_sqlite_geocoding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise real SQLite join, accent matching and malformed geometry fallback."""
    database = tmp_path / "roads.db"
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(database))
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE road_master (road_id INTEGER, name TEXT);
            CREATE TABLE routing_edges (parent_road_id INTEGER, geom TEXT);
            INSERT INTO road_master VALUES (1, 'Đường Kiểm Thử'), (2, 'Hỏng Hình Học'), (3, 'Khác');
            INSERT INTO routing_edges VALUES
                (1, 'LINESTRING (106.712 10.741, 106.713 10.742)'),
                (2, 'invalid'), (3, NULL);
        """)
    assert SpatialService.geocode_offline("Kiểm Thử") == (10.741, 106.712)
    assert SpatialService._lookup_road_in_sqlite("duong kiem thu noi dai") == (10.741, 106.712)
    assert SpatialService._lookup_road_in_sqlite("hong hinh hoc") is None
    assert SpatialService._lookup_road_in_sqlite("no match") is None
    assert SpatialService._lookup_road_in_sqlite("") is None
    assert SpatialService._lookup_road_in_sqlite("abc") is None


def test_sqlite_missing_schema_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An existing but incompatible database does not crash offline geocoding."""
    database = tmp_path / "empty.db"
    database.touch()
    monkeypatch.setattr(SpatialService, "DEFAULT_SQLITE_PATH", str(database))
    assert SpatialService._lookup_road_in_sqlite("unknown") is None


@pytest.mark.parametrize("result", [None, (10.7, 106.7), RuntimeError("provider unavailable")])
def test_geocoding_provider_adapter_is_mocked(result: object, monkeypatch: pytest.MonkeyPatch) -> None:
    """Legacy optional provider paths are exercised without permitting real I/O."""
    from src.database.google_maps_service import GoogleMapsService

    calls = []

    def fake_geocode(location: str, **kwargs: object) -> object:
        calls.append((location, kwargs))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-only-key")
    monkeypatch.setattr(GoogleMapsService, "geocode", fake_geocode)
    assert SpatialService.geocode("zzzz unresolved") == (None if isinstance(result, Exception) else result)
    assert calls == [("zzzz unresolved", {"api_key": "test-only-key", "use_fallback": False})]
    assert SpatialService.geocode("Lotte Mart") == (10.740447, 106.700887)
    assert len(calls) == 1


def test_haversine_reference_and_missing_coordinates() -> None:
    """One equatorial degree is about 111.195km; absent coordinates are unreachable."""
    assert SpatialService.haversine_distance_m((0, 0), (0, 1)) == pytest.approx(111194.9266)
    assert SpatialService.haversine_distance_m((10, 106), (10, 106)) == 0
    assert SpatialService.haversine_distance_m(None, (0, 0)) == float("inf")
    assert SpatialService.haversine_distance_m((0, 0), None) == float("inf")
