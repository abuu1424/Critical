# 🌊 Flood-Aware Route Assistant (Hệ Thống Hỗ Trợ Tìm Đường Tránh Ngập)

> **Môn học:** CSC10014 - Tư Duy Tính Toán (Computational Thinking)  
> **Khoa Công nghệ Thông tin - Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT - HCMUS)**  
> **Giảng viên hướng dẫn:** Thầy Nguyễn Tuấn Nam – Thầy Hồ Tuấn Thanh – Thầy Mai Anh Tuấn

---

## 👥 THÀNH VIÊN NHÓM VÀ PHÂN CÔNG VAI TRÒ

| STT | Họ và Tên | Vai trò chính | Nhiệm vụ đảm nhiệm |
| :---: | :--- | :--- | :--- |
| 1 | **Phan Gia Huy** | **Team Leader & Backend** | Điều phối chung; quản trị Pipeline 7 bước; bộ điều phối Router 5 nhánh; tích hợp hệ thống. |
| 2 | **Nguyễn Văn Hải** | **Data Engineer & Thư ký** | Thu thập và xử lý OpenStreetMap (OSMnx); thiết kế CSDL SQLite 1-N; xử lý lịch triều trạm Phú An. |
| 3 | **Phạm Thành Lâm** | **Frontend & Trực quan hóa** | Giao diện tương tác Streamlit Web; bản đồ 2D Folium; biểu đồ mặt cắt Plotly; Báo cáo Mục 1–3. |
| 4 | **Nguyễn Hoàng Nhật** | **Core Engine & Thuật toán** | Cắt nhỏ cạnh (Edge Splitting); tỉa cạnh theo loại xe; Dijkstra tìm đồng thời 2 tuyến ($P_{short}, P_{safe}$). |
| 5 | **Phan Đình Quốc** | **AI, Schema & QA/Testing** | Pydantic v2 schemas; Gemini NLP & Fallback tĩnh; bộ kiểm thử tự động `pytest`; chuẩn bị phản biện. |

---

## 💡 Ý TƯỞNG CỐT LÕI: "LÁT CẮT BÁNH KEM 3D"

Các ứng dụng bản đồ phổ biến (như Google Maps) hiện nay tìm đường chủ yếu dựa trên mặt phẳng 2D (khoảng cách ngắn nhất hoặc thời gian nhanh nhất) và gần như "mù" trước độ trũng địa hình (trục Z). Một cơn mưa lớn hay đợt triều cường có thể biến con đường ngắn nhất thành "bẫy ngập", khiến người đi xe máy bị chết máy giữa đường.

**Flood-Aware Route Assistant** tiếp cận con đường như một **"lát cắt bánh kem 3D"**, kết hợp:
1. **Độ trũng địa hình vi mô** từ mô hình số độ cao (DEM vệ tinh).
2. **Quy luật thủy triều** trạm Phú An theo thời gian thực (chu kỳ bán nhật triều không đều).
3. **Đặc tính phương tiện** (xe tay ga $15cm$, xe số $25cm$, ô tô $45cm$) để tính toán lộ trình an toàn nhất.

---

## 🏛️ ÁP DỤNG 4 TRỤ CỘT TƯ DUY TÍNH TOÁN (COMPUTATIONAL THINKING)

1. **Phân rã bài toán (Decomposition):**
   - **Pipeline 7 bước tách bạch:** `REQUEST` → `UNDERSTAND` → `ROUTE` → `RETRIEVE/COMPUTE` → `REASON` → `VERIFY` → `RESPOND/ACT`.
   - **Kỹ thuật chia nhỏ cạnh (Edge Splitting):** Các cạnh OSM dài $>100m$ được cắt nhỏ thành các đoạn con $50m - 100m$ bằng nút giả (pseudo-nodes) qua thư viện Shapely, giúp cô lập chính xác vị trí "rốn ngập" mà không phạt oan cả con đường dài.

