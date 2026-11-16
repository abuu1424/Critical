# Rà soát riêng phần Quốc sau khi đồng bộ main

Nhánh `feat/quoc-gemini-intent` đã hợp nhất `origin/main` tại `016ff22`. Sau khi xác định lại phạm vi, mã nguồn của Huy, Nhật và Lâm trong `app.py`, `src/deterministic/pathfinder.py`, `src/deterministic/edge_splitter.py`, `src/deterministic/router.py`, `src/deterministic/spatial_utils.py`, `src/orchestrator/pipeline_orchestrator.py`, `src/ui/charts.py`, `src/ui/liquid_glass_theme.py` và `src/ui/maps.py` được trả về đúng phiên bản `main`. Các test hiện có của những phần này cũng được trả về `main`. Hai file CSDL và HTML cục bộ được giữ nguyên ngoài commit.

Phần Quốc giữ lại để rà soát: `src/ai/`, `src/schemas/pipeline_schemas.py`, hội thoại AI trong `src/ui/chat_assistant.py`, hàm kiểm chứng thuần `src/deterministic/route_verifier.py`, test QA, CI offline và tài liệu Quốc. Chưa tích hợp hàm kiểm chứng thuần vào thuật toán của Nhật hoặc UI của Lâm trong phạm vi chỉnh sửa này.

## Phát hiện trong phần Quốc

1. `src/ai/fallback_rules.py`: `Báo ngập: Huỳnh Tấn Phát ngập 300cm` và `-5cm` đều trở thành báo cáo đại diện 20 cm. Hàm trích xuất trả `None` cho cả trường hợp không có số lẫn số sai, rồi nhánh REPORT tự điền 20 cm. Cần phân biệt hai trường hợp trước khi lưu.
2. `src/schemas/pipeline_schemas.py`: `route_status` mặc định `unverified` là bảo thủ và đúng hợp đồng. Tuy nhiên thuật toán phiên bản `main` chưa đưa bằng chứng `route_verification` vào kết quả; do đó các test QA của Quốc về WARN và tuyến tham khảo chưa thể đạt nếu không có PR tích hợp của Huy/Nhật/Lâm.
3. `src/ai/response_generator.py` và `src/ui/chat_assistant.py`: mẫu phản hồi và chat dùng trạng thái tuyến, vì vậy cần kiểm thử lại sau khi nhóm tích hợp trạng thái vào pipeline. Không nên sửa test để giả vờ tuyến đã được kiểm chứng.
4. `tests/conftest.py`: fixture cấm SQLite ngoài thư mục tạm. Hai test demo cũ ghi HTML vào `data/processed/` tương đối nhưng không tạo thư mục tạm, gây `FileNotFoundError`. Đây là vấn đề fixture cần Quốc xử lý trong PR QA riêng.

## Kiểm thử sau khi trả file của nhóm về main

`python -m pytest tests -q --disable-warnings --maxfail=8`: **341 passed, 8 failed**, dừng tại 8 lỗi (chưa phải tổng số lỗi của toàn bộ suite). Trong tám lỗi có: một kiểm tra chuẩn hóa địa chỉ của phần định tuyến, hai lỗi xuất HTML thiếu thư mục tạm, hai kiểm tra hợp đồng REPORT/tuyến Quốc chưa được pipeline main tích hợp, hai kiểm tra nhánh WARN và một test autocomplete phụ thuộc CSDL có sẵn. Không dùng kết quả 361 passed trước khi khôi phục file của nhóm làm bằng chứng cho trạng thái hiện tại.

Để nghiệm thu phần Quốc độc lập, trước hết chạy test AI/schema/guardrail và `verify_selected_edges`. Test xuyên pipeline phải được đánh giá cùng PR tích hợp của Huy/Nhật/Lâm. Chưa push bản điều chỉnh này lên remote.
