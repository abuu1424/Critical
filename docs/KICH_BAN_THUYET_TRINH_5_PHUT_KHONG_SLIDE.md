<<<<<<< HEAD
 

# 🎤 KỊCH BẢN THUYẾT TRÌNH 5 PHÚT (KHÔNG CẦN SLIDE - DỄ HIỂU, ĐỦ SỐ LIỆU & VÍ DỤ THỰC TẾ)

**Đồ án:** FloodAware — Trợ lý Tìm Đường Tránh Ngập Thông Minh tại Quận 7, Quận 8 & Nhà Bè
**Mục tiêu bài nói:** Thuyết trình 5 phút lấy điểm cộng (+1.0 Bonu  Point) — Đầy đủ **4 Trụ cột Tư duy Tính toán** + **Thiết kế Tham số Tối ưu hóa ($\beta, \alpha$)** + **Số liệu & Ví dụ thực tế**.
**Phong cách:** Nói chay tự nhiên (không phụ thuộc slide), lời văn đời thường, mạch lạc, mọi con số đều có ví dụ thực tế đi kèm để người nghe hình dung ngay trong đầu.
=======

# 🎤 KỊCH BẢN THUYẾT TRÌNH 5 PHÚT (MẠCH LẠC, ĐỦ INPUT/OUTPUT, 4 TRỤ CỘT & THAM SỐ TỐI ƯU)

**Đồ án:** FloodAware — Trợ lý Tìm Đường Tránh Ngập Thông Minh tại Quận 7, Quận 8 & Nhà Bè**Mục tiêu bài nói:** Thuyết trình 5 phút lấy trọn vẹn điểm cộng (**+1.0 Bonus Point**) Project Proposal môn Tư Duy Tính Toán (CSC10014).**Tiêu chí đáp ứng:**

1. Định nghĩa rõ ràng **Input / Output** và **Nguồn dữ liệu thực tế** (OSM, Trạm Phú An, DEM địa hình).
2. Thể hiện trọn vẹn **4 Trụ cột Tư duy Tính toán** theo chuỗi liên kết nhân quả: $\text{Hiện thực} \xrightarrow{\text{Abstraction}} G(V,E,W) \xrightarrow{\text{Pattern}} \text{Algorithm Design}$.
3. Phân tích sâu **2 Tham số Tối ưu hóa**: Hệ số phạt ngập Pareto $\beta = 4.5$ và Hệ số làm mượt tin báo ngập EWMA $\alpha$ kế thừa trực tiếp từ gợi ý của Thầy về giao thức mạng TCP/IP (RFC 6298).
4. Phong cách trình bày: Tự nhiên, mạch lạc, dễ nhớ, có ví dụ đời thường để cả lớp và Thầy hình dung ngay tức khắc.
5. Định nghĩa rõ ràng **Input / Output** và **Nguồn dữ liệu thực tế** (OSM, Trạm Phú An, DEM địa hình).
6. Thể hiện trọn vẹn **4 Trụ cột Tư duy Tính toán** theo chuỗi liên kết nhân quả: $\text{Hiện thực} \xrightarrow{\text{Abstraction}} G(V,E,W) \xrightarrow{\text{Pattern}} \text{Algorithm Design}$.
7. Phân tích sâu **2 Tham số Tối ưu hóa**: Hệ số phạt ngập Pareto $\beta = 4.5$ và Hệ số làm mượt tin báo ngập EWMA $\alpha$ kế thừa trực tiếp từ gợi ý của Thầy về giao thức mạng TCP/IP (RFC 6298).
8. Phong cách trình bày: Tự nhiên, mạch lạc, dễ nhớ, có ví dụ đời thường để cả lớp và Thầy hình dung ngay tức khắc.
>>>>>>> 9439620faa42f97dd594542a8a35509a9606bb65

---

## 📋 PHẦN 0: TÓM TẮT 5 CẶP CON SỐ "ĐẮT GIÁ" ĐỂ NHỚ TRƯỚC KHI LÊN NÓI

Bạn chỉ cần nhớ **5 cặp con số thực tế** này trong đầu là làm chủ 100% bài thuyết trình:

1. **15cm – 25cm – 45cm (Chiều cao cổ pô & gầm xe):**
   - 15cm là chưa tới một gang tay — bằng đúng chiều cao cổ pô xe tay ga (Vision, Lead). Nước vượt quá 15cm là tràn vào pô gây chết máy.
   - Xe số (Wave, Future) chịu được 25cm; ô tô chịu được 45cm.
2. **50m – 100m (Khoảng cách cắt nhỏ cạnh đồ thị):**
   - Dài đúng bằng khoảng cách giữa **2 cây cột điện**. Đường Sài Gòn có đoạn cao đoạn trũng, nhóm đã cắt nhỏ **8.620 con đường thành 45.761 đoạn ngắn** (trên hành lang ngập trọng điểm gồm **662 nút, 692 đoạn**) để định vị chính xác hố ngập, không phạt oan cả con đường dài.
3. **850m vs 3,63km (Ví dụ thực tế từ Lotte Mart Q7 về ĐH Tôn Đức Thắng):**
   - Tuyến ngắn nhất: Chỉ **850m** (đi mất 3 phút) nhưng đâm thẳng vào rốn ngập sâu **120cm** (ngập tới thắt lưng) $\rightarrow$ Chết máy 100%.
   - Tuyến an toàn: Dài **3,63km** (đi thêm 7 phút) nhưng nước suốt tuyến dưới 10cm, giúp **giảm 85,9% rủi ro** cho xe tay ga.
4. **Tham số $\beta = 4.5$ (Hệ số phạt rủi ro ngập khi tìm đường):**
   - $\beta = 0$: Nhắm mắt đi đường ngắn nhất qua rốn ngập (chỉ giảm 26,2% rủi ro).
   - $\beta \ge 10$: Quá sợ nước, bắt đi vòng vô lý mà an toàn không tăng thêm.
   - $\beta = 4.5$: Điểm cân bằng Pareto tối ưu nhất sau khi chạy thử nghiệm tự động **100 lộ trình** (`evaluation/parameter_study.py`), đạt mức giảm rủi ro đỉnh **40,8%** toàn mạng lưới, cự ly đi vòng trung bình được khống chế ở mức **48,5%** (dưới ngưỡng trần 50%).
5. **Tham số $\alpha = 0.35$ (Hệ số tin cậy tin báo ngập cộng đồng EWMA — kế thừa TCP/IP RFC 6298):**
   - Giữ lại **65%** dữ liệu nền thủy văn + cộng **35%** dữ liệu từ tin báo mới của người dân, kết hợp **chốt chặn đồng thuận $\ge 3$ người** cùng báo trong 60 phút. Triệt tiêu hoàn toàn tin báo ảo, thời gian bẻ lái né ngập chỉ mất trung bình **6,85 mili-giây**.

---

## 🎙️ BÀI NÓI HOÀN CHỈNH TỪNG PHÚT (ĐỌC TRỰC TIẾP - ĐÚNG 5 PHÚT)

```
0:00 ──(Mở đầu, Input/Output, Nguồn dữ liệu)──► 0:50 ──(4 Trụ cột & Chuỗi liên kết)──► 2:50 ──(Tham số tối ưu Beta & Alpha)──► 4:30 ──(Kết luận)──► 5:00
```

---

### ⏱️ PHÚT 0:00 – 0:50 (50 giây) | MỞ ĐẦU, INPUT / OUTPUT VÀ NGUỒN DỮ LIỆU THỰC TẾ

