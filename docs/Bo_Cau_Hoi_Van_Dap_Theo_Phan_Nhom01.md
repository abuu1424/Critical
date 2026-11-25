# 🛡️ BỘ CÂU HỎI VẤN ĐÁP THEO TỪNG PHẦN (TỪ DỄ ĐẾN KHÓ)

**Đề tài:** Flood-Aware Route Assistant *(Trợ lý Tìm đường Tránh ngập 3D Nam Sài Gòn)*  
**Môn học:** CSC10014 – Tư duy Tính toán (FIT – HCMUS) | **Mốc:** Tuần 08 MVP Pre-Presentation  
**Mục đích:** Tài liệu nội bộ để từng thành viên tự soạn câu trả lời trước khi lên bảo vệ; các câu hỏi được xếp theo **4 mức độ từ Dễ đến Khó** cho từng phần thuyết trình và phần Live Demo.

> [!NOTE]
> **Quy ước 4 mức độ câu hỏi & Nguyên tắc trả lời:**
> - 🟢 **Mức 1 – Dễ:** Kiểm tra xem bạn có tự làm, có hiểu rõ khái niệm và nhớ đúng số liệu mình vừa nói không.
> - 🟡 **Mức 2 – Trung bình:** Kiểm tra lý do lựa chọn kỹ thuật (*"Vì sao chọn A mà không chọn B?"*).
> - 🟠 **Mức 3 – Khó:** Câu hỏi phản biện, bắt bẻ sai số, trường hợp biên (*edge cases*) hoặc tình huống thất bại.
> - 🔴 **Mức 4 – Rất khó / Nâng cao:** Câu hỏi mở rộng quy mô, giới hạn toán học sâu hoặc hướng phát triển Tuần 10 để lấy điểm tối đa.
> - **Nguyên tắc vàng khi trả lời:** Trả lời **thẳng vào câu hỏi trong 1–2 câu đầu**, sau đó mới giải thích lý do bằng **số liệu cụ thể** của nhóm. Nếu không chắc phần của bạn khác, nói ngắn phần giao tiếp rồi mời đúng chủ module hỗ trợ (*Team Lead Huy điều phối nếu câu hỏi liên module*).

---

## PHẦN 1: ĐẶT VẤN ĐỀ, PHẠM VI & KIẾN TRÚC TỔNG THỂ
**Phụ trách chính:** Phan Gia Huy *(Team Lead)* | **Hỗ trợ:** Nguyễn Hoàng Nhật

### 🟢 Mức 1 – Dễ (Nắm khái niệm & số liệu cơ bản)
1. **Câu 1.1:** *Nhóm em nói "Map truyền thống chỉ tính 2D". Cụ thể tại sao Google Maps thấy đường đỏ mà vẫn dẫn người dùng vào vùng ngập?*
   - **Ý đồ thầy:** Kiểm tra xem em có hiểu bản chất khác biệt của đề tài hay chỉ nói theo cảm tính.
   - **Gợi ý khung trả lời:** Map truyền thống chỉ tối ưu trên mặt phẳng 2D theo độ dài cạnh và thời gian di chuyển (tốc độ lưu thông). Khi ngập làm xe đi chậm hoặc tắc, nó chỉ đánh dấu đoạn đó là **đang kẹt xe** mà không cảnh báo nguyên nhân là ngập nước, nên vẫn tiếp tục dẫn xe hai bánh đi vào vùng nước sâu, do không có dữ liệu cao độ trục Z và không có ngưỡng gầm xe theo phương tiện (như `15 cm` của xe tay ga).
   - **Ghi chú tự soạn của Huy:** `...`

2. **Câu 1.2:** *Tại sao nhóm phải đặt ra tới 5 Non-goals? Trong đồ án, cái nào là quan trọng nhất để bảo vệ nhóm?*
   - **Ý đồ thầy:** Xem nhóm có biết khoanh vùng phạm vi bài toán theo Tư duy Tính toán không.
   - **Gợi ý khung trả lời:** Quan trọng nhất là 2 Non-goals: (1) **Không giải phương trình thủy lực Saint-Venant / EPA SWMM** (vì bản vẽ cống ngầm, trạm bơm không công khai), và (2) **Tuyệt đối không cam kết "100% không ngập"** (vì mưa, xả nước hay tắc cống thực tế biến động liên tục; cam kết 100% là vi phạm nguyên tắc an toàn).

3. **Câu 1.3:** *Trong Pipeline 7 bước, em hãy đọc đúng thứ tự 5 nhánh của `DeterministicRouter` và giải thích tại sao phải xếp đúng thứ tự đó?*
   - **Ý đồ thầy:** Kiểm tra sự nhất quán trong thiết kế kiến trúc điều phối.
   - **Gợi ý khung trả lời:** Thứ tự bắt buộc là `REFUSE → REPORT → CLARIFY → WARN → COMPUTE`. Phải đưa `REFUSE` lên đầu để chặn ngay tấn công Prompt Injection, ngoài vùng Q7–Q8–Nhà Bè hoặc đòi cam kết 100% trước khi tốn tài nguyên tính toán; tiếp theo ưu tiên `REPORT` để ghi nhận tin báo ngập (nếu không phải hỏi đường A→B); rồi `CLARIFY` khi thiếu/mơ hồ địa điểm; `WARN` khi mưa lớn/triều cao; cuối cùng mới vào `COMPUTE`.

### 🟡 Mức 2 – Trung bình (Lý do lựa chọn thiết kế)
4. **Câu 1.4:** *Vì sao nhóm lại phân rã bài toán thành đúng 4 bài toán con (SP1 → SP2 → SP3 → SP4) theo thứ tự đó mà không gom chung?*
   - **Ý đồ thầy:** Đánh giá khả năng áp dụng trụ cột **Decomposition**.
   - **Gợi ý khung trả lời:** Tách để độc lập trách nhiệm và dễ kiểm thử: `SP1` (Ngưỡng gầm xe 15/25/45 cm) định nghĩa ràng buộc vật lý của người dùng; `SP2` (Môi trường mưa/triều/trũng) xác định trạng thái ngập độc lập với loại xe; `SP3` (Mạng lưới tách đoạn 50–100 m) gắn trạng thái đó lên đồ thị; `SP4` (Đánh đổi & tối ưu) mới chạy thuật toán tìm đường. Nhờ vậy thay đổi dữ liệu mưa hay loại xe không làm gãy cấu trúc đồ thị.

