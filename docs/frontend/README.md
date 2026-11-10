# Frontend & Trực quan hóa — Flood-Aware Route Assistant

Phụ trách: **Phạm Thành Lâm** (Nhóm 01, CSC10014)

Giao diện Web Streamlit gồm: khung hỏi đường tiếng Việt, panel tham số (xe, mưa, giờ), một thẻ kết quả (câu trả lời, cảnh báo, 3 chỉ số so sánh), ba tab Bản đồ / Mặt cắt dọc / Chi tiết, nút phản hồi sau chuyến đi và xử lý đủ 5 nhánh Router.


## Chạy

```bash
pip install -r requirements-frontend.txt
streamlit run app.py
```

- Mở thẳng kịch bản demo: `http://localhost:8501/?scenario=1` (khô ráo), `=2` (mưa lớn), `=3` (mưa lớn kèm triều cường).
- Ép dùng dữ liệu minh họa kể cả khi đã có pipeline: `FAR_FORCE_DEMO=1 streamlit run app.py` (dùng làm phương án dự phòng khi demo).
- Kiểm thử: `pytest tests/frontend -q` (52 test, gồm cả chạy toàn bộ app bằng `AppTest`).

## Cấu trúc

```
app.py                          Bố cục trang, trạng thái phiên, gọi adapter
src/frontend/
  view_models.py                Hợp đồng dữ liệu UI (Pydantic v2): RouteResult, RouteView, ProfilePoint...
  backend_adapter.py            Cầu nối duy nhất tới Pipeline 7 bước và bảng user_feedback
  demo_data.py                  Dữ liệu MINH HỌA tất định + 3 kịch bản demo
  map_view.py                   Bản đồ Folium: ranh giới khu vực, 2 tuyến, rốn ngập, nhãn điểm đi/đến
  elevation_profile.py          Mặt cắt dọc Plotly: 2 tuyến, vùng nước, vạch mực nước, vạch ngưỡng xe, hover
  kpi.py                        Tính chỉ số so sánh P_short / P_safe (hàm thuần)
  styles.py, theme.py           CSS, bảng màu, khối HTML (thẻ kết quả, chỉ số, chú giải)
tests/frontend/test_frontend.py
.streamlit/config.toml          Theme
```

## Đối chiếu với kế hoạch 6 tuần

| Ngày | Nhiệm vụ của Lâm | Ở đâu |
|---|---|---|
| T1 Thứ 2 | Wireframe giao diện | `docs/frontend/WIREFRAME.md` |
| T1 Thứ 3 | Khung Streamlit 2 cột | `app.py` (cột điều khiển / cột kết quả) |
| T1 Thứ 4 | Folium + ranh giới khu vực | `map_view.base_map`, `add_study_area` |
| T1 Thứ 5 | Vẽ P_short đỏ, P_safe xanh lá | `map_view.add_route` |
| T1 Thứ 6 | Thẻ KPI so sánh | `kpi.compute_kpis`, `styles.kpis_html` |
| T2 Thứ 2 | Mặt cắt dọc Plotly (trục Z) | `elevation_profile.build_elevation_figure` |
| T2 Thứ 3 | Chồng 2 tuyến + vạch đỏ cảnh báo rốn ngập | cùng file trên |
| T2 Thứ 4 | Form xe / mưa / giờ xuất phát | `app.render_controls` |
| T2 Thứ 5 | 3 nút phản hồi nhanh | `app.render_feedback`, `backend_adapter.submit_feedback` |
| T2 Thứ 6 | Hoàn thiện màu, chữ, bố cục | `styles.py`, `theme.py` |
| T4 | Hover hiển thị cao độ & độ sâu nước | `hovertemplate` trong `elevation_profile.py` |

Báo cáo Mục 1–3 đã nộp riêng. Slide 11 trang (Tuần 5) làm sau khi các phần khác ổn định.

## Ghép với pipeline của nhóm (Gia Huy, Đình Quốc)

App chỉ gọi **một hàm**: `backend_adapter.run_query(UiRequest) -> RouteResult`.

1. Pipeline cần một hàm nhận `dict` và trả `dict` hoặc Pydantic model. Mặc định adapter tìm `src.pipeline:run_pipeline`; nếu đặt tên khác, khai báo bằng biến môi trường:
   ```bash
   FAR_PIPELINE="src.pipeline.orchestrator:run" streamlit run app.py
   ```
