"""Kiểm thử bản đồ 3D với tuyến đi quanh co và danh bạ đường (phần giao diện)."""

from types import SimpleNamespace

from src.ui.maps import _polyline_cumulative_m, fit_view_state, profile_positions


def _path(coords, profile_dists, sinks):
    profile = [
        SimpleNamespace(cumulative_distance_m=d, elevation_m=2.5 - s, sink_depth_m=s)
        for d, s in zip(profile_dists, sinks)
    ]
    return SimpleNamespace(coordinates=coords, elevation_profile=profile)


# Tuyến hình chữ U: đi lên bắc, sang đông, rồi quay xuống nam (≈ 330 m mỗi cạnh).
U_ROUTE = [
    (10.7300, 106.7000), (10.7315, 106.7000), (10.7330, 106.7000),
    (10.7330, 106.7015), (10.7330, 106.7030),
    (10.7315, 106.7030), (10.7300, 106.7030),
]


def test_profile_positions_follow_the_whole_winding_route():
    # 6 cạnh trên 7 điểm hình học, nên chỉ số của hồ sơ và của tọa độ không trùng nhau.
    path = _path(U_ROUTE, [100, 200, 300, 400, 500, 600], [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    placed = profile_positions(path)
    assert len(placed) == 6
    lats = [p[0] for p in placed]
    lons = [p[1] for p in placed]
    # Cột phải trải dọc cả tuyến, không dồn về phần đầu: điểm cuối ở nhánh đi xuống phía đông.
    assert lons[-1] > 106.7020 and lats[-1] < 10.7320
    assert lats[0] < 10.7315 and lons[0] == 106.7000
    # Điểm giữa nằm trên nhánh ngang phía bắc.
    assert any(abs(lat - 10.7330) < 1e-9 for lat in lats)


def test_profile_positions_are_midpoints_of_each_edge():
    straight = [(10.7300, 106.7000), (10.7400, 106.7000)]
    path = _path(straight, [500, 1000], [0.0, 0.5])
    (lat_a, _, _), (lat_b, _, _) = profile_positions(path)
    assert abs(lat_a - 10.7325) < 1e-6
    assert abs(lat_b - 10.7375) < 1e-6


def test_profile_positions_empty_when_no_data():
    assert profile_positions(_path([], [], [])) == []
    assert profile_positions(_path(U_ROUTE, [], [])) == []


def test_fit_view_zooms_out_for_long_detours():
    short_trip = fit_view_state([(10.7300, 106.7000), (10.7380, 106.7040)])
    long_detour = fit_view_state([(10.7300, 106.7000), (10.7380, 106.7040), (10.7700, 106.7400)])
    assert long_detour["zoom"] < short_trip["zoom"]
    assert 12.5 <= long_detour["zoom"] <= 16.5
    # Tâm phải nằm giữa mọi điểm, kể cả điểm xa nhất của tuyến vòng.
    assert abs(long_detour["latitude"] - (10.7300 + 10.7700) / 2) < 1e-9
    assert abs(long_detour["longitude"] - (106.7000 + 106.7400) / 2) < 1e-9


def test_fit_view_handles_a_single_point():
    v = fit_view_state([(10.7300, 106.7000)])
    assert v["zoom"] == 16.5


def test_polyline_length_is_cumulative():
    cum = _polyline_cumulative_m(U_ROUTE)
    assert cum[0] == 0.0
    assert all(b > a for a, b in zip(cum, cum[1:]))
    assert 900 < cum[-1] < 1300


def test_directory_count_is_computed_not_hardcoded(tmp_path):
    import shutil
    from pathlib import Path

    from src.ui.address_autocomplete import AddressAutocompleteService

    root = Path(__file__).resolve().parents[1]
    db_copy = tmp_path / "flood_route.db"  # bộ test chỉ cho dùng SQLite ở thư mục tạm
    shutil.copy(root / "data" / "processed" / "flood_route.db", db_copy)
    svc = AddressAutocompleteService(db_path=str(db_copy))
    label = svc.street_count_label()
    assert label.replace(".", "") == str(svc.street_count())
    assert len(svc.directory_labels()) == svc.street_count() + len(svc._landmark_catalog)
    assert svc.street_count() > 300  # danh bạ liệt kê đủ, không cắt còn 300 mục

    app_src = (root / "app.py").read_text(encoding="utf-8")
    assert "2.256" not in app_src
    assert "_street_catalog[:300]" not in app_src
