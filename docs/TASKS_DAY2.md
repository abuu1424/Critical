# Nhiệm Vụ Kỹ Thuật – Day 2 (Week 1)
**Dự án:** Trợ lý Lộ trình Tránh ngập (Flood-Aware Route Assistant) – CSC10014  
**Thành viên thực hiện:** Nguyễn Hoàng Nhật  
**MSSV:** 25127445  
**Vai trò:** Backend Engineer | Phụ trách Mục 4 (Trừu tượng hóa đồ thị & DEM 3D) & Mục 5 (Thiết kế thuật toán A*)

---

## 1. Mục tiêu & Bối cảnh (Day 2)
Trong buổi bảo vệ đề cương đề tài, Giảng viên đã đưa ra góp ý quan trọng đối với mô hình dữ liệu đồ thị giao thông:
> *"Trên 1 con đường có khúc ngập khúc không. Nếu coi cả con đường là một cạnh duy nhất thì việc gán một điểm ngập hay độ trũng cho cả tuyến đường sẽ làm sai lệch thực tế và khiến thuật toán né tránh cả tuyến đường dài không cần thiết."*

Nhiệm vụ trọng tâm của **Day 2** là giải quyết triệt để vấn đề này ở tầng Backend tất định (Deterministic Layer) trước khi tích hợp vào thuật toán tìm đường.

---

## 2. Chi tiết công việc đã hoàn thành trong Day 2

### A. Nghiên cứu & Thiết kế giải pháp phân đoạn (Edge Splitting)
- **Quy chuẩn chia cạnh:**
  - Đối với các cạnh có chiều dài $L_e \le 100\text{ m}$: Giữ nguyên để tránh bùng nổ số lượng đỉnh (oversampling).
  - Đối với các cạnh có chiều dài $L_e > 100\text{ m}$: Phân tách thành $n$ đoạn con sao cho mỗi phân đoạn đạt độ dài mục tiêu từ $50\text{ m} - 100\text{ m}$ (mặc định lấy bước $75\text{ m}$).
- **Quy tắc định danh phân đoạn (Sub-edge ID):**
  - Giữ lại ID cạnh cha (`parent_edge_id` / `parent_osmid`).
  - Đánh số thứ tự các phân đoạn con dạng hậu tố: `{parent_id}_seg0`, `{parent_id}_seg1`,...
  - Điều này cho phép bảng định tuyến tra cứu nhanh và dễ dàng ánh xạ ngược lại tên đường thực tế khi trả lời người dùng.

### B. Cài đặt Module `src/deterministic/edge_splitter.py`
Xây dựng module Python 3.10+ độc lập, 100% Deterministic:
- `haversine_distance(coord1, coord2)`: Tính khoảng cách cung lớn giữa 2 tọa độ GPS.
- `interpolate_segment_points(start, end, fraction)`: Nội suy tuyến tính tọa độ GPS cho các nút mới được sinh ra.
- `SubEdgeInfo`: Dataclass lưu trữ đầy đủ thuộc tính phân đoạn (tọa độ đầu/cuối, chiều dài, độ trũng, rủi ro, thuộc tính kế thừa từ cạnh gốc).
- `EdgeSplitter.split_single_edge()`: Phân tách một cạnh đơn lẻ.
- `EdgeSplitter.subdivide_graph()`: Biến đổi đồ thị `networkx` / `osmnx`, tạo các nút nội suy trung gian và kết nối các cạnh con, bảo toàn cấu trúc dữ liệu và thuộc tính giao thông ban đầu.

### C. Xây dựng bộ Unit Test độc lập (`tests/test_edge_splitter.py`)
Tuân thủ quy chuẩn `Agent.md` (mọi hàm tính toán trong `src/deterministic/` phải có kiểm thử đi kèm):
- `test_haversine_distance`: Kiểm tra độ chính xác công thức khoảng cách Haversine.
- `test_interpolate_segment_points`: Kiểm tra nội suy tọa độ giữa các điểm.
- `test_split_single_edge_short`: Cạnh ngắn $\le 100\text{ m}$ không bị chia.
- `test_split_single_edge_long`: Cạnh dài $> 100\text{ m}$ được chia thành các đoạn $50 - 100\text{ m}$ và bảo toàn tổng chiều dài.
- `test_subdivide_graph`: Kiểm tra tính toàn vẹn liên thông đồ thị, đồ thị sau khi chia vẫn đảm bảo tìm được đường đi giữa các điểm xuất phát và đích.
- **Kết quả kiểm thử:** 5/5 tests passed (100%).

---

## 3. Ý nghĩa đối với Báo cáo và Toàn bộ Pipeline
- **Khớp với Mục 4 (Abstraction & GIS DEM 3D):** Cung cấp các đoạn thẳng có kích thước tương thích với độ phân giải lưới raster DEM Copernicus $30\text{ m}$, tránh hiện tượng gộp sai cao độ trên đoạn đường dài.
- **Khớp với Mục 5 (Algorithmic Design):** Đồ thị sau khi chia nhỏ cạnh là cơ sở để gán điểm rủi ro $R_e$, tính mực nước $w_e$, và áp dụng thuật toán tìm đường Weighted A* / Dijkstra mà không bỏ sót hay phạt nhầm cả con đường.
