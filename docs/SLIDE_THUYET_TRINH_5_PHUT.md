---
marp: true
theme: default
paginate: true
size: 16:9
style: |
  section {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background-color: #FFFFFF;
    color: #0F172A;
    padding: 36px 48px;
    font-size: 20px;
  }
  h1 {
    font-size: 30px;
    color: #0F172A;
    border-bottom: 2px solid #1E293B;
    padding-bottom: 8px;
    margin-bottom: 16px;
  }
  h2 {
    font-size: 18px;
    color: #0F766E;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 4px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 17px;
    margin-top: 10px;
  }
  th {
    background-color: #F1F5F9;
    color: #0F172A;
    padding: 8px 12px;
    border: 1px solid #CBD5E1;
    text-align: left;
  }
  td {
    padding: 8px 12px;
    border: 1px solid #CBD5E1;
  }
  blockquote {
    background: #F8FAFC;
    border-left: 4px solid #0F766E;
    padding: 10px 16px;
    margin: 12px 0;
    font-size: 18px;
  }
---

## CSC10014 — Tư Duy Tính Toán | Đồ Án FloodAware (Quận 7, Quận 8 & Nhà Bè)
# Slide 1: Bài Toán "Bẫy Đường Ngắn Nhất" — Input, Dữ Liệu & Output
**⏱️ Thời lượng: 0:00 – 0:50 (50 giây)**

| Thực tế lộ trình: Lotte Mart Q7 $\rightarrow$ ĐH Tôn Đức Thắng | Cự ly | Mực nước ngập | Kết quả |
| :--- | :---: | :---: | :--- |
| **1. Tuyến ngắn nhất ($P_{\text{short}}$)** *(Đi dọc kênh trũng)* | **850 m** *(3p)* | **120 cm** *(ngang lưng)* | ❌ **Chết máy 100%** (Vượt cổ pô xe ga 15cm) |
| **2. Tuyến tránh ngập ($P_{\text{safe}}$)** *(Qua Nguyễn Thị Thập)* | **3,63 km** *(+7p)* | **< 10 cm** *(an toàn)* | ✅ **Giảm 85,9% rủi ro** (Xe đi an toàn tuyệt đối) |

| 📥 INPUT (Đầu vào người dùng) | 🗄️ NGUỒN DỮ LIỆU THỰC TẾ (Data Sources) | 📤 OUTPUT (Đầu ra hệ thống) |
| :--- | :--- | :--- |
| • **Điểm đi & Điểm đến** (Tên / GPS)<br>• **Loại xe:** Tay ga (`15cm`), Xe số (`25cm`), Ô tô (`45cm`)<br>• **Mức mưa & Báo ngập cộng đồng** | 1. **Đồ thị OSM:** 8.620 tuyến đường<br>2. **Cao độ DEM:** Hố trũng $0.0 \to 1.5\text{m}$<br>3. **Trạm Phú An:** Thủy triều tra cứu $O(\log N)$ | 1. **2 Tuyến song song:** $P_{\text{short}}$ vs $P_{\text{safe}}$<br>2. **Đánh đổi Pareto:** $\Delta L$ (km) & $\Delta R$ (%)<br>3. **Chỉ dẫn từng chặng (Turn-by-Turn GPS)** |

---

## Trụ cột 1 & 2 của Tư Duy Tính Toán (Computational Thinking)
# Slide 2: Phân Rã (Decomposition) & Trừu Tượng Hóa (Abstraction)
**⏱️ Thời lượng: 0:50 – 1:45 (55 giây)**

> **1. Phân Rã (Decomposition — Pipeline 7 Bước):**
> `[1. REQUEST]` $\rightarrow$ `[2. UNDERSTAND (AI)]` $\rightarrow$ **`[3. ROUTE` $\rightarrow$ `4. DIJKSTRA` $\rightarrow$ `5. PARETO` $\rightarrow$ `6. VERIFY (100% Toán học tất định)]`** $\rightarrow$ `[7. RESPOND (AI)]`
> *(Cô lập AI ở 2 đầu mút để chống bịa tên đường hoặc chỉ đi ngược chiều).*

**2. Trừu Tượng Hóa (Abstraction — Chuyển Đô Thị Thực Thành Đồ Thị $G = (V, E, W)$):**

| Thực thể ngoài đời thực | Chi tiết thừa bị lược bỏ (Strip Out) | Biểu diễn Toán học cốt lõi giữ lại |
| :--- | :--- | :--- |
| **Ngã ba, ngã tư, vòng xoay** | Đèn giao thông, vạch kẻ, biển hiệu | **Tập đỉnh $V$**: Tọa độ $(lat, lon)$ — **662 nút** hành lang ngập |
| **Con đường phố Quận 7, Nhà Bè** | Cây xanh, mặt nhựa, nhà dân, quán ăn | **Tập cạnh có hướng $E$**: $(u, v, L_e, \text{oneway})$ — **45.761 đoạn cắt** |
| **Mưa lớn + Triều cường + Địa hình** | Gió, sóng nước, nhiệt độ không khí | **Độ sâu ngập $h_e$ (m)** & **Điểm rủi ro chuẩn hóa $R_e \in [0, 1]$** |
| **Hàng chục dòng xe (Vision, Wave...)** | Màu sơn, hãng xe, biển số, phân khối | **Ngưỡng cổ pô/gầm xe an toàn $C_v$**: **15cm** (Ga) \| **25cm** (Số) \| **45cm** (Ô tô) |

