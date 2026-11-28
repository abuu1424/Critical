"""Kiểm thử nút "Vị trí của tôi": đọc tọa độ dạng chữ, kiểm tra dữ liệu trình duyệt trả về, gắn vào tab Bản đồ."""

import pytest

from src.deterministic.coordinate_input import format_my_location, parse_coordinates
from src.deterministic.router import ALLOWED_BOUNDING_BOX
from src.deterministic.spatial_utils import SpatialService
from src.ui import my_location as ml


@pytest.mark.parametrize(("text", "expected"), [
    ("10.72950, 106.72100", (10.7295, 106.721)),
    ("10.7295,106.7210", (10.7295, 106.721)),
    ("Vị trí của tôi (10.73800, 106.70200)", (10.738, 106.702)),
    ("10.738; 106.702", (10.738, 106.702)),
    ("-33.868, 151.209", (-33.868, 151.209)),
])
def test_parse_coordinates_accepts_gps_text(text, expected):
    assert parse_coordinates(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", [
    None, "", "Lotte Mart Quận 7", "12.5, Quận 7", "Số 10.5, đường 3.2",
    "95.12345, 106.70000",  # vĩ độ ngoài [-90, 90]
    "10.73800, 206.70200",  # kinh độ ngoài [-180, 180]
    "1.2.345, 106.702",
])
def test_parse_coordinates_rejects_addresses_and_out_of_range(text):
    assert parse_coordinates(text) is None


def test_label_round_trips_through_geocoder():
    label = format_my_location(10.7380012, 106.7020049)
    assert label == "Vị trí của tôi (10.73800, 106.70200)"
    result = SpatialService.geocode_with_metadata(label)
    assert result is not None and result.source == "gps"
    assert result.coords == pytest.approx((10.738, 106.702))
    # địa danh thường vẫn đi qua bộ định vị ngoại tuyến như cũ
    assert SpatialService.geocode_with_metadata("Lotte Mart Quận 7").source == "offline"


def test_payload_inside_area_becomes_origin_label():
    label, error = ml.location_from_payload({"lat": 10.738, "lon": 106.702, "accuracy": 18.4})
    assert (label, error) == ("Vị trí của tôi (10.73800, 106.70200)", None)
    assert ml.accuracy_note({"accuracy": 18.4}) == " (sai số khoảng 18 m)"
    assert ml.accuracy_note({}) == ""


@pytest.mark.parametrize(("payload", "error"), [
    ({"lat": 10.80, "lon": 106.66}, "outside"),  # Gò Vấp: ngoài khung của router
    ({"lat": 21.03, "lon": 105.85}, "outside"),  # Hà Nội
    ({"lat": "10.7", "lon": 106.7}, "invalid"),
    ({"lat": True, "lon": 106.7}, "invalid"),
    ({"lat": float("nan"), "lon": 106.7}, "invalid"),
    ({"lon": 106.7}, "invalid"),
    ({"error": "denied"}, "denied"),
    ({"error": "timeout"}, "timeout"),
    ({"error": "something-else"}, "unavailable"),
])
def test_payload_errors(payload, error):
    assert ml.location_from_payload(payload) == (None, error)
    assert error in ml.ERROR_MESSAGES


def test_empty_payload_is_ignored():
    assert ml.location_from_payload(None) == (None, None)


def test_service_area_matches_router_box():
    box = ALLOWED_BOUNDING_BOX
    assert ml.in_service_area(box["min_lat"], box["min_lon"])
    assert ml.in_service_area(box["max_lat"], box["max_lon"])
    assert not ml.in_service_area(box["max_lat"] + 0.001, box["max_lon"])


def test_english_messages_exist_for_every_error():
    from src.ui.i18n import t
    for message in ml.ERROR_MESSAGES.values():
        assert t(message, "en") != message
    assert t("Dùng vị trí của tôi", "en") == "Use my location"


# ---- gắn vào tab Bản đồ: giả lập lượt chạy ngay sau khi trình duyệt trả vị trí

class _Rerun(Exception):
    pass


@pytest.fixture
def fake_streamlit(monkeypatch):
    from src.ui import map_page

    state = {"origin_input": "", "dest_input": ""}
    warnings = []
    monkeypatch.setattr(map_page.st, "session_state", state)
    monkeypatch.setattr(map_page.st, "warning", lambda msg, **_: warnings.append(msg))
    monkeypatch.setattr(map_page.st, "rerun", lambda: (_ for _ in ()).throw(_Rerun()))

    def run(payload, dest=""):
        state["dest_input"] = dest
        monkeypatch.setattr(map_page, "render_my_location_button", lambda: payload)
        try:
            map_page._render_my_location()
        except _Rerun:
            return True
        return False

    return run, state, warnings


def test_map_page_fills_origin_and_recomputes_when_destination_set(fake_streamlit):
    run, state, warnings = fake_streamlit
    assert run({"lat": 10.738, "lon": 106.702, "accuracy": 12}, dest="ĐH Tôn Đức Thắng") is True
    assert state["origin_input"] == "Vị trí của tôi (10.73800, 106.70200)"
    assert state["dir_route_refresh_pending"] is True
    assert state["ui_directory_notice"].endswith("(sai số khoảng 12 m)")
    assert not warnings


def test_map_page_without_destination_only_fills_origin(fake_streamlit):
    run, state, _ = fake_streamlit
    assert run({"lat": 10.738, "lon": 106.702}) is True
    assert "dir_route_refresh_pending" not in state


def test_map_page_outside_area_warns_and_keeps_origin(fake_streamlit):
    run, state, warnings = fake_streamlit
    state["origin_input"] = "Lotte Mart Quận 7"
    assert run({"lat": 21.03, "lon": 105.85}) is False
    assert state["origin_input"] == "Lotte Mart Quận 7"
    assert warnings == [ml.ERROR_MESSAGES["outside"]]


def test_map_page_no_click_does_nothing(fake_streamlit):
    run, state, warnings = fake_streamlit
    assert run(None) is False
    assert state["origin_input"] == "" and not warnings


def test_google_maps_link_sends_coordinates_for_my_location():
    from urllib.parse import parse_qs, urlsplit

    from src.ui.map_page import google_maps_dir_url

    query = parse_qs(urlsplit(google_maps_dir_url("Vị trí của tôi (10.73800, 106.70200)", "ĐH RMIT")).query)
    assert query["origin"] == ["10.73800,106.70200"]
    assert query["destination"] == ["ĐH RMIT, TP. Hồ Chí Minh"]
    assert query["travelmode"] == ["two-wheeler"]
