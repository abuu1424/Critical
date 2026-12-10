"""Báo ngập gắn đúng đoạn đường: tìm đoạn gần nhất, chọn nguồn vị trí, và vòng đồng thuận (CSDL tạm, không mạng)."""

import os
import sqlite3
import time
from types import SimpleNamespace

import pytest

from src.database import report_locator
from src.database.db_manager import DatabaseManager
from src.database.report_locator import NearestRoad, nearest_road
from src.ui import report_location as rl
from src.ui.my_location import coords_from_payload

# Hai đường mẫu ở Quận 7 (WKT: kinh độ trước, vĩ độ sau)
ROADS = [
    (1, "Nguyễn Hữu Thọ", [("nht_seg0", "LINESTRING (106.7000 10.7395, 106.7010 10.7405)"),
                           ("nht_seg1", "LINESTRING (106.7010 10.7405, 106.7020 10.7415)")]),
    (2, "Lê Văn Lương", [("lvl_seg0", "LINESTRING (106.6950 10.7300, 106.6950 10.7320)")]),
]


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "report.db")
    DatabaseManager(db_path=path).init_db()
    conn = sqlite3.connect(path)
    for road_id, name, segments in ROADS:
        conn.execute("INSERT INTO road_master (road_id, osmid, name, type) VALUES (?, ?, ?, 'primary')",
                     (road_id, str(road_id), name))
        for i, (sub_id, geom) in enumerate(segments):
            conn.execute(
                "INSERT INTO routing_edges (sub_edge_id, parent_road_id, u, v, seg_idx, length, geom) "
                "VALUES (?, ?, ?, ?, ?, 80.0, ?)", (sub_id, road_id, f"u{i}", f"v{i}", i, geom))
    conn.commit()
    conn.close()
    report_locator._CACHE.clear()
    return path


# ---- tìm đoạn đường gần nhất

def test_nearest_road_on_segment_and_within_60m(db_path):
    on_line = nearest_road(10.7400, 106.7005, db_path=db_path)
    assert on_line == NearestRoad("nht_seg0", "Nguyễn Hữu Thọ", on_line.distance_m) and on_line.distance_m < 1
    near = nearest_road(10.7310, 106.6954, db_path=db_path)  # cách Lê Văn Lương ~44 m về phía đông
    assert near.road_name == "Lê Văn Lương" and 30 < near.distance_m < 60


def test_nearest_road_none_when_far_or_invalid(db_path):
    assert nearest_road(10.7360, 106.7100, db_path=db_path) is None  # > 60 m mọi đường
    assert nearest_road(float("nan"), 106.70, db_path=db_path) is None
    assert nearest_road(10.74, 106.70, db_path=db_path + ".missing") is None


def test_index_rebuilt_when_database_changes(db_path):
    assert nearest_road(10.7360, 106.7100, db_path=db_path) is None
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO road_master (road_id, osmid, name, type) VALUES (3, '3', 'Đường Số 9', 'residential')")
    conn.execute("INSERT INTO routing_edges (sub_edge_id, parent_road_id, u, v, seg_idx, length, geom) "
                 "VALUES ('so9', 3, 'a', 'b', 0, 50.0, 'LINESTRING (106.7095 10.7355, 106.7105 10.7365)')")
    conn.commit()
    conn.close()
    later = time.time() + 5
    os.utime(db_path, (later, later))
    assert nearest_road(10.7360, 106.7100, db_path=db_path).road_name == "Đường Số 9"


def test_server_matches_the_same_segment(db_path):
    """Tên đường trả về phải đúng tên mà máy chủ dùng để gắn báo cáo vào đoạn."""
    road = nearest_road(10.7410, 106.7015, db_path=db_path)
    seg = DatabaseManager(db_path=db_path).find_nearest_report_segment(10.7410, 106.7015, road.road_name)
    assert seg == road.sub_edge_id == "nht_seg1"


# ---- chọn nguồn vị trí: GPS > địa chỉ chính xác > chỉ tên đường

def _locate(db_path):
    return lambda lat, lon: nearest_road(lat, lon, db_path=db_path)


