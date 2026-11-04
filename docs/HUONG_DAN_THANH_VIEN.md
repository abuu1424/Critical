 

# 📘 CẨM NANG HƯỚNG DẪN DÀNH CHO CÁC THÀNH VIÊN

## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014 - TƯ DUY TÍNH TOÁN)

**Khoa Công nghệ Thông tin - Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT - HCMUS)**

---

Chào các thành viên trong nhóm: **Gia Huy, Văn Hải, Thành Lâm, Hoàng Nhật, Đình Quốc**!Tài liệu này là **kim chỉ nam hành động chung** nhằm đảm bảo:

1. Mọi thành viên nắm rõ khung sườn hệ thống, vị trí module mình phụ trách và cách các module kết nối với nhau.
2. Khi push code lên branch, thành viên **bắt buộc phải mô tả rõ ràng việc mình đã làm, thuật toán đã dùng và kết quả kiểm thử** để cả nhóm hiểu ngay mà không xảy ra xung đột mã nguồn (merge conflict).

---

## 🏛️ 1. TỔNG QUAN KIẾN TRÚC & KHUNG SƯỜN DỰ ÁN

Hệ thống hoạt động theo **Pipeline 7 bước tách bạch**, tuân thủ nguyên tắc **Tư duy Tính toán (Computational Thinking)**:

```text
[1. REQUEST]       -> Người dùng nhập câu hỏi trên Web Streamlit (VD: "Mưa to đi từ Lotte Q7 về Tôn Đức Thắng?")
       ↓
[2. UNDERSTAND]    -> AI Gemini 3.8 Flash bóc tách thành JSON (origin, destination, rain_level, vehicle_type)
       ↓
[3. ROUTE]         -> Bộ Router 5 nhánh (COMPUTE, CLARIFY, WARN, REFUSE, REPORT) & Geocoding tọa độ
       ↓
[4. COMPUTE]       -> LÕI THUẬT TOÁN TẤT ĐỊNH (KHÔNG DÙNG AI):
                      - Cắt cạnh đồ thị 50-100m (Shapely)
                      - Tra cứu CSDL SQLite 1-N & Lịch triều Phú An
                      - Tỉa cạnh vượt ngưỡng xe & Dijkstra tìm 2 tuyến: P_short (ngắn nhất) và P_safe (tránh ngập)
       ↓
[5. REASON]        -> Đánh giá độ chênh lệch: Khoảng cách tăng thêm vs Rủi ro ngập giảm bớt (-% rủi ro)
       ↓
[6. VERIFY]        -> Kiểm chứng an toàn: Nếu đường an toàn vòng > 30-50%, tự động nới lỏng hoặc phát cảnh báo WARN
       ↓
[7. RESPOND/ACT]   -> Vẽ bản đồ Folium 2D + Mặt cắt dọc Plotly + AI Gemini diễn đạt câu trả lời thân thiện
```

### 🔒 3 Quy Tắc Bất Di Bất Dịch (Hard Constraints từ `Agent.md`)

1. **Ranh giới AI tĩnh:** LLM **chỉ được phép** làm nhiệm vụ bóc tách ngôn ngữ ở Bước 2 (`src/ai/intent_extractor.py`) và giải thích kết quả ở Bước 7 (`src/ai/response_generator.py`). **Tuyệt đối không dùng LLM để tính toán tìm đường, tính độ ngập hay quyết định rẽ nhánh.**
2. **Bảo mật tuyệt đối:** Không bao giờ commit file `.env` hoặc để lộ API key trong code.
3. **Tính độc lập của kiểm thử:** Mọi hàm trong `src/deterministic/` phải là hàm tất định toán học (deterministic), nhận input vào là trả ra kết quả cố định, kiểm thử được 100% bằng `pytest`.

---

## 🚀 2. QUY TRÌNH PUSH CODE & MỞ PULL REQUEST (BẮT BUỘC)

Để tránh tình trạng "code đè lên nhau" và mọi người đều hiểu rõ bạn đã làm gì, **tất cả thành viên tuân thủ nghiêm ngặt 5 bước sau**:

