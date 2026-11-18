# Hướng dẫn giao diện v2 — FloodAware

Tài liệu cho cả nhóm khi thêm hoặc sửa giao diện. Người viết: Lâm (Frontend & Visualization), 11/2026.

## 1. Vì sao có giao diện v2

Người dùng thử báo giao diện "chưa đẹp". Khi kiểm tra trên Streamlit 1.67 có năm lỗi gốc:

| Lỗi | Nguyên nhân |
|---|---|
| Thanh tab trang hiện thành nút radio tròn | Streamlit 1.67 đổi DOM của `st.radio`: lựa chọn nằm trong `div[data-selected] > label[data-testid="stRadioOption"]`. Bộ chọn `radiogroup > label` trong `theme.css` không còn khớp. |
| Ô tick "Nước / Nhà / Đường" bị cắt chữ thành "N… Đ…" | Ba cột quá hẹp, có thêm biểu tượng "?" chiếm chỗ. |
| Thanh rỗng phía trên ô Điểm xuất phát | Khung `<div>` mở và đóng bằng hai `st.markdown` riêng. Streamlit không bọc widget bằng HTML tách đôi như vậy. |
| Vòng tròn "★ Khuyến nghị" đè lên chữ trong thẻ tuyến | Thẻ 2 cột quá hẹp và huy hiệu không xuống dòng được. |
| Tiêu đề thẻ biểu đồ ở trang Thủy văn vỡ 3 dòng | Streamlit áp cỡ chữ h3 mặc định (~28px) đè lên `.chart-card-title`. |

## 2. Quy tắc

1. **Lựa chọn nhiều mục dùng danh sách sổ xuống.**
   - Một lựa chọn: `st.selectbox`.
   - Bật/tắt nhiều mục: `st.popover` chứa `st.toggle`, giống "Lớp hiển thị" trên bản đồ.
   - Chỉ thanh tab trang giữ `st.radio`, vì test `test_stage4_sticky_header_and_pill_tabs` khóa CSS của nó. CSS v2 vẽ radio này thành thanh tab.
2. **Không bọc widget bằng HTML tách đôi.** Dùng `st.container(key="ten_khoi")` rồi viết CSS cho `.st-key-ten_khoi`. Ví dụ có sẵn: `route_inputs`, `map_panel`, `map_ai_fab`, `wx_toolbar`.
3. **Không gán sẵn giá trị widget nằm trong popover qua `st.session_state`.** Dùng tham số `value=`. Nội dung popover chỉ được dựng khi mở lần đầu, lúc đó widget lấy giá trị mặc định chứ không lấy giá trị gán sẵn.
4. **Chuyển trang bằng code:** đặt `st.session_state["page_pending"] = "PAGE_..."` rồi `st.rerun()`. `_init_session_state` đổi trang trước khi vẽ thanh tab.
5. **Màu chữ đạt WCAG AA (≥ 4,5:1).** Chữ phụ dùng `var(--v2-fg-muted)` (#475569) hoặc `var(--muted-text-on-page)`. Không dùng `--muted-text` (#64748B) cho chữ nhỏ trên nền xám.
6. **Biểu đồ:** mỗi biểu đồ một trục y, không dùng trục kép. Đường 2px, cột mảnh bo góc. Xem `build_temperature_chart` và `build_precipitation_chart` trong `src/ui/weather_page.py`.
7. **CSS mới viết vào `assets/ui_v2.css`, không sửa token trong `assets/theme.css`.** Test của nhóm khóa các token đó. File v2 được nạp sau nên ghi đè được.

## 3. Token (assets/ui_v2.css)

| Token | Giá trị | Dùng cho |
|---|---|---|
| `--v2-bg` | #F4F7FA | nền trang |
| `--v2-card` | #FFFFFF | thẻ, ô nhập |
| `--v2-muted` | #F1F5F9 | nền phụ (khung điểm đi/đến, hàng hover trong danh sách) |
| `--v2-border` / `--v2-border-strong` | #E2E8F0 / #CBD5E1 | viền thẻ / viền ô nhập |
| `--v2-fg` / `--v2-fg-2` / `--v2-fg-muted` | #0F172A / #334155 / #475569 | chữ chính / nhãn / chữ phụ |
| `--v2-primary` | #0F766E | nút chính, tab đang chọn, viền focus |
| `--v2-radius` / `--v2-radius-sm` | 12px / 10px | thẻ / ô nhập, nút |
| `--v2-ring` | 0 0 0 3px rgba(15,118,110,.22) | vòng focus |

## 4. Thành phần có sẵn

- **Thanh tab trang:** nền xám nhạt; tab đang chọn là ô trắng có bóng nhẹ, chữ xanh (kiểu Tabs của shadcn/ui).
- **Ô chọn:** cao 40px, bo 10px, viền #CBD5E1. Khi focus: viền xanh và vòng sáng. Danh sách sổ xuống bo 12px, mục đang chọn có dấu ✓.
- **Nút "Hỏi AI":** nằm ở góc phải dưới bản đồ, trong `_render_map_ai_fab(orchestrator)` của `app.py`.
  - "Hỏi ngay" trả lời ngay trong khung nhỏ, dùng chung `_handle_user_chat_submit` và lịch sử chat với tab Trợ lý AI.
  - "Mở trong Trợ lý AI" chuyển sang tab đó và gửi câu đang soạn.
- **Trang Dự báo thời tiết** (`src/ui/weather_page.py`):
  - Các khối HTML `.wx-*`: thẻ "Bây giờ", dải 24 giờ, danh sách 7 ngày, dòng ghi nguồn.
  - Dữ liệu lấy qua `src/weather/forecast_service.py`.

## 5. Dữ liệu thời tiết

- **Nguồn:**
  - Open-Meteo: không cần khóa API. Chọn được một mô hình (ECMWF, GFS, ICON, JMA) để số liệu khớp đúng mô hình đó.
  - MET Norway: cần User-Agent có thông tin liên hệ. Bộ đệm 3 giờ theo điều khoản của họ.
- **Hiển thị đúng số nhà cung cấp trả về.** Chỉ đổi đơn vị gió m/s → km/h cho MET Norway.
- **Bộ đệm dùng chung mọi người dùng:** Open-Meteo 10 phút, MET Norway 3 giờ. Trang tự làm mới mỗi 10 phút bằng `st.fragment(run_every=600)`.
- **Khi chạy test:** `WEATHER_LIVE_ENABLED=0`, mặc định theo `RAIN_LIVE_ENABLED` mà `tests/conftest.py` đã đặt = 0. Service sẽ không gọi mạng. Test dùng hàm `http_get` giả.
- **Khu vực** (`src/weather/areas.py`):
  - Tên phường/xã theo sắp xếp hành chính 2025, nhóm theo quận/huyện cũ.
  - Ô lưới của mô hình rộng 9–28 km, nên hai phường kề nhau có thể cho cùng số liệu.
- **Biểu tượng:** Meteocons của Bas Milius (giấy phép MIT), trong `assets/weather_icons/`, kèm file LICENSE.

## 6. Tham khảo thiết kế

- shadcn/ui (Tabs, Select, Card, Popover): https://github.com/shadcn-ui/ui
- Radix Colors (thang xám slate): https://github.com/radix-ui/colors
- Tremor (thẻ số liệu, dải nhiệt độ min–max): https://github.com/tremorlabs/tremor
- Meteocons: https://github.com/basmilius/weather-icons
