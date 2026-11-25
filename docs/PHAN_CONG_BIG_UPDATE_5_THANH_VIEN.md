# 🚀 BẢNG PHÂN CÔNG CHI TIẾT ĐỢT BIG UPDATE (5 THÀNH VIÊN)

## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)

> **Ngày ban hành:** 21/11/2026
> **Người lập & Điều phối:** Phan Gia Huy (Team Leader & AI/Pipeline Lead)
> **Mục tiêu:** Khắc phục triệt để 100% các nhược điểm được ghi nhận trong đợt rà soát ngày 20/11/2026 (Đồ thị 3D khi đường quanh co, Đồng bộ Danh bạ tuyến đường trên các Tab, Mở rộng & làm rõ nguồn dữ liệu ngập, Định vị chuẩn xác số nhà/địa điểm miễn phí, Nâng cấp toàn diện Trợ lý AI & Thời tiết, Kiểm thử hàng trăm kịch bản thực tế).

---

## 📋 1. TỔNG HỢP CÁC NHƯỢC ĐIỂM HIỆN TẠI CẦN SỬA NGAY (BIÊN BẢN 20/11/2026)

|     STT     | Vấn đề ghi nhận (20/11)                                                                                                            | Nguyên nhân kỹ thuật trong Code hiện tại                                                                                                                                                                                                                                                                                                                                                             | Người chịu trách nhiệm chính                                                                                    |
| :---------: | :------------------------------------------------------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------- |
| **1** | **Đồ thị 3D nếu đường đi quanh co thì hiển thị như thế nào?**                                                      | Hàm `_build_3d_terrain_surface_figure()` trong `src/ui/charts.py` đang vẽ một mặt cong Gaussian cố định và ép cứng 2 lộ trình thành **2 đường thẳng song song** (`s_y = -110`, `f_y = +120`). Dù đường thật trên bản đồ 2D quanh co chữ S, chữ L hay đi bất kỳ đâu, đồ thị 3D vẫn hiển thị đúng 1 lòng chảo giả giống hệt nhau.               | **Hoàng Nhật** (Thuật toán 3D) & **Thành Lâm** (UI Tab 1 & 3)                                       |
| **2** | **Danh bạ tuyến đường thay đổi nhưng trên Tab không thay đổi**                                                       | Trong `app.py`, dropdown `"Tra cứu danh bạ đường"` chỉ gán biến cục bộ mà không có callback `on_change` để tự động điền vào ô Điểm đi / Điểm đến và tự động kích hoạt tính lại lộ trình; khi chuyển giữa các Tab trạng thái tuyến đường chưa đồng bộ tức thì.                                                                                  | **Thành Lâm** (`app.py`, `src/ui/`)                                                                       |
| **3** | **Data có bao nhiêu điểm ngập? Làm rõ cho người dùng hiểu về dữ liệu ngập**                                       | Trong `flood_route.db`, cả 45.761 cạnh đang có `risk_score = 0` và `elevation = 2.5`. Dữ liệu ngập hiện chỉ lấy từ ~16 cạnh hành lang gán tay trong `osm_corridor_geometries.py`. Giao diện chưa giải thích cho người dùng: *Có bao nhiêu điểm ngập? Ngập do mưa hay do triều cường? Lấy từ nguồn nào, giai đoạn năm nào?*                               | **Văn Hải** (Data Ngập & DB) & **Thành Lâm** (UI giải thích) & **Gia Huy** (AI giải thích) |
| **4** | **Data còn thiếu nhiều, chưa có địa chỉ, phải đúng định vị**                                                       | Khi gõ `"15 Trần Xuân Soạn"` hay `"800 Trần Xuân Soạn"`, hàm `clean_address_query()` cắt bỏ số nhà và chỉ lấy tọa độ điểm đầu tiên của `LINESTRING`. Mọi số nhà trên cùng 1 con đường dài đều bị ghim trùng vào 1 điểm duy nhất.                                                                                                                          | **Văn Hải** (Nạp POI/Số nhà OSM) & **Hoàng Nhật** (Nội suy số nhà dọc tuyến)                  |
| **5** | **AI còn thiếu nhiều chức năng, còn kém; AI phải list ra càng nhiều câu hỏi càng tốt, càng chi tiết càng tốt** | Khung chat AI (`src/ui/chat_assistant.py`, `src/ai/`) đang bị giới hạn ở 3 nút gợi ý sơ sài và vài mẫu câu trả lời ngắn. Chưa có **Ngân hàng câu hỏi gợi ý đa chủ đề (40+ câu hỏi chi tiết)**, chưa tự động gợi ý các câu hỏi đào sâu (Follow-up) sau mỗi lượt trả lời, chưa giải thích sâu từng đoạn ngập và đánh đổi lộ trình. | **Gia Huy** (Tiếp nhận & nâng cấp toàn bộ `src/ai/`)                                                    |
| **6** | **Thời tiết & Test kỹ phần AI hỗ trợ, test thêm nhiều điểm và nhiều trường hợp càng tốt**                       | Phần thời tiết trong AI mới kiểm tra 1 điểm mẫu/quận; chưa tư vấn kết hợp dự báo mưa theo giờ + lịch triều để khuyên giờ khởi hành. Cần bộ test quy mô lớn kiểm chứng hàng trăm địa điểm và kịch bản hỏi đáp AI.                                                                                                                                               | **Gia Huy** (AI Thời tiết) & **Đình Quốc** (QA/Testing 150 điểm & 100 ca AI)                       |