2. Dữ liệu gửi đi:
   ```python
   {"question": "...", "vehicle": "xe_ga|xe_so|oto", "rain_level": "kho|nho|vua|to", "depart_time": "HH:MM"}
   ```
3. Dữ liệu trả về (tên trường như `RouteResult`; nếu schema của Quốc đặt tên khác, thêm vào `FIELD_ALIASES` trong adapter, không cần sửa giao diện):

   | Trường | Kiểu | Ghi chú |
   |---|---|---|
   | `status` | `COMPUTE/CLARIFY/WARN/REFUSE/REPORT` | nhánh Router |
   | `message` | str | câu trả lời tự nhiên (Gemini hoặc fallback) |
   | `origin`, `destination` | `{name, lat, lon}` | |
   | `p_short`, `p_safe` | `RouteView` | bắt buộc khi COMPUTE/WARN |
   | `warnings` | list[str] | hiện trong khối cảnh báo |
   | `tide_level_m`, `latency_ms`, `query_id` | tùy chọn | hiện ở "Chi tiết hai tuyến" |

   `RouteView`: `kind` ("short"/"safe"), `coords` [(lat, lon), …], `length_m`, `eta_min`, `risk_score` (0–1), `road_names`, `profile`.
   `profile` là danh sách `{distance_m, ground_z_m, water_z_m, road_name}` tăng dần theo `distance_m` — có thể lấy trực tiếp từ các đoạn con 50–100 m (cao độ DEM + mực nước tính được), sau Reverse Mapping ra tên đường.
4. Nếu pipeline ném lỗi hoặc chưa import được, app tự chuyển sang dữ liệu minh họa và gắn nhãn “Dữ liệu minh họa” ở góc phải — buổi demo không bị dừng.

## Ghép bảng `user_feedback` (Văn Hải)

Adapter gọi `src.database.feedback:save_feedback(record)` (đổi bằng `FAR_FEEDBACK`). `record`:

```python
{"query_id", "route_kind", "level": "DRY|HALF_WHEEL|STALLED", "approx_depth_cm": 0|20|40,
 "vehicle", "rain", "depart_time", "submitted_at"}
```

Khi chưa có hàm này, phản hồi được ghi vào `data/runtime/feedback_fallback.jsonl` (đã thêm vào `.gitignore`).

## Ghi chú thiết kế

- Màu tuyến theo kế hoạch (đỏ / xanh lá). Cặp đỏ–xanh lá khó phân biệt với người mù màu đỏ–lục, nên tuyến ngắn luôn là **nét đứt**, tuyến an toàn **nét liền**, và cả hai có nhãn chữ trực tiếp trên biểu đồ.
- Bản đồ dùng nền OpenStreetMap (không cần API key; CartoDB nay yêu cầu key).
- Font Be Vietnam Pro (hỗ trợ đầy đủ dấu tiếng Việt), tải từ Google Fonts; mất mạng thì tự lùi về font hệ thống.
- Mọi văn bản từ pipeline/AI được escape trước khi chèn HTML.
- Dữ liệu trong `demo_data.py` là tổng hợp (tọa độ địa danh gần đúng, cao độ và mực nước giả lập), **không** dùng làm số liệu trong báo cáo.

## Thêm vào `.gitignore` của repo

```
data/runtime/
```

## Lịch sử chỉnh sửa giao diện

**10/11/2026 – làm gọn theo góp ý của thầy ("giao diện hơi rối"):**
- Cột trái chỉ còn phần nhập (câu hỏi, xe, mưa, giờ) và 3 nút "Thử nhanh"; bỏ thước đo nước (trùng thông tin với chỉ số).
- Câu trả lời, cảnh báo và chỉ số gộp vào **một thẻ**; chỉ số giảm từ 4 xuống 3.
- Bản đồ, mặt cắt dọc và bảng chi tiết chuyển vào **3 tab** thay vì xếp chồng; mỗi tab có chú giải riêng.
- Bản đồ: bỏ ranh giới khu vực khi đã có tuyến, bỏ nút chọn lớp, thước tỷ lệ chỉ còn mét, điểm ngập chỉ 2 màu (dưới / vượt ngưỡng xe).
- Mặt cắt dọc: bỏ nhãn chữ chồng lên đường, rê chuột hiện cùng lúc cả hai tuyến tại cùng một mét (đường dóng dọc), số theo kiểu Việt Nam (1.000 m; 1,5 m).
- Phản hồi sau chuyến đi chuyển xuống cuối cột kết quả, dạng một hàng nút.
