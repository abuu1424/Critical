# KẾ HOẠCH HÀNH ĐỘNG CHI TIẾT 6 TUẦN (MỐC 2 TUẦN DEMO)
## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)

> **Mục tiêu tối thượng:**
> - **Cuối Tuần 2:** Hoàn thành bản **DEMO chạy được (Working Prototype)** end-to-end trên Web Streamlit: nhập câu hỏi tiếng Việt -> bóc tách thực thể -> đồ thị OSM thật cắt cạnh 50-100m -> CSDL SQLite 1-N -> Dijkstra tìm 2 tuyến ($P_{short}$ và $P_{safe}$) -> vẽ bản đồ Folium + biểu đồ mặt cắt Plotly -> trả lời tự nhiên bằng AI.
> - **Cuối Tuần 6:** Hoàn tất 100% đồ án, báo cáo khoa học Word (Mục 1-9), slide thuyết trình 11 trang, bộ kiểm thử tự động `pytest` và sẵn sàng bảo vệ đạt điểm tối đa.

---

### PHÂN CÔNG VAI TRÒ CHÍNH (5 THÀNH VIÊN)

1. **Phan Gia Huy (Team Leader & Backend/Pipeline):**
   - Điều phối chung toàn bộ tiến độ dự án.
   - Quản trị kiến trúc Pipeline 7 bước, bộ điều phối Router (5 nhánh).
   - Tích hợp hệ thống tổng thể và bảo mật API.
2. **Nguyễn Hoàng Nhật (Core Engine & Thuật toán):**
   - Thuật toán cắt nhỏ cạnh (Edge Splitting bằng Shapely).
   - Cơ chế tỉa cạnh theo phương tiện (Edge Pruning).
   - Thuật toán Dijkstra/A* tìm song song 2 tuyến đường, hàm phạt chi phí ngập $W_e$.
3. **Nguyễn Văn Hải (Data Engineer & CSDL):**
   - Tải và xử lý dữ liệu đồ thị OpenStreetMap (OSMnx) Quận 7 & Nhà Bè.
   - Thiết kế, chuẩn hóa và tối ưu CSDL SQLite 1-N (`road_master`, `routing_edges`, `tide_schedule`, `user_feedback`).
   - Xử lý dữ liệu thủy triều trạm Phú An và hằng số bù tĩnh $C$.
4. **Phạm Thành Lâm (Frontend & Trực quan hóa):**
   - Xây dựng giao diện tương tác Web Streamlit (`app.py`).
   - Bản đồ 2D Folium tương tác và biểu đồ mặt cắt dọc 2D Plotly (Elevation Profile).
   - Phụ trách chính nội dung Báo cáo Mục 1 – 3 (Clearly Defined Problem, Decomposition, Pattern Recognition).
5. **Phan Đình Quốc (AI, Schema & QA/Testing):**
   - Chuẩn hóa Pydantic v2 schemas và validation dữ liệu.
   - Tích hợp Gemini AI bóc tách thực thể và diễn đạt kết quả (kèm Fallback tĩnh khi mất mạng).
   - Xây dựng bộ kiểm thử tự động `pytest` cho toàn bộ các hàm deterministic; chuẩn bị câu hỏi phản biện.

---

## GIAI ĐOẠN 1: NƯỚC RÚT 2 TUẦN RA BẢN DEMO HOÀN CHỈNH

### TUẦN 1: NỀN MÓNG CSDL, ĐỒ THỊ VÀ LÕI THUẬT TOÁN

*Làm việc từ Thứ 2 đến Thứ 6, Thứ 7 họp nhóm tích hợp (Chủ nhật nghỉ/dự phòng).*

