# Phân Tích Simulation & Implementation ("Bridging Logic and Reality") & Cách Áp Dụng Vào Đồ Án

> Tài liệu phân tích chi tiết nội dung bộ slide **"Bridging Logic and Reality: The Role of Simulation and Implementation in Computational Thinking"** (8 trang) dành cho Nhóm 01 (`CSC10014 - Tư Duy Tính Toán`), liên hệ trực tiếp vào từng module của đồ án **Flood-Aware Route Assistant (FloodAware)** để phục vụ viết báo cáo, làm slide và trả lời phản biện.

---

## 1. Bức Tranh Tổng Quan (Slide 1 & 2): Design Phase vs. Action Phase

Slide 2 chia Tư duy Tính toán (*Computational Thinking Landscape*) thành 2 giai đoạn nối tiếp và bổ trợ cho nhau:

- **The Design Phase (Thinking — Giai đoạn Thiết kế logic trên giấy):**
  - Gồm 4 trụ cột: **Decomposition** *(Phân rã)*, **Pattern Recognition** *(Nhận diện mẫu)*, **Abstraction** *(Trừu tượng hóa)*, **Algorithm Design** *(Thiết kế thuật toán)*.
  - Tập trung vào mô hình hóa cấu trúc hệ thống ở mức khái niệm, logic.
- **The Action Phase (Doing — Giai đoạn Hành động trong thực tế):**
  - Gồm 2 hoạt động thực thi cốt lõi: **Implementation** *(Hiện thực hóa thành code/phần cứng)* và **Simulation** *(Mô phỏng kiểm chứng kịch bản)*.
  - Tập trung đưa mô hình ra chạy thật dưới các ràng buộc hạ tầng và kiểm thử thực nghiệm (*empirical validation*).

### Ánh xạ trực tiếp vào đồ án FloodAware

| Giai đoạn | Thành phần trong Slide | Hiện thực trong đồ án FloodAware | File / Thành phần minh chứng |
| :--- | :--- | :--- | :--- |
| **Design (Thinking)** | **Decomposition** | Bẻ nhỏ bài toán *"Tìm đường tránh ngập"* thành **Pipeline 7 bước** (`REQUEST → UNDERSTAND → ROUTE → COMPUTE → REASON → VERIFY → RESPOND/ACT`) và cắt các đoạn đường dài `>100m` thành các đoạn con `50–100m`. | [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py), [`src/deterministic/edge_splitter.py`](../src/deterministic/edge_splitter.py) |
| **Design (Thinking)** | **Pattern Recognition** | Nhận diện quy luật nước mưa tụ tại đoạn trũng *"lòng chảo"*, quy luật bán nhật triều trạm Phú An (đỉnh triều quanh Mùng 1 & Rằm âm lịch), và 5 nhánh ý định người dùng. | [`src/deterministic/router.py`](../src/deterministic/router.py), [`src/database/demo_scenarios.py`](../src/database/demo_scenarios.py) |
| **Design (Thinking)** | **Abstraction** | Lược bỏ các yếu tố nhiễu (màu xe, đèn đỏ, hàng quán); chỉ giữ lại mô hình **"Lát cắt bánh kem 3D"** (độ dài $L_e$, độ trũng trục $Z$, rủi ro ngập $R_e$) và ngưỡng lội nước an toàn của xe (`15cm` xe ga, `25cm` xe số, `45cm` ô tô). | [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py) (`VehicleType.safe_clearance_m`, `RainLevel`) |
| **Design (Thinking)** | **Algorithm Design** | Thiết kế thuật toán tỉa cạnh ngập vượt gầm xe (*Edge Pruning*) + Dijkstra 2 tuyến song song ($P_{\text{short}}, P_{\text{safe}}$) với hàm trọng số phạt ngập:<br>$$W_e = L_e \times \left(1 + \min\left(4, \; \beta \cdot \gamma_{\text{rain}} \cdot R_e\right)\right)$$ | [`src/deterministic/pathfinder.py`](../src/deterministic/pathfinder.py) |
| **Action (Doing)** | **Implementation** | Hiện thực hóa thành ứng dụng Web Streamlit 4 tab, CSDL SQLite 1-N (`8.620` đường, `45.761` cạnh), đồ thị NetworkX/Shapely và bộ điều phối Python. | [`app.py`](../app.py), [`src/database/db_manager.py`](../src/database/db_manager.py) |
| **Action (Doing)** | **Simulation** | Giả lập 3 kịch bản thời tiết cực đoan (khô ráo, mưa lớn, mưa lớn + triều cường Báo động III), chạy benchmark 100 truy vấn và quét tham số $\beta, \alpha$. | [`src/database/demo_scenarios.py`](../src/database/demo_scenarios.py), [`evaluation/benchmark_runner.py`](../evaluation/benchmark_runner.py), [`evaluation/parameter_study.py`](../evaluation/parameter_study.py) |

