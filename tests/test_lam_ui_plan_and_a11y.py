"""Kiểm thử các phần giao diện Lâm thêm (đợt 25/11): cột "Xem đường đi" của kế hoạch, dòng tóm tắt tuyến,
bố cục kế hoạch, ô triều, tự bật chế độ tối, mô tả cho trình đọc màn hình và việc gộp tab Bản đồ.

Không cần chạy Streamlit: các hàm được gọi trực tiếp, `st` được thay bằng đối tượng giả khi cần.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from src.planning.trip_planner import TIDE_BULLETIN, SlotPlan
from src.schemas.pipeline_schemas import RainLevel
from src.ui import embed, hydrology_page, map_page, theme_mode, trip_plan_panel as panel

NOW = datetime(2026, 11, 25, 7, 0)


def _slot(hour: int, depth: float = 6.0) -> SlotPlan:
    return SlotPlan(NOW + timedelta(hours=hour), 1.0, 50.0, RainLevel.LIGHT, 1.2, TIDE_BULLETIN,
                    depth, depth, 10.0, True, True, "high")


# ----------------------------------------------------------------------------- cột "Xem đường đi"
def test_view_column_marks_only_the_route_on_the_map():
    assert panel.view_column_values(4, 2) == [False, False, True, False]
    assert panel.view_column_values(3, None) == [False, False, False]


def test_picked_row_ignores_the_row_already_drawn():
    assert panel.picked_row([False, True, True, False], applied=2) == 1  # dòng mới đánh dấu
    assert panel.picked_row([False, False, True], applied=2) is None  # chỉ còn dòng đang vẽ
    assert panel.picked_row([False, False, False], applied=None) is None
    assert panel.picked_row([True, False], applied=None) == 0


# ----------------------------------------------------------------------------- dòng tóm tắt tuyến đang xem
def _computation(safe_m: float, short_m: float) -> NS:
    return NS(flood_aware_path=NS(total_length_m=safe_m), shortest_path=NS(total_length_m=short_m))


def test_applied_route_summary_names_hour_length_detour_and_depth():
    line = panel.applied_route_summary(_slot(8, depth=6.0), _computation(1250.0, 850.0))
    assert line == "Tuyến đang xem 15:00 · 1,25 km · đi vòng +400 m · nước sâu nhất ~6 cm"


def test_applied_route_summary_when_safe_route_is_the_shortest():
    line = panel.applied_route_summary(_slot(0), _computation(850.0, 850.0))
    assert "trùng tuyến ngắn nhất" in line and "đi vòng" not in line


def test_applied_route_summary_without_route_is_none():
    assert panel.applied_route_summary(_slot(0), None) is None


def test_plan_summary_strings_have_english():
    from src.ui import i18n

    for text in ("Tuyến đang xem", "đi vòng", "trùng tuyến ngắn nhất", "Xem đường đi", "Sửa điểm đi, điểm đến",
                 "Đóng kế hoạch", "Ẩn bảng tìm đường"):
        assert i18n.t(text, "en") != text, text


# ----------------------------------------------------------------------------- bố cục kế hoạch
def test_has_and_close_trip_plan(monkeypatch):
    state = {"trip_plan": {"result": object()}, "trip_plan_applied": 3}
    monkeypatch.setattr(panel.st, "session_state", state)
    assert panel.has_trip_plan() is True
    panel.close_trip_plan()
    assert panel.has_trip_plan() is False and "trip_plan_applied" not in state


# ----------------------------------------------------------------------------- ô triều Phú An
def test_tide_tile_says_until_when_the_table_has_data(monkeypatch):
    monkeypatch.setattr(hydrology_page, "flood_data_summary", lambda: {"tide_end": "2026-11-20 23:00:00"})
    assert hydrology_page._tide_missing_text(NOW) == "Bảng triều chỉ có số liệu đến 23:00 ngày 20/11/2026"


def test_tide_tile_generic_text_when_table_still_covers_now(monkeypatch):
    monkeypatch.setattr(hydrology_page, "flood_data_summary", lambda: {"tide_end": "2026-12-31 23:00:00"})
    assert hydrology_page._tide_missing_text(NOW) == "Bảng triều chưa có số liệu cho giờ này"
    monkeypatch.setattr(hydrology_page, "flood_data_summary", lambda: {"tide_end": None})
    assert hydrology_page._tide_missing_text(NOW) == "Bảng triều chưa có số liệu cho giờ này"


# ----------------------------------------------------------------------------- tự bật chế độ tối
@pytest.fixture
def fake_theme_st(monkeypatch):
    fake = NS(session_state={}, query_params={}, toggle=lambda *a, **k: None)
    scripts = []
    monkeypatch.setattr(theme_mode, "st", fake)
    monkeypatch.setattr(theme_mode, "embed_hidden_script", lambda html, key="": scripts.append(key))
    return fake, scripts


def test_first_visit_in_light_embeds_the_auto_dark_check(fake_theme_st):
    fake, scripts = fake_theme_st
    fake.session_state[theme_mode.DARK_MODE_KEY] = False
    theme_mode.render_theme_toggle()
    assert scripts == ["fa_hidden_js_theme"] and fake.query_params == {}


def test_dark_mode_writes_url_and_skips_the_check(fake_theme_st):
    fake, scripts = fake_theme_st
    fake.session_state[theme_mode.DARK_MODE_KEY] = True
    theme_mode.render_theme_toggle()
    assert fake.query_params == {"theme": "dark"} and scripts == []


def test_user_turning_dark_off_is_remembered_as_light(fake_theme_st):
    fake, scripts = fake_theme_st
    fake.session_state.update({theme_mode.DARK_MODE_KEY: False, theme_mode.USER_CHOICE_KEY: True})
    fake.query_params["theme"] = "dark"
    theme_mode.render_theme_toggle()
    assert fake.query_params == {"theme": "light"} and scripts == []


def test_auto_dark_script_runs_once_and_respects_url():
    script = theme_mode._AUTO_DARK_SCRIPT
    assert "prefers-color-scheme: dark" in script
    assert "searchParams.has('theme')" in script and "sessionStorage" in script
    assert ".st-key-ui_dark_mode" in script and "box.click()" in script


# ----------------------------------------------------------------------------- trình đọc màn hình
def test_embed_html_passes_alt_only_when_given(monkeypatch):
    calls = []
    monkeypatch.setattr(embed.st, "iframe", lambda html, height, **kw: calls.append(kw), raising=False)
    embed.embed_html("<p>x</p>", 300, alt="Bản đồ tuyến")
    embed.embed_html("<p>x</p>", 300)
    assert calls == [{"alt": "Bản đồ tuyến"}, {}]


def test_chart_alt_text_is_written_before_the_chart(monkeypatch):
    order = []
    monkeypatch.setattr(theme_mode.st, "markdown", lambda body, **kw: order.append(("md", body)))
    monkeypatch.setattr(theme_mode.st, "plotly_chart", lambda fig, **kw: order.append(("chart", kw)))
    theme_mode.themed_plotly_chart(object(), alt="Biểu đồ <mưa>", width="stretch")
    assert order[0] == ("md", '<p class="sr-only">Biểu đồ &lt;mưa&gt;</p>')
    assert order[1] == ("chart", {"width": "stretch"})


# ----------------------------------------------------------------------------- khung giải thích dữ liệu ngập
def test_flood_explainer_stays_collapsed_and_shows_warning_outside(monkeypatch):
    from src.ui import flood_data_explainer as fde

    seen = {}

    @contextmanager
    def fake_expander(label, **kw):
        seen["expanded"] = kw.get("expanded")
        yield

    fake = NS(caption=lambda text: seen.setdefault("caption", text), expander=fake_expander,
              markdown=lambda *a, **k: None)
    monkeypatch.setattr(fde, "st", fake)
    monkeypatch.setattr(fde, "flood_data_summary", lambda _p: {"tide_end": "2026-11-20 23:00:00"})
    monkeypatch.setattr(fde, "departure_datetime", lambda _d: NOW)
    fde.render_flood_data_explainer("heavy", 1.6, 15.0, 20.0, 5.0)
    assert seen["expanded"] is False
    assert seen["caption"].startswith("⚠️ Bảng triều chỉ có số liệu đến 23:00 ngày 20/11/2026")


# ----------------------------------------------------------------------------- gộp tab Bản đồ
def test_app_uses_the_single_map_page():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app_src = (root / "app.py").read_text(encoding="utf-8")
    assert "map_page.render_page_map(" in app_src
    assert "def _render_page_map" not in app_src and 'key="route_inputs"' not in app_src


def test_app_route_field_sync_writes_to_apps_own_state(monkeypatch):
    """`app._sync_route_field` phải ghi vào kho trạng thái của `app` (test khác thay `app.st` bằng đồ giả)."""
    import app

    state = {"dest_input": "RMIT", "origin_input": ""}
    monkeypatch.setattr(app, "st", NS(session_state=state))
    monkeypatch.setattr(map_page, "reset_searchbox", lambda _k: None)
    app._sync_route_field("ui_dest_field")
    assert state["_route_field_sync"] == ["ui_dest_field"]
    app._apply_route_field_sync()
    assert state["ui_dest_field"] == "RMIT" and "_route_field_sync" not in state
