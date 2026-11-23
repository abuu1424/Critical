
# Quy Tắc Dự Án Flood-Aware Route Assistant (CSC10014)

## 1. Kiến trúc & Ranh giới AI (Hard Constraints)

- Luôn tuân thủ pipeline 7 bước: `REQUEST` → `UNDERSTAND` → `ROUTE` → `RETRIEVE/COMPUTE` → `REASON` → `VERIFY` → `RESPOND/ACT`.
- LLM chỉ được phép gọi trong `src/ai/` để trích xuất JSON đầu vào và diễn đạt câu trả lời đầu ra.
- Tuyệt đối không dùng LLM để tính điểm rủi ro ngập, chọn nhánh routing, hay tìm đường đi. Mọi logic trong `src/deterministic/` phải là hàm tất định (deterministic), không gọi mạng, và kiểm thử độc lập được bằng `pytest`.
- Mọi kết quả trả về cho người dùng phải kèm thông điệp ước lượng rủi ro, không bao giờ khẳng định "đảm bảo 100% không ngập".

## 2. Quy chuẩn Code & Bảo mật (Safeguards)

- Ngôn ngữ: Python 3.10+, bắt buộc dùng `type hints` và `docstring` ngắn gọn giải thích công thức/thuật toán.
- Không bao giờ lưu API key hoặc thông tin nhạy cảm vào code; chỉ đọc qua biến môi trường (`.env`) và cung cấp file `.env.example`.
- Mọi lời gọi LLM phải có `timeout` và kiểm tra schema đầu ra. Chat trực tuyến thử Groq rồi Gemini trong ngân sách 10 giây; nếu cả hai không trả kết quả đủ căn cứ, hỏi lại hoặc báo AI tạm chưa phản hồi, không tự nhận đã hiểu bằng quy tắc tĩnh. Hàm `fallback` tĩnh vẫn có cho chế độ offline được chọn rõ ràng và cho kiểm thử.
- Không tự sinh số liệu đánh giá giả tạo trong báo cáo hoặc test.

## 3. Quy trình Git & Kiểm thử của Nhóm

- Tuyệt đối không commit/push trực tiếp vào nhánh `main`.
- Mỗi tính năng/sửa lỗi làm trên nhánh riêng: `feat/<ten-ban>-<tinh-nang>`, `fix/<ten-ban>-<loi>`, `docs/<ten-ban>-<tai-lieu>`, `test/<ten-ban>-<test>`.
- **Cam kết Commit & PR minh bạch:** Mọi thành viên khi push code phải giải thích rõ ràng việc mình đã làm theo mẫu commit template (`git config commit.template .gitmessage`) và điền đầy đủ thông tin vào Pull Request theo [`.github/pull_request_template.md`](.github/pull_request_template.md).
- **Nhật ký tiến độ:** Cập nhật công việc vào [`docs/WORKLOG.md`](docs/WORKLOG.md) mỗi khi hoàn thành tính năng hoặc trước khi mở PR.
- **Tài liệu hướng dẫn:** Xem chi tiết cẩm nang hướng dẫn vai trò và quy trình tại [`docs/HUONG_DAN_THANH_VIEN.md`](docs/HUONG_DAN_THANH_VIEN.md).
- Mỗi hàm tính toán trong `src/deterministic/` (cắt mặt cắt DEM, tính điểm rủi ro, Dijkstra/A*, routing 5 nhánh) bắt buộc phải có `unit test` đi kèm trong `tests/` và chạy pass 100% trước khi tạo PR.
