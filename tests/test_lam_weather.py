"""Test cho trang Dự báo thời tiết (Lâm): đọc đúng số của nhà cung cấp, không gọi mạng."""

from datetime import date, datetime

import pytest

from src.weather import forecast_service as fs
from src.weather.areas import AREAS, AREAS_BY_KEY, DEFAULT_AREA_KEY

AREA = AREAS_BY_KEY["tan_my"]
NOW = datetime(2026, 11, 18, 15, 5)

OPEN_METEO_SAMPLE = {
    "latitude": 10.75, "longitude": 106.75, "elevation": 4.0,
    "current": {
        "time": "2026-11-18T15:00", "interval": 900, "temperature_2m": 31.4, "relative_humidity_2m": 66,
        "apparent_temperature": 36.2, "is_day": 1, "precipitation": 0.6, "rain": 0.6, "weather_code": 63,
        "cloud_cover": 88, "wind_speed_10m": 11.5, "wind_direction_10m": 200, "wind_gusts_10m": 24.1,
    },
    "hourly": {
        "time": ["2026-11-18T15:00", "2026-11-18T16:00", "2026-11-18T19:00"],
        "temperature_2m": [31.4, 30.9, 28.0],
        "precipitation_probability": [70, 85, None],
        "precipitation": [2.4, 8.1, 0.0],
        "weather_code": [63, 65, 1],
        "is_day": [1, 1, 0],
    },
    "daily": {
        "time": ["2026-11-18", "2026-11-19"],
        "weather_code": [65, 2],
        "temperature_2m_max": [32.1, 33.0],
        "temperature_2m_min": [25.2, 25.0],
        "precipitation_sum": [18.4, 0.3],
        "precipitation_probability_max": [90, 20],
        "sunrise": ["2026-11-18T05:53", "2026-11-19T05:53"],
        "sunset": ["2026-11-18T17:28", "2026-11-19T17:28"],
        "uv_index_max": [8.1, 9.0],
    },
}


def _met_entry(t, temp, symbol1=None, p1=None, symbol6=None, p6=None, symbol12=None):
    data = {"instant": {"details": {"air_temperature": temp, "relative_humidity": 80.0, "wind_speed": 3.0,
                                    "wind_from_direction": 180.0, "cloud_area_fraction": 90.0}}}
    if symbol1:
        data["next_1_hours"] = {"summary": {"symbol_code": symbol1}, "details": {"precipitation_amount": p1}}
    if symbol6:
        data["next_6_hours"] = {"summary": {"symbol_code": symbol6}, "details": {"precipitation_amount": p6}}
    if symbol12:
        data["next_12_hours"] = {"summary": {"symbol_code": symbol12}}
    return {"time": t, "data": data}


MET_SAMPLE = {
    "geometry": {"type": "Point", "coordinates": [106.7185, 10.729, 3]},
    "properties": {
        "meta": {"updated_at": "2026-11-18T06:12:40Z"},
        "timeseries": [
            _met_entry("2026-11-18T08:00:00Z", 30.0, "heavyrainshowers_day", 9.2, "rain", 14.0, "rain"),
            _met_entry("2026-11-18T09:00:00Z", 29.0, "lightrain", 1.1),
            _met_entry("2026-11-18T18:00:00Z", 25.0, None, None, "partlycloudy_night", 0.0),   # 01:00 ngày 19
            _met_entry("2026-11-19T06:00:00Z", 32.5, None, None, "fair_day", 0.4, "fair_day"),  # 13:00 ngày 19
        ],
    },
}


@pytest.fixture(autouse=True)
def _fresh_cache():
    fs.clear_cache()
    yield
    fs.clear_cache()


def test_areas_cover_the_three_old_districts_with_valid_coordinates():
    groups = {a.group for a in AREAS}
    assert groups == {"Quận 7 (cũ)", "Quận 8 (cũ)", "Nhà Bè (cũ)"}
    assert DEFAULT_AREA_KEY in AREAS_BY_KEY
    assert len(AREAS_BY_KEY) == len(AREAS)
    for a in AREAS:
        assert 10.5 < a.latitude < 10.9 and 106.5 < a.longitude < 106.9