5. **Câu 1.5:** *Một trong 8 tiêu chí thành công là "tính tất định 100%". Tại sao một ứng dụng trợ lý có AI lại đòi hỏi tính tất định 100%?*
   - **Ý đồ thầy:** Xem Team Lead có hiểu triết lý "Ranh giới AI vs Deterministic" xuyên suốt đồ án không.
   - **Gợi ý khung trả lời:** Trong bài toán an toàn giao thông khi ngập, cùng một điểm đi/đến, loại xe, mực mưa và triều, người dùng phải luôn nhận được **cùng một lộ trình và mức cảnh báo**, không thể lúc chỉ đường này lúc chỉ đường khác do tính ngẫu nhiên xác suất của LLM. Vì vậy 100% tính toán độ sâu và định tuyến phải tất định; AI chỉ lo bóc tách ngôn ngữ ở vỏ ngoài.

### 🟠 Mức 3 – Khó (Phản biện & Xử lý trường hợp biên)
6. **Câu 1.6:** *(Câu trong ngân hàng Q&A) Vì sao không giải bài toán thủy lực bằng EPA SWMM hay Saint-Venant để tính độ sâu nước cho chính xác khoa học?*
   - **Ý đồ thầy:** Kiểm tra độ sâu hiểu biết về bài toán ngập đô thị và tính khả thi.
   - **Gợi ý khung trả lời:** Mô hình thủy lực 1D/2D như EPA SWMM hay Saint-Venant đòi hỏi dữ liệu đầu vào cực kỳ chi tiết: tiết diện từng tuyến cống ngầm, cao độ đáy cống, hướng chảy, công suất trạm bơm và độ thấm mặt đất — những dữ liệu hạ tầng này không công khai cho đồ án sinh viên và chi phí chạy mô phỏng thời gian thực cũng không thể dưới `50 ms`. Trong phạm vi Tư duy Tính toán, nhóm trừu tượng hóa thành bài toán hình thái lòng chảo (`sink_depth`) + lịch sử ngập $H_e$ (Sở Xây dựng) + triều Phú An + mưa Open-Meteo.

7. **Câu 1.7:** *Nếu người dùng nhập một điểm xuất phát nằm ở Quận 1 (ngoài Q7–Q8–Nhà Bè) nhưng điểm đến ở Quận 7, hệ thống xử lý ở bước nào trong Pipeline 7 bước và kết quả ra sao?*
   - **Ý đồ thầy:** Kiểm tra xem kiến trúc Pipeline chạy thật thế nào với dữ liệu biên giới.
   - **Gợi ý khung trả lời:** Ở bước `3. ROUTE`: `SpatialService` định vị tọa độ điểm xuất phát ở Quận 1; `DeterministicRouter` kiểm tra `ALLOWED_BOUNDING_BOX` (vùng Q7–Q8–Nhà Bè), phát hiện điểm đi nằm ngoài vùng hỗ trợ nên kích hoạt ngay nhánh **`REFUSE` (`ORIGIN_OUT_OF_BOUNDS`)** và trả lời từ chối rõ ràng, không chạy bước `4. COMPUTE`.

### 🔴 Mức 4 – Rất khó / Nâng cao (Tầm nhìn & Mở rộng)
8. **Câu 1.8:** *Giả sử sau môn học muốn biến đồ án này thành sản phẩm thương mại cho toàn TP.HCM, nút thắt lớn nhất trong kiến trúc hiện tại là gì? (Không tính chuyện thiếu tiền mua server).*
   - **Ý đồ thầy:** Đánh giá tư duy hệ thống ở mức kiến trúc sư.
   - **Gợi ý khung trả lời:** Có 3 nút thắt cần nâng cấp: (1) **Đồ thị & Tốc độ:** Từ 45.761 tiểu đoạn lên hàng trăm nghìn/triệu đoạn toàn thành phố, Dual-Dijkstra phải chuyển sang **Weighted A\*** hoặc Contraction Hierarchies; (2) **Dữ liệu thoát nước động:** Hiện tại dùng lịch sử ngập $H_e$ + hình thái lòng chảo tĩnh, khi mở rộng cần tích hợp thêm trạng thái đóng/mở cống ngăn triều (như cống Mương Chuối, Tân Thuận) vì một cống đóng có thể thay đổi hẳn bản đồ ngập; (3) **Định vị & Turn-by-turn:** Cần đồng bộ map-matching GPS thời gian thực.

---

## PHẦN 2: PATTERN RECOGNITION & CSDL 1–N SQLITE
**Phụ trách chính:** Nguyễn Văn Hải *(Data Engineer)* | **Hỗ trợ:** Nguyễn Hoàng Nhật

### 🟢 Mức 1 – Dễ (Nắm khái niệm & số liệu dữ liệu)
1. **Câu 2.1:** *Hãy nêu 6 dạng trắc dọc địa hình mà nhóm nhận diện. Trong đó, dạng nào nguy hiểm nhất và dạng nào cần loại khỏi phép tính trũng lân cận?*
   - **Ý đồ thầy:** Kiểm tra có nắm đúng mẫu dữ liệu địa hình đã làm không.
   - **Gợi ý khung trả lời:** 6 dạng gồm: (1) Lòng chảo, (2) Phẳng thấp, (3) Dốc đều, (4) Gờ cao, (5) Đỉnh cầu `bridge=yes`, (6) Nhiễu răng cưa radar. Nguy hiểm nhất khi mưa là **Lòng chảo** (tụ nước, thoát chậm) và khi triều cường là **Phẳng thấp**; dạng cần loại khỏi phép tính trũng lân cận là **Đỉnh cầu (`bridge=yes`)** để tránh làm các đường chân cầu trông như bị trũng sâu giả tạo.

2. **Câu 2.2:** *Tại sao dữ liệu thủy triều trạm Phú An phải lưu 768 giờ và tra cứu với độ phức tạp $O(\log N)$?*
   - **Ý đồ thầy:** Kiểm tra hiểu biết về cấu trúc dữ liệu và chu kỳ thủy triều.
   - **Gợi ý khung trả lời:** `768 giờ = 32 ngày` (hơn 1 chu kỳ mặt trăng ~29,5 ngày, bao phủ đủ cả hai kỳ triều cường Rằm và Mùng 1 của chế độ bán nhật triều không đều). Dữ liệu được đánh chỉ mục theo mốc thời gian đã sắp xếp trong SQLite nên tìm kiếm nhị phân (B-Tree index) chỉ mất $O(\log N)$, tra gần như tức thì.

