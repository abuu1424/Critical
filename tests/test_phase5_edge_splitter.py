"""Geometric fallback, graph topology and identity contracts for edge subdivision."""

import networkx as nx
import pytest
from shapely.geometry import LineString

from src.deterministic.edge_splitter import (
    EdgeSplitter, compute_relative_sink_depth, haversine_distance,
    interpolate_segment_points, parse_edge_linestring,
)

START = (10.7, 106.7)
END = (10.7, 106.702)


@pytest.mark.parametrize("maximum,target", [(0, 75), (-1, 75), (100, 0), (100, -1)])
def test_invalid_split_thresholds(maximum: float, target: float) -> None:
    """Nonpositive thresholds must fail instead of producing invalid partitions."""
    with pytest.raises(ValueError):
        EdgeSplitter(maximum, target)


@pytest.mark.parametrize("geometry", [None, "POINT (0 0)", "LINESTRING broken", "LINESTRING EMPTY", "MULTILINESTRING ((0 0, 1 1))", LineString()])
def test_geometry_falls_back_to_endpoints(geometry: object) -> None:
    """Invalid, empty and wrong-type geometries fall back to the edge endpoints."""
    expected = [(106.7, 10.7), (106.702, 10.7)]
    assert list(parse_edge_linestring(START, END, {"geometry": geometry}).coords) == expected
    assert EdgeSplitter._orient_linestring(geometry, START, END) is None


def test_geometry_objects_alias_and_reverse_orientation() -> None:
    """Keep curves, accept geom aliases, and orient reverse WKT along travel."""
    curve = LineString([(106.7, 10.7), (106.701, 10.701), (106.702, 10.7)])
    assert parse_edge_linestring(START, END, {"geom": curve}).equals(curve)
    assert parse_edge_linestring(START, END, {"geom": curve.wkt}).equals(curve)
    reverse = LineString(list(curve.coords)[::-1])
    assert list(EdgeSplitter._orient_linestring(reverse.wkt, START, END).coords) == list(curve.coords)
    assert interpolate_segment_points(START, END, 0.5, curve) == pytest.approx((10.701, 106.701))
    assert interpolate_segment_points(START, END, -1, LineString()) == START
    assert interpolate_segment_points(START, END, 2) == END


@pytest.mark.parametrize("attributes,expected", [
    ({"length_m": "bad", "length": "40"}, 40),
    ({"length_m": [], "length": 35}, 35),
    ({"length_m": -1, "length": 0}, None), ({}, None),
])
def test_length_fallback(attributes: dict, expected: float | None) -> None:
    """Prefer valid meter attributes, otherwise measure endpoint distance."""
    result = EdgeSplitter._extract_edge_length_m(START, END, attributes)
    assert result == pytest.approx(haversine_distance(START, END) if expected is None else expected)


@pytest.mark.parametrize("osmid,parent", [([123, 456], "123"), ((123, 456), "123"), (None, "A_B"), ("", "A_B")])
def test_parent_identity_and_repeated_edge_ids(osmid: object, parent: str) -> None:
    """Repeated parent IDs never overwrite earlier segments, even after collisions."""
    splitter = EdgeSplitter()
    segments = [splitter.split_single_edge("A", "B", START, END, {"osmid": osmid, "length_m": 50}, edge_key="invalid")[0] for _ in range(4)]
    assert {segment.parent_edge_id for segment in segments} == {parent}
    assert len({segment.sub_edge_id for segment in segments}) == 4
    assert segments[-1].sub_edge_id.endswith("_2")
    assert all(segment.key == 0 for segment in segments)
    splitter.reset_state()
    repeated = splitter.split_single_edge("A", "B", START, END, {"osmid": osmid, "length_m": 50})[0]
    assert repeated.sub_edge_id == segments[0].sub_edge_id


@pytest.mark.parametrize("graph_type", [nx.Graph, nx.DiGraph, nx.MultiGraph, nx.MultiDiGraph])
def test_subdivision_preserves_graph_kind_and_metadata(graph_type: type) -> None:
    """Subdivision preserves directionality, multiplicity, total length and attributes."""
    graph = graph_type(crs="EPSG:4326")
    graph.add_node(1, y=START[0], x=START[1])
    graph.add_node(2, y=END[0], x=END[1])
    graph.add_edge(1, 2, length_m=225, osmid="road", edge_uid="explicit", name="Test Road")
    if graph.is_multigraph():
        graph.add_edge(1, 2, key=2, length_m=75, osmid="road")
    result = EdgeSplitter(use_negative_virtual_ids=True).subdivide_graph(graph)
    assert type(result) is graph_type
    assert result.graph == graph.graph
    assert nx.has_path(result, "1", "2")
    assert sum(data["length_m"] for _, _, data in result.edges(data=True)) == (300 if graph.is_multigraph() else 225)
    assert result.nodes["-1"]["virtual_id"] == -1
    assert result.nodes["-2"]["is_interpolated"]
    assert graph.number_of_nodes() == 2


def test_inline_elevation_profiles_and_empty_updates() -> None:
    """A short elevation profile extends its last sample over remaining segments."""
    splitter = EdgeSplitter()
    segments = splitter.split_single_edge("A", "B", START, END, {
        "length_m": 225, "u_elev_m": 2, "v_elev_m": 2,
        "segment_elevations_m": [2, 1],
    }, key=2, include_uv_in_id=True)
    assert [segment.sink_depth_m for segment in segments] == [0, 1, 1]
    assert [segment.risk_score for segment in segments] == [0.05, 0.67, 0.67]
    assert segments[0].v == "A_B_k2_sub_1"
    assert splitter.update_adjacent_relative_sink_depths([], 2, 2, [1]) == []
    assert splitter.update_adjacent_relative_sink_depths(segments, 2, 2, []) is segments
    assert compute_relative_sink_depth(2, 4, 1, -1, 0) == (1, 1)
    assert compute_relative_sink_depth(2, 4, 5, 2) == (0, 0.05)