def test_open_meteo_values_are_passed_through_unchanged():
    f = fs.parse_open_meteo(OPEN_METEO_SAMPLE, AREA, "ecmwf_ifs025", NOW)
    c = f.current
    assert (c.temperature_c, c.apparent_c, c.humidity_pct, c.wind_kmh, c.gust_kmh) == (31.4, 36.2, 66, 11.5, 24.1)
    assert c.rain_rate_mm_h == 2.4  # 0,6 mm trong 15 phút → 2,4 mm/giờ
    assert c.label == "Mưa vừa" and c.icon == "rain"
    assert f.model_label.startswith("ECMWF")
    assert [h.precipitation_probability for h in f.hourly] == [70, 85, None]
    assert f.hourly[2].icon == "partly-cloudy-night"
    assert f.daily[0].day == date(2026, 11, 18) and f.daily[0].precipitation_sum_mm == 18.4
    assert f.daily[0].sunset == datetime(2026, 11, 18, 17, 28)
    assert "Open-Meteo" in f.attribution


def test_open_meteo_request_uses_vietnam_time_and_selected_model():
    params = fs.open_meteo_params(AREA, "gfs_seamless")
    assert params["timezone"] == "Asia/Ho_Chi_Minh" and params["models"] == "gfs_seamless"
    assert "models" not in fs.open_meteo_params(AREA, "best_match")
    assert "precipitation_probability" in params["hourly"]


def test_open_meteo_error_response_is_reported():
    with pytest.raises(fs.WeatherUnavailable):
        fs.parse_open_meteo({"error": True, "reason": "bad model"}, AREA, "x", NOW)
    with pytest.raises(fs.WeatherUnavailable):
        fs.parse_open_meteo({"hourly": {}}, AREA, "best_match", NOW)


def test_met_norway_converts_utc_and_wind_units_only():
    f = fs.parse_met_norway(MET_SAMPLE, AREA, NOW)
    c = f.current
    assert c.time == datetime(2026, 11, 18, 15, 0)  # 08:00Z → 15:00 giờ VN
    assert c.temperature_c == 30.0 and c.rain_rate_mm_h == 9.2
    assert c.wind_kmh == 10.8  # 3 m/s
    assert c.label == "Mưa rào to" and c.icon == "partly-cloudy-day-rain"
    assert f.provider_updated_at == datetime(2026, 11, 18, 13, 12, 40)
    assert [h.time.hour for h in f.hourly] == [15, 16]
    d18, d19 = f.daily
    assert d18.precipitation_sum_mm == pytest.approx(10.3)
    assert d19.precipitation_sum_mm == 0.4  # hai khối 6 giờ (01:00 và 13:00 giờ VN): 0,0 + 0,4
    assert (d19.temp_min_c, d19.temp_max_c) == (25.0, 32.5)
    assert d19.label == "Ít mây"


def test_met_symbol_and_wmo_descriptions():
    assert fs.describe_met_symbol("heavyrainandthunder")[1] == "thunder"
    assert fs.describe_met_symbol("clearsky_night") == ("Trời quang", "clear", False)
    assert fs.describe_met_symbol(None)[0] == "Không rõ"
    assert fs.describe_wmo(95) == ("Dông", "thunder")
    assert fs.describe_wmo(1234)[1] == "unknown"


def test_icons_exist_for_every_group():
    for group in ("clear", "partly", "overcast", "fog", "drizzle", "showers", "rain", "sleet", "snow", "thunder", "unknown"):
        for day in (True, False):
            name = fs.icon_name(group, day)
            assert (fs.ICON_DIR / f"{name}.svg").is_file(), name
    assert fs.icon_data_uri("rain").startswith("data:image/svg+xml;base64,")
    assert (fs.ICON_DIR / "LICENSE").is_file()