---

## 2. Implementation: Biến Logic Trừu Tượng Thành Code Chạy Thật (Slide 3)

Slide 3 chỉ ra rằng **Implementation** không chỉ là *"gõ lại công thức thành code"*, mà phải vượt qua 3 bài toán cốt lõi khi hạ cánh xuống máy tính thật:

### 2.1. The Grounding Layer (Tầng chạm đất — Từ ý niệm xuống biến số & cấu trúc dữ liệu)

- **Ý nghĩa dễ hiểu:** Trên giấy ta nói *"con đường có khúc cao khúc trũng, xe có ngưỡng an toàn"*, nhưng máy tính cần kiểu dữ liệu, cấu trúc lưu trữ và hệ tọa độ cụ thể.
- **Đồ án áp dụng ở đâu?**
  - **Contract Schema chặt chẽ (`Pydantic v2`):** Toàn bộ luồng dữ liệu 7 bước được chuẩn hóa thành các đối tượng rõ ràng như `UserRequest`, `ExtractedIntent`, `RoutingDecision`, `ComputationResult`, `VerificationResult`, `FinalSystemResponse` trong [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py).
  - **Hình học mặt đường thật (`Shapely` + `NetworkX`):** Trong [`src/deterministic/edge_splitter.py`](../src/deterministic/edge_splitter.py), các cạnh đường OSM dài hơn `100m` được cắt nhỏ theo hình học đường cong thật (`LineString WKT`) thành các đoạn `50–100m` với nút giả mang ID âm (`-1, -2,...`), giữ lại tập thuộc tính thiết yếu (`length_m`, `risk_score`, `sink_depth_m`, `elevation_m`, `water_depth_m`) và quy đổi mực triều trạm Phú An (Hòn Dấu) về chuẩn Geoid EGM2008.

### 2.2. Confronting Physical Constraints (Đối mặt giới hạn phần cứng, RAM & mạng)

- **Ý nghĩa dễ hiểu:** Thuật toán trên giấy có thể đúng nhưng nếu chạy mất 10 giây, ngốn hết RAM hoặc sập app khi rớt mạng thì không thể dùng thực tế.
- **Đồ án áp dụng ở đâu?**
  - **Tối ưu RAM & Độ trễ `< 50ms`:** CSDL SQLite được tách chuẩn 1-N (`road_master` và `routing_edges`); đồ thị được lọc bỏ thuộc tính dư thừa (`prune_bloated_graph_attributes`) và nạp vào RAM một lần qua `@st.cache_resource` trong [`app.py`](../app.py) (`get_orchestrator`), giúp Dijkstra tìm 2 tuyến đạt mục tiêu độ trễ `< 50ms`.
  - **Ràng buộc mạng & API ngoài:**
    - Với AI hiểu ngôn ngữ tự nhiên: hỗ trợ **Multi-Model Cascading & Fallback** (Groq / Gemini tự chuyển dự phòng, khi offline hoàn toàn sẽ dùng bộ luật Regex tĩnh để ứng dụng không bao giờ crash).
    - Với thời tiết thực tế (`Open-Meteo`): trong [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py), nếu API lỗi hoặc offline, hệ thống tự chuyển về mức mưa mặc định (`RainLevel.MEDIUM`) và ghi nhãn rõ nguồn dữ liệu chứ không làm gián đoạn việc tìm đường.

### 2.3. Ultimate Validation (Kiểm chứng cuối cùng cho sự rõ ràng của logic)