### Bước 1: Luôn cập nhật code mới nhất từ `main` trước khi làm việc

```bash
git checkout main
git pull origin main
```

### Bước 2: Tạo nhánh riêng theo định dạng chuẩn

Tuyệt đối không code trực tiếp trên `main`. Hãy tạo nhánh mang tên bạn và tính năng:

- Định dạng: `feat/<ten-ban>-<tinh-nang>` hoặc `fix/<ten-ban>-<loi>`
- *Ví dụ:*
  - Hoàng Nhật: `git checkout -b feat/nhat-edge-splitting`
  - Văn Hải: `git checkout -b feat/hai-sqlite-database`
  - Thành Lâm: `git checkout -b feat/lam-streamlit-ui`
  - Đình Quốc: `git checkout -b feat/quoc-gemini-intent`

### Bước 3: Thiết lập Git Commit Message Template (Chỉ làm 1 lần)

Chạy lệnh sau tại thư mục gốc của dự án để kích hoạt mẫu commit chuẩn:

```bash
git config commit.template .gitmessage
```

Khi bạn gõ `git commit`, màn hình sẽ tự động hiển thị mẫu yêu cầu điền:

```text
feat(engine): cat nho canh doan duong 50-100m bang shapely

- Đã làm gì: Viết hàm split_edges_50_100m trong src/deterministic/edge_splitter.py
- Thuật toán: Dùng shapely.ops.substring để cắt cạnh dài > 100m thành các đoạn con 50-100m với nút giả âm
- Kết quả test: Chạy pytest tests/test_edge_splitter.py pass 4/4 test cases
```

### Bước 4: Đẩy nhánh lên GitHub

```bash
git push -u origin feat/<ten-ban>-<tinh-nang>
```

### Bước 5: Mở Pull Request (PR) và điền đầy đủ form mô tả

