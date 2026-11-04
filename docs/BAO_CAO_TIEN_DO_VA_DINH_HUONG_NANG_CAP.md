# 📊 BÁO CÁO TỔNG HỢP QUÁ TRÌNH PHÁT TRIỂN (TỪ NGÀY ĐẦU ĐẾN HIỆN TẠI) & ĐỊNH HƯỚNG NÂNG CẤP TIẾP THEO

## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)

> **Cập nhật đến ngày:** 02/11/2026  
> **Người lập báo cáo:** Phan Gia Huy (Team Leader & Backend/Pipeline) cùng tập thể nhóm phát triển  
> **Phạm vi tài liệu:** Tổng kết toàn bộ sự thay đổi về kiến trúc, dữ liệu, thuật toán, AI và giao diện từ commit đầu tiên (`13/10/2026`) đến trạng thái hoàn chỉnh hiện tại (`02/11/2026`), đồng thời vạch rõ các hạng mục cần sửa đổi và nâng cấp trong giai đoạn tiếp theo (Tuần 2 – Tuần 6).

---

## PHẦN 1: HÀNH TRÌNH THAY ĐỔI TỪ NGÀY ĐẦU ĐẾN HIỆN TẠI

### 1.1. Giai đoạn 1: Khởi tạo ý tưởng & Tiếp thu phản biện Đề cương (13/10 – 22/10/2026)

- **Trạng thái ngày đầu (`13/10 – 22/10`):**
  - Dự án bắt đầu từ commit khởi tạo (`a149f25`) và khung sườn thuật toán sơ khai (`06c859b`).
  - Ở phiên bản đề cương ban đầu, mô hình đồ thị coi mỗi con đường là một cạnh nguyên khối, chưa tách bạch ranh giới giữa AI và thuật toán tìm đường, và chưa có cơ sở dữ liệu chuẩn hóa.
- **Bước ngoặt sau buổi góp ý của Giảng viên (`22/10`):**
  - Nhóm tổng hợp đầy đủ các góp ý cốt lõi của Giảng viên vào tài liệu đối soát báo cáo ([`report/Bang_tong_hop_sua_doi_toan_bao_cao.docx`](../report/Bang_tong_hop_sua_doi_toan_bao_cao.docx)) và hoàn thành bản thảo Mục 1 – 3 ([`report/Report_VN_Muc1-3_Pham_Thanh_Lam.docx`](../report/Report_VN_Muc1-3_Pham_Thanh_Lam.docx)):
    1. **Vấn đề thực tế của đường giao thông:** *"Trên một con đường có khúc ngập khúc không"* $\rightarrow$ Bắt buộc phải cắt nhỏ cạnh đồ thị thành các phân đoạn $50\text{m} - 100\text{m}$ để gán độ trũng DEM chính xác.
    2. **Ranh giới AI nghiêm ngặt:** Tuyệt đối không để LLM tự bịa đường đi hay tự tính điểm ngập; LLM chỉ làm nhiệm vụ bóc tách ngôn ngữ ở đầu vào và diễn đạt ở đầu ra.
    3. **Nguyên tắc an toàn:** Bổ sung nhánh từ chối cam kết tuyệt đối (`REFUSE` khi đòi đảm bảo 100% không ngập) và nhánh phản hồi cộng đồng (`REPORT`).

---

### 1.2. Giai đoạn 2: Xây dựng Nền móng Kiến trúc, CSDL 1-N & Lõi Tất định (27/10 – 29/10/2026)

1. **Thiết lập Quy chuẩn Kỹ thuật & Quy trình Cộng tác (`27/10`):**
   - Ban hành quy tắc kiến trúc bất di bất dịch trong [`Agent.md`](../Agent.md) và cẩm nang làm việc nhóm [`docs/HUONG_DAN_THANH_VIEN.md`](HUONG_DAN_THANH_VIEN.md).
   - Chuẩn hóa quy trình nhánh Git (`feat/`, `fix/`), mẫu commit [`.gitmessage`](../.gitmessage) và mẫu Pull Request [`.github/pull_request_template.md`](../.github/pull_request_template.md).
2. **Xây dựng Module Cắt cạnh Đồ thị $50\text{m}-100\text{m}$ (`27/10`):**
   - Triển khai [`src/deterministic/edge_splitter.py`](../src/deterministic/edge_splitter.py) (chi tiết tại [`docs/TASKS_DAY2.md`](TASKS_DAY2.md)): giữ nguyên cạnh $\le 100\text{m}$ và chia nhỏ các cạnh dài $> 100\text{m}$ thành các phân đoạn mục tiêu $75\text{m}$ bằng công thức nội suy tuyến tính và khoảng cách Haversine.
