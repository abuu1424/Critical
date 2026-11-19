# Thay đổi: trang Dự báo thời tiết tự chuyển nguồn khi lỗi

Nhánh `feat/weather-auto-fallback` (dựa trên `feat/ui-ai-bubble-vertical`, PR #2).

## Vấn đề
Khi Open-Meteo không phản hồi (mất mạng, bị chặn, quá thời gian), trang chỉ hiện "Chưa tải được dự báo thời tiết" và người dùng phải tự đổi nguồn.

## Hành vi mới
Khi lỗi, trang tự đi theo thứ tự:

| Bước | Điều kiện | Kết quả | Trạng thái |
|---|---|---|---|
| 0 | Nguồn người dùng chọn hoạt động | Hiện như bình thường | `ok` |
| 1 | Nguồn chọn lỗi | Tự thử nguồn uy tín còn lại (Open-Meteo ⇄ MET Norway). Hiện khung xanh "Đã tự chuyển nguồn dự báo" và ghi rõ nguồn đang dùng ở dòng "Nguồn" | `fallback` |
| 2a | Mọi nguồn lỗi, đã có số liệu tải trước đó | Hiện số liệu đã tải gần nhất, khung vàng "Đang hiển thị số liệu cũ", kèm giờ tải | `stale` |
| 2b | Mọi nguồn lỗi, chưa có số liệu nào | Chế độ ngoại tuyến: tạm ngừng gọi mạng 5 phút, khung vàng giải thích, bộ tìm đường vẫn chạy với mức mưa người dùng chọn | `offline` |

Ở bước 2, nút "Thử lại các nguồn" thoát chế độ ngoại tuyến và gọi lại ngay. Trang cũng tự làm mới mỗi 10 phút như trước, nên sẽ tự thử lại sau khi hết 5 phút tạm ngừng.

## File thay đổi
- `src/weather/forecast_service.py`: thêm `ForecastResult`, `get_forecast_with_fallback()`, `in_offline_mode()`, `reset_offline_mode()`. `get_forecast()` giữ nguyên.
- `src/ui/weather_page.py`: `_render_body` dùng hàm mới, thêm `_status_notice()` và nút "Thử lại các nguồn".
- `assets/ui_v2.css`, `assets/theme_dark.css`: kiểu `.wx-notice-info` / `.wx-notice-warn` (sáng và tối).
- `tests/test_lam_weather.py`: 4 test mới cho 3 bước (chuyển nguồn hai chiều, số liệu cũ, ngoại tuyến và thử lại).

## Lưu ý
- Chỉ có hai nguồn trong `PROVIDERS` (Open-Meteo, MET Norway). Thêm nguồn mới vào `PROVIDERS` sẽ tự nằm trong chuỗi chuyển nguồn.
- Khi chuyển nguồn, mô hình Open-Meteo đã chọn (ECMWF, GFS...) không áp dụng cho nguồn dự phòng.
- Bộ đệm và trạng thái ngoại tuyến nằm trong bộ nhớ tiến trình, dùng chung mọi người dùng như bộ đệm cũ.
- `WEATHER_LIVE_ENABLED=0` vẫn hoạt động: được xử lý như mọi nguồn đều lỗi.
- Ảnh demo bước chuyển nguồn dùng dữ liệu mẫu của test (không phải số liệu thật), vì môi trường chụp ảnh bị chặn cả hai nguồn.

## Kiểm thử
`pytest`: 582 passed.
