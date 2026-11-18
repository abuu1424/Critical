# Phân Tích Trừu Tượng Hóa (Abstraction) Từ Slide 05 & Cách Áp Dụng Vào Đồ Án

> Tài liệu tóm tắt từ [`docs/Slide05-Mastering_Abstraction.pdf`](Slide05-Mastering_Abstraction.pdf) dành cho các thành viên Nhóm 01 (CSC10014 - Tư Duy Tính Toán), giúp thống nhất cách **suy luận ra Abstraction**, **nhận diện những gì đồ án đã làm**, và **cách trình bày / mở rộng thêm** trong code, báo cáo và phản biện.

---

## 1. Bản Chất Của Abstraction (Slide 2)

- **Bản chất:** Lọc bỏ các chi tiết không cần thiết và nhiễu nền (*background noise*) để tập trung đúng vào những gì quan trọng nhất.
- **Chiến lược:** Nếu **Decomposition** (Phân rã) chia bài toán lớn thành các mảnh nhỏ, thì **Abstraction** biến các mảnh đó thành những mô hình gọn nhẹ, dễ quản lý để giải quyết mà không bị quá tải.
- **Lợi ích cốt lõi:** Tạo ra **khả năng mở rộng (Scalability)** và **tái sử dụng code (Reusability)** bằng cách xây dựng mô hình tổng quát thay cho các trường hợp rời rạc.

---

## 2. 5 Dạng Abstraction & Liên Kết Trụ Cột Trong Slide 05

| Dạng Abstraction | Slide | Ý nghĩa cốt lõi | Ví dụ trong Slide |
| :--- | :---: | :--- | :--- |
| **Generalization** *(Tổng quát hóa)* | 3 | Thay các con số/trường hợp cụ thể bằng **tham số/biến** để dùng chung 1 lời giải. | `calculateArea(w, h)` thay vì viết hàm riêng cho từng kích thước hình vuông. |
| **Functional Abstraction** *(Trừu tượng hóa hàm)* | 3 | Giấu các bước xử lý chi tiết sau một tên gọi đơn giản. Chỉ cần biết **WHAT** (làm gì), không cần biết **HOW** (làm thế nào). | Bấm nút `Sort` trong Excel hoặc gọi `print()` trong Python. |
| **Data Abstraction** *(Trừu tượng hóa dữ liệu)* | 4 | Tách biệt thao tác logic trên dữ liệu khỏi cách lưu trữ vật lý trong bộ nhớ. | Dùng `List`/`Queue` qua `push()`, `pop()` mà không cần lo cấp phát RAM tuần tự. |
| **Layered Abstraction** *(Trừu tượng hóa phân tầng)* | 4–5 | Xếp hệ thống thành các tầng độc lập (*Classical Computing Stack*: Hardware → Assembly → High-Level Software → UI). Tầng trên không bị ảnh hưởng bởi chi tiết phức tạp của tầng dưới. | Code Python/JS ở Layer 3 không cần quan tâm thanh ghi `MOV`, `ADD` ở Layer 2 hay transistor ở Layer 1. |
| **Entity (OO) Abstraction** *(Trừu tượng hóa thực thể)* | 6 | Cùng một thực thể ngoài đời, tùy **ngữ cảnh bài toán** mà chỉ giữ lại các thuộc tính liên quan. | Chiếc `Car` trong *Racing Game* giữ `topSpeed`, `handling`; trong *Tax System* lại giữ `purchasePrice`, `emissionsRating`. |

### Liên kết 3 trụ cột CT & Encapsulation (Slide 7–8)

- **Mạch tư duy 3 bước (Slide 7):**
  1. **Decomposition:** Cắt bài toán lớn thành các thành phần độc lập.
  2. **Pattern Recognition:** Tìm ra các mẫu/quy luật lặp lại giữa các thành phần đó.
  3. **Abstraction:** Vẽ "bản đồ khái niệm" lọc bỏ nhiễu để từ đó xây dựng **Algorithm Design** (thuật toán tự động).
- **Encapsulation (Slide 8):** Giữa các tầng giao tiếp với nhau bằng cách đóng gói thành **Header** (thông tin điều khiển) và **Payload** (dữ liệu thực tế).

---

## 3. Quy Trình 5 Bước Để Suy Luận Ra Abstraction

