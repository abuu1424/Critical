# 📘 BÁO CÁO CẬP NHẬT DỰ ÁN – MVP PRE-PRESENTATION (TUẦN 08)

**Đồ án:** Flood-Aware Route Assistant (Hệ thống Hỗ trợ Tìm đường Tránh ngập 3D)  
**Môn học:** CSC10014 – Tư Duy Tính Toán (Computational Thinking)  
**Đơn vị:** Khoa Công nghệ Thông tin – Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT – HCMUS)  
**Nhóm thực hiện:** Nhóm 01 (Lớp 25_2)  
**Phạm vi cập nhật:** Phần **System Design**, **MVP Feature Selection (MoSCoW)**, **Feature Specification** & **Testing** (Phụ trách: **Phan Gia Huy – Team Leader & Backend/Pipeline**)  
**Ngày cập nhật:** 17/11/2026  

---

## 1. PROJECT ANALYSIS (CẬP NHẬT PHÂN TÍCH BÀI TOÁN & TƯ DUY TÍNH TOÁN)

### 1.1. Bối cảnh & Yêu cầu cốt lõi
Các ứng dụng chỉ đường truyền thống (như Google Maps) tối ưu trên mặt phẳng 2D theo khoảng cách hoặc thời gian, bỏ qua cao độ địa hình (trục Z) và động lực học thủy văn (mưa + triều cường). Tại khu vực Nam Sài Gòn (**Quận 7, Quận 8, Huyện Nhà Bè**), tuyến đường ngắn nhất thường đi qua các "rốn ngập" cục bộ (Nguyễn Hữu Thọ đoạn Lotte Mart, Huỳnh Tấn Phát, Trần Xuân Soạn), gây chết máy phương tiện.

### 1.2. Ứng dụng 4 Trụ cột Tư duy Tính toán (Computational Thinking)
1. **Phân rã (Decomposition):**
   - Tách bài toán lớn thành **Pipeline 7 bước độc lập**: `1. REQUEST` $\rightarrow$ `2. UNDERSTAND` $\rightarrow$ `3. ROUTE` $\rightarrow$ `4. COMPUTE` $\rightarrow$ `5. REASON` $\rightarrow$ `6. VERIFY` $\rightarrow$ `7. RESPOND/ACT` (điều phối tại `src/orchestrator/pipeline_orchestrator.py`).
   - Chia nhỏ cạnh đường OSM dài $>100\text{m}$ thành các phân đoạn $50\text{m} - 100\text{m}$ (`src/deterministic/edge_splitter.py`) để cô lập chính xác rốn ngập cục bộ mà không phạt oan toàn bộ con đường.
2. **Trừu tượng hóa (Abstraction):**
   - **Chuẩn hóa CSDL quan hệ 1–N** (`road_master` $\rightarrow$ `routing_edges` trong `data/processed/flood_route.db`): tách siêu dữ liệu tên đường khỏi dữ liệu hình học/cao độ để nạp đồ thị định tuyến nhanh vào RAM.
   - **Ranh giới AI bất biến (`Agent.md`):** Tách biệt hoàn toàn **tầng Ngôn ngữ (AI/LLM)** và **tầng Tính toán (Deterministic)**. LLM tuyệt đối không được tính trọng số, tìm đường hay tự sinh số liệu ngập.
3. **Nhận diện mẫu (Pattern Recognition):**
   - Phân loại câu hỏi đầu vào thành 3 lớp ý định cấp hội thoại (`AREA_STATUS`, `CHAT`, `PIPELINE`) và **5 nhánh xử lý tất định** (`REFUSE`, `REPORT`, `CLARIFY`, `WARN`, `COMPUTE`).
   - Nhận diện chu kỳ bán nhật triều không đều trạm Phú An, 6 dạng mặt cắt dọc địa hình, và mã hóa tường minh **5 mẫu Tư duy Tính toán (CT Pattern Tags)** trong `src/deterministic/pathfinder.py` & `edge_splitter.py`: `Pattern A1: Shortest-path trap`, `Pattern A2: Local sink`, `Pattern A3: Tide + Rain`, `Pattern B1: Detour tolerance`, `Pattern B2: Noisy reports`.