2. **Trừu tượng hóa (Abstraction):**
   - **Lược đồ CSDL 1-N (Database Normalization):** Tách thành `road_master` (lưu tên đường, loại đường) và `routing_edges` (chỉ lưu ID đoạn con, cao độ, độ dài). Đồ thị trong RAM siêu nhẹ giúp thuật toán Dijkstra phản hồi dưới **50ms**.
   - **Ranh giới AI bất di bất dịch:** Tuyệt đối không dùng LLM để tính điểm ngập hay chọn đường. Mọi logic định tuyến trong `src/deterministic/` là các hàm tất định toán học, kiểm thử độc lập được bằng `pytest`. LLM chỉ làm NLP ở 2 đầu (bóc tách JSON đầu vào và diễn đạt câu trả lời đầu ra).

3. **Nhận diện mẫu (Pattern Recognition):**
   - Nhận diện chu kỳ triều cường theo Mặt Trăng (đỉnh triều quanh ngày rằm, mùng 1 âm lịch; cao điểm tháng 9-10 âm lịch).
   - Tra cứu bảng lịch triều tĩnh `tide_schedule` theo giờ khởi hành với độ phức tạp $O(\log N)$.

4. **Thiết kế thuật toán (Algorithm Design):**
   - **Tỉa cạnh (Edge Pruning):** Loại bỏ trước các đoạn ngập vượt ngưỡng phương tiện.
   - **Dijkstra 2 tuyến:** Tìm đồng thời Tuyến ngắn nhất ($P_{short}$) và Tuyến an toàn tránh ngập ($P_{safe}$) với hàm trọng số phạt ngập:
     $$W_e = \sum L_i \times (1 + \min(4, \beta \cdot R_i))$$
   - **Cơ chế nới lỏng an toàn (Relaxation):** Tự động nới lỏng nếu đường an toàn bị vòng quá $30-50\%$, chuyển sang cảnh báo `WARN`.

---

## 🚀 6 CẢI TIẾN KỸ THUẬT QUAN TRỌNG (THEO PHẢN BIỆN CỦA GIẢNG VIÊN)

1. **Chia nhỏ cạnh (Edge Splitting):** Dùng Shapely cắt cạnh dài thành các đoạn $50-100m$ với nút giả mang ID âm (`-1, -2,...`).
2. **Tối ưu hóa $P_{short}$ không cần pre-computed:** Bỏ việc lưu ma trận khoảng cách cồng kềnh; tính trực tiếp $P_{short}$ bằng Dijkstra trong thời gian thực ($<50ms$), đảm bảo luôn chính xác 100%.
3. **Quy đổi hệ quy chiếu cao độ (Static Offset):** Quy đổi mực nước trạm Phú An (hệ Hòn Dấu) về cùng mốc Geoid EGM2008 của DEM bằng hằng số bù tĩnh $C$:
   $$Z_{triều} = H_{triều} + C$$
4. **Mô hình hóa triều cường tĩnh:** Tích hợp bảng dự báo triều trạm Phú An vào SQLite `tide_schedule(thoi_diem, muc_nuoc_hon_dau)`.
5. **Trực quan hóa đa chiều (Elevation Profile):** Bản đồ 2D Folium (nhìn từ trên) kết hợp biểu đồ mặt cắt dọc Plotly (nhìn ngang) so sánh $P_{short}$ và $P_{safe}$ cùng mực nước và ngưỡng xe.
6. **Vòng lặp phản hồi cộng đồng (Crowdsourcing Loop):** Bổ sung nhánh thứ 5 `REPORT` và 3 nút bấm sau chuyến đi; cơ chế gom dữ liệu định kỳ để cập nhật điểm ngập lịch sử $H_e$.

---

## 🛠️ CÔNG NGHỆ SỬ DỤNG

- **Ngôn ngữ:** Python 3.10+
- **Xử lý đồ thị & GIS:** NetworkX, OSMnx, Shapely, Rasterio, GeoPandas
- **Cơ sở dữ liệu:** SQLite (Lược đồ 1-N: `road_master`, `routing_edges`, `tide_schedule`, `user_feedback`)
- **Trực quan hóa & Giao diện:** Streamlit, Folium, Plotly
- **Xử lý ngôn ngữ tự nhiên:** Google Generative AI (Gemini 3.8 Flash SDK) kèm Rule-based Fallback
- **Kiểm thử & Đảm bảo chất lượng:** Pydantic v2, Pytest

