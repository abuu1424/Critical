# BÁO CÁO TỔNG HỢP CHỨC NĂNG & THUẬT TOÁN — NGUYỄN HOÀNG NHẬT (25127445)

- **Đồ án:** Flood-Aware Route Assistant (`CSC10014` — Tư duy Tính toán, FIT - HCMUS)
- **Vai trò chính:** Core Routing Engine, Thuật toán Cắt cạnh & Đồ thị, Định vị Đa tầng (`src/deterministic/`), trực quan hóa 3D DEM & đồng bộ thủy văn, và tích hợp Hugging Face Inference API (Lab 08)
- **Tài khoản GitHub:** `NguyenHoangNhat-ProMax`
- **Cập nhật đến ngày:** `05/12/2026` (trên nền `origin/main` `8296200`)

---

## 1. Tổng quan vai trò & Nguyên tắc thiết kế

Theo phân công kiến trúc **7 bước tách bạch** (`REQUEST → UNDERSTAND → ROUTE → COMPUTE → REASON → VERIFY → RESPOND`) và quy chuẩn `Agent.md`:

- Toàn bộ các hàm tính toán trong `src/deterministic/` tuân thủ **100% tất định (Deterministic)**: cùng đầu vào (tọa độ, mưa, mực triều, loại xe) luôn cho ra một kết quả định tuyến và trọng số cố định, không phụ thuộc LLM, hoàn toàn kiểm thử tự động được bằng `pytest`.
- Quy mô mạng lưới đồ thị chi tiết phục vụ khu vực **Quận 7 – Quận 8 – Huyện Nhà Bè** (`data/processed/flood_route.db`):
  - `8.620` tuyến đường (`road_master`)
  - `28.455` nút giao thông & nút nội suy (`routing_nodes`)
  - `45.761` tiểu đoạn có hướng (`routing_edges`)
  - `2.496` giờ lịch triều Phú An (`tide_schedule`: `20/10/2026 – 31/01/2027`)
  - `100` điểm ngập lịch sử (`flood_observations`) và `20.218` bản ghi địa danh/số nhà (`places`)

---

## 2. Lộ trình phát triển theo từng giai đoạn (Git History & Pull Requests)

| Giai đoạn | Thời gian | PR / Commit tiêu biểu | Nội dung chính |
| :--- | :--- | :--- | :--- |
| **1. Nền tảng cắt cạnh & rốn trũng** | `27–30/10` | `PR #1` (`c2b55f0`, `389f77a`) | Xây `EdgeSplitter` cắt cạnh OSM `> 100 m` thành tiểu đoạn `50–100 m`, gán nút giả âm (`-1, -2, ...`), chống trùng `sub_edge_id`, tính độ trũng cục bộ `Δh`. |
| **2. Lõi tìm đường 2 tuyến & Tỉa cạnh** | `30/10 – 04/11` | `PR #16` (`b46a0c2`, `23fddea`, `3ac6ad7`) | Cài đặt `FloodAwarePathfinder` tìm song song $P_{\text{short}}$ & $P_{\text{safe}}$, lọc cạnh vượt gầm xe bằng `nx.subgraph_view` $O(1)$, hạ cấp `RELAXED_FALLBACK`, đo latency `< 50 ms`. |
| **3. Tối ưu RAM, API & Thủy văn tổng hợp** | `10/11` | `PR #23` (`8a3bc7a`, `9c05b21`) | Nén thuộc tính đồ thị (`prune_bloated_graph_attributes`, `optimize_graph_memory`), đóng gói `RoutingEngineConfig` / `route()`, thêm công thức thủy văn (`w_rain=0.60`, `w_tide=0.40`, camber `0.10m`) & Largest SCC. |
| **4. Hiệu chỉnh Pareto 27 phép thử & 5 Pattern CT** | `17/11` | `PR #38` (`d31ea78`) | Chuẩn hóa vòng lặp 27 phép thử `(β, γ_scale)` giữ `% detour ≤ 50%` với 3 trạng thái đầu ra; tối ưu cache `passable_cache`/`edge_fast_factors`; gắn đủ 5 nhãn Mẫu Tư duy Tính toán (`A1–A3`, `B1–B2`). |
| **5. Đại tu Snap-to-Edge, Bidirectional A\*, Geocoding & 3D DEM** | `22/11` | `7ef4a2d`, `431b658`, `be1f506`, `f237bae`, `fa2b2ce`, `4f137d6` | Dùng `shapely.STRtree` + `_QueryOverlayGraph` cắt cạnh động không sao chép đồ thị; lọc làn đại lộ đôi `> 28 m` & nối U-turn RMIT; nâng cấp Bidirectional A\* + Corridor Subgraph; định vị số nhà PCA 2D + ArcGIS fallback; dựng 3D DEM đường cong thật `(East_m, North_m)`. |
| **6. Sửa lỗi bản đồ, lịch triều, Open-Meteo & `raw_node_ids`** | `26/11` | `PR #79` (`80b1145`, `b87f001`) | Siết edge-case pathfinder & `raw_node_ids`; mở rộng lịch triều lên `2.496` giờ; sửa parser datetime Open-Meteo; sửa ngập giả và đồng bộ thủy văn trên cả 2D Folium, 3D PyDeck, mặt cắt ORS & DEM 3D. |
| **7. Tối ưu Geocoding đường mang số, khóa Quận & Rooftop Google** | `29/11` | `PR #92` (`298626c`) | Tách chuẩn đường mang số + chữ (`22F Đường Số 4F`, `45 Đường số 15`); thêm alias hai chiều; chặn trần dốc ngoại suy `8,0 m/số nhà`; khóa lọc `DISTRICT_BOUNDS`; ưu tiên nâng cấp rooftop Google Maps `<= 2.500 m`. |
| **8. Phân tích báo cáo ngập Hugging Face (Lab 08)** | `02/12` | `PR #97` (`8d9d3a0`, `bc4370c`) | Xây `HuggingFaceCommunityService` (`src/ai/hf_inference_service.py`) phân tích sắc thái, phân loại chủ đề zero-shot, tóm tắt báo cáo cộng đồng Tab 2 kèm HTTP 429 retry, kiểm tra rò rỉ `HF_TOKEN` và Offline Fallback. |

