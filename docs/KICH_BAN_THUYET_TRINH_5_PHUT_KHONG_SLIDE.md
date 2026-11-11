# 🎤 KỊCH BẢN THUYẾT TRÌNH 5 PHÚT (KHÔNG CẦN SLIDE - DỄ HIỂU, ĐỦ SỐ LIỆU & VÍ DỤ THỰC TẾ)

**Đồ án:** FloodAware — Trợ lý Tìm Đường Tránh Ngập Thông Minh tại Quận 7, Quận 8 & Nhà Bè
**Mục tiêu bài nói:** Thuyết trình 5 phút lấy điểm cộng (+1.0 Bonus Point) — Đầy đủ **4 Trụ cột Tư duy Tính toán** + **Thiết kế Tham số Tối ưu hóa ($\beta, \alpha$)** + **Số liệu & Ví dụ thực tế**.
**Phong cách:** Nói chay tự nhiên (không phụ thuộc slide), lời văn đời thường, mạch lạc, mọi con số đều có ví dụ thực tế đi kèm để người nghe hình dung ngay trong đầu.

---

## 📋 TÓM TẮT NHANH CÁC CON SỐ "ĐẮT GIÁ" ĐỂ NHỚ TRƯỚC KHI LÊN NÓI

Bạn chỉ cần nhớ **5 cặp con số thực tế** này là làm chủ hoàn toàn bài nói:

1. **15cm – 25cm – 45cm (Chiều cao ống pô / gầm xe):** 15cm là chưa tới 1 gang tay — bằng đúng cổ pô xe tay ga (Vision, Lead), nước qua 15cm là xe tắt máy. Xe số (Wave) chịu được 25cm, ô tô chịu được 45cm.
2. **50m – 100m (Đoạn đường cắt nhỏ):** Dài bằng khoảng cách giữa **2 cây cột điện**. Đường Sài Gòn có khúc cao khúc trũng, trong CSDL SQLite tổng thể nhóm đã cắt nhỏ **8.620 con đường thành 45.761 đoạn ngắn** (và trên đồ thị hành lang ngập trọng điểm 16 điểm chuẩn gồm **662 nút, 692 đoạn cắt 50–100m**) thì mới biết chính xác vũng ngập nằm ở đâu.
3. **850m vs 3,63km (Ví dụ thực tế từ Lotte Mart Q7 về ĐH Tôn Đức Thắng):**
   - Đi đường ngắn nhất chỉ **850m** (3 phút) nhưng lọt vào rốn ngập **120cm** (ngập tới thắt lưng, điểm rủi ro $0.85$) $\rightarrow$ Chết máy 100%.
   - Đi đường an toàn dài **3,63km** (tốn thêm khoảng **7 phút** chạy xe) nhưng né sạch vùng ngập, giảm **85,9% rủi ro trên tuyến này** (và tính trung bình trên toàn bộ **100 kịch bản kiểm thử tự động** thì giảm **40,8% rủi ro** với quãng đường đi vòng trung bình **48,5%**, nằm dưới trần 50%).
4. **Tham số $\beta = 4.5$ (Hệ số "sợ ngập" khi tìm đường):**
   - $\beta = 0$: Chỉ cắt các đoạn ngập lút ống pô, còn lại nhắm mắt đi đường ngắn nhất (trung bình chỉ giảm 26,2% rủi ro).
   - $\beta \ge 10$: Quá sợ nước, bắt đi vòng quá xa mà độ an toàn không tăng thêm (bão hòa ở mức 40,8%).
   - $\beta = 4.5$: Điểm cân bằng đẹp nhất sau khi chạy thử **100 lộ trình** (`evaluation/parameter_study.py`), đạt đỉnh giảm rủi ro **40,8%** trong khi độ đi vòng trung bình giữ ở mức chấp nhận được (**48,5% $\le$ 50%**).
5. **Tham số $\alpha = 0.35$ (Hệ số tin cậy khi người dân báo ngập — giống mạng Internet TCP/IP):**
   - Giữ **65%** dữ liệu thủy văn nền + cộng **35%** từ tin báo mới của người đi đường, kết hợp **chốt chặn đồng thuận $\ge 3$ người** cùng báo trong 60 phút mới cập nhật đồ thị RAM để chống báo ảo. Thời gian tính lại đường trung bình chỉ mất **6,85 mili-giây** (99/100 truy vấn dưới 50ms, nhanh hơn 1 cái chớp mắt).

---

## 🎙️ BÀI NÓI HOÀN CHỈNH TỪNG PHÚT (ĐỌC TRỰC TIẾP - ĐÚNG 5 PHÚT)

