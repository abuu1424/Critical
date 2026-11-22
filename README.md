# 🌊 Flood-Aware Route Assistant (Hệ Thống Hỗ Trợ Tìm Đường Tránh Ngập)

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Pytest](https://img.shields.io/badge/Pytest-288%2F288%20Passed%20(100%25)-success.svg)](tests/)
[![Pydantic](https://img.shields.io/badge/Schema-Pydantic%20v2-green.svg)](src/schemas/pipeline_schemas.py)
[![Course](<https://img.shields.io/badge/Course-CSC10014%20Tư%20Duy%20Tính%20Toán-orange.svg>)](https://www.fit.hcmus.edu.vn/)
[![University](<https://img.shields.io/badge/HCMUS-FIT%20ĐHQG--HCM-blueviolet.svg>)](https://www.hcmus.edu.vn/)

> **Môn học:** CSC10014 - Tư Duy Tính Toán (Computational Thinking)
> **Khoa Công nghệ Thông tin - Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT - HCMUS)**
> **Giảng viên hướng dẫn:** Thầy Nguyễn Tuấn Nam – Thầy Hồ Tuấn Thanh – Thầy Mai Anh Tuấn
> **Nhóm thực hiện:** Nhóm 01 (Lớp 25_2)

---

## 📑 MỤC LỤC

1. [Thành Viên Nhóm &amp; Phân Công Vai Trò](#-thành-viên-nhóm--phân-công-vai-trò)
2. [Ý Tưởng Cốt Lõi: Lát Cắt Bánh Kem 3D](#-ý-tưởng-cốt-lõi-lát-cắt-bánh-kem-3d)
3. [4 Trụ Cột Tư Duy Tính Toán (Computational Thinking)](#-4-trụ-cột-tư-duy-tính-toán-computational-thinking)
4. [6 Hình Thức Lập Luận (Reasoning) Ứng Dụng Trong Đồ Án](#-6-hình-thức-lập-luận-reasoning-ứng-dụng-trong-đồ-án)
5. [Kiến Trúc Pipeline 7 Bước &amp; Ranh Giới AI](#-kiến-trúc-pipeline-7-bước--ranh-giới-ai)
6. [Bộ Điều Phối Tất Định 5 Nhánh (Router)](#-bộ-điều-phối-tất-định-5-nhánh-router)
7. [6 Cải Tiến Kỹ Thuật Quan Trọng](#-6-cải-tiến-kỹ-thuật-quan-trọng)
8. [Cấu Trúc Thư Mục Dự Án](#-cấu-trúc-thư-mục-dự-án)
9. [Hướng Dẫn Cài Đặt &amp; Chạy Thử](#-hướng-dẫn-cài-đặt--chạy-thử)
10. [Kiểm Thử Tự Động (QA &amp; Testing)](#-kiểm-thử-tự-động-qa--testing)
11. [Kế Hoạch Tiến Độ 6 Tuần](#-kế-hoạch-tiến-độ-6-tuần)

---

## 👥 THÀNH VIÊN NHÓM & PHÂN CÔNG VAI TRÒ

| STT | Họ và Tên                   | Vai trò chính                          | Nhiệm vụ đảm nhiệm cụ thể                                                                                                         |
| :-: | :----------------------------- | :--------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------- |
|  1  | **Phan Gia Huy**         | **Team Leader & Backend/Pipeline** | Điều phối toàn diện; quản trị kiến trúc Pipeline 7 bước; cài đặt Router 5 nhánh; tích hợp hệ thống tổng thể.        |
|  2  | **Nguyễn Văn Hải**    | **Data Engineer & Thư ký**       | Tải và tiền xử lý dữ liệu OpenStreetMap (OSMnx); thiết kế CSDL SQLite 1-N; xử lý lịch triều Phú An & hằng số $C$.      |
|  3  | **Phạm Thành Lâm**    | **Frontend & Trực quan hóa**     | Giao diện Streamlit Web (`app.py`); bản đồ 2D Folium; biểu đồ mặt cắt Plotly; phụ trách Báo cáo Mục 1–3.                |
|  4  | **Nguyễn Hoàng Nhật** | **Core Engine & Thuật toán**     | Cắt nhỏ cạnh (Edge Splitting bằng Shapely); tỉa cạnh theo loại xe; Dijkstra tìm đồng thời 2 tuyến ($P_{short}, P_{safe}$). |
|  5  | **Phan Đình Quốc**    | **AI, Schema & QA/Testing**        | Pydantic v2 Contract Schemas; Gemini NLP & Fallback regex tĩnh; bộ kiểm thử tự động `pytest`; chuẩn bị phản biện.           |

---

## 💡 Ý TƯỞNG CỐT LÕI: "LÁT CẮT BÁNH KEM 3D"

Các ứng dụng bản đồ phổ biến hiện nay (như Google Maps) tìm đường dựa trên mặt phẳng 2D (khoảng cách ngắn nhất hoặc thời gian nhanh nhất) và hoàn toàn "mù" trước độ trũng địa hình (trục Z). Một cơn mưa lớn hay đợt triều cường có thể biến con đường ngắn nhất thành **"bẫy ngập"**, khiến người đi xe máy bị chết máy giữa đường.

**Flood-Aware Route Assistant** tiếp cận con đường như một **"lát cắt bánh kem 3D"**, kết hợp đồng thời:

1. **Độ trũng địa hình vi mô (Trục Z):** Đo độ chênh cao $\Delta h = h_{giao\_lộ} - h_{đoạn\_con}$ từ mô hình độ cao số (DEM vệ tinh FABDEM) để phát hiện lòng chảo tích nước.
2. **Quy luật thủy triều động:** Dự báo triều trạm Phú An theo thời gian thực (chu kỳ bán nhật triều không đều) quy đổi về chuẩn Geoid.
3. **Đặc tính an toàn phương tiện:** Phân ngưỡng giới hạn lội nước an toàn (xe ga: $15\text{cm}$, xe số: $25\text{cm}$, ô tô: $45\text{cm}$).

---

## 🏛️ 4 TRỤ CỘT TƯ DUY TÍNH TOÁN (COMPUTATIONAL THINKING)

1. **Phân rã bài toán (Decomposition):**
   - Phân rã bài toán lớn "Gợi ý đường tránh ngập" thành **Pipeline 7 bước độc lập**: `REQUEST` → `UNDERSTAND` → `ROUTE` → `COMPUTE` → `REASON` → `VERIFY` → `RESPOND/ACT`.
   - **Kỹ thuật chia nhỏ cạnh (Edge Splitting):** Cắt các cạnh OSM dài $>100\text{m}$ thành các đoạn con $50\text{m} - 100\text{m}$ bằng Shapely với nút giả âm (`-1, -2,...`), cô lập chính xác vị trí "rốn ngập" mà không phạt oan toàn bộ tuyến đường.
2. **Trừu tượng hóa (Abstraction):**
   - **Lược đồ CSDL 1-N (Database Normalization):** Tách thành `road_master` (tên đường, loại đường) và `routing_edges` (đoạn cắt, cao độ, độ dài). Nạp đồ thị siêu nhẹ vào RAM giúp Dijkstra chạy dưới **50ms**.
   - **Ranh giới AI bất di bất dịch ([`Agent.md`](Agent.md)):** Tuyệt đối không dùng LLM để tính toán tìm đường hay phán đoán độ ngập. Mọi giải thuật lõi trong `src/deterministic/` là các hàm toán học tất định, kiểm thử được 100% bằng `pytest`.
3. **Nhận diện mẫu (Pattern Recognition):**
   - Nhận diện chu kỳ triều cường trạm Phú An (đỉnh triều dâng mạnh quanh mùng 1 và rằm âm lịch; đạt đỉnh năm vào tháng 9-10 âm lịch).
   - Phân loại 5 mẫu yêu cầu người dùng và 6 dạng mặt cắt dọc địa hình (lòng chảo, dốc đồng đều, yên ngựa,...).
4. **Thiết kế thuật toán (Algorithm Design):**
   - **Tỉa cạnh (Edge Pruning):** Loại bỏ trước các đoạn đường ngập vượt ngưỡng an toàn của xe.
   - **Dijkstra 2 tuyến song song:** Tìm đồng thời Tuyến ngắn nhất ($P_{short}$) và Tuyến an toàn tránh ngập ($P_{safe}$) với hàm trọng số phạt ngập:
     $$
     W_e = L_e \times \left(1 + \min\left(4, \; \beta \cdot \gamma_{rain} \cdot R_e\right)\right)
     $$
   - **Cơ chế nới lỏng an toàn (Relaxation):** Tự động nới lỏng và chuyển cảnh báo `WARN` nếu tuyến an toàn bị đi vòng quá $30\% - 50\%$.

---

## 🧠 6 HÌNH THỨC LẬP LUẬN (REASONING) ỨNG DỤNG TRONG ĐỒ ÁN

Đồ án vận dụng toàn diện **cả 6 hình thức lập luận** của môn học Tư Duy Tính Toán theo cách giải thích trực quan, gắn liền với trải nghiệm thực tế của người đi đường Sài Gòn:

```text
┌────────────────────────────────────────────────────────────────────────┐
│               6 REASONING TYPES IN COMPUTATIONAL THINKING              │
├───────────────────┬────────────────────────────────────────────────────┤
│ 1. Deductive      │ Luật tất định Router, tỉa cạnh Edge Pruning        │
│ 2. Inductive      │ Quy nạp chu kỳ triều Phú An, gom báo cáo ngập      │
│ 3. Abductive      │ NLP bóc tách ý định từ câu nói, Geocoding POI      │
│ 4. Probabilistic  │ Hàm phạt rủi ro ngập W_e, đo lường giảm rủi ro     │
│ 5. Deontic        │ Rào chắn an toàn AI, chuẩn an toàn phương tiện     │
│ 6. Spatial-Temp   │ Lát cắt 3D (Z), cắt cạnh Shapely, triều theo giờ   │
└───────────────────┴────────────────────────────────────────────────────┘
```

### 1. Deductive Reasoning

- **Bản chất đời thường:** Cứ có quy tắc đã đặt ra từ trước, điều kiện xảy ra thế nào thì kết quả chắc chắn sẽ như thế, không có ngoại lệ (như thấy đèn đỏ thì chắc chắn phải dừng).
- **Đồ án áp dụng ở đâu?**
  - **Luật an toàn loại xe:** Xe tay ga ngập nước quá $15\text{cm}$ là chết máy. Nếu hệ thống thấy đoạn đường phía trước ngập $30\text{cm} > 15\text{cm} \implies$ **Chắc chắn cấm xe ga đi vào** (gạch tên con đường đó ra khỏi đồ thị tìm đường ngay lập tức).
  - **Luật Router 5 nhánh ([`src/deterministic/router.py`](src/deterministic/router.py)):** Người dùng ở Hà Nội hỏi đường đi $\implies$ Hệ thống **từ chối thẳng (`REFUSE`)** vì luật đặt ra là chỉ hỗ trợ phạm vi Quận 7, Quận 8, Nhà Bè.

### 2. Inductive Reasoning

- **Bản chất đời thường:** Nhìn thấy một sự việc lặp đi lặp lại nhiều lần trong quá khứ, ta rút ra một bài học / quy luật chung cho tương lai.
- **Đồ án áp dụng ở đâu?**
  - **Học quy luật con nước trạm Phú An:** Nhìn vào chuỗi số liệu đo đạc nhiều năm, nhóm nhận ra quy luật: Cứ đến **ngày rằm (15 âm lịch) và mùng 1 âm lịch** là triều cường dâng cao nhất; mỗi ngày có đúng **2 lần nước lên và 2 lần nước rút** $\implies$ Lập bảng lịch triều `tide_schedule` để tra cứu tự động.
  - **Gán điểm rủi ro cho các con đường quen thuộc:** Từ các tin tức ngập lụt lịch sử của Sở Xây dựng, hệ thống quy nạp gán sẵn: đường Nguyễn Hữu Thọ, Trần Xuân Soạn có nguy cơ ngập rất cao ($R_e = 0.85$).
  - **Báo cáo cộng đồng (`REPORT`):** Nếu có nhiều người đi đường cùng báo: *"Đoạn Huỳnh Tấn Phát đang ngập lút bánh"*, hệ thống quy nạp ngay: đoạn này hiện tại đang là điểm ngập mới.

### 3. Abductive Reasoning

- **Bản chất đời thường:** Nhìn thấy một triệu chứng/hiện tượng trước mắt, ta phán đoán ngược lại xem nguyên nhân nào có khả năng cao nhất gây ra điều đó (như sáng dắt xe thấy sân ướt sũng $\implies$ đoán đêm qua trời vừa mưa).
- **Đồ án áp dụng ở đâu?**
  - **AI bóc tách câu nói (Gemini NLP):** Người dùng gõ: *"Mưa to quá từ Lotte Q7 về Tôn Đức Thắng đi sao?"* $\implies$ Dù câu nói ngắn cụt, AI vẫn "đoán" chính xác: Người này muốn đi từ Lotte Mart đến ĐH Tôn Đức Thắng, trời đang mưa to và mục tiêu cốt lõi là **cần tìm đường không bị ngập chết máy**.
  - **Khắc phục "điểm mù" của Google Maps:** Khi thấy dòng xe trên đường Lê Văn Lương đi chậm rì như rùa bò lúc 17h chiều mưa, Google Maps chỉ nghĩ đơn giản là "kẹt xe". Nhưng đồ án mình phán đoán sắc bén hơn: **Đoạn này trũng thấp + đang mưa lớn $\implies$ Khả năng cao xe đi chậm là do đường ngập sâu, người ta đang phải dắt bộ!**

### 4. Probabilistic Reasoning

- **Bản chất đời thường:** Vì thời tiết biến động liên tục, không ai dám vỗ ngực cam kết 100% con đường sẽ khô ráo, nên ta phải tính toán dựa trên mức độ rủi ro phần trăm (như dự báo thời tiết 80% mưa thì mang áo mưa).
- **Đồ án áp dụng ở đâu?**
  - **Tính điểm rủi ro thay vì khẳng định tuyệt đối:** Hệ thống dùng thang điểm rủi ro từ **$0.0$ đến $1.0$** kết hợp với độ to của cơn mưa qua công thức phạt ngập: $W_e = L_e \times (1 + \min(4, \beta \cdot \gamma_{rain} \cdot R_e))$.
  - **Đặt bài toán đánh đổi cho người dùng:** Hệ thống đưa ra con số rõ ràng: *"Nếu bạn đi đường ngắn nhất qua Nguyễn Hữu Thọ, khả năng dính ngập là **85%**. Nếu bạn chịu khó đi vòng thêm **400m** qua đường khác, rủi ro chỉ còn **15%** (giảm 70% nguy cơ hư xe)"*.
  - **Từ chối cam kết 100% (Non-goal 4):** Khi người dùng bắt cam kết: *"Chỉ đường nào 100% không ngập"*, hệ thống từ chối ngay vì thời tiết và cống rãnh luôn có xác suất bất định.

### 5. Deontic Reasoning

- **Bản chất đời thường:** Lập luận dựa trên các quy định an toàn, nghĩa vụ, quyền hạn (Cái gì được làm, cái gì tuyệt đối bị cấm để bảo vệ an toàn).
- **Đồ án áp dụng ở đâu?**
  - **Rào chắn an toàn cho AI ([`Agent.md`](Agent.md)):**
    - **CẤM:** AI (Gemini) không được phép tự tính toán tìm đường hay phán đoán độ sâu (vì AI rất dễ bị "ảo giác" chém gió gây nguy hiểm).
    - **BẮT BUỘC:** Mọi phép tính đường phải giao cho thuật toán toán học tất định (Dijkstra) làm.
  - **Nghĩa vụ không bắt người dùng đi đường vòng quá xa:** Đường an toàn tránh ngập dù tốt đến mấy cũng **KHÔNG ĐƯỢC PHÉP** bắt người dùng đi xa gấp đôi, gấp ba quãng đường ban đầu. Nếu đường tránh ngập dài hơn **$50\%$**, hệ thống **BẮT BUỘC** phải phát cảnh báo `WARN`: *"Đường an toàn này bị vòng quá xa (+60%), bạn có chấp nhận đi không?"*.

### 6. Spatial & Temporal Reasoning

- **Bản chất đời thường:** Xem xét con đường nằm ở đâu, địa hình lồi hay lõm (Không gian) và người đó xuất phát vào thời điểm nào (Thời gian).
- **Đồ án áp dụng ở đâu?**
  - **Lập luận Không gian (Spatial - 3D):**
    - Nhìn con đường theo **độ cao trục Z**: Phát hiện các đoạn **"lòng chảo"** (hai đầu đường thì cao, ở giữa lại võng sâu xuống $0.5\text{m}$). Nước mưa chảy từ chỗ cao dồn vào chỗ trũng, tạo thành "rốn ngập".
    - **Cắt nhỏ con đường thành từng đoạn 50–100m:** Một con đường dài 2km không phải chỗ nào cũng ngập. Cắt nhỏ ra giúp hệ thống biết chính xác khúc nào ngập để né, khúc nào cao ráo thì vẫn cho đi qua.
  - **Lập luận Thời gian (Temporal):**
    - Cùng là đường Trần Xuân Soạn ven Kênh Tẻ: Đi lúc **13h00 trưa** thì đường khô queo, đi thoải mái; nhưng đi lúc **17h30 chiều** đúng đỉnh triều dâng thì nước tràn bờ ngập lút bánh xe.
    - Hệ thống phải **nhìn vào đồng hồ** lúc xuất phát để tra cứu lịch triều trạm Phú An rồi mới quyết định lộ trình.

### 💡 Bảng Tổng Hợp 6 Lập Luận Để Nhớ Khi Thuyết Trình

| Loại Lập Luận                | Giải thích ngắn gọn dễ nhớ                      | Hành động cụ thể trong đồ án                                                                                           |
| :------------------------------ | :---------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------- |
| **1. Deductive**          | Theo luật thép: Cứ đúng điều kiện là xử lý | Nước sâu hơn gầm xe $\rightarrow$ Cấm xe đi qua; Ngoài Quận 7 $\rightarrow$ Từ chối (`REFUSE`).               |
| **2. Inductive**          | Rút kinh nghiệm từ quá khứ                       | Dữ liệu triều nhiều năm $\rightarrow$ Tìm ra quy luật triều rằm/mùng 1; Gom báo cáo ngập (`REPORT`).          |
| **3. Abductive**          | Nhìn triệu chứng đoán nguyên nhân              | Nghe câu nói văn nói $\rightarrow$ Đoán ý định; Thấy xe đi chậm $\rightarrow$ Đoán do ngập nước dắt bộ. |
| **4. Probabilistic**      | Tính toán theo tỷ lệ may/rủi                     | Gán điểm rủi ro $0\% - 100\%$, đo mức giảm rủi ro, từ chối cam kết $100\%$ không ngập.                        |
| **5. Deontic**            | Chuẩn an toàn: Cấm và Buộc                       | Cấm AI tự vẽ đường; Bắt buộc cảnh báo `WARN` nếu đường an toàn vòng xa quá $50\%$.                        |
| **6. Spatial & Temporal** | Địa hình cao/thấp (3D) & Giờ giấc               | Đo lòng chảo trũng Z, cắt đường $50\text{m}$, tra lịch triều theo giờ xuất phát $t_{depart}$.                 |

---

## 🏗️ KIẾN TRÚC PIPELINE 7 BƯỚC & RANH GIỚI AI

```mermaid
flowchart TD
    A["[1. REQUEST]<br>Người dùng nhập câu hỏi tiếng Việt"] --> B["[2. UNDERSTAND]<br>Gemini 3.8 Flash bóc tách Intent JSON"]
    B --> C{"[3. ROUTE]<br>Deterministic Router 5 nhánh"}
  
    C -- "REFUSE" --> R1["Từ chối & Giải thích lý do"]
    C -- "REPORT" --> R2["Tiếp nhận phản hồi ngập từ cộng đồng"]
    C -- "CLARIFY" --> R3["Hỏi lại thông tin còn thiếu"]
    C -- "WARN / COMPUTE" --> D["[4. COMPUTE]<br>Lõi Toán học Tất định: Cắt cạnh Shapely + Dijkstra 2 tuyến"]
  
    D --> E["[5. REASON]<br>So sánh Đánh đổi: Quãng đường tăng vs Rủi ro ngập giảm"]
    E --> F{"[6. VERIFY]<br>Kiểm tra an toàn: Tuyến vòng > 50%?"}
  
    F -- "Vòng > 50%" --> G1["Chuyển sang cảnh báo WARN"]
    F -- "Hợp lệ" --> G2["Xác thực tuyến P_safe thành công"]
  
    G1 --> H["[7. RESPOND/ACT]<br>Bản đồ Folium 2D + Mặt cắt Plotly + Gemini diễn đạt"]
    G2 --> H
```

---

## 🔀 BỘ ĐIỀU PHỐI TẤT ĐỊNH 5 NHÁNH (ROUTER)

Module [`src/deterministic/router.py`](src/deterministic/router.py) đóng vai trò "người gác cổng", đảm bảo 100% tất định (không dùng LLM):

1. **`REFUSE`**: Từ chối yêu cầu ngoài vùng hỗ trợ (Bounding Box Q7, Q8, Nhà Bè), câu hỏi độc hại (prompt injection), hoặc ép cam kết 100% không ngập.
2. **`REPORT`**: Tiếp nhận thông tin báo ngập từ cộng đồng để cập nhật cơ sở dữ liệu.
3. **`CLARIFY`**: Yêu cầu người dùng bổ sung thông tin khi thiếu điểm đi, điểm đến hoặc địa danh mơ hồ.
4. **`WARN`**: Cảnh báo khi mưa rất lớn (`HEAVY`) hoặc dữ liệu ngập chưa được cập nhật.
5. **`COMPUTE`**: Đủ điều kiện hợp lệ để kích hoạt thuật toán Dijkstra tìm kiếm lộ trình.

---

## 🚀 6 CẢI TIẾN KỸ THUẬT QUAN TRỌNG

1. **Chia nhỏ cạnh (Edge Splitting):** Dùng Shapely cắt cạnh dài $>100\text{m}$ thành các đoạn $50-100\text{m}$ với nút giả mang ID âm (`-1, -2,...`).
2. **Tối ưu hóa $P_{short}$ thời gian thực:** Không dùng ma trận khoảng cách cồng kềnh; tính trực tiếp $P_{short}$ bằng Dijkstra trong thời gian thực ($<50\text{ms}$).
3. **Quy đổi hệ quy chiếu cao độ (Static Offset $C$):** Quy đổi mực nước trạm Phú An (hệ Hòn Dấu) về cùng mốc Geoid EGM2008 của DEM: $Z_{triều} = H_{triều} + C$.
4. **Mô hình hóa triều cường tĩnh:** Tích hợp bảng dự báo triều trạm Phú An vào SQLite `tide_schedule` với thời gian tra cứu $O(\log N)$.
5. **Trực quan hóa đa chiều (Elevation Profile):** Bản đồ 2D Folium kết hợp biểu đồ mặt cắt dọc 2D Plotly thể hiện trục cao độ $Z$.
6. **Vòng lặp phản hồi cộng đồng (Crowdsourcing Loop):** Bổ sung nhánh `REPORT` tiếp nhận đóng góp điểm ngập từ người dùng để cập nhật hệ thống.

---

## 📁 CẤU TRÚC THƯ MỤC DỰ ÁN

```bash
Critical/
├── .github/
│   └── pull_request_template.md # Mẫu PR chuẩn bắt buộc mô tả thuật toán & test
├── .gitmessage                  # Template chuẩn cho git commit message
├── Agent.md                     # Ranh giới AI & quy chuẩn kiến trúc bắt buộc
├── README.md                    # Tài liệu tổng quan dự án
├── KE_HOACH_THUC_HIEN_6_TUAN.md # Kế hoạch hành động 6 tuần chi tiết cho 5 thành viên
├── requirements.txt             # Danh mục thư viện phụ thuộc
├── app.py                       # Điểm khởi chạy Streamlit Web App (4 Tab SaaS)
├── demo_full_pipeline.py        # Kịch bản chạy thử toàn diện pipeline 7 bước CLI
├── assets/
│   └── theme.css                # FloodAware Design System (CSS Variables, Animations 60fps)
├── evaluation/                  # Đánh giá & Nghiên cứu tham số khoa học
│   ├── benchmark_runner.py      # Benchmark 100 truy vấn ngẫu nhiên (Latency, Detour, Risk)
│   └── parameter_study.py       # Quét Pareto β* = 4.5 và hệ số làm mượt EWMA α = 0.35
├── docs/                        # 8 Tài liệu đồ án hoàn chỉnh & chuẩn mực
│   ├── HUONG_DAN_THANH_VIEN.md  # Cẩm nang chi tiết cho 5 thành viên
│   ├── WORKLOG.md               # Master Worklog nhật ký tiến độ hàng ngày (Tuần 1 - Tuần 3)
│   ├── THUAT_TOAN_VA_TRUC_QUAN_HOA.md # Tài liệu giải thuật (Dijkstra, Geocoding, ORS, DEM 3D)
│   ├── AI_ARCHITECTURE_MULTI_MODEL_AND_CASCADING.md # Đa mô hình Gemini/Groq & Guardrails
│   ├── BAO_CAO_DU_LIEU_THUC_TE_VA_FRONTEND_4_TAB.md # Kiểm toán dữ liệu thật & UI 4 Tab
│   ├── BONUS_POINT_PROPOSAL_4_PILLARS_AND_PARAMETERS.md # 4 Trụ cột CT, 6 Lập luận & Nghiên cứu tham số
│   ├── KICH_BAN_THUYET_TRINH_5_PHUT_KHONG_SLIDE.md # Kịch bản Demo thực chiến 5 phút không slide
│   └── BAO_CAO_TIEN_DO_VA_DINH_HUONG_NANG_CAP.md # Báo cáo tổng kết tiến độ và hướng nâng cấp
├── data/
│   ├── raw/                     # Dữ liệu thô (DEM GeoTIFF, GeoJSON, OSM)
│   └── processed/               # SQLite flood_route.db (8.620 đường, 45.761 cạnh)
├── src/
│   ├── ai/                      # Module NLP: Bóc tách intent, Multi-model cascading & Guardrails
│   ├── database/                # Quản lý CSDL SQLite 1-N (road_master, routing_edges, tide, feedback)
│   ├── deterministic/           # Lõi toán học tất định: Router, Pathfinder, Spatial, Splitter
│   ├── orchestrator/            # Bộ điều phối Pipeline 7 bước & lưu vết PipelineExecutionTrace
│   ├── schemas/                 # Pydantic v2 Contract Schemas
│   └── ui/                      # Giao diện Modern SaaS: Glass theme, bản đồ 3D, Plotly & Autocomplete
├── tests/                       # 10 file kiểm thử tự động pytest (288/288 Passed 100%)
│   ├── test_router.py           # 12 tests kiểm thử Router 5 nhánh
│   ├── test_schemas.py          # 15 tests kiểm thử Pydantic contract schemas
│   ├── test_llm_provider.py     # 18 tests kiểm thử multi-model cascading
│   ├── test_security_prompt_injection.py # 121 tests phòng chống prompt injection tiếng Việt
│   ├── test_edge_splitter.py    # 12 tests chia nhỏ cạnh Shapely, nút âm & tối ưu RAM
│   ├── test_pathfinder.py       # 22 tests thuật toán Dijkstra, tỉa cạnh & rủi ro thủy văn
│   ├── test_database.py         # 22 tests CSDL SQLite, kịch bản mẫu & tra cứu triều
│   ├── test_benchmark.py        # 1 test hiệu năng benchmark 100 truy vấn
│   ├── test_pipeline_demo.py    # 10 tests tích hợp toàn diện Pipeline 7 bước
│   ├── test_ui_and_feedback.py  # 13 tests vòng lặp feedback cộng đồng & 5 giai đoạn UI
│   └── ...                      # Các test phụ trợ thuật toán
└── report/                      # Báo cáo học thuật, slide và tài liệu phản biện
```

---

## ⚡ HƯỚNG DẪN CÀI ĐẶT & CHẠY THỬ

### 1. Khởi tạo môi trường

```bash
# Clone dự án về máy
git clone <url-repo>
cd Critical

# Tạo môi trường ảo Python 3.10+
python3 -m venv venv
source venv/bin/activate  # Trên macOS/Linux
# venv\Scripts\activate   # Trên Windows

# Cài đặt thư viện phụ thuộc
pip install -r requirements.txt
```

### 2. Thiết lập biến môi trường

Tạo file `.env` tại thư mục gốc của dự án:

```env
GEMINI_API_KEY="dien_api_key_cua_ban_vao_day"
GROQ_API_KEY="dien_groq_api_key_tuy_chon"
```

Các khóa AI chỉ do người vận hành cấu hình trên máy chạy ứng dụng; người dùng chat
không phải nhập khóa. Chat tự do dùng Groq để hiểu ý định và thử Gemini nếu cần;
provider, lý do từ chối kết quả và độ trễ được ghi trong log mà không ghi câu chat
hay khóa API. Khi hỏi thời tiết tại Quận 7, Quận 8 hoặc Nhà Bè, ứng dụng lấy ước
tính mưa gần hiện tại từ Open-Meteo; số mưa, điểm tham chiếu, thời điểm và cảnh
báo về thiếu quan trắc ngập lấy từ dữ kiện đã kiểm tra. Câu trả lời nêu nguồn mưa.
Nếu không có khóa hoặc cả hai mô hình không hiểu đủ chắc, chat hỏi lại hoặc báo AI
tạm chưa phản hồi. Quy tắc tĩnh chỉ dùng khi chọn chế độ offline. Nếu Open-Meteo
lỗi/offline, chat nói rõ chưa có dữ liệu hiện tại.

Mặc định, ô mưa chọn **Tự động**: ứng dụng lấy mưa mô hình tại trung điểm tuyến từ
[Open-Meteo](https://open-meteo.com/en/docs), theo thời điểm hiện tại hoặc giờ khởi hành.
Đây là ước tính/dự báo, không phải số đo ngập trên đường. Khi người dùng chọn mức
mưa hoặc viết "mưa lớn/nhỏ/không mưa", lựa chọn đó được ưu tiên; không có ô nhập
mm/giờ. Nếu API lỗi hoặc dữ liệu cũ, kết quả ghi rõ mức mưa mặc định của mô hình.
`RAIN_LIVE_ENABLED=0` tắt nguồn mạng và `AI_NARRATION_ENABLED=0` tắt câu diễn đạt
Gemini; các ngưỡng quy ước cấu hình bằng `RAIN_LIGHT_MAX_MM_H` và
`RAIN_HEAVY_MIN_MM_H`. API miễn phí của Open-Meteo chỉ dành cho mục đích phi thương
mại và cần ghi nguồn theo [điều khoản](https://open-meteo.com/en/terms).

### 3. Khởi chạy Giao diện Web Streamlit (4 Tab SaaS)

```bash
streamlit run app.py
```

### 4. Chạy thử toàn diện Pipeline qua CLI

```bash
python demo_full_pipeline.py
```

---

## 🧪 KIỂM THỬ TỰ ĐỘNG (QA & TESTING)

Chạy toàn bộ bộ kiểm thử tự động với `pytest`:

```bash
pytest -v
```

**Kết quả kiểm thử hiện tại:**

```text
============================== 288 passed in 5.99s ==============================
- tests/test_security_prompt_injection.py: 121 passed (Bảo mật Guardrails 3 tầng)
- tests/test_pathfinder.py:                22 passed (Dijkstra, tỉa cạnh & mô hình thủy văn)
- tests/test_database.py:                  22 passed (CSDL SQLite 8.620 đường & Triều Phú An)
- tests/test_llm_provider.py:              18 passed (Multi-Model Cascading Gemini/Groq)
- tests/test_schemas.py:                   15 passed (Pydantic v2 Contract)
- tests/test_ui_and_feedback.py:           13 tests (Giao diện 5 giai đoạn & SQLite Feedback)
- tests/test_router.py:                    12 passed (Router 5 nhánh tất định)
- tests/test_edge_splitter.py:             12 passed (Shapely Cắt nhỏ cạnh & tối ưu RAM)
- tests/test_pipeline_demo.py:             10 passed (E2E Pipeline 7 bước)
- ... Toàn bộ 288/288 test cases đạt chuẩn 100%
```

---

## 📅 KẾ HOẠCH TIẾN ĐỘ 6 TUẦN

Chi tiết kế hoạch từng ngày xem tại: [`KE_HOACH_THUC_HIEN_6_TUAN.md`](KE_HOACH_THUC_HIEN_6_TUAN.md).

- **Tuần 1 & 2 (Sprint 1 - Mốc Demo):** CSDL SQLite 1-N, đồ thị OSM cắt cạnh, Dijkstra 2 tuyến, hoàn thiện Web Demo tương tác Streamlit (`app.py`).
- **Tuần 3 & 4 (Sprint 2 - Tối ưu & Báo cáo):** Mô hình hóa triều cường Phú An, đo benchmark thuật toán $<50\text{ms}$, viết nháp Báo cáo Mục 1–5.
- **Tuần 5 & 6 (Sprint 3 - Đóng gói & Bảo vệ):** Đóng gói sản phẩm, hoàn thiện Slide 11 trang, diễn tập phản biện và bảo vệ trước Hội đồng.
