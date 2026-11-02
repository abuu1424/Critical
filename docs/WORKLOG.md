# 📝 NHẬT KÝ CÔNG VIỆC NHÓM (TEAM WORKLOG)
## ĐỒ ÁN: FLOOD-AWARE ROUTE ASSISTANT (CSC10014)

> **Quy định:** Mỗi khi hoàn thành một nhiệm vụ hoặc trước khi mở Pull Request gộp code, thành viên ghi tóm tắt 3–5 dòng vào bảng bên dưới để cả nhóm cùng theo dõi.

---

## 👥 DANH SÁCH THÀNH VIÊN VÀ MÃ ĐỊNH DANH
- `[HUY]` : **Phan Gia Huy** (Team Leader & Pipeline/Router)
- `[HAI]` : **Nguyễn Văn Hải** (Data Engineer & CSDL SQLite 1-N)
- `[LAM]` : **Phạm Thành Lâm** (Frontend Web Streamlit & Trực quan hóa Plotly/Folium)
- `[NHAT]`: **Nguyễn Hoàng Nhật** (Core Engine & Thuật toán Cắt cạnh / Dijkstra)
- `[QUOC]`: **Phan Đình Quốc** (AI Gemini NLP, Schemas & QA/Pytest)

---

## 📅 NHẬT KÝ TIẾN ĐỘ CHI TIẾT

