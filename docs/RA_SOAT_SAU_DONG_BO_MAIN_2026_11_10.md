# Rà soát nhánh Quốc sau đồng bộ main — 10/11/2026

## Phạm vi và phiên bản

- Nhánh làm việc: `feat/quoc-gemini-intent`, trước đồng bộ là `d2f18e2`.
- Đã fetch và hợp nhất `origin/main` tại `016ff22`, bao gồm thay đổi của Huy và Nhật.
- Giữ lịch sử năm commit của Quốc; không rebase hay force-push.
- Có nhánh dự phòng `backup/quoc-before-main-sync-20261110` và bản sao hai file CSDL/HTML cục bộ. Thay đổi cục bộ của hai file này không đưa vào commit merge.
- Rà soát luồng AI/schema/REPORT, kiểm chứng tuyến, các điểm giao nhau với UI mới và kiểm thử offline. Chưa kiểm định thực địa, chưa chạy provider thật hoặc benchmark toàn mạng OSM.

## Xung đột và lỗi tích hợp đã xử lý

1. Hợp nhất bảy file xung đột, giữ giao diện bốn tab và thuật toán mới cùng hợp đồng kiểm chứng của Quốc.
2. Giữ `_depth_unknown` khi tối ưu RAM. Trước sửa, giá trị mặc định phục vụ hiển thị có thể bị hiểu thành bằng chứng độ sâu vì cờ này bị xóa. Test có và không chia cạnh đều xác nhận tuyến còn `unverified`.
3. Thẻ kết quả nhận tham số `max_detour_pct` của giao diện mới; không phục hồi số độ sâu gán cứng hoặc nhãn khuyến nghị vô điều kiện.
4. Timeline mới chỉ hiển thị chỉ dẫn và liên kết điều hướng khi `route_presentation(...).can_navigate`; test dùng cả chuỗi chỉ dẫn tồn dư để xác nhận tuyến tham khảo không lộ chỉ dẫn.
5. Giữ điều kiện đồng thuận của main trước cập nhật đồ thị trong RAM và log lỗi đã loại nội dung ngoại lệ của Quốc. Test báo cáo đơn lẻ không đổi đồ thị đạt.
6. Tab kiểm chứng báo CSDL chưa sẵn sàng nếu thiếu bảng, thay vì dừng ứng dụng khi khởi động không có dữ liệu.
7. Test autocomplete sử dụng SQLite tạm chứa 2.000 tên đường **tổng hợp**, giữ kiểm tra tải danh mục lớn và tìm đúng một tên từ CSDL; đây không phải bằng chứng có 2.000 đường thật.
8. Streamlit AppTest dùng IPC loopback trên Windows; bộ chặn mạng chỉ cho phép kết nối loopback này, tiếp tục chặn truy cập mạng ngoài và SQLite ngoài thư mục tạm.

## Phát hiện còn cần sửa

### P1 — Fallback biến số độ sâu không hợp lệ thành báo cáo 20 cm

Vị trí: `src/ai/fallback_rules.py`, `_extract_report_depth_cm` và nhánh REPORT trong `extract`.

Tái hiện bằng `StaticFallbackExtractor.extract(...)`:

| Đầu vào | Kết quả hiện tại |
|---|---|
| Báo ngập: Huỳnh Tấn Phát ngập 300cm | `report_depth_cm=20`, `representative` |
| Báo ngập: Huỳnh Tấn Phát ngập -5cm | `report_depth_cm=20`, `representative` |
| Báo ngập: Huỳnh Tấn Phát ngập 35cm | `report_depth_cm=35`, `user_numeric` |

Hàm trả `None` cho cả trường hợp không có số và số sai giới hạn; nhánh REPORT sau đó chọn SHALLOW mặc định. Schema nghiêm ngặt không ngăn được dữ liệu đã bị biến thành số hợp lệ trước đó. Cần phân biệt thiếu số với số không hợp lệ và yêu cầu nhập lại trước khi ghi báo cáo. Phụ trách: Quốc, phối hợp Huy.

### P1 — VERIFY thất bại vì đi vòng nhưng UI vẫn cho chỉ dẫn

Vị trí: `src/orchestrator/pipeline_orchestrator.py`, nhánh `distance_overhead_percent > 50.0`; `src/ui/route_presentation.py`.

Fixture ba nút có tuyến trực tiếp 50 m, độ sâu 0,30 m; tuyến qua nút giữa gồm hai cạnh 100 m, sâu 0,05 m. Với xe ga, kết quả đi vòng **300%**, `route_status=meets_threshold`, `verification.is_valid=False`, lỗi `DETOUR_EXCEEDS_50_PERCENT`, nhưng `can_navigate=True`.