---

## 3. Chi tiết kỹ thuật từng nhóm chức năng

### 3.1. Cắt nhỏ cạnh đồ thị & Phát hiện rốn trũng cục bộ (`src/deterministic/edge_splitter.py`)
- **Cắt cạnh theo đường cong thật (`EdgeSplitter.subdivide_graph`):**
  - Mọi cạnh OSM có chiều dài `> 100 m` được chia thành các tiểu đoạn `50–100 m` bằng `shapely.ops.substring` và `LineString.interpolate` dọc theo hình học `WKT` thật (không cắt đường thẳng nối 2 đầu).
  - Mỗi nút trung gian sinh mới mang ID âm (`-1, -2, ...`), đi kèm `SubEdgeInfo` có `unique_id = (u, v, key, seg_index)` tránh trùng khóa khi hai con đường chia sẻ cùng `osmid`.
- **Phát hiện hố trũng cục bộ (`compute_relative_sink_depth` — Mẫu `A2`):**
  - Nội suy tuyến tính cao độ tham chiếu giữa hai đầu giao lộ theo tỷ lệ vị trí `fraction ∈ [0, 1]`: `h_ref = h_u + (h_v - h_u) * fraction`, rồi tính `Δh = max(0.0, round(h_ref - h_segment, 3))`.
  - Nhờ so với mặt dốc nối hai giao lộ, một con đường dốc đều không bị hiểu nhầm là hố trũng (`Δh = 0`, rủi ro nền `0,05`). Khi `Δh > 0`, rủi ro chuẩn hóa $R = \min(1{,}0,\; \max(0{,}05,\; \text{round}(\Delta h / 1{,}50,\; 2)))$.
- **Tối ưu RAM (`prune_bloated_graph_attributes`):** Loại bỏ các khóa thuộc tính OSM cồng kềnh không dùng cho tìm đường, giữ bộ nhớ đồ thị gọn nhẹ.