### ⏱️ PHẦN 1: MỞ ĐẦU — CÂU CHUYỆN THỰC TẾ (0:00 – 0:40 | 40 giây)

> "Chào Thầy và các bạn. Hôm nay mình đại diện nhóm trình bày về đồ án **FloodAware — Trợ lý tìm đường tránh ngập thông minh** tại khu vực Nam Sài Gòn là Quận 7, Quận 8 và Nhà Bè.
>
> Xuất phát điểm của nhóm mình rất gần gũi: Bình thường khi đi học hay đi làm, chúng ta đều mở Google Maps để tìm **đường ngắn nhất**. Nhưng ở Quận 7 hay Nhà Bè vào những ngày mưa lớn cộng với triều cường, **con đường ngắn nhất trên bản đồ thường lại chính là con đường trũng nhất và ngập sâu nhất**.
>
> Vì vậy, bài toán của nhóm mình đặt ra là: *Làm sao để máy tính không chỉ tìm ra đường đi ngắn, mà phải tìm ra con đường phù hợp với đúng chiếc xe mình đang chạy, để không bị chết máy giữa đường?* Để giải quyết việc này, nhóm mình đã áp dụng **4 trụ cột của Tư duy tính toán** kết hợp với việc **thiết kế các tham số tối ưu hóa**."

---

### ⏱️ PHẦN 2: 4 TRỤ CỘT TƯ DUY TÍNH TOÁN QUA VÍ DỤ ĐỜI THƯỜNG (0:40 – 2:45 | 2 phút 05 giây)

> "Đầu tiên, về **4 trụ cột Tư duy tính toán**, nhóm mình không giữ nó ở lý thuyết mà đưa thẳng vào cách xây dựng hệ thống:
>
> **Thứ nhất là Phân rã bài toán (Decomposition) — chia việc lớn thành các bước nhỏ độc lập:**
> Thay vì để Trí tuệ nhân tạo (AI) tự làm hết từ đầu đến cuối — vì AI rất dễ 'bịa' ra những con đường không có thật hoặc chỉ đi ngược chiều — nhóm mình tách hệ thống thành 7 bước rõ ràng. Trong đó, AI chỉ được làm 2 việc: một là đọc câu hỏi tiếng Việt của người dùng ở bước đầu (ví dụ: *'Mưa to quá, đi xe Vision từ Lotte Quận 7 về trường Tôn Đức Thắng đường nào không ngập?'*), và hai là diễn đạt lại câu trả lời ở bước cuối. Toàn bộ phần tính toán đường đi ở giữa là thuật toán toán học chính xác 100%, AI hoàn toàn không được can thiệp.
> **Thứ hai là Trừu tượng hóa (Abstraction) — tức là giữ lại cái cốt lõi và bỏ đi các chi tiết thừa:**
> Khi nhìn vào một con đường ngoài đời, máy tính không cần biết vỉa hè lát gạch gì, hai bên đường có quán ăn hay cây xanh nào. Nhóm mình giống như cách Thầy ví dụ về mạng Internet: biến toàn bộ các ngã ba, ngã tư thành **các nút (đỉnh)**, và các đoạn đường nối giữa chúng thành **các cạnh**.
> Đặc biệt, với hàng chục loại xe ngoài đời, nhóm mình chỉ rút gọn về đúng một con số quan trọng nhất: đó là **chiều cao an toàn của ống pô và gầm xe**. Cụ thể:
>
> - Xe tay ga như Vision hay Lead có cổ pô rất thấp, chỉ **15cm** — tức là chưa tới một gang tay, nước ngập quá 15cm là xe tắt máy ngay.
> - Xe số như Wave thì cao hơn, chịu được **25cm**.
> - Còn ô tô thì chịu được **45cm**.
>   Nhờ vậy, bài toán phức tạp ngoài đời được gom về việc so sánh mực nước trên đường với con số 15, 25 hay 45cm này.
>
> **Thứ ba là Nhận diện quy luật (Pattern Recognition):**
> Qua khảo sát thực tế ở Quận 7 và Quận 8, nhóm phát hiện ra **3 quy luật lặp đi lặp lại**:
>
> 1. *Quy luật 1:* Đường ngắn nhất thường chạy dọc theo kênh rạch (như đường Trần Xuân Soạn hay Huỳnh Tấn Phát) nên luôn là nơi ngập đầu tiên.
> 2. *Quy luật 2:* Khi mực nước sông tại trạm Phú An dâng quá **1,4 mét** (mức báo động), nước sông sẽ bịt kín các miệng cống thoát nước. Lúc này chỉ cần thêm một cơn mưa to là nước mưa không rút đi đâu được, gây ngập rất nhanh.
> 3. *Quy luật 3 là tâm lý người đi đường:* Người dân sẵn sàng đi vòng xa hơn khoảng **30% đến tối đa 50%** quãng đường để xe không bị ngập; nhưng nếu bắt họ đi vòng xa gấp đôi, gấp ba thì họ sẽ bỏ cuộc không đi theo nữa.
>
> **Thứ tư là Thiết kế thuật toán (Algorithm Design):**
> Từ các quy luật trên, nhóm phát hiện ra một vấn đề: Một con đường dài 2 cây số ở Sài Gòn không bao giờ ngập đều từ đầu tới cuối, mà chỉ ngập ở vài khúc trũng. Nếu coi cả con đường 2km là một cạnh duy nhất thì thuật toán sẽ tính sai. Vì vậy, nhóm đã thiết kế thuật toán **cắt nhỏ toàn bộ 8.620 con đường trong CSDL thành 45.761 đoạn nhỏ** (và trên hành lang ngập trọng điểm gồm **662 nút, 692 đoạn cắt**), mỗi đoạn chỉ dài từ **50 đến 100m** — tức là chỉ bằng khoảng cách giữa **2 cây cột điện**. Đoạn nào ngập quá gầm xe thì cắt bỏ đúng đoạn đó, sau đó chạy thuật toán **Dijkstra tìm ra 2 lộ trình song song**: một đường ngắn nhất và một đường an toàn nhất để người dùng tự so sánh."

