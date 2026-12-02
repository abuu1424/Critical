# 📖 SỔ TAY TRẢ LỜI TIỂU TIẾT & BẢNG GIẢI MÃ THAM SỐ (32 SLIDES + LIVE DEMO)

**Đề tài:** Flood-Aware Route Assistant *(Trợ lý Tìm đường Tránh ngập 3D Nam Sài Gòn)*  
**Bộ slide đối chiếu:** [Group1.pdf](file:///Users/phangiahuy290407gmail.com/Desktop/%C4%90%E1%BB%93%20%C3%A1n%20TDTT/Critical/docs/Group1.pdf) *(32 slides)*  
**Mục tiêu:** Khi thầy hỏi bất kỳ con số, tham số hay câu chữ nào trên slide — *"Số này ở đâu ra?", "Tại sao chọn mức này?", "Trong code nằm ở file nào, hàm nào chạy ra sao?"* — trả lời ngay gọn, đúng sự thật code.

---

## 🧩 PHẦN 0: BẢNG TRA NHANH TẤT CẢ THAM SỐ (NGUỒN GỐC · FILE CODE · CÁCH CHẠY)

| Tham số / Hằng số | Giá trị | **Tại sao lại có / Nguồn gốc con số?** | **File & Ký hiệu trong Code** | **Chạy thực tế như thế nào?** |
| :--- | :--- | :--- | :--- | :--- |
| **`safe_clearance_m`** *(ngưỡng gầm xe)* | **`15 / 25 / 45 cm`** (`0.15 / 0.25 / 0.45 m`) | Giả định kỹ thuật thực tế: ống hút gió/CVT xe tay ga thấp (~`15 cm`), cổ pô/ống thở xe số cao hơn (`25 cm`), gầm ô tô con phổ thông (`45 cm`). | `src/schemas/pipeline_schemas.py` → `VehicleType.safe_clearance_m` | Ở Bước Prune (`pathfinder.py:1525`), đoạn nào có `water_depth_m > safe_clearance_m` bị ẩn khỏi đồ thị bằng `subgraph_view` (`O(1)` bộ nhớ). |
| **`gamma` ($\gamma$)** *(hệ số mưa)* | **`0.0 · 0.5 · 1.0 · 2.0`** | Trọng số khuếch đại độ ngập theo `4` cấp mưa (`NONE, LIGHT, MEDIUM, HEAVY`). Ánh xạ từ mm/h Open-Meteo (`0 / <2.5 / <7.5 / ≥7.5 mm/h`) hoặc từ khóa tiếng Việt. | `src/schemas/pipeline_schemas.py` → `RainLevel`; `src/deterministic/rain_mapping.py` → `rain_level_for_mm_h`, `explicit_rain_level`; `src/deterministic/pathfinder.py:450` | Nhân thẳng vào độ sâu mưa (`0.25 * γ * sink`) và phạt trọng số `W`. Nếu `tide > 1.35 m` dù trời tạnh, code nâng `base_gamma = max(gamma, 0.5)` (`pathfinder.py:1661`) để triều cường vẫn kích hoạt né trũng. |
| **`beta` ($\beta^*$)** *(giá của rủi ro)* | **`4.5`** (`450%`) | Chọn từ **thực nghiệm quét lưới `0.0 → 10.0`** trên `100` chuyến (`evaluation/parameter_study.py` → `evaluation/results/beta_sweep.csv`): ở $\beta = 4.5$, mức giảm rủi ro **đạt đỉnh `40.79%`** rồi đi ngang (bão hòa), không giảm thêm nếu tăng $\beta$. | `src/deterministic/pathfinder.py` → `DEFAULT_BETA_PENALTY = 4.5`; kiểm chứng ở `evaluation/parameter_study.py` | Nhân với rủi ro `R` trong Pass 2 (`W = L * (1 + γ * min(4, β*R) * vehicle_factor)`). Nếu làm tuyến vòng `> 50%`, tự hạ dần về `0.5`. |
| **Chốt chặn `min(4, β × R)`** | Tối đa **`4.0`** (`+400%`) | Chặn nổ trọng số: vì `β = 4.5` và `R ≤ 1.0`, không chốt trần kết hợp thêm `γ = 2` và `vehicle_factor = 3` sẽ nhân chiều dài lên `~28×`, đẩy đường vòng phi thực tế. | `src/deterministic/pathfinder.py` → `compute_flood_penalty_weight` (dòng `441`) | Mọi cạnh dù $R = 1,0$ cũng chỉ chịu phần phạt rủi ro cơ sở tối đa `+400%` trước khi nhân `γ` và `vehicle_factor`. |
| **`vehicle_factor`** | **`1.0` đến `3.0`** | Bình thường cạnh ngập sâu bị Prune cắt bỏ nên `= 1.0`. Khi buộc chạy **`RELAXED_FALLBACK`** (giữ lại đoạn ngập để không đứt mạng), cần phạt lũy tiến nặng các đoạn vượt gầm xe. | `src/deterministic/pathfinder.py` → `_compute_edge_weight` (dòng `1649–1659`) | Nếu `depth ≤ C_v`: `vehicle_factor = 1.0` (xe gầm cao `25/45 cm` được nhân thêm hệ số giảm nhẹ `clearance_scale`). Nếu `depth > C_v`: `vehicle_factor = 1.0 + min(2.0, (depth/C_v - 1.0) * 0.5)`. |
| **`max_detour_ratio` & `27` lần thử** | **`≤ 50%`** (`0.50`) & **`27`** cặp | `50%` là giả định biên chấp nhận đi vòng (*Pattern B1*). Lưới hiệu chỉnh gồm **`7` mức $\beta$** `(4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5)` × **`4` mức $\gamma_{\text{scale}}$** `(1.0, 0.75, 0.5, 0.3)` = `28` tổ hợp; trừ tổ hợp gốc `(4.5, 1.0)` còn đúng **`27` phép thử**. | `src/deterministic/pathfinder.py:459-464` & `calibrate_beta_and_gamma` (dòng `2293–2489`) | Sau Pass 2, nếu `(L_safe - L_short)/L_short ≤ 0.50` thì trả ngay (`OPTIMAL_WITHIN_BOUND`). Nếu `> 0.50`, quét hết 27 cặp lấy nghiệm rủi ro thấp nhất mà `≤ 50%` (`CALIBRATED_WITHIN_BOUND`), hoặc giữ an toàn kèm cảnh báo (`SAFETY_PRIORITIZED_OVER_BOUND`). |
| **`50–100 m` cắt đoạn** | `max = 100 m`, `target = 75 m` | Độ phân giải ảnh vệ tinh FABDEM/Copernicus là **`30 m × 30 m`**. Cắt `50–100 m` khớp **`2–3` ô DEM** (đủ bắt rốn trũng `~80 m` mà không nội suy ảo như `10 m`), cho tổng `45.761` tiểu đoạn chạy dưới `50 ms`. | `src/deterministic/edge_splitter.py` → `EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)` | Cắt 1 lần lúc tiền xử lý dọc theo hình học cong `LineString` WKT bằng `shapely.ops.substring`, lưu vào bảng `routing_edges` SQLite. |
| **Hệ số `0.25` và `0.5` trong `depth`** | `0.25 × γ × sink` & `0.5 × (tide - 1.35)` | **Tham số ước lượng mô hình** *(model estimate, không giải thủy lực cống SWMM)*: mưa vừa ($\gamma = 1$) đọng `25%` hố trũng (`γ = 2` tối đa `50%`); phần triều vượt ngưỡng tràn chỉ dâng `50%` lên mặt phố do đê/cống hãm bớt. | `src/deterministic/route_verifier.py:31` → `estimate_water_depth`; `src/deterministic/pathfinder.py:1518` → `estimate_edge_water_depth_m` | Lúc kiểm tra ngập, nếu cạnh đã có `water_depth_m` đo/báo trực tiếp thì dùng thẳng; chưa có thì tính bằng công thức trên. |
| **Ngưỡng triều `1.35 m` vs `1.40 m`** | **`1.35 m`** (kích hoạt) / **`1.40 m`** (BĐ I) | Theo chuẩn PCTT&TKCN TP.HCM, **`1,40 m`** Hòn Dấu là Báo động I (`1.50` BĐ II, `1.60` BĐ III, `≥ 1.70` Trên BĐ III). Tuy nhiên các hẻm/đường ven rạch Q7–Q8–Nhà Bè bắt đầu nước tràn mép từ **`1,35 m`**. | `src/database/tide_lookup.py` → `classify_warning_level`; `pathfinder.py:315, 1517` | Dưới `1,35 m`, triều đóng góp `0 cm` (`max(0, ...)`). Khi `tide > 1.35 m`, cộng `(tide - 1.35) * 0.5` mét vào độ sâu. |
| **Hệ số bù trắc địa `C`** | **`-0.18 m`** (`Z = H - 0.18`) | Trạm Phú An đo theo **mốc Hải văn Hòn Dấu**, còn địa hình DEM vệ tinh dùng mặt chuẩn toàn cầu **Geoid EGM2008** (cao hơn mốc Hòn Dấu `~18 cm` ở Nam Bộ). Không trừ `-0.18` sẽ đánh giá triều cao ảo `18 cm`. | `src/database/tide_lookup.py:32` → `HON_DAU_TO_EGM2008_OFFSET = -0.18` | Dùng để quy đổi cột `muc_nuoc_egm2008` trong bảng `tide_schedule` so với cao độ DEM (đặc biệt trên biểu đồ mặt cắt & Tab 3). *(Lưu ý: `estimate_water_depth` so trực tiếp với `1,35 m` Hòn Dấu nên không trừ trùng 2 lần).* |
| **Lịch triều `2.496` giờ** | `768` giờ CSV → `2.496` giờ DB (`104` ngày) | Bảng CSV gốc `768` giờ (`32` ngày: `20/10–20/11/2026`, hơn 1 chu kỳ Mặt Trăng `29,5` ngày). Nhóm chạy script nối thêm giờ triều mô phỏng bằng công thức bán nhật triều tới `31/01/2027` (`2.496` giờ) để demo ngày bảo vệ không bị hụt lịch. | `data/raw/tide_forecast_phu_an.csv`; `scripts/mo_rong_lich_trieu.py`; `src/database/tide_lookup.py` | Bảng `tide_schedule` được sắp xếp theo `thoi_diem`; hàm tra dùng `bisect_left` (`O(log N)`, `~11–12` bước) và nội suy tuyến tính phút lẻ. |
| **EWMA `alpha` ($\alpha$)** | **`0.35`** | Kiểm tra độ nhạy ở `evaluation/results/alpha_sensitivity.csv`: `α = 0,35` ưu tiên `65%` trạng thái nền cũ (không nhảy dựng vì 1 tin đồn) nhưng chỉ cần `3` báo cáo hợp lệ (`40 cm`) đã đẩy mực ước lượng từ `5 cm → 30,39 cm`, vượt hẳn ngưỡng xe ga & xe số. | `src/database/db_manager.py:1036`; `src/orchestrator/pipeline_orchestrator.py:96`; `evaluation/parameter_study.py` | Áp công thức `new_h_e = 0.65 * prev + 0.35 * crowd_h_e` cập nhật `historical_flood_score` & `risk_score` của đoạn đường trong SQLite và RAM. |
| **Đồng thuận cộng đồng & `STRtree`** | **`≥ 3` báo cáo / `60` phút**, bán kính **`≤ 60 m`** | Chống tin nhiễu/tin giả đơn lẻ; `60 m` khớp nửa bề rộng/sai số GPS đô thị trên tiểu đoạn `50–100 m` để không gán nhầm sang đường song song. | `src/database/db_manager.py:1070-1177`; `src/database/report_locator.py:27` (`MAX_REPORT_DISTANCE_M = 60.0`) | Không có GPS/số nhà → lưu `unlocated` (`routing_eligible = False`). Có tọa độ → `STRtree.nearest()` khớp `sub_edge_id` trong `≤ 60 m`; đủ 3 tin giống nhau trong 60 phút mới cập nhật EWMA. |

---

## 🔍 PHẦN 0B: RÀ SOÁT CODE VS SLIDE — NHỮNG ĐIỂM CẦN NẮM ĐỂ TRẢ LỜI TRUNG THỰC

Nếu thầy mở trực tiếp code hoặc thư mục `evaluation/` để đối chiếu với slide, đây là **5 điểm chênh nhỏ cần giải thích mượt**:

1. **Slide ghi Dijkstra, nhưng trong `src/deterministic/pathfinder.py` có `astar_path` / `_bidirectional_astar_flood`:**
   - **Giải thích:** Thuật toán gốc thiết kế dựa trên **Dijkstra** (`h = 0`, trọng số dương, biết toàn đồ thị). Khi chạy trên đồ thị lớn `28.455` đỉnh, code kích hoạt **Bidirectional A\*** với hàm heuristic là khoảng cách đường chim bay **Haversine**. Vì mọi trọng số phạt ngập luôn thỏa $W(s) \ge L(s) > 0$, khoảng cách Haversine luôn là **chặn dưới chấp nhận được (*admissible lower bound*)** `h ≤ L ≤ W` → về toán học, A\* trả về **chính xác 100% cùng nghiệm tối ưu toàn cục** như Dijkstra nhưng duyệt ít nút hơn hẳn.
2. **Slide 27 ghi `100` trips trên đồ thị đầy đủ `(28.455 đỉnh, 45.761 đoạn, 8.620 đường)` vs `evaluation/benchmark_runner.py`:**
   - **Sự thật trong repo:** Đồ thị chi tiết SQLite đúng có **`28.455` đỉnh, `45.761` tiểu đoạn, `8.620` đường** (`flood_route.db`, đo hiệu năng lưu trữ ở `evaluation/db_1n_benchmark_results.json`). Còn script `evaluation/benchmark_runner.py` & `evaluation/parameter_study.py` chạy `100` cặp qua lại giữa các nút hành lang (`OSM_CORRIDOR_NODES`, sau cắt cạnh thành `730` nút / `768` cạnh, tốc độ `~7,0 ms`, `β = 0` giảm `-26,22%` risk / `+35,73%` detour, `β = 4,5` đạt đỉnh `-40,79%` risk). Khi truy vấn thực tế trên app nằm ngoài hành lang chính, `FloodAwarePathfinder._get_sqlite_detail_pathfinder()` tự động nạp đồ thị đầy đủ `28.455` đỉnh từ SQLite.
3. **Slide 27 ghi `1.324 / 1.324` pytest vs chạy thực tế hiện tại:**
   - Sau các PR cập nhật gần nhất (`07845e1`, PR #95), số lượng chạy thực tế trong thư mục `tests/` (`52` file `test_*.py`) là **`1.325 / 1.325 passed`** (tăng thêm `1` test so với lúc đóng PDF slide).
4. **Số tên đường trong danh bạ gợi ý (`2.088` vs `2.267`):**
   - Trong `flood_route.db` mới nhất sau PR #95 (`a85abce` chuẩn hóa gộp tiền tố tên đường), bảng `road_master` có `8.620` cạnh đường tương ứng **`2.088` tên đường phân biệt**, cộng với bảng `places` chứa **`20.218`** địa điểm/số nhà. `AddressAutocompleteService` đọc **động** từ DB nên tự cập nhật, không ghi cứng.
5. **Tách biệt nguồn lịch triều (`768` giờ CSV vs `2.496` giờ SQLite):**
   - Luôn thành thật khi thầy hỏi: **`2.496` giờ** trong SQLite là bộ mở rộng từ `768` giờ gốc bằng hàm bán nhật triều mô phỏng (`scripts/mo_rong_lich_trieu.py`) để phục vụ demo cuối năm, **không phải** số đo thực tế từ đài khí tượng.

---

## 🔹 LINE 1 — SLIDES 1–12 *(Phụ trách chính: Phan Gia Huy)*

### Slide 1 — Trang bìa & Bản đồ minh họa
- **Trên slide:** *"The shortest route is often the most flooded one"*, khu vực Q7–Q8–Nhà Bè, bản đồ `Lotte Mart Quận 7 → ĐH Tôn Đức Thắng`.
- **Tiểu tiết & Nguồn code:**
  - *Bản đồ vẽ bằng gì?* Xuất trực tiếp từ app nền **Leaflet / OpenStreetMap** (`folium` trong `src/ui/maps.py`), thanh tỉ lệ `300 m`, nét đường bám đúng `geom` WKT chứ không vẽ đường thẳng.
  - *Tại sao đường đỏ ngắn nhất lại ngập?* Đi tắt qua đường nhánh/hẻm nền thấp dọc rạch (`~1,3 m`), còn đường xanh vòng ra các trục cốt nền cao (`Nguyễn Thị Thập → Lê Văn Lương → Nguyễn Văn Linh → Nguyễn Hữu Thọ`).

### Slide 2 — Định nghĩa bài toán *(Problem Definition)*
- **Trên slide:** Phát biểu 1 câu + 3 thẻ (`Who`, `Why it matters`, `Scope`) + phát biểu toán học `min ∑ W(s)` với `depth(s) ≤ safe_depth`.
- **Tiểu tiết & Cách giải thích:**
  - *Tại sao nhấn mạnh "depth is our estimate, not sensor data"?* TP.HCM không có API cảm biến ngập gắn trên từng `50 m` đường; nhóm ước lượng `sink_depth` từ DEM kết hợp lịch sử ngập Sở Xây dựng (`data/raw/flood_observations.csv`), triều Phú An và mưa **Open-Meteo** (`src/database/open_meteo_rain.py`).
  - *3 mốc gầm xe `15 / 25 / 45 cm`* cài cứng trong `VehicleType.safe_clearance_m` (`src/schemas/pipeline_schemas.py:32-39`).

### Slide 3 — Ví dụ Input / Output thực tế bằng Ngôn ngữ Tự nhiên
- **Trên slide:** Câu hỏi `17h30`, mưa rất to, xe tay ga, `Lotte Mart Q7 → ĐH TĐT`; kết quả offline `850 m` (`85%`, trũng cực đại `1,2 m`) vs `3.500 m` (`12%`, `-85,9%`, `+2.650 m = +311,8%`), `4` chặng.
- **Tiểu tiết & Cách chạy:**
  - *`-85,9%` tính thế nào?* `(85% - 12%) / 85% = 73 / 85 ≈ 85,88% ≈ 85,9%`.
  - *Sao detour `+311,8%` vẫn vượt trần `50%`?* Trong kịch bản mưa cực đoan + đỉnh triều chiều `17h30` cho xe tay ga `15 cm`, sau khi quét hết **27 cặp hiệu chỉnh Pareto** không có tuyến nào vòng `≤ 50%` mà qua được rốn ngập, code chuyển trạng thái `SAFETY_PRIORITIZED_OVER_BOUND` (`pathfinder.py:2484-2489`) và **bắt buộc gắn `[CẢNH BÁO RỦI RO CAO]`**.
  - *Tại sao chỉ có `4` chặng dù đồ thị cắt nhỏ `50–100 m`?* Hàm `_build_turn_by_turn_instructions` (`pathfinder.py:3028-3225`) gộp các tiểu đoạn liên tiếp có cùng `road_name` lại thành 1 bước (`500 m + 1.600 m + 1.050 m + 350 m = 3.500 m`).

### Slide 4 — Abstraction sớm thành Formal Specification
- **Trên slide:** 4 khối (`City G(V, E, W)`, `Input A`, `Input B`, `Output`) + *"Why here?"*.
- **Tiểu tiết:** Dùng Abstraction ở đầu để **định nghĩa hợp đồng Input/Output của bài toán** (`src/schemas/pipeline_schemas.py` dùng Pydantic v2 ép kiểu chặt); còn cách chọn giữ/bỏ thuộc tính chi tiết được trình bày trọn ở **Slide 25 (Pillar 3)**.

### Slide 5 — Đồ thị `G(V, E, W)`
- **Trên slide:** Bảng ánh xạ `Kept / Kept in smaller pieces / Compressed / Removed` + thanh đáy Dijkstra vs Bellman-Ford.
- **Tiểu tiết & Nguồn code:**
  - Bộ lọc giữ thuộc tính tối giản nằm ở `ESSENTIAL_NODE_ATTRS` & `ESSENTIAL_EDGE_ATTRS` trong `src/deterministic/edge_splitter.py:24-48` (`prune_bloated_graph_attributes`).
  - *Dijkstra vs A\*:* Trên slide nói Dijkstra (vì trọng số dương + biết toàn đồ thị); trong `pathfinder.py`, code tăng tốc bằng **Bidirectional A\*** với Haversine `h ≤ L ≤ W` nên **đảm bảo đúng 100% cùng đường đi ngắn nhất của Dijkstra**.

### Slide 6 — Input A & Output
- **Trên slide:** Bảng `Input A` (`origin, destination`, `vehicle: enum 3`, `rain: enum 4`, `depart_time: datetime`) & hộp `Output` (`P_short, P_safe`, `Δ distance`, `risk reduction`, `steps`, `branch: enum 5`, `warning: Optional[str]`).
- **Tiểu tiết & Cách chạy:**
  - Nếu câu hỏi thiếu thông tin: giờ xuất phát mặc định = **giờ hiện tại UTC+7**; xe mặc định = **Scooter (`15 cm`)** *(mức chặt nhất để bảo vệ người dùng)*; mưa gọi Open-Meteo (trừ khi user nói rõ *"mưa to / khô ráo"* qua `explicit_rain_level` ở `src/deterministic/rain_mapping.py:26`).
  - Thứ tự kiểm tra 5 nhánh ở `DeterministicRouter.route()` (`src/deterministic/router.py:51-183`) luôn cố định: **`REFUSE → REPORT → CLARIFY → WARN → COMPUTE`**.

### Slide 7 — Chuẩn bị Input B *(tiền xử lý)*
- **Trên slide:** `8.620` đường · `45.761` đoạn; `2.496` giờ triều (`20 Oct 2026 – 31 Jan 2027`); `sink_depth`, `R ∈ [0, 1]`; `user_feedback`.
- **Tiểu tiết & Nguồn file:**
  - Toàn bộ nằm trong **`data/processed/flood_route.db`** (cấu trúc `1–N` giữa bảng `road_master` `8.620` dòng và `routing_edges` `45.761` dòng, `routing_nodes` `28.455` dòng, `tide_schedule` `2.496` dòng).
  - Nếu ngày hỏi nằm ngoài `20/10/2026 – 31/01/2027`, `tide_lookup.py:402-403` tự ánh xạ tuần hoàn theo chu kỳ bán nhật triều `15` ngày để không bao giờ lỗi `None`.

### Slide 8 — Tổng quan 4 Trụ cột
- **Trên slide:** Đối chiếu 4 trụ cột với ví dụ định tuyến của giảng viên trên lớp + hiệu năng `~6,9 ms / ~53 ms`.
- **Tiểu tiết:** `~6,9 ms` là lúc tuyến đi hợp lệ ngay lượt đầu (`OPTIMAL_WITHIN_BOUND`); `~53 ms` là lúc phải lặp tối đa `27` phép thử hiệu chỉnh Pareto (`CALIBRATED_WITHIN_BOUND`).

### Slide 9 — Trụ cột 1: Phân rã *(7 bước Pipeline & AI ở hai đầu)*
- **Trên slide:** `Request → Understand → Route → Compute → Reason → Verify → Respond`, 5 chiều phân rã, tiêu chí dừng chia.
- **Tiểu tiết & Cách chạy:**
  - Điều phối khép kín trong `FloodPipelineOrchestrator.run()` (`src/orchestrator/pipeline_orchestrator.py`).
  - Mất mạng/hết quota LLM ở Bước 2 `Understand` → hạ cấp tức thời về **`src/ai/fallback_rules.py`** (`Static Regex Fallback < 2 ms`, nhận diện `80+` địa danh, viết tắt `Q7, Q8, ĐH TĐT, Vision`).
  - Bước 7 `Respond` (`src/ai/response_generator.py`) khóa số liệu bằng template tất định từ Bước 6 `Verify` (`route_verifier.py`); AI chỉ tóm tắt tối đa `180` ký tự.

### Slide 10–12 — Trụ cột 2: 5 Kỹ thuật → 5 Mẫu (`A1–A3`, `B1–B2`)
- **Trên slide:** Slide 10 (5 bước quy trình), Slide 11 (5 kỹ thuật & cột `Feeds`), Slide 12 (5 mẫu & `inductive / abductive`).
- **Tiểu tiết:**
  - Vì sao `Template matching` (Slide 11) ghi **`efficiency (a benefit, not a pattern)`**? Vì đối chiếu với *Shortest Path* và *TCP RTT (EWMA)* giúp **tái sử dụng thuật toán có sẵn** cho nhanh & gọn, không phải tạo ra mẫu dữ liệu mới.
  - Vì sao `B2` có thêm **`abductive`**? Khi thấy `≥ 3` tin báo khớp nhau trong `60` phút, hệ thống suy luận nguyên nhân hợp lý nhất (*best explanation*) là chỗ đó đang ngập thật.

---

## 🔹 LINE 2 — SLIDES 13–20 *(Phụ trách chính: Nguyễn Hoàng Nhật)*

### Slide 13 — Bằng chứng Mẫu `A1` *(Bẫy đường ngắn)*
- **Trên slide:** Mặt cắt `Lotte Mart D7 → TDTU`: đường đỏ `850 m` (cao độ `~1,3 m`, sâu `~1,2 m`); đường xanh `3,5 km` (`sâu ~35 cm`), vạch chấm `15 cm`.
- **Tiểu tiết dễ bị hỏi:**
  - *Đường xanh sâu `~35 cm > 15 cm` sao vẫn trả về cho xe tay ga?*  
    → Vì trong kịch bản mưa bão cực đoan đó, *mọi* tuyến khả dĩ đều có điểm vượt `15 cm`. Sau khi Prune làm đứt đồ thị, code bật **`RELAXED_FALLBACK`** (chọn đường ít ngập nhất — `35 cm` đỡ hơn hẳn `1,2 m`), đồng thời Bước 6 `verify_selected_edges` (`route_verifier.py:78-82`) gắn trạng thái **`reference_only`** và bật cảnh báo đỏ `WARN` cho người dùng quyết định chứ không lừa là an toàn.

### Slide 14 — Giải pháp cho `A1` *(Abstraction → Algorithm → Solution)*
- **Trên slide:** Biến rủi ro thành "mét tương đương" $W$, chạy Dijkstra 2 lần (`L` và `W`), so sánh song song 2 tuyến.
- **Tiểu tiết:** Phải chạy **Pass 1 theo `L`** trước để biết cận dưới khoảng cách thực `L_short`, mới tính được `% detour = (L_safe - L_short) / L_short` kiểm tra biên `50%` và hiển thị đánh đổi rõ ràng. Nếu trời khô (`P_short == P_safe`), giao diện gộp báo 1 tuyến chung.

### Slide 15 — Giải mã Công thức Trọng số $W$
- **Trên slide:** $W = L \times \big(1 + \gamma \times \min(4,\; \beta \times R) \times \text{vehicle\_factor}\big)$ + 3 phép thử trên đoạn `80 m` (`98`, `260`, `440`).
- **Tiểu tiết từng tham số (`src/deterministic/pathfinder.py:420-455, 1614-1669`):**
  - `L`: Chiều dài thực của tiểu đoạn `50–100 m` (`effective_length_m` hoặc `length_m`, đơn vị mét).
  - `γ` (`RainLevel`): `0 / 0.5 / 1 / 2`. Khi triều vượt `1.35 m`, `base_gamma = max(gamma, 0.5)`.
  - `R ∈ [0, 1]`: Điểm rủi ro ngập cố hữu của đoạn (`risk_score` trong SQLite / đồ thị).
  - `β = 4.5`: Tham số tối ưu Pareto chốt từ `evaluation/results/beta_sweep.csv`.
  - `min(4, β × R)`: Khóa trần phần phạt rủi ro ở `+400%` (`4.0`).
  - `vehicle_factor ∈ [1.0, 3.0]`: Mặc định `= 1.0`. Chỉ tăng lên `1.0 + min(2.0, (depth/C_v - 1.0) * 0.5)` (tối đa `3.0`) khi chạy `RELAXED_FALLBACK` trên đoạn ngập vượt gầm xe (`pathfinder.py:1651`). Ngoài ra khi `depth ≤ C_v` với xe gầm cao (`25/45 cm`), `clearance_scale = min(1.0, (0.15/C_v)*(0.4 + 0.6*depth/C_v))` giúp giảm nhẹ phạt không cần thiết cho xe lớn.

### Slide 16–17 — Mẫu `A2` *(Rốn trũng cục bộ)* & Cắt cạnh `50–100 m`
- **Trên slide:** Mặt cắt giữa 2 giao lộ `u–v`, độ trũng $\Delta h$, cắt cạnh `50–100 m` ở tiền xử lý.
- **Tiểu tiết & Nguồn code (`src/deterministic/edge_splitter.py`):**
  - **Tính $\Delta h$ thế nào?** Hàm `compute_relative_sink_depth` (`dòng 117–144`) nội suy tuyến tính cao độ đường nối hai giao lộ tại vị trí `fraction ∈ [0, 1]`: `h_ref = h_u + (h_v - h_u) * fraction`, rồi tính `Δh = max(0, round(h_ref - h_segment, 3))`. Do đó đường dốc đều không bị tính nhầm thành rốn trũng!
  - **Từ $\Delta h$ ra $R$:** Nếu `Δh ≤ 0` → `R = 0.05` (nền tối thiểu); nếu `Δh > 0` → `R = min(1.0, max(0.05, round(Δh / 1.50, 2)))` (chuẩn hóa theo ngưỡng `1,50 m`).
  - **Cắt đoạn cong thế nào?** `EdgeSplitter(max_length_m=100.0, target_sub_length_m=75.0)` cắt bằng `shapely.ops.substring` bám đường cong WKT; vì chạy sẵn lúc tiền xử lý nên lúc người dùng hỏi **chi phí = `0 ms`**.

### Slide 18–19 — Mẫu `A3` *(Triều + Mưa)* & Binary Search `O(log N)`
- **Trên slide:** `2.496` giờ Phú An (`20 Oct 2026 – 31 Jan 2027`), 2 đỉnh `05:00 & 17:00`, vạch `1.40 m`, mốc tràn `1.35 m`, tìm kiếm nhị phân `~11` bước.
- **Tiểu tiết & Nguồn code (`src/database/tide_lookup.py`):**
  - **Độ phức tạp chính xác:** $\log_2(2496) \approx 11,28$ → `bisect_left` mất `11–12` bước so sánh.
  - **Giờ lẻ như `17:35` làm sao tra?** Sau khi `bisect_left` tìm ra 2 mốc giờ kẹp `[17:00, 18:00]`, hàm `lookup_by_timestamp` (`dòng 365–374`) nội suy tuyến tính `O(1)` theo tỉ lệ phút `alpha = delta_sec / 3600`.
  - **Mốc Hòn Dấu & bù trắc địa `C = -0,18 m`:** Trạm Phú An đo theo mốc Hòn Dấu (thấp hơn Geoid EGM2008 của DEM khoảng `0,18 m`). Cột `muc_nuoc_egm2008` quy đổi sẵn để đối chiếu lên DEM ở Tab 3; còn ngưỡng `1,35 m` là mốc Hòn Dấu ngay dưới Báo động I (`1,40 m`).

### Slide 20 — Giải mã Công thức Độ sâu Ngập
- **Trên slide:** $\text{depth} = 0,25 \times \gamma \times \text{sink} + \max(0,\; (\text{tide} - 1,35) \times 0,5)$ + ví dụ `sink = 0,20 m`, mưa to $\gamma = 2$ (`10 cm` tại triều `1,20 m` vs `30 cm` tại triều `1,75 m`).
- **Tiểu tiết & Nguồn code (`route_verifier.py:18-31`, `pathfinder.py:1497-1518`):**
  - **Tại sao chọn `0.25` và `0.5`?** Đây là **hệ số ước lượng tuyến tính đơn giản** thay thế cho mô hình thủy lực cống ngầm: với mưa vừa (`γ = 1`), nước đọng `25%` độ trũng `sink` (mưa rất to `γ = 2` tối đa `50%`); với triều vượt `1,35 m`, cống/bờ bao làm suy giảm nên chỉ `50%` (`× 0,5`) cột nước vượt dâng vào lòng đường.
  - **Khi có báo ngập thật / số đo sẵn (`water_depth_m`):** Cả `estimate_water_depth` và `estimate_edge_water_depth_m` đều ưu tiên lấy trực tiếp `edge["water_depth_m"]`, không ghi đè bằng công thức ước lượng.

---

## 🔹 LINE 3 — SLIDES 21–26 *(Phụ trách chính: Nguyễn Văn Hải)*

### Slide 21 — Bằng chứng Mẫu `B1` *(Ngưỡng đi vòng +50%)*
- **Trên slide:** *"Our own assumption, not a survey"*; `100` test trips (`75` rainy): `β = 0% → -26.2% risk / +35.7% detour`; `β = 450% → -39.6% risk / +48.5% detour`.
- **Tiểu tiết dễ bị hỏi xoáy:**
  - *Sao `β = 0%` (không phạt rủi ro) mà vẫn giảm `-26,2%` risk và đi vòng `+35,7%`?*  
    → Vì trước khi chạy Pass 2 với $\beta$, Bước 2 (**Prune**) **đã cắt bỏ các đoạn ngập sâu hơn gầm xe (`depth > C_v`)** rồi! Nên ngay cả khi $\beta = 0\%$, xe vẫn phải né các đoạn bị cắt đó (`-26,22%` trong `evaluation/results/beta_sweep.csv` dòng 2). Khi nâng $\beta = 4,5$, thuật toán né tiếp các đoạn rủi ro cao nhưng chưa ngập quá gầm xe.

### Slide 22 — Hiệu chỉnh Pareto `27` phép thử
- **Trên slide:** Kiểm tra `detour ≤ 50%`, hạ `β` và `γ` tối đa **`27` lần**, còn vẫn vượt thì ưu tiên an toàn + cảnh báo.
- **Tiểu tiết & Cách chạy (`pathfinder.py:461-464, 2433-2489`):**
  - **Lưới `7 × 4 - 1 = 27` cặp:** `BETA_CALIBRATION_CANDIDATES = (4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5)` × `GAMMA_SCALE_CANDIDATES = (1.0, 0.75, 0.5, 0.3)` bỏ cặp gốc `(4.5, 1.0)`.
  - **Cơ chế chọn nghiệm:** Nếu ngay cặp gốc `(4.5, 1.0)` đã đạt `detour ≤ 50%` → trả về liền (`OPTIMAL_WITHIN_BOUND`, không lặp). Nếu vượt `50%` → quét qua 27 cặp, lưu nghiệm thỏa **`detour ≤ 50%`** VÀ **`cand_risk < shortest_risk`** có **rủi ro thấp nhất** (`CALIBRATED_WITHIN_BOUND`). Nếu hết 27 cặp vẫn `> 50%` → giữ `initial_path` an toàn nhất (`SAFETY_PRIORITIZED_OVER_BOUND`) + cảnh báo `WARN`.

### Slide 23–24 — Mẫu `B2` *(Tin báo nhiễu)*, EWMA `α = 0,35` & `STRtree ≤ 60 m`
- **Trên slide:** Regex `"<road> ngập N cm"`, `≥ 3` tin trong `60` phút, EWMA `α = 0,35`, định vị `≤ 60 m` đúng tiểu đoạn `50–100 m`.
- **Tiểu tiết & Cách chạy (`db_manager.py:1020-1208`, `report_locator.py:27-108`, `pipeline_orchestrator.py:73-109`):**
  - Nếu người dùng không gõ số cm mà gõ *"ngập nửa bánh / chết máy"* → `FloodReportStatus` ánh xạ deterministic (`DRY = 0 cm`, `SHALLOW ≤ 20 cm`, `DEEP > 20 cm`), `parse_depth` chặn biên `[0, 200] cm`.
  - Nếu báo cáo **chỉ có tên đường** (không GPS, không số nhà định vị được) → vẫn ghi vào SQLite với `routing_eligible = False` (`unlocated`), **tuyệt đối không cộng vào đồng thuận hay phạt cả tuyến đường dài**.
  - Khi có GPS/số nhà → `report_locator.nearest_road()` dùng `shapely.STRtree` trên `~46k` hình học WKT tìm `sub_edge_id` gần nhất trong **`≤ 60 m`**. Khi có `≥ 3` tin khớp trong `60` phút → cập nhật `historical_flood_score` & `risk_score` qua **`new = 0.65 * old + 0.35 * crowd`** rồi đồng bộ lên đồ thị RAM.

### Slide 25 — Tổng hợp 5 loại Abstraction + Chỉ số $R$
- **Trên slide:** `Entity, Generalization, Data, Functional, Layered` + `R ∈ [0, 1]` (`0.85` trũng sâu, `0.20` ven kênh, `0.05` nền cao).
- **Tiểu tiết:** `0.05` là sàn tối thiểu khi `Δh ≤ 0` (`edge_splitter.py:139`), `0.20` đại diện trũng nhẹ (`Δh ~ 0.3 m`), `0.85` là điểm rốn ngập sâu (`demo_scenarios.py:303`). `Entity` rút gọn từng vật thể (xe, tin báo); `Data` quy cả thành phố về cấu trúc đồ thị `G(V, E, W)`; `Generalization` dùng chung 1 hàm `W(s)`.

### Slide 26 — Thiết kế Thuật toán `6` bước & Chốt an toàn
- **Trên slide:** `Pass 1 → Prune → Pass 2 → Check`, `detour = (L_safe - L_short) ÷ L_short`, `deductive` & `deontic`.
- **Tiểu tiết:** Khi Bước 2 (`Prune`) làm đồ thị không còn đường nối từ A đến B, hệ thống không crash mà tự lùi về **`RELAXED_FALLBACK`** (*"If no way is left, keep them all"*), giữ `vehicle_factor ∈ [1, 3]` để tìm đường ít ngập nhất rồi ở Bước 6 `verify_selected_edges` đánh dấu `reference_only`.

---

## 🔹 LINE 4 — SLIDES 27–32 *(Phụ trách chính: Phan Đình Quốc)*

### Slide 27 — Action Phase *(Số liệu kiểm chứng)*
- **Trên slide:** `-39.6%` risk (`75` rainy trips), `+48.5%` detour, `~6.9 ms / ~53 ms`, `1,324 / 1,324` pytest (`52` files), `Lotte Mart D7 → TDTU: 850 m vs 3.50 km, -85.9%, 45 ms`.
- **Tiểu tiết cần nhớ:**
  - *Vì sao tính risk reduction trên `75` chuyến thay vì `100` chuyến?* Trong `100` chuyến xoay `4` mức mưa (`None, Light, Medium, Heavy`), có `25` chuyến trời khô (`None` → `P_safe == P_short`, risk reduction = `0%`), nên trung bình cải thiện tránh ngập được đo trên `75` chuyến có mưa (`parameter_study.py:72`).
  - *Cập nhật mới nhất từ code hiện tại (`07845e1`):* Bộ test hiện tại trên `52` file đạt **`1.325 / 1.325` ca `pytest` PASS `100%`** offline.

### Slide 28–29 — Vòng lặp Tư duy & Phản hồi giữa 4 Trụ cột
- **Trên slide:** 6 lần tiến hóa nhận thức (Slide 28) + sơ đồ vòng lặp `1 → 2 → 3 → 4` kèm `4 → 2` và `2 → 1` (Slide 29).
- **Tiểu tiết:** `4 → 2` là chạy mô phỏng `beta_sweep` phát hiện bão hòa sau `β = 4.5` (Slide 28 dòng cuối). `2 → 1` là phát hiện chu kỳ triều `A3` khiến nhóm giữ đồ thị nền tĩnh cố định (`Input B`) và chỉ cập nhật lớp triều tại giờ xuất phát (`temporal decomposition`).

### Slide 30–32 — Ma trận `6` Chế độ Suy luận & Kết bài
- **Trên slide:** `Inductive, Deductive, Abductive, Probabilistic, Deontic, Spatial & temporal`; `3` tham số chốt `β = 450%`, `α = 0.35`, `15 / 25 / 45 cm`.
- **Tiểu tiết:** Phân biệt nhanh **Deductive vs Deontic**: *Deductive* suy ra kết quả từ luật vật lý (`depth > C_v → tỉa cạnh`); *Deontic* là nguyên tắc bắt buộc/cấm đoán trong kỹ thuật (`AI không được tự tính đường`, `detour > 50% bắt buộc cảnh báo WARN`).

---

## 🖥️ PHẦN BỔ SUNG: TIỂU TIẾT LIVE DEMO 4 TAB (`app.py`)

### Tab 1 — Bản đồ & Tìm đường *(Hoàng Nhật thuyết minh, Gia Huy bấm)*
- **Số liệu nền (`data/raw/flood_observations.csv` + `flood_route.db`):** Hiển thị **`100` điểm ngập lịch sử (`2022–2026`)**, danh bạ tự gợi ý (`src/ui/address_autocomplete.py`) nạp động toàn bộ **`2.088` tên đường phân biệt** trong `road_master` *(8.620 cạnh, sau khi chuẩn hóa tiền tố tên đường)* + **`20.218` địa điểm/số nhà** trong bảng `places` + `80+` địa danh trọng điểm.
- **Nút "Mở trong Google Maps":** Hàm `generate_directions_url` (`src/database/google_maps_service.py`) trích tối đa **`3` điểm trung gian (`waypoints`)** dọc theo tuyến an toàn $P_{\text{safe}}$ nhét vào URL, buộc Google Maps đi đúng hành lang vòng tránh ngập chứ không tự bẻ lại đường ngắn nhất.

### Tab 3 — Thủy văn & Địa hình *(Văn Hải thuyết minh)*
- Hiển thị bảng `2.496` giờ triều Phú An (quy đổi `C = -0,18 m` sang Geoid EGM2008), `5` cấp cảnh báo TP.HCM, biểu đồ bán nhật triều và mô hình bề mặt **3D DEM** (`Plotly Surface` trong `src/ui/charts.py`).

### Tab 4 — Dự báo Thời tiết *(Văn Hải thuyết minh)*
- **11 khu vực/phường sau sắp xếp lại (`src/weather/areas.py`):** Q7 cũ (`Toàn khu + P. Tân Hưng, Tân Mỹ, Tân Thuận, Phú Thuận`), Q8 cũ (`Toàn khu + P. Chánh Hưng, Bình Đông, Phú Định`), Nhà Bè cũ (`Xã Nhà Bè, Xã Hiệp Phước`).
- **Dự phòng `4` tầng (`src/weather/forecast_service.py`):** `ok` (Open-Meteo cache `10` phút / MET Norway cache `3` giờ) → `fallback` (`Open-Meteo ⇄ MET Norway`) → `stale` (cache cũ kèm cảnh báo) → `offline` (chế độ ngoại tuyến an toàn).

### Tab 2 — Trợ lý AI & Báo ngập đúng đoạn *(Đình Quốc & Gia Huy thuyết minh)*
- **Chống Prompt Injection (`src/ai/guardrails.py`):** Chạy **trước LLM**, xóa ký tự vô hình (`\u200b-\u200f`, `bidi override`), bỏ dấu tiếng Việt, quét `INJECTION_SUBSTRINGS` (`5` nhóm: ghi đè chỉ dẫn, moi `system prompt`, `jailbreak`, lộ `.env/API key`, `SQL injection`) và quét lại cả output của LLM chống lộ secret key.
- **Báo ngập đúng tiểu đoạn:** Không có GPS/số nhà → `unlocated`; có GPS/địa chỉ định vị → `STRtree` (`≤ 60 m`) gắn vào `sub_edge_id` và áp EWMA (`α = 0,35`) khi đạt `≥ 3` báo cáo trong `60` phút.

---

## 🌍 PHẦN BỔ SUNG 2: TÍNH ỨNG DỤNG ĐỜI THỰC *("Công thức có chạy ngoài đời được không?")*

> **Câu chốt 25 giây khi thầy hỏi:** *"Dạ **về khung thuật toán định tuyến thì dùng được ngay ngoài thực tế** — vì các app bản đồ lớn cũng cộng chi phí phạt lên từng khúc đường `50–100 m` rồi chạy A\*/Dijkstra có trần đường vòng. Còn **về tính độ sâu nước**, các hệ số `0,25` và `0,5` trong đồ án là **ước lượng xấp xỉ** thay cho bài toán thủy lực cống ngầm do thiếu dữ liệu hạ tầng kín. Nếu triển khai thương mại, nhóm giữ nguyên lõi `Dual-Dijkstra + Pareto` và chỉ cần **thay hàm ước lượng độ sâu bằng dữ liệu cảm biến mực nước IoT hoặc trạng thái đóng/mở cống ngăn triều**."*

### 1. Phần áp dụng ĐÚNG ngoài đời thực
- **Cơ chế cộng phạt lên cạnh `W = L × (1 + phạt)`:** Đúng chuẩn của các bộ định tuyến thực tế (Google Maps, Waze, GrabMaps, OSRM) khi né kẹt xe, đường xấu hay trạm thu phí bằng Dijkstra / Bidirectional A\*.
- **Cắt đoạn `50–100 m` + tỉa theo gầm xe (`15/25/45 cm`) + trần đi vòng `50%`:** Rất sát thực tế TP.HCM vì đường ngập theo từng khúc trũng cục bộ và xe tay ga có giới hạn khác ô tô.
- **Đồng thuận cộng đồng (`≥ 3` báo cáo / `60` phút, EWMA `α = 0,35`):** Đúng nguyên lý lọc tin nhiễu trước khi cập nhật bản đồ chung.

### 2. Phần CHƯA sát 100% ngoài đời *(giới hạn cần thành thật)*
1. **Chưa giải thủy lực cống ngầm (`EPA SWMM` / `Saint-Venant`):** `0,25` và `0,5` là hằng số ước lượng tuyến tính, chưa tính tiết diện cống, rác nghẹt miệng cống, trạm bơm, cống ngăn triều đóng/mở (Mương Chuối, Tân Thuận) hay lượng mưa tích lũy từ giờ trước.
2. **Tham số `β = 4,5` chưa hiệu chuẩn bằng thước đo ngoài hiện trường:** Mới tối ưu trên `100` chuyến mô phỏng của đồ án (`evaluation/parameter_study.py`), chưa đối chiếu số đo ngập trực tiếp tại từng con hẻm.
3. **Chưa tính kẹt xe giờ tan tầm & sóng nước xe lớn tạt:** Mới tối ưu theo *mét quy đổi `W`*, chưa tính tốc độ lưu thông tức thời hay sóng tạt làm xe máy ngã khi nước mới `12–13 cm`.
4. **Dữ liệu DEM tĩnh (`30 m × 30 m`):** Độ trũng tương đối `sink_depth` khử phần lớn sai số nền vệ tinh, nhưng nếu một tuyến đường vừa nâng cốt nền sau ngày lấy ảnh DEM thì dữ liệu tĩnh chưa cập nhật kịp.

---

## 🧠 PHẦN BỔ SUNG 3: GIẢI THÍCH "VÌ SAO CÓ" TỪNG CÔNG THỨC & THAM SỐ *(CHỐNG THẦY HỎI KHÓ)*

> Mẹo trả lời khi thầy hỏi *"Tại sao lại đặt ra công thức/hệ số này? Bỏ nó đi thì sao?"*: luôn trả lời theo khung **1 câu mục đích + 1 câu hậu quả nếu bỏ đi**.

### 1. Công thức trọng số $W = L \times \big(1 + \gamma \times \min(4,\; \beta \times R) \times \text{vehicle\_factor}\big)$
- **Luồng chạy 5 bước dễ hiểu (ví dụ đoạn `80 m` trên Slide 15):**
  1. **Gốc thật (`L`):** Bắt đầu từ chiều dài thật `80 m`.
  2. **Nhân giá rủi ro (`min(4, β × R)`):** Lấy rủi ro `R` (ví dụ `0,5`) nhân `β = 4,5` → `+225%` *(nếu `R` rất cao thì khóa trần tối đa ở `4` = `+400%`)*.
  3. **Nhân theo mưa (`× γ`):** Trời nắng (`0`) → cả cụm phạt bằng `0`; mưa vừa (`1`) → giữ `2,25`; mưa to (`2`) → nhân đôi lên `4,5` (`+450%`).
  4. **Nhân theo gầm xe (`× vehicle_factor`):** Xe còn qua được → bằng `1`; chỉ khi bất khả kháng (`RELAXED_FALLBACK`) đoạn sâu quá gầm mới nhân nặng thêm tối đa `3` lần.
  5. **Ra "mét quy đổi" (`W`):** Lúc mưa to, `80 × (1 + 4,5) = 440 m` *(gấp `5,5` lần thật)*. Dijkstra không cần hiểu nước ngập là gì — chỉ thấy đi qua đoạn này tốn `440 m`, đắt hơn đi vòng đường cao `250 m`, nên **tự động bẻ sang đường cao**.
- **Câu nói 25 giây khi trình bày/vấn đáp:** *"Thầy cứ hiểu công thức này biến rủi ro ngập thành mét cộng thêm: từ chiều dài thật `80 m`, nhân rủi ro `R` với hệ số phạt `β = 4,5` (chốt trần `4`), rồi nhân mức mưa `γ` — trời nắng phạt bằng `0`, mưa to nhân đôi — làm khúc `80 m` bị ngập thành `440 m` trong mắt Dijkstra để máy tự né sang đường cao."*
- **Vì sao dùng phép NHÂN theo $L$ mà không CỘNG hằng số (`L + phạt`)?**  
  → Nếu cộng cố định (ví dụ `+100 m`), một vũng nước ngắn `10 m` và một đoạn ngập dài `100 m` bị phạt như nhau — sai thực tế. Nhân theo $L$ giúp phạt tỉ lệ thuận với quãng đường phải lội nước và giữ nguyên đơn vị **"mét quy đổi"** để Dijkstra cộng dồn.
- **Vì sao có `1 + ...`?**  
  → Đảm bảo mọi cạnh luôn thỏa **$W \ge L > 0$** (trọng số dương chặt cho Dijkstra, đồng thời đảm bảo khoảng cách chim bay Haversine luôn là chặn dưới hợp lệ cho Bidirectional A\*). Khi trời khô ($\gamma = 0$), công thức tự rút về $W = L$ (tìm đường ngắn nhất bình thường).
- **Vì sao phải có chốt chặn `min(4, β × R)` ở mức `4` (`+400%`)?**  
  → Ở điều kiện chuẩn ($\gamma = 1$), chốt `4` nghĩa là đoạn cực kỳ rủi ro tốn tối đa gấp **`5` lần** đường khô (`100 m → 500 m`) — đủ nặng để né sang trục cao bên cạnh. Nếu bỏ chốt `4`, khi $R \approx 1$ nhân chồng thêm mưa to ($\gamma = 2$) và `vehicle_factor = 3` sẽ đẩy trọng số lên tới **`28×`** (`100 m` thành `2,8 km`), bẻ đường vòng vô lý. Còn đoạn ngập *quá gầm xe* thì Bước Prune đã cắt thẳng từ trước rồi.
- **Vì sao chọn $\beta = 4,5$ (`450%`) mà không phải `2,0` hay `8,0`?**  
  → Không chọn cảm tính: quét lưới `0.0 → 10.0` trong `evaluation/parameter_study.py` (`beta_sweep.csv`), rủi ro ngập giảm mạnh dần và **đạt đỉnh bão hòa `40,79%` đúng tại $\beta = 4,5$**. Dưới `4,5` thì né ngập chưa tới; trên `4,5` rủi ro không giảm thêm mà chỉ làm đường vòng dài ra.
- **Vì sao có $\gamma \in \{0; 0,5; 1; 2\}$?**  
  → Biểu diễn 4 mức mưa tăng phi tuyến (mưa to gấp đôi mưa vừa vì lượng nước vượt nhanh khả năng thoát cống). Ngoài ra khi triều vượt `1,35 m` dù trời tạnh ($\gamma = 0$), code nâng `base_gamma = max(gamma, 0.5)` (`pathfinder.py:1661`) để triều cường vẫn kích hoạt né vùng trũng.
- **Vì sao cần `vehicle_factor ∈ [1, 3]` nếu Bước Prune đã cắt đoạn sâu quá gầm xe?**  
  → Bình thường (`depth ≤ C_v`) thì `vehicle_factor = 1,0`. Nhưng khi mưa/triều quá lớn khiến **mọi đường đều ngập** (Prune làm đứt đồ thị), hệ thống phải bật **`RELAXED_FALLBACK`** giữ lại các cạnh ngập. Lúc này `vehicle_factor = 1 + min(2, (depth/C_v - 1)*0.5)` tăng lũy tiến từ `1 → 3` để đẩy thuật toán chọn đường *ít ngập nhất có thể* thay vì báo lỗi không tìm thấy đường.

### 2. Công thức độ sâu ngập $\text{depth} = 0,25 \times \gamma \times \text{sink} + \max(0,\; (\text{tide} - 1,35) \times 0,5)$
- **Vì sao tách thành 2 vế cộng lại (`mưa + triều`)?**  
  → Vì ngập Nam Sài Gòn có đúng 3 dạng (`RAIN`, `TIDE`, `COMPOUND` trong `flood_observations.csv`). Tách 2 vế giúp mô hình xử lý đúng cả lúc *chỉ mưa*, *chỉ triều cường trời nắng*, và *ngập kép mưa + triều*.
- **Vì sao nhân `0,25` ở vế mưa?**  
  → Hố trũng `sink` không tích kín 100% nước vì có rãnh/cống thoát bớt: mưa vừa ($\gamma = 1$) ước lượng đọng `25%` độ trũng, mưa to ($\gamma = 2$) đọng tối đa `50%` độ trũng. *(Nói thẳng: đây là tham số ước lượng tuyến tính thay cho mô hình cống ngầm).*
- **Vì sao lấy mốc `1,35 m`, dùng `max(0, ...)` và nhân `0,5` ở vế triều?**  
  → `1,35 m` (mốc Hòn Dấu) là mực sông Sài Gòn tại Phú An bắt đầu tràn mép các tuyến trũng ven rạch Q7–Q8–Nhà Bè (ngay dưới Báo động I `1,40 m`). Hàm `max(0, ...)` chặn không cho triều thấp sinh số âm làm giảm sai độ sâu mưa. Hệ số `0,5` mô phỏng độ suy giảm từ sông vào mặt đường đô thị qua đê bao và cống (sông dâng thêm `40 cm` vượt `1,35 m` → mặt đường ước tính dâng `~20 cm`).
- **Vì sao cần hằng số bù trắc địa `C = -0,18 m`?**  
  → Mực triều Phú An đo theo **mốc Hòn Dấu**, còn địa hình vệ tinh DEM đo theo mặt chuẩn toàn cầu **Geoid EGM2008** (chênh nhau ~`18 cm` tại Nam Bộ). Nếu không quy đổi `-0,18 m` khi so lên DEM ở Tab 3, triều sẽ bị đánh giá cao ảo `18 cm` — đủ báo ngập oan hàng loạt đường khô cho xe tay ga `15 cm`.

### 3. Độ trũng tương đối $\Delta h$ & Cắt đoạn `50–100 m`
- **Vì sao tính độ trũng tương đối $\Delta h = \max(0, h_{\text{nội suy}}(u, v) - h_{\text{segment}})$ thay vì lấy thẳng cao độ tuyệt đối của DEM?**  
  → Sai số đứng tuyệt đối của ảnh vệ tinh DEM là `~1,12–1,61 m` (lớn gấp 7–10 lần gầm xe ga `15 cm`), nếu lấy thẳng cao độ tuyệt đối trừ mực nước sẽ sai hoàn toàn. Nhờ sai số DEM mang tính **sai số hệ thống theo vùng**, phép trừ giữa đoạn con và đường nối 2 giao lộ lân cận sẽ **triệt tiêu phần lớn sai số nền**. Nội suy tuyến tính theo `fraction ∈ [0, 1]` còn đảm bảo **đường dốc đều có $\Delta h = 0$**, không báo trũng nhầm.
- **Vì sao cắt đúng `50–100 m` *(mục tiêu `75 m`)* chứ không để nguyên cạnh hay cắt `10 m`?**  
  → Ảnh DEM gốc có ô lưới **`30 m × 30 m`**. Để nguyên cạnh dài vài trăm mét sẽ san phẳng rốn trũng `~80 m`; còn cắt xuống `10 m` chỉ lặp lại cùng 1 ô DEM (tạo nội suy ảo) và làm số cạnh tăng gấp 5–7 lần gây chậm. `50–100 m` khớp đẹp `2–3` ô DEM và giữ `45.761` đoạn chạy dưới `50 ms`.

### 4. Trần đi vòng `50%` & Lưới `27` phép thử Pareto (`7 × 4 - 1`)
- **Vì sao có trần `detour ≤ 50%` và không chấp nhận đi vòng vô hạn?**  
  → Vì nếu đường tránh ngập dài gấp `3–4` lần đường thường, người đi đường sẽ bỏ app quay lại đường cũ. Trần `50%` cân bằng giữa an toàn và tính thực dụng.
- **Vì sao quét đúng `27` lần thử?**  
  → Khi đường an toàn đầu tiên vòng quá `50%`, thay vì bỏ cuộc, hệ thống hạ dần cặp $(\beta, \gamma_{\text{scale}})$ qua lưới **`7` mức $\beta$** `(4.5 → 0.5)` × **`4` mức $\gamma_{\text{scale}}$** `(1.0 → 0.3)` bỏ cặp gốc `(4.5, 1.0)` = đúng **`27` phép thử** để tìm tuyến rủi ro thấp nhất nằm trong trần `50%`. Nếu cả `27` lần đều vượt, mới giữ tuyến an toàn kèm cảnh báo `WARN`.

### 5. Lọc báo ngập cộng đồng (`EWMA α = 0,35` · `≥ 3` tin / `60` phút · `STRtree ≤ 60 m`)
- **Công thức từ đâu ra?**  
  → Mượn từ công thức **EWMA (Trung bình trượt hàm mũ)** dùng để ước lượng thời gian khứ hồi (RTT) trong **giao thức mạng TCP** (*kỹ thuật Template Matching trên Slide 11 & Slide 23*):  
  `giá_trị_mới = (1 - α) × giá_trị_cũ + α × tin_báo_mới` *(với `α = 0,35`, tức giữ `65%` dữ liệu nền cũ + pha `35%` tin báo mới)*.
- **Luồng chạy dễ hiểu (số thật trong `evaluation/results/alpha_sensitivity.csv`):**  
  Giả sử khúc đường đang ở mức nền khô **`5 cm`**, có người báo **`40 cm`**:
  1. **Khi chưa đủ `3` tin trong `60` phút:** Hệ thống **lưu lại trong SQLite chứ chưa đổi đường đi của người khác** *(chặn tin đồn/bấm nhầm đơn lẻ)*.
  2. **Khi đạt đồng thuận `≥ 3` tin cùng khớp trong `60` phút (`STRtree ≤ 60 m`):** Công thức EWMA cập nhật từng bước lên khúc đường `50–100 m` đó: sau tin 1 lên `17,25 cm` → sau tin 2 lên `25,21 cm` → sau tin 3 lên **`30,39 cm`** *(chính thức vượt cả ngưỡng xe ga `15 cm` và xe số `25 cm`)*.
- **Vì sao chọn `α = 0,35` mà không chọn `α = 1,0` hay `α = 0,125`?**  
  → Nếu **`α = 1,0`** (bỏ làm mượt, tin tuyệt đối báo cáo mới), chỉ `1` tin sai đã đẩy mức đường nhảy thẳng lên `40 cm` làm đổi bản đồ ngay. Nếu **`α = 0,125`** (quá lì), phải cần tới `7` báo cáo mới vượt ngưỡng xe số `25 cm` — quá chậm khi mưa ngập thật. Chọn **`α = 0,35`** vừa giữ `65%` độ ổn định, vừa đủ nhạy để sau `3` tin hợp lệ là cập nhật kịp thời.
- **Nếu bỏ `α` đi thì sao?**  
  → Bỏ thành `α = 1,0` thì hệ thống bị giật cục theo mọi tin báo nhiễu/trò đùa; còn bỏ luôn cập nhật (`α = 0`) thì bản đồ trở nên "điếc" trước các điểm ngập mới phát sinh ngoài dữ liệu lịch sử.
- **Câu nói 20 giây khi thầy hỏi:** *"Dạ $\alpha = 0,35$ là **trọng số tin cậy của tin báo mới** trong công thức làm mượt kiểu TCP EWMA: hệ thống giữ `65%` trạng thái nền cũ và chỉ nhận `35%` từ mỗi tin mới. Kết hợp với chốt phải có `≥ 3` báo cáo trong `60` phút mới kích hoạt, cách này giúp bản đồ không bị nhảy loạn vì `1` tin sai nhưng vẫn phản ứng kịp khi ngập thật ạ."*
- **Vì sao cần cả `3` chốt: `≥ 3` tin, trong `60` phút, và bán kính `≤ 60 m`?**  
  → **`≥ 3` tin** chống tin nhầm/troll đơn lẻ; **`60` phút** loại bỏ tin cũ khi nước đã rút; **`≤ 60 m`** (qua `STRtree`) đảm bảo chỉ cập nhật đúng tiểu đoạn `50–100 m` đó chứ không làm kẹt oan cả con đường dài vài km.

### 6. Ngưỡng gầm xe `15 / 25 / 45 cm`
- **Vì sao gom hết mọi loại xe về đúng 3 con số này?**  
  → Trừu tượng hóa đối tượng (*Entity Abstraction*): gắn với chiều cao dễ chết máy thực tế của 3 nhóm phổ biến ở TP.HCM — xe tay ga (lọc gió/CVT thấp ~`15 cm`), xe số (cổ pô cao hơn ~`25 cm`), và ô tô con phổ thông (~`45 cm`). Khi người dùng không chọn xe, hệ thống mặc định mức chặt nhất **`15 cm`** để ưu tiên an toàn.