### 3.2. Định tuyến tránh ngập, Tỉa cạnh gầm xe & Bidirectional A\* (`src/deterministic/pathfinder.py`)
- **Mô hình độ sâu & Trọng số phạt (Mẫu `A1`, `A3`):**
  - Ước lượng độ sâu ngập từng tiểu đoạn (`estimate_edge_water_depth_m`): ưu tiên số đo thực `water_depth_m` nếu có; ngược lại tính theo công thức:
    $$\text{depth} = \max\big(0,\; \text{sink\_depth} \times 0{,}25 \times \gamma + \max(0,\; (\text{tide} - 1{,}35) \times 0{,}5)\big)$$
    với $\gamma \in \{0{,}0;\; 0{,}5;\; 1{,}0;\; 2{,}0\}$ (`RAIN_GAMMA_MAP`) cho 4 mức mưa `NONE / LIGHT / MEDIUM / HEAVY` và ngưỡng tràn triều `1,35 m` (mốc Hòn Dấu).
  - Trọng số cạnh có hướng (`_compute_edge_weight` & `compute_flood_penalty_weight`):
    $$W = L \times \big(1 + \gamma_{\text{eff}} \times \min(4{,}0,\; \beta \times R) \times \text{vehicle\_factor}\big)$$
    với $\beta = 4{,}5$, chặn trần `+400%` (`min(4.0, ...)`), kèm `vehicle_factor` (`1.0` đến `3.0` khi buộc đi qua vùng sâu hơn gầm xe) và `clearance_scale` giảm phạt mềm cho xe gầm cao (`25 cm` / `45 cm`) khi nước vẫn dưới ngưỡng an toàn.
- **Tỉa cạnh gầm xe & Hạ cấp an toàn (`get_pruned_graph_view`):**
  - Lọc bằng `nx.subgraph_view` $O(1)$ theo 3 ngưỡng gầm xe `VehicleType`: `SCOOTER = 0,15 m`, `MOTORBIKE = 0,25 m`, `CAR = 0,45 m`.
  - Khi đồ thị tỉa chặt (`STRICT_PRUNED`) làm đứt kết nối, tự động chuyển sang tầng `RELAXED_FALLBACK` để dẫn đường ít ngập nhất kèm cảnh báo minh bạch.
- **Tìm đường hiệu năng cao (`_bidirectional_astar_flood` & Corridor Clipping):**
  - Cắt đồ thị hành lang (`_build_corridor_subgraph_view`) theo biên đệm `max(1200.0 m, 0.40 * haversine)` và tự mở rộng toàn đồ thị nếu hành lang bị cụt.
  - Chạy **Bidirectional A\*** với hàm heuristic Haversine admissible (`ASTAR_HEURISTIC_SCALE = 0.98`) và phạt rẽ (`_compute_turn_penalty`) để tìm đồng thời cặp tuyến $P_{\text{short}}$ & $P_{\text{safe}}$, đồng thời dựng chỉ dẫn từng chặng (`_build_turn_by_turn_instructions`) và mặt cắt chi tiết (`_build_path_profile`).

### 3.3. Hiệu chỉnh Pareto 27 phép thử & 5 Mẫu Tư duy Tính toán (`calibrate_beta_and_gamma`)
- Triển khai **Mẫu `B1` (`Detour tolerance`):** Khi tuyến an toàn vượt ngưỡng đi vòng mặc định `MAX_DETOUR_OVERHEAD_RATIO = 0.5` (`+50%`), thuật toán quét lưới **7 mức `β`** `(4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5)` × **4 mức `γ_scale`** `(1.0, 0.75, 0.5, 0.3)` (trừ cặp gốc `(4.5, 1.0)` = đúng **`27` phép thử**) nhờ bảng cache tiền tính toán `edge_fast_factors`.
- Trả chuẩn 3 trạng thái: `OPTIMAL_WITHIN_BOUND`, `CALIBRATED_WITHIN_BOUND`, `SAFETY_PRIORITIZED_OVER_BOUND`.

### 3.4. Snap-to-Edge STRtree, Dynamic Virtual Splitting & Làn đại lộ đôi
- Dùng `shapely.STRtree` (`_rebuild_edge_spatial_index`) tìm Top-4 cạnh ứng viên trong bán kính `SNAP_MAX_RADIUS_M = 80.0 m`.
- Thực hiện cắt cạnh ảo thời gian truy vấn (`split_edge_at_point`, `_build_snap_overlay`) thông qua các lớp phủ zero-copy `_QueryOverlayGraph`, `_OverlayNodeMap`, `_OverlayAdjMap`, `_MergedNbrMap` — **không làm biến đổi `self.graph` dùng chung** và giữ nguyên thuộc tính kiểm chứng (`sub_edge_id`, `risk_score`, `water_depth_m`, `sink_depth_m`) cho `RouteVerifier`.
- **Chống snap nhầm làn đối diện:** Lọc bỏ cạnh một chiều đối diện nằm cách dải phân cách/kênh rạch `> 28 m` khi điểm đích nằm sát một làn đường (`≤ 15 m`), bổ sung quay đầu (U-turn) & nhập làn song hành khu ĐH RMIT, và chỉ mục Largest SCC giữ thông tuyến một chiều.