---

### ⏱️ PHẦN 3: THAM SỐ TỐI ƯU HÓA $\beta$, $\alpha$ VÀ KẾ HOẠCH TÌM ĐIỂM TỐI ƯU (2:45 – 4:30 | 1 phút 45 giây)

> "Phần trọng tâm tiếp theo mà Thầy yêu cầu là: **Thiết kế tham số mà khi thay đổi nó thì kết quả đường đi tối ưu sẽ thay đổi, và cách tìm ra giá trị tốt nhất.** Ở đây nhóm mình thiết kế **2 tham số chính là $\beta$ (Beta) và $\alpha$ (Alpha)**:
>
> **Tham số đầu tiên là $\beta$ — đại diện cho 'Mức độ phạt rủi ro ngập' trong thuật toán tìm đường:**
> Bình thường thuật toán chỉ tính độ dài mét của con đường. Giờ nhóm mình nhân thêm hệ số phạt $\beta$ vào những đoạn đường có nguy cơ ngập. Khi thay đổi $\beta$, kết quả lộ trình từ **Lotte Mart Quận 7 về Đại học Tôn Đức Thắng** thay đổi rõ rệt như sau:
>
> - **Khi đặt $\beta = 0$ (tức là không phạt trọng số rủi ro ngập):** Với kịch bản chưa bị cắt cứng, thuật toán chọn ngay con đường thẳng ngắn nhất chỉ có **850 mét** (đi mất 3 phút). Nhưng con đường này đi xuyên qua rốn ngập sâu **120cm** (ngập ngang thắt lưng), đi vào là xe chết máy chắc chắn 100%.
> - **Ngược lại, khi đẩy $\beta$ lên quá cao, ví dụ $\beta \ge 10$ (quá sợ ngập):** Hễ thấy mặt đường có vũng nước nông 2–3cm là thuật toán cũng né, dẫn đến việc kéo dài đường đi vòng một cách lãng phí mà độ an toàn không tăng thêm nữa.
> - **Vậy làm sao nhóm tìm ra con số $\beta$ tốt nhất?** Nhóm mình đã viết chương trình kiểm thử tự động (`evaluation/parameter_study.py`) chạy trên **100 kịch bản điểm đi – điểm đến** khắp Quận 7, Quận 8 và Nhà Bè, quét giá trị $\beta$ tăng dần từ 0 đến 10 (mỗi bước 0,5), với điều kiện bắt buộc là: *Nước không được chạm ống pô xe và quãng đường đi vòng trung bình không được vượt quá 50% sức chịu đựng của người đi đường*. Kết quả thực nghiệm chỉ ra **điểm cân bằng tốt nhất bắt đầu từ $\beta = 4.5$**: mức giảm rủi ro trung bình toàn mạng lưới đạt đỉnh **40,8%** và độ đi vòng trung bình là **48,5%** (nằm dưới trần 50%). Riêng trên tuyến mẫu từ Lotte Quận 7 về trường Tôn Đức Thắng, tại $\beta = 4.5$, lộ trình rẽ qua trục đường cao Nguyễn Thị Thập – Nguyễn Văn Linh dài **3,63km**, giúp **giảm tới 85,9% rủi ro ngập**, mực nước suốt đường đi dưới 10cm, xe tay ga đi qua an toàn tuyệt đối.
>
>
> **Tham số thứ hai là $\alpha$ (Alpha) — Hệ số cập nhật tin báo ngập từ người dân đi đường, lấy cảm hứng trực tiếp từ bài toán mạng Internet TCP/IP mà Thầy đã giảng:**
> Trên thực tế, ngập lụt thay đổi theo từng phút nên hệ thống của nhóm cho phép người dân bấm nút hoặc nhắn tin báo ngập trực tiếp. Nhưng vấn đề là: Nếu có 1 người nhắn vào app *'Đường Huỳnh Tấn Phát ngập 40cm'*, mà mình tin ngay 100% ($\alpha = 1$), lỡ người đó báo nhầm hoặc chỉ là sóng nước do xe tải chạy qua thì bản đồ sẽ bị nhảy loạn xạ.
> Do đó, giống hệt cách giao thức TCP/IP dùng hệ số $\alpha$ để làm mượt thời gian trễ mạng (Estimated RTT), nhóm mình đặt **$\alpha = 0.35$** kết hợp chốt chặn phải có **từ 3 người trở lên** cùng báo trong 60 phút mới cập nhật vào đồ thị: Hệ thống sẽ giữ lại **65%** mức nước nền từ trạm thủy văn và cộng thêm **35%** mức nước do người dân mới báo về. Nhờ con số $\alpha = 0.35$ này, bản đồ vừa kịp thời bẻ lái né điểm ngập mới chỉ trong trung bình **6,85 mili-giây**, vừa không bao giờ bị đánh lừa bởi 1 tin báo ảo đơn lẻ."