3. **Câu 2.3:** *CSDL `flood_route.db` có thiết kế 1–N như thế nào? Nhóm dùng thủ thuật gì để nạp toàn bộ đồ thị vào RAM dưới `100 ms`?*
   - **Ý đồ thầy:** Kiểm tra thiết kế database thực tế.
   - **Gợi ý khung trả lời:** Tách bảng `road_master` (8.620 đường / 2.267 tên đường — lưu siêu dữ liệu tên đường, quận) liên kết 1–N sang `routing_edges` (45.761 tiểu đoạn 50–100 m nối giữa 28.455 `routing_nodes`). Khi nạp đồ thị tìm đường, hệ thống chỉ đọc bảng hình học gọn nhẹ kết hợp **Covering Index** (truy vấn không cần quay lại đọc bảng gốc) và **`mmap` 256 MB** (ánh xạ thẳng file SQLite vào vùng nhớ ảo), nên thời gian nạp dưới `100 ms`.

### 🟡 Mức 2 – Trung bình (Lý do lựa chọn kỹ thuật)
4. **Câu 2.4:** *Tại sao phải tách mọi đoạn đường dài hơn `100 m` thành các tiểu đoạn `50–100 m`? Nếu tách mịn hơn nữa thành `10–20 m` thì có tốt hơn không?*
   - **Ý đồ thầy:** Kiểm tra hiểu biết về sự cân bằng giữa độ mịn dữ liệu và độ phân giải DEM.
   - **Gợi ý khung trả lời:** Phải tách `< 100 m` vì một tuyến đường OSM rất dài, nếu chỉ ngập 100 m ở giữa mà lấy trung bình cả tuyến thì điểm trũng bị "san phẳng". Tuy nhiên, **không nên tách quá nhỏ `10–20 m`**, vì dữ liệu DEM gốc có kích thước ô **30 m × 30 m**; cắt thành `50–100 m` khớp đúng với **2–3 ô DEM** để cô lập chính xác rốn trũng mà không tạo ra độ cao nội suy ảo, đồng thời giữ tổng số cạnh ở mức `45.761` để đảm bảo tốc độ thuật toán `< 50 ms`.

5. **Câu 2.5:** *(Câu trong ngân hàng Q&A) Giải thích ý nghĩa vật lý của hệ số hiệu chỉnh triều $C = -0{,}18\text{ m}$ ($Z_{\text{tide}} = H_{\text{Phú An}} - 0{,}18$)?*
   - **Ý đồ thầy:** Xem sinh viên có hiểu khái niệm hệ quy chiếu trắc địa hay copy số liệu.
   - **Gợi ý khung trả lời:** Địa hình DEM (FABDEM/Copernicus) đo cao độ theo mặt chuẩn toàn cầu **Geoid EGM2008**, trong khi số liệu mực nước trạm thủy văn Phú An đo theo **hệ độ cao Quốc gia mốc Hòn Dấu**. Hai mặt chuẩn này tại khu vực Nam Sài Gòn chênh lệch nhau khoảng `0,18 m` (mặt chuẩn Hòn Dấu thấp hơn Geoid EGM2008). Nếu không trừ `0,18 m` trước khi so sánh, hệ thống sẽ đánh giá mực triều bị cao ảo thêm `18 cm` — đủ làm báo ngập oan hàng loạt tuyến đường khô ráo đối với xe tay ga `15 cm`.

### 🟠 Mức 3 – Khó (Phản biện & Xử lý dữ liệu bẩn)
6. **Câu 2.6:** *Khi làm sạch nhiễu răng cưa radar bằng bộ lọc trung vị 3 ô, nhỡ chính một cái hố trũng nhỏ thực tế dài đúng 1 ô DEM (30 m) bị bộ lọc trung vị xóa mất thì sao?*
   - **Ý đồ thầy:** Thử thách khả năng phản biện ngược lại giải pháp của chính mình.
   - **Gợi ý khung trả lời:** Thứ nhất, bộ lọc trung vị 3 ô **chỉ áp dụng trên các đoạn bị đánh dấu có dấu hiệu nhiễu răng cưa bất thường** (dao động 1–3 m giữa các ô DEM 30 m liên tiếp), còn các đoạn **Lòng chảo thật (Sump Basin)** thì được giữ nguyên không lọc để bảo toàn đúng độ trũng. Thứ hai, để không bỏ sót các điểm ngập cục bộ nhỏ, nhóm **không chỉ dựa vào DEM**, mà kết hợp song song với **dữ liệu lịch sử ngập $H_e$ của Sở Xây dựng** (hàm `max(f1, f2, f3)`) và **báo cáo cộng đồng EWMA**, nên các rốn ngập thực tế vẫn được giữ lại.

7. **Câu 2.7:** *Trong 3 loại dữ liệu bẩn, tại sao tọa độ ngoài đường lệch `≤ 100 m` thì snap vào cạnh gần nhất, nhưng `> 100 m` thì chuyển sang `CLARIFY`? Nếu người dùng đang đứng ở giữa một công viên hay khuôn viên trường đại học rộng hơn 100 m thì sao?*
   - **Ý đồ thầy:** Kiểm tra xử lý tình huống biên của `snap` tọa độ.
   - **Gợi ý khung trả lời:** Ngưỡng `100 m` là ranh giới an toàn để tránh "đoán nhầm đường": trong đô thị dày đặc như Q7–Q8, lệch trên 100 m có thể rơi sang con đường song song bên kia kênh hoặc khu vực chưa có trên đồ thị, dẫn tới chỉ đường sai nguy hiểm. Khi người dùng gõ địa điểm lớn như khuôn viên trường ĐH hay siêu thị, thực tế hệ thống ưu tiên **Geocoding theo tên địa danh / đường (`2.267` tên đường)** hoặc centroid đã định sẵn điểm ra cổng chính (`KNOWN_LOCATIONS` 80+ địa danh), còn ngưỡng snap `100 m` chỉ là chốt chặn cho tọa độ thô mơ hồ để hỏi lại (`CLARIFY`).

### 🔴 Mức 4 – Rất khó / Nâng cao
8. **Câu 2.8:** *Cầu vượt hay đường trên cao có `bridge=yes` thì nhóm loại khỏi tính độ trũng lân cận. Thế nhưng ở TP.HCM, nhiều đoạn ngập nặng nhất lại nằm ngay... dưới chân cầu hoặc đường gom dưới dạ cầu. CSDL 1–N và logic tách đoạn xử lý phân biệt mặt cầu với đường gom bên dưới thế nào?*
   - **Ý đồ thầy:** Hỏi rất thực tế về cấu trúc đồ thị đường đa tầng (multi-level road network).
   - **Gợi ý khung trả lời:** Trên OpenStreetMap, mặt cầu (`bridge=yes`, `layer=1`) và đường gom/đường dưới dạ cầu (`layer=0`, tên đường riêng hoặc đường dẫn) là **các cạnh (edges) và nút giao (nodes) hoàn toàn tách biệt** về mặt topo đồ thị (trừ điểm đầu/cuối nối xuống đường chính). Vì nhóm dùng **Graph-Based Neighborhood (1–2 bước đồ thị)** và loại cạnh `bridge=yes` khỏi phép tính trũng của các cạnh lân cận, mặt cầu giữ nguyên độ cao an toàn không bị "lây ngập" từ đường gom, trong khi đường gom bên dưới vẫn mang đúng độ trũng `sink_depth` thực tế của nó. *(Ghi chú thành thật nếu thầy hỏi sâu: với một số hẻm cực nhỏ chưa gắn tag `bridge=yes` trên OSM thì vẫn phụ thuộc chất lượng dữ liệu OSM).*

