# Kế hoạch cải thiện câu trả lời thời tiết và mưa

## Mục tiêu

Trả lời đúng phạm vi câu hỏi của người dùng tại Quận 7, Quận 8 và Nhà Bè: câu hỏi về mưa có câu trả lời ngắn; câu hỏi về thời tiết có thêm các điều kiện hiện tại đã được kiểm tra. Mọi con số phải có nguồn, vị trí và thời điểm hiệu lực. Dữ liệu mưa đưa vào bộ tìm đường vẫn là đầu vào có nguồn rõ ràng; LLM chỉ hiểu ý định và diễn đạt, không tạo số liệu hoặc quyết định tuyến.

## Hiện trạng đã xác minh

- `src/database/open_meteo_rain.py` chỉ lấy biến `rain`. Theo tài liệu Open-Meteo, biến này không gồm `showers`; `precipitation` gồm cả mưa rào.
- `src/ai/area_status.py` dùng một điểm mẫu cho mỗi khu vực và suy ra "☀️ Trời khô ráo" khi lượng `rain` bằng 0, dù chưa lấy mã điều kiện trời.
- `fetch_rain_snapshot_resilient()` có thể dùng `current.time` của chính phản hồi để đặt lại mốc kiểm tra độ mới. Lỗi nguồn bị bắt chung, không có loại lỗi an toàn để chẩn đoán.
- Nhánh chat WEATHER thông thường gọi AI tối đa một lần để hiểu ý định, rồi dùng mẫu câu ngắn. Không có lượt AI thứ hai để diễn đạt trong nhánh này. Chưa có số đo chứng minh AI là nút thắt tốc độ.

## Quyết định thiết kế

1. Giữ hợp đồng `RainSnapshot`/`fetch()` cho pipeline định tuyến. Tính lượng mưa từ `precipitation` với đúng đơn vị và khoảng thời gian; kiểm tra lại ngưỡng phân loại vì giá trị đầu vào có thể đổi.
2. Dùng mốc thời gian độc lập và đáng tin cậy để kiểm tra độ mới. Nếu đồng hồ máy lệch hoặc phản hồi quá cũ, trả trạng thái không có dữ liệu hiện tại; không xác nhận độ mới bằng timestamp của chính dữ liệu cần kiểm tra.
3. Lấy các trường thời tiết bổ sung từ cùng một phản hồi API và kiểm tra riêng từng trường. Trả lời "mưa không?" ngắn; trả lời "thời tiết thế nào?" có nhiệt độ, cảm giác như, độ ẩm, gió và điều kiện trời nếu có dữ liệu hợp lệ.
4. Không suy ra trời nắng từ lượng mưa bằng 0; không suy ra đường không ngập từ thời tiết. Khi API lỗi, không trình bày mức mưa mặc định như quan trắc hiện tại.
5. Đo độ trễ và chất lượng trước khi thêm đường xử lý nhanh, nguồn thứ hai hoặc dữ liệu nhiều điểm.

## Thứ tự thực hiện

### Việc 1 — Sửa số liệu mưa và trạng thái nguồn

**Phụ thuộc:** Không có. **Phạm vi:** Vừa (4–5 file).

Thay dữ liệu mưa đầu vào bằng tổng `precipitation`, giữ đầu ra `RainSnapshot` tương thích với router. Kiểm tra đơn vị, khoảng thời gian, giá trị không hợp lệ và độ mới bằng mốc độc lập. Phân biệt lỗi mạng, timeout, dữ liệu sai và dữ liệu cũ bằng mã lỗi an toàn; UI nói "chưa có dữ liệu mưa hiện tại", còn nhánh định tuyến nếu phải dùng mức mặc định phải ghi rõ đó là giả định.

**Tiêu chí đạt:**

- `rain=0` nhưng `showers>0` không còn cho kết luận "không mưa"; giá trị `precipitation` được đổi đúng từ mm/khoảng sang mm/giờ.
- Phản hồi cũ, sai đơn vị hoặc API lỗi không tạo ra lượng mưa hiện tại giả; không ghi URL/key hoặc nội dung lỗi nhạy cảm vào log.
- Các ngưỡng 0 / 2,5 / 7,5 mm/giờ và kết quả định tuyến được kiểm tra lại; không gọi LLM trong logic tất định.

**Kiểm chứng:** `venv/Scripts/python.exe -m pytest tests/test_live_rain.py tests/test_area_status.py -q`; thêm ca định tuyến dùng `precipitation`, API lỗi và dữ liệu cũ.

**File dự kiến:** `src/database/open_meteo_rain.py`, `src/ai/area_status.py`, `src/orchestrator/pipeline_orchestrator.py`, `tests/test_live_rain.py`, `tests/test_area_status.py`.

### Việc 2 — Bổ sung dữ kiện thời tiết từ cùng phản hồi