Khi đứng trước một bài toán phức tạp (hoặc khi cần giải thích trong báo cáo/phản biện), nhóm có thể đi theo 5 bước sau:

1. **Bước 1 — Phân rã bài toán (`Decomposition`):**
   Chia bài toán lớn thành các giai đoạn hoặc module có chức năng riêng biệt.
2. **Bước 2 — Khoanh vùng ngữ cảnh (`Entity Abstraction`):**
   Đặt câu hỏi: *"Với mục tiêu của hệ thống này, thực thể ngoài đời thực sự cần giữ lại thuộc tính nào và có thể bỏ qua thuộc tính nào?"*
3. **Bước 3 — Tìm mẫu lặp & tham số hóa (`Pattern Recognition` + `Generalization`):**
   Quan sát xem có những quy tắc/công thức nào lặp lại nhiều lần chỉ khác nhau ở dữ liệu đầu vào hay không → gom thành một hàm/công thức tổng quát có tham số.
4. **Bước 4 — Tách `WHAT` khỏi `HOW` & tách `Data` khỏi `Storage` (`Functional` & `Data Abstraction`):**
   Định nghĩa rõ đầu vào–đầu ra (contract/interface) cho từng khối; giấu thuật toán chi tiết và cấu trúc lưu trữ bên dưới.
5. **Bước 5 — Phân tầng kiến trúc & đóng gói giao tiếp (`Layered Abstraction` & `Encapsulation`):**
   Sắp xếp các khối thành các tầng rõ ràng; mọi trao đổi giữa các tầng đi qua một cấu trúc dữ liệu chuẩn (Header/Payload hoặc Schema), giúp thay đổi tầng dưới không làm hỏng tầng trên.

---

## 4. Đồ Án Flood-Aware Route Assistant Đã Áp Dụng Như Thế Nào?

### 4.1. Ánh xạ trực tiếp 5 dạng Abstraction vào codebase

| Dạng Abstraction | Đồ án mình đang áp dụng ở đâu? | File / Thành phần minh chứng |
| :--- | :--- | :--- |
| **Entity Abstraction** *(Slide 6)* | - **Con đường:** Ngoài đời có vỉa hè, cây xanh, đèn đỏ, hàng quán..., nhưng trong ngữ cảnh *tìm đường tránh ngập*, đồ án chỉ giữ lại: chiều dài $L_e$, độ trũng $\Delta h$, rủi ro ngập $R_e$.<br>- **Phương tiện:** Thay vì mô hình hóa động cơ hay khung gầm, `VehicleType` chỉ trừu tượng hóa thành **ngưỡng lội nước an toàn** (`0.15m` xe ga, `0.25m` xe số, `0.45m` ô tô). | [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py) (`VehicleType.safe_clearance_m`) |
| **Generalization** *(Slide 3)* | - Thay vì viết luật cứng cho từng cặp *(tuyến đường × mức mưa × loại xe)*, đồ án tham số hóa bằng hàm phạt tổng quát:<br>$$W_e = L_e \times \left(1 + \min\left(4, \; \beta \cdot \gamma_{rain} \cdot R_e\right)\right)$$<br>- Chuẩn hóa mức mưa qua `RainLevel` (`none`, `light`, `medium`, `heavy`). | [`README.md`](../README.md), [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py) (`RainLevel`) |
| **Functional Abstraction** *(Slide 3)* | Bộ điều phối `FloodPipelineOrchestrator` chỉ gọi `IntentExtractor`, `DeterministicRouter`, `FloodAwarePathfinder`, `ResponseGenerator` (chỉ cần biết **WHAT**), hoàn toàn không cần biết bên trong dùng Gemini API hay fallback regex, dùng Dijkstra hay Edge Splitting (**HOW**). | [`src/orchestrator/pipeline_orchestrator.py`](../src/orchestrator/pipeline_orchestrator.py) (`FloodPipelineOrchestrator`) |
| **Layered Abstraction** *(Slide 4–5)* | Tách cứng hệ thống thành các tầng độc lập:<br>**UI** (`src/ui/`) → **Orchestrator** (`src/orchestrator/`) → **AI/NLP** (`src/ai/`) & **Deterministic Core** (`src/deterministic/`) → **Database/API** (`src/database/`).<br>Tuân thủ ranh giới trong `Agent.md`: tầng AI tuyệt đối không can thiệp vào logic tính toán/tìm đường ở tầng Deterministic. | [`Agent.md`](../Agent.md) |
| **Data Abstraction & Encapsulation** *(Slide 4, 8)* | - **Data Abstraction:** Tách lưu trữ SQLite 1-N (`road_master` và `routing_edges`) khỏi cấu trúc đồ thị trong RAM để Dijkstra chạy nhanh mà không phụ thuộc chi tiết truy vấn đĩa.<br>- **Encapsulation:** Toàn bộ 7 bước pipeline giao tiếp qua các Pydantic v2 schema (`UserRequest`, `ExtractedIntent`, `RoutingDecision`, `ComputationResult`, `VerificationResult`, `FinalSystemResponse`), đóng vai trò như **Header & Payload** chuẩn hóa. | [`src/schemas/pipeline_schemas.py`](../src/schemas/pipeline_schemas.py), [`src/database/db_manager.py`](../src/database/db_manager.py) |