4. **Thiết kế thuật toán (Algorithm Design):**
   - **Edge Pruning (Tỉa cạnh theo gầm xe):** Loại bỏ cạnh có độ sâu nước ước tính vượt ngưỡng an toàn $C_v$ (Xe tay ga: $15\text{cm}$, Xe số: $25\text{cm}$, Ô tô: $45\text{cm}$), kèm cơ chế nới lỏng an toàn (`RELAXED_FALLBACK`) khi mọi nhánh đều ngập sâu.
   - **Dual-Dijkstra + Pareto Calibration 27 phép thử:** Tìm song song tuyến ngắn nhất ($P_{short}$) và tuyến tránh ngập ($P_{safe}$) theo hàm phạt $W_e = L_e \times (1 + \gamma_{\text{rain}} \cdot \min(4, \beta \cdot R_e) \cdot f_{\text{vehicle}})$, tự động hiệu chỉnh qua $7 \times 4 - 1 = 27$ tổ hợp $(\beta, \gamma)$ để độ đi vòng không vượt quá ngưỡng $50\%$, kết hợp micro-detour qua Đường Số 3, fallback đồ thị chi tiết SQLite ($28.455$ nút / $45.761$ đoạn cắt) khi ngoài trục chính ($> 60\text{m}$), và pin snapping ($1-150\text{m}$).

---

## 2. FEATURE SPECIFICATION (ĐẶC TẢ TÍNH NĂNG HỆ THỐNG)

| Mã | Tên tính năng | Mô tả chức năng & Đầu vào / Đầu ra | Trạng thái (MVP) |
| :--- | :--- | :--- | :---: |
| **F1** | **Trích xuất Ý định Đa mô hình & Ngữ cảnh Đa lượt** | Nhận câu tiếng Việt tự nhiên, bóc tách `origin`, `destination`, `rain_level`, `vehicle_type`, `tide_level`, `departure_time`, `is_community_report` theo schema Pydantic v2 (`ExtractedIntent`); hỗ trợ ngữ cảnh hội thoại đa lượt không lưu server (`src/ai/conversation_context.py`) và fallback Regex tĩnh 0 ms (`fallback_rules.py`). | ✅ Hoàn thành |
| **F2** | **Điều phối Tất định 5 Nhánh (`DeterministicRouter`)** | Rẽ nhánh an toàn theo thứ tự ưu tiên: `REFUSE` (injection / ngoài vùng Q7-Q8-Nhà Bè / đòi cam kết 100%) $\rightarrow$ `REPORT` (báo ngập) $\rightarrow$ `CLARIFY` (thiếu/mơ hồ địa điểm) $\rightarrow$ `WARN` (mưa lớn / triều $\ge 1.50\text{m}$ / tuyến tham khảo) $\rightarrow$ `COMPUTE`. | ✅ Hoàn thành |
| **F3** | **Tìm đường Tránh ngập 3D (Dual-Dijkstra + Fallback SQLite)** | Tính song song $P_{short}$ và $P_{safe}$, tỉa cạnh theo gầm xe $C_v$, hiệu chỉnh Pareto 27 phép thử, micro-detour qua Đường Số 3, tự động fallback sang đồ thị chi tiết SQLite ($28.455$ nút / $45.761$ đoạn cắt) khi cách trục chính $> 60\text{m}$, pin snapping và kiểm chứng từng cạnh (`route_verifier.py`). | ✅ Hoàn thành |
| **F4** | **Dữ liệu Thời tiết & Thủy triều Thời gian thực** | Kết nối Open-Meteo API lấy lượng mưa hiện tại/dự báo theo tọa độ trung điểm tuyến (hoặc điểm tham chiếu khu vực) và tra cứu lịch triều Phú An $O(\log N)$ (`768` bản ghi) quy đổi Geoid EGM2008 ($C = -0.18\text{m}$). | ✅ Hoàn thành |
| **F5** | **Trực quan hóa Web 4 Tab & Lưu tuyến Trình duyệt (`app.py`)** | Tab 1: Bản đồ 2D Folium / 3D PyDeck / Mặt cắt Plotly & Autocomplete 2.267 đường; Tab 2: Chat AI đa lượt & Báo ngập cộng đồng (EWMA $\alpha=0.35$, đồng thuận $\ge 3$); Tab 3: Thủy văn theo giờ thực & DEM 3D; Tab 4: Kiểm chứng Pipeline 7 bước & tham số $(\beta, \alpha)$; ghi nhớ tuyến trên `localStorage` 7 ngày (`src/ui/browser_route_memory.py`). | ✅ Hoàn thành |
| **F6** | **Vòng lặp Phản hồi Cộng đồng (Crowdsourcing EWMA)** | Lưu báo cáo ngập vào SQLite `user_feedback`; chỉ cập nhật đồ thị RAM khi đạt ngưỡng đồng thuận $\ge 3$ báo cáo trùng khớp trong 60 phút để chống tin báo giả đơn lẻ. | ✅ Hoàn thành |