#### Thứ Hai
- **Gia Huy:** Họp kick-off sprint; chốt chuẩn code, Git workflow và các quy tắc kiến trúc theo `Agent.md`.
- **Hoàng Nhật:** Nghiên cứu hàm `shapely.ops.substring` và `interpolate` trên đối tượng LineString để cắt cạnh đồ thị.
- **Văn Hải:** Viết script Python dùng `osmnx` tải toàn bộ mạng lưới đường ô tô/xe máy khu vực Quận 7 & Nhà Bè.
- **Thành Lâm:** Lên thiết kế wireframe giao diện Streamlit (khung chat nhập câu hỏi, bản đồ 2D, panel chỉnh tham số mưa/xe).
- **Đình Quốc:** Chuẩn hóa toàn bộ cấu trúc Pydantic v2 schemas trong `src/schemas/pipeline_schemas.py`.

#### Thứ Ba
- **Gia Huy:** Cài đặt bộ khung Pipeline 7 bước kết nối giữa các module: Request -> Understand -> Route -> Compute -> Reason -> Verify -> Respond.
- **Hoàng Nhật:** Viết hàm `split_edges_50_100m`: duyệt qua các cạnh đồ thị, cắt các cạnh $>100m$ thành các đoạn con $50-100m$.
- **Văn Hải:** Lọc sạch thuộc tính đồ thị OSM, khởi tạo bảng danh mục đường `road_master(road_id, osmid, name, type)`.
- **Thành Lâm:** Cài đặt khung giao diện Streamlit cơ bản (`app.py`), chia 2 cột: Cột điều khiển tham số và Cột hiển thị bản đồ.
- **Đình Quốc:** Xây dựng module `src/ai/intent_extractor.py` gọi Gemini 3.8 Flash trích xuất địa điểm, lượng mưa, loại xe.

#### Thứ Tư
- **Gia Huy:** Cài đặt bộ điều phối `src/deterministic/router.py` hỗ trợ 4 nhánh ban đầu: `COMPUTE`, `CLARIFY`, `WARN`, `REFUSE`.
- **Hoàng Nhật:** Đánh chỉ mục ID nút giả (dùng số âm: `-1, -2,...`) và thiết lập bộ định danh duy nhất `(u, v, key, seg_idx)` cho từng đoạn con.
- **Văn Hải:** Thiết kế bảng SQLite `routing_edges` lưu các đoạn cắt, độ dài, cao độ và chỉ mục `parent_road_id`.
- **Thành Lâm:** Tích hợp component bản đồ Folium vào Streamlit (`streamlit-folium`), hiển thị ranh giới khu vực thử nghiệm.
- **Đình Quốc:** Viết cơ chế Fallback tĩnh (Rule-based Regex) cho AI bóc tách thực thể khi mất mạng hoặc hết quota API.

#### Thứ Năm
- **Gia Huy:** Viết hàm Reverse Mapping (SQL JOIN) dịch chuỗi `sub_edge_id` vô tri thành tên đường thực tế trả cho AI.
- **Hoàng Nhật:** Lập trình logic tính độ trũng tương đối giữa các đoạn đường liền kề ($\Delta h = h_{giao\_lộ} - h_{đoạn\_con}$).
- **Văn Hải:** Nạp toàn bộ dữ liệu đoạn cắt vào SQLite; viết câu truy vấn nạp đồ thị siêu nhẹ vào RAM dưới 100ms.
- **Thành Lâm:** Viết hàm vẽ 2 tuyến đường ($P_{short}$ màu đỏ, $P_{safe}$ màu xanh lá) trực quan trên nền bản đồ Folium.
- **Đình Quốc:** Xây dựng module `src/ai/response_generator.py` dùng Gemini diễn đạt kết quả chỉ đường tự nhiên kèm thông điệp ước lượng rủi ro.

#### Thứ Sáu
- **Gia Huy:** Tích hợp luồng Router + Trích xuất AI + Đồ thị cắt cạnh chạy thử nghiệm trên console terminal.
- **Hoàng Nhật:** Lập trình hàm trọng số phạt ngập $W_e = L_e \times (1 + \min(4, \beta \cdot R_e))$ và thuật toán Dijkstra tìm tuyến $P_{short}$.
- **Văn Hải:** Viết script kiểm tra tính toàn vẹn dữ liệu (Data Integrity) giữa CSDL SQLite và đồ thị `networkx`.
- **Thành Lâm:** Tạo component hiển thị các thẻ KPI so sánh (quãng đường chênh lệch, % giảm rủi ro ngập).
- **Đình Quốc:** Viết 5 bài kiểm thử unit test đầu tiên kiểm tra tính toàn vẹn của Pydantic schema và Router.

