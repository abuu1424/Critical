"""Kiểm thử phần giao diện lập kế hoạch lộ trình (không cần chạy Streamlit)."""

from datetime import datetime, timedelta
from types import SimpleNamespace as NS

from src.planning.trip_planner import TIDE_BULLETIN, TIDE_SIMULATED, PlanResult, SlotPlan
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui import trip_plan_panel as panel

NOW = datetime(2026, 11, 25, 7, 0)


def _slot(hour, depth=2.0, passable=True, level=RainLevel.LIGHT, tide=1.2, source=TIDE_BULLETIN, best=False):
    s = SlotPlan(NOW + timedelta(hours=hour), 1.0, 50.0, level, tide, source, depth, depth, 10.0, passable, passable, "high")
    s.is_best = best
    return s


def test_apply_slot_reuses_the_normal_route_search_with_slot_rain_and_tide(monkeypatch):
    calls = []
    monkeypatch.setattr(panel, "run_route_search_from_form", lambda **kw: calls.append(kw))
    monkeypatch.setattr(panel.st, "session_state", {"force_offline_mode": False})
    plan = {"origin": "A", "dest": "B", "vehicle": VehicleType.CAR, "tide": True}
    slot = _slot(3, level=RainLevel.HEAVY, tide=1.62)
    panel._apply_slot(object(), plan, slot)
    assert calls[0]["rain_level"] == RainLevel.HEAVY and calls[0]["tide_level"] == 1.62
    assert calls[0]["departure_time"] == "2026-11-25 10:00" and calls[0]["vehicle_type"] == VehicleType.CAR
    plan["tide"] = False  # tắt triều: không truyền triều và giờ đi (để pipeline không tự tra thêm triều)
    panel._apply_slot(object(), plan, slot)
    assert calls[1]["tide_level"] is None and calls[1]["departure_time"] is None


def test_summary_names_best_hour_and_hours_to_avoid():
    slots = [_slot(0, best=True), _slot(1, 40.0, passable=False, level=RainLevel.HEAVY, tide=1.66)]
    slots[1].reasons = ["high_tide", "heavy_rain"]
    result = PlanResult(slots, 0, None, "ok")
    html_text = panel._summary_html(result, NOW)
    assert "Nên xuất phát lúc 07:00 hôm nay" in html_text and "plan-ok" in html_text
    assert "Nên tránh: 08:00 (mưa lớn, triều cao)" in html_text


def test_summary_when_no_hour_is_safe():
    result = PlanResult([_slot(0, 60.0, passable=False, best=True)], 0, None, "ok")
    text = panel._summary_html(result, NOW)
    assert "plan-bad" in text and "Không có giờ nào an toàn" in text


def test_tide_text_marks_estimates_and_off():
    assert panel._tide_text(_slot(0, tide=1.2, source=TIDE_BULLETIN)) == "1,20 m"
    assert panel._tide_text(_slot(0, tide=1.2, source=TIDE_SIMULATED)) == "~1,20 m"
    assert panel._tide_text(_slot(0, tide=None, source="off")) == "—"


def test_table_rows_mark_best_hour_and_status():
    rows = panel._table_rows(PlanResult([_slot(0, best=True), _slot(1, 50.0, passable=False)], 0, None, "ok"), NOW)
    assert rows[0]["Giờ"].startswith("07:00") and rows[0]["Trạng thái"] == "Tốt nhất"
    assert "★" not in rows[0]["Giờ"] and "Đi vòng" not in rows[0] and "Tin cậy" not in rows[0]
    assert rows[1]["Trạng thái"] == "Không an toàn" and rows[1]["Nước sâu nhất"] == "50 cm"


def test_hour_options_cover_48_hours_and_label_days():
    opts = panel._hour_options(NOW)
    assert len(opts) == 48 and opts[0] == "2026-11-25 07:00" and opts[-1] == "2026-11-27 06:00"
    assert panel._hour_label("2026-11-25 14:00", NOW) == "14:00 hôm nay"
    assert panel._hour_label("2026-11-26 09:00", NOW) == "09:00 ngày mai"
    assert panel._hour_label("2026-11-27 09:00", NOW) == "09:00 27/11"


def test_english_labels_exist_for_every_planner_string():
    from src.ui import i18n
    for text in (
        "Lên kế hoạch theo dự báo",
        "Quét nhanh 07:00 vs 17:30",
        "Đang quét nhanh các khung giờ...",
        "Nên xuất phát lúc",
        "Đi được",
        "Không an toàn",
        "Nước sâu nhất",
        "Tốt nhất",
        "khoảng",
    ):
        assert i18n.t(text, "en") != text