---

## 🌐 2. TỔNG HỢP REPO & NGUỒN DỮ LIỆU MIỄN PHÍ TRÊN INTERNET (KHÔNG DÙNG GOOGLE API TRẢ PHÍ)

Để giải quyết bài toán không dùng Google Maps API trả phí mà vẫn định vị chuẩn và có dữ liệu ngập/địa hình 3D thực tế, nhóm thống nhất sử dụng các nguồn Open Data và Repo mã nguồn mở sau:

### 2.1. Nguồn Dữ liệu Địa chỉ, Số nhà & Định vị (Free Geocoding & POIs)

1. **Overpass API (OpenStreetMap Raw POIs & House Numbers):**
   - **Endpoint miễn phí:** `https://overpass-api.de/api/interpreter` (hoặc `https://lz4.overpass-api.de/api/interpreter`).
   - **Cách lấy:** Truy vấn toàn bộ `node`, `way` trong vùng Bounding Box Quận 7, Quận 8, Nhà Bè `(10.6400, 106.6200, 10.7600, 106.7700)` có chứa thẻ `["addr:housenumber"]`, `["name"]`, `["amenity"]`, `["shop"]`, `["building"]`, `["highway"="bus_stop"]`.
   - **Kết quả:** Thu được hơn **8.000 – 15.000 địa điểm, tòa nhà, trường học, bệnh viện, cửa hàng và số nhà thực tế** để nạp vào bảng `places` (kèm chỉ mục tìm kiếm toàn văn SQLite **FTS5** chạy `< 2ms`).
2. **Photon Geocoder (by Komoot - OpenStreetMap Search-as-you-type):**
   - **GitHub Repo:** `https://github.com/komoot/photon`
   - **Public API miễn phí:** `https://photon.komoot.io/api/?q=<tu_khoa>&lat=10.735&lon=106.705&limit=5`
   - **Ưu điểm:** Hỗ trợ tìm kiếm mờ (fuzzy typo tolerance), ưu tiên kết quả gần tọa độ Nam Sài Gòn, không bị khóa gắt như Nominatim. Dùng làm nguồn bổ sung dữ liệu địa chỉ và fallback trực tuyến miễn phí.
3. **Overture Maps Foundation (Open Places & Buildings Dataset):**
   - **GitHub Repo:** `https://github.com/OvertureMaps/data`
   - **Ưu điểm:** Bộ dữ liệu POI và Building footprint mở lớn nhất thế giới (do Meta, Microsoft, AWS, TomTom đóng góp), tải miễn phí qua Python `duckdb` theo đúng hộp tọa độ TP.HCM.
4. **Kỹ thuật Nội suy Tuyến tính Dọc Hình học Đường (`Shapely Linear Referencing`):**
   - Với các số nhà tại Việt Nam chưa được gắn tag riêng lẻ trên OSM: sử dụng hàm `line.interpolate(fraction, normalized=True)` của thư viện `shapely` trên chuỗi hình học `LINESTRING` của con đường đó trong `routing_edges`, kết hợp các mốc số nhà đã biết ở hai đầu/giữa đường để ghim tọa độ theo đúng tỷ lệ vị trí số nhà dọc tuyến.

### 2.2. Nguồn Dữ liệu Ngập TP.HCM (Cấu trúc, Xuất xứ & Khung thời gian)

