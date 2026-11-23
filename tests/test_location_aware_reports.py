"""A report may affect routing only after its point matches one road segment."""

from src.database.db_manager import DatabaseManager
from src.ai.location_status import resolve_street_reference, render_street_status
from src.database.google_maps_service import GoogleMapsService
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.ui.chat_assistant import process_user_chat_turn
from types import SimpleNamespace
import json


def _two_segment_road(db: DatabaseManager) -> None:
    db.init_db(drop_existing=True)
    with db.get_connection() as conn:
        conn.execute("INSERT INTO road_master (road_id, osmid, name, type) VALUES (1, '1', 'Đường Nguyễn Thị Thập', 'residential')")
        for index, geometry in enumerate((
            "LINESTRING (106.7000 10.7400, 106.7005 10.7400)",
            "LINESTRING (106.7050 10.7400, 106.7055 10.7400)",
        )):
            conn.execute(
                "INSERT INTO routing_edges (sub_edge_id, parent_road_id, u, v, length, geom, risk_score, historical_flood_score) "
                "VALUES (?, 1, ?, ?, 50, ?, 0.1, 0.1)",
                (f"seg-{index}", f"u{index}", f"v{index}", geometry),
            )


def test_map_point_resolves_one_nearby_segment(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    assert db.find_nearest_report_segment(10.7400, 106.7002, "Nguyễn Thị Thập") == "seg-0"
    assert db.find_nearest_report_segment(10.7400, 106.7052, "Nguyễn Thị Thập") == "seg-1"
    assert db.find_nearest_report_segment(10.7500, 106.7002, "Nguyễn Thị Thập") is None
    assert db.find_nearest_report_segment(10.7400, 106.7002, "Lê Văn Lương") is None
    assert db.find_nearest_report_segment(10.7400, 106.7002, "15 Nguyễn Thị Thập, Quận 7") == "seg-0"


def test_unlocated_reports_never_change_routing_risk(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    for _ in range(3):
        result = db.insert_user_feedback(
            "Nguyễn Thị Thập", "deep", water_depth_cm=40,
            routing_eligible=False, location_name="Nguyễn Thị Thập",
        )
    assert result["updated_routing_edges"] == 0
    assert db.aggregate_community_feedback_consensus()["total_edges_updated"] == 0
    with db.get_connection() as conn:
        scores = [row[0] for row in conn.execute(
            "SELECT historical_flood_score FROM routing_edges ORDER BY sub_edge_id"
        )]
    assert scores == [0.1, 0.1]
    recent = db.get_recent_user_feedback(limit=1)[0]
    assert recent["location_name"] == "Nguyễn Thị Thập"
    assert recent["routing_eligible"] == 0


def test_confirmed_segment_consensus_changes_only_that_segment(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    for _ in range(3):
        result = db.insert_user_feedback(
            "seg-0", "deep", water_depth_cm=40,
            routing_eligible=True, location_name="Nguyễn Thị Thập",
            latitude=10.7400, longitude=106.7002, location_source="map_pin",
        )
    assert result["consensus_reached"] is True
    assert result["updated_routing_edges"] == 1
    with db.get_connection() as conn:
        scores = [row[0] for row in conn.execute(
            "SELECT historical_flood_score FROM routing_edges ORDER BY sub_edge_id"
        )]
    assert scores == [0.88, 0.1]


def test_house_number_without_verified_geocode_uses_road_reference(tmp_path, monkeypatch) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    monkeypatch.setattr(GoogleMapsService, "get_api_key", classmethod(lambda cls: None))
    first = resolve_street_reference("thời tiết ở 15 Nguyễn Thị Thập", db)
    second = resolve_street_reference("thời tiết ở 999 Nguyễn Thị Thập", db)
    assert first is not None and second is not None
    assert first.house_number == "15" and second.house_number == "999"
    assert first.verified_house is False and second.verified_house is False
    assert first.reference.latitude == second.reference.latitude
    assert "điểm tham chiếu" in first.reference.point


def test_verified_house_number_can_supply_weather_point(tmp_path, monkeypatch) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    monkeypatch.setattr(GoogleMapsService, "get_api_key", classmethod(lambda cls: "test"))
    monkeypatch.setattr(GoogleMapsService, "geocode_verified_house_number",
                        classmethod(lambda cls, address: (10.7401, 106.7003)))
    street = resolve_street_reference("mưa ở 15 Nguyễn Thị Thập", db)
    assert street is not None and street.verified_house
    assert street.reference.latitude == 10.7401


def test_flood_question_does_not_infer_road_depth_from_rain(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    reply, _ = render_street_status(
        "Nguyễn Thị Thập có ngập không?", db, rain_service=None,
        offline=True, model_choice="offline", groq_api_key=None,
    )
    assert "không thể kết luận" in reply.lower()


def test_weather_chat_with_house_number_stays_at_road_reference_without_key(tmp_path, monkeypatch) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    monkeypatch.setattr(GoogleMapsService, "get_api_key", classmethod(lambda cls: None))
    orchestrator = SimpleNamespace(db_manager=db, rain_service=None)
    message, trace = process_user_chat_turn(
        "thời tiết ở 15 Nguyễn Thị Thập", orchestrator, force_fallback=True
    )
    assert trace is None and message.branch_code == "AREA_STATUS"
    assert "Nguyễn Thị Thập" in message.content
    assert "số nhà chưa được xác minh" in message.content.lower()


def test_orchestrator_requires_point_to_change_graph(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "reports.db"))
    _two_segment_road(db)
    graph_targets = []
    pathfinder = SimpleNamespace(apply_community_feedback_to_graph=lambda **kwargs: graph_targets.append(kwargs["location_or_road_name"]) or 1)
    orchestrator = SimpleNamespace(db_manager=db, pathfinder=pathfinder)
    for _ in range(3):
        FloodPipelineOrchestrator.record_community_feedback(orchestrator, "Nguyễn Thị Thập", "deep", 40)
    assert graph_targets == []
    for _ in range(3):
        result = FloodPipelineOrchestrator.record_community_feedback(
            orchestrator, "Nguyễn Thị Thập", "deep", 40,
            latitude=10.7400, longitude=106.7002, location_source="map_pin",
        )
    assert result["routing_eligible"] == 1
    assert graph_targets == ["seg-0"]


def test_existing_feedback_table_migrates_without_losing_rows(tmp_path) -> None:
    db = DatabaseManager(str(tmp_path / "old.db"))
    with db.get_connection() as conn:
        conn.execute("CREATE TABLE user_feedback (feedback_id INTEGER PRIMARY KEY, edge_sub_id TEXT, "
                     "reported_status TEXT NOT NULL, water_depth_cm REAL, timestamp TEXT)")
        conn.execute("INSERT INTO user_feedback VALUES (1, 'Nguyễn Thị Thập', 'deep', 40, '2026-11-19 00:00:00')")
    rows = db.get_recent_user_feedback(limit=1)
    assert rows[0]["feedback_id"] == 1
    assert rows[0]["routing_eligible"] == 0
    assert rows[0]["latitude"] is None


def test_google_house_geocoder_rejects_wrong_number(monkeypatch) -> None:
    payload = {
        "status": "OK",
        "results": [{"geometry": {"location_type": "ROOFTOP", "location": {"lat": 10.74, "lng": 106.70}},
                     "address_components": [{"long_name": "999", "types": ["street_number"]},
                                            {"long_name": "Đường Nguyễn Thị Thập", "types": ["route"]}]}],
    }
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def read(self):
            return json.dumps(payload).encode()
    monkeypatch.setattr("urllib.request.urlopen", lambda *_args, **_kwargs: Response())
    assert GoogleMapsService.geocode_verified_house_number("15 Nguyễn Thị Thập", api_key="test") is None
    payload["results"][0]["address_components"][0]["long_name"] = "15"
    assert GoogleMapsService.geocode_verified_house_number("15 Nguyễn Thị Thập", api_key="test") == (10.74, 106.70)
    payload["results"][0]["address_components"][1]["long_name"] = "Đường Lê Văn Lương"
    assert GoogleMapsService.geocode_verified_house_number("15 Nguyễn Thị Thập, Quận 7", api_key="test") is None


def test_in_memory_graph_updates_only_nearest_named_segment() -> None:
    pathfinder = FloodAwarePathfinder()
    before = {data["sub_edge_id"]: data["risk_score"] for _, _, data in pathfinder.graph.edges(data=True)}
    changed = pathfinder.apply_community_feedback_at_point(
        "Nguyễn Thị Thập", 10.74053, 106.70035, "deep", 40
    )
    after = {data["sub_edge_id"]: data["risk_score"] for _, _, data in pathfinder.graph.edges(data=True)}
    changed_ids = [edge_id for edge_id in before if before[edge_id] != after[edge_id]]
    assert changed == 1
    assert len(changed_ids) == 1
    assert pathfinder.apply_community_feedback_at_point(
        "Nguyễn Thị Thập", 10.75000, 106.70035, "deep", 40
    ) == 0