---

## 3. SYSTEM DESIGN (KIẾN TRÚC & CÁC QUYẾT ĐỊNH THIẾT KẾ CẬP NHẬT)

### 3.1. Kiến trúc Pipeline 7 Bước (`FloodPipelineOrchestrator`)
Luồng xử lý khép kín tại [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py):

```text
[1. REQUEST]      UserRequest (chuẩn hóa chuỗi, kiểm tra độ dài)
       │
       ▼
[2. UNDERSTAND]   Guardrails chặn Prompt Injection / rò rỉ secret
                  AI IntentExtractor (Groq / Gemini REST) + StaticFallbackExtractor
                  Hỗ trợ ghép ngữ cảnh đa lượt (extract_with_pending_route)
       │
       ▼
[3. ROUTE]        SpatialService.geocode() (3 tầng Offline + SQLite 8.620 đường)
                  Lấy mưa thực tế Open-Meteo (resilient) & tra triều Phú An O(log N)
                  DeterministicRouter phân luồng: REFUSE / REPORT / CLARIFY / WARN / COMPUTE
       │
       ▼
[4. COMPUTE]      FloodAwarePathfinder: Tỉa cạnh theo gầm xe C_v + Dual-Dijkstra
       │
       ▼
[5. REASON]       Đánh đổi Pareto (ΔL% đi vòng vs -% giảm rủi ro ngập)
       │
       ▼
[6. VERIFY]       Deontic Verification (route_verifier.py): kiểm tra từng cạnh thực tế
                  (nối thông, độ sâu ≤ C_v, đi vòng ≤ 50%), hạ cấp WARN nếu chưa đạt ngưỡng
       │
       ▼
[7. RESPOND/ACT]  ResponseGenerator (Template tất định + 1 câu diễn giải Gemini có kiểm soát)
                  Vẽ bản đồ Folium 2D / PyDeck 3D / Mặt cắt Plotly trên Web 4 Tab
```

### 3.2. Các Quyết định Thiết kế & Cải tiến Kỹ thuật Mới nhất (Cập nhật Tuần 08)

1. **Cơ chế Resilient Real-Time Weather & Khởi tạo Trạng thái Thực tế:**
   - Sửa triệt để lỗi đồng hồ giả lập năm 2026 làm `OpenMeteoRainService.fetch()` bị văng `ValueError("Weather data is stale")` và rơi về mức mưa mặc định `MEDIUM`. Bổ sung hàm `fetch_rain_snapshot_resilient()` trong [`src/ai/area_status.py`](../src/ai/area_status.py) và [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py) để đồng bộ thời gian thực với Open-Meteo, hiển thị chính xác trạng thái **`☀️ Trời khô ráo, hiện không mưa`** khi lượng mưa $= 0.0\text{ mm/h}$.
   - Trong [`app.py`](../app.py), loại bỏ việc khởi tạo cứng `RainLevel.HEAVY` lúc mở trang và thay giá trị tĩnh `1.48 m` ở Tab 3 bằng mực nước triều Phú An tra cứu theo giờ thực tế từ `db_manager`.
2. **Kiến trúc AI Multi-Model Mượt mà & Chống lỗi HTTP 404:**
   - Trong [`src/ai/llm_provider.py`](../src/ai/llm_provider.py), bổ sung bảng ánh xạ `_LIVE_GEMINI_FALLBACK_MODELS` và `_LIVE_GROQ_FALLBACK_MODELS` để tự động chuyển sang các endpoint model đang hoạt động (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `gemini-2.5-flash-lite`, `gemini-2.5-flash`, `gemini-2.0-flash`) nếu mã model hiển thị gặp HTTP 400/404, giúp giữ nguyên 100% contract kiểm thử mà vẫn chạy mượt khi gọi API thật.
   - Trong [`src/ui/chat_assistant.py`](../src/ui/chat_assistant.py), các câu hỏi thăm trạng thái chung như *"hôm nay ntn"*, *"thời tiết hôm nay thế nào"* ở chế độ Online tự động gọi Open-Meteo lấy số liệu thực tế thay vì trả lời mẫu tĩnh.