**Phụ thuộc:** Việc 1. **Phạm vi:** Nhỏ (2 file).

Tạo kiểu dữ liệu thời tiết hiện tại riêng, đồng thời giữ `RainSnapshot` cho router. Đọc nhiệt độ, nhiệt độ cảm nhận, độ ẩm, gió và mã điều kiện trời từ cùng phản hồi Open-Meteo; trường thiếu hoặc sai chỉ bị bỏ qua ở phần trình bày liên quan, không biến thành số giả và không cần gọi API lần hai.

**Tiêu chí đạt:**

- Một lần lấy dữ liệu cung cấp cả lượng mưa và các trường thời tiết hợp lệ.
- Mỗi trường có kiểm tra kiểu, đơn vị và thời điểm; trường thiếu không làm mất dữ liệu mưa hợp lệ.

**Kiểm chứng:** Mở rộng `tests/test_live_rain.py` cho phản hồi đầy đủ, thiếu trường, sai đơn vị và thời điểm cũ.

**File dự kiến:** `src/database/open_meteo_rain.py`, `tests/test_live_rain.py`.

### Việc 3 — Trả lời theo đúng loại câu hỏi

**Phụ thuộc:** Việc 2. **Phạm vi:** Vừa (5 file).

Phân biệt câu hỏi mưa, thời tiết tổng quát và ngập đường. Với thời tiết tổng quát, hiển thị các trường hợp lệ cùng điểm mẫu, giờ hiệu lực và nguồn; với câu hỏi mưa, trả lời gọn. Giữ cảnh báo rằng điểm mẫu không đại diện toàn quận và dữ liệu thời tiết không xác nhận ngập đường. Không hiển thị biểu tượng nắng nếu `weather_code` không hỗ trợ.

**Tiêu chí đạt:**

- "Quận 7 đang mưa không?" trả lời ngắn; "Thời tiết Quận 7 thế nào?" trả lời đủ các trường có dữ liệu.
- Câu hỏi ngập không nhận khẳng định ngập/không ngập chỉ từ lượng mưa; câu hỏi tìm đường kèm thời tiết vẫn trả lời cả hai phần.
- Mọi con số hiển thị đều thuộc snapshot đã kiểm tra; thiếu nguồn thì trả lời "chưa có dữ liệu".

**Kiểm chứng:** `venv/Scripts/python.exe -m pytest tests/test_area_status.py tests/test_chat_ui_concise.py tests/test_conversation_context.py -q`; thử thủ công Q7/Q8/Nhà Bè, câu nối tiếp và tuyến kèm mưa.

**File dự kiến:** `src/ai/area_status.py`, `src/ui/chat_assistant.py`, `src/ai/conversation_context.py`, `tests/test_area_status.py`, `tests/test_conversation_context.py`. Chạy bài `test_chat_ui_concise.py` hiện có ở điểm kiểm tra; chỉ sửa bài đó nếu hợp đồng hiển thị thực sự đổi.

## Điểm kiểm tra sau Việc 1–3

- Chạy toàn bộ kiểm thử offline và các kiểm tra CI hiện có; không giảm ngưỡng hoặc bỏ bài kiểm thử lỗi.
- Kiểm tra trên trình duyệt với API thành công, timeout và offline. Câu trả lời nêu đúng nguồn/giờ/vị trí; không có số liệu hoặc cam kết an toàn bịa ra.
- Đo thời gian toàn lượt chat và số lần gọi API trên cùng bộ câu hỏi trước/sau. Chỉ tối ưu bước hiểu ý định bằng AI nếu số đo cho thấy nó là nút thắt.
- Ghi kết quả thực đo và thay đổi vào `docs/WORKLOG.md` trước PR; thực hiện trên nhánh riêng theo `Agent.md`.

## Để sau bản đầu

Dự báo 1–3 giờ, lấy nhiều điểm dọc tuyến, nguồn dữ liệu thứ hai, hiệu chuẩn bằng quan trắc địa phương và AI tìm kiếm web. Chỉ chọn mục tiếp theo sau khi đo sai số, độ trễ và tỷ lệ lỗi nguồn của bản đầu.

## Rủi ro và giới hạn

- `precipitation` có thể lớn hơn `rain`, làm đổi mức mưa và tuyến. Phải kiểm tra lại ngưỡng và kết quả tuyến bằng dữ liệu mẫu có nguồn.
- Điểm tham chiếu cố định không đại diện toàn quận. Câu trả lời luôn nêu vị trí mẫu.
- Dự báo mô hình không phải phép đo tại mặt đường. Không dùng nó để cam kết tuyến không ngập.

## Nguồn đối chiếu

- [Open-Meteo Forecast API](https://open-meteo.com/en/docs): định nghĩa `rain`, `showers`, `precipitation`, các biến thời tiết hiện tại và mô hình dữ liệu.