def _geocode(confidence, coords=(10.7400, 106.7005)):
    return lambda _q: SimpleNamespace(coords=coords, confidence=confidence)


def test_gps_is_used_while_field_still_shows_filled_road(db_path):
    gps = {"label": "Nguyễn Hữu Thọ", "lat": 10.7400, "lon": 106.7005}
    place = rl.resolve_report_place("Nguyễn Hữu Thọ", gps, geocode=_geocode(None), locate=_locate(db_path))
    assert (place.source, place.road_name, place.pinned) == (rl.SOURCE_GPS, "Nguyễn Hữu Thọ", True)
    assert (place.latitude, place.longitude) == (10.7400, 106.7005)


def test_gps_ignored_after_user_types_another_place(db_path):
    gps = {"label": "Nguyễn Hữu Thọ", "lat": 10.7400, "lon": 106.7005}
    place = rl.resolve_report_place("Lê Văn Lương", gps, geocode=_geocode("street_centroid"), locate=_locate(db_path))
    assert place.source == rl.SOURCE_NAME_ONLY and not place.pinned and place.latitude is None


@pytest.mark.parametrize("confidence", ["exact_poi", "exact_housenumber", "interpolated_along_street"])
def test_exact_address_is_pinned_to_nearest_road(db_path, confidence):
    place = rl.resolve_report_place("15 Nguyễn Hữu Thọ", None, geocode=_geocode(confidence), locate=_locate(db_path))
    assert place.source == rl.SOURCE_ADDRESS and place.road_name == "Nguyễn Hữu Thọ" and place.pinned


def test_street_centroid_or_failure_stays_name_only(db_path):
    for geocode in (_geocode("street_centroid"), lambda _q: None, lambda _q: 1 / 0):
        place = rl.resolve_report_place("Huỳnh Tấn Phát", None, geocode=geocode, locate=_locate(db_path))
        assert place == rl.ReportPlace("Huỳnh Tấn Phát", None, None, rl.SOURCE_NAME_ONLY)


def test_exact_address_far_from_any_road_stays_name_only(db_path):
    place = rl.resolve_report_place("Hẻm xa", None, geocode=_geocode("exact_poi", (10.7360, 106.7100)),
                                    locate=_locate(db_path))
    assert not place.pinned


def test_captions_tell_user_whether_report_affects_routes():
    pinned = rl.ReportPlace("Nguyễn Hữu Thọ", 10.74, 106.70, rl.SOURCE_GPS, 4.2)
    assert rl.place_caption(pinned).startswith("Sẽ gắn vào đoạn đường Nguyễn Hữu Thọ gần vị trí của bạn (cách khoảng 4 m)")
    assert "3 báo cáo giống nhau trong 60 phút" in rl.place_caption(pinned)
    loose = rl.ReportPlace("Huỳnh Tấn Phát", None, None, rl.SOURCE_NAME_ONLY)
    assert "chưa dùng để đổi tuyến" in rl.place_caption(loose)


def test_coords_from_payload():
    assert coords_from_payload({"lat": 10.74, "lon": 106.70}) == ((10.74, 106.70), None)
    assert coords_from_payload({"lat": 21.03, "lon": 105.85}) == (None, "outside")
    assert coords_from_payload({"error": "denied"}) == (None, "denied")
    assert coords_from_payload(None) == (None, None)


# ---- vòng đồng thuận: 3 báo cáo GPS cùng đoạn trong 60 phút thì được tính, báo cáo chỉ có tên thì không

def test_three_gps_reports_reach_consensus_but_name_only_never_does(db_path):
    dm = DatabaseManager(db_path=db_path)
    lat, lon = 10.7400, 106.7005
    road = nearest_road(lat, lon, db_path=db_path)
    results = []
    for _ in range(3):
        seg = dm.find_nearest_report_segment(lat, lon, road.road_name)
        results.append(dm.insert_user_feedback(
            edge_sub_id=seg, reported_status="deep", water_depth_cm=55.0, alpha_ewma=0.35,
            routing_eligible=seg is not None, location_name=road.road_name, latitude=lat, longitude=lon,
        ))
    assert [r.get("recent_matching_reports") for r in results] == [1, 2, 3]
    assert results[-1].get("consensus_reached") is True
    loose = dm.insert_user_feedback(edge_sub_id="Huỳnh Tấn Phát", reported_status="deep", water_depth_cm=55.0,
                                    alpha_ewma=0.35, routing_eligible=False, location_name="Huỳnh Tấn Phát")
    assert not loose.get("consensus_reached")