### 3.5. Định vị đa tầng (`src/deterministic/spatial_utils.py` & `src/ui/address_autocomplete.py`)
- Thiết kế lớp `GeocodeResult` kèm 4 tầng tin cậy (`exact_poi` → `exact_housenumber` → `interpolated_along_street` → `street_centroid`) và tích hợp vào `AddressAutocompleteService`.
- **Tách địa chỉ & nội suy dọc tim đường thật:**
  - `extract_house_number_and_street()` tách số nhà, hẻm, quận và bảo toàn tên đường mang số (`Đường số 7`, `Đường Số 4F`, `Đường số 15`, `Đường số 17`) lẫn họ `"Dương"` (`4 Dương Quang Đông`).
  - `_get_road_backbone_and_anchors()` & `_interpolate_along_road_backbone()`: dựng trục liên thông từ `routing_edges` bằng PCA 2D, thu thập neo từ hẻm SQLite + `places` + `KNOWN_HOUSE_NUMBER_ADDRESSES`, lọc chuỗi neo đồng biến (`_select_monotone_anchors` theo quy hoạch động LIS + cache chẵn/lẻ `_SQLITE_PARITY_ANCHORS_CACHE`), giới hạn trần độ dốc ngoại suy `8,0 m/số nhà`.
- **Khóa Quận & Nâng cấp trực tuyến an toàn (`PR #92`):**
  - `_numbered_street_aliases()` khớp chéo hai chiều `"duong so <code>"` ↔ `"duong <code>"` / `"<code>"`.
  - `_in_district_bounds()` và `_backbone_midpoint_in_district()` khóa tra cứu fallback SQLite đúng khung `DISTRICT_BOUNDS[district_hint]`.
  - `geocode_with_metadata()`: nhận thẳng tọa độ GPS (`parse_coordinates`), ưu tiên kết quả offline tin cậy (`exact_poi` / `exact_housenumber`), và nâng cấp kết quả ước lượng qua Google Maps `ROOFTOP` (`GoogleMapsService.geocode_verified_house_number`) hoặc Nominatim/ArcGIS khi nằm trong bán kính hợp lệ `_accept_online <= 2.500 m`.

