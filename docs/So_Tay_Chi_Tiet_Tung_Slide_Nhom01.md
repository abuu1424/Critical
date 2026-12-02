<<<<<<< HEAD
* [ ] 

# 📖 SỔ TAY TRẢ LỜI TIỂU TIẾT THEO TỪNG SLIDE (32 SLIDES + LIVE DEMO)

**Đề tài:** Flood-Aware Route Assistant *(Trợ lý Tìm đường Tránh ngập 3D Nam Sài Gòn)*
**Bộ slide đối chiếu:** `docs/FloodAware-4-Pillars-15min-v20.pdf` *(32 slides)*
**Mục tiêu:** Tra cứu nhanh mọi con số, ký hiệu, công thức, ngưỡng mặc định, ngoại lệ và lý do thiết kế ở **từng slide** khi thầy hỏi xoáy vào tiểu tiết lúc bảo vệ. *(Tài liệu này bổ trợ cho [Bo_Cau_Hoi_Van_Dap_Theo_Phan_Nhom01.md](<file:///Users/phangiahuy290407gmail.com/Desktop/%C4%90%E1%BB%93%20%C3%A1n%20TDTT/Critical/docs/Bo_Cau_Hoi_Van_Dap_Theo_Phan_Nhom01.md>) chứ không thay thế).*
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596

---

## 🔹 LINE 1 — SLIDES 1–12 *(Phụ trách chính: Phan Gia Huy)*

### Slide 1 — Trang bìa & Bản đồ minh họa
<<<<<<< HEAD

- **Trên slide:** Tiêu đề *"The shortest route is often the most flooded one"*, khu vực Q7–Q8–Nhà Bè, bản đồ `Lotte Mart Quận 7 → ĐH Tôn Đức Thắng` (`nét đứt đỏ` vs `nét xanh`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Bản đồ này vẽ bằng gì, có phải ảnh chụp Google Maps không?*→ Không phải ảnh Google Maps. Đây là bản đồ xuất trực tiếp từ app của nhóm (nền **Leaflet / OpenStreetMap** với thanh tỉ lệ `300 m` ở góc trái dưới), nét đường bám đúng hình học lòng đường WKT thật.
  - *Tại sao đường đỏ ngắn thẳng băng đó lại nguy hiểm dù ngay khu trung tâm Q7?*
    → Đường đỏ đi tắt qua khu dân cư/hẻm nền thấp dọc rạch (cao độ mặt đất khoảng `1,3 m` ở kịch bản mưa ngập), còn đường xanh đi vòng theo các trục đường chính có cốt nền cao hơn (`~2,2–2,5 m`).

### Slide 2 — Định nghĩa bài toán *(Problem Definition)*

- **Trên slide:** Phát biểu 1 câu bằng chữ + 3 thẻ (`Who`, `Why it matters`, `Scope`) + phát biểu toán học `min ∑ W(s)` với ràng buộc `depth(s) ≤ safe_depth`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao Scope phải nói rõ "The depth of each low spot is our estimate, not sensor data"?*→ Vì TP.HCM không có cảm biến độ sâu ngập đặt dày đặc từng đoạn `50 m` công khai qua API. Nhóm ước lượng `sink_depth` từ chênh lệch cao độ DEM và kết hợp lịch sử ngập Sở Xây dựng + triều Phú An + mưa Open-Meteo. Nói rõ để đảm bảo trung thực khoa học.
  - *Mưa lấy từ đâu khi người dùng không chọn tay?*→ Lấy tự động từ **Open-Meteo** (hoặc dự phòng MET Norway); còn trong trường hợp người dùng nói rõ *"mưa rất to"* hay bấm nút kịch bản trên UI thì hệ thống dùng mức mưa người dùng chọn (`explicit_rain_level`).
  - *Tại sao xe tay ga lại lấy đúng mốc `15 cm`?*
    → Xe tay ga (như Vision, Lead, SH) có bầu lọc gió và bộ truyền động CVT đặt thấp hơn cổ pô xe số (`25 cm`) và gầm ô tô con (`45 cm`); vượt khoảng `15 cm` rất dễ hút nước vào máy hoặc chết máy khi chạy qua vũng sóng nước.

### Slide 3 — Ví dụ Input / Output thực tế bằng Ngôn ngữ Tự nhiên

- **Trên slide:** Câu hỏi mẫu lúc `17h30`, mưa rất to, xe tay ga, `Lotte Mart Q7 → ĐH TĐT`; kết quả offline `850 m` (`85%` risk, trũng cực đại `1,2 m`) vs `3.500 m` (`12%` risk, `-85,9%`, `+2.650 m = +311,8%`), `4` chặng chỉ dẫn (`500 m + 1.600 m + 1.050 m + 350 m = 3.500 m`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Con số giảm rủi ro `85,9%` tính ra từ đâu?*→ Tính từ công thức giảm tương đối: `(85% - 12%) / 85% = 73 / 85 ≈ 85,88% ≈ 85,9%`.
  - *Tại sao tuyến khuyến nghị vẫn đi vòng tới `+311,8%` trong khi luật của nhóm là `≤ 50%`?*→ Vì ở tình huống cực đoan (mưa rất to + đỉnh triều `17h30` + xe tay ga `15 cm`), mọi đường vòng dưới `+50%` đều đã ngập vượt `15 cm` hoặc vẫn không qua được ngưỡng an toàn; sau khi thử đủ **27 cặp hiệu chỉnh** vẫn vượt `50%`, hệ thống ưu tiên an toàn (`SAFETY_PRIORITIZED_OVER_BOUND`) và **bắt buộc gắn `[CẢNH BÁO RỦI RO CAO]`** ở đầu câu trả lời (`Checks: Failed: detour over 50% → shown as a warning`).
  - *Ý nghĩa câu "pieces on the same road are joined into one step" là gì?*
    → Vì đồ thị cắt đường thành các tiểu đoạn `50–100 m`, một con đường `1.600 m` như Lê Văn Lương bị cắt thành `~16–20` mảnh nhỏ. Ở Bước 5 (`REASON`), hàm `_build_turn_by_turn_instructions` gộp các tiểu đoạn liên tiếp cùng `road_name` lại thành **1 chặng duy nhất** *(ví dụ: "2. Rẽ trái vào Đường Lê Văn Lương (1600m)")* để người đi đường đọc tự nhiên, không bị đọc 20 lần *"đi thẳng 80 m"*.

### Slide 4 — Chuyển từ Problem Definition sang Formal Specification

- **Trên slide:** 4 bước: `1. City as graph G(V, E, W)`, `2. Input A`, `3. Input B`, `4. Output`, cùng ghi chú *"Why here?"*.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao chưa học tới Pillar 3 (Abstraction) mà Slide 4 đã nói tới Abstraction?*
    → Ở đầu bài, nhóm dùng Abstraction ở mức **đặc tả đầu vào/đầu ra (hợp đồng bài toán)** để định nghĩa rõ mình cần giải cái gì trước khi phân rã và tìm mẫu. Còn cơ chế *Keep / Compress / Drop* chi tiết với 5 loại Abstraction trên lớp được chứng minh đầy đủ ở **Slide 25 (Pillar 3)**.

### Slide 5 — Mô hình hóa thành phố thành Đồ thị `G(V, E, W)`

- **Trên slide:** Bảng đối chiếu thế giới thực ↔ mô hình (`Kept`, `Kept in smaller pieces`, `Compressed`, `Removed`) + thanh đáy *"Every weight is positive and the whole graph is known, so we use Dijkstra, not Bellman-Ford"*.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao trên slide ghi dùng **Dijkstra**, nhưng lỡ mở code `pathfinder.py` lại thấy `astar_path` / `_bidirectional_astar_flood`?*→ Trả lời cực chắc: Dijkstra là nền tảng lý thuyết bắt buộc (`h = 0`); trong thực thi trên đồ thị lớn `28.455` đỉnh, nhóm dùng **Bidirectional A\*** với hàm heuristic là khoảng cách đường chim bay **Haversine**. Vì mọi trọng số phạt ngập đều thỏa `$W(s) \ge L(s) > 0$` (phạt luôn dương), khoảng cách Haversine luôn là **chặn dưới chấp nhận được (*admissible lower bound*)** `h(u) ≤ L_true ≤ W_true` — do đó về mặt toán học A\* trả ra **chính xác 100% cùng nghiệm tối ưu toàn cục** như Dijkstra nhưng duyệt ít đỉnh hơn hẳn.
  - *Đỉnh và cạnh giữ thuộc tính gì trong RAM?*
    → Trong `edge_splitter.py`, nhóm lọc cứng giữ đúng thuộc tính thiết yếu (`ESSENTIAL_NODE_ATTRS`: `y, x, elevation_m...`; `ESSENTIAL_EDGE_ATTRS`: `length_m, risk_score, sink_depth_m, sub_edge_id, geometry...`), bỏ các tag thừa từ OSM (vỉa hè, cây xanh, hàng quán, đèn đường).

### Slide 6 — Input A (từ người dùng) & Output

- **Trên slide:** Bảng `Input A` (`origin, destination`, `vehicle: enum 3`, `rain: enum 4`, `depart_time: datetime`) và hộp `Output` (`P_short, P_safe`, `Δ distance`, `risk reduction`, `steps`, `branch: enum 5`, `warning: Optional[str]`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu người dùng gõ câu thiếu giờ xuất phát hoặc thiếu loại xe thì `Input A` điền thế nào?*→ Hệ thống dùng giá trị mặc định an toàn: giờ xuất phát lấy **thời điểm hiện tại (giờ Việt Nam UTC+7)**, loại xe mặc định là **Xe tay ga (`15 cm`)** *(mức chặt nhất để ưu tiên an toàn cho số đông)*, lượng mưa gọi từ **Open-Meteo** nếu không chỉ định tay. Nếu thiếu `origin` hoặc `destination` (hoặc địa điểm mơ hồ / cách cạnh đường `> 100 m`), nhánh `branch` tự rẽ sang `CLARIFY` để hỏi lại.
  - *Thứ tự ưu tiên của `branch` trong code là gì?*
    → Trong `DeterministicRouter` (`src/deterministic/router.py`), thứ tự kiểm tra bắt buộc là: `REFUSE → REPORT → CLARIFY → WARN → COMPUTE` (chặn từ chối/injection/ngoài vùng Q7–Q8–Nhà Bè trước rồi mới xử lý báo ngập, hỏi lại, cảnh báo và tính đường).

### Slide 7 — Chuẩn bị Input B *(trước khi người dùng hỏi)*

- **Trên slide:** 4 bảng dữ liệu tiền xử lý: `OSM roads` (`8.620` đường · `45.761` phân đoạn), `Phú An tide forecast` (`2.496` giờ, `20 Oct 2026 – 31 Jan 2027`), `Sink depth` (`sink_depth: float`, `R ∈ [0, 1]`), `Flood reports` (`user_feedback: list[Report]`).
- **Tiểu tiết thầy có thể hỏi:**
  - *`2.496` giờ tương ứng bao nhiêu ngày, tại sao không lưu ít hơn?*→ `2.496 / 24 = 104` ngày (`20/10/2026` đến `31/01/2027`), phủ hơn 3 chu kỳ trăng (`~29,5` ngày/chu kỳ) qua trọn mùa triều cường cuối năm ở Nam Bộ. Nếu người dùng chọn ngày ngoài khoảng này, `tide_lookup.py` tự ánh xạ theo chu kỳ bán nhật triều (`15` ngày) để vẫn trả về mực triều hợp lệ.
  - *`8.620` đường nhưng sao lúc tìm đường lại có `45.761` phân đoạn?*
    → Mỗi đường trong `road_master` (`8.620` cạnh OSM gốc) có chiều dài khác nhau; các cạnh `> 100 m` được `EdgeSplitter` cắt thành các tiểu đoạn `50–100 m` lưu trong `routing_edges` theo quan hệ `1–N`, nâng tổng số phân đoạn lên `45.761` (nối giữa `28.455` đỉnh).

### Slide 8 — Bốn trụ cột nhìn tổng quan *(liên hệ ví dụ trên lớp)*

- **Trên slide:** Bảng so sánh 4 trụ cột với bài giảng định tuyến mạng (`Centralized -> Distributed Bellman-Ford`, `|V|-1 rounds`, `Routers -> V`, `Distance-vector routing`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Trong bảng ghi `~6.9 ms per pass, ~53 ms with recalibration`. Một lượt bình thường có cần `53 ms` không?*
    → Không. Nếu tuyến an toàn ngay từ đầu đã có `detour ≤ 50%` (`OPTIMAL_WITHIN_BOUND`), chỉ mất `~6,9 ms` cho Dual-Dijkstra. Chỉ trong trường hợp tuyến an toàn bị vòng quá `50%` và kích hoạt vòng lặp hiệu chỉnh thử lại 27 cặp `(β, γ)` thì tổng thời gian mới lên khoảng `~53 ms` (vẫn gần ngưỡng mục tiêu `50 ms`).

### Slide 9 — Trụ cột 1: Phân rã *(Decomposition — 7 bước & AI ở hai đầu)*

- **Trên slide:** `Request [Lâm] → Understand [Quốc] → Route [Huy] → Compute [Nhật, Hải] → Reason [Huy] → Verify [Huy] → Respond [Quốc, Lâm]`; 5 kiểu phân rã (`Functional, Temporal, Structural, Data-driven, Object-oriented`); tiêu chí dừng chia.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu bước 2 `Understand` dùng AI (Groq/Gemini) bị mất mạng hoặc quá giới hạn API thì sao?*→ `IntentExtractor` tự động hạ cấp về **bộ luật Regex tĩnh (`fallback_rules.py`)** trong `< 2 ms`, vẫn nhận diện từ điển `80+` địa danh, viết tắt (`Q7, Q8, ĐH TĐT, Vision...`), mẫu *"từ A đến B"* và chuyển qua cùng schema **Pydantic v2** như bình thường.
  - *Nếu AI ở bước 7 `Respond` nói sai số liệu thì xử lý thế nào?*→ Các con số định tuyến (mét, phần trăm rủi ro, độ sâu, cảnh báo) được khóa cứng bằng **template tất định** từ dữ liệu đã qua Bước 6 `Verify`; phần AI chỉ viết câu tóm tắt ngắn (`≤ 180 ký tự`) không bao giờ được tự sinh tuyến hay sửa số liệu.
  - *Tiêu chí "khi nào dừng phân rã" lấy từ bài giảng nghĩa là sao?*
    → Dừng khi mỗi bước đạt **Single Responsibility** (chỉ 1 nhiệm vụ: trích ý định / rẽ nhánh / tìm đường / hậu kiểm...), giải thích được trong 1 câu, viết unit test độc lập được, và 5 thành viên làm song song không giẫm chân nhau.

### Slide 10 — Trụ cột 2: Quy trình Nhận diện Mẫu *(5 bước)*

- **Trên slide:** `1. Techniques → 2. Observations → 3. Patterns → 4. Evidence → 5. Solutions` + định nghĩa trích từ bài giảng.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao `Techniques` phải đặt trước `Patterns`?*
    → Để tránh bị thầy bắt bẻ *"nghĩ ra pattern trước rồi mới gán lý thuyết"*. Nhóm chạy **5 kỹ thuật tìm mẫu** lên dữ liệu thật trước (`Observations`), thấy hiện tượng lặp lại rõ bằng số liệu thì mới quy nạp thành `5` mẫu `A1–A3, B1–B2`, rồi mới thiết kế giải pháp cho từng mẫu.

### Slide 11 — Bước 1–2: Áp dụng 5 Kỹ thuật Nhận diện Mẫu

- **Trên slide:** Bảng 5 kỹ thuật (`Feature extraction`, `Grouping & classification`, `Trend & sequence`, `Template matching`, `Regular expressions`), ví dụ lớp học (`Spam filter`, `Shopping`, `Next-word`, `Face ID`, `Email validator`), và cột `Feeds`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao dòng 4 (`Template matching`) cột `Feeds` lại ghi `"efficiency (a benefit, not a pattern)"`?*
    → Rất tinh tế: *Template matching* (nhận ra bài toán tìm đường giống bài toán *Shortest Path*, và làm mượt tin báo giống công thức *ước lượng RTT trong TCP*) là kỹ thuật đối chiếu với **lời giải đã biết sẵn**, giúp nhóm **tái sử dụng thuật toán Dijkstra và EWMA** để đạt lợi ích **hiệu quả (`efficiency`)** chứ bản thân nó không tạo ra một mẫu dữ liệu mới như `A1–B2`.

### Slide 12 — Bước 3–4: Tổng hợp 5 Mẫu (`A1–A3`, `B1–B2`)

- **Trên slide:** Bảng tóm tắt 5 mẫu + Benefits (`efficiency`, `prediction`) + Reasoning (`inductive` cho mọi mẫu; `B2` có thêm `abductive`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao `B2` vừa là quy nạp (`inductive`) vừa là giả định (`abductive`)?*
    → Quy nạp ở chỗ nhìn chuỗi dữ liệu lịch sử thấy tin báo thật hay đi thành chùm nhiều tin trong 1 giờ còn tin đơn lẻ hay sai. Còn **giả định (`abductive`)** diễn ra tại thời điểm vận hành: khi thấy `≥ 3` người cùng báo ngập ở cùng đoạn trong `60` phút, hệ thống suy luận **nguyên nhân hợp lý nhất (*best explanation*)** là đoạn đường đó thực sự đang ngập (dù vẫn có xác suất nhỏ là tin giả có phối hợp).
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596

---

## 🔹 LINE 2 — SLIDES 13–20 *(Phụ trách chính: Nguyễn Hoàng Nhật)*

### Slide 13 — Bằng chứng Mẫu `A1` *(Bẫy đường ngắn)*
<<<<<<< HEAD

- **Trên slide:** Mặt cắt dọc `Lotte Mart D7 → TDTU`, mưa lớn, xe ga: đường đỏ `850 m` ở cao độ `~1,3 m`, mặt nước `~2,5 m` (`sâu ~1,2 m`); đường xanh `3,5 km` (`sâu ~35 cm`), vạch chấm ngưỡng `15 cm`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Khoan, ở hình Slide 13 em nói "safe: about 35 cm", nhưng xe tay ga chỉ chịu được `15 cm`, vậy sao đường xanh vẫn đi qua đoạn `35 cm`?*
    → Đây là câu bắt lỗi rất sắc nếu nhìn kỹ hình! Trên mặt cắt minh họa đó (kịch bản mưa cực đoan `1.2 m` ở đường ngắn), ngay cả đường vòng dài nhất (`3,5 km`, đi qua rìa thấp `~2,15 m`) ở đoạn giữa vẫn có phần ngập `~35 cm > 15 cm`. Do đó hệ thống rơi vào tầng **`RELAXED_FALLBACK`** (nới lỏng tỉa cứng để không bị đứt mạng), chọn tuyến ít ngập nhất (`35 cm` thay vì `1,2 m`) và gắn cờ **`reference_only` + cảnh báo đỏ `WARN`** (y hệt cảnh báo thực tế ở Slide 3!).

### Slide 14 — Từ Mẫu `A1` sang Lời giải *(Abstraction → Algorithm → Solution)*

- **Trên slide:** Quy đổi rủi ro thành "mét tương đương" $W$, chạy Dijkstra `2` lần (`L` và `W`), trả song song `2` tuyến và mức đánh đổi (`+2.65 km` đổi `-85.9%` rủi ro).
- **Tiểu tiết thầy có thể hỏi:**
  - *Có gộp 2 lần chạy thành 1 lần được không? Nếu hai tuyến trùng nhau 100% thì sao?*
    → Không gộp được vì `P_short` tối ưu độ dài thuần `L` (tìm cận dưới khoảng cách để tính `% detour` và làm đối chứng cho người dùng), còn `P_safe` tối ưu trọng số phạt `W`. Nếu trời khô ráo và không ngập (`P_short == P_safe`), giao diện tự nhận biết 2 tuyến trùng nhau và thông báo tuyến ngắn nhất cũng chính là tuyến an toàn.

### Slide 15 — Công thức Trọng số $W$ từng phần tử

- **Trên slide:** Công thức $W = L \times (1 + \gamma \times \min(4, \beta \times R) \times \text{vehicle\_factor})$ + bảng biến + 3 ví dụ cho đoạn `80 m` (`98`, `260`, `440`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Vì sao bảng ghi `vehicle_factor: 1 to 3` ("nếu nước sâu hơn gầm xe"), trong khi Bước Prune đã cắt bỏ đoạn sâu hơn gầm xe rồi?*→ Bình thường (`depth ≤ safe_clearance`), `vehicle_factor = 1.0`. Nhưng khi đồ thị bị đứt mạng phải bật **`RELAXED_FALLBACK`** (giữ lại đoạn sâu hơn gầm xe để tìm đường ít ngập nhất), code trong `pathfinder.py:1651` tính `vehicle_factor = 1.0 + min(2.0, (depth/C_v - 1.0) * 0.5)` — giá trị chạy mượt từ **`1,0` đến tối đa `3,0`** để đẩy Dijkstra né tối đa những đoạn sâu vượt gầm xe đó. *(Ngoài ra, với xe gầm cao `25 cm` / `45 cm` khi nước còn dưới ngưỡng, `pathfinder.py:1657` còn nhân hệ số giảm nhẹ `clearance_scale = min(1.0, (0.15 / C_v) * (0.4 + 0.6 * depth/C_v))` để ô tô không bị phạt gắt vô lý như xe tay ga).*
  - *Tại sao phải có chốt chặn $\min(4, \beta \times R)$ ở `+400%`?*→ Khi $R = 1,0$ và $\beta = 4,5$, không có `min(4, ...)` thì phạt sẽ tăng lên theo hàm nhân không kiểm soát (đặc biệt khi nhân thêm $\gamma = 2$ và `vehicle_factor = 3` có thể lên gấp `28` lần), khiến thuật toán bẻ vòng tuyến đường đi xa vô lý qua nửa thành phố chỉ để né một đoạn hơi ẩm.
  - *Kiểm tra nhẩm 3 phép tính cột phải:*
    - `Dry (R = 0.05), medium rain (γ = 1)`: `80 * (1 + 1 * min(4, 4.5*0.05) * 1) = 80 * 1.225 = 98` (đúng).
    - `Risky (R = 0.5), medium rain (γ = 1)`: `80 * (1 + 1 * min(4, 2.25) * 1) = 80 * 3.25 = 260` (đúng).
    - `Risky (R = 0.5), heavy rain (γ = 2)`: `80 * (1 + 2 * 2.25 * 1) = 80 * 5.5 = 440` (đúng — trông gấp `5,5` lần chiều dài thật!).

### Slide 16 — Bằng chứng Mẫu `A2` *(Rốn trũng cục bộ)*

- **Trên slide:** Hình cắt dọc giữa hai ngã tư `Junction u` và `Junction v`, đường nét đứt nối thẳng `u–v`, độ trũng $\Delta h$ của rốn trũng `~80 m`, thanh dưới cắt `50–100 m` chỉ đoạn xanh bị trũng.
- **Tiểu tiết thầy có thể hỏi:**
  - *Công thức chính xác tính $\Delta h$ trên đoạn đường cong/dốc giữa hai giao lộ là gì?*→ Trong `compute_relative_sink_depth` (`src/deterministic/edge_splitter.py`), nhóm **nội suy tuyến tính** cao độ tham chiếu dọc theo vị trí tương đối `fraction ∈ [0, 1]` giữa hai đầu đường: `h_ref = h_u + (h_v - h_u) * fraction`, rồi tính `Δh = max(0, h_ref - h_segment)`. Nhờ nội suy theo `fraction` (không phải lấy trung bình cố định), một con đường dốc đều sẽ có `Δh = 0`, không bị báo trũng nhầm!
  - *Từ $\Delta h$ suy ra rủi ro $R$ thế nào?*
    → Trong hàm đó (`edge_splitter.py:138-142`): nếu `Δh ≤ 0`, `R = 0,05` (nền tối thiểu); nếu `Δh > 0`, `R = min(1.0, max(0.05, round(Δh / 1.50, 2)))` (chuẩn hóa theo ngưỡng trũng sâu tham chiếu `1,50 m`).

### Slide 17 — Từ Mẫu `A2` sang Lời giải *(Edge Splitting `50–100 m`)*

- **Trên slide:** Cắt cạnh `> 100 m` thành tiểu đoạn `50–100 m` một lần lúc tiền xử lý; chi phí lúc chạy truy vấn = `0`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Đoạn đường cong thì cắt bằng cách nào, chia làm mấy đoạn?*→ Dùng `shapely.ops.substring` cắt theo **độ dài dọc đường cong thật (`LineString` WKT)** chứ không cắt đường thẳng nối 2 đầu. Số đoạn cắt tính bằng `max(1, round(L / 75.0))` (hoặc đảm bảo mỗi đoạn nằm trong `[50 m, 100 m]`), khớp vừa với `2–3` ô lưới DEM (`30 m × 30 m`).
  - *Tại sao không cắt mịn `10 m` cho chính xác hơn?*
    → Dữ liệu vệ tinh FABDEM/Copernicus gốc có kích thước ô **30 m × 30 m**. Cắt xuống `10 m` sẽ tạo `~3` đoạn liên tiếp đọc cùng 1 giá trị DEM (nội suy ảo, không tăng độ chính xác) mà lại làm số cạnh tăng gấp 5–7 lần, phá vỡ mục tiêu tốc độ `< 50 ms`.

### Slide 18 — Bằng chứng Mẫu `A3` *(Triều cường + Mưa)*

- **Trên slide:** `2.496` giờ lịch triều Phú An (`20 Oct 2026 – 31 Jan 2027`), biểu đồ trái `10–11 Nov` (2 đỉnh/ngày quanh `05:00` và `17:00`, vạch cam `1,40 m`), biểu đồ phải (`2–12 giờ/ngày` $\ge 1,40\text{ m}$, lặp mỗi `~2` tuần), chú thích đo theo mốc **Hòn Dấu**.
- **Tiểu tiết thầy có thể hỏi:**
  - *Phân biệt `1,35 m` và `1,40 m` trên slide?*→ `1,40 m` (mốc Hòn Dấu) là **ngưỡng Báo động I** chính thức của TP.HCM *(BĐ I: `1,40 m`, BĐ II: `1,50 m`, BĐ III: `1,60 m`, Trên BĐ III: `≥ 1,70 m`)*. Tuy nhiên thực tế tại các tuyến trũng ven sông rạch Q7–Q8–Nhà Bè (như Trần Xuân Soạn, Huỳnh Tấn Phát), nước đã bắt đầu tràn mặt đường thấp từ mốc **`1,35 m`** Hòn Dấu nên công thức độ sâu lấy ngưỡng kích hoạt là `1,35 m`.
  - *Còn hệ số bù `C = -0,18 m` (Hòn Dấu → EGM2008) nằm ở đâu?*→ Trong `src/database/tide_lookup.py`, mỗi dòng lịch triều lưu cả `muc_nuoc_hon_dau` và `muc_nuoc_egm2008 = muc_nuoc_hon_dau - 0,18 m` để khi đối chiếu trực tiếp lên cao độ mặt đất DEM (chuẩn Geoid EGM2008) ở Tab 3 không bị lệch cao ảo thêm `18 cm`.
  - *Tại sao chu kỳ triều mạnh lặp lại đúng ~2 tuần?*
    → Vì bán nhật triều không đều chịu điều biến của chu kỳ Mặt Trăng (`~29,5` ngày — ngày Mùng 1 và Rằm âm lịch, mỗi đợt triều cường cách nhau `~14,76` ngày).

### Slide 19 — Từ Mẫu `A3` sang Lời giải *(Binary Search & Pruning)*

- **Trên slide:** Tra cứu nhị phân `O(log N)` (~`11` bước cho `2.496` giờ), ước lượng độ sâu từng đoạn rồi tỉa bỏ đoạn sâu quá gầm xe.
- **Tiểu tiết thầy có thể hỏi:**
  - *Chính xác logarit của `2.496` là bao nhiêu?*→ $\log_2(2496) \approx 11,28$, tức tìm kiếm nhị phân (`bisect_left` trong `tide_lookup.py`) chỉ mất tối đa **`11–12` phép so sánh** thay vì duyệt tuyến tính tối đa `2.496` dòng.
  - *Nếu người dùng chọn giờ lẻ như `17:35` trong khi bảng triều lưu theo giờ chẵn (`17:00`, `18:00`) thì sao?*
    → Sau khi dùng Binary Search `O(log N)` tìm được hai mốc kẹp `r_floor` (`17:00`) và `r_ceil` (`18:00`), `tide_lookup.py:365-374` **nội suy tuyến tính `O(1)`** theo tỉ lệ phút (`alpha = 35 / 60`) để ra mực triều chính xác tại `17:35`.

### Slide 20 — Công thức Độ sâu Ngập từng phần tử

- **Trên slide:** $\text{depth} = 0,25 \times \gamma \times \text{sink} + \max(0, (\text{tide} - 1,35) \times 0,5)$ + biểu đồ `Same road, two tides` (`sink = 0,20 m`, mưa to $\gamma = 2$: triều `1,20 m` → `10 cm`, triều `1,75 m` → `30 cm`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao chọn `0,25` cho phần mưa và `0,5` cho phần triều?*→ Nói thẳng như bảng slide ghi (*"our estimate"*): đây là **tham số mô hình thực nghiệm** chứ không phải phương trình thủy lực giải cống.
    - Với mưa: $\gamma \in \{0; 0,5; 1; 2\}$, nhân `0,25` nghĩa là khi mưa vừa ($\gamma = 1$) nước đọng lấp `25%` chiều sâu hố trũng (`sink`), còn khi mưa rất to ($\gamma = 2$) lấp tối đa `50%` hố trũng (phần còn lại thoát qua rãnh/cống).
    - Với triều: khi triều vượt `1,35 m`, chỉ **một nửa (`× 0,5`)** phần vượt dâng lên mặt đường đô thị do có đê bao, cống ngăn và độ suy giảm từ bờ sông vào trong phố.
  - *Nếu đoạn đường đã có giá trị độ sâu đo/báo ngập trực tiếp (`water_depth_m`) thì có tính lại bằng công thức này không?*
    → Không! Trong `route_verifier.py:22-23`, nếu cạnh có sẵn `water_depth_m` thì **ưu tiên dùng thẳng độ sâu đó**, chỉ dùng công thức ước lượng khi chưa có số đo trực tiếp.
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596

---

## 🔹 LINE 3 — SLIDES 21–26 *(Phụ trách chính: Nguyễn Văn Hải)*

### Slide 21 — Bằng chứng Mẫu `B1` *(Ngưỡng đi vòng +50%)*
<<<<<<< HEAD

- **Trên slide:** Ghi rõ *"Our own assumption, not a survey"*, thử nghiệm `100` trips (`75` có mưa) giữa `16` địa điểm: `β = 0%` → `-26,2%` risk / `+35,7%` detour; `β = 450%` → `-39,6%` risk / `+48,5%` detour.
- **Tiểu tiết thầy có thể hỏi:**
  - *Ơ kìa! Nếu `β = 0% (length only)` tức là không phạt rủi ro ngập, tại sao rủi ro ngập vẫn giảm tới `-26,2%` và vẫn đi vòng `+35,7%`?*→ Câu hỏi cực bén! Lý do là ở Bước 2 (**Prune**), hệ thống **đã cắt bỏ trước các đoạn ngập vượt quá gầm xe** trên đồ thị rồi mới chạy Pass 2! Nên ngay cả khi đặt trọng số phạt `β = 0` trên đồ thị đã tỉa đó, tuyến đường bắt buộc phải vòng qua chỗ ngập vượt gầm xe, tạo ra mức giảm rủi ro `-26,2%` và đi vòng `+35,7%`. Tăng `β` lên `450%` giúp né tiếp cả những đoạn ngập *mấp mé dưới gầm xe* có rủi ro cao, đẩy mức giảm rủi ro lên `-39,6%` trong khi độ vòng vẫn giữ đẹp dưới `50%` (`+48,5%`).
  - *Vì sao nói "Our own assumption, not a survey"?*
    → Trong môn Tư duy Tính toán, thầy yêu cầu trung thực về nguồn dữ liệu: nhóm không đi phát phiếu khảo sát 500 người dân, mà đặt ngưỡng `+50%` như giả định hợp lý (ví dụ đi `2 km` thay vì `1,3 km` còn chấp nhận, chứ vòng lên `6 km` người dân sẽ tắt app quay lại đường cũ), rồi dùng mô phỏng `100` chuyến để kiểm chứng.

### Slide 22 — Từ Mẫu `B1` sang Lời giải *(Pareto & `27` phép thử)*

- **Trên slide:** Kiểm tra `detour ≤ 50%`, nếu vượt thì hạ `β` và `γ` tối đa **`27` lần**, còn vẫn vượt thì *"safety first"* + cảnh báo rõ.
- **Tiểu tiết thầy có thể hỏi:**
  - *Con số **`27` phép thử** lấy ở đâu ra, tại sao không phải `25` hay `30`?*→ Trong `pathfinder.py:461-464`, lưới tinh chỉnh gồm **7 mức `β`** (`4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5`) nhân **4 mức thu nhỏ `γ_scale`** (`1.0, 0.75, 0.5, 0.3`) = **`28` tổ hợp**. Trừ tổ hợp gốc `(4.5, 1.0)` đã chạy ở lượt Pass 2 đầu tiên, còn lại đúng **`28 - 1 = 27` phép thử**!
  - *Trong 27 phép thử đó, hệ thống chọn tuyến đầu tiên đạt `≤ 50%` hay quét hết?*
    → Trong `calibrate_beta_and_gamma` (`pathfinder.py:2454-2473`), nếu lượt gốc `(4.5, 1.0)` đã `≤ 50%` thì dừng ngay (không chạy loop). Còn nếu phải vào loop `27` cặp, code chạy qua các cặp trong lưới để chọn nghiệm thỏa đồng thời **`detour ≤ 50%`**, **`cand_risk < shortest_risk`**, và **rủi ro `cand_risk` thấp nhất** (`best_bounded_risk`), chứ không chọn đại phương án sát ngưỡng mà rủi ro vẫn cao.

### Slide 23 — Bằng chứng Mẫu `B2` *(Tin báo cộng đồng nhiễu)*

- **Trên slide:** Mẫu `"<road> ngập N cm"`, tách `(road, depth, time)`; minh họa `Road 1` (`3` chấm trong `60` phút) vs `Road 2` (`1` chấm đơn lẻ).
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu người dùng gõ kiểu khác như "nước ngập tới đầu gối", "nước rút khô ráo rồi" hoặc "ngập 0.4 m" thì Regex có nhận không?*
    → Bộ chuẩn hóa đầu vào hỗ trợ cả báo cáo không nêu số cm chính xác thông qua `FloodReportStatus` (`DRY = 0 cm`, `SHALLOW: 0–20 cm / "ngập nửa bánh"`, `DEEP: > 20 cm / "lụt bánh / chết máy"`), đồng thời `parse_depth` trong `pipeline_schemas.py` chuẩn hóa dấu phẩy thập phân và chặn ngoài biên `[0, 200] cm`.

### Slide 24 — Từ Mẫu `B2` sang Lời giải *(EWMA & Gắn đúng đoạn `50–100 m`)*

- **Trên slide:** Regex đọc báo cáo, `EWMA` làm mượt độ ngập, luật `≥ 3` báo cáo trong `60` phút, ghép đúng đoạn `50–100 m` trong bán kính `≤ 60 m` theo GPS hoặc địa chỉ.
- **Tiểu tiết thầy có thể hỏi:**
  - *Công thức EWMA cụ thể làm mượt biến nào trong CSDL?*→ Trong `DatabaseManager` (`src/database/db_manager.py:1036`), công thức `new_h_e = (1 - α) * prev_h_e + α * crowd_h_e` với **`α = 0,35`** cập nhật trực tiếp điểm ngập lịch sử `historical_flood_score` / `risk_score` của đúng tiểu đoạn **`sub_edge_id`** trong `routing_edges` (rồi đồng bộ lên đồ thị RAM trong `FloodAwarePathfinder`).
  - *Tại sao phải có luật "chỉ định vị được mới tính vào đồng thuận (`≤ 60 m`), còn chỉ gõ tên đường thì không"?*
    → Đường Nguyễn Hữu Thọ hay Huỳnh Tấn Phát dài nhiều km — chỉ một đoạn `80 m` ngập mà người dân gõ *"Huỳnh Tấn Phát ngập 40cm"* không kèm số nhà/GPS thì không biết đoạn nào. Nếu áp dụng bừa lên cả con đường dài sẽ làm tê liệt bản đồ; nên `report_locator.py` dùng chỉ mục không gian **`STRtree`** tìm đoạn gần nhất trong bán kính `≤ 60 m` từ GPS hoặc địa chỉ đã định vị; nếu không có tọa độ thì báo cáo vẫn lưu ở trạng thái `unlocated` (`routing_eligible = False`) để tham khảo chứ không đổi tuyến đường.

### Slide 25 — Tổng hợp Trụ cột 3: 5 loại Abstraction + Chỉ số Rủi ro $R$

- **Trên slide:** Bảng 5 loại chuẩn trên lớp (`Entity, Generalization, Data, Functional, Layered`) + dòng `Plus: one risk score R ∈ [0, 1]` (`0.85` điểm trũng sâu, `0.20` ven kênh, `0.05` nền cao).
- **Tiểu tiết thầy có thể hỏi:**
  - *Phân biệt `Entity` vs `Data` vs `Generalization` trong hệ thống này?*→ `Entity` là rút gọn **từng đối tượng riêng lẻ** (một chiếc xe chỉ còn 1 số gầm xe `15/25/45`; một tin báo chỉ còn bộ ba `(đường, độ sâu, giờ)`). `Data` là chọn **cấu trúc dữ liệu chung** cho toàn bài toán (`đồ thị G(V, E, W)`). `Generalization` là **tham số hóa** để dùng 1 công thức chung $W(s)$ thay vì viết luật riêng cho từng con đường.
  - *Ba mức `0.85 / 0.20 / 0.05` lấy ở đâu?*
    → Đó là các mức đại diện cho cấu hình rủi ro trên bản đồ: `0,05` là mức nền tối thiểu cho đoạn đường cao không trũng (`delta_h ≤ 0` trong `edge_splitter.py:139`), `0,20` tương ứng vùng trũng nhẹ / ven kênh (`delta_h ~ 0,3 m`), và `0,85` là các điểm rốn ngập sâu lịch sử (`demo_scenarios.py:303`).

### Slide 26 — Trụ cột 4: Thuật toán `6` bước & Tính chất *(Deterministic / Scalable / Reasoning)*

- **Trên slide:** Sơ đồ 4 hộp (`Pass 1 → Prune → Pass 2 → Check`) + 6 bước chạy + công thức `detour = (L_safe - L_short) ÷ L_short` + `deductive` & `deontic`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu ở Bước 2 ("Remove deep segments"), sau khi xóa hết đoạn ngập mà từ A đến B không còn bất kỳ đường nối nào (`NetworkXNoPath`) thì máy chạy thế nào ở bước sau?*→ Đúng như câu ở Bước 2 trên slide: *"If no way is left, keep them all"*. Hệ thống kích hoạt nhánh **`RELAXED_FALLBACK`** trên đồ thị đầy đủ (nhưng vẫn giữ `vehicle_factor ∈ [1, 3]` để phạt rất nặng các đoạn vượt gầm xe), tìm lộ trình ít ngập nhất có thể, và ở Bước 6 (`route_verifier.py`) bắt buộc gắn `route_status = "reference_only"` kèm cảnh báo để không bao giờ nói dối là đường đi qua an toàn.
  - *Ở mẫu số của công thức `detour` tại sao chia cho `L_short` mà không chia `L_safe`?*
    → Vì `L_short` là chuẩn gốc (baseline ngắn nhất). Ví dụ `850 m → 3.500 m` thì `detour = (3500 - 850) / 850 = +311,8%`, đọc trực diện là *"dài hơn tuyến ngắn nhất bao nhiêu %"*.
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596

---

## 🔹 LINE 4 — SLIDES 27–32 *(Phụ trách chính: Phan Đình Quốc)*

<<<<<<< HEAD
### Slide 27 — Kết quả Triển khai & Kiểm thử *(Action Phase)*

- **Trên slide:** `-39.6%` risk (`75` rainy trips, `β = 450%`), `+48.5%` detour, `~6.9 ms / ~53 ms`, `1,324 / 1,324` pytest (`52` files), bảng đo trên đồ thị đầy đủ (`28,455` vertices, `45,761` segments, `8,620` roads) ngày `12 Nov 2026`; ca đơn `Lotte Mart D7 → TDTU`: `850 m vs 3.50 km`, `-85.9%`, `45 ms`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao ghi "100 trips, 75 rainy trips" mà `-39.6%` lại tính trên 75 chuyến?*→ Trong `100` cặp thử nghiệm giữa `16` địa điểm với `4` mức mưa (`None, Light, Medium, Heavy`), có `25` chuyến ở kịch bản trời không mưa (`None`, lúc không ngập nên `P_safe ≈ P_short`, risk reduction = `0%`). Tính trung bình mức giảm rủi ro trên **`75` chuyến có mưa** mới phản ánh đúng hiệu quả tránh ngập (`-39,6%`) mà không bị pha loãng bởi 25 chuyến trời nắng; còn tổng cộng cả 100 chuyến vẫn dùng để kiểm tra ổn định tốc độ & detour.
  - *Ca đơn `Lotte Mart → TDTU` tốn `45 ms` là do đâu, còn `~6,9 ms` là lúc nào?*→ `~6,9 ms` là thời gian chạy thuần một cặp Dual-Dijkstra không hiệu chỉnh (hoặc các tuyến tìm ra ngay ở lần thử đầu); còn `Lotte → TDTU` có detour `+311,8% > 50%` nên buộc phải chạy qua vòng quét `27` phép thử hiệu chỉnh Pareto rồi mới chốt tuyến an toàn, nên mất `45 ms` (vẫn dưới mục tiêu `50 ms`).
  - *`1.324` ca pytest kia kiểm tra những gì, chạy mất bao lâu?*
    → Trải rộng trên `52` file test bao phủ: lõi tìm đường & tỉa cạnh, quy đổi cao độ/triều, nội suy & ước lượng độ sâu, đồng thuận EWMA & định vị `STRtree`, điều phối 5 nhánh `DeterministicRouter`, phòng thủ `Guardrails` (chống Prompt Injection), hồi quy giao diện/biểu đồ 3D và chế độ ngoại tuyến. Toàn bộ chạy **offline 100%** (mock API ngoài).

### Slide 28 — Vòng lặp Tư duy *(Cách tư duy nhóm tiến hóa qua 6 bước)*

- **Trên slide:** 6 cặp *"We first thought… → What we saw & changed → Pillar · reasoning"* + chu trình `design → implement → simulate → find a new pattern → refine`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nêu 1 ví dụ cụ thể về "simulate → find a new pattern → refine" từ bảng này?*
    → Rõ nhất là dòng cuối (`Any β will do → β = 450%`): ban đầu chọn bừa $\beta$, nhưng khi **mô phỏng `100` chuyến** vẽ đường cong đánh đổi Pareto (biểu đồ trong Tab/báo cáo), nhóm phát hiện mức giảm rủi ro **bão hòa sau $\beta = 4,5$ (`450%`)** (đỉnh hiệu suất rủi ro quanh `40,79%`, tăng $\beta$ thêm chỉ làm đường vòng dài hơn chứ hầu như không giảm thêm rủi ro) → từ đó mới quay lại chốt $\beta^* = 4,5$.

### Slide 29 — Mối quan hệ Tương tác giữa 4 Trụ cột

- **Trên slide:** Chiều xuôi `1 → 2 → 3 → 4` và 2 mũi tên phản hồi ngược `4 → 2 Feedback` ($\beta$ ở `450%`) và `2 → 1 Feedback` (`A3` dẫn tới tách bài toán tĩnh trước / động sau).
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu bỏ mũi tên `2 → 1 Feedback` thì kiến trúc bị ảnh hưởng gì?*
    → Nếu không nhìn ra mẫu `A3` (triều lặp theo giờ xuất phát), có thể nhóm sẽ nhúng cứng một bản đồ ngập cố định hoặc mỗi giờ lại dựng lại toàn bộ đồ thị SQLite từ đầu. Phản hồi `2 → 1` giúp thiết kế giữ **1 đồ thị nền tĩnh dùng chung trong RAM** (`Input B`) và chỉ cập nhật lớp triều theo giờ lúc truy vấn.

### Slide 30 — Ma trận 6 Chế độ Suy luận *(Reasoning Modes)*

- **Trên slide:** `Inductive`, `Deductive`, `Abductive`, `Probabilistic`, `Deontic`, `Spatial & temporal` gắn ví dụ & trụ cột.
- **Tiểu tiết thầy có thể hỏi:**
  - *Phân biệt thật gọn **Deductive** vs **Deontic** trong FloodAware?*→ **Diễn dịch (`Deductive`)** là suy luận logic *nếu điều kiện vật lý đúng thì kết quả tất yếu xảy ra*: "nước sâu hơn gầm xe (`depth > C_v`) → đoạn đó không đi qua được nên tỉa khỏi đồ thị". Còn **Chuẩn mực (`Deontic`)** là *luật quy ước nghĩa vụ / cấm đoán để đảm bảo an toàn*: "AI **bị cấm** tự tính đường; mọi tuyến vòng `> 50%` **bắt buộc phải** gắn cảnh báo".
  - *Ở bước 2 `Understand`, tại sao lại là **Abductive**?*
    → Khi người dùng gõ câu ngắn viết tắt như *"Mưa lớn đi Vision từ Lotte Q7 qua ĐH TĐT lúc 5h chiều"*, hệ thống suy đoán bộ giá trị có khả năng đúng cao nhất (`Vision → xe tay ga`, `5h chiều → 17:00`, `Lotte Q7 → Lotte Mart Quận 7`). Để không đoán sai nguy hiểm, nếu độ tin cậy/tọa độ mơ hồ (`> 100 m`), router chặn lại bằng nhánh `CLARIFY` để hỏi lại.

### Slide 31 — Chốt bài: 3 Tham số & Tóm tắt 4 Trụ cột

- **Trên slide:** `β = 450%`, `α = 0.35`, `15 / 25 / 45 cm safe depth`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu muốn mở rộng bài toán hoặc đổi thành phố khác (như Hà Nội không có bán nhật triều mạnh như Sài Gòn), 3 tham số nào cần chỉnh lại?*
    → `15 / 25 / 45 cm` là đặc tính xe cộ nên giữ nguyên toàn quốc; `α = 0,35` tùy độ nhiễu cộng đồng vẫn dùng tốt; riêng **`1,35 m` (mực tràn triều Phú An)** và **hệ số bù trắc địa `C = -0,18 m`** là đặc thù Nam Sài Gòn (mốc Hòn Dấu ↔ Geoid EGM2008), còn $\beta^*$ cần mô phỏng lại theo mật độ mạng đường địa phương để cân bằng trần detour `50%`.
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596

---

## 🖥️ PHẦN BỔ SUNG: TIỂU TIẾT LIVE DEMO 4 TAB (`app.py`)

### Tab 1 — Bản đồ & Tìm đường *(Hoàng Nhật thuyết minh, Gia Huy bấm)*
<<<<<<< HEAD

- **Số liệu nền lúc chưa tìm đường:** `100` điểm ngập lịch sử (`data/raw/flood_observations.csv`, giai đoạn `2022–2026`), gợi ý `2.267` tên đường (`road_master`), hỗ trợ địa chỉ có số nhà và nút GPS *"Dùng vị trí của tôi"*.
- **Nếu thầy hỏi *"Nút Mở trong Google Maps lỡ Google Maps lại dẫn vào hẻm ngập thì sao?"*:**→ Hàm `generate_directions_url` (`src/database/google_maps_service.py`) trích tối đa **3 điểm trung gian (`waypoints`)** rải dọc theo tuyến an toàn $P_{\text{safe}}$ nhét vào link URL, ép Google Maps phải đi vòng theo đúng hành lang tránh ngập của FloodAware.
- **Nếu thầy hỏi *"Bảng 'Nếu mưa to hơn thì sao?' chạy 4 mức mưa có lâu không?"*:**
  → Không, vì cùng 1 cặp `(origin, destination)` trên đồ thị RAM sẵn, chạy 4 mức (`Không mưa / Nhỏ / Vừa / Lớn`) chỉ mất tổng vài chục mili-giây để hiển thị điểm gãy khi chuyển từ an toàn sang cần vòng.

### Tab 3 — Thủy văn & Địa hình *(Văn Hải thuyết minh)*

- **Các số liệu dễ bị soi:** Hằng số bù **`C = -0,18 m`** quy đổi từ mốc **Hòn Dấu** (thủy văn Phú An) sang mặt chuẩn **Geoid EGM2008** (cao độ số DEM), lịch triều `2.496` giờ (`104` ngày) với `5` cấp cảnh báo (`Bình thường < 1,40 m`, `BĐ I: 1,40–1,49`, `BĐ II: 1,50–1,59`, `BĐ III: 1,60–1,69`, `Trên BĐ III ≥ 1,70 m`).
- **Mô hình DEM 3D:** Vẽ bằng Plotly Surface từ cao độ các phân đoạn và địa hình quanh cung đường, trục X/Y tính bằng mét (Đông–Tây, Bắc–Nam), trục Z là cao độ mét.

### Tab 4 — Dự báo Thời tiết *(Văn Hải thuyết minh)*

- **11 phường sau sáp nhập:** Chia từ `3` địa bàn cũ (`Quận 7 cũ`: Toàn khu + `4` phường `Tân Hưng, Tân Mỹ, Tân Thuận, Phú Thuận`; `Quận 8 cũ`: Toàn khu + `3` phường `Chánh Hưng, Bình Đông, Phú Định`; `Nhà Bè cũ`: `2` xã `Nhà Bè, Hiệp Phước`).
- **Cơ chế dự phòng `4` tầng (`src/weather/forecast_service.py`):**
  1. `ok`: Nhà cung cấp chính **Open-Meteo** (lưu đệm `10` phút; có thể chọn các mô hình `best_match`, `ECMWF IFS`, `NOAA GFS`, `DWD ICON`, `JMA`) hoặc **MET Norway / yr.no** (lưu đệm `3` giờ theo chính sách API của họ).
  2. `fallback`: Nếu nguồn chính lỗi/timeout, tự chuyển sang nhà cung cấp còn lại (**Open-Meteo ⇄ MET Norway**).
  3. `stale`: Nếu cả hai API đều rớt mạng, trả dữ liệu cache cũ gần nhất kèm nhãn cảnh báo dữ liệu cũ.
  4. `offline`: Nếu chưa có cache nào, chuyển chế độ ngoại tuyến an toàn, không bao giờ làm crash app.

### Tab 2 — Trợ lý AI & Báo ngập đúng đoạn *(Đình Quốc & Gia Huy thuyết minh)*

- **Kiểm tra Prompt Injection (`src/ai/guardrails.py`):** Chạy **trước** khi gọi LLM — chuẩn hóa bỏ dấu tiếng Việt, xóa ký tự tàng hình (`zero-width \u200b-\u200f`, `bidi override \u202a-\u202e`, `BOM`), chặn các mẫu ghi đè chỉ dẫn, moi `system prompt`, `jailbreak`, `API key/.env`, `SQL injection`; và quét lại cả **output** của LLM chống lộ key.
- **Báo ngập cộng đồng (`src/database/report_locator.py` + `db_manager.py`):** Dùng `STRtree` trên `~46k` tiểu đoạn (`routing_edges`), bán kính khớp **`≤ 60 m`** -> gắn đúng **`sub_edge_id`**; chỉ cập nhật trọng số RAM bằng **EWMA (`α = 0,35`)** khi đủ **`≥ 3` báo cáo cùng loại trong `60` phút**.
=======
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
>>>>>>> 12175d90956dea84e8c095e6ae6ac8b625b3b596