1. **Nguồn thu thập chính thống (Giai đoạn 2022 – 2026):**
   - Danh sách các trục đường/điểm ngập do **Sở Xây dựng TP.HCM** và **Công ty TNHH MTV Thoát nước Đô thị TP.HCM (HSDC / ứng dụng UDI Maps)** công bố định kỳ trước và trong mùa mưa – triều cường trên các báo chính thống (*Tuổi Trẻ, VnExpress, Thanh Niên, Dân Trí*).
   - Dữ liệu lịch triều và ngưỡng báo động I (`1.40m`), II (`1.50m`), III (`1.60m`) tại **Trạm Phú An (Sông Sài Gòn)** và **Trạm Nhà Bè (Sông Đồng Điền)** của **Đài Khí tượng Thủy văn Khu vực Nam Bộ**.
   - Dữ liệu bản đồ ngập vệ tinh mở từ **Sentinel-1 SAR / JRC Global Surface Water** và cổng dữ liệu GIS mở TP.HCM (`https://opendata.hcmgis.vn`).
2. **Cấu trúc bảng dữ liệu ngập chuẩn hóa (`data/raw/flood_observations.csv` & bảng SQLite `flood_observations`):**
   - Quy mô bắt buộc: **80 – 120 điểm/đoạn ngập thực tế** trải đều ở Quận 7, Quận 8, Huyện Nhà Bè.
   - Các trường bắt buộc cho mỗi điểm ngập:
     - `obs_id`: Mã điểm ngập (VD: `FLD_Q7_001`).
     - `road_name` & `segment_desc`: Tên đường và đoạn cụ thể (VD: *"Đường Huỳnh Tấn Phát (Đoạn từ KCX Tân Thuận đến Cầu Phú Xuân)"*).
     - `district`: `Quận 7` | `Quận 8` | `Huyện Nhà Bè`.
     - `lat`, `lon`, `impact_radius_m`: Tọa độ tâm rốn ngập và bán kính ảnh hưởng (m) để join vào 45.761 cạnh của `routing_edges`.
     - `cause_type`: Phân loại rõ 3 nguyên nhân:
       - `RAIN` (Ngập do mưa lớn cục bộ thoát không kịp).
       - `TIDE` (Ngập do triều cường sông Sài Gòn / kênh Tẻ / kênh Đôi tràn bờ).
       - `COMPOUND` (Ngập kép: Mưa lớn cộng hưởng triều cường dâng cao).
     - `typical_depth_cm` & `max_depth_cm`: Độ sâu ngập phổ biến (`15–35 cm`) và cực đại lịch sử (`40–65 cm`).
     - `active_time_window`: Khung thời gian ngập (VD: *"Mưa > 40mm; rút sau 45–90 phút"* hoặc *"Đỉnh triều cường Rằm & Mùng 1 ÂL: 04:30–07:00 và 16:30–19:30"*).
     - `recorded_period`: Giai đoạn ghi nhận (`2022–2026`).
     - `source_name` & `source_url`: Tên cơ quan/bài báo và đường dẫn tra cứu.

### 2.3. Nguồn Dữ liệu DEM & Giải pháp Đồ thị Lòng chảo 3D khi Đường Quanh co

1. **Nguồn dữ liệu cao độ DEM miễn phí:**
   - **FABDEM V1-2 (Forest And Buildings removed Copernicus DEM - 30m):** Tải qua thư viện Python `fabdem` (`pip install fabdem rasterio`) hoặc từ kho dữ liệu Đại học Bristol / GEE (`projects/sat-io/open-datasets/FABDEM`). Đã loại bỏ sai số độ cao nóc nhà và cây cối.
   - **Open-Meteo Elevation API (`https://api.open-meteo.com/v1/elevation`):** API miễn phí lấy cao độ DEM Copernicus GLO-90/30 cho danh sách tọa độ `(lat, lon)` dọc theo từng tuyến đường.
2. **Quyết định kỹ thuật về Đồ thị Lòng chảo 3D (`_build_3d_terrain_surface_figure` trong `src/ui/charts.py`):**
   - **KHÔNG dùng mặt lưới Gaussian giả tạo cố định và 2 đường thẳng song song hiện tại nữa!**
   - **Cách sửa chuẩn xác:**
     - **Chế độ 1 (3D True-Geometry Route & Terrain Surface):** Dựng lưới cao độ 3D `(X = Kinh độ quy ra mét, Y = Vĩ độ quy ra mét, Z = Cao độ mặt đường & địa hình xung quanh từ DEM + độ trũng rốn ngập)` ngay trên Bounding Box thực của lộ trình. Hai đường $P_{\text{short}}$ (Đỏ) và $P_{\text{safe}}$ (Xanh lá) được vẽ bằng `go.Scatter3d` theo **đúng tọa độ `(lon_i, lat_i, z_i)` của từng khúc cua ngoài đời thực**, cắt qua mặt phẳng nước ngập `Z = water_surface_m`. Đường ngoài đời quanh co chữ S hay chữ L thì trên đồ thị 3D nó uốn lượn đúng như vậy, và mỗi tuyến đường có một bề mặt địa hình 3D riêng biệt!
     - **Chế độ 2 (Mặt cắt dọc 2D ORS có đánh dấu khúc cua - `build_ors_elevation_chart`):** Giữ mặt cắt dọc duỗi thẳng theo khoảng cách tích lũy $s$ (m), nhưng **bổ sung các điểm mốc khúc cua / tên đường rẽ (Turn/Waypoint Markers)** trực tiếp lên đồ thị để người dùng đối chiếu được vị trí khúc cua nào đang bị võng xuống dưới mực nước.