> "Kính chào Thầy và các bạn. Hôm nay em xin đại diện nhóm trình bày giải pháp cho đồ án **FloodAware — Trợ lý tìm đường tránh ngập thông minh** tại khu vực Quận 7, Quận 8 và Huyện Nhà Bè.
>
> Xuất phát điểm của bài toán rất thực tế: Bình thường khi ra đường, chúng ta đều bật Google Maps để tìm **đường ngắn nhất**. Nhưng tại khu vực Nam Sài Gòn vào những ngày mưa lớn kết hợp triều cường sông dâng cao, **con đường ngắn nhất trên bản đồ thường lại chính là con đường trũng thấp nhất và ngập sâu nhất**. Đi theo đường ngắn nhất đồng nghĩa với việc xe bị sặc nước chết máy giữa đường.
>
> Vì vậy, bài toán của nhóm em được xác định rõ ràng với:
>
> - **Đầu vào (Input):** Người dùng cung cấp Điểm đi, Điểm đến, Loại phương tiện (đặc biệt là xe tay ga gầm thấp 15cm) và Mức mưa hiện tại.
> - **Nguồn dữ liệu (Data Sources):** Hệ thống tích hợp 3 nguồn thực tế: Mạng lưới đường OpenStreetMap (OSM) với 8.620 con đường; Mô hình độ cao số DEM trắc địa TP.HCM để tính hố trũng; và Mực nước triều thời gian thực từ trạm thủy văn Phú An trên sông Sài Gòn.
> - **Đầu ra (Output):** Hệ thống không chỉ trả lời một đường đi đơn thuần, mà xuất ra **hai tuyến đường song song**: Tuyến ngắn nhất để đối chiếu và Tuyến an toàn tránh ngập, đi kèm **bảng đánh đổi chỉ số Pareto** (đi xa hơn bao nhiêu mét để giảm bao nhiêu phần trăm rủi ro) và bảng chỉ dẫn GPS từng chặng (Turn-by-Turn Navigation)."

---

### ⏱️ PHÚT 0:50 – 2:50 (2 phút 00 giây) | 4 TRỤ CỘT TƯ DUY TÍNH TOÁN THEO CHUỖI LIÊN KẾT NHÂN QUẢ

> "Để giải quyết bài toán phức tạp trên, nhóm em áp dụng triệt để **4 trụ cột Tư duy tính toán** theo đúng mạch tư duy logic mà Thầy đã giảng:
>
> **1. Trụ cột thứ nhất là Phân rã bài toán (Decomposition):**
> Thay vì dùng một mô hình Trí tuệ nhân tạo (AI) làm tất cả từ đầu đến cuối — vì AI rất dễ bị ảo giác, bịa đường hoặc chỉ đi ngược chiều — nhóm em phân rã hệ thống thành **Pipeline 7 bước độc lập**. Trong đó, AI chỉ đảm nhận 2 đầu mút: Bước 2 là trích xuất câu hỏi tự nhiên của người dùng, và Bước 7 là diễn đạt lại lời khuyên thân thiện. Toàn bộ các bước cốt lõi ở giữa (từ lọc đồ thị, tính thủy triều đến tìm đường) là **thuật toán toán học tất định 100%**, đảm bảo an toàn tuyệt đối.
>
> **2. Trụ cột thứ hai là Trừu tượng hóa (Abstraction):**
> Học tập cách Thầy trừu tượng hóa mạng Internet triệu nút thành đồ thị $G(V, E)$, nhóm em đã:
>
<<<<<<< HEAD
> **Tham số thứ hai là $\alpha$ (Alpha) — Hệ số cập nhật tin báo ngập từ người dân đi đường, lấy cảm hứng trực tiếp từ bài toán mạng Internet TCP/IP mà Thầy đã giảng:**
> Trên thực tế, ngập lụt thay đổi theo từng phút nên hệ thống của nhóm cho phép người dân bấm nút hoặc nhắn tin báo ngập trực tiếp. Nhưng vấn đề là: Nếu có 1 người nhắn vào app *'Đường Huỳnh Tấn Phát ngập 40cm'*, mà mình tin ngay 100% ($\alpha = 1$), lỡ người đó báo nhầm hoặc chỉ là sóng nước do xe tải chạy qua thì bản đồ sẽ bị nhảy loạn xạ.
> Do đó, giống hệt cách giao thức TCP/IP dùng hệ số $\alpha$ để làm mượt thời gian trễ mạng (Estimated RTT), nhóm mình đặt **$\alpha = 0.35$** kết hợp chốt chặn phải có **từ 3 người trở lên** cùng báo trong 60 phút mới cập nhật vào đồ thị: Hệ thống sẽ giữ lại **65%** mức nước nền từ trạm thủy văn và cộng thêm **35%** mức nước do người dân mới báo về. Nhờ con số $\alpha = 0.35$ này, bản đồ vừa kịp thời bẻ lái né điểm ngập mới chỉ trong trung bình **6,85 mili-giây**, vừa không bao giờ bị đánh lừa bởi 1 tin báo ảo đơn lẻ."
=======
> - Lược bỏ toàn bộ các chi tiết thừa như vỉa hè lát gạch gì, cây xanh hay hàng quán hai bên đường. Mạng lưới giao thông Nam Sài Gòn được trừu tượng hóa thành **Đồ thị có hướng $G = (V, E)$**, trong đó các ngã ba, ngã tư là tập đỉnh $V$, và các đoạn đường là tập cạnh $E$.
> - Hàng chục loại xe máy trên thị trường được nén thành một con số duy nhất: **Khoảng sáng gầm xe và chiều cao cổ pô an toàn ($C_v$)**: xe tay ga như Vision, Lead là **15cm**; xe số như Wave là **25cm**; ô tô là **45cm**.
> - Toàn bộ dữ liệu mưa, triều cường và địa hình được nén thành **Trọng số rủi ro ngập $R_e \in [0, 1]$** trên từng cạnh.
>
> **3 & 4. Trụ cột thứ ba và thứ tư là Nhận diện quy luật (Pattern Recognition) liên kết trực tiếp tới Thiết kế thuật toán (Algorithm Design):**
> Bám sát **5 kỹ thuật Pattern Recognition** mà Thầy vừa giảng trên lớp, nhóm em đã áp dụng trực tiếp vào hệ thống kèm lý do rõ ràng cho từng kỹ thuật:
>
> - **Kỹ thuật 1 — Trích xuất đặc trưng (Feature Extraction):**
>   *Lý do tại sao:* Dữ liệu đô thị và câu chat của người dân chứa rất nhiều nhiễu (như lời than phiền *"Trời ơi mưa kẹt xe quá"*, hay vỉa hè, cây xanh). Nhóm phải lọc bỏ toàn bộ nhiễu này để chỉ trích xuất đúng **3 đặc trưng vật lý quyết định ngập** là Độ trũng địa hình DEM, Mực triều Phú An, Vũ lượng mưa; và **4 đặc trưng truy vấn** là Điểm đi, Điểm đến, Loại xe và Độ sâu ngập.
> - **Kỹ thuật 2 — Phân cụm & Phân loại (Grouping & Classification / Clustering):**
>   *Lý do tại sao:* Thay vì phải viết thuật toán riêng cho hàng chục mẫu xe trên thị trường (từ Vision, Lead, SH đến Wave, Exciter, Camry), nhóm gom cụm (cluster) toàn bộ phương tiện có chung đặc tính kỹ thuật vào **3 nhóm chuẩn theo chiều cao cổ pô $C_v$**: Nhóm **Xe tay ga (15cm)**, Nhóm **Xe số (25cm)** và Nhóm **Ô tô (45cm)** để tự động hóa việc cắt cạnh ngập.
> - **Kỹ thuật 3 — Phân tích xu hướng & Chuỗi thời gian (Trend & Sequence Analysis):**
>   *Lý do tại sao:* Nước ngập và triều cường không đứng yên mà biến thiên theo chuỗi thời gian (chronological timeline). Nhóm phân tích chuỗi lịch thủy triều trạm Phú An và chuỗi tin báo ngập liên tiếp theo thời gian bằng công thức **EWMA** để nhận diện xu hướng nước đang dâng thật hay chỉ là sóng nước tạt qua tức thời.
> - **Kỹ thuật 4 — Đối sánh mẫu trực tiếp (Direct Template Matching):**
>   *Lý do tại sao:* Để quyết định một đoạn đường có đi được hay không trong vài mili-giây, hệ thống đối sánh trực tiếp độ sâu ngập thực tế $h_e$ với mẫu chuẩn (baseline) là chiều cao cổ pô $C_v$ ($h_e \ge C_v$ là khóa cạnh ngay); đồng thời đối sánh tọa độ và tên đường người dùng nhập với cơ sở dữ liệu chuẩn OSM.
> - **Kỹ thuật 5 — Biểu thức chính quy (Regular Expressions - Regex):**
>   *Lý do tại sao:* Người dân nhắn tin báo ngập bằng văn nói không cấu trúc với đủ kiểu viết tắt như *"ngập 30cm"*, *"0.3m"*, *"ngập 3 tấc"* hay *"1m2"*. Thay vì hard-code hàng trăm lệnh `if-else` cho từng cách viết hoặc phụ thuộc 100% vào AI (dễ lỗi khi mất mạng), nhóm dùng **1 dòng quy tắc Regex** (`r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>cm|m|tac)\b"`) trong module `fallback_rules.py` để bóc tách chính xác độ sâu, điểm đi – điểm đến và dùng Regex trong `guardrails.py` để chặn tấn công Prompt Injection ngay tức khắc.
>
> Từ 5 kỹ thuật nhận diện quy luật trên, nhóm thiết kế **3 giải thuật cốt lõi**:
> - *Một là **Dual-Dijkstra với trọng số phạt phi tuyến**:* Vì quy luật các đường ngắn nhất như Trần Xuân Soạn, Huỳnh Tấn Phát luôn chạy ven kênh trũng nhất, nhóm chạy 2 luồng Dijkstra song song để bẻ lái sang đường cao ráo.
> - *Hai là **Edge Splitting (Cắt cạnh mỗi 50m – 100m bằng khoảng cách 2 cây cột điện)**:* Vì quy luật đường dài 1,5km chỉ ngập cục bộ ở một hố trũng 80m, việc cắt 8.620 đường thành 45.761 đoạn ngắn giúp định vị và phạt đúng 80m ngập mà không phạt oan cả con đường dài.
> - *Ba là **Deontic Verification (Kiểm chứng ngưỡng đi vòng $\le 50\%$)**:* Phù hợp với quy luật tâm lý người đi đường chỉ chấp nhận đi vòng tối đa 50% cự ly."
>>>>>>> 9439620faa42f97dd594542a8a35509a9606bb65