---

## Chuỗi Liên Kết Nhân Quả: Abstraction $\rightarrow$ Pattern Recognition $\rightarrow$ Algorithm Design
# Slide 3: Nhận Diện Quy Luật & Thiết Kế Thuật Toán Cắt Cạnh 50m
**⏱️ Thời lượng: 1:45 – 2:50 (65 giây)**

> **Kỹ thuật Edge Splitting (50m – 100m = Khoảng cách 2 cây cột điện):**
> • **Trước khi cắt (1 cạnh dài 1.500m):** Chỉ ngập 1 hố trũng **80m** ở giữa $\rightarrow$ Phạt oan cả 1,5km hoặc tính trung bình làm xe chết máy.
> • **Sau khi cắt nhỏ 50m – 100m (8.620 đường $\rightarrow$ 45.761 đoạn):** Định vị và cắt/phạt đúng đoạn ngập **80m**, giữ nguyên **1.420m** đường ráo.

| Quy luật & 5 Kỹ thuật Nhận diện mẫu (Pattern Recognition) | Lý do tại sao áp dụng? (Why?) | Thiết kế Thuật toán của nhóm (Algorithm Design) |
| :--- | :--- | :--- |
| **1. Feature Extraction & Bẫy đường ngắn nhất**<br>Cô lập 3 đặc trưng ngập (DEM, Triều, Mưa); đường ven kênh luôn trũng nhất. | Loại bỏ nhiễu đô thị; tránh để Dijkstra chuẩn ($W = L_e$) dẫn xe vào rốn ngập 120cm. | **Dual-Dijkstra Trọng số Phạt Phi Tuyến:**<br>$W_{\text{safe}}(e) = L_e \cdot [1 + \gamma_{\text{rain}} \cdot \min(4, \beta R_e) \cdot \text{VehicleFactor}]$ |
| **2. Clustering & Hố ngập cục bộ trong cạnh dài**<br>Phân cụm xe theo $C_v \in \{15, 25, 45\}\text{cm}$; đường 1,5km chỉ ngập ở 1 khúc 80m. | Không cần code riêng cho từng mẫu xe; không phạt oan cả con đường dài 1,5km. | **Edge Splitting (50m – 100m) & Template Matching:**<br>Chèn nút phụ mỗi 50m; đối sánh $h_e \ge C_v$ để khóa đúng 80m ngập. |
| **3. Sequence Analysis, Regex & Ngưỡng đi vòng**<br>Chuỗi thời gian triều/báo ngập; văn bản phi cấu trúc (*"30cm, 3 tấc, 1m2"*). | Phân biệt xu hướng nước dâng thật vs tin giả; dùng **1 dòng Regex** thay cho hàng trăm `if-else`. | **EWMA ($\alpha=0.35$) + Regex Parser + Deontic ($\le 50\%$):**<br>Lọc nhiễu chuỗi báo ngập, bóc tách Regex `<0.1ms` & kiểm chứng đi vòng. |

---

## Thiết Kế Tham Số Tối Ưu Hóa #1 (Optimization Parameter & Pareto Trade-off)
# Slide 4: Tham Số Phạt Ngập $\beta = 4.5$ — Thực Nghiệm Trên 100 Kịch Bản
**⏱️ Thời lượng: 2:50 – 3:45 (55 giây)**

$$W_{\text{safe}}(e) = L_e \cdot \Big[ 1 + \gamma_{\text{rain}} \cdot \min(4.0,\; \mathbf{\beta} \cdot R_e) \cdot \text{VehicleFactor}(h_e, C_v) \Big]$$

| Giá trị tham số $\beta$ | Giảm rủi ro TB *(100 kịch bản)* | Tỷ lệ đổi tuyến an toàn | Hệ quả thực tế trên tuyến Lotte Mart Q7 $\rightarrow$ ĐH Tôn Đức Thắng |
| :--- | :---: | :---: | :--- |
| **$\beta = 0.0$** *(Không phạt)* | 26,2% | 32,0% | Đi đường ngắn **850m** xuyên rốn ngập **120cm** $\rightarrow$ ❌ **Chết máy 100%** |
| **$\beta = 1.0 - 2.0$** *(Phạt nhẹ)* | 32,4% – 37,9% | 41,3% – 46,7% | Vẫn đi sát mép các đoạn đường trũng mấp mé cổ pô 15cm. |
| **$\mathbf{\beta^* = 4.5}$ (Tối ưu)** | **40,8% (Đỉnh)** *(Mẫu: 85,9%)* | **50,7% (Đỉnh)** | ✅ **Điểm hội tụ vàng (Sweet Spot):** Rẽ qua Nguyễn Thị Thập (**3,63km**), nước < 10cm, đi vòng TB toàn mạng **48,5% $\le$ 50%**. |
| **$\beta \ge 10.0$** *(Quá sợ nước)* | 39,1% – 40,8% *(Bão hòa)* | 48,0% – 50,7% | Né cả vũng nước nông 2–3cm, bắt đi vòng xa lãng phí mà không an toàn hơn. |