def test_cache_respects_provider_terms_and_offline_switch(monkeypatch):
    calls = []

    def fake_get(url, params, headers):
        calls.append(url)
        assert "FloodAware" in headers["User-Agent"]
        return MET_SAMPLE if "met.no" in url else OPEN_METEO_SAMPLE

    clock = [1000.0]
    get = lambda p, m="best_match": fs.get_forecast(AREA, p, m, http_get=fake_get, now=NOW, clock=lambda: clock[0])
    get("met_norway")
    clock[0] += 2 * 3600
    get("met_norway")
    assert len(calls) == 1  # MET Norway: không gọi lại trong 3 giờ
    get("open_meteo")
    clock[0] += 11 * 60
    get("open_meteo")
    assert len(calls) == 3  # Open-Meteo: làm mới sau 10 phút

    monkeypatch.setenv("WEATHER_LIVE_ENABLED", "0")
    fs.clear_cache()
    with pytest.raises(fs.WeatherUnavailable):
        fs.get_forecast(AREA, "open_meteo")


def test_network_errors_become_weather_unavailable():
    def broken(url, params, headers):
        raise ConnectionError("down")

    with pytest.raises(fs.WeatherUnavailable, match="Open-Meteo"):
        fs.get_forecast(AREA, "open_meteo", http_get=broken)
    with pytest.raises(ValueError):
        fs.get_forecast(AREA, "unknown")


def test_rain_rate_maps_to_routing_rain_level():
    assert fs.rain_level_from_rate(None) is None
    assert fs.rain_level_from_rate(0.0) == "none"
    assert fs.rain_level_from_rate(1.0) == "light"
    assert fs.rain_level_from_rate(5.0) == "medium"
    assert fs.rain_level_from_rate(9.2) == "heavy"


# ---------------------------------------------------------------- trang Dự báo thời tiết + giao diện v2
from src.ui import weather_page as wp  # noqa: E402


def test_weather_page_formatting_helpers():
    assert wp.fmt_num(None) == "—" and wp.fmt_num(7.94, 1, " mm") == "7,9 mm"
    assert wp.wind_direction_vn(225) == "Tây Nam" and wp.wind_direction_vn(359) == "Bắc"
    assert wp.wind_direction_vn(None) == ""
    today = date(2026, 11, 18)
    assert [wp.day_name_vn(date(2026, 11, d), today) for d in (18, 19, 20)] == ["Hôm nay", "Ngày mai", "Thứ Sáu"]
    assert wp.uv_label(9.1) == "Rất cao" and wp.uv_label(None) == ""
    assert wp.flood_hint(None)[0] is None
    level, text = wp.flood_hint(9.2)
    assert level == "heavy" and "Mưa lớn" in text


def test_weather_page_blocks_show_provider_numbers():
    f = fs.parse_open_meteo(OPEN_METEO_SAMPLE, AREA, "best_match", NOW)
    card = wp.current_card_html(f, f.daily[0])
    assert "31°" in card and "2,4 mm/giờ" in card and "Mưa vừa" in card and "17:28" in card
    assert "data:image/svg+xml;base64," in card
    hours = wp.upcoming_hours(f, NOW, 24)
    assert [h.time.hour for h in hours] == [15, 16, 19]
    strip = wp.hourly_strip_html(hours)
    assert "Bây giờ" in strip and "85%" in strip
    days = wp.daily_list_html(f.daily, NOW.date())
    assert "Hôm nay" in days and "18,4 mm" in days
    src = wp.provenance_html(f)
    assert "Open-Meteo" in src and "CC BY 4.0" in src
    assert len(wp.build_temperature_chart(hours).data) == 1
    rain_fig = wp.build_precipitation_chart(hours)
    assert rain_fig.data[0].type == "bar" and "yaxis2" not in rain_fig.layout.to_plotly_json()


def test_app_replaces_parameter_page_with_weather_and_supports_page_jumps(monkeypatch):
    from types import SimpleNamespace

    import app

    assert app.PAGE_KEYS[-1] == "PAGE_WEATHER" and "PAGE_VERIFICATION" not in app.PAGE_KEYS
    assert not hasattr(app, "_render_page_verification_and_parameters")
    state = {"page_pending": "PAGE_AI_REPORT", "active_page": "PAGE_VERIFICATION"}
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=state))
    app._init_session_state()
    assert state["active_page"] == state["ui_top_page_nav"] == "PAGE_AI_REPORT"
    assert "page_pending" not in state