#### Thứ Bảy
- **CẢ NHÓM (HỌP SPRINT 1):** Tích hợp toàn bộ code nhánh Tuần 1. Chạy thử nghiệm thành công: Người dùng gõ câu hỏi -> AI trích xuất -> Dijkstra tìm ra tuyến đường $P_{short}$ đầu tiên trên đồ thị đã cắt cạnh.

---

### TUẦN 2: HOÀN THIỆN ĐẦY ĐỦ TÍNH NĂNG VÀ CHẠY DEMO

#### Thứ Hai
- **Gia Huy:** Bổ sung nhánh thứ 5 `REPORT` (báo cáo điểm ngập) vào `router.py`.
- **Hoàng Nhật:** Lập trình cơ chế **tỉa cạnh (Edge Pruning)**: loại bỏ các đoạn có mực nước vượt ngưỡng phương tiện ($15cm$ xe ga, $25cm$ xe số, $45cm$ ô tô).
- **Văn Hải:** Tạo bảng `tide_schedule` và nạp file CSV dự báo lịch triều trạm Phú An vào SQLite.
- **Thành Lâm:** Dùng **Plotly** dựng biểu đồ mặt cắt dọc 2D (Elevation Profile) thể hiện cao độ trục $Z$.
- **Đình Quốc:** Viết prompt và schema chuẩn cho AI ở nhánh `REPORT` (trích xuất vị trí ngập và độ sâu người dùng phản hồi).

#### Thứ Ba
- **Gia Huy:** Cài đặt cơ chế nới lỏng an toàn (Relaxation): nếu tỉa cạnh làm đứt đường, tự động nới lỏng và chuyển cảnh báo `WARN`.
- **Hoàng Nhật:** Lập trình thuật toán Dijkstra tìm đồng thời cả 2 tuyến $P_{short}$ và $P_{safe}$, đo thời gian chạy (mục tiêu $<50ms$).
- **Văn Hải:** Lập trình hàm tra cứu triều theo giờ xuất phát $O(\log N)$ và áp dụng hằng số bù tĩnh $C$ ($Z_{triều} = H_{triều} + C$).
- **Thành Lâm:** Vẽ chồng 2 tuyến $P_{short}$ và $P_{safe}$ lên biểu đồ mặt cắt Plotly, thêm đường vạch đỏ cảnh báo rốn ngập.
- **Đình Quốc:** Viết unit test cho hàm tỉa cạnh (kiểm tra xe tay ga không bao giờ bị điều hướng vào đường ngập $>15cm$).

#### Thứ Tư
- **Gia Huy:** Ghép nối toàn bộ Pipeline 7 bước vào backend của giao diện Streamlit.
- **Hoàng Nhật:** Tinh chỉnh tham số phạt $\beta$ và hệ số mưa $\gamma_{rain}$ để đường an toàn không bị vòng quá $30-50\%$ độ dài.
- **Văn Hải:** Tạo bảng `user_feedback` trong SQLite để lưu trữ phản hồi của người dùng.
- **Thành Lâm:** Hoàn thiện form nhập liệu trên web: chọn loại xe, chọn mức mưa (nhỏ/vừa/to), chọn giờ xuất phát.
- **Đình Quốc:** Kiểm thử tính tất định: xác nhận cùng một câu hỏi và điều kiện thời tiết luôn cho ra cùng một kết quả lộ trình.