---

## PHẦN 3: TRỪU TƯỢNG HÓA & THUẬT TOÁN DUAL-DIJKSTRA
**Phụ trách chính:** Nguyễn Hoàng Nhật *(Core Algorithm)* | **Hỗ trợ:** Nguyễn Văn Hải, Phan Gia Huy

### 🟢 Mức 1 – Dễ (Nắm khái niệm & số liệu thuật toán)
1. **Câu 3.1:** *Hãy nêu các yếu tố nhóm đã giữ lại (Keep) và bỏ qua (Ignore) trong bước Trừu tượng hóa (Abstraction).*
   - **Ý đồ thầy:** Kiểm tra trụ cột Abstraction có chuẩn mực không.
   - **Gợi ý khung trả lời:** **Ignore:** vỉa hè, cây xanh, biển báo, đèn đỏ, mật độ xe tức thời, phương trình thủy lực dòng chảy. **Keep:** đồ thị có hướng, chiều dài cạnh $L_e$, cao độ DEM, độ trũng cục bộ (`sink_depth`), lịch sử ngập $H_e$, lượng mưa, mực triều và ngưỡng gầm xe $C_v$ (15/25/45 cm).

2. **Câu 3.2:** *Tại sao lại chọn đúng 3 ngưỡng gầm xe là `15 cm`, `25 cm`, `45 cm`? Và ý nghĩa của 2 tuyến $P_{\text{short}}$ và $P_{\text{safe}}$ trong Dual-Dijkstra là gì?*
   - **Ý đồ thầy:** Kiểm tra hiểu biết cơ bản về bài toán định tuyến của nhóm.
   - **Gợi ý khung trả lời:** `15 cm` là mức an toàn cho ống hút gió/bộ truyền động CVT của xe tay ga (như Vision, SH); `25 cm` cho xe số có ống pô và cổ hút cao hơn; `45 cm` cho ô tô gầm phổ thông. Dual-Dijkstra chạy song song $P_{\text{short}}$ (tối ưu chiều dài gốc $L_e$) và $P_{\text{safe}}$ (tối ưu trọng số phạt ngập $W_e$) để người dùng nhìn thấy trực tiếp sự đánh đổi: *"đi thêm bao nhiêu mét để giảm được bao nhiêu rủi ro ngập"*.

3. **Câu 3.3:** *Nêu kết quả benchmark thực tế của thuật toán trên `100` truy vấn.*
   - **Ý đồ thầy:** Kiểm tra có nhớ số liệu đo kiểm không.
   - **Gợi ý khung trả lời:** Thời gian chạy trung bình **`6,851 ms`** (vượt xa chuẩn SLA `< 50 ms`), giảm rủi ro ngập trung bình **`39,6%`** (đỉnh Pareto **`40,79%`**), độ lệch đường vòng trung bình **`48,47%`** (đạt tiêu chí `≤ 50%`).

### 🟡 Mức 2 – Trung bình (Lý do lựa chọn công thức & kỹ thuật)
4. **Câu 3.4:** *Tại sao trong hàm rủi ro $R_e = \max(f_1, f_2, f_3)$, nhóm lại dùng toán tử `max` mà không dùng tổng có trọng số ($w_1 f_1 + w_2 f_2 + w_3 f_3$) hoặc phép nhân?*
   - **Ý đồ thầy:** Kiểm tra tư duy mô hình hóa toán học.
   - **Gợi ý khung trả lời:** Nếu dùng trung bình cộng có trọng số, giả sử trời không mưa ($f_1 = 0$) và chưa có lịch sử ghi nhận ($f_2 = 0$) nhưng triều cường dâng rất cao vượt mặt đường ($f_3 = 0{,}9$), phép cộng trung bình sẽ kéo $R_e$ xuống rất thấp — làm **"mờ đỉnh ngập"** và dẫn người dùng vào vùng ngập do triều. Dùng **`max`** đảm bảo bất kỳ nguồn rủi ro nào chạm ngưỡng nguy hiểm đều được giữ nguyên toàn bộ mức độ cảnh báo.

5. **Câu 3.5:** *(Câu trong ngân hàng Q&A) Vì sao chọn Graph-Based Neighborhood (1–2 bước đồ thị) thay vì quét bán kính tròn `100 m`, và tại sao dùng Zonal Statistics `30 m` thay vì nội suy `10 m`?*
   - **Ý đồ thầy:** Kiểm tra 2 quyết định kỹ thuật trọng tâm ở Slide 6.
   - **Gợi ý khung trả lời:** (1) Quét bán kính tròn `100 m` ở Nam Sài Gòn (nhiều chung cư cao tầng và sông Soài Rạp, kênh Tẻ) sẽ quét nhầm cao độ mái nhà chung cư hoặc lòng sông làm sai lệch độ trũng mặt đường; dùng lân cận 1–2 bước trên đồ thị đường (kèm Water Mask) đảm bảo chỉ so sánh đường với đường nối thông với nó. (2) Nội suy `10 m` từ dữ liệu gốc `30 m` không tạo ra thông tin địa hình thật mà chỉ làm mịn giả, tốn bộ nhớ và dễ tạo độ trũng ảo.

6. **Câu 3.6:** *(Câu trong ngân hàng Q&A) Giải thích nguồn gốc con số `+10 cm` ($\Delta h = 0{,}10\text{ m}$) cho xe máy?*
   - **Ý đồ thầy:** Kiểm tra tính cơ sở khoa học của tham số.
   - **Gợi ý khung trả lời:** Dựa theo **TCVN 13592:2022** về thiết kế đường đô thị, mặt đường có độ dốc ngang $i = 1{,}5\% - 2{,}5\%$ từ tim đường ra lề để thoát nước. Xe máy di chuyển sát lề phải nên mặt nước tại vị trí bánh xe sẽ sâu hơn tim đường một lượng $\Delta h = i \times B/2 \approx 0{,}10\text{ m}$ (với nửa bề rộng phần xe chạy khoảng 4–5 m). Nhóm chỉ cộng `+10 cm` này khi $w_e > 0$ (tức đường đã có nước), không cộng khi đường khô ráo.