# ---- ô địa điểm được điền lại đúng ở lượt sau (trước đây xóa khóa ô rồi chạy lại nên ô vẫn trống)

def test_report_field_sync_fills_widget_before_it_is_drawn():
    from src.ui.ai_report_page import REPORT_FIELD, REPORT_FIELD_SYNC, apply_report_field_sync

    state = {"report_road_input": "Nguyễn Hữu Thọ", REPORT_FIELD: "", REPORT_FIELD_SYNC: True}
    apply_report_field_sync(state)
    assert state[REPORT_FIELD] == "Nguyễn Hữu Thọ" and REPORT_FIELD_SYNC not in state
    # người dùng gõ tiếp: không có hẹn cập nhật thì giữ nguyên chữ trong ô
    state[REPORT_FIELD] = "Nguyễn Hữu Thọ, Quận 7"
    apply_report_field_sync(state)
    assert state[REPORT_FIELD] == "Nguyễn Hữu Thọ, Quận 7"


def test_address_suggestion_click_also_fills_report_field():
    from src.ui.ai_report_page import REPORT_FIELD, apply_report_field_sync

    state = {"report_road_input": "15 Đường Trần Xuân Soạn, Quận 7", REPORT_FIELD: "15 trần",
             "_route_field_sync": [REPORT_FIELD, "ui_dest_field"]}
    apply_report_field_sync(state)
    assert state[REPORT_FIELD] == "15 Đường Trần Xuân Soạn, Quận 7"
    assert state["_route_field_sync"] == ["ui_dest_field"]  # hẹn của tab Bản đồ giữ nguyên


# ---- chống spam: 1 người gửi 3 lần vẫn chỉ tính 1/3; cần 3 người khác nhau trong 60 phút


def test_same_reporter_spam_three_times_never_reaches_consensus(db_path):
    dm = DatabaseManager(db_path=db_path)
    lat, lon = 10.7400, 106.7005
    road = nearest_road(lat, lon, db_path=db_path)
    seg = dm.find_nearest_report_segment(lat, lon, road.road_name)
    results = [
        dm.insert_user_feedback(
            edge_sub_id=seg,
            reported_status="deep",
            water_depth_cm=55.0,
            alpha_ewma=0.35,
            routing_eligible=True,
            location_name=road.road_name,
            latitude=lat,
            longitude=lon,
            timestamp="2026-12-09 11:10:00",
            reporter_id="browser:spammer01",
        )
        for _ in range(3)
    ]
    assert [r.get("recent_matching_reports") for r in results] == [1, 1, 1]
    assert [r.get("consensus_reached") for r in results] == [False, False, False]
    assert [r.get("duplicate_reporter") for r in results] == [False, True, True]
    assert [r.get("updated_routing_edges") for r in results] == [0, 0, 0]
    assert dm.get_historical_flood_score(seg) == 0.0


