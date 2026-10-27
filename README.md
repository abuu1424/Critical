# Flood-Aware Route Assistant (Critical)

Dự án môn học **Tư duy tính toán (CSC10014)** – Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM (FIT-HCMUS).  
Trợ lý định tuyến hỗ trợ ra quyết định tìm đường tránh các vùng trũng ngập lụt tại khu vực Nam Sài Gòn (Quận 7, Quận 8, Huyện Nhà Bè cũ).

---

## Thành Viên & Phân Công Nhiệm Vụ

| Họ và Tên | MSSV | Vai trò chính | Phần phụ trách trong Đồ án |
| :--- | :--- | :--- | :--- |
| **Phan Gia Huy** | 25127065 | Team Leader, Backend | Điều phối, khung pipeline, thuyết trình |
| **Nguyễn Hoàng Nhật** | 25127445 | Backend, Thuật toán | Mục 4 (DEM 3D), Mục 5 (Thuật toán A* & Dijkstra), `edge_splitter.py` |
| **Nguyễn Văn Hải** | 25127322 | Quản lý dữ liệu, Thư ký | Thu thập lịch triều Phú An, xác định hằng số C, phản biện |
| **Phan Đình Quốc** | 25127485 | Frontend, Kế hoạch | Mục 6 (Giải pháp), Mục 7 (Kế hoạch), JSON Schema |
| **Phạm Thành Lâm** | 25127086 | Frontend, Báo cáo | Mục 1 – 3 (Problem, Decomposition, Pattern Recognition), Bản đồ |

---

## Nhật Ký Nhiệm Vụ Thành Viên (Day-by-Day Logs)

- **Week 1 - Day 2:** [Nhiệm vụ của Nguyễn Hoàng Nhật (Backend - Edge Splitting)](TASKS_DAY2.md)

---

## Kiểm Thử (Unit Tests)

Chạy bộ kiểm thử tất định:
```bash
python -m unittest discover tests
```