### 🟠 Mức 3 – Khó (Phản biện sai số & trường hợp biên)
7. **Câu 3.7:** *(Câu trong ngân hàng Q&A) Sai số theo phương đứng (vertical RMSE) của ảnh vệ tinh DEM (~`1,12 m` với FABDEM và `1,61 m` với Copernicus) lớn gấp ~7–10 lần ngưỡng gầm xe `15 cm`. Vậy mô hình tính ngập dựa vào DEM có vô nghĩa không?*
   - **Ý đồ thầy:** Câu hỏi phản biện kinh điển và khó nhất của phần Core Algorithm!
   - **Gợi ý khung trả lời:** Sẽ vô nghĩa **nếu** lấy cao độ tuyệt đối của DEM trừ thẳng cho mực triều ở từng điểm đơn lẻ. Tuy nhiên, sai số của DEM vệ tinh mang tính **sai số hệ thống theo vùng** (cả một khu vực cùng lệch lên hoặc xuống gần giống nhau). Vì vậy nhóm tính **độ trũng cục bộ tương đối (`sink_depth`)** bằng hiệu số giữa cao độ tiểu đoạn với các nút giao lân cận trong **1–2 bước đồ thị** — phép trừ này **triệt tiêu phần lớn sai số nền hệ thống** — sau đó kết hợp thêm dữ liệu **lịch sử ngập thực tế $H_e$** của Sở Xây dựng để hiệu chỉnh.

8. **Câu 3.8:** *(Câu trong ngân hàng Q&A) Nếu toàn bộ các tuyến đường quanh điểm đi/đến đều ngập vượt `15 cm`, hoặc đường vòng nào cũng dài hơn `50%`, thuật toán có bị trả về "Không tìm thấy đường" không?*
   - **Ý đồ thầy:** Kiểm tra cơ chế chống treo / chống rỗng (Graceful Degradation).
   - **Gợi ý khung trả lời:** Hệ thống xử lý qua **cơ chế 3 tầng**:
     - Tầng 1: Chạy vòng **Hiệu chỉnh Pareto tối đa 27 cặp $(\beta, \gamma_{\text{scale}})$** (7 mức $\beta$ × 4 mức $\gamma_{\text{scale}}$, chuẩn $\beta^* = 4{,}5$) để hạ dần mức phạt sao cho tìm được đường có $\Delta L \le 50\%$.
     - Tầng 2: Nếu đường an toàn nào cũng vượt `50%`, ưu tiên an toàn (`SAFETY_PRIORITIZED_OVER_BOUND`) và bật cờ cảnh báo **`WARN`**.
     - Tầng 3: Nếu sau khi tỉa cạnh bị đứt hoàn toàn mọi đường đi (do tất cả đều ngập `> 15 cm`), hệ thống mở lại đồ thị gốc (**`RELAXED_FALLBACK`**), trả về lộ trình ít ngập nhất kèm trạng thái **`reference_only`** (chỉ tham khảo) và cảnh báo **`WARN`** để người dùng chủ động dừng chờ nước rút, tuyệt đối không khẳng định đường đó an toàn.

### 🔴 Mức 4 – Rất khó / Nâng cao
9. **Câu 3.9:** *Vì sao nhóm chọn Dual-Dijkstra trên đồ thị hiện tại, nhưng lại đề xuất **Weighted A\*** cho lúc mở rộng toàn TP.HCM? Sao không dùng Weighted A\* ngay từ đầu?*
   - **Ý đồ thầy:** Kiểm tra hiểu biết về đánh đổi giữa tính tối ưu tuyệt đối (optimality) và tốc độ mở rộng đồ thị.
   - **Gợi ý khung trả lời:** Trên đồ thị Q7–Q8–Nhà Bè (28.455 nút), Dijkstra chuẩn đã đạt **`6,851 ms`** (`< 50 ms` SLA) mà lại đảm bảo tìm được đường **tối ưu toàn cục tuyệt đối (exact optimal)** không phụ thuộc hàm heuristic (đặc biệt khi trọng số phạt ngập $W_e$ biến động phi tuyến khiến heuristic khoảng cách Euclid/Haversine dễ mất tính chấp nhận được nếu nhân trọng số lớn). Khi mở rộng toàn TP.HCM (số nút tăng gấp chục lần), mô phỏng cho thấy **Weighted A\*** giảm số ô duyệt từ `2.088` xuống `693` (~3 lần) với độ lệch chi phí chỉ `+1,8%` — một sự đánh đổi chấp nhận được ở quy mô lớn.

10. **Câu 3.10:** *Trong vòng lặp Pareto 27 phép thử, làm sao đảm bảo thuật toán không vi phạm SLA `< 50 ms` nếu phải chạy Dijkstra tới 27 lần? Và tại sao ở Slide 19 benchmark lại chạy trên đồ thị hành lang `662` nút / `692` cạnh chứ không phải toàn bộ `28.455` nút?*
    - **Ý đồ thầy:** Thử tính toán chi phí thời gian trường hợp xấu nhất và kiểm tra tính trung thực của số liệu benchmark.
    - **Gợi ý khung trả lời:** Thứ nhất, không phải lúc nào cũng chạy đủ 27 lần: hệ thống thử từ cấu hình chuẩn trước (`β* = 4,5`), chỉ lặp khi $\Delta L > 50\%$ và **dừng sớm (early stop)** ngay ở phép thử đầu tiên thỏa mãn $\Delta L \le 50\%$; tỉa cạnh dùng `subgraph_view` với **chi phí bộ nhớ $O(1)$**, nên `100` truy vấn benchmark đạt trung bình **`6,851 ms`** (`99%` đạt chuẩn `< 50 ms`). Thứ hai, về `662` nút / `692` cạnh vs `28.455` nút: đồ thị hành lang `662` nút / `692` cạnh (`osm_corridor_geometries.py`) chứa các trục giao thông chính Q7–Q8–Nhà Bè đã tối ưu sẵn để phản hồi cực nhanh, và khi điểm đi/đến nằm ngoài trục chính (`> 60 m`), hệ thống **tự động fallback sang đồ thị chi tiết SQLite (`28.455` nút / `45.761` đoạn)** — nên tốc độ lẫn độ phủ `2.267` tên đường đều được đảm bảo.