---

### ⏱️ PHẦN 4: KẾT LUẬN GỌN GÀNG (4:30 – 5:00 | 30 giây)

> "Tóm lại, nhờ việc kết hợp **4 trụ cột Tư duy tính toán** — từ việc cắt nhỏ đường thành từng đoạn 50m bằng khoảng cách 2 cột điện, tách bạch AI với thuật toán Dijkstra — cho đến việc tìm ra bộ tham số tối ưu **$\beta = 4.5$** và **$\alpha = 0.35$** trên 100 lộ trình thực tế, hệ thống **FloodAware** của nhóm đã giải quyết được bài toán đánh đổi giữa **quãng đường đi vòng** và **sự an toàn của chiếc xe**.
>
> Phần trình bày của nhóm mình đến đây là hết. Cảm ơn Thầy và các bạn đã lắng nghe, nhóm rất mong nhận được câu hỏi và góp ý từ Thầy ạ!"

---

## 💡 MẸO NHỎ KHI ĐỨNG LÊN TRÌNH BÀY (KHÔNG CÓ SLIDE)

1. **Tận dụng bảng trắng (chỉ mất 10 giây trước khi nói):**
   Trước khi bắt đầu nói (hoặc vừa nói vừa viết), bạn chỉ cần viết đúng **3 dòng siêu ngắn** này lên bảng để cả lớp và Thầy nhìn vào là theo dõi được ngay:
   - `Xe ga: 15cm | Đoạn đường cắt nhỏ: 50m - 100m`
   - `Lotte Q7 -> ĐH TĐT: 850m (ngập 120cm) vs 3,5km (an toàn, giảm 85% rủi ro)`
   - `Tham số tối ưu: Beta = 4.5 (Phạt ngập) & Alpha = 0.35 (Lọc nhiễu TCP/IP)`
2. **Tốc độ nói:** Bài nói trên có độ dài khoảng **720 chữ** — đọc với tốc độ nói chuyện bình thường, rõ ràng, có nhấn nhá vào các con số sẽ vừa khít **4 phút 45 giây đến 5 phút 00 giây**.

---

## 🛡️ PHẦN VẤN ĐÁP CỐT LÕI: QUÁ TRÌNH TÌM RA 2 CON SỐ $\beta = 4.5$ VÀ $\alpha = 0.35$ (KHI THẦY HỎI XOÁY)

Nếu Thầy hỏi: ***"Tại sao nhóm em lại chọn đúng con số $\beta = 4.5$ và $\alpha = 0.35$ mà không phải là số khác? Quá trình tìm ra 2 con số này như thế nào?"***, bạn hãy trả lời theo đúng kịch bản tự nhiên, rõ ràng dưới đây:

---

### 1. Quá trình tìm ra $\beta = 4.5$ (Hệ số phạt ngập khi tìm đường)

#### 📌 Bản chất để bạn hiểu:

Nhóm không đoán mò con số $4.5$, mà viết code (`evaluation/parameter_study.py` & `evaluation/benchmark_runner.py`) cho máy chạy thử nghiệm tự động trên **100 kịch bản điểm đi – đến** ở Quận 7, Quận 8, Nhà Bè (gồm 75 kịch bản có mưa từ vừa đến rất to và 25 kịch bản trời ráo đối chứng trên đồ thị 662 nút, 692 cạnh). Nhóm tăng dần $\beta$ từ `0` lên `10` (mỗi bước tăng `0.5`) và quan sát 2 đại lượng thực tế trong file kết quả `evaluation/results/beta_sweep.csv`: **Mức giảm rủi ro ngập trung bình (%)** và **Quãng đường phải đi vòng thêm (%)**.

#### 🗣️ Văn nói trả lời Thầy:

> *"Dạ thưa Thầy, để tìm ra con số $\beta = 4.5$, nhóm em không chọn cảm tính mà đã viết một kịch bản kiểm thử tự động (`evaluation/parameter_study.py`) chạy trên **100 kịch bản lộ trình** tại Quận 7, Quận 8 và Nhà Bè, rồi cho máy quét thử nghiệm giá trị $\beta$ tăng dần từ 0 đến 10, mỗi bước cách nhau 0,5 đơn vị:*
>
> - **Giai đoạn 1 — Khi thử $\beta$ từ $0$ đến $2.0$:** *Khi $\beta = 0$, hệ thống chỉ cắt cứng những đoạn ngập lút ống pô chứ không phạt các đoạn মấp mé ngập, nên mức giảm rủi ro trung bình trên tập có mưa chỉ đạt **26,22%** (tại $\beta = 1.0$ là **32,37%** và tại $\beta = 2.0$ là **37,88%**). Nhiều lộ trình vẫn đi sát các tuyến đường trũng mấp mé cổ pô xe.*
> - **Giai đoạn 2 — Khi tăng $\beta$ lên đúng mốc $4.5$:** *Đây là 'điểm hội tụ vàng' (Sweet Spot) của đồ thị. Bắt đầu từ $\beta = 4.5$, mức giảm rủi ro trung bình trên toàn bộ các kịch bản có mưa **đạt đỉnh tối đa 40,79%** (và riêng các tuyến đi qua rốn ngập nặng như Lotte Q7 $\to$ ĐH TĐT thì giảm tới **85,9% rủi ro**), với 50,7% số lộ trình chủ động bẻ lái sang đường cốt nền cao. Đồng thời, độ đi vòng trung bình trên toàn bộ 100 kịch bản là **48,47%** — nằm gọn dưới ngưỡng trần 50% mà người đi đường chấp nhận được.*
> - **Giai đoạn 3 — Khi thử tăng tiếp $\beta$ từ $5.0$ lên $10.0$:** *Do trong hàm trọng số có ngưỡng trần bảo vệ `min(4.0, beta * risk)` để chống tràn số và trên đồ thị thực tế đã hết đường cao hơn để rẽ, nên từ mốc $\beta = 4.5$ trở đi mức giảm rủi ro giữ nguyên ở **40,79%**, không tăng thêm được nữa.*
>
> *Vì $\beta = 4.5$ là mốc nhỏ nhất chạm tới đỉnh an toàn tối đa mà vẫn giữ độ đi vòng trung bình dưới 50% (48,47%), nên nhóm chốt **$\beta = 4.5$** là điểm cân bằng tối ưu nhất ạ!"*

---

### 2. Quá trình tìm ra $\alpha = 0.35$ (Hệ số làm mượt báo ngập cộng đồng EWMA)

#### 📌 Bản chất để bạn hiểu (Ví dụ tính nhẩm cực dễ):

Giả sử một con đường theo dữ liệu nền ban đầu chỉ có vũng nước nông **$5\text{cm}$** (an toàn cho cả xe tay ga $15\text{cm}$ và xe số $25\text{cm}$). Đột nhiên mưa lớn làm đường đó ngập thật lên tới **$40\text{cm}$**, và người đi đường bắt đầu nhắn tin báo ngập.
Công thức cập nhật là:

$$
h_{\text{mới}} = (1 - \alpha) \times h_{\text{cũ}} + \alpha \times h_{\text{báo cáo}}
$$

Nhóm thử 3 mức $\alpha$ để xem sau mấy người báo thì mức nước vượt ngưỡng gầm xe:

- **Thử $\alpha = 0.125$ (giống hệt mạng Internet TCP/IP):** Mạng máy tính có hàng nghìn gói tin mỗi giây nên $\alpha = 0.125$ rất tốt. Nhưng ngoài đường ngập không có hàng nghìn người nhắn tin cùng lúc. Với $\alpha = 0.125$, người thứ nhất báo $40\text{cm}$ $\to$ mức nước chỉ nhích từ $5\text{cm}$ lên $9,3\text{cm}$; người thứ hai báo $\to$ mới lên $13,2\text{cm}$ (vẫn dưới $15\text{cm}$, xe tay ga vẫn bị dẫn vào chỗ ngập!). Phải đợi 4–5 người báo mới đổi đường thì **quá chậm**.
- **Thử $\alpha \ge 0.50$ (quá nhạy):** Chỉ cần **1 người duy nhất** bấm nhầm hoặc phá hoại báo ngập $40\text{cm}$, mức nước vọt ngay từ $5\text{cm}$ lên $0.5 \times 5 + 0.5 \times 40 = \mathbf{22,5\text{cm}}$ (vượt quá $15\text{cm}$ của xe ga và gần chạm $25\text{cm}$ của xe số). Tức là chỉ 1 người báo ảo cũng làm khóa cả con đường $\to$ **không chống được nhiễu**.
- **Chốt tại $\alpha = 0.35$:**
  - **Người thứ 1 báo $40\text{cm}$:** Mức nước mới là $0.65 \times 5 + 0.35 \times 40 = \mathbf{17,25\text{cm}}$ (bắt đầu phát cảnh báo sớm cho xe tay ga gầm thấp $15\text{cm}$, nhưng chưa khóa đường với xe số $25\text{cm}$ và chưa sửa Database).
  - **Người thứ 2 báo $40\text{cm}$:** Mức nước cập nhật lên $0.65 \times 17,25 + 0.35 \times 40 = \mathbf{25,2\text{cm}}$ (vượt ngưỡng xe số $25\text{cm}$, khóa nhánh ngập cho cả xe máy).
  - **Người thứ 3 báo $40\text{cm}$:** Mức nước lên **$30,4\text{cm}$**, đồng thời đủ điều kiện **đồng thuận 3 người trong 60 phút** để lưu chính thức vào Database!

#### 🗣️ Văn nói trả lời Thầy:

> *"Dạ thưa Thầy, quá trình tìm ra con số $\alpha = 0.35$ xuất phát từ sự khác biệt thực tế giữa mạng máy tính và giao thông ngoài đời ạ:*
>
> - **Đầu tiên, nhóm thử lấy nguyên con số $\alpha = 0.125$ của giao thức TCP/IP:** *Trong mạng Internet, mỗi giây có hàng trăm gói tin gửi về nên $\alpha = 0.125$ hội tụ rất nhanh. Nhưng trên đường phố ngập nước, chỉ có vài người dân nhắn tin báo ngập. Khi thử $\alpha = 0.125$ trên một đoạn đường đang có mức nước nền 5cm mà người dân báo ngập sâu 40cm: sau người thứ nhất báo, máy tính mới nâng mức nước lên 9,3cm; sau người thứ hai báo cũng mới lên 13,2cm — tức là vẫn thấp hơn cổ pô xe tay ga 15cm nên thuật toán vẫn chưa chịu đổi đường! Đợi tới người thứ 4, thứ 5 mới đổi đường thì quá trễ.*
> - **Tiếp theo, nhóm thử đẩy $\alpha$ lên cao từ $0.50$ trở lên:** *Lúc này chỉ cần **1 người duy nhất** bấm nhầm hoặc cố tình báo giả ngập 40cm là mức nước trên máy tính vọt ngay từ 5cm lên **22,5cm**, lập tức khóa oan con đường đó. Như vậy là mất khả năng chống nhiễu.*
> - **Khi nhóm tinh chỉnh về đúng $\alpha = 0.35$:** *Con số này khớp hoàn hảo với ngưỡng gầm xe 15cm – 25cm và quy tắc đồng thuận 3 người của nhóm:*
>   1. *Khi có **người thứ nhất** báo ngập 40cm: mức nước mới tính ra là **17,25cm** — vừa đủ để nhắc nhở xe tay ga gầm thấp 15cm cẩn thận, nhưng chưa khóa đường của xe số 25cm và chưa ghi đè vào Database (nên nếu là 1 người báo giả thì hệ thống không bị lừa).*
>   2. *Khi có **người thứ 2 và người thứ 3** tiếp tục báo ngập 40cm: mức nước vượt mốc **25,2cm rồi 30,4cm**, lúc này hệ thống vừa khóa hẳn đoạn ngập cho toàn bộ xe máy, vừa đủ mốc **3 người đồng thuận** để cập nhật vào CSDL.*
>
> *Nhờ vậy, $\alpha = 0.35$ là con số duy nhất giúp hệ thống không bị lừa bởi 1 tin báo giả đơn lẻ, nhưng chỉ cần 2 đến 3 người dân báo thật là lập tức bẻ lái cứu xe ngay ạ!"
> *
>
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
>
> $$
> \text{Hiện thực đô thị ngập nước TP.HCM} \xrightarrow[\text{Lược bỏ chi tiết thừa}]{\textbf{1. ABSTRACTION}} \text{Mô hình Đồ thị toán học } G(V,E,W) \xrightarrow[\text{Phát hiện quy luật}]{\textbf{2. PATTERN RECOGNITION}} \text{Nhận diện 4 Mẫu cốt lõi} \xrightarrow[\text{Hiện thực hóa giải thuật}]{\textbf{3. ALGORITHM DESIGN}} \text{Thuật toán cụ thể}
> $$
>
> ---
>
> ### Chuỗi liên kết 1: Bẫy đường ngắn nhất $\implies$ Thuật toán Dual-Dijkstra trọng số phi tuyến
>
> ```
> [ ABSTRACTION ]
> Lược bỏ vỉa hè, biển quảng cáo, màu sơn đường.
> Chỉ giữ lại: Đỉnh V (ngã 3, ngã 4) và Cạnh E (đoạn đường nối 2 nút).
>       │
>       ▼
> [ PATTERN RECOGNITION: Bẫy đường ngắn nhất (The Shortest Path Trap) ]
> Quy luật thực tế: Tại Quận 7 và Nhà Bè, con đường có cự ly hình học ngắn nhất thường chạy dọc theo các kênh rạch trũng thấp (Trần Xuân Soạn, Huỳnh Tấn Phát).
> Nếu áp dụng Dijkstra thuần túy với chi phí W = Chiều dài (L), thuật toán LUÔN LUÔN dìm người dùng vào rốn ngập sâu 120cm chết máy!
>       │
>       ▼
> [ ALGORITHM DESIGN: Dual-Dijkstra với Trọng số Phạt Phi Tuyến ]
> Không chạy Dijkstra 1 lần. Thiết kế thuật toán chạy song song 2 lượt:
> • Lượt 1: W_short(e) = L_e => Tìm ra tuyến ngắn nhất để người dùng tham chiếu.
> • Lượt 2: W_safe(e) = L_e * [1 + gamma * min(4.0, beta * R_e) * VehicleFactor] => Nhân chiều dài ảo của đoạn ngập lên gấp 5 lần (với beta = 4.5), ép Dijkstra tự động bẻ lái sang đại lộ cao ráo.
> ```
> ---
>
> ### 🔗 Chuỗi liên kết 2: Hố ngập ẩn trong đường dài $\implies$ Kỹ thuật Edge Splitting (Chia nhỏ cạnh 50m)
>
> ```
> [ ABSTRACTION ]
> Một con phố dài ngoài đời được máy tính đại diện bằng 1 cạnh đơn e = (u, v).
>       │
>       ▼
> [ PATTERN RECOGNITION: Điểm ngập cục bộ trong cạnh dài (Local Sink Pattern) ]
> Quy luật thực tế: Một con đường dài 1.500m phần lớn đều cao ráo, nhưng chỉ có đúng 1 đoạn trũng 80m ở giữa bị ngập sâu lút bánh.
> Nếu giữ nguyên 1 cạnh dài 1.500m:
> • Hoặc thuật toán phạt oan cả 1.5km đường ráo (bắt người dân đi đường vòng vô lý).
> • Hoặc thuật toán tính trung bình làm loãng rủi ro, dẫn người dùng đâm thẳng vào hố ngập chết máy.
>       │
>       ▼
> [ ALGORITHM DESIGN: Thuật toán EdgeSpliter (Băm nhỏ cạnh mỗi 50m) ]
> Thiết kế thuật toán tiền xử lý đồ thị: Quét toàn bộ cạnh E, đoạn nào dài hơn 50m thì tự động chèn thêm đỉnh phụ (interpolated nodes) chia thành các đoạn 50m.
> Nhờ đó, thuật toán định vị chính xác vị trí rốn ngập 80m để phạt, còn 1.420m còn lại vẫn giữ nguyên chi phí thấp, giúp lộ trình tối ưu và mượt mà.
> ```
> ---
>
> ### 🔗 Chuỗi liên kết 3: Ngưỡng tâm lý đi vòng $\implies$ Bộ lọc kiểm chứng Deontic Logic ($\le 50\%$)
>
> ```
> [ ABSTRACTION ]
> Hàng chục loại xe máy (Vision, Lead, Wave, Exciter...) được rút gọn thành 1 tham số duy nhất: Khoảng sáng gầm xe an toàn C_v (15cm cho xe ga, 25cm cho xe số).
>       │
>       ▼
> [ PATTERN RECOGNITION: Ngưỡng chịu đựng đi vòng (Pareto Detour Tolerance) ]
> Quy luật tâm lý: Người đi xe máy chấp nhận đi xa hơn +15% đến +30% để không bị chết máy.
> Nhưng nếu phải đi xa hơn +50% (cự ly gấp 1.5 lần), tâm lý người dân sẽ từ chối đi theo app và chấp nhận liều mình lội nước.
>       │
>       ▼
> [ ALGORITHM DESIGN: Bộ lọc kiểm chứng Deontic Verification (Bước 6) ]
> Trong Bước 6 (VERIFY), thuật toán kiểm tra ràng buộc cứng:
> Nếu DetourPercent > 50%:
> Hệ thống không cố ép người dùng đi đường vòng quá xa mà tự động kích hoạt cờ cảnh báo WARN, thông báo rõ mức độ đánh đổi để người dùng tự quyết định.
> ```
> ---
>
> ### 🔗 Chuỗi liên kết 4: Nhiễu tin báo ngập cộng đồng $\implies$ Thuật toán EWMA ($\alpha = 0.125$ từ TCP/IP)
>
> ```
> [ ABSTRACTION ]
> Các tin nhắn báo ngập đa dạng của người dùng được chuẩn hóa thành số thực: Độ sâu nước h_mới (cm).
>       │
>       ▼
> [ PATTERN RECOGNITION: Tín hiệu cộng đồng chứa nhiều nhiễu (Noisy Crowdsourced Signals) ]
> Quy luật thực tế: Tin báo từ người dùng rất nhanh nhưng dễ bị nhiễu do tin ảo, bấm nghịch, hoặc sóng nước xe tải tạt qua làm cảm biến dềnh lên trong vài giây.
> Nếu lấy ngay số liệu đó, thuật toán Dijkstra sẽ đổi đường giật cục liên tục từng phút.
>       │
>       ▼
> [ ALGORITHM DESIGN: Thuật toán lọc thông thấp EWMA kế thừa từ TCP/IP ]
> Áp dụng công thức làm mượt từ Estimated RTT của TCP (RFC 6298):
> h_ước_lượng(t) = 0.875 * h_cũ + 0.125 * h_mới (alpha = 0.125).
> 1 tin báo ảo chỉ làm nước nhích nhẹ 12.5% (không làm đổi tuyến đường).
> Nhưng khi 3 người cùng báo ngập liên tiếp, mực nước sẽ vượt ngưỡng an toàn gầm xe và bẻ lái tuyến đường một cách mượt mà, ổn định.
> ```
> ---
>
> # PHẦN 4: BẢNG TỔNG KẾT NÓI NHANH 1 PHÚT (KHI THẦY HỎI DỒN)
>
> Nếu Thầy yêu cầu: *"Em tóm tắt lại thật nhanh mối liên hệ giữa Dữ liệu, Abstraction, Pattern và Algorithm trong 1 phút"*, bạn chỉ cần trả lời 4 ý này:
>
> 1. **Dữ liệu & Input/Output:** *"Input của tụi em là điểm đi, điểm đến, loại xe và mức mưa. Dữ liệu lấy từ 3 nguồn thực tế: Đồ thị đường OSM, Độ cao địa hình DEM và Triều cường trạm Phú An. Output là 2 tuyến đường song song $P_{\text{short}}$ và $P_{\text{safe}}$ cùng chỉ dẫn GPS từng chặng."*
> 2. **Abstraction:** *"Tụi em trừu tượng hóa mạng lưới đường thành Đồ thị có hướng $G(V, E)$, nén mưa - triều - địa hình thành Trọng số rủi ro $R_e$, và nén loại xe thành Ngưỡng gầm xe $C_v$."*
> 3. **Pattern Recognition:** *"Tụi em phát hiện ra 2 quy luật lớn: (1) Bẫy đường ngắn nhất luôn là rốn ngập sâu nhất, và (2) Người dân chỉ chấp nhận đi vòng tối đa $+50\%$ cự ly."*
> 4. **Algorithm Design:** *"Từ các mẫu đó, tụi em thiết kế thuật toán **Dual-Dijkstra với hệ số phạt $\beta = 4.5$** để nhân chiều dài ảo đoạn ngập lên gấp 5 lần giúp bẻ lái sang đường khô ráo, kết hợp kỹ thuật **Edge Splitting 50m** để không phạt oan cả con đường dài, và dùng **bộ lọc EWMA ($\alpha = 0.125$) của TCP/IP** để triệt tiêu tin báo ngập ảo ạ!"*