### 2.4. Các Repo & Kỹ thuật UI/UX Áp dụng

- **`m-wrzr/streamlit-searchbox`** (`https://github.com/m-wrzr/streamlit-searchbox`): Gợi ý địa chỉ tức thì ngay khi gõ trong ô tìm kiếm.
- **`randyzwitch/streamlit-folium`** (`https://github.com/randyzwitch/streamlit-folium`): Hỗ trợ click chọn tọa độ trực tiếp trên bản đồ và hiển thị lớp Marker/Circle điểm ngập lịch sử kèm Popup giải thích nguồn dữ liệu.
- **Kỹ thuật Streamlit `on_change` Callback & State Bus:** Tự động đồng bộ Danh bạ tuyến đường, ô tìm kiếm, bản đồ và cả 4 Tab ngay trong 1 lần chọn.

---

## 👥 3. PHÂN CÔNG NHIỆM VỤ CHI TIẾT CHO 5 THÀNH VIÊN

> ⚠️ **Quy tắc làm việc song song không xung đột (Zero-Conflict Rule):**
> Mỗi thành viên tạo nhánh Git riêng theo đúng tên quy định bên dưới và **chỉ sửa các file trong phạm vi được giao**. Tuyệt đối không push thẳng vào `main`.

---

### 👤 1. PHAN GIA HUY — Team Leader, AI Lead & Pipeline Orchestrator

- **Nhánh Git:** `feat/huy-ai-big-update`
- **Phạm vi file phụ trách:**
  - `src/ai/conversation_context.py`
  - `src/ai/response_generator.py`
  - `src/ai/area_status.py`
  - `src/ai/fallback_rules.py`
  - `src/ai/question_bank.py` *(File mới: Ngân hàng 40+ câu hỏi gợi ý & sinh câu hỏi Follow-up động)*
  - `src/ui/chat_assistant.py`
  - `src/orchestrator/pipeline_orchestrator.py`
- **Checklist nhiệm vụ chi tiết:**
  - [ ] **1. Tiếp quản & Nâng cấp toàn diện mảng AI từ Quốc:** Rà soát toàn bộ luồng `understand_chat_turn` và `process_user_chat_turn`, đảm bảo cả chế độ Online (Gemini/Groq) và Offline Fallback đều hiểu mượt các câu hỏi tự nhiên, viết tắt, không dấu và hội thoại nối tiếp đa lượt.
  - [ ] **2. Xây dựng Ngân hàng 40+ Câu hỏi Gợi ý Chi tiết (`src/ai/question_bank.py`):**
    - Thiết kế danh mục **40+ câu hỏi mẫu chi tiết** chia làm 6 nhóm chức năng rõ ràng để người dùng và Giảng viên có thể bấm test ngay:
      1. *🧭 Tìm đường tránh ngập theo loại xe (Xe ga 15cm, Xe số 25cm, Ô tô 45cm).*
      2. *🌊 Hỏi chi tiết điểm ngập, nguyên nhân ngập (mưa vs triều cường) & nguồn dữ liệu.*
      3. *🌦️ Hỏi thời tiết thực tế (Open-Meteo) & tư vấn khung giờ khởi hành né đỉnh triều.*
      4. *⚖️ Phân tích đánh đổi lộ trình (Tại sao đi vòng? Chi tiết từng đoạn ngập né được).*
      5. *📡 Báo cáo ngập cộng đồng & Tra cứu nhật ký đồng thuận EWMA.*
      6. *🛡️ Kiểm thử rào chắn an toàn (Ngoài phạm vi Q7/Q8/Nhà Bè, đòi cam kết 100% không ngập).*
  - [ ] **3. Cơ chế Gợi ý Câu hỏi Nối tiếp Động (`Contextual Follow-up Suggestions`):**
    - Sau mỗi câu trả lời của AI, tự động sinh **4–5 câu hỏi gợi ý tiếp theo** gắn chặt với ngữ cảnh vừa hỏi (VD: vừa tìm tuyến *Cầu Kênh Tẻ $\rightarrow$ RMIT* xong thì gợi ý ngay: *"Đoạn nào trên tuyến ngắn nhất nguy hiểm nhất cho xe tay ga?"*, *"Nếu đổi sang đi ô tô thì lộ trình có thay đổi không?"*, *"Xem lịch triều Phú An và lượng mưa dọc tuyến này"*, *"Nguồn dữ liệu ngập trên đường Nguyễn Hữu Thọ lấy từ đâu?"*).
  - [ ] **4. Bổ sung năng lực AI Giải thích Dữ liệu Ngập (`FLOOD_DATA_EXPLAINER`):**
    - Khi người dùng hỏi *"Có bao nhiêu điểm ngập?"*, *"Đường Huỳnh Tấn Phát ngập thế nào, lấy dữ liệu ở đâu?"*, AI truy vấn trực tiếp danh sách điểm ngập trong DB và giải thích rõ: số điểm ngập, độ sâu lịch sử (cm), nguyên nhân (mưa/triều/kép), khung thời gian và nguồn trích dẫn.
  - [ ] **5. Nâng cấp AI Tư vấn Thời tiết & Thời điểm Khởi hành:**
    - Kết hợp dữ liệu mưa Open-Meteo và lịch triều Phú An để trả lời các câu hỏi phức hợp (vừa hỏi mưa/thời tiết các phường thuộc Q7, Q8, Nhà Bè vừa hỏi đường hoặc hỏi *"Nên đi lúc mấy giờ để đỡ ngập?"*).

