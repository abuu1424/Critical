"""Lớp tình hình ngập trên bản đồ khi chưa tìm đường: điểm ngập lịch sử và báo ngập 24 giờ qua."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import folium

from src.ui import flood_overview as fo
from src.ui.maps import add_flood_overview_layers

NOW = datetime(2026, 11, 28, 10, 0, tzinfo=timezone.utc)


def _record(**kw):
    base = dict(obs_id="FLD_Q7_001", road_name="Đường Huỳnh Tấn Phát", segment_desc="Huỳnh Tấn Phát đoạn KCX",
                lat=10.7553, lon=106.7241, impact_radius_m=280, typical_depth_cm=30, max_depth_cm=55,
                active_time_window="Đỉnh triều >= 1.50m", recorded_period="2022-2026",
                source_name="Công ty Thoát nước Đô thị")
    base.update(kw)
    return SimpleNamespace(**base)


def _row(minutes_ago, **kw):
    ts = (NOW - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S")
    base = dict(feedback_id=1, location_name="Nguyễn Hữu Thọ", reported_status="deep", water_depth_cm=55.0,
                timestamp=ts, latitude=10.7404, longitude=106.7009, routing_eligible=1)
    base.update(kw)
    return base


def test_depth_color_matches_app_scale():
    assert [fo.depth_color(d) for d in (0, 9.9, 10, 29, 30, 99, 100, 150)] == [
        "#2F7EC1", "#2F7EC1", "#C9A227", "#C9A227", "#DD7A2B", "#DD7A2B", "#C8382E", "#C8382E"]


def test_history_points_use_radius_typical_depth_and_source():
    (p,) = fo.history_points([_record()])
    assert (p.kind, p.radius_m, p.color, p.title) == ("history", 280.0, "#DD7A2B", "Huỳnh Tấn Phát đoạn KCX")
    assert p.lines[0] == "Thường ngập khoảng 30 cm, sâu nhất 55 cm"
    assert "Đỉnh triều" in p.lines[1] and "Thoát nước" in p.lines[2]
    assert fo.history_points([_record(lat=0.0)]) == []  # thiếu tọa độ thì bỏ


def test_real_history_file_loads_all_points():
    from src.ai.flood_history_service import FloodHistoryService

    points = fo.history_points(FloodHistoryService().all_records())
    assert len(points) >= 90
    assert all(10.6 < p.lat < 10.8 and 106.6 < p.lon < 106.8 for p in points)


def test_reports_keep_only_pinned_reports_from_last_24_hours():
    rows = [
        _row(5),                                                   # mới, có tọa độ → vẽ
        _row(30, routing_eligible=0, latitude=None, longitude=None),  # chỉ tên đường → bỏ
        _row(60 * 25),                                             # quá 24 giờ → bỏ
        _row(90, reported_status="dry", water_depth_cm=0.0, location_name="Lê Văn Lương"),
        _row(10, timestamp="hỏng"),                                # thời gian hỏng → bỏ
    ]
    points = fo.report_points(rows, now=NOW)
    assert [p.title for p in points] == ["Lê Văn Lương", "Nguyễn Hữu Thọ"]  # cũ vẽ trước, mới nằm trên
    assert points[1].lines == ["Ngập sâu · 55 cm", "Người dùng báo 5 phút trước"]
    assert points[0].color == "#2F7EC1" and points[1].color == "#DD7A2B"


def test_caption_counts_layers():
    ov = fo.FloodOverview(fo.history_points([_record()]), [])
    assert "1 nơi hay ngập" in ov.caption() and "chưa có báo cáo nào trong 24 giờ qua" in ov.caption()
    ov2 = fo.FloodOverview([], fo.report_points([_row(5)], now=NOW))
    assert "1 báo cáo của người dùng trong 24 giờ qua" in ov2.caption()


def test_load_overview_survives_broken_sources():
    broken = SimpleNamespace(db_manager=SimpleNamespace(get_recent_user_feedback=lambda limit: 1 / 0))
    ov = fo.load_flood_overview(broken, now=NOW)
    assert ov.reports == [] and len(ov.history) >= 90


def test_layers_are_drawn_on_folium_map():
    m = folium.Map(location=[10.74, 106.70], zoom_start=13)
    ov = fo.FloodOverview(fo.history_points([_record()]), fo.report_points([_row(5)], now=NOW))
    add_flood_overview_layers(m, ov)
    folium.LayerControl().add_to(m)  # app thêm bảng bật/tắt lớp; tên lớp nằm trong bảng này
    page = m.get_root().render()
    for name in ("Nơi hay ngập (2022–2026)", "Báo ngập 24 giờ qua"):
        assert json.dumps(name) in page  # folium ghi tên lớp dạng JSON (ơ…)
    assert page.count("L.circleMarker(") == 2 and page.count("L.circle(") == 0
    assert "Huỳnh Tấn Phát đoạn KCX" in page
    assert "280 m" in page


def test_base_tile_is_hidden_from_layer_control():
    import inspect

    from src.ui import maps

    src = inspect.getsource(maps.render_default_support_map)
    assert "control=False" in src and "tiles=None" in src