---

## Thiết Kế Tham Số Tối Ưu Hóa #2 (Liên Hệ Trực Tiếp Gợi Ý TCP/IP RFC 6298 Của Thầy)
# Slide 5: Tham Số Lọc Nhiễu Cộng Đồng $\alpha = 0.35$ (EWMA từ TCP/IP)
**⏱️ Thời lượng: 3:45 – 4:30 (45 giây)**

> **Liên hệ Giao thức mạng TCP/IP (RFC 6298):** $\text{EstimatedRTT}_t = (1 - \alpha)\cdot \text{EstimatedRTT}_{t-1} + \alpha \cdot \text{SampleRTT}_t$
> **Công thức cập nhật ngập FloodAware:** $h_{\text{mới}}(e) = (1 - \mathbf{0.35})\cdot h_{\text{nền}}(e) + \mathbf{0.35} \cdot h_{\text{báo cáo}}(e)$ *(Kết hợp chốt chặn đồng thuận $\ge 3$ người/60p)*

**Thực nghiệm: Đường có mức nước nền $5\text{cm}$, người đi đường nhắn tin báo ngập sâu $40\text{cm}$ (`alpha_sensitivity.csv`):**

| Hệ số $\alpha$ | Sau 1 người báo | Sau 2 người báo | Sau 3 người báo | Số tin cần để vượt xe ga (15cm) / xe số (25cm) | Đánh giá độ nhạy & chống nhiễu |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **$\alpha = 0.125$** *(Chuẩn TCP/IP)* | 9,4 cm | 13,2 cm *(< 15cm)* | 16,6 cm | Cần **3 người** (ga) / **7 người** (số) | ❌ **Quá trễ:** Giao thông ít tin báo hơn gói tin mạng. |
| **$\mathbf{\alpha^* = 0.35}$ (Tối ưu)** | **17,3 cm** *(Cảnh báo)* | **25,2 cm** *(Khóa xe máy)* | **30,4 cm** *(Lưu DB)* | **1 người** (cảnh báo) / **2–3 người** (khóa) | ✅ **Tối ưu:** Chống 1 tin giả, bẻ lái ngay ở tin thứ 2–3 (**6,85ms**). |
| **$\alpha \ge 0.50$** *(Quá nhạy)* | 22,5 cm – 40 cm | 31,3 cm – 40 cm | 35,6 cm – 40 cm | Chỉ **1 người** báo giả đã khóa đường | ❌ **Nhiễu:** 1 người bấm nhầm làm rối loạn bản đồ. |

---

## Kết Luận Đồ Án & Sẵn Sàng Phản Biện (Defense Q&A)
# Slide 6: Tổng Kết Mạch Tư Duy Tính Toán & Kết Quả Thực Nghiệm
**⏱️ Thời lượng: 4:30 – 5:00 (30 giây)**

| 45.761 đoạn cắt 50m | -85,9% rủi ro ngập | 6,85 mili-giây | 288 / 288 Pytest |
| :---: | :---: | :---: | :---: |
| Cắt nhỏ từ 8.620 tuyến đường OSM | Trên tuyến Lotte Q7 $\rightarrow$ ĐH TĐT *(TB 100 kịch bản: -40,8%)* | Tốc độ tìm 2 tuyến song song *(99/100 truy vấn < 50ms)* | Kiểm thử tự động đạt 100% *(Toán học tất định)* |

| Trụ cột / Thành phần | Giải pháp kỹ thuật cốt lõi của nhóm | Giá trị thực tiễn mang lại |
| :--- | :--- | :--- |
| **1. Decomposition** | Pipeline 7 bước độc lập; cô lập AI ở Bước 2 & Bước 7. | Loại bỏ 100% nguy cơ AI bịa tên đường hoặc chỉ đi ngược chiều. |
| **2. Abstraction** | Đồ thị có hướng $G(V, E, W)$; gom loại xe về chiều cao cổ pô $C_v \in \{15, 25, 45\}\text{cm}$. | Biến bài toán ngập đô thị phức tạp thành phép so sánh $h_e$ và $C_v$. |
| **3. Pattern & Algorithm** | **Edge Splitting 50m** (2 cột điện) + **Dual-Dijkstra** + **Deontic ($\le 50\%$)**. | Định vị chính xác hố ngập cục bộ; không phạt oan cả con đường dài. |
| **4. Tham số $\beta^* = 4.5, \alpha^* = 0.35$** | Quét 100 lộ trình tìm $\beta=4.5$; lọc nhiễu báo ngập EWMA từ TCP/IP ($\alpha=0.35$). | Cân bằng Pareto hoàn hảo: xe không chết máy, không bị tin giả đánh lừa. |