---

### 👤 2. NGUYỄN VĂN HẢI — Data Engineer (Dữ liệu Điểm ngập, Địa chỉ OSM & DEM)

- **Nhánh Git:** `feat/hai-data-flood-places-dem`
- **Phạm vi file phụ trách:**
  - `data/raw/flood_observations.csv` *(File mới: 80–120 điểm/đoạn ngập thực tế có trích dẫn nguồn)*
  - `data/raw/osm_places_q7_q8_nhabe.csv` *(File mới: Danh mục POI & số nhà trích xuất từ OSM Overpass)*
  - `src/database/db_manager.py`
  - `src/database/pipeline_data_builder.py`
  - `src/database/osm_places_ingestor.py` *(Script mới nạp POI/Số nhà & FTS5)*
  - `data/provenance.json`
- **Checklist nhiệm vụ chi tiết:**
  - [ ] **1. Xây dựng bộ dữ liệu `data/raw/flood_observations.csv` (80 – 120 điểm/đoạn ngập thực tế giai đoạn 2022–2026):**
    - Tổng hợp đầy đủ các điểm ngập/đoạn ngập tại **Quận 7, Quận 8, Huyện Nhà Bè** từ báo cáo của Sở Xây dựng TP.HCM / HSDC (UDI Maps) và các bài báo chính thống.
    - Đảm bảo đủ các cột: `obs_id, road_name, segment_desc, district, lat, lon, impact_radius_m, typical_depth_cm, max_depth_cm, cause_type (RAIN/TIDE/COMPOUND), active_time_window, recorded_period, source_name, source_url`.
  - [ ] **2. Ánh xạ Dữ liệu Ngập & Cao độ DEM vào toàn bộ 45.761 cạnh trong `flood_route.db`:**
    - Sửa `src/database/pipeline_data_builder.py` và `db_manager.py`: Không để `risk_score = 0` và `elevation = 2.5` cho 45.761 cạnh nữa!
    - Dùng Spatial Join (theo khoảng cách từ tâm cạnh `routing_edges` đến các điểm trong `flood_observations.csv` + khoảng cách tới sông/kênh rạch + cao độ DEM FABDEM/Open-Meteo) để tính và lưu `elevation`, `sink_depth`, `risk_score` thực tế cho toàn bộ mạng lưới đường Q7, Q8, Nhà Bè.
  - [ ] **3. Tải & Nạp Dữ liệu Địa chỉ / Số nhà / POI từ Overpass API vào bảng `places`:**
    - Viết script gọi Overpass API lấy các điểm có `addr:housenumber`, `addr:street`, `name`, `amenity`, `shop`, `building` trong vùng Q7, Q8, Nhà Bè.
    - Tạo bảng `places` và bảng tìm kiếm nhanh `places_fts` (SQLite FTS5) trong `flood_route.db`.
  - [ ] **4. Cập nhật `data/provenance.json`:** Ghi rõ ngày lấy dữ liệu, số lượng bản ghi điểm ngập, nguồn DEM, nguồn lịch triều Phú An và giấy phép Open Data.

