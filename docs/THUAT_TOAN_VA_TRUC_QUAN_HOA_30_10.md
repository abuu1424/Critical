# 📘 TÀI LIỆU THUẬT TOÁN & TRỰC QUAN HÓA ĐA CHIỀU (CẬP NHẬT 30/10)
## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)

> **Tác giả thực hiện:** Phan Gia Huy (Team Leader & Backend/Pipeline)  
> **Mục đích tài liệu:** Giải thích chi tiết, dễ hiểu các thuật toán, công thức toán học và cơ chế trực quan hóa 3D đã được tích hợp vào hệ thống trong đợt nâng cấp ngày **30/10/2026**, giúp các thành viên nắm vững để viết báo cáo và trả lời phản biện trước Hội đồng.

---

## 1. TỔNG QUAN CÁC THUẬT TOÁN & CƠ CHẾ ĐÃ THÊM HÔM NAY

Trong hôm nay, hệ thống đã được nâng cấp toàn diện từ phần lõi kết nối Pipeline 7 bước cho đến 3 mô hình trực quan hóa chuẩn quốc tế trên [`app.py`](../app.py):

1. **Thuật toán Điều phối Khép kín Pipeline 7 Bước (`FloodPipelineOrchestrator`)** kết hợp **Kiểm chứng Đạo đức/An toàn (`Deontic Verification`)**.
2. **Thuật toán Mô hình hóa Mặt cắt Địa hình & Lòng chảo Ngập nước kiểu OpenRouteService (`build_ors_elevation_chart`)**.
3. **Thuật toán Mô hình hóa Chu kỳ Triều cường Bán nhật triều & Dự báo kiểu Google Flood Hub (`build_flood_hub_forecast_chart`)**.
4. **Thuật toán Extrusion Không gian 3D trên Bản đồ Nghiêng WebGL (`render_3d_map` với `pydeck`)**.

---

## 2. GIẢI THÍCH CHI TIẾT & DỄ HIỂU TỪNG THUẬT TOÁN

