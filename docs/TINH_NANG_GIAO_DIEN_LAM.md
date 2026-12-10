# Tính năng giao diện FloodAware — phần của Lâm

Phạm vi: giao diện web Streamlit (`app.py`, `src/ui/`, `assets/*.css`) do Lâm làm.
Không gồm phần của bạn khác: thuật toán tìm đường và router (Huy, Nhật), trợ lý AI và nội dung câu trả lời chat (Quốc, `src/ai/`, `src/ui/chat_assistant.py`), CSDL, Firebase, dịch tự động (Hải). Giao diện chỉ gọi các phần đó và hiển thị kết quả.

Cập nhật: 10/12/2026.

---

## 1. Khung chung (mọi tab)

- **Đầu trang**: logo FloodAware, khu vực phục vụ (Quận 7, Quận 8, Nhà Bè; số tuyến đường), số điểm hay ngập, nhãn mức mưa đang tính.
  - Chế độ mưa "Tự động": nhãn lấy mưa thực tế Open-Meteo, cùng nguồn với bước tìm đường.
  - Điện thoại: đầu trang gọn một dòng (logo + mưa), ẩn các nhãn thống kê.
- **Thanh 4 tab**: Bản đồ & Tìm đường · Trợ lý & Báo ngập · Thủy văn & Địa hình · Dự báo thời tiết. Điện thoại ≤ 520px: xếp lưới 2×2.
- **Chọn ngôn ngữ**: Tiếng Việt / English (`src/ui/i18n.py`, `i18n_en.py`).
  - Dịch mọi nhãn, nút, ô chọn, biểu đồ Plotly; giữ đúng lựa chọn khi đổi ngôn ngữ.
  - Có sẵn bản dịch cho 4 ngôn ngữ khác trong code, đang tắt.
- **Chế độ tối**: công tắc Sáng/Tối; tự bật tối khi máy đang để tối; biểu đồ đổi màu theo (`theme_mode.py`, `theme_dark.css`).
- **Khung "Lưu ý" cố định cuối mọi tab**: kết quả chỉ là ước lượng, không đảm bảo 100% không ngập.
- **Chống sập trang** (`safe_render.py`): một phần lỗi thì chỉ phần đó hiện thông báo thân thiện, phần còn lại vẫn dùng được. Không nạp được dữ liệu thì báo rõ thư mục cần kiểm tra.
- **Không phụ thuộc mạng cho biểu tượng**: dùng font biểu tượng Streamlit có sẵn, wifi yếu vẫn hiện đúng.
- **Trợ năng**: mô tả ẩn cho trình đọc màn hình ở bản đồ và biểu đồ; kiểm axe-core WCAG 2.1 AA 0 lỗi; tôn trọng chế độ giảm chuyển động.

## 2. Tab Bản đồ & Tìm đường (`map_page.py`, `maps.py`)

### Form tìm đường
- Ô **Điểm xuất phát / Điểm đến** có gợi ý địa chỉ khi gõ (`address_searchbox.py`): gộp tên trùng của cùng một chỗ, ưu tiên tên chuẩn có dấu.
- Nút **✕** xóa từng ô, nút **⇅** đổi chiều đi/đến.
- **Dùng vị trí của tôi** (`my_location.py`): lấy GPS trình duyệt, tự tính lại tuyến nếu đã có điểm đến; báo rõ khi bị từ chối quyền, hết giờ hoặc ở ngoài khu vực.
- Dán **tọa độ** trực tiếp vào ô nhập.
- Chọn **phương tiện** (Xe ga / Xe số / Ô tô, kèm mực nước chịu được), **thời tiết** (Tự động / Mưa lớn / vừa / nhỏ / Khô ráo), thanh **chấp nhận đi vòng tối đa (%)**.
- Nút **Tìm đường an toàn**: bị khóa khi thiếu điểm, kèm dòng hướng dẫn. Lỗi thì báo dưới nút, giữ tuyến cũ.
- Nút **Thử ngay**: chạy kịch bản Lotte Mart Q7 → ĐH Tôn Đức Thắng khi mưa lớn + triều cường.
- **Tuyến mẫu & danh bạ đường** (số đường đếm tự động từ dữ liệu, hiện 2.090): 2 tuyến mẫu, 3 kịch bản (Khô ráo, Mưa lớn, Mưa + Triều), đặt điểm đi/đến từ danh bạ đường.
- Điện thoại: tìm đường xong tự cuộn tới bản đồ.