3. **Chuẩn hóa Bóc tách Địa danh, Centroid Geocoding & Tối ưu Đồ thị Chi tiết:**
   - Nâng cấp `_location_mentioned()` trong [`src/ai/intent_extractor.py`](../src/ai/intent_extractor.py) để chấp nhận các từ viết tắt phổ biến (`ĐH` $\leftrightarrow$ `Đại học`, `TĐT`/`TDTU` $\leftrightarrow$ `Tôn Đức Thắng`, `BV` $\leftrightarrow$ `Bệnh viện`, `Q7`/`Q8` $\leftrightarrow$ `Quận 7`/`Quận 8`, `KDC`, `KCX`, `KCN`, `UBND`) và mở rộng `KNOWN_LOCATIONS` trong [`src/ai/fallback_rules.py`](../src/ai/fallback_rules.py) lên 80+ địa danh/trục đường trọng điểm; đồng thời bổ sung [`src/ai/conversation_context.py`](../src/ai/conversation_context.py) và [`src/ui/browser_route_memory.py`](../src/ui/browser_route_memory.py) hỗ trợ ngữ cảnh đa lượt và lưu tuyến gần nhất 7 ngày trên trình duyệt.
   - Trong [`src/deterministic/spatial_utils.py`](../src/deterministic/spatial_utils.py) & [`src/deterministic/pathfinder.py`](../src/deterministic/pathfinder.py): áp dụng **Centroid Geocoding** trên toàn bộ `2.267` tên đường SQLite (phân biệt hẻm theo số nhà), **27-trial Pareto recalibration** + **5 CT Pattern Tags**, micro-detour qua Đường Số 3, **SQLite Detail Graph Fallback** ($28.455$ nút / $45.761$ đoạn cắt) khi ngoài trục chính ($> 60\text{m}$), pin snapping ($1-150\text{m}$), và tối ưu cặp nút khi `start_node == end_node`.

---

## 4. MVP FEATURE SELECTION (PHÂN LOẠI TÍNH NĂNG BẰNG PHƯƠNG PHÁP MoSCoW)

Để đảm bảo sản phẩm **MVP (Tuần 08)** chạy ổn định từ đầu đến cuối (end-to-end) và giải quyết trọn vẹn bài toán cốt lõi, nhóm áp dụng phương pháp **MoSCoW** để phân tách phạm vi giữa **MVP (Tuần 08)** và **Final Presentation (Tuần 10)**:

| Phân nhóm MoSCoW | Tính năng / Hạng mục | Mốc bàn giao | Lý do lựa chọn (Rationale) |
| :--- | :--- | :---: | :--- |
| **Must-Have** *(Bắt buộc cho MVP)* | Pipeline 7 bước khép kín (`FloodPipelineOrchestrator`) & ranh giới AI/Deterministic (`Agent.md`) | **MVP (Tuần 08)** | Là xương sống kiến trúc thể hiện Tư duy Tính toán (Decomposition & Abstraction). |
| **Must-Have** | Bộ điều phối tất định 5 nhánh (`COMPUTE`, `WARN`, `CLARIFY`, `REPORT`, `REFUSE`) + Guardrails bảo mật | **MVP (Tuần 08)** | Đảm bảo an toàn hệ thống, chống Prompt Injection/rò rỉ secret và từ chối cam kết 100% không ngập. |
| **Must-Have** | CSDL SQLite 1–N (`8.620` đường / `28.455` nút / `45.761` đoạn cắt $50-100\text{m}$) + Dual-Dijkstra + Tỉa cạnh theo gầm xe $C_v$ + Pareto 27 phép thử & Fallback đồ thị chi tiết | **MVP (Tuần 08)** | Giải quyết trực tiếp bài toán lõi: tìm được $P_{short}$ và $P_{safe}$ theo từng loại xe trên cả trục chính lẫn 2.267 tên đường trong SQLite. |
| **Must-Have** | Kết nối mưa thực tế Open-Meteo + Tra cứu triều Phú An $O(\log N)$ + Multi-Model AI (`conversation_context.py`) + Giao diện Web 4 Tab chạy live (`app.py`) | **MVP (Tuần 08)** | Bắt buộc để demo trực tiếp (Live Demo) trong buổi đánh giá Tuần 08 với trải nghiệm mượt mà cả online lẫn offline. |
| **Should-Have** *(Nên có, hoàn thiện thêm cho Final)* | Mở rộng tổng hợp thời tiết đa khu vực (Q7 + Q8 + Nhà Bè trong 1 truy vấn) & tinh chỉnh trực quan hóa chỉ dẫn từng đoạn hẻm | **Final (Tuần 10)** | Hiện tại MVP đã trả lời trực tiếp thời tiết thực tế tại điểm tham chiếu từng khu vực và vẽ được lộ trình qua đồ thị chi tiết; bản Final sẽ tối ưu UX tổng hợp liên quận. |
| **Should-Have** | Hoàn thiện bộ đánh giá thực nghiệm đối chiếu rốn ngập thực địa & đánh giá ngôn ngữ hội thoại tự động (`live_chat_language_eval.py`) | **Final (Tuần 10)** | Đã có nền tảng benchmark 100 truy vấn (`< 50ms`) và 512 pytest cho MVP; Tuần 10 sẽ bổ sung báo cáo đối chiếu thực địa chi tiết hơn. |
| **Could-Have** *(Có thể bổ sung nếu dư thời gian)* | Mở rộng dữ liệu bản đồ sang Quận 4, Quận 1, Bình Chánh; định tuyến qua nhiều điểm trung gian (Multi-stop) | **Final (Tuần 10)** | Không ảnh hưởng đến việc chứng minh thuật toán lõi ở Tuần 08, tránh làm phình dữ liệu đồ thị trước buổi demo MVP. |
| **Won't-Have** *(Ngoài phạm vi đồ án)* | Cam kết an toàn 100% không ngập tuyệt đối; tích hợp phần cứng cảm biến IoT/camera giao thông ngoài hiện trường hoặc giải hệ phương trình Saint-Venant | **Không triển khai** | Vi phạm nguyên tắc an toàn (mưa/thoát nước thực tế biến động) và vượt quá giới hạn thời gian/nguồn lực phần cứng môn học. |

---

## 5. TESTING (KẾ HOẠCH KIỂM THỬ & KẾT QUẢ THỰC TẾ)

### 5.1. Chiến lược & Phạm vi Kiểm thử
Toàn bộ hệ thống được kiểm thử tự động bằng `pytest` qua **23 file test (512 ca kiểm thử)** theo 4 tầng:
1. **Tầng 1 – Lõi Thuật toán, Đồ thị & CSDL (126 tests):** `test_database.py` (25), `test_edge_splitter.py` (14), `test_phase5_edge_splitter.py` (24), `test_pathfinder.py` (13), `test_phase5_spatial_router.py` (28), `test_router.py` (12), `test_quoc_routing_status.py` (10).
2. **Tầng 2 – Hợp đồng Dữ liệu, AI NLU & Bảo mật (298 tests):** `test_schemas.py` (7), `test_ai_optimization.py` (17), `test_ai_pipeline.py` (10), `test_llm_provider.py` (6), `test_conversation_context.py` (15), `test_real_chat_intent.py` (13), `test_quoc_fallback_quality.py` (40), `test_quoc_quality_contract.py` (30), `test_report_branch.py` (39), `test_security_prompt_injection.py` (121).
3. **Tầng 3 – Thời tiết Open-Meteo & Trạng thái Khu vực (48 tests):** `test_live_rain.py` (32), `test_area_status.py` (16).
4. **Tầng 4 – Tích hợp Pipeline 7 Bước & Web UI 4 Tab (40 tests):** `test_pipeline_demo.py` (13), `test_quoc_sprint1_integration.py` (7), `test_chat_ui_concise.py` (7), `test_ui_and_feedback.py` (13).

### 5.2. Kết quả Kiểm thử Mới nhất (Sau cập nhật ngày 17/11/2026)
- **Lệnh thực thi:** `pytest tests/ -q`
- **Kết quả:** **`512 passed in 4.38s`** (**100% PASS**, 0 lỗi, 0 test bị skip).
- **Hiệu năng SLA:** Thời gian tìm đường Dual-Dijkstra đạt chuẩn $< 50\text{ms}$ (đã kiểm chứng trong `test_benchmark_runner_100_queries_sla` và `test_tuesday_week2_dual_dijkstra_and_latency_under_50ms`).