Truy cập kho GitHub của nhóm và nhấn **Compare & pull request**. Hệ thống sẽ tự động nạp mẫu [`.github/pull_request_template.md`](<file:///Users/phangiahuy290407gmail.com/Desktop/Đồ%20án%20TDTT/Critical/.github/pull_request_template.md>).Bạn cần điền 4 mục:

1. **Tóm tắt thay đổi:** Nêu 1-3 câu ngắn gọn.
2. **Chi tiết kỹ thuật (How & Why):** Liệt kê các file đã thêm/sửa, giải thích thuật toán/công thức đã dùng.
3. **Bằng chứng kiểm thử (BẮT BUỘC):** Dán output chạy lệnh `pytest tests/` hoặc chạy script demo.
4. **Lưu ý cho đồng đội:** Nhắc nhở nếu có cài thư viện mới hoặc thêm file dữ liệu vào `data/`.

Sau đó gán **Gia Huy (Team Leader)** vào mục **Reviewers** để duyệt và merge vào `main`.

### Bước 6: Cập nhật nhanh 1 dòng vào Nhật ký nhóm

Mở file [`docs/WORKLOG.md`](<file:///Users/phangiahuy290407gmail.com/Desktop/Đồ%20án%20TDTT/Critical/docs/WORKLOG.md>) và thêm 1 dòng tóm tắt công việc của bạn trong ngày.

---

## 🧑‍💻 3. HƯỚNG DẪN CHI TIẾT THEO TỪNG VAI TRÒ THÀNH VIÊN

### 1. PHAN GIA HUY (Team Leader & Backend/Pipeline)

- **Thư mục/File phụ trách:**
  - `src/deterministic/router.py`: Bộ điều phối phân luồng 5 nhánh (`COMPUTE`, `CLARIFY`, `WARN`, `REFUSE`, `REPORT`).
  - `demo_full_pipeline.py`: Kịch bản tích hợp chạy thử toàn diện pipeline 7 bước.
  - Quản trị hợp đồng dữ liệu giữa các module và phân xử merge conflicts.
- **Nhiệm vụ chính:**
  - Kết nối dữ liệu từ `src/ai/intent_extractor.py` sang `src/deterministic/pathfinder.py` và trả về `src/ai/response_generator.py`.
  - Đảm bảo thời gian chạy tổng thể (Latency) từ lúc nhận câu hỏi đến khi ra kết quả $< 2$ giây (riêng thuật toán tìm đường $< 50ms$).
  - Xem xét và duyệt toàn bộ Pull Request của các thành viên trước khi merge vào `main`.

---

### 2. NGUYỄN HOÀNG NHẬT (Core Engine & Thuật toán)

- **Thư mục/File phụ trách:**
  - `src/deterministic/edge_splitter.py`: Thuật toán cắt cạnh đồ thị bằng Shapely.
  - `src/deterministic/pathfinder.py`: Lõi tìm đường Dijkstra 2 tuyến ($P_{short}, P_{safe}$).
- **Nhiệm vụ kỹ thuật cần thực hiện:**
  - **Kỹ thuật Cắt cạnh:** Cạnh OSM dài $>100m$ phải được cắt thành các đoạn con $50m - 100m$. Các nút giả được gán ID âm (`-1, -2,...`) và lưu bộ định danh duy nhất `(u, v, key, seg_idx)`.
  - **Tỉa cạnh (Edge Pruning):** Lọc bỏ các cạnh có độ sâu ngập dự báo $Depth > Clearance_{xe}$ trước khi đưa vào Dijkstra.
  - **Hàm phạt chi phí ngập:**
    $$
    W_e = \sum L_i \times (1 + \min(4, \beta \cdot R_i))
    $$
  - **Kiểm thử độc lập:** Viết hàm test trong `tests/test_pathfinder.py` kiểm tra: Đồ thị 2 đường, đường ngắn hơn nhưng bị ngập, kiểm tra thuật toán có chọn đúng đường vòng an toàn hơn hay không.

---

### 3. NGUYỄN VĂN HẢI (Data Engineer & CSDL SQLite 1-N)

- **Thư mục/File phụ trách:**
  - `src/database/db_manager.py`: Khởi tạo và truy vấn CSDL SQLite.
  - `src/database/tide_lookup.py`: Đọc và tra cứu mực nước lịch triều trạm Phú An.
  - `data/raw/` và `data/processed/`: Dữ liệu thô và CSDL đã xử lý.
- **Nhiệm vụ kỹ thuật cần thực hiện:**
  - **Thu thập dữ liệu:** Dùng `osmnx` tải mạng lưới đường bộ Quận 7 & Nhà Bè, lọc các loại đường chính (`primary, secondary, tertiary, residential`).
  - **Chuẩn hóa CSDL 1-N:**
    - Bảng `road_master(road_id, osmid, name, highway_type, maxspeed)`: Lưu tên đường, loại đường.
    - Bảng `routing_edges(edge_id, parent_road_id, u, v, length, z_min, z_max, geom)`: Lưu từng đoạn cắt $50-100m$.
    - Bảng `tide_schedule(thoi_diem, muc_nuoc_hon_dau)`: Lịch triều trạm Phú An theo từng giờ.
  - **Quy đổi mốc cao độ:** Cộng hằng số bù tĩnh $C$ để đưa mực nước trạm Phú An về cùng hệ quy chiếu Geoid EGM2008 của mô hình DEM:
    $$
    Z_{triều} = H_{triều} + C
    $$

---

### 4. PHẠM THÀNH LÂM (Frontend & Trực quan hóa Đa Chiều)

- **Thư mục/File phụ trách:**
  - `app.py`: Giao diện Web chính bằng Streamlit.
  - `report/`: Soạn thảo chính nội dung Báo cáo Mục 1, 2, 3.
- **Nhiệm vụ kỹ thuật cần thực hiện:**
  - **Layout Web 2 cột:**
    - Cột trái (Sidebar / Control Panel): Nhập câu hỏi tự nhiên tiếng Việt, thanh trượt chỉnh lượng mưa (Không mưa / Mưa nhỏ / Mưa vừa / Mưa to), chọn loại phương tiện (Xe tay ga 15cm / Xe số 25cm / Ô tô 45cm), chọn thời điểm khởi hành.
    - Cột phải: Bản đồ tương tác Folium hiển thị song song 2 tuyến đường (Tuyến ngắn: viền đỏ đứt nét; Tuyến tránh ngập: viền xanh lá đậm).
  - **Biểu đồ mặt cắt dọc 2D (Plotly):** Vẽ đồ thị trục ngang là khoảng cách (m), trục đứng là cao độ (m), thể hiện đường địa hình, mực nước ngập ngang qua và vạch giới hạn an toàn của xe.
  - **Vòng lặp phản hồi (Crowdsourcing):** 3 nút bấm sau chuyến đi: `[Đường khô ráo 👍]`, `[Ngập nhẹ đi được ⚠️]`, `[Ngập sâu chết máy ❌]` để lưu phản hồi vào SQLite.

---

### 5. PHAN ĐÌNH QUỐC (AI, Schema & QA/Testing)

- **Thư mục/File phụ trách:**
  - `src/schemas/pipeline_schemas.py`: Các schema Pydantic v2 xác thực dữ liệu đầu vào/ra giữa các bước.
  - `src/ai/intent_extractor.py`: Gọi Gemini 3.8 Flash trích xuất thực thể từ câu hỏi.
  - `src/ai/response_generator.py`: Gọi Gemini 3.8 Flash diễn đạt câu trả lời thân thiện.
  - `src/ai/fallback_rules.py`: Bộ quy tắc regex bóc tách tĩnh khi mất mạng hoặc hết quota API.
  - `tests/`: Bộ kiểm thử tự động toàn diện bằng `pytest`.
- **Nhiệm vụ kỹ thuật cần thực hiện:**
  - **Pydantic Validation:** Đảm bảo mọi luồng dữ liệu truyền giữa các bạn trong nhóm đều tuân thủ đúng định dạng JSON/Schema, tránh lỗi `KeyError` hoặc sai kiểu dữ liệu.
  - **Cơ chế Fallback AI:** Luôn bọc lời gọi Gemini trong khối `try...except`, có cấu hình `request_timeout=5.0s`. Nếu gặp lỗi, tự động chuyển sang `fallback_rules.py` để hệ thống không bao giờ bị crash.
  - **Kiểm thử tự động (QA):** Viết các ca kiểm thử trong `tests/` bao quát 6 ca biên (Boundary/Edge cases), đảm bảo chạy lệnh `pytest tests/ -v` đạt 100% pass trước mỗi buổi demo với Giảng viên.

---

## 🛠️ 4. HƯỚNG DẪN CÀI ĐẶT MÔI TRƯỜNG & CHẠY THỬ

```bash
# 1. Clone repository về máy cá nhân
git clone <url_repo_nhom>
cd Critical

# 2. Tạo và kích hoạt môi trường ảo Python 3.10+
python3 -m venv venv
source venv/bin/activate       # Trên macOS/Linux
# venv\Scripts\activate        # Trên Windows

# 3. Cài đặt các thư viện cần thiết
pip install -r requirements.txt

# 4. Kích hoạt template commit chuẩn của nhóm
git config commit.template .gitmessage

# 5. Cấu hình file .env
cp .env.example .env
# Mở file .env và điền GEMINI_API_KEY của bạn

# 6. Chạy thử nghiệm Pipeline hoàn chỉnh
python demo_full_pipeline.py

# 7. Khởi chạy Giao diện Web tương tác
streamlit run app.py

# 8. Chạy bộ kiểm thử tự động
pytest tests/ -v
```

---

## 📞 HỖ TRỢ VÀ LIÊN LẠC NỘI BỘ

- Mọi thắc mắc về phân luồng dữ liệu hoặc lỗi tích hợp: Liên hệ ngay Trưởng nhóm **Phan Gia Huy**.
- Họp nhanh tích hợp (Sprint Meeting): **Thứ Bảy hàng tuần lúc 20:00** qua Google Meet/Discord để tổng kết và chuẩn bị cho sprint tiếp theo.