- **Ý nghĩa dễ hiểu:** Khi viết code và chạy test, mọi điểm mơ hồ trong tư duy thiết kế sẽ lập tức lộ ra qua lỗi biên dịch, crash hoặc sai số.
- **Đồ án áp dụng ở đâu?**
  - Toàn bộ lõi toán học tất định (`src/deterministic/`) tách biệt hoàn toàn khỏi AI theo quy chuẩn [`Agent.md`](../Agent.md) và được kiểm chứng bằng bộ kiểm thử tự động **`pytest` (288/288 test cases passed)** trong [`tests/`](../tests/), bao phủ từ thuật toán cắt cạnh, Dijkstra, CSDL triều Phú An đến 121 kịch bản phòng chống *Prompt Injection*.

---

## 3. Simulation: Thử Nghiệm Giả Thuyết Một Cách An Toàn (Slide 4)

Slide 4 nhấn mạnh: Không ai chờ một trận bão ngập thật hay để người chạy xe tay ga lao vào vùng ngập sâu 50cm ngoài đời mới kiểm tra thuật toán. **Simulation** cho phép chạy mô hình hàng trăm lần trong môi trường giả lập an toàn tuyệt đối.

Đồ án triển khai **Simulation** ở 3 cấp độ rõ rệt:

1. **Execution of Abstract Models (Thực thi mô hình trên quy mô nhiều truy vấn):**
   - [`evaluation/benchmark_runner.py`](../evaluation/benchmark_runner.py) chạy tự động **100 truy vấn tìm đường** ghép cặp các nút hành lang Quận 7 – Quận 8 – Nhà Bè (`OSM_CORRIDOR_NODES`), xoay vòng qua 4 mức mưa (`NONE`, `LIGHT`, `MEDIUM`, `HEAVY`) và 3 loại xe (`SCOOTER`, `MOTORBIKE`, `CAR`) để đo độ trễ trung bình, tỷ lệ đạt SLA `< 50ms`, độ lệch đi vòng (*Detour Overhead %*) và tỷ lệ giảm rủi ro (*Risk Reduction %*).
2. **Risk Mitigation, Safe, Rapid Iteration (Giả lập kịch bản cực đoan không gây rủi ro thật):**
   - [`src/database/demo_scenarios.py`](../src/database/demo_scenarios.py) (tích hợp thành các nút bấm thử nhanh trên giao diện [`app.py`](../app.py)) dựng sẵn **3 kịch bản mô phỏng từ nhẹ đến thảm họa**:
     - **Kịch bản 1 — Trời khô ráo (`SCENARIO_1_DRY_WEATHER`):** Mưa `NONE`, triều thấp `0.91m` (09:00 ngày 25/10/2026) $\rightarrow$ Độ sâu ngập = `0cm`, $P_{\text{safe}}$ trùng hoàn toàn $P_{\text{short}}$ (độ lệch `0%`).
     - **Kịch bản 2 — Mưa lớn cục bộ (`SCENARIO_2_HEAVY_RAIN`):** Mưa `HEAVY` ($\gamma_{\text{rain}} = 2.0$), triều `1.21m` $\rightarrow$ Rốn trũng Nguyễn Hữu Thọ ngập vượt ngưỡng xe tay ga (`15cm`), thuật toán tự động tỉa cạnh ngập và điều hướng vòng sang hành lang cao ráo hơn.
     - **Kịch bản 3 — Mưa lớn + Đỉnh triều cường (`SCENARIO_3_HEAVY_RAIN_HIGH_TIDE`):** Mưa `HEAVY` cộng hưởng đỉnh triều trạm Phú An `1.78m` (**Trên Báo động III**, lúc 17:00 ngày 28/10/2026) $\rightarrow$ Các đoạn ven kênh (Trần Xuân Soạn, Huỳnh Tấn Phát) bị ngập sâu trên mô hình và bị loại bỏ nghiêm ngặt khỏi lộ trình xe máy/xe ga.
3. **Feeding the CT Cycle (Dữ liệu mô phỏng quay ngược lại sửa thuật toán):**
   - Khi mô phỏng bài toán tránh ngập, nhóm nhận ra nếu chỉ phạt ngập mà không có giới hạn, tuyến $P_{\text{safe}}$ có thể bắt người dùng đi vòng quá xa (quá `50%` quãng đường gốc). Từ phát hiện này, bước **Verify** trong [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py) và thanh trượt trên [`app.py`](../app.py) bổ sung ngưỡng đi vòng tối đa (mặc định `50%`) và tự động phát cảnh báo `WARN` (`DETOUR_EXCEEDS_50_PERCENT`).

---

## 4. Ánh Xạ Case Study Pipeline (Slide 5): Từ Xe Tự Lái Sang FloodAware