---

### ⏱️ PHÚT 2:50 – 4:30 (1 phút 40 giây) | THIẾT KẾ THAM SỐ TỐI ƯU HÓA $\beta$, $\alpha$ VÀ KẾ HOẠCH TÌM ĐIỂM TỐI ƯU

> "Phần trọng tâm tiếp theo để đạt trọn vẹn điểm thưởng là: **Thiết kế tham số mà khi thay đổi nó, kết quả tối ưu của ứng dụng sẽ thay đổi, và kế hoạch tìm ra giá trị tốt nhất.** Nhóm em xây dựng 2 tham số:
>
> **1. Tham số thứ nhất là $\beta$ (Beta) — Hệ số phạt rủi ro ngập khi tìm đường:**
> Khi tính chi phí cạnh an toàn, nhóm nhân thêm lượng phạt $\beta \cdot R_e$ vào chiều dài mét. Khi thay đổi $\beta$, kết quả lộ trình thay đổi rõ rệt:
>
> - **Khi $\beta = 0$ (không phạt ngập):** Với tuyến từ **Lotte Mart Q7 về ĐH Tôn Đức Thắng**, thuật toán chọn đường ngắn nhất chỉ **850m** (đi 3 phút), nhưng đâm thẳng vào rốn ngập sâu **120cm** (ngập tới thắt lưng) $\rightarrow$ Xe tắt máy 100%.
> - **Khi tăng $\beta \ge 10$ (quá sợ nước):** Thấy vũng nước nông 2–3cm thuật toán cũng né, làm tuyến đường bị kéo dài vòng vèo lãng phí mà độ an toàn không tăng thêm.
> - **Kế hoạch tìm ra $\beta$ tối ưu:** Nhóm đã lập trình script kiểm thử tự động (`evaluation/parameter_study.py`) chạy trên **100 kịch bản điểm đi – đến thực tế** khắp Quận 7, Quận 8 và Nhà Bè, cho quét $\beta$ tăng dần từ 0 đến 10 với bước nhảy 0,5. Kết quả thực nghiệm chứng minh **$\beta = 4.5$ chính là 'điểm hội tụ vàng' (Sweet Spot)**: Tại $\beta = 4.5$, mức giảm rủi ro trung bình trên toàn mạng lưới **chạm đỉnh tối đa 40,8%** (riêng tuyến Lotte Q7 $\to$ ĐH TĐT giảm tới **85,9% rủi ro**), trong khi độ đi vòng trung bình được khống chế ở mức **48,5%** — nằm trọn vẹn dưới ngưỡng chịu đựng 50% của người dân.
>
> **2. Tham số thứ hai là $\alpha$ (Alpha) — Hệ số làm mượt tin báo ngập cộng đồng EWMA, kế thừa trực tiếp từ gợi ý của Thầy về giao thức mạng TCP/IP:**
> Trong thực tế, nước ngập thay đổi từng phút nên hệ thống cho phép người dân gửi tin báo ngập về. Nhưng nếu một người vừa nhắn *'Đường Huỳnh Tấn Phát ngập 40cm'* mà hệ thống tin ngay 100% ($\alpha = 1.0$), lỡ đó là tin báo nhầm hoặc sóng nước do xe tải lớn tạt qua thì bản đồ sẽ bị nhảy loạn xạ.
>
<<<<<<< HEAD
> - **Đầu tiên, nhóm thử lấy nguyên con số $\alpha = 0.125$ của giao thức TCP/IP:** *Trong mạng Internet, mỗi giây có hàng trăm gói tin gửi về nên $\alpha = 0.125$ hội tụ rất nhanh. Nhưng trên đường phố ngập nước, chỉ có vài người dân nhắn tin báo ngập. Khi thử $\alpha = 0.125$ trên một đoạn đường đang có mức nước nền 5cm mà người dân báo ngập sâu 40cm: sau người thứ nhất báo, máy tính mới nâng mức nước lên 9,3cm; sau người thứ hai báo cũng mới lên 13,2cm — tức là vẫn thấp hơn cổ pô xe tay ga 15cm nên thuật toán vẫn chưa chịu đổi đường! Đợi tới người thứ 4, thứ 5 mới đổi đường thì quá trễ.*
> - **Tiếp theo, nhóm thử đẩy $\alpha$ lên cao từ $0.50$ trở lên:** *Lúc này chỉ cần **1 người duy nhất** bấm nhầm hoặc cố tình báo giả ngập 40cm là mức nước trên máy tính vọt ngay từ 5cm lên **22,5cm**, lập tức khóa oan con đường đó. Như vậy là mất khả năng chống nhiễu.*
> - **Khi nhóm tinh chỉnh về đúng $\alpha = 0.35$:** *Con số này khớp hoàn hảo với ngưỡng gầm xe 15cm – 25cm và quy tắc đồng thuận 3 người của nhóm:*
>   1. *Khi có **người thứ nhất** báo ngập 40cm: mức nước mới tính ra là **17,25cm** — vừa đủ để nhắc nhở xe tay ga gầm thấp 15cm cẩn thận, nhưng chưa khóa đường của xe số 25cm và chưa ghi đè vào Database (nên nếu là 1 người báo giả thì hệ thống không bị lừa).*
>   2. *Khi có **người thứ 2 và người thứ 3** tiếp tục báo ngập 40cm: mức nước vượt mốc **25,2cm rồi 30,4cm**, lúc này hệ thống vừa khóa hẳn đoạn ngập cho toàn bộ xe máy, vừa đủ mốc **3 người đồng thuận** để cập nhật vào CSDL.*
>
> *Nhờ vậy, $\alpha = 0.35$ là con số duy nhất giúp hệ thống không bị lừa bởi 1 tin báo giả đơn lẻ, nhưng chỉ cần 2 đến 3 người dân báo thật là lập tức bẻ lái cứu xe ngay ạ!"
> *
>
> Dưới đây là bản **phân tích chi tiết, mạch lạc và trực diện** toàn bộ các câu hỏi của bạn: **Input/Output là gì, Dữ liệu lấy từ đâu, Dạng như thế nào**, cùng **chuỗi liên kết logic từ Abstraction $\to$ Pattern Recognition $\to$ Algorithm**.
>
> Bạn có thể dùng tài liệu này làm **phao cứu sinh (cheat sheet)** khi thuyết trình hoặc trả lời câu hỏi vấn đáp của Thầy.
>
> ---
>
> # PHẦN 1: INPUT VÀ OUTPUT LÀ GÌ? (GHI RÕ RÀNG TỪNG CẤP ĐỘ)
>
> Hệ thống được chia làm **2 cấp độ**: Cấp độ Hệ thống (Người dùng nhìn thấy) và Cấp độ Thuật toán lõi (Toán học xử lý).
>
> ```
> [ NGƯỜI DÙNG ] ──(Input câu hỏi)──► [ FLOODAWARE PIPELINE ] ──(Output 2 tuyến + Bản đồ)──► [ NGƯỜI DÙNG ]
>                                             │
>                                             ▼ (Giải mã tọa độ, gầm xe, mưa, triều)
>                                     [ THUẬT TOÁN DIJKSTRA ]
>                                     • Input:  Đồ thị G(V, E, W), Nút s, Nút t
>                                     • Output: Dãy Node IDs, Tọa độ GPS, Chi phí
> ```
> ### 1.1. Cấp độ Toàn hệ thống (End-to-End System)
>
> * **INPUT (Đầu vào từ người dùng):**
>
>   1. **Câu hỏi tự nhiên (Chuỗi văn bản):** Ví dụ: *"Mưa to quá, mình đi xe Vision từ Lotte Mart Q7 về ĐH Tôn Đức Thắng thì đi ngả nào an toàn?"*
>   2. **Hoặc chọn trực tiếp qua Form UI:**
>      - **Điểm xuất phát (`origin`):** Tên địa danh hoặc tọa độ GPS (VD: `"Lotte Mart Quận 7"` $\to$ `10.7441, 106.7008`).
>      - **Điểm đến (`destination`):** Tên địa danh (VD: `"ĐH Tôn Đức Thắng"` $\to$ `10.7327, 106.6992`).
>      - **Phương tiện (`vehicle_type`):** `scooter` (xe tay ga, gầm 15cm), `motorbike` (xe số, gầm 25cm), `car` (ô tô, gầm 45cm).
>      - **Mức mưa (`rain_level`):** `none` (0.0), `light` (0.5), `medium` (1.0), `heavy` (2.0).
>      - **Mực nước triều (`tide_level`):** Tra cứu tự động theo giờ tại trạm Phú An (VD: `1.48m`).
> * **OUTPUT (Đầu ra hệ thống trả về):**
>
>   1. **Hai tuyến đường song song (Dual-Path):**
>      - **Tuyến ngắn nhất ($P_{\text{short}}$):** Chiều dài địa lý nhỏ nhất (VD: 850m), nhưng cảnh báo ngập sâu (120cm) và nguy cơ chết máy cao.
>      - **Tuyến tránh ngập an toàn ($P_{\text{safe}}$):** Chiều dài đi vòng (VD: 3.63km), độ sâu nước an toàn ($< 15\text{cm}$), rủi ro ngập thấp.
>   2. **Bộ chỉ số đánh đổi Pareto (KPI Trade-off):**
>      - Cự ly đi vòng tăng thêm: $\Delta L = +2.78\text{km}$ ($+327\%$).
>      - Rủi ro ngập giảm được: $\Delta R = 77.6\%$ (chỉ còn $19\%$ rủi ro).
>   3. **Chỉ dẫn từng chặng (Turn-by-Turn GPS Navigation):** Dạng danh sách như Google Maps: *"Xuất phát từ Lotte Mart $\to$ Rẽ phải vào Nguyễn Thị Thập đi 1.2km $\to$ Rẽ trái vào Nguyễn Hữu Thọ $\to$ Đến ĐH Tôn Đức Thắng"*.
>   4. **Trực quan hóa đa tầng:**
>      - Bản đồ 3D PyDeck (thấy khối nhà đô thị và các vùng ngập màu cam/đỏ).
>      - Bản đồ 2D Folium (vẽ đường đỏ nét đứt cho $P_{\text{short}}$, đường xanh nét liền cho $P_{\text{safe}}$).
>      - Biểu đồ mặt cắt địa hình ORS (thấy các hố trũng lòng chảo).
>   5. **Câu trả lời ngôn ngữ tự nhiên:** Được sinh bởi AI nhưng giữ nguyên 100% con số tính toán tất định kèm khuyến cáo an toàn.
>
> ---
>
> ### 1.2. Cấp độ Thuật toán lõi (Dijkstra Pathfinder)
>
> * **INPUT của thuật toán:**
>   - **Đồ thị giao thông có hướng:** $G = (V, E)$.
>   - **Nút xuất phát ($s$) và Nút đích ($t$):** Được xác định qua hàm tìm nút gần nhất `find_nearest_node(lat, lon)` trên đồ thị.
>   - **Hàm trọng số cạnh $W(e)$:**
>     - Tuyến ngắn nhất: $W_{\text{short}}(e) = L_e$
>     - Tuyến an toàn: $W_{\text{safe}}(e) = L_e \cdot \Big[1 + \gamma_{\text{rain}} \cdot \min(4.0, \beta \cdot R_e) \cdot \text{VehicleFactor}(h_e, C_v)\Big]$
> * **OUTPUT của thuật toán:**
>   - Dãy chỉ số đỉnh đi qua: `node_ids = [245102, 245103, 245150, ...]`
>   - Dãy tọa độ hình học bám khít lòng đường: `coordinates = [(10.7441, 106.7008), ...]`
>   - Tổng chiều dài thực tế: `total_length_m = 3630.0`
>   - Điểm rủi ro trung bình: `average_risk_score = 0.19`
>   - Độ sâu trũng sâu nhất trên lộ trình: `max_sink_depth_m = 0.12`
>
> ---
>
> # PHẦN 2: DỮ LIỆU LẤY TỪ ĐÂU? DẠNG NHƯ THẾ NÀO? (DATA PROVENANCE & FORMAT)
>
> Dự án sử dụng **5 nguồn dữ liệu thực tế** được tổ chức chặt chẽ:
>
> ```
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | Loại dữ liệu              | Nguồn gốc lấy từ đâu? (Provenance) | Định dạng & Cấu trúc lưu trữ (Data Format)  |
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | 1. Mạng lưới đường xá     | Trích xuất từ OpenStreetMap (OSM)  | • File GraphML: road_graph_q7.graphml       |
> |    (Road Network)         | bằng thư viện OSMnx trong Bounding | • SQLite DB: flood_route.db                 |
> |                           | Box Quận 7, Quận 8, Nhà Bè.        | - Đỉnh V: (node_id, lat, lon)               |
> |                           |                                    | - Cạnh E: (u, v, length_m, oneway, geometry)|
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | 2. Độ cao & Trũng ngập    | Mô hình số độ cao DEM (Digital     | • Trường dữ liệu gán trực tiếp vào cạnh E:  |
> |    (Elevation & Sinks)    | Elevation Model / LiDAR) trắc địa  | - sink_depth_m: Float [0.0 -> 1.5] (mét)     |
> |                           | TP.HCM (vùng hạ lưu sông Sài Gòn). | - risk_score: Float [0.0 -> 1.0] (chuẩn hóa)|
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | 3. Dự báo Thủy triều      | Đài Khí tượng Thủy văn Nam Bộ      | • File CSV: data/raw/tide_forecast_phu_an   |
> |    (Tidal Forecast)       | (Trạm đo Phú An - Sông Sài Gòn).   | • Bảng SQLite: tide_schedule                |
> |                           |                                    | - timestamp: YYYY-MM-DD HH:MM:SS            |
> |                           |                                    | - water_level_m: Float (VD: 1.48m)          |
> |                           |                                    | Tra cứu O(log N) nhị phân & nội suy tuyến tính|
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | 4. Lượng mưa & Thời tiết  | Người dùng cấu hình trên UI hoặc   | • Enum RainLevel (Pydantic Schema):         |
> |    (Rain Level)           | API thời tiết Open-Meteo.          | - none:   gamma = 0.0                       |
> |                           |                                    | - light:  gamma = 0.5                       |
> |                           |                                    | - medium: gamma = 1.0                       |
> |                           |                                    | - heavy:  gamma = 2.0                       |
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> | 5. Báo ngập cộng đồng     | Người dùng gửi tin qua Khung Chat  | • JSON Object (Pydantic FloodReport):       |
> |    (Crowdsourced Reports) | (is_community_report = true).      | - location_name: Chuỗi (VD: Huỳnh Tấn Phát) |
> |                           |                                    | - status: "dry" | "shallow" | "deep"        |
> |                           |                                    | - water_depth_cm: Float (VD: 40.0cm)        |
> +───────────────────────────+────────────────────────────────────+─────────────────────────────────────────────+
> ```
> ---
>
> # PHẦN 3: LIÊN KẾT CHẶT CHẼ: ABSTRACTION $\rightarrow$ PATTERN RECOGNITION $\rightarrow$ ALGORITHM DESIGN
>
> Đây là mạch tư duy tính toán (Computational Thinking) cốt lõi để ăn trọn điểm:
=======
> Nhớ lại bài giảng của Thầy về cách giao thức **TCP/IP dùng công thức EWMA (RFC 6298)** để tính thời gian trễ khứ hồi ước lượng (Estimated RTT):
>>>>>>> 9439620faa42f97dd594542a8a35509a9606bb65
>
> $$
> \text{EstimatedRTT}_t = (1 - \alpha) \cdot \text{EstimatedRTT}_{t-1} + \alpha \cdot \text{SampleRTT}_t
> $$
>
> Nhóm em áp dụng đúng nguyên lý này để lọc nhiễu dữ liệu ngập:
>
> $$
> h_{\text{mới}} = (1 - \alpha) \cdot h_{\text{nền}} + \alpha \cdot h_{\text{báo cáo}}
> $$
>
> **2. Tham số thứ hai là $\alpha$ (Alpha) — Hệ số làm mượt tin báo ngập cộng đồng EWMA, kế thừa trực tiếp từ gợi ý của Thầy về giao thức mạng TCP/IP:**
> Trong thực tế, nước ngập thay đổi từng phút nên hệ thống cho phép người dân gửi tin báo ngập về. Nhưng nếu một người vừa nhắn *'Đường Huỳnh Tấn Phát ngập 40cm'* mà hệ thống tin ngay 100% ($\alpha = 1.0$), lỡ đó là tin báo nhầm hoặc sóng nước do xe tải lớn tạt qua thì bản đồ sẽ bị nhảy loạn xạ.
>
> Nhóm thử nghiệm từ mốc chuẩn $\alpha = 0.125$ của mạng Internet đến **$\alpha = 0.35$** kết hợp điều kiện đồng thuận: phải có **từ 3 người cùng báo** trong 60 phút mới chính thức cập nhật vào CSDL. Với $\alpha = 0.35$, một tin báo ảo đơn lẻ chỉ làm mực nước nhích nhẹ 17cm (chưa khóa đường xe số và chưa sửa Database), nhưng khi có 2 đến 3 người cùng báo thật thì mực nước lập tức vượt mốc 25cm – 30cm, hệ thống bẻ lái né điểm ngập chỉ trong **6,85 mili-giây** (nhanh gấp 10 lần một cái chớp mắt)."