### Bản đồ
- **Chưa tìm đường**: bản đồ tình hình ngập.
  - Lớp "Nơi hay ngập (2022–2026)": 100 điểm, chấm màu gọn theo độ sâu; bấm vào xem chi tiết và phạm vi ảnh hưởng.
  - Lớp "Báo ngập 24 giờ qua" (chấm lớn viền trắng).
  - Bật/tắt từng lớp; dòng ghi chú đếm số điểm.
- **Đã có tuyến**: 4 chế độ bản đồ.
  - Bản đồ 3D đô thị: cột nước ngập, nhà 3D, hai tuyến.
  - Bản đồ 2D lộ trình.
  - Bản đồ ORS (OpenRouteService).
  - Địa hình 3D.
- **Lớp hiển thị** (popover): vùng nước ngập, nhà & công trình 3D, tuyến gợi ý.
- **Toàn màn hình** cho bản đồ.
- **Chú giải độ sâu ngập**: < 10 cm An toàn · 10–30 cm Nhẹ · 30–100 cm Cảnh báo · > 100 cm Nguy hiểm.
- **Dải kết quả trên bản đồ**: độ dài, đi vòng, nước sâu nhất, % giảm rủi ro của tuyến ít ngập và tuyến ngắn nhất.
- Nút nổi **Hỏi trợ lý** ở góc bản đồ: "Hỏi ngay" trả lời tại chỗ, "Mở trong tab Trợ lý", gợi ý hỏi tiếp.

### Kết quả tuyến
- **Hai thẻ so sánh** Ngắn nhất / Ít ngập nhất: độ dài, thời gian, độ sâu dự kiến, mức dễ ngập (/100), đi vòng.
  - Hai tuyến trùng nhau thì gộp một thẻ.
  - Nước vẫn vượt mức xe thì ghi "Chỉ tham khảo" thay vì "Đề xuất".
- **Đi vòng thực tế** so với mức người dùng chấp nhận.
- **Tuyến hiển thị trên bản đồ**: cả 2 tuyến / chỉ tuyến an toàn / chỉ tuyến ngắn nhất.
- **Chỉ đường từng chặng**: biểu tượng rẽ trái/phải; cảnh báo router hiện có dấu (`router_text.py`); tuyến chỉ để tham khảo thì hiện hộp cảnh báo.
- **Mở trong Google Maps** và **Sao chép link** (chép thật vào clipboard, `copy_button.py`).
- **Số liệu ngập này từ đâu?** (`flood_data_explainer.py`): giải thích nguồn số liệu, cảnh báo khi giờ đi vượt quá bảng triều.
- **Nếu mưa to hơn thì sao?** (`rain_sensitivity_panel.py`): chạy lại cùng tuyến ở 4 mức mưa, bảng nước sâu nhất, % đi vòng, kết luận tuyến hỏng từ mức nào.
- **Lên kế hoạch theo dự báo** (`trip_plan_panel.py`):
  - Chọn khoảng giờ, bật/tắt tính triều cường.
  - Bảng so sánh các giờ đi; gợi ý giờ ít ngập nhất.
  - Cột "Xem đường đi" vẽ tuyến của giờ được chọn.
  - Bố cục riêng khi đang có kế hoạch (Sửa điểm đi/đến, Đóng kế hoạch).

## 3. Tab Trợ lý & Báo ngập (`ai_report_page.py`)

### Khung chat (giao diện; nội dung trả lời do module AI của Quốc)
- Khung hội thoại có giờ gửi, lời chào, câu hỏi mẫu khi còn trống.
- Nút **Mở nhanh** sau câu trả lời (xem tuyến trên bản đồ 3D, mặt cắt cao độ, dự báo 7 ngày); nhãn gọn, không emoji.
- **Gợi ý hỏi tiếp**, 3 nút chủ đề (Tìm đường, Kiểm tra mưa, Cách báo ngập), mục **Câu hỏi mẫu theo chủ đề**.
- Điểm đi/đến mà trợ lý hiểu được tự điền vào form ở tab Bản đồ.