Slide 5 dùng ví dụ **Self-Driving Car** để minh họa trọn vẹn 6 bước từ *Design* sang *Action*. Dưới đây là bảng ánh xạ 1-1 sang **FloodAware** (rất thuận tiện đưa thẳng vào Slide thuyết trình hoặc Báo cáo):

| Phase | Step | Ví dụ Xe tự lái (Slide 5) | Áp dụng trong Đồ án FloodAware |
| :--- | :--- | :--- | :--- |
| **Design** | **Decomposition** | Chia phần mềm thành Vision, Steering, Braking. | Chia hệ thống thành **Pipeline 7 bước**; chia nhỏ cạnh đường dài `>100m` thành các phân đoạn `50–100m`. |
| **Design** | **Pattern Recognition** | Quan sát người đi bộ đi chậm gần vạch qua đường. | Nhận diện mẫu địa hình **lòng chảo tích nước**, chu kỳ **bán nhật triều Phú An** và 5 nhóm ý định câu hỏi. |
| **Design** | **Abstraction** | Mô hình hóa người đi bộ thành hộp 2D, lọc bỏ màu da/quần áo. | Mô hình hóa đường thành `(L_e, Z, R_e)` và phương tiện thành ngưỡng lội nước (`15cm / 25cm / 45cm`). |
| **Design** | **Algorithm Design** | Luật điều kiện: `Nếu khoảng cách < 10m → phanh`. | Luật tỉa cạnh `water_depth > clearance` + Dijkstra 2 tuyến $P_{\text{short}}, P_{\text{safe}}$ + kiểm tra đi vòng `> 50%`. |
| **Action** | **Implementation** | Viết C++ nhúng chạy trên phần cứng thật của xe. | Code Python + Pydantic v2 + SQLite 1-N + NetworkX/Shapely + Streamlit 4 tab ([`app.py`](../app.py)). |
| **Action** | **Simulation** | Chạy hàng tỷ kịch bản qua đường nguy hiểm ảo. | Chạy 3 kịch bản thời tiết cực đoan, benchmark 100 truy vấn và quét tham số trong [`evaluation/`](../evaluation/). |

---

## 5. The Continuous Feedback Loop (Slide 6): Vòng Lặp Phản Hồi 5 Bước Trong Đồ Án

Slide 6 khẳng định Tư duy Tính toán là **một vòng lặp khép kín**, không phải đường thẳng: *Viết nháp logic $\rightarrow$ Chạy mô phỏng $\rightarrow$ Chẩn đoán số liệu $\rightarrow$ Tinh chỉnh lại code*.

Trong FloodAware, vòng lặp 5 bước này thể hiện rõ ở **2 cơ chế thực tế**:

### 5.1. Vòng lặp tinh chỉnh tham số khoa học (`evaluation/parameter_study.py`)

Thay vì chọn cảm tính hệ số phạt ngập $\beta$ và hệ số làm mượt tin báo ngập $\alpha$, nhóm đã thực hiện đúng 5 bước của Slide 6 trong [`evaluation/parameter_study.py`](../evaluation/parameter_study.py):

1. **Formulation (Lập công thức):** Đặt tham số $\beta$ trong hàm trọng số phạt ngập $W_e$ và công thức EWMA cho báo ngập cộng đồng:
   $$h_{\text{new}} = (1 - \alpha) \cdot h_{\text{old}} + \alpha \cdot h_{\text{reported}}$$
2. **Realization (Hiện thực hóa):** Cài đặt hàm `compute_routes(..., beta=..., max_detour_ratio=...)` trong [`src/deterministic/pathfinder.py`](../src/deterministic/pathfinder.py) và hàm `run_alpha_sensitivity()` trong [`evaluation/parameter_study.py`](../evaluation/parameter_study.py).
3. **Execution (Chạy mô phỏng sâu):** Quét **21 mức $\beta$** (`0.0` đến `10.0`, bước `0.5`) trên tập 100 truy vấn thực nghiệm (tắt tự hiệu chỉnh để quan sát tác động thuần của $\beta$), đồng thời chạy thử nghiệm độ nhạy $\alpha \in \{0.125, 0.25, 0.35, 0.5, 1.0\}$.
4. **Diagnoses (Chẩn đoán từ telemetry):** Xuất kết quả ra `beta_sweep.csv` và `alpha_sensitivity.csv` để đối chiếu tỷ lệ giảm rủi ro ngập với tỷ lệ tuyến phải đi vòng quá `50%`.
5. **Optimization (Tối ưu lại hệ thống):** Chốt điểm cân bằng Pareto **$\beta^* = 4.5$** và hệ số EWMA **$\alpha = 0.35$** (với mức nền `5cm` và báo cáo `40cm`, cần đủ $\ge 3$ báo cáo đồng thuận mới đẩy ước lượng vượt ngưỡng `15cm` của xe tay ga — vừa nhạy với ngập thật, vừa chống nhiễu từ 1 báo cáo đơn lẻ sai/giả).