---

### 👤 3. NGUYỄN HOÀNG NHẬT — Core Engine, Định vị Số nhà & Thuật toán Đồ thị 3D

- **Nhánh Git:** `feat/nhat-3d-winding-and-geocoding`
- **Phạm vi file phụ trách:**
  - `src/deterministic/spatial_utils.py`
  - `src/ui/address_autocomplete.py`
  - `src/ui/charts.py` *(Hàm `_build_3d_terrain_surface_figure` và `build_ors_elevation_chart`)*
  - `src/deterministic/pathfinder.py`
- **Checklist nhiệm vụ chi tiết:**
  - [ ] **1. Sửa triệt để lỗi Định vị Số nhà (`src/deterministic/spatial_utils.py` & `src/ui/address_autocomplete.py`):**
    - Khi người dùng nhập địa chỉ có số nhà (VD: `"15 Trần Xuân Soạn"`, `"469 Nguyễn Hữu Thọ"`, `"854 Tạ Quang Bửu"`, `"281A Lê Văn Lương"`):
      - **Tầng 1:** Tra cứu khớp số nhà + tên đường trong bảng `places` / `CURATED_LANDMARKS`.
      - **Tầng 2 (Nội suy Tuyến tính Dọc Tuyến - Linear Referencing):** Nếu số nhà chưa có sẵn trong bảng `places`, ghép toàn bộ các đoạn `LINESTRING` của con đường đó theo thứ tự liên thông và **nội suy vị trí dọc theo chiều dài đường** dựa trên số nhà (ví dụ số nhà `15` nằm ở đầu tuyến, số nhà `400` nằm ở giữa tuyến, số nhà `900` nằm ở cuối tuyến), tuyệt đối không trả về cùng 1 tọa độ đầu đường cho mọi số nhà!
      - Trả thêm metadata độ tin cậy định vị (`exact_poi` / `exact_housenumber` / `interpolated_along_street` / `street_centroid`) để hiển thị minh bạch trên UI.
  - [ ] **2. Fix lại Đồ thị Địa hình 3D khi Đường đi Quanh co (`_build_3d_terrain_surface_figure` trong `src/ui/charts.py`):**
    - Xóa bỏ đoạn code sinh lưới Gaussian cố định và 2 đường thẳng song song `s_y = -110`, `f_y = 120`.
    - Dựng mặt địa hình 3D (`go.Surface`) dựa trên **tọa độ không gian thực `(X = Kinh độ đổi ra mét, Y = Vĩ độ đổi ra mét, Z = Cao độ mặt đất/đường m)`** bao phủ Bounding Box của 2 lộ trình $P_{\text{short}}$ và $P_{\text{safe}}$.
    - Tại những vị trí có đoạn ngập trên lộ trình hoặc điểm ngập lân cận, mặt địa hình `Z(X, Y)` hạ thấp đúng theo `elevation_m` / `sink_depth_m` thực của đoạn đường đó, và vẽ lớp mặt nước ngập trong suốt tại các vùng trũng `Z < water_surface_m`.
    - Vẽ đường 3D của $P_{\text{short}}$ (Đỏ) và $P_{\text{safe}}$ (Xanh lá) đi qua **đúng từng đỉnh khúc cua `(x_i, y_i, z_i)` thực tế của lộ trình**. Khi đường đi quanh co chữ S, chữ L hay qua cầu, đồ thị 3D sẽ uốn lượn đúng theo hình dáng thật của con đường đó!
  - [ ] **3. Nâng cấp Mặt cắt dọc 2D ORS (`build_ors_elevation_chart` trong `src/ui/charts.py`):**
    - Đánh dấu thêm các **mốc giao lộ / khúc rẽ quan trọng** dọc theo trục khoảng cách (X) để người dùng biết đoạn trũng lòng chảo nằm ở khúc cua nào hay đoạn đường nào.

---

### 👤 4. PHẠM THÀNH LÂM — Frontend & UI/UX Engineer

- **Nhánh Git:** `feat/lam-ui-sync-and-flood-explainer`
- **Phạm vi file phụ trách:**
  - `app.py`
  - `src/ui/maps.py`
  - `src/ui/liquid_glass_theme.py`
  - `assets/theme.css`
