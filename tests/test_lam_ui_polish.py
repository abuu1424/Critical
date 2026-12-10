"""Test các sửa nhỏ giao diện (10/12/2026): nhãn biểu đồ ở giao diện tối, icon ngày/đêm theo giờ mọc/lặn."""
import copy
from datetime import datetime

from src.ui.theme_mode import _is_dark_hex
from src.weather import forecast_service as fs
from tests.test_lam_weather import AREA, NOW, OPEN_METEO_SAMPLE


def test_chu_xam_toi_duoc_doi_mau_con_chu_do_canh_bao_giu_nguyen():
    assert _is_dark_hex("#1B2430")  # chữ tối đặt cho nền trắng: phải đổi sang chữ sáng ở giao diện tối
    assert _is_dark_hex("#000")
    assert not _is_dark_hex("#C8382E")  # đỏ "Ngưỡng chết máy": giữ màu cảnh báo
    assert not _is_dark_hex("#FFFFFF")
    assert not _is_dark_hex("rgba(0,0,0,1)")  # không phải hex: không đụng tới


def test_icon_theo_gio_dung_gio_mat_troi_moc_thay_vi_co_is_day():
    data = copy.deepcopy(OPEN_METEO_SAMPLE)
    hourly = data["hourly"]
    n = len(hourly["time"])
    # 06:00 đã sau giờ mọc 05:53 nhưng cờ is_day báo 0; 05:00 trước giờ mọc nhưng cờ báo 1.
    hourly["time"] = ["2026-11-18T05:00", "2026-11-18T06:00"] + hourly["time"][2:]
    hourly["is_day"] = [1, 0] + hourly["is_day"][2:]
    assert len(hourly["time"]) == n
    f = fs.parse_open_meteo(data, AREA, "best_match", NOW)
    by_time = {h.time: h.icon for h in f.hourly}
    code_group = fs.describe_wmo(hourly["weather_code"][1])[1]
    assert by_time[datetime(2026, 11, 18, 6, 0)] == fs.icon_name(code_group, True)
    code_group0 = fs.describe_wmo(hourly["weather_code"][0])[1]
    assert by_time[datetime(2026, 11, 18, 5, 0)] == fs.icon_name(code_group0, False)