### 5.2. Vòng lặp Báo ngập Cộng đồng thời gian thực (`Crowdsourcing EWMA Loop`)

Ngay trong lúc vận hành trên [`app.py`](../app.py) và [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py) (`record_community_feedback`):
- Người dùng gửi báo cáo ngập $\rightarrow$ Lưu vào bảng `user_feedback` (SQLite) $\rightarrow$ Chỉ khi đạt **đồng thuận ($\ge 3$ báo cáo trùng khớp trong 60 phút)**, hệ thống mới cập nhật độ sâu nước theo EWMA (`alpha_ewma=0.35`) vào đồ thị trong RAM $\rightarrow$ Các lượt tìm đường tiếp theo tự động né đoạn ngập mới.

---

## 6. Ý Nghĩa Của Chu Trình Chuyển Tiếp (Slide 7 & 8)

Slide 7 tóm gọn giá trị cốt lõi:
> *"Cấu trúc logic trừu tượng giúp người thiết kế không bị nhấn chìm bởi ma sát đời thực; còn Implementation và Simulation bảo vệ người thiết kế khỏi việc triển khai những đường logic chỉ chạy đẹp trong môi trường học thuật chân không."*

Liên hệ với 3 điểm kết của Slide 7 trong đồ án FloodAware:

1. **Resource Efficiencies (Hiệu quả nguồn lực & An toàn tài sản):** Phát hiện trước các đoạn đường nguy cơ chết máy thông qua mô phỏng kết hợp địa hình DEM + triều Phú An + mưa trước khi người dân di chuyển thực tế.
2. **Physical Constraints Optimization (Tối ưu dưới giới hạn thực tế):** Dù chạy trên đồ thị thật hơn `45.000` cạnh, giải thuật vẫn giữ được độ trễ thấp (`< 50ms`) và cơ chế fallback offline bền vững.
3. **Scalable Automation (Tự động hóa đáng tin cậy):** Nhờ ranh giới AI trong [`Agent.md`](../Agent.md) (LLM chỉ làm NLP hiểu câu hỏi & diễn đạt, tuyệt đối không tự tính đường), hệ thống tự động hóa việc gợi ý lộ trình một cách tất định, kiểm chứng được (`288/288` tests) và giải thích minh bạch cho người dùng.

---

## 7. Gợi Ý Câu Trả Lời Nhanh Khi Phản Biện

Nếu giảng viên hỏi: *"Đồ án của nhóm thể hiện vai trò của Implementation và Simulation như thế nào?"* — có thể trả lời ngắn gọn theo 3 ý:
1. **Implementation:** Nhóm hiện thực hóa mô hình trừu tượng *"Lát cắt bánh kem 3D"* thành code chạy thật gồm Schema Pydantic v2, CSDL SQLite 1-N, cắt cạnh Shapely `50–100m`, bộ điều phối 7 bước không để AI ảo giác tính toán, đạt độ trễ `< 50ms` và vượt qua `288` test `pytest`.
2. **Simulation:** Thay vì thử nghiệm mạo hiểm ngoài đường ngập, nhóm xây dựng 3 kịch bản thời tiết cực đoan (`demo_scenarios.py`), bộ benchmark 100 truy vấn (`benchmark_runner.py`) và thí nghiệm quét tham số (`parameter_study.py`).
3. **Feedback Loop:** Nhờ dữ liệu mô phỏng, nhóm kiểm chứng và chốt tham số phạt ngập $\beta^* = 4.5$, hệ số đồng thuận cộng đồng EWMA $\alpha = 0.35$, đồng thời bổ sung ngưỡng cảnh báo đi vòng `> 50%` để đảm bảo lộ trình vừa an toàn vừa khả thi ngoài đời thực.
