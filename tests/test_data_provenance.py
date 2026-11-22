"""Check the shipped flood catalog, its SQLite mirror, and populated edge data."""

import csv
import math
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import pytest


ROOT = Path(__file__).resolve().parents[1]
TEXT_FIELDS = (
    "obs_id", "road_name", "segment_desc", "district", "cause_type",
    "active_time_window", "recorded_period", "source_name", "source_url",
)
NUMBER_FIELDS = ("lat", "lon", "impact_radius_m", "typical_depth_cm", "max_depth_cm")
DISTRICTS = {"Quận 7", "Quận 8", "Huyện Nhà Bè"}
CAUSES = {"RAIN", "TIDE", "COMPOUND"}


@pytest.fixture(scope="module")
def observations() -> list[dict[str, str]]:
    """Read the versioned CSV with its original UTF-8 text."""
    with (ROOT / "data/raw/flood_observations.csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory: pytest.TempPathFactory) -> Iterator[sqlite3.Connection]:
    """Open a read-only temporary copy, as required by the offline test guard."""
    path = tmp_path_factory.mktemp("provenance") / "flood_route.db"
    shutil.copyfile(ROOT / "data/processed/flood_route.db", path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        yield connection


def test_csv_flood_observations_have_origin_and_plausible_measurements(
    observations: list[dict[str, str]],
) -> None:
    """All historical records identify a source, period, cause and depth."""
    assert len(observations) >= 80
    assert len({row["obs_id"] for row in observations}) == len(observations)
    assert {row["district"] for row in observations} == DISTRICTS
    assert {row["cause_type"] for row in observations} == CAUSES

    for row in observations:
        missing = [field for field in (*TEXT_FIELDS, *NUMBER_FIELDS) if not (row.get(field) or "").strip()]
        assert not missing, (row.get("obs_id"), missing)
        assert row["cause_type"] in CAUSES, row["obs_id"]
        url = urlsplit(row["source_url"])
        assert url.scheme in {"https", "http"} and url.hostname, row["obs_id"]
        lat, lon, radius, typical, maximum = (float(row[field]) for field in NUMBER_FIELDS)
        assert all(map(math.isfinite, (lat, lon, radius, typical, maximum))), row["obs_id"]
        assert -90 <= lat <= 90 and -180 <= lon <= 180 and radius > 0, row["obs_id"]
        assert 0 <= typical <= maximum, row["obs_id"]


def test_shipped_sqlite_preserves_all_csv_source_fields(
    observations: list[dict[str, str]], snapshot: sqlite3.Connection,
) -> None:
    """Compare persisted sources and values with the CSV by observation ID."""
    fields = (*TEXT_FIELDS, *NUMBER_FIELDS)
    stored = {
        row["obs_id"]: tuple(row)
        for row in snapshot.execute(f"SELECT {', '.join(fields)} FROM flood_observations")
    }
    expected = {
        row["obs_id"]: (
            *(row[field].strip() for field in TEXT_FIELDS),
            *(float(row[field]) for field in NUMBER_FIELDS),
        )
        for row in observations
    }
    assert stored == expected


def test_routing_edge_snapshot_has_risk_and_non_default_elevation(
    snapshot: sqlite3.Connection,
) -> None:
    """Detect a graph accidentally shipped with placeholder risk or terrain."""
    total, positive_risk, non_default_elevation, elevation_levels = snapshot.execute(
        """
        SELECT COUNT(*), COUNT(CASE WHEN risk_score > 0 THEN 1 END),
               COUNT(CASE WHEN elevation != 2.5 THEN 1 END),
               COUNT(DISTINCT elevation)
        FROM routing_edges
        """
    ).fetchone()
    assert total > 0
    assert positive_risk > 0, f"All {total} edges are missing positive risk"
    assert non_default_elevation > 0 and elevation_levels > 1, f"Flat DEM on {total} edges"
