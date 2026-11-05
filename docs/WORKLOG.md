# 📝 NHẬT KÝ CÔNG VIỆC NHÓM (TEAM WORKLOG)
## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014)

> **Quy định:** Mỗi khi hoàn thành một nhiệm vụ hoặc trước khi mở Pull Request gộp code, thành viên ghi tóm tắt 3–5 dòng vào bảng bên dưới để cả nhóm cùng theo dõi.

---

## 👥 DANH SÁCH THÀNH VIÊN VÀ MÃ ĐỊNH DANH
- `[HUY]` : **Phan Gia Huy** (Team Leader & Pipeline/Router)
- `[HAI]` : **Nguyễn Văn Hải** (Data Engineer & CSDL SQLite 1-N)
- `[LAM]` : **Phạm Thành Lâm** (Frontend Web Streamlit & Trực quan hóa Plotly/Folium)
- `[NHAT]`: **Nguyễn Hoàng Nhật** (Core Engine & Thuật toán Cắt cạnh / Dijkstra)
- `[QUOC]`: **Phan Đình Quốc** (AI Gemini NLP, Schemas & QA/Pytest)

---

## 📅 NHẬT KÝ TIẾN ĐỘ CHI TIẾT

| Ngày | Thành viên | Nhiệm vụ hoàn thành | File tác động | Đã kiểm thử? (Ghi chú cho nhóm) |
| :--- | :--- | :--- | :--- | :--- |
| Tuần 2 (Thứ Ba–Thứ Năm) | `[QUOC]` | Bổ sung QA cho edge pruning: xác nhận mọi cạnh trên tuyến an toàn xe tay ga không vượt 15 cm; mở rộng kiểm tra tính tất định để so sánh đầy đủ hai profile tuyến và các chỉ số ổn định. Đối chiếu coverage Router hiện có cho đủ 5 nhánh. | `tests/test_quoc_sprint1_integration.py` | Pass 19/19 test (`tests/test_quoc_sprint1_integration.py` và `tests/test_router.py`); kiểm thử offline với đồ thị trong RAM. |
| 04/11 | `[QUOC]` | [Thứ Hai – Tuần 2] Chuẩn hóa hợp đồng dữ liệu nhánh `REPORT`: thêm `FloodReportStatus`, `FloodReport`, `report_depth_cm` vào `ExtractedIntent`; nâng `SYSTEM_PROMPT` có few-shot và quy tắc quy đổi độ sâu (cm/m/tấc, "nửa bánh"=20cm); Fallback Regex bóc tách vị trí + độ sâu; router chuẩn hóa qua `FloodReport` và trả `water_depth_cm` trong `report_data`; câu ack hiển thị độ sâu khi có số liệu. | `src/schemas/pipeline_schemas.py`, `src/ai/intent_extractor.py`, `src/ai/fallback_rules.py`, `src/deterministic/router.py`, `tests/test_report_branch.py` | Pass 39 test mới + 37 test cũ liên quan; toàn bộ 150 passed (trừ 3 test baseline do thiếu `data/processed/road_graph_q7.graphml`). Phần sửa `router.py` được tách commit riêng để Huy review. |
| 04/11 | `[NHAT]` | [Thứ Ba & Thứ Tư - Tuần 2] (1) [Thứ Ba] Lập trình Dijkstra tìm đồng thời 2 tuyến $P_{\text{short}}$ và $P_{\text{safe}}$, đo thời gian chạy bằng `time.perf_counter()` (`benchmark_dual_dijkstra_latency`, đạt trung bình `< 2ms`, vượt xa mục tiêu `< 50ms`); (2) [Thứ Tư] Tinh chỉnh tham số phạt $\beta$ và hệ số mưa $\gamma_{\text{rain}}$ (`calibrate_beta_and_gamma`) để đường an toàn không bị vòng quá $30\% - 50\%$ độ dài. | `src/deterministic/pathfinder.py`, `tests/test_pathfinder.py` | Pass 20/20 unit tests (`pytest tests/test_edge_splitter.py tests/test_pathfinder.py -v`). Đảm bảo 100% deterministic. |
| 02/11 | `[NHAT]` | [Thứ Hai - Tuần 2] Lập trình cơ chế tỉa cạnh (Edge Pruning) loại bỏ các đoạn đường vượt ngưỡng chịu ngập của gầm xe (tay ga `0.15m`, xe số `0.25m`, ô tô `0.45m`) bằng `nx.subgraph_view` $O(1)$ không nhân bản RAM, kèm cơ chế hạ cấp an toàn (Safety Relaxation `STRICT_PRUNED` -> `RELAXED_FALLBACK`) khi điểm đầu/cuối bị cô lập. | `src/deterministic/pathfinder.py`, `tests/test_pathfinder.py` | Pass 18/18 unit tests (`pytest tests/test_edge_splitter.py tests/test_pathfinder.py -v`). Đảm bảo 100% deterministic. |
| 31/10 | `[QUOC]` | Hoàn thành phần kiểm thử tích hợp Sprint 1 trong phạm vi AI/QA: chạy pipeline offline với graph tổng hợp trong RAM, không dùng hoặc ghi file bản đồ; kiểm tra 5 nhánh Router, đường đi `P_short` qua Dijkstra và tính tất định khi chạy lặp. | `tests/test_quoc_sprint1_integration.py` | Pass 6/6 test tích hợp và 56/56 test không phụ thuộc `tests/test_pipeline_demo.py` (cần file graph chưa có). Đây là kiểm thử dữ liệu tổng hợp; không thay thế buổi tổng duyệt demo chung hoặc xác nhận trên graph OSM đã chuẩn bị. |
| 31/10 | `[HUY]` | Nâng cấp giao diện Web theo phong cách Apple OS Liquid Glass (visionOS/iOS 26), tích hợp khung Chat hội thoại đa lượt ("xin chào", "hôm nay ntn", hỏi lộ trình), thanh tiến trình 7 bước và tách module Clean Code cho `app.py`. | `app.py`, `src/api_or_ui/liquid_glass_theme.py`, `src/api_or_ui/chat_assistant.py`, `src/api_or_ui/charts.py`, `src/api_or_ui/maps.py`, `tests/test_pipeline_demo.py` | Pass 59/59 unit tests (pytest). `app.py` rút gọn từ 953 dòng xuống ~240 dòng Clean Code. |
| 31/10 | `[HUY]` | Khắc phục lỗi kết nối Gemini API: triển khai cơ chế Model Alias mapping cho Gemini 3.8 Flash sang API endpoint Google AI Studio khả dụng; nâng timeout lên 15s; đồng bộ nhánh main. | `src/ai/intent_extractor.py`, `src/ai/response_generator.py`, `.env`, `.env.example` | Pass 58/58 unit tests (pytest). Key chuẩn AQ. của Google AI Studio kết nối ổn định, không bị lỗi 404. |
| 30/10 | `[NHAT]` | Hoàn thành nhiệm vụ Thứ Tư, Thứ Năm, Thứ Sáu (Tuần 1) & sửa 5 lỗi `EdgeSplitter`: (1) [Thứ Tư] Đánh chỉ mục ID nút giả âm (`-1, -2,...`) và bộ định danh duy nhất `(u, v, key, seg_idx)` chống trùng `osmid`; (2) [Thứ Năm] Tính độ trũng tương đối $\Delta h = h_{\text{giao\_lộ}} - h_{\text{đoạn\_con}}$ (`compute_relative_sink_depth`); (3) [Thứ Sáu] Hàm trọng số phạt ngập $W_e = L_e \times (1 + \min(4, \beta \cdot R_e))$ và Dijkstra tìm 2 tuyến ($P_{\text{short}}, P_{\text{safe}}$). | `src/deterministic/edge_splitter.py`, `src/deterministic/pathfinder.py`, `tests/test_edge_splitter.py`, `tests/test_pathfinder.py` | Pass 16/16 unit tests (`pytest tests/test_edge_splitter.py tests/test_pathfinder.py -v`). Đảm bảo 100% deterministic. |
| 30/10 | `[QUOC]` | Rà soát tầng phản hồi Gemini; bổ sung cảnh báo log khi khởi tạo/gọi Gemini lỗi hoặc trả kết quả rỗng; thêm unit test fallback khi không có API key, lỗi API, phản hồi rỗng và timeout. | `src/ai/response_generator.py`, `tests/test_ai_pipeline.py` | Pass 47 test tập trung: schemas, AI/fallback, 5 nhánh Router, edge splitter và database. Không bao gồm kiểm thử tích hợp thứ Bảy hoặc các test cần đồ thị. |
| 30/10 | `[HUY]` | Tối ưu toàn diện Routing 5 nhánh, Geocoding 3 tầng (gọt số nhà + SQLite 8,620 tuyến đường), Dijkstra đa biến theo gầm xe (`VehicleType`), Gemini 3.8 Flash timeout, nâng cấp Bản đồ Đô thị 3D (Tòa cao ốc, Nhà mặt đất, Mặt đất 3D DEM), Mặt cắt OpenRouteService & Dự báo Thủy triều. | `app.py`, `src/ai/`, `src/deterministic/`, `src/api_or_ui/`, `tests/test_pipeline_demo.py`, `docs/THUAT_TOAN_VA_TRUC_QUAN_HOA_30_10.md` | Pass 53/53 unit tests (pytest). Đã tích hợp 2 chế độ 3D Map (PyDeck Đô thị 3D & Plotly Địa hình 3D DEM) và viết tài liệu giải thích thuật toán chi tiết. |
| 28/10 | `[HAI]` | [Thứ Tư] Thiết kế bảng SQLite `routing_edges` lưu các đoạn cắt 50-100m, cao độ z, độ dài, liên kết khóa ngoại 1-N và tạo chỉ mục bắt buộc `parent_road_id`. Đo truy vấn RAM siêu tốc 51.87ms (<100ms). | `src/database/db_manager.py`, `src/database/pipeline_data_builder.py`, `tests/test_database.py` | Pass 11/11 tests CSDL SQLite. Đã nạp 16,625 sub-edges cho cả Q7, Q8, Nhà Bè; hỗ trợ Reverse Lookup SQL JOIN cho Gia Huy. |
| 28/10 | `[HAI]` | [Thứ Ba] Lọc sạch thuộc tính đồ thị OSM (xử lý list attributes, missing name, maxspeed), khởi tạo và nạp bảng danh mục `road_master(road_id, osmid, name, type)`. | `src/database/osm_cleaner.py`, `src/database/db_manager.py` | Đã nạp 8,620 tuyến đường sạch vào `data/processed/flood_route.db`. Pass toàn bộ unit tests. |
| 28/10 | `[HAI]` | [Thứ Hai] Viết script Python dùng `osmnx` tải toàn bộ mạng lưới đường ô tô/xe máy khu vực Quận 7, Quận 8 & Nhà Bè (network_type='drive', bbox W-S-E-N). | `src/database/osm_downloader.py`, `data/raw/osm_road_graph_q7_q8_nhabe.graphml` | Tải thành công 12,325 nodes và 29,631 edges thực tế từ Overpass API; có sẵn synthetic graph fallback. Xuất ảnh trực quan hóa 300 DPI. |
| 28/10 | `[HUY]` | Tích hợp Pipeline 7 bước, AI Fallback tĩnh, Demo tương tác CLI & Streamlit | `src/ai/`, `src/api_or_ui/`, `demo_full_pipeline.py`, `app.py`, `tests/test_pipeline_demo.py` | Pass 23/23 unit tests (pytest). Hỗ trợ nhập input trực tiếp trên CLI và Web Streamlit. |
| 27/10 | `[HUY]` | Cài đặt Router 5 nhánh (thêm REPORT) & viết 12 test cases | `src/deterministic/router.py`, `tests/test_router.py` | Pass 12/12 unit tests (pytest). Đảm bảo 100% deterministic. |
| 27/10 | `[HUY]` | Khởi tạo khung sườn chuẩn, Git workflow, PR template | `.github/`, `docs/`, `Agent.md` | Đã thiết lập xong quy chuẩn cộng tác cho cả 5 thành viên. |
| 27/10 | `[NHAT]` | Cắt cạnh đồ thị OSM 50-100m bằng Shapely | `src/deterministic/edge_splitter.py` | Đã test 10 cạnh mẫu, cạnh cắt đều đạt 50-100m. |
| ... | `[LAM]` | Dựng layout 2 cột Streamlit, nhúng bản đồ Folium | `app.py` | Giao diện đã hiển thị bản đồ mượt mà trên localhost:8501. |
| ... | `[QUOC]` | Viết Pydantic schemas & Module bóc tách Intent Gemini | `src/schemas/`, `src/ai/` | Có kèm Fallback regex khi API Gemini mất mạng/hết quota. |

---

## 📌 HƯỚNG DẪN CẬP NHẬT
1. Thêm dòng mới lên đầu danh sách hoặc theo thứ tự ngày.
2. Nêu rõ file nào thay đổi để bạn phụ trách module liên quan chú ý kiểm tra tương thích.
3. Nếu có cập nhật thư viện hoặc data mới, phải thông báo ngay cho nhóm trên Zalo/Discord kèm ghi chú tại đây.