---

### ⏱️ PHÚT 4:30 – 5:00 (30 giây) | KẾT LUẬN GỌN GÀNG & TỰ TIN

> "Tóm lại, nhờ kết hợp chặt chẽ **4 trụ cột Tư duy tính toán** — từ việc phân rã Pipeline 7 bước, trừu tượng hóa đồ thị $G(V,E)$ cắt cạnh 50m bằng 2 cây cột điện, cho đến việc tối ưu hóa 2 tham số **$\beta = 4.5$** và **$\alpha = 0.35$** trên 100 kịch bản thực tế — hệ thống **FloodAware** của nhóm em đã giải quyết trọn vẹn bài toán đánh đổi giữa **quãng đường đi vòng** và **sự an toàn của chiếc xe máy**.
>
> Phần trình bày của nhóm em xin kết thúc tại đây. Cảm ơn Thầy và các bạn đã chú ý lắng nghe, nhóm em rất sẵn sàng nhận câu hỏi phản biện từ Thầy ạ!"

---

## 💡 MẸO GHI BẢNG TRẮNG TRONG 15 GIÂY (NẾU NÓI CHAY KHÔNG DÙNG SLIDE)

Trước khi bắt đầu nói (hoặc trong lúc bước lên bục), bạn hãy dùng phấn/bút dạ viết thật nhanh **3 dòng chữ lớn** này lên góc bảng:

```text
1. G(V, E, W) | Cắt cạnh: 50m - 100m (2 cột điện) | Ống pô: 15cm - 25cm - 45cm
2. Lotte Q7 -> ĐH TĐT: 850m (ngập 120cm) vs 3,63km (né sạch, giảm 86% rủi ro)
3. Tham số tối ưu: Beta = 4.5 (Phạt ngập Pareto) & Alpha = 0.35 (Lọc nhiễu EWMA từ TCP/IP)
```

Khi nói đến phần nào, bạn chỉ tay nhẹ vào dòng chữ đó trên bảng, Giảng viên sẽ thấy tư duy của bạn cực kỳ trực quan và chuyên nghiệp.

---

# 📚 CẨM NANG TRA CỨU SÂU & DỮ LIỆU ĐỂ TRẢ LỜI VẤN ĐÁP (CHEAT SHEET)

*(Dưới đây là phần phân tích chi tiết, đầy đủ số liệu toán học và bảng biểu mà bạn đã chuẩn bị, được chuẩn hóa để bạn tự tin trả lời bất kỳ câu hỏi phản biện nào của Giảng viên).*

---

## 🔍 PHẦN 1: BẢNG TRA CỨU INPUT / OUTPUT Ở 2 CẤP ĐỘ

```text
[ NGƯỜI DÙNG ] ──(Input: Câu hỏi / UI Form)──► [ FLOODAWARE PIPELINE ] ──(Output: 2 Tuyến + Bản đồ)──► [ NGƯỜI DÙNG ]
                                                      │
                                                      ▼ (Giải mã tọa độ, gầm xe, mưa, triều)
                                              [ THUẬT TOÁN DIJKSTRA ]
                                              • Input:  Đồ thị G(V, E, W), Nút s, Nút t
                                              • Output: Dãy Node IDs, Tọa độ GPS, Chi phí
```

### 1. Cấp độ Toàn hệ thống (End-to-End System)

- **INPUT:**
  1. Câu hỏi ngôn ngữ tự nhiên: *"Mưa to quá, mình đi xe Vision từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào không ngập?"*
  2. Các trường chọn trực tiếp qua Form UI:
     - `origin`: Điểm xuất phát (Tên địa danh hoặc tọa độ GPS: `10.7441, 106.7008`).
     - `destination`: Điểm đến (`ĐH Tôn Đức Thắng` $\to$ `10.7327, 106.6992`).
     - `vehicle_type`: `scooter` (gầm 15cm), `motorbike` (gầm 25cm), `car` (gầm 45cm).
     - `rain_level`: `none` (0.0), `light` (0.5), `medium` (1.0), `heavy` (2.0).
     - `tide_level`: Mực nước triều thời gian thực tra từ trạm Phú An (VD: `1.48m`).
- **OUTPUT:**
  1. Hai tuyến đường song song (Dual-Path): Tuyến ngắn nhất $P_{\text{short}}$ (850m, ngập 120cm) và Tuyến an toàn $P_{\text{safe}}$ (3.63km, ngập $<10\text{cm}$).
  2. Bộ chỉ số đánh đổi Pareto (KPI Trade-off): Đi xa thêm $\Delta L = +2.78\text{km}$ (+327%), giảm rủi ro $\Delta R = 85.9\%$.
  3. Bảng chỉ dẫn GPS từng chặng (Turn-by-Turn GPS Navigation) chuẩn Google Maps.
  4. Trực quan hóa bản đồ 3D PyDeck, 2D Folium và Biểu đồ mặt cắt địa hình Plotly.
  5. Câu trả lời tự nhiên từ AI tổng hợp kết quả tất định.

### 2. Cấp độ Thuật toán lõi (Dijkstra Pathfinder)

- **INPUT:**

  - Đồ thị có hướng: $G = (V, E)$.
  - Nút xuất phát ($s$) và nút đích ($t$) sau khi ánh xạ tọa độ GPS vào đồ thị.
  - Hàm trọng số cạnh $W(e)$:
    - Tuyến ngắn: $W_{\text{short}}(e) = L_e$
    - Tuyến an toàn: $W_{\text{safe}}(e) = L_e \cdot \Big[1 + \gamma_{\text{rain}} \cdot \min(4.0, \beta \cdot R_e) \cdot \text{VehicleFactor}(h_e, C_v)\Big]$
- **OUTPUT:**

  - Danh sách ID nút: `node_ids = [245102, 245103, 245150, ...]`
  - Danh sách tọa độ GPS bám khít hình học đường: `coordinates = [(10.7441, 106.7008), ...]`
  - Tổng chiều dài thực tế: `total_length_m = 3630.0`
  - Điểm rủi ro trung bình: `average_risk_score = 0.14`
  - Độ sâu hố ngập lớn nhất trên tuyến: `max_sink_depth_m = 0.08`
