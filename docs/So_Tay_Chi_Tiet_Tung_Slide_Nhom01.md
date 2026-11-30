# 📖 SỔ TAY TRẢ LỜI TIỂU TIẾT THEO TỪNG SLIDE (32 SLIDES + LIVE DEMO)

**Đề tài:** Flood-Aware Route Assistant *(Trợ lý Tìm đường Tránh ngập 3D Nam Sài Gòn)*  
**Bộ slide đối chiếu:** `docs/FloodAware-4-Pillars-15min-v20.pdf` *(32 slides)*  
**Mục tiêu:** Tra cứu nhanh mọi con số, ký hiệu, công thức, ngưỡng mặc định, ngoại lệ và lý do thiết kế ở **từng slide** khi thầy hỏi xoáy vào tiểu tiết lúc bảo vệ. *(Tài liệu này bổ trợ cho [Bo_Cau_Hoi_Van_Dap_Theo_Phan_Nhom01.md](file:///Users/phangiahuy290407gmail.com/Desktop/%C4%90%E1%BB%93%20%C3%A1n%20TDTT/Critical/docs/Bo_Cau_Hoi_Van_Dap_Theo_Phan_Nhom01.md) chứ không thay thế).*

---

## 🔹 LINE 1 — SLIDES 1–12 *(Phụ trách chính: Phan Gia Huy)*

### Slide 1 — Trang bìa & Bản đồ minh họa
- **Trên slide:** Tiêu đề *"The shortest route is often the most flooded one"*, khu vực Q7–Q8–Nhà Bè, bản đồ `Lotte Mart Quận 7 → ĐH Tôn Đức Thắng` (`nét đứt đỏ` vs `nét xanh`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Bản đồ này vẽ bằng gì, có phải ảnh chụp Google Maps không?*  
    → Không phải ảnh Google Maps. Đây là bản đồ xuất trực tiếp từ app của nhóm (nền **Leaflet / OpenStreetMap** với thanh tỉ lệ `300 m` ở góc trái dưới), nét đường bám đúng hình học lòng đường WKT thật.
  - *Tại sao đường đỏ ngắn thẳng băng đó lại nguy hiểm dù ngay khu trung tâm Q7?*  
    → Đường đỏ đi tắt qua khu dân cư/hẻm nền thấp dọc rạch (cao độ mặt đất khoảng `1,3 m` ở kịch bản mưa ngập), còn đường xanh đi vòng theo các trục đường chính có cốt nền cao hơn (`~2,2–2,5 m`).

### Slide 2 — Định nghĩa bài toán *(Problem Definition)*
- **Trên slide:** Phát biểu 1 câu bằng chữ + 3 thẻ (`Who`, `Why it matters`, `Scope`) + phát biểu toán học `min ∑ W(s)` với ràng buộc `depth(s) ≤ safe_depth`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao Scope phải nói rõ "The depth of each low spot is our estimate, not sensor data"?*  
    → Vì TP.HCM không có cảm biến độ sâu ngập đặt dày đặc từng đoạn `50 m` công khai qua API. Nhóm ước lượng `sink_depth` từ chênh lệch cao độ DEM và kết hợp lịch sử ngập Sở Xây dựng + triều Phú An + mưa Open-Meteo. Nói rõ để đảm bảo trung thực khoa học.
  - *Mưa lấy từ đâu khi người dùng không chọn tay?*  
    → Lấy tự động từ **Open-Meteo** (hoặc dự phòng MET Norway); còn trong trường hợp người dùng nói rõ *"mưa rất to"* hay bấm nút kịch bản trên UI thì hệ thống dùng mức mưa người dùng chọn (`explicit_rain_level`).
  - *Tại sao xe tay ga lại lấy đúng mốc `15 cm`?*  
    → Xe tay ga (như Vision, Lead, SH) có bầu lọc gió và bộ truyền động CVT đặt thấp hơn cổ pô xe số (`25 cm`) và gầm ô tô con (`45 cm`); vượt khoảng `15 cm` rất dễ hút nước vào máy hoặc chết máy khi chạy qua vũng sóng nước.

### Slide 3 — Ví dụ Input / Output thực tế bằng Ngôn ngữ Tự nhiên
- **Trên slide:** Câu hỏi mẫu lúc `17h30`, mưa rất to, xe tay ga, `Lotte Mart Q7 → ĐH TĐT`; kết quả offline `850 m` (`85%` risk, trũng cực đại `1,2 m`) vs `3.500 m` (`12%` risk, `-85,9%`, `+2.650 m = +311,8%`), `4` chặng chỉ dẫn (`500 m + 1.600 m + 1.050 m + 350 m = 3.500 m`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Con số giảm rủi ro `85,9%` tính ra từ đâu?*  
    → Tính từ công thức giảm tương đối: `(85% - 12%) / 85% = 73 / 85 ≈ 85,88% ≈ 85,9%`.
  - *Tại sao tuyến khuyến nghị vẫn đi vòng tới `+311,8%` trong khi luật của nhóm là `≤ 50%`?*  
    → Vì ở tình huống cực đoan (mưa rất to + đỉnh triều `17h30` + xe tay ga `15 cm`), mọi đường vòng dưới `+50%` đều đã ngập vượt `15 cm` hoặc vẫn không qua được ngưỡng an toàn; sau khi thử đủ **27 cặp hiệu chỉnh** vẫn vượt `50%`, hệ thống ưu tiên an toàn (`SAFETY_PRIORITIZED_OVER_BOUND`) và **bắt buộc gắn `[CẢNH BÁO RỦI RO CAO]`** ở đầu câu trả lời (`Checks: Failed: detour over 50% → shown as a warning`).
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
  - *Tại sao trên slide ghi dùng **Dijkstra**, nhưng lỡ mở code `pathfinder.py` lại thấy `astar_path` / `_bidirectional_astar_flood`?*  
    → Trả lời cực chắc: Dijkstra là nền tảng lý thuyết bắt buộc (`h = 0`); trong thực thi trên đồ thị lớn `28.455` đỉnh, nhóm dùng **Bidirectional A\*** với hàm heuristic là khoảng cách đường chim bay **Haversine**. Vì mọi trọng số phạt ngập đều thỏa `$W(s) \ge L(s) > 0$` (phạt luôn dương), khoảng cách Haversine luôn là **chặn dưới chấp nhận được (*admissible lower bound*)** `h(u) ≤ L_true ≤ W_true` — do đó về mặt toán học A\* trả ra **chính xác 100% cùng nghiệm tối ưu toàn cục** như Dijkstra nhưng duyệt ít đỉnh hơn hẳn.
  - *Đỉnh và cạnh giữ thuộc tính gì trong RAM?*  
    → Trong `edge_splitter.py`, nhóm lọc cứng giữ đúng thuộc tính thiết yếu (`ESSENTIAL_NODE_ATTRS`: `y, x, elevation_m...`; `ESSENTIAL_EDGE_ATTRS`: `length_m, risk_score, sink_depth_m, sub_edge_id, geometry...`), bỏ các tag thừa từ OSM (vỉa hè, cây xanh, hàng quán, đèn đường).

### Slide 6 — Input A (từ người dùng) & Output
- **Trên slide:** Bảng `Input A` (`origin, destination`, `vehicle: enum 3`, `rain: enum 4`, `depart_time: datetime`) và hộp `Output` (`P_short, P_safe`, `Δ distance`, `risk reduction`, `steps`, `branch: enum 5`, `warning: Optional[str]`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu người dùng gõ câu thiếu giờ xuất phát hoặc thiếu loại xe thì `Input A` điền thế nào?*  
    → Hệ thống dùng giá trị mặc định an toàn: giờ xuất phát lấy **thời điểm hiện tại (giờ Việt Nam UTC+7)**, loại xe mặc định là **Xe tay ga (`15 cm`)** *(mức chặt nhất để ưu tiên an toàn cho số đông)*, lượng mưa gọi từ **Open-Meteo** nếu không chỉ định tay. Nếu thiếu `origin` hoặc `destination` (hoặc địa điểm mơ hồ / cách cạnh đường `> 100 m`), nhánh `branch` tự rẽ sang `CLARIFY` để hỏi lại.
  - *Thứ tự ưu tiên của `branch` trong code là gì?*  
    → Trong `DeterministicRouter` (`src/deterministic/router.py`), thứ tự kiểm tra bắt buộc là: `REFUSE → REPORT → CLARIFY → WARN → COMPUTE` (chặn từ chối/injection/ngoài vùng Q7–Q8–Nhà Bè trước rồi mới xử lý báo ngập, hỏi lại, cảnh báo và tính đường).

### Slide 7 — Chuẩn bị Input B *(trước khi người dùng hỏi)*
- **Trên slide:** 4 bảng dữ liệu tiền xử lý: `OSM roads` (`8.620` đường · `45.761` phân đoạn), `Phú An tide forecast` (`2.496` giờ, `20 Oct 2026 – 31 Jan 2027`), `Sink depth` (`sink_depth: float`, `R ∈ [0, 1]`), `Flood reports` (`user_feedback: list[Report]`).
- **Tiểu tiết thầy có thể hỏi:**
  - *`2.496` giờ tương ứng bao nhiêu ngày, tại sao không lưu ít hơn?*  
    → `2.496 / 24 = 104` ngày (`20/10/2026` đến `31/01/2027`), phủ hơn 3 chu kỳ trăng (`~29,5` ngày/chu kỳ) qua trọn mùa triều cường cuối năm ở Nam Bộ. Nếu người dùng chọn ngày ngoài khoảng này, `tide_lookup.py` tự ánh xạ theo chu kỳ bán nhật triều (`15` ngày) để vẫn trả về mực triều hợp lệ.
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
  - *Nếu bước 2 `Understand` dùng AI (Groq/Gemini) bị mất mạng hoặc quá giới hạn API thì sao?*  
    → `IntentExtractor` tự động hạ cấp về **bộ luật Regex tĩnh (`fallback_rules.py`)** trong `< 2 ms`, vẫn nhận diện từ điển `80+` địa danh, viết tắt (`Q7, Q8, ĐH TĐT, Vision...`), mẫu *"từ A đến B"* và chuyển qua cùng schema **Pydantic v2** như bình thường.
  - *Nếu AI ở bước 7 `Respond` nói sai số liệu thì xử lý thế nào?*  
    → Các con số định tuyến (mét, phần trăm rủi ro, độ sâu, cảnh báo) được khóa cứng bằng **template tất định** từ dữ liệu đã qua Bước 6 `Verify`; phần AI chỉ viết câu tóm tắt ngắn (`≤ 180 ký tự`) không bao giờ được tự sinh tuyến hay sửa số liệu.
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

---

## 🔹 LINE 2 — SLIDES 13–20 *(Phụ trách chính: Nguyễn Hoàng Nhật)*

### Slide 13 — Bằng chứng Mẫu `A1` *(Bẫy đường ngắn)*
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
  - *Vì sao bảng ghi `vehicle_factor: 1 to 3` ("nếu nước sâu hơn gầm xe"), trong khi Bước Prune đã cắt bỏ đoạn sâu hơn gầm xe rồi?*  
    → Bình thường (`depth ≤ safe_clearance`), `vehicle_factor = 1.0`. Nhưng khi đồ thị bị đứt mạng phải bật **`RELAXED_FALLBACK`** (giữ lại đoạn sâu hơn gầm xe để tìm đường ít ngập nhất), code trong `pathfinder.py:1651` tính `vehicle_factor = 1.0 + min(2.0, (depth/C_v - 1.0) * 0.5)` — giá trị chạy mượt từ **`1,0` đến tối đa `3,0`** để đẩy Dijkstra né tối đa những đoạn sâu vượt gầm xe đó. *(Ngoài ra, với xe gầm cao `25 cm` / `45 cm` khi nước còn dưới ngưỡng, `pathfinder.py:1657` còn nhân hệ số giảm nhẹ `clearance_scale = min(1.0, (0.15 / C_v) * (0.4 + 0.6 * depth/C_v))` để ô tô không bị phạt gắt vô lý như xe tay ga).*
  - *Tại sao phải có chốt chặn $\min(4, \beta \times R)$ ở `+400%`?*  
    → Khi $R = 1,0$ và $\beta = 4,5$, không có `min(4, ...)` thì phạt sẽ tăng lên theo hàm nhân không kiểm soát (đặc biệt khi nhân thêm $\gamma = 2$ và `vehicle_factor = 3` có thể lên gấp `28` lần), khiến thuật toán bẻ vòng tuyến đường đi xa vô lý qua nửa thành phố chỉ để né một đoạn hơi ẩm.
  - *Kiểm tra nhẩm 3 phép tính cột phải:*
    - `Dry (R = 0.05), medium rain (γ = 1)`: `80 * (1 + 1 * min(4, 4.5*0.05) * 1) = 80 * 1.225 = 98` (đúng).
    - `Risky (R = 0.5), medium rain (γ = 1)`: `80 * (1 + 1 * min(4, 2.25) * 1) = 80 * 3.25 = 260` (đúng).
    - `Risky (R = 0.5), heavy rain (γ = 2)`: `80 * (1 + 2 * 2.25 * 1) = 80 * 5.5 = 440` (đúng — trông gấp `5,5` lần chiều dài thật!).

### Slide 16 — Bằng chứng Mẫu `A2` *(Rốn trũng cục bộ)*
- **Trên slide:** Hình cắt dọc giữa hai ngã tư `Junction u` và `Junction v`, đường nét đứt nối thẳng `u–v`, độ trũng $\Delta h$ của rốn trũng `~80 m`, thanh dưới cắt `50–100 m` chỉ đoạn xanh bị trũng.
- **Tiểu tiết thầy có thể hỏi:**
  - *Công thức chính xác tính $\Delta h$ trên đoạn đường cong/dốc giữa hai giao lộ là gì?*  
    → Trong `compute_relative_sink_depth` (`src/deterministic/edge_splitter.py`), nhóm **nội suy tuyến tính** cao độ tham chiếu dọc theo vị trí tương đối `fraction ∈ [0, 1]` giữa hai đầu đường: `h_ref = h_u + (h_v - h_u) * fraction`, rồi tính `Δh = max(0, h_ref - h_segment)`. Nhờ nội suy theo `fraction` (không phải lấy trung bình cố định), một con đường dốc đều sẽ có `Δh = 0`, không bị báo trũng nhầm!
  - *Từ $\Delta h$ suy ra rủi ro $R$ thế nào?*  
    → Trong hàm đó (`edge_splitter.py:138-142`): nếu `Δh ≤ 0`, `R = 0,05` (nền tối thiểu); nếu `Δh > 0`, `R = min(1.0, max(0.05, round(Δh / 1.50, 2)))` (chuẩn hóa theo ngưỡng trũng sâu tham chiếu `1,50 m`).

### Slide 17 — Từ Mẫu `A2` sang Lời giải *(Edge Splitting `50–100 m`)*
- **Trên slide:** Cắt cạnh `> 100 m` thành tiểu đoạn `50–100 m` một lần lúc tiền xử lý; chi phí lúc chạy truy vấn = `0`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Đoạn đường cong thì cắt bằng cách nào, chia làm mấy đoạn?*  
    → Dùng `shapely.ops.substring` cắt theo **độ dài dọc đường cong thật (`LineString` WKT)** chứ không cắt đường thẳng nối 2 đầu. Số đoạn cắt tính bằng `max(1, round(L / 75.0))` (hoặc đảm bảo mỗi đoạn nằm trong `[50 m, 100 m]`), khớp vừa với `2–3` ô lưới DEM (`30 m × 30 m`).
  - *Tại sao không cắt mịn `10 m` cho chính xác hơn?*  
    → Dữ liệu vệ tinh FABDEM/Copernicus gốc có kích thước ô **30 m × 30 m**. Cắt xuống `10 m` sẽ tạo `~3` đoạn liên tiếp đọc cùng 1 giá trị DEM (nội suy ảo, không tăng độ chính xác) mà lại làm số cạnh tăng gấp 5–7 lần, phá vỡ mục tiêu tốc độ `< 50 ms`.

### Slide 18 — Bằng chứng Mẫu `A3` *(Triều cường + Mưa)*
- **Trên slide:** `2.496` giờ lịch triều Phú An (`20 Oct 2026 – 31 Jan 2027`), biểu đồ trái `10–11 Nov` (2 đỉnh/ngày quanh `05:00` và `17:00`, vạch cam `1,40 m`), biểu đồ phải (`2–12 giờ/ngày` $\ge 1,40\text{ m}$, lặp mỗi `~2` tuần), chú thích đo theo mốc **Hòn Dấu**.
- **Tiểu tiết thầy có thể hỏi:**
  - *Phân biệt `1,35 m` và `1,40 m` trên slide?*  
    → `1,40 m` (mốc Hòn Dấu) là **ngưỡng Báo động I** chính thức của TP.HCM *(BĐ I: `1,40 m`, BĐ II: `1,50 m`, BĐ III: `1,60 m`, Trên BĐ III: `≥ 1,70 m`)*. Tuy nhiên thực tế tại các tuyến trũng ven sông rạch Q7–Q8–Nhà Bè (như Trần Xuân Soạn, Huỳnh Tấn Phát), nước đã bắt đầu tràn mặt đường thấp từ mốc **`1,35 m`** Hòn Dấu nên công thức độ sâu lấy ngưỡng kích hoạt là `1,35 m`.
  - *Còn hệ số bù `C = -0,18 m` (Hòn Dấu → EGM2008) nằm ở đâu?*  
    → Trong `src/database/tide_lookup.py`, mỗi dòng lịch triều lưu cả `muc_nuoc_hon_dau` và `muc_nuoc_egm2008 = muc_nuoc_hon_dau - 0,18 m` để khi đối chiếu trực tiếp lên cao độ mặt đất DEM (chuẩn Geoid EGM2008) ở Tab 3 không bị lệch cao ảo thêm `18 cm`.
  - *Tại sao chu kỳ triều mạnh lặp lại đúng ~2 tuần?*  
    → Vì bán nhật triều không đều chịu điều biến của chu kỳ Mặt Trăng (`~29,5` ngày — ngày Mùng 1 và Rằm âm lịch, mỗi đợt triều cường cách nhau `~14,76` ngày).

### Slide 19 — Từ Mẫu `A3` sang Lời giải *(Binary Search & Pruning)*
- **Trên slide:** Tra cứu nhị phân `O(log N)` (~`11` bước cho `2.496` giờ), ước lượng độ sâu từng đoạn rồi tỉa bỏ đoạn sâu quá gầm xe.
- **Tiểu tiết thầy có thể hỏi:**
  - *Chính xác logarit của `2.496` là bao nhiêu?*  
    → $\log_2(2496) \approx 11,28$, tức tìm kiếm nhị phân (`bisect_left` trong `tide_lookup.py`) chỉ mất tối đa **`11–12` phép so sánh** thay vì duyệt tuyến tính tối đa `2.496` dòng.
  - *Nếu người dùng chọn giờ lẻ như `17:35` trong khi bảng triều lưu theo giờ chẵn (`17:00`, `18:00`) thì sao?*  
    → Sau khi dùng Binary Search `O(log N)` tìm được hai mốc kẹp `r_floor` (`17:00`) và `r_ceil` (`18:00`), `tide_lookup.py:365-374` **nội suy tuyến tính `O(1)`** theo tỉ lệ phút (`alpha = 35 / 60`) để ra mực triều chính xác tại `17:35`.

### Slide 20 — Công thức Độ sâu Ngập từng phần tử
- **Trên slide:** $\text{depth} = 0,25 \times \gamma \times \text{sink} + \max(0, (\text{tide} - 1,35) \times 0,5)$ + biểu đồ `Same road, two tides` (`sink = 0,20 m`, mưa to $\gamma = 2$: triều `1,20 m` → `10 cm`, triều `1,75 m` → `30 cm`).
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao chọn `0,25` cho phần mưa và `0,5` cho phần triều?*  
    → Nói thẳng như bảng slide ghi (*"our estimate"*): đây là **tham số mô hình thực nghiệm** chứ không phải phương trình thủy lực giải cống.
    - Với mưa: $\gamma \in \{0; 0,5; 1; 2\}$, nhân `0,25` nghĩa là khi mưa vừa ($\gamma = 1$) nước đọng lấp `25%` chiều sâu hố trũng (`sink`), còn khi mưa rất to ($\gamma = 2$) lấp tối đa `50%` hố trũng (phần còn lại thoát qua rãnh/cống).
    - Với triều: khi triều vượt `1,35 m`, chỉ **một nửa (`× 0,5`)** phần vượt dâng lên mặt đường đô thị do có đê bao, cống ngăn và độ suy giảm từ bờ sông vào trong phố.
  - *Nếu đoạn đường đã có giá trị độ sâu đo/báo ngập trực tiếp (`water_depth_m`) thì có tính lại bằng công thức này không?*  
    → Không! Trong `route_verifier.py:22-23`, nếu cạnh có sẵn `water_depth_m` thì **ưu tiên dùng thẳng độ sâu đó**, chỉ dùng công thức ước lượng khi chưa có số đo trực tiếp.

---

## 🔹 LINE 3 — SLIDES 21–26 *(Phụ trách chính: Nguyễn Văn Hải)*

### Slide 21 — Bằng chứng Mẫu `B1` *(Ngưỡng đi vòng +50%)*
- **Trên slide:** Ghi rõ *"Our own assumption, not a survey"*, thử nghiệm `100` trips (`75` có mưa) giữa `16` địa điểm: `β = 0%` → `-26,2%` risk / `+35,7%` detour; `β = 450%` → `-39,6%` risk / `+48,5%` detour.
- **Tiểu tiết thầy có thể hỏi:**
  - *Ơ kìa! Nếu `β = 0% (length only)` tức là không phạt rủi ro ngập, tại sao rủi ro ngập vẫn giảm tới `-26,2%` và vẫn đi vòng `+35,7%`?*  
    → Câu hỏi cực bén! Lý do là ở Bước 2 (**Prune**), hệ thống **đã cắt bỏ trước các đoạn ngập vượt quá gầm xe** trên đồ thị rồi mới chạy Pass 2! Nên ngay cả khi đặt trọng số phạt `β = 0` trên đồ thị đã tỉa đó, tuyến đường bắt buộc phải vòng qua chỗ ngập vượt gầm xe, tạo ra mức giảm rủi ro `-26,2%` và đi vòng `+35,7%`. Tăng `β` lên `450%` giúp né tiếp cả những đoạn ngập *mấp mé dưới gầm xe* có rủi ro cao, đẩy mức giảm rủi ro lên `-39,6%` trong khi độ vòng vẫn giữ đẹp dưới `50%` (`+48,5%`).
  - *Vì sao nói "Our own assumption, not a survey"?*  
    → Trong môn Tư duy Tính toán, thầy yêu cầu trung thực về nguồn dữ liệu: nhóm không đi phát phiếu khảo sát 500 người dân, mà đặt ngưỡng `+50%` như giả định hợp lý (ví dụ đi `2 km` thay vì `1,3 km` còn chấp nhận, chứ vòng lên `6 km` người dân sẽ tắt app quay lại đường cũ), rồi dùng mô phỏng `100` chuyến để kiểm chứng.

### Slide 22 — Từ Mẫu `B1` sang Lời giải *(Pareto & `27` phép thử)*
- **Trên slide:** Kiểm tra `detour ≤ 50%`, nếu vượt thì hạ `β` và `γ` tối đa **`27` lần**, còn vẫn vượt thì *"safety first"* + cảnh báo rõ.
- **Tiểu tiết thầy có thể hỏi:**
  - *Con số **`27` phép thử** lấy ở đâu ra, tại sao không phải `25` hay `30`?*  
    → Trong `pathfinder.py:461-464`, lưới tinh chỉnh gồm **7 mức `β`** (`4.5, 3.5, 2.5, 1.8, 1.2, 0.8, 0.5`) nhân **4 mức thu nhỏ `γ_scale`** (`1.0, 0.75, 0.5, 0.3`) = **`28` tổ hợp**. Trừ tổ hợp gốc `(4.5, 1.0)` đã chạy ở lượt Pass 2 đầu tiên, còn lại đúng **`28 - 1 = 27` phép thử**!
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
  - *Công thức EWMA cụ thể làm mượt biến nào trong CSDL?*  
    → Trong `DatabaseManager` (`src/database/db_manager.py:1036`), công thức `new_h_e = (1 - α) * prev_h_e + α * crowd_h_e` với **`α = 0,35`** cập nhật trực tiếp điểm ngập lịch sử `historical_flood_score` / `risk_score` của đúng tiểu đoạn **`sub_edge_id`** trong `routing_edges` (rồi đồng bộ lên đồ thị RAM trong `FloodAwarePathfinder`).
  - *Tại sao phải có luật "chỉ định vị được mới tính vào đồng thuận (`≤ 60 m`), còn chỉ gõ tên đường thì không"?*  
    → Đường Nguyễn Hữu Thọ hay Huỳnh Tấn Phát dài nhiều km — chỉ một đoạn `80 m` ngập mà người dân gõ *"Huỳnh Tấn Phát ngập 40cm"* không kèm số nhà/GPS thì không biết đoạn nào. Nếu áp dụng bừa lên cả con đường dài sẽ làm tê liệt bản đồ; nên `report_locator.py` dùng chỉ mục không gian **`STRtree`** tìm đoạn gần nhất trong bán kính `≤ 60 m` từ GPS hoặc địa chỉ đã định vị; nếu không có tọa độ thì báo cáo vẫn lưu ở trạng thái `unlocated` (`routing_eligible = False`) để tham khảo chứ không đổi tuyến đường.

### Slide 25 — Tổng hợp Trụ cột 3: 5 loại Abstraction + Chỉ số Rủi ro $R$
- **Trên slide:** Bảng 5 loại chuẩn trên lớp (`Entity, Generalization, Data, Functional, Layered`) + dòng `Plus: one risk score R ∈ [0, 1]` (`0.85` điểm trũng sâu, `0.20` ven kênh, `0.05` nền cao).
- **Tiểu tiết thầy có thể hỏi:**
  - *Phân biệt `Entity` vs `Data` vs `Generalization` trong hệ thống này?*  
    → `Entity` là rút gọn **từng đối tượng riêng lẻ** (một chiếc xe chỉ còn 1 số gầm xe `15/25/45`; một tin báo chỉ còn bộ ba `(đường, độ sâu, giờ)`). `Data` là chọn **cấu trúc dữ liệu chung** cho toàn bài toán (`đồ thị G(V, E, W)`). `Generalization` là **tham số hóa** để dùng 1 công thức chung $W(s)$ thay vì viết luật riêng cho từng con đường.
  - *Ba mức `0.85 / 0.20 / 0.05` lấy ở đâu?*  
    → Đó là các mức đại diện cho cấu hình rủi ro trên bản đồ: `0,05` là mức nền tối thiểu cho đoạn đường cao không trũng (`delta_h ≤ 0` trong `edge_splitter.py:139`), `0,20` tương ứng vùng trũng nhẹ / ven kênh (`delta_h ~ 0,3 m`), và `0,85` là các điểm rốn ngập sâu lịch sử (`demo_scenarios.py:303`).

### Slide 26 — Trụ cột 4: Thuật toán `6` bước & Tính chất *(Deterministic / Scalable / Reasoning)*
- **Trên slide:** Sơ đồ 4 hộp (`Pass 1 → Prune → Pass 2 → Check`) + 6 bước chạy + công thức `detour = (L_safe - L_short) ÷ L_short` + `deductive` & `deontic`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu ở Bước 2 ("Remove deep segments"), sau khi xóa hết đoạn ngập mà từ A đến B không còn bất kỳ đường nối nào (`NetworkXNoPath`) thì máy chạy thế nào ở bước sau?*  
    → Đúng như câu ở Bước 2 trên slide: *"If no way is left, keep them all"*. Hệ thống kích hoạt nhánh **`RELAXED_FALLBACK`** trên đồ thị đầy đủ (nhưng vẫn giữ `vehicle_factor ∈ [1, 3]` để phạt rất nặng các đoạn vượt gầm xe), tìm lộ trình ít ngập nhất có thể, và ở Bước 6 (`route_verifier.py`) bắt buộc gắn `route_status = "reference_only"` kèm cảnh báo để không bao giờ nói dối là đường đi qua an toàn.
  - *Ở mẫu số của công thức `detour` tại sao chia cho `L_short` mà không chia `L_safe`?*  
    → Vì `L_short` là chuẩn gốc (baseline ngắn nhất). Ví dụ `850 m → 3.500 m` thì `detour = (3500 - 850) / 850 = +311,8%`, đọc trực diện là *"dài hơn tuyến ngắn nhất bao nhiêu %"*.

---

## 🔹 LINE 4 — SLIDES 27–32 *(Phụ trách chính: Phan Đình Quốc)*

### Slide 27 — Kết quả Triển khai & Kiểm thử *(Action Phase)*
- **Trên slide:** `-39.6%` risk (`75` rainy trips, `β = 450%`), `+48.5%` detour, `~6.9 ms / ~53 ms`, `1,324 / 1,324` pytest (`52` files), bảng đo trên đồ thị đầy đủ (`28,455` vertices, `45,761` segments, `8,620` roads) ngày `12 Nov 2026`; ca đơn `Lotte Mart D7 → TDTU`: `850 m vs 3.50 km`, `-85.9%`, `45 ms`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Tại sao ghi "100 trips, 75 rainy trips" mà `-39.6%` lại tính trên 75 chuyến?*  
    → Trong `100` cặp thử nghiệm giữa `16` địa điểm với `4` mức mưa (`None, Light, Medium, Heavy`), có `25` chuyến ở kịch bản trời không mưa (`None`, lúc không ngập nên `P_safe ≈ P_short`, risk reduction = `0%`). Tính trung bình mức giảm rủi ro trên **`75` chuyến có mưa** mới phản ánh đúng hiệu quả tránh ngập (`-39,6%`) mà không bị pha loãng bởi 25 chuyến trời nắng; còn tổng cộng cả 100 chuyến vẫn dùng để kiểm tra ổn định tốc độ & detour.
  - *Ca đơn `Lotte Mart → TDTU` tốn `45 ms` là do đâu, còn `~6,9 ms` là lúc nào?*  
    → `~6,9 ms` là thời gian chạy thuần một cặp Dual-Dijkstra không hiệu chỉnh (hoặc các tuyến tìm ra ngay ở lần thử đầu); còn `Lotte → TDTU` có detour `+311,8% > 50%` nên buộc phải chạy qua vòng quét `27` phép thử hiệu chỉnh Pareto rồi mới chốt tuyến an toàn, nên mất `45 ms` (vẫn dưới mục tiêu `50 ms`).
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
  - *Phân biệt thật gọn **Deductive** vs **Deontic** trong FloodAware?*  
    → **Diễn dịch (`Deductive`)** là suy luận logic *nếu điều kiện vật lý đúng thì kết quả tất yếu xảy ra*: "nước sâu hơn gầm xe (`depth > C_v`) → đoạn đó không đi qua được nên tỉa khỏi đồ thị". Còn **Chuẩn mực (`Deontic`)** là *luật quy ước nghĩa vụ / cấm đoán để đảm bảo an toàn*: "AI **bị cấm** tự tính đường; mọi tuyến vòng `> 50%` **bắt buộc phải** gắn cảnh báo".
  - *Ở bước 2 `Understand`, tại sao lại là **Abductive**?*  
    → Khi người dùng gõ câu ngắn viết tắt như *"Mưa lớn đi Vision từ Lotte Q7 qua ĐH TĐT lúc 5h chiều"*, hệ thống suy đoán bộ giá trị có khả năng đúng cao nhất (`Vision → xe tay ga`, `5h chiều → 17:00`, `Lotte Q7 → Lotte Mart Quận 7`). Để không đoán sai nguy hiểm, nếu độ tin cậy/tọa độ mơ hồ (`> 100 m`), router chặn lại bằng nhánh `CLARIFY` để hỏi lại.

### Slide 31 — Chốt bài: 3 Tham số & Tóm tắt 4 Trụ cột
- **Trên slide:** `β = 450%`, `α = 0.35`, `15 / 25 / 45 cm safe depth`.
- **Tiểu tiết thầy có thể hỏi:**
  - *Nếu muốn mở rộng bài toán hoặc đổi thành phố khác (như Hà Nội không có bán nhật triều mạnh như Sài Gòn), 3 tham số nào cần chỉnh lại?*  
    → `15 / 25 / 45 cm` là đặc tính xe cộ nên giữ nguyên toàn quốc; `α = 0,35` tùy độ nhiễu cộng đồng vẫn dùng tốt; riêng **`1,35 m` (mực tràn triều Phú An)** và **hệ số bù trắc địa `C = -0,18 m`** là đặc thù Nam Sài Gòn (mốc Hòn Dấu ↔ Geoid EGM2008), còn $\beta^*$ cần mô phỏng lại theo mật độ mạng đường địa phương để cân bằng trần detour `50%`.

---

## 🖥️ PHẦN BỔ SUNG: TIỂU TIẾT LIVE DEMO 4 TAB (`app.py`)

### Tab 1 — Bản đồ & Tìm đường *(Hoàng Nhật thuyết minh, Gia Huy bấm)*
- **Số liệu nền lúc chưa tìm đường:** `100` điểm ngập lịch sử (`data/raw/flood_observations.csv`, giai đoạn `2022–2026`), gợi ý `2.267` tên đường (`road_master`), hỗ trợ địa chỉ có số nhà và nút GPS *"Dùng vị trí của tôi"*.
- **Nếu thầy hỏi *"Nút Mở trong Google Maps lỡ Google Maps lại dẫn vào hẻm ngập thì sao?"*:**  
  → Hàm `generate_directions_url` (`src/database/google_maps_service.py`) trích tối đa **3 điểm trung gian (`waypoints`)** rải dọc theo tuyến an toàn $P_{\text{safe}}$ nhét vào link URL, ép Google Maps phải đi vòng theo đúng hành lang tránh ngập của FloodAware.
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