### Báo ngập
- Ô đường/địa điểm có gợi ý; nút **Báo tại vị trí của tôi** (GPS, `report_location.py`).
- Báo cáo gắn vào đoạn đường gần nhất (≤ 60 m) khi vị trí đủ chính xác; dòng ghi chú nói rõ gắn vào đoạn nào trước khi gửi.
- Chọn **mức ngập thấy được** (không chọn sẵn), nút **Gửi báo cáo**.
- Giải thích luật xác nhận: ≥ 3 báo cáo trong 60 phút.
- **Báo cáo mới nhất** dạng dòng thời gian (báo cáo mới nhất đã quá 24 giờ thì ghi rõ là đã cũ): số thứ tự, tên đường, thời gian tương đối, nhãn mức ngập.
- **Đăng nhập để đồng bộ báo cáo (tùy chọn)**: khung giao diện đăng nhập Email / Đăng ký / Google / Ẩn danh; chỉ hiện khi đã cấu hình Firebase.

## 4. Tab Thủy văn & Địa hình (`hydrology_page.py`, `charts.py`)

- **4 thẻ số**: mực triều Phú An, mức mưa đang tính, mực nước xe chịu được, nước sâu nhất trên tuyến ngắn nhất.
  - Triều tính theo giờ Việt Nam; bảng triều thiếu giờ này thì ghi rõ bảng có số liệu đến khi nào.
  - Khi kịch bản demo dùng mức triều khác, thẻ ghi thêm mực triều theo lịch lúc này.
- **Biểu đồ triều Phú An**: 24 giờ qua + 48 giờ tới từ bảng `tide_schedule`, 3 mức báo động, mốc "Bây giờ" khớp số trên thẻ.
- **Các mức ngập dùng trong app**: 4 mức kèm giải thích.
- **Độ cao mặt đường dọc tuyến**: so sánh hai tuyến, mặt nước ngập, ngưỡng chết máy theo xe, mốc giao lộ.
- **Địa hình 3D quanh tuyến** (DEM), nút đặt lại góc nhìn.
- Chưa có tuyến: khung giải thích hai biểu đồ trên cần một tuyến, nút **Xem với tuyến mẫu** chạy kịch bản demo rồi quay lại tab này.

## 5. Tab Dự báo thời tiết (`weather_page.py`)

- Chọn **11 khu vực** (phường/xã sau sắp xếp 2025), **nguồn dữ liệu** (Open-Meteo hoặc MET Norway), **mô hình dự báo** (tự chọn, ECMWF, GFS, ICON, JMA); nút **Làm mới**.
- **Thẻ "Bây giờ"**: nhiệt độ, cảm giác như, cao/thấp, mưa hiện tại, độ ẩm, gió (hướng), gió giật, mây, UV (thang WHO), giờ mặt trời mọc/lặn.
  - Nền động theo thời tiết (nắng, mây trôi, mưa rơi, chớp, sao đêm), chỉ dùng CSS.
- **Gợi ý tìm đường**: "Đang mưa X mm/giờ, khi tìm đường app tính là …", nút **Tìm đường với mức mưa này**.
- **24 giờ tới**: dải kéo ngang (nhiệt độ, % khả năng mưa), biểu đồ nhiệt độ và lượng mưa theo giờ.
- Tự làm mới mỗi 10 phút; có trạng thái đang tải và nút "Thử lại" khi không có dữ liệu.

## 6. Công cụ hỗ trợ demo

- `scripts/kiem_tra_truoc_demo.py`: kiểm thư viện, dữ liệu (`PRAGMA quick_check`), khóa AI có dùng được không (không in giá trị), mạng tới nền bản đồ / Open-Meteo / Gemini / Nominatim, chạy thử tuyến demo.
- Bộ test giao diện (`tests/test_lam_*.py`): chạy `app.py` thật bằng AppTest, không có mạng; cả 4 tab vẽ hết trang, không lỗi bị che.