- **INPUT:**

  - Đồ thị có hướng: $G = (V, E)$.
  - Nút xuất phát ($s$) và nút đích ($t$) sau khi ánh xạ tọa độ GPS vào đồ thị.
  - Hàm trọng số cạnh $W(e)$:
    - Tuyến ngắn: $W_{\text{short}}(e) = L_e$
    - Tuyến an toàn: $W_{\text{safe}}(e) = L_e \cdot \Big[1 + \gamma_{\text{rain}} \cdot \min(4.0, \beta \cdot R_e) \cdot \text{VehicleFactor}(h_e, C_v)\Big]$
- **OUTPUT:**

  - Danh sách ID nút: `node_ids = [245102, 245103, 245150, ...]`
  - Danh sách tọa độ GPS bám khít hình học đường: `coordinates = [(10.7441, 106.7008), ...]`
  - Tổng chiều dài thực tế: `total_length_m = 3630.0`
  - Điểm rủi ro trung bình: `average_risk_score = 0.14`
  - Độ sâu hố ngập lớn nhất trên tuyến: `max_sink_depth_m = 0.08`

---

## 🗄️ PHẦN 2: BẢNG NGUỒN GỐC DỮ LIỆU & ĐỊNH DẠNG (DATA PROVENANCE & FORMAT)

| Loại dữ liệu                                                 | Nguồn gốc thu thập (Data Provenance)                                                                                   | Định dạng & Cấu trúc lưu trữ (Data Format)                                                                                                                                                                                |
| :-------------------------------------------------------------- | :------------------------------------------------------------------------------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1. Mạng lưới đường xá** *(Road Network)*       | Trích xuất từ **OpenStreetMap (OSM)** bằng thư viện `osmnx` trong ranh giới Quận 7, Quận 8, Nhà Bè.    | • File GraphML: `data/processed/road_graph_q7.graphml`• SQLite DB: `flood_route.db` (bảng `road_master`, `routing_edges`)- Đỉnh $V$: `(node_id, lat, lon)`- Cạnh $E$: `(u, v, length_m, oneway, geometry)` |
| **2. Cao độ & Hố trũng** *(Elevation & Sinks)*      | Mô hình số độ cao **DEM (Digital Elevation Model / LiDAR)** trắc địa TP.HCM vùng hạ lưu sông Sài Gòn. | • Gán trực tiếp vào từng cạnh $e \in E$:- `sink_depth_m`: Float $[0.0 \to 1.5]$ (mét)- `risk_score`: Float $[0.0 \to 1.0]$ (chuẩn hóa)                                                                       |
| **3. Dự báo Thủy triều** *(Tidal Forecast)*         | **Đài Khí tượng Thủy văn Nam Bộ** (Trạm đo Phú An trên sông Sài Gòn).                                | • File CSV: `data/raw/tide_forecast_phu_an.csv`• Bảng SQLite: `tide_schedule`- `timestamp`: YYYY-MM-DD HH:MM:SS- `water_level_m`: Float (VD: 1.48m)• Tra cứu $O(\log N)$ nhị phân & nội suy tuyến tính       |
| **4. Lượng mưa & Thời tiết** *(Rain Level)*        | Người dùng cấu hình trên UI hoặc API thời tiết **Open-Meteo**.                                             | • Pydantic Schema Enum `RainLevel`: `none` ($\gamma=0.0$), `light` ($\gamma=0.5$), `medium` ($\gamma=1.0$), `heavy` ($\gamma=2.0$).                                                                           |
| **5. Báo ngập cộng đồng** *(Crowdsourced Reports)* | Người dùng gửi tin qua Khung Chat hoặc nút bấm báo ngập.                                                         | • Bảng SQLite `user_feedback` & Pydantic Schema:- `location_name`: Chuỗi (VD: Huỳnh Tấn Phát)- `water_depth_cm`: Float (VD: 40.0cm)- `timestamp`: Giờ báo cáo                                                   |

---

## 🔗 PHẦN 3: PHÂN TÍCH SÂU 4 CHUỖI LIÊN KẾT COMPUTATIONAL THINKING

$$
\text{Hiện thực đô thị ngập nước TP.HCM} \xrightarrow[\text{Lược bỏ chi tiết thừa}]{\textbf{1. ABSTRACTION}} \text{Mô hình Đồ thị toán học } G(V,E,W) \xrightarrow[\text{Phát hiện quy luật}]{\textbf{2. PATTERN RECOGNITION}} \text{Nhận diện 4 Mẫu cốt lõi} \xrightarrow[\text{Hiện thực hóa giải thuật}]{\textbf{3. ALGORITHM DESIGN}} \text{Thuật toán cụ thể}
$$

### Chuỗi 1: Bẫy đường ngắn nhất $\implies$ Thuật toán Dual-Dijkstra với Trọng số Phạt Phi Tuyến

- **Abstraction:** Lược bỏ vỉa hè, biển hiệu, màu sơn. Chỉ giữ lại Đỉnh $V$ (giao lộ) và Cạnh $E$ (đoạn đường).
- **Pattern Recognition (Bẫy đường ngắn nhất):** Các tuyến đường cự ly ngắn nhất thường chạy men theo kênh rạch (Trần Xuân Soạn, Huỳnh Tấn Phát) nên cốt nền cực thấp, luôn ngập đầu tiên khi triều lên. Dijkstra truyền thống chỉ xét $W = L$ sẽ luôn luôn chọn đường này và dìm người dùng vào rốn ngập sâu 120cm.
- **Algorithm Design (Dual-Dijkstra):** Chạy song song 2 lượt Dijkstra:
  - Tuyến ngắn nhất: $W_{\text{short}}(e) = L_e$ để làm mốc đối chứng.
  - Tuyến an toàn: $W_{\text{safe}}(e) = L_e \cdot [1 + \gamma \cdot \min(4.0, \beta \cdot R_e) \cdot \text{VehicleFactor}]$. Với $\beta = 4.5$, trọng số ảo của đoạn ngập bị thổi phồng lên gấp 5 lần, ép thuật toán tự động bẻ lái sang trục đường cao ráo.

### Chuỗi 2: Hố ngập cục bộ trong cạnh dài $\implies$ Thuật toán Edge Splitting (Cắt cạnh mỗi 50m)

- **Abstraction:** Một tuyến đường dài ngoài đời ban đầu được biểu diễn bằng 1 cạnh đơn $e = (u, v)$ dài 1.500m.
- **Pattern Recognition (Local Sink Pattern):** Đường Sài Gòn không bao giờ ngập đều; đường 1,5km phần lớn cao ráo, chỉ ngập đúng một hố trũng 80m ở giữa. Nếu để nguyên cạnh 1,5km: hoặc là phạt oan cả 1,5km khiến người dân phải đi vòng vô lý, hoặc lấy rủi ro trung bình làm loãng số liệu khiến xe đâm vào hố ngập chết máy.
- **Algorithm Design (EdgeSpliter):** Quét toàn bộ cạnh trên đồ thị, chèn thêm các đỉnh phụ cách nhau 50m – 100m (khoảng cách 2 cây cột điện). Nhờ đó, định vị và phạt đúng hố ngập 80m, còn 1.420m đường ráo vẫn giữ nguyên chi phí thấp.

### Chuỗi 3: Ngưỡng tâm lý đi vòng $\implies$ Bộ kiểm chứng Deontic Verification (Bước 6)

- **Abstraction:** Hàng chục loại xe ngoài đời được nén thành chiều cao an toàn cổ pô $C_v$ (15cm cho xe ga, 25cm cho xe số).
- **Pattern Recognition (Pareto Detour Tolerance):** Người đi xe máy sẵn sàng đi vòng xa hơn 20% – 30% để xe an toàn; nhưng nếu phải đi xa hơn **+50%**, tâm lý người dân sẽ từ chối đi theo app và liều mình lội nước.
- **Algorithm Design (Deontic Verification):** Tại Bước 6 của Pipeline, hệ thống kiểm tra điều kiện cứng: nếu $\text{DetourPercent} > 50\%$, hệ thống không cố ép người dùng đi đường vòng quá xa mà tự động kích hoạt cờ cảnh báo `WARN`, giải thích rõ sự đánh đổi để người dùng tự quyết định.

### Chuỗi 4: Tín hiệu cộng đồng chứa nhiễu $\implies$ Thuật toán EWMA kế thừa từ TCP/IP (RFC 6298)

