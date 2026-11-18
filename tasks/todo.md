# Việc cần làm: cải thiện AI thời tiết

- [x] Việc 1: Sửa nguồn mưa sang `precipitation`, kiểm tra độ mới độc lập, phân loại lỗi nguồn an toàn. Phụ thuộc: không có. Kiểm chứng: `tests/test_live_rain.py`, `tests/test_area_status.py`, ca ngưỡng 0 / 2,5 / 7,5 mm/giờ và tuyến.
- [x] Việc 2: Tạo dữ kiện thời tiết có kiểu rõ ràng từ cùng phản hồi API, giữ hợp đồng `RainSnapshot` cho router. Phụ thuộc: Việc 1. Kiểm chứng: phản hồi đủ/thiếu/sai trường trong `tests/test_live_rain.py`, chỉ một lần gọi API.
- [x] Việc 3: Phân biệt câu hỏi mưa, thời tiết và ngập; trả lời theo dữ kiện có nguồn, thời điểm và điểm mẫu. Phụ thuộc: Việc 2. Kiểm chứng: `tests/test_area_status.py`, `tests/test_chat_ui_concise.py`, `tests/test_conversation_context.py` và thử Q7/Q8/Nhà Bè.

## Điểm kiểm tra

- [x] Toàn bộ 556 kiểm thử offline đạt khi chạy không gắn coverage; ba benchmark riêng đạt; ngưỡng coverage đạt khi tách thêm hai bài đo tốc độ.
- [ ] Lệnh CI nguyên dạng trên Windows: hai bài đo tốc độ có thể vượt ngưỡng khi gắn coverage; giữ nguyên ngưỡng và kiểm chứng trên CI Linux.
- [ ] Thử trên trình duyệt: API thành công, API lỗi, offline, hỏi thời tiết, hỏi mưa, hỏi ngập và hỏi tuyến kèm mưa.
- [ ] Ghi thời gian p50/p95 của toàn lượt chat, số lần gọi API và kết quả kiểm chứng trước/sau; chỉ lập việc tối ưu tiếp theo từ số đo.
- [x] Cập nhật `docs/WORKLOG.md` trên nhánh riêng.
- [ ] Tạo PR sau khi chủ nhánh chọn thời điểm đưa thay đổi lên GitHub.