- **Checklist nhiệm vụ chi tiết:**
  - [ ] **1. Sửa lỗi "Danh bạ tuyến đường thay đổi nhưng trên Tab không thay đổi" (`app.py`):**
    - Trong khu vực `"Tra cứu danh bạ đường"`, bổ sung chế độ chọn nhanh và gắn callback `on_change`: khi người dùng chọn đường làm Điểm đi hoặc Điểm đến từ danh bạ (hoặc chọn từ gợi ý Autocomplete / Lộ trình mẫu), **cập nhật ngay lập tức** vào `st.session_state["origin_input"]` / `st.session_state["dest_input"]`, tự động kích hoạt tính lại lộ trình (`auto_recompute_route = True`) khi đã đủ 2 đầu mối và cập nhật luôn bản đồ + biểu đồ trên mọi Tab.
    - Đồng bộ tên tuyến đường đang xem giữa Tab 1 (Bản đồ), Tab 2 (Ô nhập đường Báo ngập cộng đồng) và Tab 3 (Tiêu đề Thủy văn & Địa hình 3D).
  - [ ] **2. Làm rõ cho người dùng hiểu về Dữ liệu Ngập ngay trên Giao diện (`app.py`, `src/ui/maps.py`, `src/ui/liquid_glass_theme.py`):**
    - Thêm lớp bật/tắt **"📍 Điểm ngập lịch sử có nguồn (80+ điểm)"** trên Bản đồ 2D Folium và 3D PyDeck. Khi người dùng rê chuột hoặc bấm vào điểm ngập, hiển thị thẻ thông tin rõ ràng:
      - *Tên đường & Đoạn ngập*
      - *Độ sâu ngập ghi nhận (cm) vs. Ngưỡng gầm xe*
      - *Nguyên nhân ngập: 🌧️ Do mưa lớn | 🌊 Do triều cường | ⚠️ Ngập kép*
      - *Khung thời gian & Giai đoạn ghi nhận (2022–2026)*
      - *Nguồn trích dẫn (Sở Xây dựng / UDI Maps / Báo chí)*
    - Thêm Khối / Hộp thông tin trực quan **"📖 Hồ sơ Dữ liệu Ngập & Cách Hệ thống Đánh giá Rủi ro"** trên Tab 1 & Tab 3: hiển thị rõ tổng số điểm ngập đang giám sát, phân bố theo Quận 7 / Quận 8 / Nhà Bè, và giải thích sự khác biệt giữa *Dữ liệu ngập lịch sử*, *Dự báo mưa thời gian thực Open-Meteo* và *Báo cáo ngập cộng đồng*.
  - [ ] **3. Hiển thị Ngân hàng 40+ Câu hỏi Gợi ý AI & Follow-up Chips trên Tab 2 (`app.py` & `src/ui/liquid_glass_theme.py`):**
    - Kết nối với module `src/ai/question_bank.py` của Huy để hiển thị bộ chọn **Câu hỏi gợi ý theo 6 chủ đề** ngay phía trên/dưới khung chat, cùng các nút bấm **Câu hỏi nối tiếp (Follow-up Chips)** sau mỗi câu trả lời của AI.

---

### 👤 5. PHAN ĐÌNH QUỐC — QA/Testing Lead, Schema & Kiểm chứng Thực chiến Đa trường hợp

- **Nhánh Git:** `test/quoc-comprehensive-qa-suite`
- **Phạm vi file phụ trách:**
  - `tests/test_geocoding_accuracy_150.py` *(File test mới: Kiểm thử 150 địa điểm & số nhà thực tế)*
  - `tests/test_ai_assistant_100_cases.py` *(File test mới: Kiểm thử 100+ kịch bản AI, Thời tiết, Giải thích dữ liệu ngập & Follow-up)*
  - `tests/test_3d_winding_and_ui_sync.py` *(File test mới: Kiểm thử đồ thị 3D đường quanh co & đồng bộ Tab/Danh bạ)*
  - `tests/test_data_provenance.py` *(File test mới: Kiểm tra tính minh bạch nguồn dữ liệu ngập)*
  - `src/schemas/pipeline_schemas.py` *(Cập nhật schema nếu cần thêm trường giải thích điểm ngập / follow-up questions)*