- **Abstraction:** Tin nhắn báo ngập được chuẩn hóa thành độ sâu số thực $h_{\text{báo cáo}}$ (cm).
- **Pattern Recognition (Noisy Crowdsourced Signals):** Tin báo người dùng rất nhanh nhưng dễ bị nhiễu do tin ảo, bấm nhầm, hoặc sóng nước xe tải tạt qua làm cảm biến dềnh lên tức thời. Nếu lập tức đổi đường theo 1 tin báo, bản đồ sẽ nhảy giật cục liên tục.
- **Algorithm Design (EWMA Low-pass Filter):** Áp dụng công thức EWMA tương tự Estimated RTT trong TCP/IP:

  $$
  \hat{h}_t = (1 - \alpha) \cdot \hat{h}_{t-1} + \alpha \cdot h_{\text{báo cáo}}
  $$

  Một tin báo ảo đơn lẻ chỉ làm mức nước nhích nhẹ (không làm đổi đường), nhưng khi có từ 3 người trở lên cùng xác nhận trong 60 phút, hệ thống bẻ lái tuyến đường an toàn ngay lập tức.

### Bảng đối chiếu 5 Kỹ thuật Pattern Recognition (Theo đúng Slide bài giảng của Thầy) & Lý do áp dụng

| Kỹ thuật trong bài giảng của Thầy | Bản chất lý thuyết (Slide của Thầy) | Áp dụng thực tế trong code FloodAware | Lý do tại sao phải dùng kỹ thuật này? (Why?) |
| :--- | :--- | :--- | :--- |
| **1. Feature Extraction**<br>*(Trích xuất đặc trưng)* | Cô lập các thuộc tính quan trọng nhất định nghĩa xu hướng, loại bỏ nhiễu không liên quan (irrelevant noise). | • Từ dữ liệu đô thị: Chỉ trích xuất `sink_depth_m` (DEM), `water_level_m` (Phú An), `rain_level`.<br>• Từ câu chat: Lọc bỏ lời than phiền, chỉ giữ `(origin, dest, vehicle, depth_cm)`. | Nếu giữ lại nhiễu (cây cối, biển hiệu, câu cảm thán), đồ thị và bộ giải mã sẽ bị quá tải và tính sai trọng số ngập. |
| **2. Grouping & Classification (Clustering)**<br>*(Phân cụm & Phân loại)* | Gom các điểm dữ liệu hoặc bài toán con có chung thuộc tính vào các cụm (clusters/cohorts) riêng biệt. | • Gom hàng chục dòng xe (Vision, Lead, SH, Wave, Sirius, Ô tô...) vào **3 cụm chuẩn $C_v$**: `Scooter (15cm)`, `Motorbike (25cm)`, `Car (45cm)` (`src/ai/fallback_rules.py`).<br>• Phân cụm 45.761 đoạn đường thành 3 mức rủi ro. | Giúp **tự động hóa (Automation)**: Không cần viết hàm kiểm tra riêng cho từng hãng xe hay từng mẫu xe mới ra mắt; chỉ cần ánh xạ vào đúng cụm $C_v$. |
| **3. Trend & Sequence Analysis**<br>*(Phân tích chuỗi & Xu hướng)* | Đánh giá dữ liệu theo trục thời gian (chronological timelines) hoặc chuỗi có thứ tự để nhận diện quy luật/quỹ đạo. | • Nội suy chuỗi thời gian thủy triều trạm Phú An (`tide_schedule`).<br>• Phân tích chuỗi tin báo ngập liên tiếp theo thời gian bằng bộ lọc **EWMA ($\alpha = 0.35$)** + cửa sổ đồng thuận 60 phút. | Nước ngập biến thiên theo thời gian thực. Phân tích theo chuỗi giúp phân biệt **xu hướng nước dâng thật** (2–3 tin báo liên tiếp) với **nhiễu tức thời** (1 tin bấm nhầm). |
| **4. Direct Template Matching**<br>*(Đối sánh mẫu trực tiếp)* | So sánh trực tiếp chữ ký dữ liệu đầu vào với một mẫu chuẩn (rigorous baseline) để tính tỷ lệ khớp. | • So sánh trực tiếp độ sâu nước $h_e$ với ngưỡng baseline $C_v$ ($h_e \ge C_v \implies$ cắt cạnh).<br>• Đối sánh tên đường người dùng nhập với từ điển chuẩn `KNOWN_STREETS` (`spatial_utils.py`). | Đảm bảo **tốc độ thời gian thực (6,85ms)** và **độ chính xác tất định 100%**, không cần chờ mô hình AI suy luận. |
| **5. Regular Expressions (Regex)**<br>*(Biểu thức chính quy)* | Định nghĩa ma trận quy tắc ký tự (alphanumeric rule matrices) để phân tích, xác thực văn bản phi cấu trúc chỉ bằng 1 dòng quy tắc. | • `DEPTH_PATTERN`: `r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>cm|m|tac)\b"` & `r"(?P<met>\d+)\s*m\s*(?P<dec>\d)\b"` (`fallback_rules.py`).<br>• `INJECTION_REGEXES` & `SECRET_LEAK_PATTERNS` (`guardrails.py`). | Thay vì hard-code hàng trăm lệnh `if-else` cho mọi kiểu viết (*"30cm", "0.3m", "3 tấc", "1m5"*) hoặc phụ thuộc LLM khi mất mạng, **1 dòng Regex** bắt trọn mọi biến thể trong `< 0.1ms` và chặn đứng hacker Prompt Injection. |

---

## 🛡️ PHẦN 4: BỘ CÂU HỎI VẤN ĐÁP KHI GIẢNG VIÊN HỎI XOÁY

### Câu hỏi 0 (Mới cập nhật theo bài giảng hôm nay): "Trong 5 kỹ thuật Pattern Recognition thầy vừa dạy (Feature Extraction, Clustering, Sequence Analysis, Template Matching, Regex), nhóm em dùng kỹ thuật nào và tại sao?"

> **Trả lời:**
> *"Dạ thưa Thầy, nhóm em áp dụng trọn vẹn cả **5 kỹ thuật Pattern Recognition** trong bài giảng hôm nay vào hệ thống FloodAware, cụ thể là:
> 1. **Feature Extraction (Trích xuất đặc trưng):** Tụi em lọc bỏ toàn bộ nhiễu văn bản và chi tiết đô thị thừa, chỉ cô lập đúng 3 đặc trưng gây ngập là Độ trũng DEM, Triều cường Phú An, Lượng mưa và 4 đặc trưng câu hỏi (Điểm đi, Điểm đến, Loại xe, Độ sâu ngập).
> 2. **Grouping & Classification (Phân cụm):** Thay vì viết code riêng cho hàng chục mẫu xe Vision, Lead, Wave, Exciter..., tụi em phân cụm tất cả vào **3 nhóm chuẩn theo chiều cao cổ pô $C_v$**: Xe ga (15cm), Xe số (25cm) và Ô tô (45cm) để tự động hóa việc tìm đường.
> 3. **Trend & Sequence Analysis (Phân tích chuỗi thời gian):** Tụi em phân tích chuỗi lịch thủy triều theo giờ và chuỗi tin báo ngập liên tiếp qua công thức **EWMA ($\alpha = 0.35$)** để nhận diện xu hướng nước đang dâng thật chứ không bị lừa bởi 1 tin nhiễu đơn lẻ.
> 4. **Direct Template Matching (Đối sánh mẫu trực tiếp):** Hệ thống đối sánh trực tiếp mực nước $h_e$ với mẫu chuẩn $C_v$ để khóa ngay đoạn đường ngập sâu vượt cổ pô, và đối sánh tên đường với từ điển chuẩn OSM.
> 5. **Regular Expressions (Regex):** Thay vì viết hàng trăm câu lệnh `if-else` cho từng cách người dân nhắn tin báo ngập như *'ngập 30cm'*, *'0.3m'*, *'ngập 3 tấc'* hay *'1m2'*, tụi em dùng **1 dòng Regex** trong `src/ai/fallback_rules.py` để bóc tách chính xác 100% ngay cả khi đứt mạng không gọi được AI, đồng thời dùng Regex trong `guardrails.py` để chặn Prompt Injection và chống lộ API Key ạ!"*