### 4.2. Chuỗi suy luận 3 bước (Slide 7) trong đồ án

Nhóm có thể tóm tắt mạch suy luận của toàn đồ án theo đúng Slide 7 như sau:

- **Decomposition:** Chia bài toán tìm đường tránh ngập thành Pipeline 7 bước (`REQUEST → UNDERSTAND → ROUTE → COMPUTE → REASON → VERIFY → RESPOND`) và cắt các đoạn đường OSM dài $>100\text{m}$ thành các đoạn con $50\text{–}100\text{m}$ (Edge Splitting).
- **Pattern Recognition:** Nhận diện chu kỳ triều cường trạm Phú An (mùng 1 & rằm âm lịch), 5 nhánh ý định người dùng (`COMPUTE`, `CLARIFY`, `WARN`, `REFUSE`, `REPORT`), và các dạng mặt cắt địa hình trũng/lòng chảo.
- **Abstraction:** Lọc bỏ các yếu tố giao thông không liên quan đến ngập để tạo mô hình **"Lát cắt bánh kem 3D"** (chỉ giữ trục cao độ $Z$, mực triều, lượng mưa và ngưỡng lội nước của xe), từ đó thiết kế thuật toán tỉa cạnh + Dijkstra 2 tuyến ($P_{short}, P_{safe}$).

---

## 5. Gợi Ý Áp Dụng / Nâng Cấp Thêm Cho Nhóm

1. **Tổng quát hóa khu vực địa lý (`Generalization` — tăng *Scalability* ở Slide 2):**
   - Hiện tại hệ thống đang khoanh vùng Quận 7, Quận 8, Nhà Bè (gắn với `road_graph_q7.graphml` và trạm triều Phú An).
   - Nếu gom các thông số vùng thành một cấu hình chung (ví dụ `RegionConfig`: bounding box, đường dẫn file `.graphml`, trạm đo triều, danh sách điểm ngập lịch sử), đồ án có thể mở rộng sang Bình Thạnh, Thủ Đức... mà không cần sửa code lõi trong `router.py` hay `pathfinder.py`.
2. **Đóng gói lớp dữ liệu ngoài (`Layered Abstraction`):**
   - Đảm bảo các dịch vụ ngoài (Open-Meteo, lịch triều, OSM, Gemini API) đều đi qua một interface/adapter thống nhất kèm cơ chế fallback, để tầng `Orchestrator` và `Deterministic` không bị ảnh hưởng nếu đổi nhà cung cấp API.
3. **Ứng dụng khi viết báo cáo & trả lời phản biện:**
   - Khi giảng viên hỏi *"Tại sao nhóm lại thiết kế cấu trúc như vậy?"*, hãy trả lời theo đúng cấu trúc Slide 5:
     - **Lọc nhiễu gì?** (*Entity Abstraction* — bỏ yếu tố kẹt xe/đèn đỏ, giữ trục Z + triều + ngưỡng xe).
     - **Tổng quát hóa gì?** (*Generalization* — công thức $W_e$, 5 nhánh Router).
     - **Phân tầng ra sao?** (*Layered Abstraction* — tách AI và Deterministic qua Pydantic schemas để kiểm thử 100% logic lõi bằng `pytest`).