### 3.6. Trực quan hóa 3D DEM đường cong thật & Đồng bộ thủy văn (`src/ui/`)
- **[charts.py](file:///e:/ProjectCT/Critical/src/ui/charts.py):** Nâng cấp `_build_3d_terrain_surface_figure()` chiếu tọa độ `(lat, lon)` sang hệ mét phẳng `(East_m, North_m)` gốc `(0, 0)` để lộ trình 3D uốn theo đúng đường cong địa hình, đồng bộ `resolve_route_hydrology()` và `profile_point_water_depths_m()` giữa mặt cắt ORS & DEM 3D.
- **[maps.py](file:///e:/ProjectCT/Critical/src/ui/maps.py), [hydrology_page.py](file:///e:/ProjectCT/Critical/src/ui/hydrology_page.py), [map_page.py](file:///e:/ProjectCT/Critical/src/ui/map_page.py), [route_depth.py](file:///e:/ProjectCT/Critical/src/ui/route_depth.py), [open_meteo_rain.py](file:///e:/ProjectCT/Critical/src/database/open_meteo_rain.py):** Đồng bộ dữ liệu thủy văn trên 2D Folium, 3D PyDeck, ORS & DEM 3D, mở rộng bảng lịch triều `2.496` giờ và sửa parse datetime dự báo mưa Open-Meteo.

### 3.7. Dịch vụ Hugging Face Inference API cho Tab 2 (`src/ai/hf_inference_service.py` — Lab 08 / `PR #97`)
- Xây dựng `HuggingFaceCommunityService` dùng `huggingface_hub.InferenceClient` kèm fallback HTTP REST (`query_http_api`), hỗ trợ 3 tác vụ NLP cho báo cáo ngập cộng đồng:
  1. Phân tích sắc thái & mức độ khẩn cấp (`tabularisai/multilingual-sentiment-analysis`)
  2. Phân loại chủ đề ngập zero-shot (`facebook/bart-large-mnli`)
  3. Tổng hợp & tóm tắt hàng loạt báo cáo (`facebook/bart-large-cnn`, `analyze_batch_reports`)
- Trang bị xử lý HTTP `429` retry/backoff, kiểm tra rò rỉ khóa bí mật (`contains_secret_leak` cho `HF_TOKEN`), và **Offline Fallback** tất định khi thiếu token / mất mạng; nhúng trực tiếp vào **Tab 2** ([ai_report_page.py](file:///e:/ProjectCT/Critical/src/ui/ai_report_page.py)).

---

## 4. Danh mục tệp mã nguồn & kiểm thử chính

| Nhóm module | Tệp tiêu biểu |
| :--- | :--- |
| **Lõi cắt cạnh & Định tuyến** | `src/deterministic/edge_splitter.py`, `src/deterministic/pathfinder.py` |
| **Định vị đa tầng & Autocomplete** | `src/deterministic/spatial_utils.py`, `src/ui/address_autocomplete.py` |
| **Trực quan hóa 2D/3D & Thủy văn** | `src/ui/charts.py`, `src/ui/maps.py`, `src/ui/map_page.py`, `src/ui/hydrology_page.py`, `src/ui/route_depth.py`, `src/database/open_meteo_rain.py` |
| **Hugging Face Inference API (Lab 08)** | `src/ai/hf_inference_service.py`, `src/ui/ai_report_page.py`, `.env.example`, `requirements.txt` |
| **Bộ kiểm thử tự động (`pytest`)** | `tests/test_edge_splitter.py`, `tests/test_pathfinder.py`, `tests/test_snap_edge_and_astar.py`, `tests/test_nhat_big_update.py`, `tests/test_geocoding_accuracy_150.py`, `tests/test_phase5_edge_splitter.py`, `tests/test_phase5_spatial_router.py`, `tests/test_lab08_huggingface.py`, `tests/test_ui_3d_route.py` |

---

## 5. Kết quả kiểm thử & kiểm chứng đã xác minh

1. **Ruff check (`exit 0`):** `All checks passed!` trên toàn bộ các tệp thuộc `src/deterministic/`, module UI liên quan, `src/ai/hf_inference_service.py`, `src/ui/ai_report_page.py` và các file test của Nhật.
2. **Nhóm 14 bộ kiểm thử của Nhật trên `origin/main` (`8296200`, gồm PR #97 Lab 08):**
   - `test_edge_splitter.py`, `test_pathfinder.py`, `test_snap_edge_and_astar.py`, `test_nhat_big_update.py`, `test_geocoding_accuracy_150.py`, `test_phase5_edge_splitter.py`, `test_phase5_spatial_router.py`, `test_router.py`, `test_database.py`, `test_live_rain.py`, `test_lab08_huggingface.py`, `test_ui_3d_route.py`, `test_i18n_ui.py`, `test_flood_overview.py` → **`392 passed in 46.55s` (`0 failed`)**.
3. **Đo độ phủ mã nguồn (`src/deterministic/` trên nhánh báo cáo):**
   - Chạy `pytest tests` với `--ignore=tests/test_lam_on_dinh_demo.py --ignore=tests/test_3d_winding_and_ui_sync.py` *(2 file AppTest dùng `st.components.v2` yêu cầu `streamlit>=1.67.0`, trong khi máy chạy Anaconda `1.51.0`)* và `--deselect` 3 bài đo thời gian: **`1.288 passed`** (`0 failed`).
   - Coverage `src/deterministic`: **line `88,36%`** *(ngưỡng CI `> 85%`)*, **branch `80,44%`** *(ngưỡng CI `>= 80%`)* — đạt `check_deterministic_coverage.py` (`exit 0`).
4. **3 bài benchmark tốc độ (không coverage overhead):** **`3 passed in 1.36s` (`exit 0`)**.
5. **Demo Pipeline thực tế (`python demo_full_pipeline.py`):** Tuyến *Lotte Mart Q7 → ĐH Tôn Đức Thắng* (Mưa lớn) chạy trong **`2.2 ms`** (`850.0 m` vs `1250.0 m`, giảm **`94.1%`** rủi ro ngập, `is_valid: True`).