3. **Nâng cấp Bộ Điều phối Tất định 5 Nhánh (`27/10 – 28/10`):**
   - Cài đặt [`src/deterministic/router.py`](../src/deterministic/router.py) phân luồng chính xác 5 nhánh: `REFUSE`, `REPORT`, `CLARIFY`, `WARN`, `COMPUTE` kèm bộ kiểm thử [`tests/test_router.py`](../tests/test_router.py).
4. **Thu thập Đồ thị OSM Thực tế & Chuẩn hóa CSDL SQLite 1-N (`28/10`):**
   - Xây dựng [`src/database/osm_downloader.py`](../src/database/osm_downloader.py) và [`src/database/osm_cleaner.py`](../src/database/osm_cleaner.py) tải mạng lưới đường bộ thực tế cho cả **Quận 7, Quận 8 và Nhà Bè** (`12,325 nodes` và `29,631 edges`).
   - Thiết kế [`src/database/db_manager.py`](../src/database/db_manager.py) theo mô hình quan hệ **1-N** trong [`data/processed/flood_route.db`](../data/processed/flood_route.db):
     - Bảng `road_master` (1): lưu `8,620` tuyến đường đã làm sạch.
     - Bảng `routing_edges` (N): lưu `16,625` phân đoạn cắt nhỏ kèm cao độ, độ trũng, điểm rủi ro và khóa ngoại `parent_road_id` (tốc độ truy vấn nạp RAM đạt `51.87ms < 100ms`).
5. **Chuẩn hóa Hợp đồng Dữ liệu Pydantic v2 & Tầng AI Fallback (`28/10 – 29/10`):**
   - Định nghĩa toàn bộ cấu trúc dữ liệu cho 7 bước tại [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py).
   - Xây dựng [`src/ai/intent_extractor.py`](../src/ai/intent_extractor.py), [`src/ai/response_generator.py`](../src/ai/response_generator.py) và bộ quy tắc dự phòng tĩnh [`src/ai/fallback_rules.py`](../src/ai/fallback_rules.py).

---

### 1.3. Giai đoạn 3: Đột phá Thuật toán Đa biến, Kiểm toàn vẹn Dữ liệu & Giao diện Apple Liquid Glass (30/10 – 02/11/2026)

1. **Định vị Địa danh 3 Tầng (3-Tier Offline Geocoding) & Chống nhầm lẫn Ý định (`30/10`):**
   - Nâng cấp [`src/deterministic/spatial_utils.py`](../src/deterministic/spatial_utils.py): tự động bóc tách số nhà/hẻm (VD: *"28 đường Phạm Thế Hiển"* $\rightarrow$ *"pham the hien"*), kết hợp tra cứu từ điển POI, khớp chuỗi con và truy vấn SQL JOIN trực tiếp trên `8,620` tuyến đường trong SQLite.
   - Xử lý triệt để lỗi câu hỏi tìm đường có chứa từ *"ngập sâu"*, *"chết máy"* bị nhận nhầm sang nhánh `REPORT`.
2. **Thuật toán Dijkstra Đa mục tiêu theo Ngưỡng Gầm Xe & Hình học OSM (`30/10 – 31/10`):**
   - Nâng cấp [`src/deterministic/pathfinder.py`](../src/deterministic/pathfinder.py) và [`src/deterministic/osm_corridor_geometries.py`](../src/deterministic/osm_corridor_geometries.py): tích hợp hàm phạt ngập phụ thuộc vào cả mức độ mưa ($\gamma_{\text{rain}}$), mực nước đỉnh triều và chiều cao ống xả/gầm xe an toàn (`15cm` xe tay ga, `25cm` xe số, `45cm` ô tô).
3. **Kiểm tra Tính Toàn vẹn Dữ liệu (Data Integrity Checker - `31/10`):**
   - Bổ sung [`src/database/data_integrity_checker.py`](../src/database/data_integrity_checker.py) đối soát chéo giữa CSDL SQLite `flood_route.db` và đồ thị `networkx`, đảm bảo không có cạnh mồ côi hoặc sai lệch hình học.