- **Checklist nhiệm vụ chi tiết:**
  - [ ] **1. Kiểm thử Định vị Chính xác trên 150 Địa điểm & Số nhà (`tests/test_geocoding_accuracy_150.py`):**
    - Tạo bộ test 150 địa chỉ đa dạng tại Quận 7, Quận 8, Nhà Bè:
      - 60 địa chỉ có số nhà cụ thể trên các trục đường lớn (VD: `15 Trần Xuân Soạn`, `350 Trần Xuân Soạn`, `800 Trần Xuân Soạn`, `19 Nguyễn Hữu Thọ`, `469 Nguyễn Hữu Thọ`, `180 Cao Lỗ`, `547 Tạ Quang Bửu`, `854 Tạ Quang Bửu`, `281A Lê Văn Lương`, `330 Nguyễn Bình`...).
      - 50 địa danh POI (trường đại học, bệnh viện, chợ, cầu, chung cư, trung tâm thương mại).
      - 40 biến thể gõ tắt, không dấu, sai chính tả nhẹ, kèm tên phường/quận.
    - **Điều kiện Pass bắt buộc:** 100% địa điểm phải trả về tọa độ nằm đúng trong ranh giới Quận/Huyện tương ứng; hai số nhà cách xa nhau trên cùng 1 con đường (VD: số `15` và số `800` Trần Xuân Soạn) bắt buộc phải có khoảng cách Haversine $> 300\text{m}$ (chứng minh không bị gom về 1 điểm đầu đường).
  - [ ] **2. Kiểm thử Chuyên sâu Trợ lý AI & Thời tiết trên 100+ Kịch bản (`tests/test_ai_assistant_100_cases.py`):**
    - Test đầy đủ các chức năng AI vừa nâng cấp:
      - Kiểm tra Ngân hàng câu hỏi gợi ý có đủ $\ge 40$ câu hỏi chi tiết thuộc 6 chủ đề và mọi câu hỏi trong ngân hàng khi gửi vào AI đều trả về kết quả hợp lệ 100%.
      - Kiểm tra sau mỗi lượt trả lời tìm đường / thời tiết / báo ngập, AI luôn trả kèm danh sách câu hỏi gợi ý tiếp theo (Follow-up questions).
      - Kiểm tra các câu hỏi về dữ liệu ngập (*"Có bao nhiêu điểm ngập ở Quận 7?"*, *"Đường Huỳnh Tấn Phát ngập do đâu, nguồn nào?"*) trả về đúng số liệu từ DB và giải thích rõ nguyên nhân.
      - Kiểm tra các câu hỏi Thời tiết (mưa, nhiệt độ, độ ẩm, gió, mã thời tiết) ở Quận 7, Quận 8, Nhà Bè trong cả 3 trạng thái: API sống, API lỗi/timeout, và chế độ Offline.
      - Kiểm tra hội thoại đa lượt liên tiếp (5–7 lượt đổi xe, đổi mức mưa, sửa điểm đi/đến, hỏi ngược lại).
  - [ ] **3. Kiểm thử Đồ thị 3D Đường quanh co & Đồng bộ Danh bạ UI (`tests/test_3d_winding_and_ui_sync.py`):**
    - Kiểm thử 30+ lộ trình có hình học gấp khúc/quanh co khác nhau: chứng minh hàm `_build_3d_terrain_surface_figure()` sinh ra quỹ đạo 3D `(X, Y, Z)` bám đúng hình học đường thật (tọa độ X và Y biến thiên theo cả kinh độ và vĩ độ thực, không còn là đường thẳng `Y = const`) và hai tuyến đường ở hai khu vực khác nhau phải có mặt lưới địa hình 3D khác nhau.
    - Kiểm thử logic đồng bộ khi chọn Danh bạ tuyến đường thì state Điểm đi / Điểm đến và kết quả lộ trình trên Tab thay đổi ngay lập tức.

---

## 📅 4. QUY TRÌNH NGHIỆM THU & MERGE CODE

1. **Thứ tự phối hợp:**
   - **Bước 1 (Song song ngay lập tức):**
     - **Hải** tạo `flood_observations.csv` + nạp `places` & DEM vào `flood_route.db`.
     - **Nhật** code thuật toán nội suy số nhà dọc tuyến + đồ thị 3D theo tọa độ thực cho đường quanh co.
     - **Huy** code Ngân hàng 40+ câu hỏi AI, Follow-up Chips, AI giải thích dữ liệu ngập & thời tiết.
     - **Lâm** sửa lỗi đồng bộ Danh bạ tuyến đường trên Tab + thiết kế Panel/Popup giải thích dữ liệu ngập.
     - **Quốc** viết bộ khung 150 test định vị + 100 test AI/Thời tiết + 30 test đồ thị 3D.
   - **Bước 2 (Ghép nối & Kiểm thử tổng thể):**
     - Mọi thành viên chạy lệnh kiểm tra trước khi mở Pull Request:
       ```bash
       pytest -v
       python scripts/kiem_tra_truoc_khi_pr.py
       ```
     - **Gia Huy** & **Đình Quốc** chạy toàn bộ bộ test mới + test trực tiếp trên giao diện `streamlit run app.py` để nghiệm thu từng mục trong biên bản ngày 20/11 trước khi merge vào `main`.