### 2.0. Thuật toán Định vị Địa danh 3 Tầng (`3-Tier Offline Geocoding`) & Phân tách Ý định (`Routing vs Report`)
- **Vị trí code:** [`SpatialService.geocode()`](../src/deterministic/spatial_utils.py#L123-L153) và [`StaticFallbackExtractor.extract()`](../src/ai/fallback_rules.py#L118-L165)
- **Giải thích dễ hiểu:**
  1. **Gọt số nhà & tiền tố tự động (`clean_address_query`):** Khi người dùng nhập `"28 đường phạm thế hiển"` hoặc `"14 lê văn linh"`, biểu thức chính quy sẽ tự động bóc tách số nhà (`28`, `14`), tiền tố (`đường`, `số`, `hẻm`) và xóa dấu tiếng Việt để đưa về tên đường chuẩn (`"pham the hien"`, `"le van linh"`).
  2. **Tra cứu Tọa độ 3 Tầng:**
     - **Tầng 1:** Khớp trực tiếp với từ điển địa danh & trục đường chính (`POI_COORDINATES`).
     - **Tầng 2:** Nếu người dùng nhập một tên đường bất kỳ trong 8,620 tuyến đường của Quận 7, Quận 8, Nhà Bè chưa có trong từ điển tĩnh, hàm `_lookup_road_in_sqlite()` sẽ tự động chạy truy vấn `SELECT rm.name, re.geom FROM road_master rm JOIN routing_edges re...` trong CSDL `flood_route.db` để trích xuất tọa độ GPS từ chuỗi hình học `LINESTRING`.
     - **Tầng 3:** Khớp chuỗi con ưu tiên khóa dài nhất.
  3. **Chống nhầm lẫn giữa Hỏi đường và Báo ngập (`is_routing_query`):** Nếu câu hỏi có chứa cặp `Điểm đi -> Điểm đến` hoặc từ khóa hỏi đường (`"chỉ đường"`, `"đi ngả nào"`, `"lộ trình nào"`), hệ thống luôn ưu tiên rẽ vào nhánh tìm đường (`WARN`/`COMPUTE`) ngay cả khi trong câu có nhắc tới `"ngập sâu"`, `"ngập nặng"`, `"chết máy"`.

---

### 2.1. Thuật toán Tìm đường Dijkstra 2 Tuyến với Hàm Phạt Ngập Theo Gầm Xe ($W_e$)
- **Vị trí code:** [`FloodAwarePathfinder._compute_edge_weight()`](../src/deterministic/pathfinder.py#L96-L133)
- **Công thức toán học:**
  $$W_e = L_e \times \left(1 + \gamma_{rain} \cdot \min\left(4.0, \; \beta \cdot R_e\right) \cdot \eta_{vehicle}\right)$$
  trong đó $\eta_{vehicle} = 1 + \min\left(2.0, \; 0.5 \cdot \frac{d_{flood}(e) - H_{safe}(v)}{H_{safe}(v)}\right)$ khi độ sâu ngập ước lượng $d_{flood}(e)$ vượt quá chiều cao ống pô / gầm xe an toàn $H_{safe}(v)$ (`15cm` xe tay ga, `25cm` xe số, `45cm` ô tô).
- **Giải thích dễ hiểu (Bình dân hóa):**
  - Với ứng dụng bản đồ bình thường (như Google Maps), chi phí đi qua một đoạn đường chỉ là chiều dài mét của nó ($L_e$).
  - Trong đồ án của mình, mỗi đoạn đường sau khi được cắt nhỏ $50\text{m}-100\text{m}$ sẽ có thêm **Điểm rủi ro ngập $R_e \in [0, 1]$** và **Hệ số mưa $\gamma_{rain}$** (`Không mưa = 0`, `Mưa nhỏ = 0.5`, `Mưa vừa = 1.0`, `Mưa to = 2.0`).
  - Khi trời mưa to ($\gamma_{rain} = 2.0$), một đoạn đường trũng như Nguyễn Hữu Thọ ($R_e = 0.85$) dù ngoài đời chỉ dài $100\text{m}$, nhưng qua công thức phạt sẽ bị "thổi phồng" độ dài ảo lên gấp hơn **8 lần** ($\approx 865\text{m}$).
  - Nhờ vậy, khi thuật toán **Dijkstra** tìm đường có tổng trọng số nhỏ nhất, nó sẽ tự động thấy đoạn ngập này "quá đắt" và chủ động bẻ lái sang đường Nguyễn Thị Thập – Lê Văn Lương cao ráo hơn!
  - **Tại sao lại có hàm $\min(4.0, \beta \cdot R_e)$?** Đây là "chốt chặn toán học" để hệ thống không phạt quá tay đến mức bắt người đi đường phải đi vòng xa gấp 5–10 lần quãng đường gốc.

---

### 2.2. Thuật toán Kiểm chứng An toàn Lộ trình ở Bước 6 (`VERIFY` - Deontic Reasoning)
- **Vị trí code:** [`FloodPipelineOrchestrator.run()`](../src/api_or_ui/pipeline_orchestrator.py#L105-L130)
- **Logic hoạt động:**
  - Sau khi Dijkstra tìm ra 2 tuyến $P_{short}$ (ngắn nhất) và $P_{safe}$ (tránh ngập), hệ thống tính **Tỷ lệ đi vòng (Detour Overhead %)**:
    $$\text{Overhead (\%)} = \frac{\text{Length}(P_{safe}) - \text{Length}(P_{short})}{\text{Length}(P_{short})} \times 100\%$$
  - **Quy tắc kiểm chứng:** Nếu $\text{Overhead (\%)} > 50\%$ (tức là đường tránh ngập bắt người dùng đi xa hơn quá một nửa quãng đường ban đầu), bước `VERIFY` sẽ tự động gắn cờ `DETOUR_EXCEEDS_50_PERCENT` và đính kèm lời nhắc để người dùng tự cân nhắc giữa thời gian đi vòng và sự an toàn của xe.

---

### 2.3. Thuật toán Dựng Mặt cắt "Lát Cắt Bánh Kem 3D" kiểu OpenRouteService (`build_ors_elevation_chart`)
- **Vị trí code:** [`build_ors_elevation_chart()`](../app.py#L33-L176)
- **Ý tưởng cốt lõi:** Người dùng bình thường nhìn một sợi dây biểu đồ cao độ $1.3\text{m} - 2.4\text{m}$ sẽ rất khó hình dung. Vì vậy, thuật toán này chia mặt cắt dọc thành **4 lớp trực quan chồng lên nhau**:
  1. **Lớp Khối Đất Địa Hình (`fill="tozeroy"`):** Tô đặc phần đất từ đáy lên tới mặt đường của tuyến tránh ngập ($P_{safe}$, màu xanh lá), giúp mắt người nhìn thấy ngay một "bờ đê / gờ đất cao".
  2. **Lớp Túi Nước Ngập Lấp Đầy Lòng Chảo (`fill="tonexty"`):**
     - Với mỗi điểm $i$ dọc theo tuyến ngắn nhất, thuật toán so sánh cao độ mặt đường $Z_{đường}(i)$ với cao độ mặt nước dâng $Z_{nước} = 1.85\text{m}$:
       $$Z_{mặt\_nước}(i) = \max\left(Z_{đường}(i), \; Z_{nước}\right)$$
     - Ở những khúc đường bị võng xuống thấp hơn $1.85\text{m}$ (như lòng chảo Nguyễn Hữu Thọ cao $1.3\text{m}$), khoảng trống giữa $Z_{đường}(i)$ và $Z_{mặt\_nước}(i)$ được tô màu **xanh nước biển trong suốt**. Nhìn vào đồ thị, người dùng thấy ngay một "hồ nước" đang đè lên con đường màu đỏ!
  3. **Vạch Ngưỡng Chết Máy Động Theo Loại Xe (`critical_road_elev`):**
     - Tự động lấy mực nước trừ đi chiều cao ống xả an toàn của xe (`safe_clearance_m`):
       - Xe tay ga ($15\text{cm}$): Mặt đường thấp hơn $1.85 - 0.15 = 1.70\text{m}$ là ngập pô chết máy.
       - Xe số ($25\text{cm}$): Mặt đường thấp hơn $1.85 - 0.25 = 1.60\text{m}$ là chết máy.
       - Ô tô ($45\text{cm}$): Mặt đường thấp hơn $1.85 - 0.45 = 1.40\text{m}$ là nguy cơ thủy kích.
  4. **Thanh Dải Màu Rủi Ro Dưới Đáy Trục Hoành (ORS Risk Bar):**
     - Duyệt qua từng đoạn cắt $75\text{m}$ từ đầu đến cuối tuyến: đoạn nào ngập dưới mặt nước thì vẽ ô chữ nhật màu **Đỏ**, đoạn nào cao hơn mặt nước thì vẽ ô màu **Xanh lá** chạy dọc sát trục X (giống hệt thanh độ dốc của OpenRouteService).

---

### 2.4. Thuật toán Mô hình hóa Sóng Triều Cường & Dự báo kiểu Google Flood Hub (`build_flood_hub_forecast_chart`)
- **Vị trí code:** [`build_flood_hub_forecast_chart()`](../app.py#L179-L269)
- **Công thức mô hình hóa thủy văn:**
  - Sông Sài Gòn (đo tại trạm Phú An) có quy luật **bán nhật triều không đều**, mực nước đỉnh triều biến thiên theo chu kỳ tuần trăng (đạt đỉnh vào ngày Rằm và Mùng 1 âm lịch) cộng với phần nước dâng do mưa lớn ($\Delta H_{rain}$):
    $$H(t) = H_{tb} + A \cdot \cos\left(\omega \cdot (t - t_{đỉnh})\right) + \Delta H_{rain}$$
    Trong đó:
    - $H_{tb} = 1.28\text{m}$: Mực nước nền trung bình.
    - $A = 0.18\text{m}$: Biên độ dao động triều theo kỳ nước cường / nước kém.
    - $\Delta H_{rain} \in \{0.0\text{m}, 0.06\text{m}, 0.14\text{m}, 0.26\text{m}\}$: Độ dâng cộng hưởng tương ứng với 4 mức mưa (`NONE`, `LIGHT`, `MEDIUM`, `HEAVY`).
- **Cách vẽ chuẩn Google Flood Hub:**
  - Tách chuỗi thời gian thành 2 nửa tại vạch thẳng đứng **`Now`**:
    - **Quá khứ $\rightarrow$ `Now`:** Đường xanh dương **nét liền** (số liệu đã đo đạc).
    - **`Now` $\rightarrow$ Tương lai:** Đường xanh dương **nét chấm đứt** (số liệu dự báo).
  - Vẽ 3 đường kẻ ngang chuẩn cảnh báo lũ lụt của TP.HCM:
    - 🟠 **Warning (Báo động I – $1.40\text{m}$)**
    - 🔴 **Danger (Báo động II – $1.50\text{m}$)**
    - 🟤 **Extreme (Báo động III – $1.60\text{m}$)**

---

### 2.5. Thuật toán Dựng Cột Nước Ngập 3D Trên Bản Đồ Nghiêng (`render_3d_map` với `pydeck`)
- **Vị trí code:** [`render_3d_map()`](../app.py#L272-L377)
- **Cách hoạt động dễ hiểu:**
  - Thay vì nhìn bản đồ phẳng từ đỉnh đầu xuống (góc $0^\circ$), thuật toán nghiêng camera một góc **`pitch = 52°`** và xoay nhẹ **`bearing = -15°`**.
  - Tại mỗi đoạn cắt $75\text{m}$ dọc theo tuyến đường, thuật toán dựng một khối trụ 3D (`ColumnLayer` với `extruded=True`) tại đúng tọa độ GPS `(lon, lat)` của đoạn đường đó.
  - Chiều cao khối trụ 3D được tính tỷ lệ thuận với độ trũng ngập `sink_depth_m` của đoạn đường: đoạn nào càng trũng ngập sâu thì cột nước màu xanh dương càng vươn cao lên trên mặt bản đồ 3D, giúp người xem nhận biết ngay vị trí "bẫy ngập" trong không gian 3 chiều.