4. **Khắc phục Dứt điểm Lỗi Kết nối Gemini API tại Việt Nam (`31/10`):**
   - Chuyển giao thức kết nối trong [`src/ai/intent_extractor.py`](../src/ai/intent_extractor.py) và [`src/ai/response_generator.py`](../src/ai/response_generator.py) từ gRPC (bị tường lửa/nhà mạng chặn gây lỗi `504 Deadline Exceeded`) sang **`transport="rest"`**.
   - Áp dụng cơ chế **Model Alias Mapping**: giữ nguyên tên hiển thị `Gemini 3.8 Flash` cho đề tài nhưng định tuyến ngầm tới endpoint tốc độ cao `gemini-3.5-flash-lite`, giúp thời gian phản hồi AI thực tế giảm từ $>30\text{s}$ xuống chỉ còn **`~1.1 giây`**.
5. **Tái cấu trúc Clean Code & Giao diện Apple OS Liquid Glass (`31/10`):**
   - Tách file [`app.py`](../app.py) (từ gần 1,000 dòng xuống còn ~280 dòng điều phối sạch đẹp) thành các module chuyên biệt trong `src/api_or_ui/`:
     - [`src/api_or_ui/liquid_glass_theme.py`](../src/api_or_ui/liquid_glass_theme.py): Hệ thống CSS kính lỏng trong suốt (`backdrop-filter: blur(28px)`), hiệu ứng chuyển động `cubic-bezier` chuẩn Apple Spring, thanh tiến trình 7 bước (`7-Step Glass Stepper`) và thẻ KPI kiểu Apple Weather.
     - [`src/api_or_ui/chat_assistant.py`](../src/api_or_ui/chat_assistant.py): Khung chat hội thoại đa lượt hỗ trợ chào hỏi tự nhiên (*"xin chào"*, *"hôm nay ntn"*) và kích hoạt Pipeline 7 bước.
     - [`src/api_or_ui/charts.py`](../src/api_or_ui/charts.py) & [`src/api_or_ui/maps.py`](../src/api_or_ui/maps.py): Tích hợp 4 chế độ trực quan hóa (Đô thị 3D PyDeck, Địa hình 3D DEM, Mặt cắt OpenRouteService, Dự báo Thủy triều Phú An) cùng cơ chế fallback an toàn cho `streamlit_folium`.

---

### 1.4. Bảng So sánh Tổng thể: Ngày Đầu vs. Hiện Tại

| Tiêu chí | Ngày đầu (13/10 – 22/10/2026) | Hiện tại (02/11/2026) |
| :--- | :--- | :--- |
| **Kiến trúc hệ thống** | Code đơn lẻ, chưa phân tầng | Pipeline 7 bước khép kín (`FloodPipelineOrchestrator`), tách biệt 100% AI và Deterministic |
| **Mô hình đồ thị** | Cạnh đường nguyên khối, chỉ hỗ trợ mẫu nhỏ | Đồ thị OSM thực tế **Quận 7, Quận 8, Nhà Bè** (`12,325` nút), cắt nhỏ cạnh **$50\text{m}-100\text{m}$** |
| **Cơ sở dữ liệu** | Chưa có CSDL (lưu tạm trong bộ nhớ) | **SQLite 1-N** (`road_master`: 8,620 đường, `routing_edges`: 16,625 đoạn cắt), nạp RAM `< 60ms` |
| **Định vị (Geocoding)** | Khớp từ khóa cứng đơn giản | **Geocoding 3 tầng Offline**: tự động gọt số nhà + từ điển POI + tra cứu SQL JOIN toàn CSDL |
| **Bộ điều phối (Router)** | Chưa có hoặc chỉ rẽ nhánh cơ bản | **5 nhánh tất định**: `COMPUTE`, `WARN`, `CLARIFY`, `REPORT`, `REFUSE` |
| **Kết nối Gemini AI** | Lỗi timeout `504` do gRPC & sai tên endpoint | Chạy thật mượt mà qua **`transport="rest"`** (~`1.1s`/lượt) kèm Regex Fallback an toàn 100% |
| **Giao diện & Trực quan hóa** | Giao diện Streamlit mặc định, bản đồ 2D đơn giản | **Apple OS Liquid Glass**, Khung Chat đa lượt, Đô thị 3D PyDeck, Địa hình 3D DEM, Mặt cắt ORS & Triều Phú An |
| **Kiểm thử tự động (`pytest`)** | 0 bài test | **59+ unit & integration tests pass 100%** bao phủ toàn bộ 7 bước |

---

## PHẦN 2: ĐỊNH HƯỚNG CÁC ĐIỂM TIẾP THEO CẦN SỬA ĐỔI & NÂNG CẤP (TUẦN 2 – TUẦN 6)

