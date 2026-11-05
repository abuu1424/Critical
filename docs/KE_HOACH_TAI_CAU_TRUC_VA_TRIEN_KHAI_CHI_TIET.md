# 🗺️ KẾ HOẠCH TÁI CẤU TRÚC, PHÂN BỔ MÃ NGUỒN VÀ TRIỂN KHAI CHI TIẾT
## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)
**Khoa Công nghệ Thông tin - Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT - HCMUS)**

> **Ngày lập kế hoạch:** 05/11/2026  
> **Người thực hiện:** Antigravity (AI Assistant) & Ban Điều hành Đồ án Nhóm 01 (Lớp 25_2)  
> **Tài liệu tham chiếu:** [`Agent.md`](../Agent.md), [`README.md`](../README.md), [`docs/BAO_CAO_TIEN_DO_VA_DINH_HUONG_NANG_CAP.md`](BAO_CAO_TIEN_DO_VA_DINH_HUONG_NANG_CAP.md), [`KE_HOACH_THUC_HIEN_6_TUAN.md`](../KE_HOACH_THUC_HIEN_6_TUAN.md).

---

## 📑 MỤC LỤC
1. [Tổng Quan Hiện Trạng & Các Điểm Nghẽn Kiến Trúc](#1-tổng-quan-hiện-trạng--các-điểm-nghẽn-kiến-trúc)
2. [Chi Tiết Phân Loại Mã Nguồn: Giữ Lại, Loại Bỏ và Thay Đổi](#2-chi-tiết-phân-loại-mã-nguồn-giữ-lại-loại-bỏ-và-thay-đổi)
3. [Đề Xuất Cấu Trúc Thư Mục Mới (Chuẩn Hóa & Gọn Gàng)](#3-đề-xuất-cấu-trúc-thư-mục-mới-chuẩn-hóa--gọn-gàng)
4. [Lộ Trình Triển Khai Kỹ Thuật Chi Tiết Theo Từng Giai Đoạn](#4-lộ-trình-triển-khai-kỹ-thuật-chi-tiết-theo-từng-giai-đoạn)
5. [Kiến Trúc Luồng Dữ Liệu Sau Tái Cấu Trúc](#5-kiến-trúc-luồng-dữ-liệu-sau-tái-cấu-trúc)
6. [Các Quyết Định Thiết Kế Cần Trao Đổi Thống Nhất](#6-các-quyết-định-thiết-kế-cần-trao-đổi-thống-nhất)

---

## 1. TỔNG QUAN HIỆN TRẠNG & CÁC ĐIỂM NGHẼN KIẾN TRÚC

Qua quá trình rà soát toàn bộ cây thư mục, mã nguồn Python, CSDL SQLite, tài liệu và các bài test, nhóm phát hiện **5 điểm bất cập lớn** cần xử lý:

### 1.1. Phân mảnh và trùng lặp Frontend (`src/frontend/` vs `src/api_or_ui/`)
- **Hiện trạng:** 
  - Thư mục `src/frontend/` (do bạn Phạm Thành Lâm xây dựng ban đầu) gồm 8 file: `view_models.py`, `backend_adapter.py`, `demo_data.py`, `elevation_profile.py`, `kpi.py`, `map_view.py`, `styles.py`, `theme.py`.
  - Trong khi đó, `app.py` hiện tại đã được nâng cấp theo chuẩn SaaS Apple Liquid Glass và **chỉ import trực tiếp** từ `src/api_or_ui/` (`liquid_glass_theme.py`, `chat_assistant.py`, `charts.py`, `maps.py`, `pipeline_orchestrator.py`).
  - Toàn bộ code trong `src/frontend/` hiện **không còn được `app.py` gọi tới**, nhưng vẫn tồn tại song song và chỉ được kiểm thử trong `tests/frontend/test_frontend.py`.
- **Hệ quả:** Gây nhầm lẫn cho người đọc báo cáo, làm phân tán trách nhiệm module và vi phạm nguyên tắc DRY (Don't Repeat Yourself).

### 1.2. Tên thư mục `src/api_or_ui/` chưa chuẩn và lẫn lộn ranh giới
- Thư mục mang tên `api_or_ui` (tên mang tính phân vân "hoặc API hoặc UI").
- File `pipeline_orchestrator.py` (Bộ điều phối Pipeline 7 bước cốt lõi của Backend) lại bị đặt chung với các component giao diện (CSS, biểu đồ, bản đồ).

### 1.3. CSDL SQLite 1-N chưa kết nối trọn vẹn với Bộ tìm đường Dijkstra
- Nguyễn Văn Hải đã thiết kế CSDL SQLite 1-N rất tốt (`flood_route.db` với 8,620 đường trong `road_master`, 16,625 phân đoạn cắt nhỏ trong `routing_edges`, nạp RAM `< 60ms`).
- Tuy nhiên, `pathfinder.py` hiện tại đang chủ yếu chạy trên đồ thị hành lang mẫu (`OSM_CORRIDOR_NODES` và `osm_corridor_geometries.py`) chứ chưa tích hợp cơ chế nạp linh hoạt đồ thị từ SQLite của Văn Hải cho toàn bộ mạng lưới đường rộng lớn hơn.

### 1.4. Vòng lặp phản hồi cộng đồng (`REPORT`) và lịch triều chưa khép kín thực tế
- Trên giao diện `app.py`, 3 nút bấm phản hồi (`👍 Đường khô ráo`, `⚠️ Ngập nhẹ`, `❌ Ngập sâu`) mới chỉ hiển thị thông báo `st.toast()` mà **chưa ghi thực tế bản ghi** vào bảng `user_feedback` trong SQLite `flood_route.db`.
- Biểu đồ dự báo triều Phú An trên giao diện đang dùng công thức hàm $\cos$ xấp xỉ chứ chưa kéo trực tiếp chuỗi số liệu từ bảng `tide_schedule` / `tide_forecast_phu_an.csv`.

### 1.5. Thư mục `evaluation/` đang trống
- Đề cương yêu cầu Mục 6 (Evaluation) phải có benchmark tự động 100 truy vấn ngẫu nhiên, đo thời gian chạy SLA ($< 50\text{ms}$), tỷ lệ đi vòng trung bình và tỷ lệ giảm rủi ro ngập để đưa vào Báo cáo nghiệm thu.

---

## 2. CHI TIẾT PHÂN LOẠI MÃ NGUỒN: GIỮ LẠI, LOẠI BỎ VÀ THAY ĐỔI

### 🟢 2.1. Mã nguồn NÊN GIỮ NGUYÊN (Keep & Maintain)
Các module này đã hoàn thiện, đạt chuẩn kỹ thuật cao, bám sát `Agent.md` và kiểm thử tự động pass 100%:

| File / Module | Lý do giữ lại | Phụ trách chính |
| :--- | :--- | :--- |
| `src/schemas/pipeline_schemas.py` | Hợp đồng dữ liệu Pydantic v2 chuẩn mực cho toàn bộ 7 bước, có rào chắn bảo vệ an toàn. | Đình Quốc |
| `src/deterministic/router.py` | Bộ điều phối tất định 5 nhánh (`REFUSE`, `REPORT`, `CLARIFY`, `WARN`, `COMPUTE`), 12 unit tests pass 100%. | Gia Huy |
| `src/deterministic/edge_splitter.py` | Chia nhỏ cạnh 50m–100m bằng Shapely với nút giả âm, giải quyết triệt để góp ý của Giảng viên. | Hoàng Nhật |
| `src/deterministic/spatial_utils.py` | Geocoding 3 tầng offline, tự động gọt số nhà/hẻm và tra cứu SQL JOIN. | Gia Huy & Văn Hải |
| `src/deterministic/osm_corridor_geometries.py` | Tọa độ chuẩn và WKT LineString bám khít 100% lòng đường thực tế tại TP.HCM. | Hoàng Nhật |
| `src/ai/llm_provider.py` | Multi-model engine kết nối Gemini REST API & Groq LPU, hỗ trợ Auto-Cascade failover. | Đình Quốc & Gia Huy |
| `src/ai/intent_extractor.py` | Bóc tách ý định người dùng với Prompt nghiêm ngặt và schema validation. | Đình Quốc |
| `src/ai/response_generator.py` | Diễn đạt câu trả lời thân thiện, thông báo rủi ro minh bạch. | Đình Quốc |
| `src/ai/fallback_rules.py` | Bộ quy tắc dự phòng Regex tĩnh 0ms đảm bảo hệ thống không bao giờ sập khi mất mạng. | Đình Quốc |
| `src/database/tide_lookup.py` | Tra cứu lịch triều nhị phân $O(\log N)$, áp dụng hằng số bù tĩnh Geoid EGM2008 $C = -0.18\text{m}$. | Văn Hải |
| `src/database/osm_downloader.py` | Tải dữ liệu mạng lưới OpenStreetMap chuẩn bbox Q7, Q8, Nhà Bè. | Văn Hải |
| `src/database/osm_cleaner.py` | Làm sạch và chuẩn hóa thuộc tính đường bộ OSM. | Văn Hải |
| `src/database/data_integrity_checker.py` | Kiểm tra tính toàn vẹn giữa CSDL SQLite và đồ thị NetworkX. | Văn Hải |
| `demo_full_pipeline.py` | Script demo 7 bước tương tác qua terminal rất trực quan, phục vụ chấm điểm tại bàn. | Gia Huy |

---

### 🔴 2.2. Mã nguồn NÊN LOẠI BỎ HOÀN TOÀN (Remove / Deprecate)
Các file thừa, tạo ra do lịch sử phát triển phân nhánh (nhánh `frontend-lam` và code thử nghiệm cũ):

| File cần loại bỏ | Lý do loại bỏ |
| :--- | :--- |
| `src/frontend/demo_data.py` | Dữ liệu giả lập tĩnh. Hệ thống đã có CSDL thật và Fallback Regex nên không cần dùng dữ liệu ảo này nữa. |
| `src/frontend/backend_adapter.py` | Tầng chuyển tiếp thừa cố gắng gọi vào hàm không tồn tại `src.pipeline:run_pipeline`. Hiện tại `app.py` đã gọi thẳng `FloodPipelineOrchestrator`. |
| `src/frontend/view_models.py` | Bộ schema song song gây phân mảnh dữ liệu; toàn bộ đã có trong `src/schemas/pipeline_schemas.py`. |
| `src/frontend/map_view.py` | Bản đồ Folium cũ, đã được nâng cấp toàn diện và hỗ trợ cả 3D trong `src/api_or_ui/maps.py`. |
| `src/frontend/elevation_profile.py` | Mặt cắt dọc cũ, đã được thay thế bằng chuẩn OpenRouteService đẹp hơn trong `src/api_or_ui/charts.py`. |
| `src/frontend/styles.py` & `src/frontend/theme.py` | Bị thay thế hoàn toàn bởi hệ thống Design System Apple Liquid Glass trong `src/api_or_ui/liquid_glass_theme.py`. |
| `requirements-frontend.txt` | File trùng lặp, toàn bộ thư viện đã có trong `requirements.txt`. |
| `src/database/visualizer.py` | Script cũ xuất ảnh tĩnh có chứa đường dẫn tuyệt đối máy cá nhân (`C:\Users\Admin\...`), không còn dùng trong pipeline. |
| `data/processed/district7_map.html` | File HTML tĩnh cũ sinh ra từ ngày đầu (18/10), không còn giá trị sử dụng. |

---

### 🟡 2.3. Mã nguồn CẦN THAY ĐỔI & NÂNG CẤP (Refactor & Enhance)

| File / Module | Nội dung cần thay đổi / nâng cấp |
| :--- | :--- |
| **Tái cấu trúc thư mục UI:**<br>`src/api_or_ui/` $\rightarrow$ `src/ui/` | - Đổi tên thư mục thành `src/ui/` cho chuẩn xác và chuyên nghiệp.<br>- Chuyển file `pipeline_orchestrator.py` sang thư mục mới `src/orchestrator/` để tách bạch rõ rệt giữa Backend Lõi và Frontend Trình diễn.<br>- Tôn vinh đóng góp của Phạm Thành Lâm: bàn giao toàn bộ module `src/ui/` cho Lâm làm chủ đạo. |
| `src/deterministic/pathfinder.py` | - Bổ sung phương thức kết nối CSDL: Cho phép người dùng chuyển đổi (toggle) giữa **Đồ thị Hành lang Tuyến chính** (Corridor Graph siêu nhẹ bám khít hình học WKT) và **Toàn bộ Đồ thị SQLite 1-N** (`reconstruct_networkx_graph`) khi cần tìm đường ở các ngõ ngách sâu.<br>- Tích hợp tự động tra cứu mực nước triều từ `TideScheduleManager` vào hàm tính độ sâu ngập `estimate_edge_water_depth_m`. |
| `app.py` | - Cập nhật import đường dẫn mới (`src.orchestrator`, `src.ui`).<br>- Gắn kết trực tiếp 3 nút bấm phản hồi cộng đồng (`👍`, `⚠️`, `❌`) vào `DatabaseManager.insert_user_feedback()`.<br>- Kết nối biểu đồ triều với CSDL thực thay vì thuần hàm mô phỏng. |
| `src/database/db_manager.py` | - Bổ sung module xử lý phản hồi cộng đồng: `insert_user_feedback()`, `get_feedback_summary()`.<br>- Cài đặt thuật toán kiểm chứng đồng thuận (Consensus): Nếu $\ge 3$ báo cáo cùng đoạn đường trong 60 phút $\rightarrow$ tự động tăng $R_e$ trong `routing_edges`. |
| `evaluation/` (Mới) | - Xây dựng `evaluation/benchmark_runner.py`: Tự động chạy 100 truy vấn ngẫu nhiên, đo đạc độ trễ SLA ($< 50\text{ms}$), tỷ lệ đi vòng ($\le 30\% - 50\%$), tỷ lệ giảm rủi ro ngập và xuất bảng số liệu chính thức cho Báo cáo Mục 6. |
| `tests/` | - Chuyển đổi và viết lại `tests/frontend/test_frontend.py` thành `tests/ui/test_ui_components.py` kiểm thử các thành phần trong `src/ui/`.<br>- Đảm bảo toàn bộ test pass 100%. |

---

## 3. ĐỀ XUẤT CẤU TRÚC THƯ MỤC MỚI (CHUẨN HÓA & GỌN GÀNG)

Sau khi dọn dẹp và sắp xếp lại, cấu trúc thư mục của dự án sẽ cực kỳ trong sáng, chuẩn kiến trúc phân tầng (Layered Architecture):

```text
Critical/
├── app.py                             # Giao diện Web Streamlit chuẩn Apple Liquid Glass
├── demo_full_pipeline.py              # Kịch bản Demo tương tác 7 bước qua CLI
├── requirements.txt                   # Danh mục thư viện phụ thuộc duy nhất (đã hợp nhất)
├── Agent.md                           # Ranh giới AI & quy chuẩn kiến trúc bắt buộc
├── README.md                          # Tài liệu tổng quan dự án & hướng dẫn sử dụng
├── KE_HOACH_THUC_HIEN_6_TUAN.md       # Kế hoạch tiến độ 6 tuần của nhóm
│
├── src/
│   ├── __init__.py
│   ├── orchestrator/                  # [TẦNG ĐIỀU PHỐI PIPELINE 7 BƯỚC] (Backend Core)
│   │   ├── __init__.py
│   │   └── pipeline_orchestrator.py   # FloodPipelineOrchestrator & PipelineExecutionTrace
│   │
│   ├── schemas/                       # [HỢP ĐỒNG DỮ LIỆU PYDANTIC V2]
│   │   ├── __init__.py
│   │   └── pipeline_schemas.py        # Intent, Decision, Computation, Response, Report
│   │
│   ├── deterministic/                 # [LÕI TOÁN HỌC TẤT ĐỊNH - 100% NO AI]
│   │   ├── __init__.py
│   │   ├── router.py                  # Router 5 nhánh (REFUSE, REPORT, CLARIFY, WARN, COMPUTE)
│   │   ├── pathfinder.py              # Dijkstra 2 tuyến (P_short, P_safe), Tỉa cạnh, Tinh chỉnh Beta
│   │   ├── edge_splitter.py           # Cắt nhỏ cạnh 50m-100m (Shapely) với nút giả âm
│   │   ├── spatial_utils.py           # Geocoding offline 3 tầng & làm sạch địa chỉ
│   │   └── osm_corridor_geometries.py # Nút giao OSM & WKT LineString bám khít lòng đường
│   │
│   ├── ai/                            # [TẦNG AI / NLP - REST API & FALLBACK]
│   │   ├── __init__.py
│   │   ├── llm_provider.py            # Multi-model Engine (Gemini REST, Groq, Auto-Cascade)
│   │   ├── intent_extractor.py        # Bóc tách ngôn ngữ tự nhiên thành JSON
│   │   ├── response_generator.py      # Diễn đạt kết quả lộ trình & khuyến cáo an toàn
│   │   └── fallback_rules.py          # Quy tắc Regex tĩnh 0ms dự phòng khi mất mạng
│   │
│   ├── database/                      # [TẦNG CƠ SỞ DỮ LIỆU & GIS]
│   │   ├── __init__.py
│   │   ├── db_manager.py              # CSDL SQLite 1-N (road_master, routing_edges, feedback)
│   │   ├── tide_lookup.py             # Tra cứu lịch triều O(log N) & bù tĩnh Geoid C = -0.18m
│   │   ├── osm_downloader.py          # Tải mạng lưới đường bộ OSMnx
│   │   ├── osm_cleaner.py             # Lọc sạch thuộc tính giao thông OSM
│   │   ├── data_integrity_checker.py  # Kiểm toán tính toàn vẹn dữ liệu
│   │   ├── pipeline_data_builder.py   # Script build CSDL tự động từ A-Z
│   │   └── google_maps_service.py     # Dịch vụ Google Maps Platform (Tiles, Deep Link)
│   │
│   └── ui/                            # [TẦNG GIAO DIỆN & TRỰC QUAN HÓA] (Frontend)
│       ├── __init__.py
│       ├── liquid_glass_theme.py      # Apple Liquid Glass CSS, Card KPI, Stepper 7 bước
│       ├── chat_assistant.py          # Trợ lý AI hội thoại đa lượt
│       ├── maps.py                    # Bản đồ Đô thị 3D PyDeck & Lộ trình 2D Folium
│       └── charts.py                  # Mặt cắt địa hình ORS & Dự báo triều Google Flood Hub
│
├── tests/                             # [BỘ KIỂM THỬ TỰ ĐỘNG PYTEST PASS 100%]
│   ├── conftest.py                    # Thiết lập môi trường test dùng chung
│   ├── test_router.py                 # Kiểm thử 5 nhánh Router tất định
│   ├── test_pathfinder.py             # Kiểm thử Dijkstra, W_e và Edge Pruning
│   ├── test_edge_splitter.py          # Kiểm thử phân tách cạnh 50m-100m
│   ├── test_database.py               # Kiểm thử CSDL SQLite 1-N, nạp RAM < 100ms
│   ├── test_tide_lookup.py            # Kiểm thử tra cứu lịch triều nhị phân O(log N)
│   ├── test_llm_provider.py           # Kiểm thử đa mô hình và Auto-Cascade Failover
│   ├── test_ai_pipeline.py            # Kiểm thử bóc tách Intent và Fallback
│   ├── test_report_branch.py          # Kiểm thử nhánh tiếp nhận báo ngập REPORT
│   ├── test_schemas.py                # Kiểm thử Pydantic Contracts
│   ├── test_pipeline_demo.py          # Kiểm thử kịch bản chạy thử toàn diện
│   └── ui/                            # Kiểm thử thành phần giao diện & render
│       └── test_ui_components.py
│
├── evaluation/                        # [ĐÁNH GIÁ THỰC NGHIỆM - MỤC 6 BÁO CÁO]
│   ├── benchmark_runner.py            # Benchmark tự động 100 truy vấn ngẫu nhiên
│   └── results/                       # Bảng thống kê độ trễ SLA, % đi vòng, % giảm rủi ro
│
├── data/
│   ├── raw/                           # Đồ thị GraphML thô, file CSV lịch triều Phú An
│   └── processed/                     # CSDL SQLite flood_route.db (26MB), đồ thị hành lang
│
├── docs/                              # [TÀI LIỆU KỸ THUẬT & HƯỚNG DẪN THÀNH VIÊN]
│   ├── HUONG_DAN_THANH_VIEN.md
│   ├── WORKLOG.md
│   ├── TASKS_DAY2.md
│   ├── THUAT_TOAN_VA_TRUC_QUAN_HOA_30_10.md
│   ├── BONUS_POINT_PROPOSAL_4_PILLARS_AND_PARAMETERS.md
│   ├── AI_ARCHITECTURE_MULTI_MODEL_AND_CASCADING.md
│   ├── BAO_CAO_TIEN_DO_VA_DINH_HUONG_NANG_CAP.md
│   └── KE_HOACH_TAI_CAU_TRUC_VA_TRIEN_KHAI_CHI_TIET.md # (Chính là tài liệu này)
│
└── report/                            # [BÁO CÁO KHOA HỌC & SLIDE THUYẾT TRÌNH]
    ├── Report_VN_Muc1-3_Pham_Thanh_Lam_v2.docx
    └── Bang_tong_hop_sua_doi_toan_bao_cao.docx
```

---

## 4. LỘ TRÌNH TRIỂN KHAI KỸ THUẬT CHI TIẾT THEO TỪNG GIAI ĐOẠN

Kế hoạch triển khai được chia làm **3 giai đoạn** tuần tự, đảm bảo không làm gián đoạn tính ổn định của hệ thống:

### Giai đoạn 1: Dọn dẹp, Tổ chức lại thư mục & Đồng bộ Import (1 - 2 ngày)
1. Tạo thư mục `src/orchestrator/` và di chuyển `pipeline_orchestrator.py` vào đây.
2. Đổi tên `src/api_or_ui/` thành `src/ui/`.
3. Xóa bỏ các file dư thừa trong `src/frontend/` (sau khi đã đảm bảo các hàm hay đã được tích hợp vào `src/ui/`).
4. Cập nhật đường dẫn import trong `app.py`, `demo_full_pipeline.py`, và toàn bộ file trong `tests/`.
5. Chạy lại toàn bộ `pytest` để đảm bảo 100% test cases đều pass sau khi đổi cấu trúc thư mục.

### Giai đoạn 2: Khép kín các Vòng lặp Dữ liệu Cốt lõi (2 - 3 ngày)
1. **Lưu vết phản hồi cộng đồng (`user_feedback`):**
   - Viết hàm `insert_user_feedback()` trong `db_manager.py`.
   - Kết nối 3 nút bấm trên UI và nhánh `REPORT` của AI để ghi nhận trực tiếp xuống file `flood_route.db`.
   - Thêm thuật toán Consensus: $\ge 3$ báo cáo cùng đoạn đường trong 60 phút $\rightarrow$ kích hoạt tăng $R_e$.
2. **Đồng bộ Thủy văn Phú An thời gian thực:**
   - Cập nhật hàm vẽ biểu đồ triều trong `src/ui/charts.py` để nạp trực tiếp từ `TideScheduleManager` (dữ liệu thật từ trạm Phú An).
   - Truyền mực nước đỉnh triều tính được vào `FloodPipelineOrchestrator` để tự động tính độ sâu ngập trong `pathfinder.py`.
3. **Cơ chế nạp đồ thị linh hoạt (Corridor vs SQLite Full):**
   - Cho phép chọn chế độ tìm đường: Mặc định dùng Corridor Graph (siêu tốc, bám nét đường cực đẹp); khi người dùng yêu cầu đường ngõ sâu thì gọi `db_manager.reconstruct_networkx_graph()`.

### Giai đoạn 3: Thực nghiệm Benchmark & Hoàn thiện Báo cáo (Tuần 3 – Tuần 5)
1. Xây dựng script `evaluation/benchmark_runner.py`:
   - Chạy 100 cặp tọa độ ngẫu nhiên tại Quận 7, Quận 8, Nhà Bè.
   - Thử nghiệm trên 4 kịch bản mưa (`NONE`, `LIGHT`, `MEDIUM`, `HEAVY`) và 3 loại xe (`SCOOTER`, `MOTORBIKE`, `CAR`).
   - Đo lường và xuất biểu đồ: Thời gian tính toán ($< 50\text{ms}$), tỷ lệ đi vòng trung bình ($\approx 15\% - 30\%$), tỷ lệ giảm rủi ro ngập ($\approx 70\% - 85\%$).
2. Đưa toàn bộ biểu đồ và bảng số liệu thực nghiệm vào **Mục 6 (Evaluation)** trong Báo cáo Word.
3. Hoàn thiện Slide 11 trang và bộ 13 câu hỏi phản biện chuyên sâu.

---

## 5. KIẾN TRÚC LUỒNG DỮ LIỆU SAU TÁI CẤU TRÚC

```text
[Người dùng: Web UI / Chat Input]
             │
             ▼
[1. REQUEST] ➔ UserRequest (Validation Pydantic v2)
             │
             ▼
[2. UNDERSTAND] ➔ Gemini REST API / Groq LPU (Auto-Cascade ➔ Regex 0ms)
             │  Output: ExtractedIntent (origin, dest, rain, vehicle, report)
             ▼
[3. ROUTE] ➔ DeterministicRouter (100% Tất định)
             ├── REFUSE   ➔ Trả về từ chối an toàn
             ├── REPORT   ➔ Ghi vào SQLite user_feedback (Consensus Check)
             ├── CLARIFY  ➔ Yêu cầu bổ sung địa điểm
             └── COMPUTE / WARN ➔ Kích hoạt lõi tính toán
             │
             ▼
[4. COMPUTE] ➔ Lõi Toán học Tất định:
             ├── Tra cứu lịch triều Phú An: Z_triều = H_triều + C (-0.18m)
             ├── Tỉa cạnh (Edge Pruning): d_flood(e) > H_safe(vehicle)
             ├── Dijkstra 2 tuyến song song:
             │     P_short (ngắn nhất vật lý)
             │     P_safe  (tránh ngập theo W_e = L_e * (1 + min(4, beta * R_e)))
             └── Tinh chỉnh Beta & Gamma_rain (Bonus Point)
             │
             ▼
[5. REASON]  ➔ Đánh giá đánh đổi Pareto: Quãng đường tăng vs Rủi ro ngập giảm
             │
             ▼
[6. VERIFY]  ➔ Kiểm chứng Deontic: Tuyến an toàn có vòng > 50% không?
             │
             ▼
[7. RESPOND] ➔ Render Đa phương tiện:
             ├── Bản đồ 3D PyDeck / 2D Folium (bám WKT lòng đường thật)
             ├── Mặt cắt địa hình "Lát cắt bánh kem 3D" (Plotly)
             ├── Biểu đồ dự báo thủy triều trạm Phú An (Google Flood Hub)
             └── AI Gemini diễn đạt câu trả lời thân thiện
```

---

## 6. BÁO CÁO KẾT QUẢ TRIỂN KHAI THỰC TẾ (ĐÃ HOÀN THÀNH 100%)

Sau khi thống nhất phương án kiến trúc, toàn bộ các thay đổi lớn đã được triển khai và kiểm thử thành công:

1. **Chuẩn hóa cấu trúc thư mục phân tầng (`src/orchestrator/` & `src/ui/`):**
   - Đã tách rời [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py) (Backend Core điều phối 7 bước) khỏi tầng giao diện.
   - Đã hợp nhất toàn bộ giao diện Apple Liquid Glass SaaS vào [`src/ui/`](../src/ui/) (`liquid_glass_theme.py`, `chat_assistant.py`, `maps.py`, `charts.py`).
   - Đã xóa sạch toàn bộ thư mục/file trùng lặp và lỗi thời: `src/frontend/`, `src/api_or_ui/`, `tests/frontend/`, `docs/frontend/`, `requirements-frontend.txt`, `src/database/visualizer.py`, `data/processed/district7_map.html`.
   - Đã gom báo cáo Word về thư mục duy nhất [`report/`](../report/).

2. **Khép kín vòng lặp phản hồi cộng đồng vào bảng `user_feedback` SQLite & EWMA:**
   - Cài đặt [`DatabaseManager.insert_user_feedback()`](../src/database/db_manager.py) và [`DatabaseManager.get_recent_user_feedback()`](../src/database/db_manager.py) ghi nhận trực tiếp phản hồi từ cả 3 nút bấm trên giao diện [`app.py`](../app.py) lẫn nhánh `REPORT` trong khung chat.
   - Cài đặt thuật toán **Đồng thuận Cộng đồng (Consensus Aggregation)**: khi có $\ge 3$ phản hồi cùng trạng thái trong 60 phút gần nhất cho một tuyến đường/phân đoạn, hệ thống tự động nâng điểm rủi ro ngập `risk_score` trong bảng `routing_edges`.
   - Cài đặt [`FloodAwarePathfinder.apply_community_feedback_to_graph()`](../src/deterministic/pathfinder.py) áp dụng công thức làm mượt **EWMA ($\alpha = 0.35$)** cập nhật tức thì trọng số ngập trên đồ thị RAM.

3. **Tối ưu hóa thuật toán Dijkstra & Benchmark 100 Truy vấn (`evaluation/benchmark_runner.py`):**
   - Tích hợp chỉ mục nút giao trong RAM (`_intersection_nodes_index`) giúp hàm `find_nearest_node` bỏ qua toàn bộ nút nội suy (`is_interpolated=True`) trong thời gian $O(V_{\text{main}})$, giữ tốc độ tìm đường 2 tuyến trung bình **$< 2\text{ms}$** (vượt xa SLA $< 50\text{ms}$).
   - Xây dựng [`evaluation/benchmark_runner.py`](../evaluation/benchmark_runner.py) tự động chạy 100 truy vấn thực nghiệm trên các kịch bản mưa và phương tiện.

4. **Kết quả Kiểm thử Tự động (`pytest`):**
   - Toàn bộ **138/138 test cases pass 100%** trong `4.38s` (bao gồm cả bộ kiểm thử mới [`tests/test_ui_and_feedback.py`](../tests/test_ui_and_feedback.py)).

---
> *Tài liệu này được lưu trữ tại `docs/KE_HOACH_TAI_CAU_TRUC_VA_TRIEN_KHAI_CHI_TIET.md` để toàn bộ 5 thành viên trong nhóm cùng theo dõi và đối soát.*