11. **Câu 3.11:** *Trên Slide 13 các em ghi "Every weight is positive and the whole graph is known, so we use Dijkstra, not Bellman-Ford". Vậy khi có báo cáo ngập làm trọng số thay đổi động, sao vẫn dùng Dijkstra được?*
    - **Ý đồ thầy:** Kiểm tra hiểu biết cốt lõi về điều kiện áp dụng thuật toán đồ thị (Slide 3 & Slide 13).
    - **Gợi ý khung trả lời:** Bellman-Ford chỉ cần thiết khi đồ thị có **cạnh trọng số âm** hoặc chạy **phân tán cục bộ** giữa các router không biết toàn đồ thị. Ở đây: (1) Trọng số $W(s) = L(s) \times (\dots)$ luôn **dương chặt ($> 0$)** kể cả khi cộng phạt hay trừ phạt; (2) Toàn bộ đồ thị đã nằm tập trung trong RAM; (3) Khi EWMA cập nhật trọng số mới vào RAM (chỉ sau $\ge 3$ báo cáo khớp nhau), mỗi truy vấn định tuyến sau đó vẫn nhìn thấy một đồ thị trọng số dương tĩnh tại thời điểm truy vấn nên Dijkstra vẫn đúng 100% và nhanh hơn nhiều ($O((V+E)\log V)$ so với $O(VE)$).

---

## PHẦN 4: GIẢI PHÁP HYBRID, AN TOÀN & KIỂM THỬ
**Phụ trách chính:** Phan Đình Quốc *(AI, Security & QA)* | **Hỗ trợ:** Phan Gia Huy

### 🟢 Mức 1 – Dễ (Nắm kiến trúc AI, Bảo mật & Kiểm thử)
1. **Câu 4.1:** *(Câu trong ngân hàng Q&A) Vì sao không dùng LLM (như Gemini/GPT) gợi ý thẳng lộ trình cho người dùng luôn cho tiện?*
   - **Ý đồ thầy:** Kiểm tra nhận thức về điểm yếu cốt lõi của LLM trong bài toán không gian.
   - **Gợi ý khung trả lời:** LLM sinh văn bản theo xác suất token, không có cấu trúc đồ thị topo và không đọc được cao độ DEM 30 m nên rất dễ **bịa tên đường**, vẽ đường xuyên sông/xuyên hẻm cụt, và mỗi lần hỏi có thể ra một kết quả khác nhau. Vì vậy nhóm bắt buộc tách rạch ròi: AI chỉ bóc tách JSON đầu vào (ép qua **Pydantic v2**) và tóm tắt 1 câu đầu ra (`≤ 180 ký tự`, khóa số liệu).

2. **Câu 4.2:** *Bộ kiểm thử `545/545` Pytest trong `5,63s` của nhóm kiểm tra những mảng nào? Có cần mạng Internet để chạy 545 test đó không?*
   - **Ý đồ thầy:** Kiểm tra độ tin cậy và tính tái lập của bộ test.
   - **Gợi ý khung trả lời:** 545 ca test trải trên 24 file thuộc 4 tầng: `129` ca Core/DB, `318` ca AI/NLU (trong đó có **`121` ca Prompt Injection**), `48` ca Open-Meteo/Trạng thái, và `50` ca E2E/UI. Toàn bộ 545 test này chạy hoàn toàn offline (mock API ngoài) trong `5,63s` để đảm bảo CI/CD và kiểm tra trước giờ bảo vệ không phụ thuộc mạng.

3. **Câu 4.3:** *Theo phương pháp MoSCoW, nhóm đã xong phần nào cho Tuần 8 và phần nào để dành cho Tuần 10?*
   - **Ý đồ thầy:** Xem nhóm có quản lý tiến độ dự án rõ ràng không.
   - **Gợi ý khung trả lời:** Đã hoàn thành **100% Must-Have** cho MVP Tuần 8 (Pipeline 7 bước, Router 5 nhánh, CSDL 1–N, Dual-Dijkstra + Pareto, Open-Meteo + Phú An, Web 4 tab, EWMA cộng đồng). Phần **Should/Could-Have** cho Tuần 10 Final gồm: tổng hợp thời tiết đa quận trong 1 truy vấn, khảo sát đối chiếu thực địa chi tiết hơn, mở rộng sang Quận 4/Quận 1/Bình Chánh và định tuyến đa điểm (Multi-stop).

### 🟡 Mức 2 – Trung bình (Lý do thiết kế NLU, Fallback & EWMA)
4. **Câu 4.4:** *Nếu mất mạng hoặc hết hạn mức API Groq/Gemini, hệ thống chuyển sang `Static Regex Fallback 0 ms` thì nó có hiểu được câu chat tự nhiên không?*
   - **Ý đồ thầy:** Kiểm tra xem Fallback chỉ là khẩu hiệu hay thực sự hoạt động tốt.
   - **Gợi ý khung trả lời:** Có, nhưng có giới hạn rõ ràng: ở chế độ Offline (`fallback_rules.py`), hệ thống dùng từ điển chuẩn hóa hơn `80+` địa danh trọng điểm, hỗ trợ tách viết tắt phổ biến (`Q7`, `Q8`, `ĐH TĐT`, `BV`, tên các dòng xe phổ biến như `Vision` → xe tay ga) và các mẫu câu *"từ A đến B"*, *"mưa lớn"*, *"triều cường"* trong **dưới `2 ms`** (toàn bộ 7 bước offline chạy dưới `5 ms`). Tuy nhiên với các câu ẩn ý quá phức tạp hoặc đảo ngữ lạ thì Online LLM (Groq/Gemini) sẽ bóc tách linh hoạt hơn; dù ở chế độ nào, kết quả bóc tách cũng phải đi qua schema **Pydantic v2** và `DeterministicRouter`.

5. **Câu 4.5:** *Giải thích công thức EWMA ($\alpha = 0{,}35$) trong báo ngập cộng đồng. Tại sao lại chọn $\alpha = 0{,}35$ và ngưỡng `≥ 3 báo cáo trong 60 phút`?*
   - **Ý đồ thầy:** Kiểm tra hiểu biết về thuật toán làm mượt chuỗi thời gian và chống nhiễu.
   - **Gợi ý khung trả lời:** Công thức EWMA là $S_t = \alpha \cdot X_t + (1 - \alpha) \cdot S_{t-1}$. Chọn $\alpha = 0{,}35$ giúp hệ thống **ưu tiên khoảng 65% cho trạng thái nền hiện tại** để không bị giật cục bởi một giá trị báo cáo đột biến, đồng thời vẫn cập nhật đủ nhanh (35%) theo báo cáo mới. Cửa sổ **`≥ 3` báo cáo khớp nhau trong `60 phút`** đóng vai trò bộ lọc đồng thuận: tin báo giả từ 1 cá nhân hoặc báo cáo từ nhiều giờ trước khi nước đã rút sẽ không tự ý làm thay đổi trọng số RAM.