Trạng thái độ sâu hiện không bao hàm giới hạn đi vòng; kết quả kiểm chứng tổng thể không được truyền tới bộ trình bày. Ngoài ra slider giới hạn đi vòng chỉ truyền vào thẻ kết quả, chưa truyền tới `compute_routes`; pipeline vẫn dùng 50%. Cần thống nhất hợp đồng giới hạn và điều kiện cho chỉ dẫn trên mọi đầu ra. Phụ trách: Huy, Nhật, Lâm; Quốc viết test.

### P1 — Provenance gắn nhãn OSM cho cả đồ thị tổng hợp

Vị trí: `src/deterministic/pathfinder.py`, `compute_routes`, trường `network_source`.

Ngay fixture ba nút tự tạo trên cũng trả `OpenStreetMap Road Graph (Q7, Q8, Nhà Bè) - 100% LineString Geometry`. Constructor còn có fallback hành lang khi thiếu GraphML. Nhãn nguồn đang là chuỗi cố định, không thể dùng để chứng minh dữ liệu của lần chạy. Cần lấy manifest/snapshot từ đồ thị thực tế và gắn nhãn mô phỏng rõ ràng. Phụ trách: Hải, Nhật, Huy.

### P1 — Đồng thuận vẫn có thể cập nhật cả đường theo tên

Vị trí: `src/database/db_manager.py`, `insert_user_feedback`; `src/deterministic/pathfinder.py`, `apply_community_feedback_to_graph`.

Main đã sửa lỗi một báo cáo làm đổi đồ thị RAM. Tuy nhiên, đủ ba bản ghi cùng chuỗi vị trí/trạng thái trong 60 phút vẫn kích hoạt đồng thuận, không xác minh nguồn độc lập; SQL cập nhật theo tên đường và RAM khớp chuỗi con trên tên cạnh. Một báo cáo về một đoạn có thể lan sang nhiều đoạn khi đạt số bản ghi. Cần chỉ cập nhật cạnh đã định vị đủ rõ và phân biệt số bản ghi với số nguồn độc lập. Phụ trách: Hải, Huy, Nhật.

### P2 — CI coverage còn phụ thuộc test thời gian

`tests/test_ui_and_feedback.py::test_benchmark_runner_100_queries_sla` vẫn yêu cầu trung bình <50 ms trong cùng lượt coverage. Lần đo này là 51,504 ms nên test thất bại dù test chức năng và coverage đạt. Không sửa/ngầm nâng ngưỡng hoặc skip test. Cần tách bộ benchmark có p50/p95 và môi trường khỏi cổng chức năng/coverage. Phụ trách: Quốc.

### P2 — UI kiểm chứng còn hiển thị bằng chứng gán cứng

`app.py`, phần thẻ thống kê cuối tab kiểm chứng: `6.851 ms`, `99/100` và `143/143` là chuỗi cố định, không đọc từ kết quả kiểm thử/benchmark của bản chạy. Cần thay bằng artifact có phiên bản và thời điểm, hoặc nhãn ví dụ; không dùng ảnh chụp tab này làm bằng chứng nghiệm thu. Phụ trách: Lâm, Quốc, Huy.

## Kết quả kiểm thử thực tế

Môi trường: Windows 11 build 26300, Python 3.12.10; pytest 9.2.0, pytest-cov 7.1.0, NetworkX 3.7, Pydantic 2.14.3, Streamlit 1.66.1.

- `python -m pytest tests -q --disable-warnings`: **361 passed, 0 failed, 0 skipped**, 12,60 s.
- Lượt có `--cov=src/deterministic --cov-branch`: **360 passed, 1 failed, 0 skipped**, 24,80 s. Test thất bại là test SLA nêu trên.
- Coverage toàn bộ `src/deterministic`: **94,89% dòng**, **88,03% nhánh**; script kiểm tra ngưỡng đạt. Không loại module.
- Sáu ca hồi quy mới: bảo toàn thiếu độ sâu có/không chia cạnh, khởi động bốn tab, timeline với ba trạng thái tuyến.
- Kiểm tra whitespace cho phần khác biệt so với `origin/main` (`git diff --cached --check origin/main`) và biên dịch mã nguồn đạt. So với HEAD cũ còn cảnh báo whitespace trong file mới từ main (CSS, tài liệu, CSV); không thay dữ liệu chỉ để xóa cảnh báo này.
- Đồ thị của kiểm thử là fixture trong RAM/hành lang mặc định trong thư mục tạm; không dùng CSDL cục bộ và không chứng minh chất lượng/hiệu năng toàn mạng OSM.
- Thời gian chạy suite và số liệu dưới coverage không được diễn giải thành benchmark vận hành. Chưa chạy CI Ubuntu từ remote.

Kết luận nghiệm thu: đã đồng bộ và xử lý lỗi tích hợp; chưa thể tuyên bố toàn bộ kế hoạch nâng cấp hoặc CI đều đạt khi các phát hiện trên còn mở.