| Ngày | Thành viên | Nhiệm vụ hoàn thành | File tác động | Đã kiểm thử? (Ghi chú cho nhóm) |
| :--- | :--- | :--- | :--- | :--- |
| 02/11 | `[NHAT]` | [Thứ Hai - Tuần 2] Lập trình cơ chế tỉa cạnh (Edge Pruning) loại bỏ các đoạn đường vượt ngưỡng chịu ngập của gầm xe (tay ga `0.15m`, xe số `0.25m`, ô tô `0.45m`) bằng `nx.subgraph_view` $O(1)$ không nhân bản RAM, kèm cơ chế hạ cấp an toàn (Safety Relaxation `STRICT_PRUNED` -> `RELAXED_FALLBACK`) khi điểm đầu/cuối bị cô lập. | `src/deterministic/pathfinder.py`, `tests/test_pathfinder.py` | Pass 17/17 unit tests (`pytest tests/test_edge_splitter.py tests/test_pathfinder.py -v`). Đảm bảo 100% deterministic. |
| 30/10 | `[NHAT]` | Hoàn thành nhiệm vụ Thứ Tư, Thứ Năm, Thứ Sáu (Tuần 1) & sửa 5 lỗi `EdgeSplitter`: (1) [Thứ Tư] Đánh chỉ mục ID nút giả âm (`-1, -2,...`) và bộ định danh duy nhất `(u, v, key, seg_idx)` chống trùng `osmid`; (2) [Thứ Năm] Tính độ trũng tương đối $\Delta h = h_{\text{giao\_lộ}} - h_{\text{đoạn\_con}}$ (`compute_relative_sink_depth`); (3) [Thứ Sáu] Hàm trọng số phạt ngập $W_e = L_e \times (1 + \min(4, \beta \cdot R_e))$ và Dijkstra tìm 2 tuyến ($P_{\text{short}}, P_{\text{safe}}$). | `src/deterministic/edge_splitter.py`, `src/deterministic/pathfinder.py`, `tests/test_edge_splitter.py`, `tests/test_pathfinder.py` | Pass 15/15 unit tests (`pytest tests/test_edge_splitter.py tests/test_pathfinder.py -v`). Đảm bảo 100% deterministic. |
| 30/10 | `[HUY]` | Tối ưu toàn diện Routing 5 nhánh, Geocoding 3 tầng (gọt số nhà + SQLite 8,620 tuyến đường), Dijkstra đa biến theo gầm xe (`VehicleType`), Gemini 3.8 Flash timeout, nâng cấp Bản đồ Đô thị 3D (Tòa cao ốc, Nhà mặt đất, Mặt đất 3D DEM), Mặt cắt OpenRouteService & Dự báo Thủy triều. | `app.py`, `src/ai/`, `src/deterministic/`, `src/api_or_ui/`, `tests/test_pipeline_demo.py`, `docs/THUAT_TOAN_VA_TRUC_QUAN_HOA_30_10.md` | Pass 53/53 unit tests (pytest). Đã tích hợp 2 chế độ 3D Map (PyDeck Đô thị 3D & Plotly Địa hình 3D DEM) và viết tài liệu giải thích thuật toán chi tiết. |
| 28/10 | `[HAI]` | [Thứ Tư] Thiết kế bảng SQLite `routing_edges` lưu các đoạn cắt 50-100m, cao độ z, độ dài, liên kết khóa ngoại 1-N và tạo chỉ mục bắt buộc `parent_road_id`. Đo truy vấn RAM siêu tốc 51.87ms (<100ms). | `src/database/db_manager.py`, `src/database/pipeline_data_builder.py`, `tests/test_database.py` | Pass 11/11 tests CSDL SQLite. Đã nạp 16,625 sub-edges cho cả Q7, Q8, Nhà Bè; hỗ trợ Reverse Lookup SQL JOIN cho Gia Huy. |
| 28/10 | `[HAI]` | [Thứ Ba] Lọc sạch thuộc tính đồ thị OSM (xử lý list attributes, missing name, maxspeed), khởi tạo và nạp bảng danh mục `road_master(road_id, osmid, name, type)`. | `src/database/osm_cleaner.py`, `src/database/db_manager.py` | Đã nạp 8,620 tuyến đường sạch vào `data/processed/flood_route.db`. Pass toàn bộ unit tests. |
| 28/10 | `[HAI]` | [Thứ Hai] Viết script Python dùng `osmnx` tải toàn bộ mạng lưới đường ô tô/xe máy khu vực Quận 7, Quận 8 & Nhà Bè (network_type='drive', bbox W-S-E-N). | `src/database/osm_downloader.py`, `data/raw/osm_road_graph_q7_q8_nhabe.graphml` | Tải thành công 12,325 nodes và 29,631 edges thực tế từ Overpass API; có sẵn synthetic graph fallback. Xuất ảnh trực quan hóa 300 DPI. |
| 28/10 | `[HUY]` | Tích hợp Pipeline 7 bước, AI Fallback tĩnh, Demo tương tác CLI & Streamlit | `src/ai/`, `src/api_or_ui/`, `demo_full_pipeline.py`, `app.py`, `tests/test_pipeline_demo.py` | Pass 23/23 unit tests (pytest). Hỗ trợ nhập input trực tiếp trên CLI và Web Streamlit. |
| 27/10 | `[HUY]` | Cài đặt Router 5 nhánh (thêm REPORT) & viết 12 test cases | `src/deterministic/router.py`, `tests/test_router.py` | Pass 12/12 unit tests (pytest). Đảm bảo 100% deterministic. |
| 27/10 | `[HUY]` | Khởi tạo khung sườn chuẩn, Git workflow, PR template | `.github/`, `docs/`, `Agent.md` | Đã thiết lập xong quy chuẩn cộng tác cho cả 5 thành viên. |
| 27/10 | `[NHAT]` | Cắt cạnh đồ thị OSM 50-100m bằng Shapely | `src/deterministic/edge_splitter.py` | Đã test 10 cạnh mẫu, cạnh cắt đều đạt 50-100m. |
| ... | `[LAM]` | Dựng layout 2 cột Streamlit, nhúng bản đồ Folium | `app.py` | Giao diện đã hiển thị bản đồ mượt mà trên localhost:8501. |
| ... | `[QUOC]` | Viết Pydantic schemas & Module bóc tách Intent Gemini | `src/schemas/`, `src/ai/` | Có kèm Fallback regex khi API Gemini mất mạng/hết quota. |

---

## 📌 HƯỚNG DẪN CẬP NHẬT
1. Thêm dòng mới lên đầu danh sách hoặc theo thứ tự ngày.
2. Nêu rõ file nào thay đổi để bạn phụ trách module liên quan chú ý kiểm tra tương thích.
3. Nếu có cập nhật thư viện hoặc data mới, phải thông báo ngay cho nhóm trên Zalo/Discord kèm ghi chú tại đây.