def test_three_distinct_reporters_reach_consensus_and_fourth_duplicate_does_not_reapply(db_path):
    dm = DatabaseManager(db_path=db_path)
    lat, lon = 10.7400, 106.7005
    road = nearest_road(lat, lon, db_path=db_path)
    seg = dm.find_nearest_report_segment(lat, lon, road.road_name)

    results = []
    for rep_id in ("browser:user0001", "browser:user0002", "browser:user0003"):
        results.append(
            dm.insert_user_feedback(
                edge_sub_id=seg,
                reported_status="deep",
                water_depth_cm=55.0,
                alpha_ewma=0.35,
                routing_eligible=True,
                location_name=road.road_name,
                latitude=lat,
                longitude=lon,
                timestamp="2026-12-09 11:15:00",
                reporter_id=rep_id,
            )
        )
    assert [r.get("recent_matching_reports") for r in results] == [1, 2, 3]
    assert [r.get("consensus_reached") for r in results] == [False, False, True]
    assert results[-1].get("updated_routing_edges", 0) >= 1
    score_after_three = dm.get_historical_flood_score(seg)

    dup = dm.insert_user_feedback(
        edge_sub_id=seg,
        reported_status="deep",
        water_depth_cm=55.0,
        alpha_ewma=0.35,
        routing_eligible=True,
        location_name=road.road_name,
        latitude=lat,
        longitude=lon,
        timestamp="2026-12-09 11:20:00",
        reporter_id="browser:user0001",
    )
    assert dup.get("duplicate_reporter") is True
    assert dup.get("recent_matching_reports") == 3
    assert dup.get("updated_routing_edges") == 0
    assert dm.get_historical_flood_score(seg) == score_after_three


def test_aggregate_community_feedback_consensus_counts_unique_reporters(db_path):
    dm = DatabaseManager(db_path=db_path)
    for _ in range(3):
        dm.insert_user_feedback(
            edge_sub_id="nht_seg0",
            reported_status="shallow",
            water_depth_cm=20.0,
            routing_eligible=True,
            timestamp="2026-12-09 10:05:00",
            reporter_id="browser:single001",
        )
    for idx in range(3):
        dm.insert_user_feedback(
            edge_sub_id="lvl_seg0",
            reported_status="deep",
            water_depth_cm=55.0,
            routing_eligible=True,
            timestamp="2026-12-09 10:10:00",
            reporter_id=f"browser:unique00{idx}",
        )
    summary = dm.aggregate_community_feedback_consensus(consensus_threshold=3, alpha_ewma=0.35)
    assert summary["qualified_consensus_groups"] == 1
    assert summary["skipped_below_threshold_groups"] == 1
    assert summary["updated_groups"][0]["edge_sub_id"] == "lvl_seg0"


def test_resolve_reporter_id_priority_localstorage_firebase_and_validation():
    from src.ui.browser_reporter_id import parse_reporter_id, resolve_reporter_id

    assert parse_reporter_id("<script>alert(1)</script>") is None
    assert parse_reporter_id("short") is None
    assert parse_reporter_id("abcd1234efgh") == "abcd1234efgh"

    state: dict = {}
    assert resolve_reporter_id(state, {"reporter_id": "invalid!"}) == f"session:{state['reporter_session_id']}"

    assert resolve_reporter_id(state, {"reporter_id": "browser_abc12345"}) == "browser:browser_abc12345"
    assert state["browser_reporter_id"] == "browser_abc12345"
    assert resolve_reporter_id(state, None) == "browser:browser_abc12345"

    state["firebase_user"] = {"localId": "uid_hai_999"}
    assert resolve_reporter_id(state, {"reporter_id": "browser_abc12345"}) == "fb:uid_hai_999"


def test_orchestrator_record_community_feedback_forwards_reporter_id(db_path):
    from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator

    dm = DatabaseManager(db_path=db_path)
    fake_pf = SimpleNamespace(apply_community_feedback_at_point=lambda **_kw: 1)
    orch = SimpleNamespace(db_manager=dm, pathfinder=fake_pf)
    lat, lon = 10.7400, 106.7005
    road = nearest_road(lat, lon, db_path=db_path)

    r1 = FloodPipelineOrchestrator.record_community_feedback(
        orch, edge_or_road_name=road.road_name, reported_status="deep", water_depth_cm=55.0,
        latitude=lat, longitude=lon, location_source="gps", reporter_id="browser:same1234",
    )
    r2 = FloodPipelineOrchestrator.record_community_feedback(
        orch, edge_or_road_name=road.road_name, reported_status="deep", water_depth_cm=55.0,
        latitude=lat, longitude=lon, location_source="gps", reporter_id="browser:same1234",
    )
    assert r1["recent_matching_reports"] == 1
    assert r2["recent_matching_reports"] == 1
    assert r2["duplicate_reporter"] is True
    assert r2["in_memory_edges_updated"] == 0