def test_ui_v2_stylesheet_is_loaded_after_theme():
    import inspect

    from src.ui import liquid_glass_theme as theme

    css = theme._UI_V2_CSS_PATH.read_text(encoding="utf-8")
    for token in ('label[data-testid="stRadioOption"]', ".st-key-map_ai_fab", '[role="listbox"]', ".wx-now"):
        assert token in css
    src = inspect.getsource(theme.inject_liquid_glass_css)
    assert src.index("load_theme_css_text") < src.index("_UI_V2_CSS_PATH")


# ---------------------------------------------------------------- tự chuyển nguồn khi lỗi
def _reset_fallback_state():
    fs.clear_cache()
    fs.reset_offline_mode()


def test_fallback_switches_to_other_provider_when_first_fails():
    _reset_fallback_state()
    calls = []

    def get(url, params, headers):
        calls.append(url)
        if "open-meteo" in url:
            raise ConnectionError("down")
        return MET_SAMPLE

    r = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=get, now=NOW)
    assert r.status == "fallback" and r.forecast.provider == "met_norway"
    assert "MET Norway" in r.message and "open_meteo" in r.errors
    assert "tự chuyển" in r.forecast.update_note


def test_fallback_reverse_direction_and_ok_path():
    _reset_fallback_state()

    def get(url, params, headers):
        if "met.no" in url:
            raise ConnectionError("down")
        return OPEN_METEO_SAMPLE

    r = fs.get_forecast_with_fallback(AREA, "met_norway", http_get=get, now=NOW)
    assert r.status == "fallback" and r.forecast.provider == "open_meteo"
    _reset_fallback_state()
    ok = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=lambda u, p, h: OPEN_METEO_SAMPLE, now=NOW)
    assert ok.status == "ok" and ok.message == ""


def test_all_sources_down_uses_stale_cache_then_offline_mode():
    _reset_fallback_state()
    clock = [1000.0]
    fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=lambda u, p, h: OPEN_METEO_SAMPLE, now=NOW,
                                  clock=lambda: clock[0])
    clock[0] += 3600  # quá hạn bộ đệm

    def down(url, params, headers):
        raise ConnectionError("down")

    r = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=down, now=NOW, clock=lambda: clock[0])
    assert r.status == "stale" and r.forecast is not None and "cũ" in r.forecast.update_note
    assert fs.in_offline_mode(lambda: clock[0])

    calls = []
    r2 = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=lambda *a: calls.append(a), now=NOW,
                                       clock=lambda: clock[0] + 10)
    assert r2.status == "stale" and not calls  # đang ngoại tuyến: không gọi mạng nữa
    _reset_fallback_state()


def test_all_sources_down_without_cache_is_offline_and_retry_resets():
    _reset_fallback_state()

    def down(url, params, headers):
        raise ConnectionError("down")

    r = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=down, now=NOW)
    assert r.status == "offline" and r.forecast is None and "ngoại tuyến" in r.message
    assert set(r.errors) == {"open_meteo", "met_norway"}
    fs.reset_offline_mode()
    assert not fs.in_offline_mode()
    r = fs.get_forecast_with_fallback(AREA, "open_meteo", http_get=lambda u, p, h: OPEN_METEO_SAMPLE, now=NOW)
    assert r.status == "ok"
    _reset_fallback_state()


def test_weather_scene_and_animation_layer():
    from src.ui.weather_page import scene_layer_html, weather_scene

    assert weather_scene("clear-day", True) == "clear"
    assert weather_scene("clear-night", False) == "clear-night"
    assert weather_scene("partly-cloudy-day", True) == "partly"
    assert weather_scene("overcast-day", True) == "cloudy"
    assert weather_scene("rain", True) == "rain"
    assert weather_scene("thunderstorms-day-rain", True) == "storm"
    assert "wx-fx-sun" in scene_layer_html("clear")
    assert "wx-fx-drop" in scene_layer_html("rain") and "wx-fx-cloud" in scene_layer_html("rain")
    assert "wx-fx-flash" in scene_layer_html("storm")
    assert "wx-fx-star" in scene_layer_html("clear-night")