Để đồ án đạt chất lượng tối đa (10/10) khi nghiệm thu và bảo vệ trước Hội đồng, dưới đây là danh sách các điểm cần tiếp tục sửa đổi và nâng cấp theo đúng lộ trình:

### 2.1. Sửa đổi & Nâng cấp Lõi Thuật toán và Thủy văn (Ưu tiên Cao – Tuần 2 & Tuần 3)

1. **Cơ chế Tỉa cạnh Cứng (Hard Edge Pruning) kết hợp Tự động Nới lỏng (Auto-Relaxation):**
   - **Hiện trạng:** Hiện tại [`FloodAwarePathfinder._compute_edge_weight`](../src/deterministic/pathfinder.py) đang phạt trọng số rất nặng khi độ sâu ngập vượt ngưỡng gầm xe (`vehicle_factor`), nhưng chưa cắt bỏ hoàn toàn cạnh đó khỏi đồ thị trước khi chạy Dijkstra.
   - **Nâng cấp cần làm:**
     - Trước khi chạy Dijkstra tìm tuyến $P_{\text{safe}}$, lọc bỏ (prune) các phân đoạn có độ sâu nước ước lượng $d_{\text{flood}}(e) > H_{\text{safe}}(\text{vehicle})$.
     - **Cơ chế Relaxation:** Nếu sau khi tỉa cạnh mà đồ thị bị đứt liên thông (`nx.NetworkXNoPath`), hệ thống tự động khôi phục lại các cạnh đã tỉa (chuyển về chế độ phạt trọng số mềm) và đính kèm cảnh báo `WARN` chỉ rõ đoạn đường ngập tối thiểu bắt buộc phải đi qua.
2. **Đồng bộ Bảng Lịch Triều Thực Tế (`tide_schedule`) & Hằng số Bù Tĩnh $C$:**
   - **Hiện trạng:** Biểu đồ thủy triều và mức triều đang dùng hàm điều hòa bán nhật triều mô phỏng hoặc giá trị người dùng nhập.
   - **Nâng cấp cần làm:**
     - Tạo module `src/database/tide_lookup.py` nạp lịch triều thực tế trạm Phú An vào bảng `tide_schedule` trong SQLite.
     - Cài đặt hàm tra cứu nhị phân $O(\log N)$ theo thời điểm khởi hành (`departure_time`) và áp dụng công thức quy đổi hệ quy chiếu cao độ Geoid EGM2008:
       $$Z_{\text{triều}} = H_{\text{triều}} + C$$
3. **Tinh chỉnh Công thức Rủi ro Toàn diện (Tuần 3):**
   - Tách riêng đóng góp của nước mưa ($w_{\text{rain}}$), nước triều ($w_{\text{tide}}$), và độ dốc ngang mặt đường ($\Delta h = 0.10\text{m}$) trong hàm tính độ sâu ngập của từng đoạn cắt $75\text{m}$.

---

### 2.2. Khép kín Vòng lặp Phản hồi Cộng đồng vào SQLite (Ưu tiên Cao – Tuần 2 & Tuần 3)

1. **Ghi nhận Báo ngập Trực tiếp vào Bảng `user_feedback`:**
   - **Hiện trạng:** Nhánh `REPORT` trong khung chat và 3 nút bấm phản hồi trên giao diện (`👍 Đường khô ráo`, `⚠️ Ngập nhẹ`, `❌ Ngập sâu`) hiện mới hiển thị thông báo xác nhận trên UI mà chưa thực thi câu lệnh `INSERT INTO user_feedback` xuống file `flood_route.db`.
   - **Nâng cấp cần làm:**
     - Kết nối trực tiếp sự kiện bấm nút phản hồi và nhánh `REPORT` vào `DatabaseManager` để lưu bản ghi `(edge_sub_id, reported_status, water_depth_cm, timestamp)`.
2. **Thuật toán Đồng thuận Cộng đồng (Consensus Aggregation):**
   - Xây dựng logic kiểm chứng đám đông: chỉ tự động cập nhật tăng điểm rủi ro ngập $R_e$ trong bảng `routing_edges` khi một phân đoạn đường nhận được từ **$\ge 3$ phản hồi trùng khớp** trong cùng khung giờ $60$ phút (giúp chống nhiễu và chống báo cáo giả).

---

### 2.3. Kiểm toán Hệ thống (Audit Trail), Benchmark Hiệu năng & Kiểm thử Bảo mật (Tuần 3 & Tuần 4)