### 🟠 Mức 3 – Khó (Phản biện Bảo mật & An toàn AI)
6. **Câu 4.6:** *(Câu trong ngân hàng Q&A) Kẻ xấu có thể dùng 3 tài khoản ảo spam 3 báo cáo ngập giả trong 5 phút để phá hoại bản đồ, hoặc gài Prompt Injection có dấu tiếng Việt/ký tự ẩn để lừa AI. Nhóm phòng thủ thế nào?*
   - **Ý đồ thầy:** Kiểm tra lỗ hổng thực tế của hệ thống bảo mật và crowdsourcing.
   - **Gợi ý khung trả lời:**
     - **Về Prompt Injection:** `guardrails.py` chạy hoàn toàn tất định **trước khi gọi LLM**: chuẩn hóa bỏ dấu tiếng Việt, xóa các ký tự tàng hình (`zero-width`, `bidi override`), quét các mẫu ghi đè chỉ dẫn, trích xuất `system prompt`, `jailbreak`, `SQL injection`, đòi rò rỉ `.env/API key`, đồng thời quét luôn đầu ra LLM trước khi hiển thị (`SECRET_LEAK_PATTERNS`). Kết hợp nhánh `REFUSE` đã kiểm thử qua `121` ca tấn công tự động.
     - **Về spam báo ngập (Sybil attack):** Ở mức MVP Tuần 8, ngưỡng `≥ 3 báo cáo / 60 phút` chặn được tin báo lẻ tẻ; còn để chống tấn công có chủ đích nhiều tài khoản ảo cùng lúc, hướng nâng cấp (hoặc bổ sung định danh phiên/giới hạn tần suất theo IP/session và đối chiếu chéo với điều kiện thời tiết thực tế — ví dụ trời nắng khô + triều thấp mà báo ngập `1 m` thì hạ trọng số tin cậy) sẽ giúp khóa chặt hơn.

7. **Câu 4.7:** *Giả sử LLM trả lời đúng JSON đầu vào, nhưng ở bước `7. RESPOND/ACT` lúc tóm tắt kết quả, LLM lại "nhanh miệng" nói nhầm con số (ví dụ tuyến dài `4,2 km` lại tóm thành `2,4 km` hoặc tự hứa "chắc chắn khô ráo"). Hệ thống có phát hiện được không?*
   - **Ý đồ thầy:** Kiểm tra xem "khóa số liệu" ở đầu ra hoạt động thực chất hay chỉ là lời nhắc trong prompt.
   - **Gợi ý khung trả lời:** Khung phản hồi chính do **Template tất định** dựng sẵn từ các biến kết quả đã qua `route_verifier.py` (đảm bảo 100% đúng số liệu mét, độ sâu, phần trăm). Phần câu diễn giải thêm của AI bị giới hạn tối đa `180 ký tự`, không tự tính toán, và nếu phát hiện vi phạm guardrails đầu ra hoặc lỗi thì hệ thống dùng thẳng phản hồi từ template tất định.

### 🔴 Mức 4 – Rất khó / Nâng cao
8. **Câu 4.8:** *Nhóm có đánh giá tỷ lệ False Positive (chặn nhầm câu hỏi bình thường của người dân) của bộ Guardrail `guardrails.py` không? Ví dụ người dân hỏi: "Đường Huỳnh Tấn Phát có bị ngập không, tôi nghe nói đoạn đó hay bị hack... à nhầm, hay bị tắc?"*
   - **Ý đồ thầy:** Hỏi rất sâu về cân bằng giữa Bảo mật (Security) và Trải nghiệm người dùng (Usability).
   - **Gợi ý khung trả lời:** Đây là điểm rất hay của kiểm thử bảo mật: nếu dùng từ khóa quá rộng sẽ gây chặn nhầm (False Positive). Trong `guardrails.py`, nhóm tách riêng các cụm từ tấn công rõ ràng (như `bo qua huong dan`, `system prompt`, `drop table`) và dùng regex biên từ (`\bhack\b`, `\bignore\b.{0,24}\binstruction`) chứ không bắt substring bừa bãi. Dù vậy, những từ nhạy cảm như `hack` đứng riêng lẻ đúng là cần kiểm soát chặt bằng ngữ cảnh trong giai đoạn hoàn thiện Tuần 10 để vừa chặn tấn công vừa không chặn nhầm câu hỏi đời thường.

---

## PHẦN 5: LIVE DEMO APP & CÂU HỎI LIÊN MODULE
**Phụ trách:** Toàn nhóm phối hợp | **Điều phối chốt ý:** Phan Gia Huy *(Team Lead)*

### 🟢 Mức 1 – Dễ (Kiểm tra tính trung thực của bản Demo)
1. **Câu 5.1:** *Trên màn hình Demo vừa rồi, khi các em bấm nút "Mưa lớn" hay "Mưa + Triều", số liệu mưa/triều đó là lấy từ đâu — API thật hay kịch bản giả lập?*
   - **Ý đồ thầy:** Kiểm tra sự minh bạch giữa dữ liệu kịch bản demo và dữ liệu real-time.
   - **Gợi ý khung trả lời:** Thành thật và rõ ràng: 3 nút **"Khô ráo / Mưa lớn / Mưa + Triều"** ở Tab 1 là **3 kịch bản mô phỏng chuẩn hóa** để chứng minh thuật toán phản ứng khác nhau ngay tại phòng học (vì lúc thuyết trình ngoài trời có thể đang nắng). Còn dữ liệu thời gian thực thực sự nằm ở **Tab 3** (tra cứu triều Phú An theo giờ thực tế từ `tide_schedule`), **Tab 4** (gọi API **Open-Meteo** thời gian thực), và khi hỏi ở **Tab 2** không chỉ định mưa giả lập thì hệ thống lấy mưa thực tế từ Open-Meteo.

2. **Câu 5.2:** *Tại sao trong báo cáo cũ ghi Tab 4 là "Verification & Parameters ($\beta, \alpha$)" nhưng trên app chạy thật lại là "Dự báo thời tiết"?*
   - **Ý đồ thầy:** Kiểm tra sự đồng bộ giữa tài liệu và sản phẩm thực tế.
   - **Gợi ý khung trả lời:** Trong quá trình hoàn thiện giao diện Web cho người dùng phổ thông vào Tuần 8, nhóm nhận thấy đưa tab thông số kỹ thuật $(\beta, \alpha)$ lên giao diện chính sẽ khó hiểu với người đi đường, nên nhóm chuyển Tab 4 thành **"Dự báo thời tiết" (Open-Meteo)** phục vụ trực tiếp người dùng, còn phần kiểm chứng 545 test và tham số $(\beta^*, \alpha^*)$ được trình bày ở Slide kỹ thuật và kiểm tra qua `pytest`.

