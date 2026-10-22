
# Quy Tắc Dự Án Flood-Aware Route Assistant (CSC10014)

## 1. Kiến trúc & Ranh giới AI (Hard Constraints)

- Luôn tuân thủ pipeline 7 bước: `REQUEST` → `UNDERSTAND` → `ROUTE` → `RETRIEVE/COMPUTE` → `REASON` → `VERIFY` → `RESPOND/ACT`.
- LLM chỉ được phép gọi trong `src/ai/` để trích xuất JSON đầu vào và diễn đạt câu trả lời đầu ra.
- Tuyệt đối không dùng LLM để tính điểm rủi ro ngập, chọn nhánh routing, hay tìm đường đi. Mọi logic trong `src/deterministic/` phải là hàm tất định (deterministic), không gọi mạng, và kiểm thử độc lập được bằng `pytest`.
- Mọi kết quả trả về cho người dùng phải kèm thông điệp ước lượng rủi ro, không bao giờ khẳng định "đảm bảo 100% không ngập".

## 2. Quy chuẩn Code & Bảo mật (Safeguards)

- Ngôn ngữ: Python 3.10+, bắt buộc dùng `type hints` và `docstring` ngắn gọn giải thích công thức/thuật toán.
- Không bao giờ lưu API key hoặc thông tin nhạy cảm vào code; chỉ đọc qua biến môi trường (`.env`) và cung cấp file `.env.example`.
- Mọi lời gọi LLM phải có `timeout`, kiểm tra schema đầu ra, và luôn có hàm `fallback` tĩnh khi API lỗi hoặc hết quota.
- Không tự sinh số liệu đánh giá giả tạo trong báo cáo hoặc test.

## 3. Quy trình Git & Kiểm thử của Nhóm

- Không commit/push trực tiếp vào nhánh `main`.
- Mỗi tính năng/sửa lỗi làm trên nhánh riêng: `feat/<ten-module>`, `fix/<ten-loi>`, `docs/<ten-tai-lieu>`, `test/<ten-test>`.
- Mỗi hàm tính toán trong `src/deterministic/` (cắt mặt cắt DEM, tính điểm rủi ro, Dijkstra/A*, routing 4 nhánh) phải có `unit test` đi kèm trong `tests/`.