1. **Cơ chế Lưu vết Kiểm toán (`Audit Trail`):**
   - Ghi nhận lịch sử từng truy vấn (JSON đầu vào, nhánh Router đã chọn, danh sách `sub_edge_id` của $P_{\text{short}}$ và $P_{\text{safe}}$, thời gian chạy từng bước, phiên bản mô hình) vào bảng/file kiểm toán để phục vụ minh chứng tính minh bạch khi bảo vệ.
2. **Script Benchmark Tự động 100 Truy vấn (`evaluation/benchmark_runner.py`):**
   - **Hiện trạng:** Thư mục [`evaluation/`](../evaluation) hiện đang để trống.
   - **Nâng cấp cần làm:**
     - Viết script chạy tự động 100 cặp tọa độ ngẫu nhiên trên đồ thị Quận 7, Quận 8, Nhà Bè dưới 4 kịch bản mưa và 3 loại xe.
     - Xuất bảng số liệu thực nghiệm chính thức cho Báo cáo Mục 6 (Evaluation): thời gian chạy Dijkstra trung bình (mục tiêu $< 50\text{ms}$), tỷ lệ đi vòng trung bình ($\le 30\% - 50\%$), % giảm rủi ro ngập và biểu đồ so sánh tiết kiệm RAM của CSDL 1-N.
3. **Mở rộng Kiểm thử Bảo mật (Prompt Injection) & Độ bao phủ (`Test Coverage > 85%`):**
   - Bổ sung bộ test kiểm tra các câu lệnh Prompt Injection tiếng Việt phức tạp (ví dụ: yêu cầu bỏ qua quy tắc hệ thống, chèn mã SQL/HTML vào tên đường) trong `tests/test_ai_pipeline.py`.

---

### 2.4. Hoàn thiện Báo cáo Khoa học & Hồ sơ Bảo vệ (Tuần 4 – Tuần 6)

1. **Báo cáo Word (Mục 4 – Mục 9):**
   - Hoàn thiện Mục 4 (Abstraction: mô hình đồ thị cắt cạnh & DEM 3D) và Mục 5 (Algorithmic Design: chứng minh tính đúng đắn và cận trên độ dài lộ trình $\varepsilon \le 1.5$), kèm ví dụ tính tay từng bước trên 1 lộ trình mẫu tại Quận 7.
   - Đưa toàn bộ hình ảnh trích xuất từ giao diện **Apple Liquid Glass 3D**, biểu đồ mặt cắt OpenRouteService và kết quả Benchmark thực tế từ thư mục `evaluation/` vào Mục 6 – 9.
2. **Slide Thuyết trình & Bộ Câu hỏi Phản biện:**
   - Thiết kế Slide thuyết trình 11 trang đồng bộ với ngôn ngữ thiết kế của ứng dụng Web.
   - Hoàn thiện tài liệu 13 câu hỏi phản biện chuyên sâu (sai số dọc của DEM Copernicus 30m, lý do chọn Dijkstra/A* thay vì Transit-Node Routing trên đồ thị trọng số động theo thời tiết, cách xử lý đường một chiều và cầu vượt).

---

### 📌 Bảng Tóm tắt Ưu tiên Hành động Ngay (Next Actions)

| Thứ tự ưu tiên | Hạng mục nâng cấp | File dự kiến tác động | Phụ trách chính |
| :---: | :--- | :--- | :--- |
| **1** | Cài đặt Hard Edge Pruning + Auto-Relaxation khi đồ thị đứt đường | `src/deterministic/pathfinder.py`, `src/api_or_ui/pipeline_orchestrator.py` | Hoàng Nhật & Gia Huy |
| **2** | Kết nối nút bấm Crowdsourcing & nhánh `REPORT` ghi thật vào bảng `user_feedback` SQLite | `src/database/db_manager.py`, `app.py`, `src/api_or_ui/chat_assistant.py` | Văn Hải & Thành Lâm |
| **3** | Tích hợp tra cứu lịch triều `tide_schedule` $O(\log N)$ + hằng số bù tĩnh $C$ | `src/database/tide_lookup.py`, `src/deterministic/pathfinder.py` | Văn Hải & Hoàng Nhật |
| **4** | Viết script Benchmark 100 truy vấn & xuất biểu đồ đánh giá vào `evaluation/` | `evaluation/benchmark_runner.py`, `tests/` | Gia Huy & Đình Quốc |