#### Thứ Năm
- **Gia Huy:** Test toàn diện kịch bản end-to-end trên web với các địa danh thực tế tại Quận 7 (Lotte Mart, TDTU, RMIT, Cầu Kênh Tẻ...).
- **Hoàng Nhật:** Tối ưu hóa bộ nhớ RAM, xóa các thuộc tính cồng kềnh khỏi đồ thị trong bộ nhớ.
- **Văn Hải:** Chuẩn bị 3 kịch bản demo mẫu đại diện: (1) Trời khô ráo, (2) Mưa lớn, (3) Mưa lớn kèm triều cường.
- **Thành Lâm:** Thêm 3 nút bấm phản hồi nhanh sau chuyến đi (Khô ráo / Ngập nửa bánh / Ngập chết máy).
- **Đình Quốc:** Viết bộ unit test kiểm thử toàn bộ 5 nhánh của Router (`CLARIFY`, `WARN`, `REFUSE`, `REPORT`, `COMPUTE`).

#### Thứ Sáu
- **Gia Huy:** Rà soát thông điệp ước lượng rủi ro (Disclaimer: không cam kết 100% không ngập tuyệt đối).
- **Hoàng Nhật:** Đóng gói module định tuyến thành API nội bộ sạch đẹp, có type hints và docstrings chuẩn.
- **Văn Hải:** Sao lưu CSDL SQLite và file đồ thị đã cắt cạnh vào thư mục `data/processed/`.
- **Thành Lâm:** Hoàn thiện giao diện Streamlit: chỉnh màu sắc cảnh báo rủi ro, typography hiện đại, layout mượt mà.
- **Đình Quốc:** Viết tài liệu hướng dẫn chạy demo với 1 dòng lệnh duy nhất (`streamlit run app.py`).

#### Thứ Bảy
- **CẢ NHÓM (TỔNG DUYỆT DEMO MỐC 2 TUẦN):** Cả nhóm ngồi lại chạy thử toàn bộ demo live trên máy chiếu/màn hình lớn. Diễn tập thuyết trình thử bản demo 3 phút để sẵn sàng báo cáo tiến độ với Giảng viên.

---

## GIAI ĐOẠN 2: HOÀN THIỆN NÂNG CAO, BÁO CÁO & BẢO VỆ (TUẦN 3 – 6)

### TUẦN 3: HOÀN THIỆN MÔ HÌNH THỦY VĂN & DỮ LIỆU CỘNG ĐỒNG
- **Gia Huy:** Xây dựng cơ chế lưu vết kiểm toán (Audit Trail) cho từng truy vấn để chứng minh tính minh bạch của Pipeline.
- **Hoàng Nhật:** Tinh chỉnh công thức rủi ro toàn diện: tách nước mưa ($w_{rain}$), triều ($w_{tide}$), và độ dốc ngang mặt đường ($\Delta h = 0.10m$).
- **Văn Hải:** Xây dựng logic gộp phản hồi cộng đồng: chỉ cập nhật điểm ngập lịch sử $H_e$ khi có từ 3 phản hồi trở lên trong cùng khung giờ.
- **Thành Lâm:** Hoàn thành bản thảo Mục 1, 2, 3 của Báo cáo Word (Clearly Defined Problem, Decomposition, Pattern Recognition).
- **Đình Quốc:** Kiểm thử bảo mật: kiểm tra các trường hợp Prompt Injection phá hoại vào khung chat tiếng Việt.

### TUẦN 4: ĐO ĐẠC HIỆU NĂNG (BENCHMARK) & VIẾT BÁO CÁO KỸ THUẬT
- **Gia Huy:** Viết script chạy benchmark tự động 100 truy vấn ngẫu nhiên để đo độ trễ (latency $<50ms$) và tỷ lệ thành công.
- **Hoàng Nhật:** Viết báo cáo Mục 4 (Abstraction) và Mục 5 (Algorithmic Design: chứng minh cận trên độ dài không quá $\varepsilon = 1.5$ lần).
- **Văn Hải:** Vẽ biểu đồ chứng minh ưu thế của việc Chuẩn hóa CSDL 1-N so với lưu trữ 1 bảng truyền thống (tiết kiệm RAM và dung lượng đĩa).
- **Thành Lâm:** Bổ sung tính năng tương tác trên biểu đồ Plotly: rê chuột hiển thị cao độ mặt đất và độ sâu nước tại từng mét đường.
- **Đình Quốc:** Viết thêm unit tests nâng độ bao phủ (Test Coverage) của module deterministic lên trên $85\%$.