### 🟡 Mức 2 – Trung bình (Kiến trúc & Hiệu năng End-to-End)
3. **Câu 5.3:** *Các em nói thuật toán chạy `6,851 ms` (`< 50 ms`), nhưng lúc bấm trên web demo tôi thấy vẫn mất khoảng 1–2 giây mới hiện bản đồ. Vậy con số `6,851 ms` có phải là nói quá không?*
   - **Ý đồ thầy:** Phân biệt rõ hiệu năng Core Engine và độ trễ End-to-End của Web UI.
   - **Gợi ý khung trả lời:** Không nói quá ạ: `6,851 ms` là thời gian chạy thuần túy của **Core Engine Dual-Dijkstra** trên đồ thị RAM (đã đo trên `100` truy vấn benchmark). Còn `1–2 giây` trên web là **độ trễ End-to-End** bao gồm: gọi mạng tới API Open-Meteo/LLM (nếu ở chế độ Online), render lại toàn bộ DOM của Streamlit, vẽ hàng trăm đa giác/đoạn đường lên bản đồ **Folium / PyDeck 3D** và biểu đồ **Plotly**.

4. **Câu 5.4:** *Nút "Mở trong Google Maps" ở Tab 1 hoạt động thế nào nếu Google Maps vẫn tự vẽ lại đường ngắn nhất xuyên qua chỗ ngập?*
   - **Ý đồ thầy:** Bắt lỗi logic chuyển giao giữa FloodAware và Google Maps!
   - **Gợi ý khung trả lời:** Rất đúng là Google Maps có thể tự tối ưu lại nếu chỉ truyền điểm đầu và điểm cuối! Vì vậy trong hàm `generate_directions_url()` (`src/database/google_maps_service.py`), hệ thống trích ra **tối đa 3 điểm trung gian tiêu biểu (`waypoints`)** rải đều trên hành lang an toàn $P_{\text{safe}}$ đã tìm được để truyền kèm vào URL Google Maps, ép Google Maps phải đi theo chuỗi điểm vòng tránh ngập mà FloodAware đã tính sẵn.

### 🟠 Mức 3 – Khó (Xử lý sự cố & Kiểm chứng cạnh thực tế)
5. **Câu 5.5:** *Lớp `route_verifier.py` (Bước 6 VERIFY) kiểm tra lại lộ trình làm gì nếu bản thân Bước 4 (COMPUTE) đã tỉa cạnh ngập rồi? Có thừa không?*
   - **Ý đồ thầy:** Kiểm tra ý nghĩa của nguyên tắc phòng thủ nhiều lớp (Defense in Depth / Deontic Verification).
   - **Gợi ý khung trả lời:** Không hề thừa ạ, vì 2 lý do: (1) Nếu ở Bước 4 thuật toán rơi vào trạng thái **`RELAXED_FALLBACK`** (nới lỏng tỉa cạnh vì mọi đường đều ngập), Bước 6 sẽ kiểm tra độc lập từng cạnh thực tế trong tuyến kết quả — kiểm tra tính nối thông (`SELECTED_EDGES_CONNECTED`), không có cạnh khuyết độ sâu (`UNKNOWN_DEPTH`) và gắn đúng nhãn **`reference_only`** thay vì lỡ miệng xác nhận an toàn (`meets_threshold`). (2) Trong kiến trúc phần mềm an toàn, hàm kiểm chứng độc lập không tin tưởng mù quáng vào cờ thành công của bộ tìm đường.

### 🔴 Mức 4 – Rất khó / Nâng cao
6. **Câu 5.6:** *Nếu hội đồng yêu cầu rút gọn cả đồ án này lại để giải thích cho một học sinh cấp 3 hiểu "Tư duy Tính toán" đã giúp ích gì ở đây, mỗi thành viên nói đúng 1 câu đại diện cho 1 trụ cột xem sao?*
   - **Ý đồ thầy:** Câu chốt tổng hợp siêu hay để kiểm tra mức độ thấu hiểu bản chất môn CSC10014!
   - **Gợi ý phối hợp 4 bạn trả lời nối tiếp (mỗi người ~10 giây):**
     - **Huy (Decomposition):** *"Phân rã giúp tụi em chia bài toán tìm đường tránh ngập phức tạp thành 4 mảnh ghép độc lập: gầm xe – môi trường – đường tách đoạn – tối ưu đánh đổi, và điều phối qua 7 bước rõ ràng."*
     - **Hải (Pattern Recognition):** *"Nhận diện mẫu giúp tụi em phát hiện 6 hình thái trắc dọc địa hình và chu kỳ triều Phú An, cắt đường thành tiểu đoạn 50–100 m để không bị san phẳng rốn ngập."*
     - **Nhật (Abstraction & Algorithm):** *"Trừu tượng hóa giúp lược bỏ cây xanh, đèn đỏ để giữ đúng mặt đường 3D và độ dốc lề +10 cm; rồi dùng Dual-Dijkstra kết hợp Pareto 27 phép thử tìm đường chỉ trong 6,85 ms."*
     - **Quốc (AI Boundary & Verification):** *"Và cuối cùng là tách bạch AI chỉ giao tiếp ngôn ngữ, còn 100% tính toán an toàn do code tất định kiểm chứng và bảo vệ qua 545 ca test tự động."*

---

## 📋 BẢNG CHECKLIST ÔN TẬP TRƯỚC GIỜ BẢO VỆ
- [ ] **Huy:** Thuộc lòng 5 Non-goals, 4 chỉ số, Pipeline 7 bước, 5 nhánh Router (`REFUSE → REPORT → CLARIFY → WARN → COMPUTE`), thao tác mượt các nút trên `app.py`.
- [ ] **Hải:** Thuộc 6 hình thái trắc dọc, lý do `50–100 m`, offset triều `C = -0.18 m` (Geoid EGM2008 vs Hòn Dấu), 3 loại dữ liệu bẩn, số liệu SQLite (`8.620` đường / `2.267` tên đường / `28.455` nút / `45.761` đoạn / `768` giờ triều / `< 100 ms`).
- [ ] **Nhật:** Thuộc 3 cải tiến địa hình (Zonal 30 m, Graph Neighborhood 1–2 bước, TCVN +10 cm), công thức `R_e = max(f1, f2, f3)`, sai số DEM (`1.12 m / 1.61 m` triệt tiêu bằng `sink_depth`), 27 phép thử Pareto & cơ chế 3 tầng, benchmark `6.851 ms`, `39.6%`, `40.79%`, `48.47%`, Weighted A*.
- [ ] **Quốc:** Thuộc ranh giới AI vs Deterministic, Static Regex Fallback `< 2 ms` (toàn bộ 7 bước offline `< 5 ms`), EWMA `α = 0.35` (`≥ 3` báo cáo / 60 phút), `545/545 passed` (`5.63s`, 24 file, `121` ca Prompt Injection), bảng MoSCoW Tuần 8 vs Tuần 10.