### Câu hỏi 1: "Tại sao nhóm chọn đúng $\beta = 4.5$? Quá trình tìm ra con số này như thế nào?"

> **Trả lời:***"Dạ thưa Thầy, nhóm em không chọn cảm tính mà đã lập trình script thực nghiệm `evaluation/parameter_study.py` quét $\beta$ từ 0 đến 10 trên **100 kịch bản điểm đi – đến thực tế** tại Quận 7, Quận 8 và Nhà Bè:
>
> - Khi $\beta < 2.0$: Thuật toán phạt ngập quá nhẹ, mức giảm rủi ro trung bình chỉ đạt 26% – 37%, nhiều lộ trình vẫn đi sát mép vùng ngập.
> - Bắt đầu từ **$\beta = 4.5$**: Mức giảm rủi ro **chạm đỉnh tối đa 40,8%** trên toàn mạng lưới (riêng tuyến Lotte Q7 $\to$ ĐH TĐT giảm tới **85,9% rủi ro**), và cự ly đi vòng trung bình giữ ở mức **48,5%** — nằm trọn dưới ngưỡng trần 50% chịu đựng của người dân.
> - Khi tăng tiếp $\beta$ từ 5.0 lên 10.0: Mức giảm rủi ro bão hòa ở mức 40,8% do đồ thị đã hết đường cao hơn để rẽ và hàm trọng số có ngưỡng bảo vệ `min(4.0, beta * risk)` chống tràn số. Vì $\beta = 4.5$ là giá trị nhỏ nhất chạm tới đỉnh an toàn mà giữ cự ly đi vòng tối ưu nhất, nhóm chọn **$\beta = 4.5$** là điểm cân bằng Pareto tối ưu ạ!"*

### Câu hỏi 2: "Tại sao áp dụng công thức $\alpha$ của TCP/IP vào báo ngập giao thông? Khác biệt giữa mạng Internet và giao thông là gì?"

> **Trả lời:**
> *"Dạ thưa Thầy, trong giao thức TCP/IP (RFC 6298), tham số $\alpha = 0.125$ được dùng để tính thời gian trễ khứ hồi ước lượng (Estimated RTT) nhằm lọc bỏ các xung đột mạng đột biến tức thời.
> Nhóm em phát hiện quy luật của tin báo ngập cộng đồng y hệt như các gói tin mạng: tin báo có thể chứa nhiễu do người dùng bấm thử hoặc sóng xe tải tạt qua. Điểm khác biệt là trong mạng Internet có hàng nghìn gói tin mỗi giây nên $\alpha = 0.125$ hội tụ rất nhanh; còn trên đường phố ngập nước chỉ có vài người báo, nếu giữ nguyên $\alpha = 0.125$ thì phải chờ 4–5 người báo hệ thống mới đổi đường (quá trễ). Ngược lại nếu đặt $\alpha \ge 0.50$ thì chỉ 1 tin báo ảo cũng làm khóa oan cả con đường.
> Vì vậy, nhóm tinh chỉnh về **$\alpha = 0.35$ kết hợp điều kiện đồng thuận 3 người trong 60 phút**: 1 tin báo ảo đơn lẻ chỉ làm nước nhích lên 17cm (chưa khóa đường xe số và chưa ghi đè Database), nhưng khi có 2 đến 3 người cùng báo thật thì nước vượt mốc 25cm – 30cm, hệ thống lập tức bẻ lái cứu xe chỉ trong 6,85ms ạ!"*

### Câu hỏi 3: "Độ phức tạp tính toán của toàn bộ Pipeline là bao nhiêu? Có chạy được thời gian thực không?"

> **Trả lời:***"Dạ thưa Thầy:
>
> - Bước tiền xử lý đồ thị (Edge Splitting) được chạy offline 1 lần duy nhất từ lúc nạp dữ liệu OSM, lưu sẵn vào SQLite nên không tốn thời gian lúc người dùng truy vấn.
> - Lúc người dùng gửi yêu cầu: Tra cứu thủy triều bằng tìm kiếm nhị phân mất $O(\log N)$; Thuật toán Dual-Dijkstra chạy trên đồ thị hành lang trọng điểm 662 nút, 692 cạnh dùng hàng đợi ưu tiên `heapq` có độ phức tạp là $O((V + E) \log V)$.
> - Toàn bộ thời gian chạy thực tế của thuật toán tìm đường chỉ mất trung bình **6,85 mili-giây** (99/100 truy vấn dưới 50ms), hoàn toàn đáp ứng thời gian thực ngay cả khi có hàng nghìn người cùng tra cứu ạ!"*

---

## ⚡ PHẦN 5: BẢNG TỔNG KẾT NÓI NHANH 1 PHÚT (KHI BỊ HỎI DỒN)

Nếu Thầy yêu cầu: *"Em tóm tắt lại thật nhanh mối liên hệ giữa Dữ liệu, Abstraction, Pattern và Algorithm trong đúng 1 phút"*, bạn trả lời đúng 4 câu này:

1. **Dữ liệu & Input/Output:** *"Input của tụi em là điểm đi, điểm đến, loại xe và mức mưa. Dữ liệu lấy từ 3 nguồn thực tế: Mạng đường OpenStreetMap (OSM), Cao độ địa hình DEM và Triều cường trạm Phú An. Output là hai tuyến đường song song $P_{\text{short}}$ và $P_{\text{safe}}$ cùng chỉ dẫn GPS từng chặng."*
2. **Abstraction:** *"Tụi em trừu tượng hóa mạng lưới đường thành Đồ thị có hướng $G(V, E)$, nén hàng chục loại xe thành Chiều cao cổ pô an toàn $C_v$ (15cm - 25cm - 45cm), và nén mưa - triều thành Trọng số rủi ro $R_e$."*
3. **Pattern Recognition:** *"Tụi em phát hiện 2 quy luật cốt lõi: (1) Bẫy đường ngắn nhất luôn là rốn ngập sâu nhất, và (2) Người dân chỉ chấp nhận đi vòng tối đa $+50\%$ cự ly."*
4. **Algorithm Design:** *"Từ các mẫu đó, tụi em thiết kế thuật toán **Dual-Dijkstra với hệ số phạt $\beta = 4.5$** để bẻ lái sang đường khô ráo, kết hợp kỹ thuật **Edge Splitting 50m** (bằng 2 cột điện) để không phạt oan cả con đường dài, và dùng **bộ lọc EWMA $\alpha$ học từ TCP/IP** để triệt tiêu tin báo ngập ảo ạ!"*

---

## ⚡ PHẦN 5: BẢNG TỔNG KẾT NÓI NHANH 1 PHÚT (KHI BỊ HỎI DỒN)

Nếu Thầy yêu cầu: *"Em tóm tắt lại thật nhanh mối liên hệ giữa Dữ liệu, Abstraction, Pattern và Algorithm trong đúng 1 phút"*, bạn trả lời đúng 4 câu này:

1. **Dữ liệu & Input/Output:** *"Input của tụi em là điểm đi, điểm đến, loại xe và mức mưa. Dữ liệu lấy từ 3 nguồn thực tế: Mạng đường OpenStreetMap (OSM), Cao độ địa hình DEM và Triều cường trạm Phú An. Output là hai tuyến đường song song $P_{\text{short}}$ và $P_{\text{safe}}$ cùng chỉ dẫn GPS từng chặng."*
2. **Abstraction:** *"Tụi em trừu tượng hóa mạng lưới đường thành Đồ thị có hướng $G(V, E)$, nén hàng chục loại xe thành Chiều cao cổ pô an toàn $C_v$ (15cm - 25cm - 45cm), và nén mưa - triều thành Trọng số rủi ro $R_e$."*
3. **Pattern Recognition:** *"Tụi em phát hiện 2 quy luật cốt lõi: (1) Bẫy đường ngắn nhất luôn là rốn ngập sâu nhất, và (2) Người dân chỉ chấp nhận đi vòng tối đa $+50\%$ cự ly."*
4. **Algorithm Design:** *"Từ các mẫu đó, tụi em thiết kế thuật toán **Dual-Dijkstra với hệ số phạt $\beta = 4.5$** để bẻ lái sang đường khô ráo, kết hợp kỹ thuật **Edge Splitting 50m** (bằng 2 cột điện) để không phạt oan cả con đường dài, và dùng **bộ lọc EWMA $\alpha$ học từ TCP/IP** để triệt tiêu tin báo ngập ảo ạ!"*