### TUẦN 5: ĐÓNG GÓI SẢN PHẨM & SOẠN THẢO SLIDE THUYẾT TRÌNH
- **Gia Huy:** Rà soát toàn bộ code, biến môi trường `.env`, đảm bảo tuân thủ tuyệt đối quy tắc bảo mật của `Agent.md`.
- **Hoàng Nhật:** Hỗ trợ viết phần giải thích công thức toán học và ví dụ tính tay (Mục V.8 trong báo cáo).
- **Văn Hải:** Hoàn thiện và đối soát danh mục tài liệu tham khảo [1] – [29] theo chuẩn khoa học.
- **Thành Lâm:** Thiết kế bộ Slide thuyết trình 11 trang chuẩn chỉnh (khớp nội dung và vai trò của từng thành viên).
- **Đình Quốc:** Soạn sẵn bộ tài liệu phản biện: 13 câu hỏi hóc búa giảng viên có thể hỏi và câu trả lời mẫu (sai số DEM 1.1m, lý do bỏ Transit-Node Routing...).

### TUẦN 6: TỔNG DUYỆT BÁO CÁO, DIỄN TẬP VÀ BẢO VỆ
- **Ngày 1 – 2:** Cập nhật mục lục bấm được (Update Entire Table) trong Word, kiểm tra số trang, xuất bản PDF chính thức nộp trường.
- **Ngày 3:** Đóng gói mã nguồn sạch đẹp lên GitHub, viết file `README.md` hoàn chỉnh.
- **Ngày 4:** Diễn tập thuyết trình lần 1 (khống chế thời lượng đúng 10–12 phút, khớp vai trò từng bạn).
- **Ngày 5:** Diễn tập thuyết trình lần 2 và chạy thử nghiệm live demo; chuẩn bị video quay màn hình dự phòng.
- **Ngày 6:** **BẢO VỆ ĐỒ ÁN CHÍNH THỨC TRƯỚC HỘI ĐỒNG.**

---

### BẢNG THEO DÕI CỘT MỐC CHÍNH (CHECKLIST TIẾN ĐỘ)

| Cột mốc | Thời hạn | Tiêu chí nghiệm thu | Trạng thái |
| :--- | :--- | :--- | :---: |
| **Cột mốc 1** | Hết Tuần 1 | CSDL SQLite 1-N + Đồ thị OSM cắt cạnh 50-100m + Dijkstra $P_{short}$ cơ bản | Chờ duyệt |
| **Cột mốc 2** | Hết Tuần 2 | **BẢN DEMO SỐNG:** Web Streamlit chạy trơn tru, hiển thị 2 tuyến đường, mặt cắt Plotly và AI | Chờ duyệt |
| **Cột mốc 3** | Hết Tuần 3 | Tích hợp lịch triều trạm Phú An + phản hồi người dùng + nộp nháp Mục 1-3 | Chờ duyệt |
| **Cột mốc 4** | Hết Tuần 4 | Benchmark tốc độ $<50ms$ + Test coverage $>85\%$ + xong nháp Mục 4-5 | Chờ duyệt |
| **Cột mốc 5** | Hết Tuần 5 | Hoàn thiện Slide 11 trang + Bộ 13 câu hỏi phản biện + Báo cáo hoàn chỉnh | Chờ duyệt |
| **Cột mốc 6** | Hết Tuần 6 | **BẢO VỆ ĐỒ ÁN THÀNH CÔNG:** Nộp báo cáo PDF, bảo vệ trực tiếp | Chờ duyệt |