---

## 📁 CẤU TRÚC THƯ MỤC DỰ ÁN

```bash
Critical/
├── .github/
│   └── pull_request_template.md # Mẫu form bắt buộc khi tạo Pull Request (mô tả code, test)
├── .gitmessage                  # Template chuẩn cho git commit message
├── Agent.md                     # Quy chuẩn kiến trúc & ranh giới AI bắt buộc
├── README.md                    # Tài liệu giới thiệu tổng quan dự án
├── KE_HOACH_THUC_HIEN_6_TUAN.md # Kế hoạch hành động chi tiết 6 tuần cho 5 người
├── requirements.txt             # Danh mục thư viện phụ thuộc
├── app.py                       # Giao diện Web Streamlit tương tác (UI chính)
├── demo_full_pipeline.py        # Kịch bản chạy thử toàn diện pipeline 7 bước
├── docs/                        # Tài liệu hướng dẫn & quy trình làm việc nhóm
│   ├── HUONG_DAN_THANH_VIEN.md  # Cẩm nang chi tiết cho 5 thành viên (Git, vai trò, test)
│   └── WORKLOG.md               # Nhật ký tiến độ công việc hàng ngày/tuần
├── data/
│   ├── raw/                     # Dữ liệu thô (DEM GeoTIFF, GeoJSON điểm ngập)
│   └── processed/               # Đồ thị GraphML, CSDL SQLite, bản đồ HTML
├── src/
│   ├── ai/                      # Module NLP: Bóc tách intent & Diễn đạt (Gemini 3.8 Flash)
│   ├── database/                # Quản lý CSDL SQLite 1-N (road_master, routing_edges, tide)
│   ├── deterministic/           # Lõi thuật toán tất định: Router, Pathfinder, Spatial, Splitter
│   └── schemas/                 # Pydantic v2 Contract Schemas
├── tests/                       # Toàn bộ Unit test tự động bằng pytest
└── report/                      # Báo cáo Word, slide và tài liệu phản biện
```

> 📖 **Cẩm nang làm việc nhóm:** Mọi thành viên đọc kỹ hướng dẫn phân công, quy tắc Git và kiểm thử tại [`docs/HUONG_DAN_THANH_VIEN.md`](docs/HUONG_DAN_THANH_VIEN.md).

---

## ⚡ HƯỚNG DẪN CÀI ĐẶT & CHẠY THỬ

### 1. Cài đặt môi trường
```bash
# Tạo môi trường ảo Python
python3 -m venv venv
source venv/bin/activate  # Trên macOS/Linux
# hoặc: venv\Scripts\activate trên Windows

# Cài đặt các thư viện cần thiết
pip install -r requirements.txt
```

### 2. Thiết lập biến môi trường
Tạo file `.env` ở thư mục gốc:
```env
GEMINI_API_KEY="dien_api_key_cua_ban_vao_day"
```

### 3. Chạy ứng dụng Web Demo
```bash
streamlit run app.py
```

### 4. Chạy kiểm thử tự động
```bash
pytest tests/ -v
```

---

## 📅 KẾ HOẠCH TIẾN ĐỘ TỔNG QUAN (6 TUẦN)

*Xem chi tiết từng ngày của từng người tại file:* [`KE_HOACH_THUC_HIEN_6_TUAN.md`](file:///Users/phangiahuy290407gmail.com/Desktop/Đồ%20án%20TDTT/Critical/KE_HOACH_THUC_HIEN_6_TUAN.md)

- **Tuần 1 & 2:** Xây dựng CSDL SQLite 1-N, đồ thị OSM cắt cạnh, hoàn thành **BẢN DEMO WEB ĐẦY ĐỦ** sau 2 tuần.
- **Tuần 3 & 4:** Tích hợp mô hình triều cường Phú An, phản hồi cộng đồng, đo benchmark tốc độ $<50ms$, viết nháp Báo cáo Mục 1–5.
- **Tuần 5 & 6:** Đóng gói sản phẩm, hoàn thiện Slide thuyết trình 11 trang, diễn tập bảo vệ và bảo vệ chính thức trước Hội đồng.