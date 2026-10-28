# 📊 BÁO CÁO CHI TIẾT NHIỆM VỤ THỨ HAI, THỨ BA, THỨ TƯ (TUẦN 1)

**Dự án:** Trợ lý Lộ trình Tránh ngập (Flood-Aware Route Assistant) – CSC10014  
**Thành viên thực hiện:** Nguyễn Văn Hải  
**Vai trò:** Data Engineer & CSDL SQLite 1-N | Phụ trách Module `src/database/`

---

## 📌 TỔNG HỢP TIẾN ĐỘ THỰC HIỆN

| Ngày | Nhiệm vụ phân công | Module / File | Trạng thái | Kết quả kiểm chứng |
| :--- | :--- | :--- | :---: | :--- |
| **Thứ Hai** | Dùng `osmnx` tải toàn bộ mạng lưới đường ô tô/xe máy Quận 7 & Nhà Bè | `src/database/osm_downloader.py` | ✅ **Hoàn thành** | Tải thành công **8,366 nút** và **19,881 cạnh** thực tế, lưu tại `data/raw/osm_road_graph_q7_nhabe.graphml`. |
| **Thứ Ba** | Lọc sạch thuộc tính đồ thị OSM, khởi tạo bảng `road_master(road_id, osmid, name, type)` | `src/database/osm_cleaner.py`<br>`src/database/db_manager.py` | ✅ **Hoàn thành** | Nạp **5,829 tuyến đường sạch** vào SQLite, xử lý 100% list tags, missing name, maxspeed. |
| **Thứ Tư** | Thiết kế bảng SQLite `routing_edges` lưu các đoạn cắt, độ dài, cao độ và chỉ mục `parent_road_id` | `src/database/db_manager.py`<br>`src/database/pipeline_data_builder.py` | ✅ **Hoàn thành** | Thiết kế quan hệ 1-N chuẩn hóa, nạp **11,660 sub-edges 50-100m**, đo truy vấn RAM đạt **37.05 ms** (<100ms). |

---

## 🛠️ CHI TIẾT KỸ THUẬT THEO TỪNG NGÀY

### 1. NGÀY THỨ HAI: TẢI DỮ LIỆU ĐỒ THỊ OSM (QUẬN 7 & NHÀ BÈ)
- **Module:** `src/database/osm_downloader.py`
- **Phương thức & Thuật toán:**
  - Sử dụng thư viện `osmnx` (phiên bản 2.1.1+) tương thích chuẩn bbox `(left, bottom, right, top)` = `(min_lon, min_lat, max_lon, max_lat)`.
  - Khung bao địa lý thử nghiệm (Bounding Box):
    - Phía Tây: $106.6600^\circ\text{E}$ (giáp ranh Quận 8, Bình Chánh)
    - Phía Nam: $10.6500^\circ\text{N}$ (khu vực Nhà Bè)
    - Phía Đông: $106.7700^\circ\text{E}$ (sông Sài Gòn / Nhà Bè)
    - Phía Bắc: $10.7600^\circ\text{N}$ (kênh Tẻ, ranh giới Quận 4)
  - Chế độ đường bộ: `network_type='drive'` đảm bảo bao phủ toàn bộ các tuyến đường cho phép ô tô và xe máy lưu thông (`motorway`, `trunk`, `primary`, `secondary`, `tertiary`, `unclassified`, `residential`, `living_street`).
  - **Cơ chế dự phòng (Resilience & Hard Constraint):** Hỗ trợ cơ chế đọc cache từ tệp nội bộ khi đã tải và hàm `create_synthetic_q7_graph()` sinh đồ thị chuẩn để chạy kiểm thử unit test tự động mà không phụ thuộc đường truyền internet.

---

### 2. NGÀY THỨ BA: LỌC SẠCH THUỘC TÍNH & BẢNG `road_master`
- **Module:** `src/database/osm_cleaner.py` và `src/database/db_manager.py`
- **Vấn đề thực tế của dữ liệu OSM:**
  - Thuộc tính trong OSMnx thường tồn tại dưới dạng chuỗi danh sách, ví dụ `name = "['Nguyễn Hữu Thọ', 'Đường số 1']"` hoặc `highway = "['primary', 'secondary']"`.
  - Nhiều ngõ hẻm và đoạn nối bị thiếu tên (`name` is None/NaN).
- **Giải pháp chuẩn hóa của `OSMAttributeCleaner`:**
  - `clean_osmid()`: Trích xuất và chuẩn hóa chuỗi ID định danh OSM way.
  - `clean_highway_type()`: Phân loại theo thứ tự ưu tiên giao thông: `motorway > trunk > primary > secondary > tertiary > residential > service`.
  - `clean_name()`: Lấy tên đại diện chính xác nhất; đối với các đoạn không tên, tự động đặt tên mang ý nghĩa định tuyến: `Đoạn nối (primary)` hoặc `Đường nhánh (residential)`.
  - `clean_maxspeed()`: Chuyển đổi về số nguyên (km/h) kèm bảng tốc độ mặc định theo quy chuẩn đô thị Việt Nam.
  - `clean_oneway()`: Chuẩn hóa cờ đường 1 chiều thành `0` hoặc `1`.
- **Cấu trúc bảng SQLite `road_master`:**
  ```sql
  CREATE TABLE IF NOT EXISTS road_master (
      road_id INTEGER PRIMARY KEY AUTOINCREMENT,
      osmid TEXT NOT NULL,
      name TEXT NOT NULL,
      type TEXT NOT NULL,
      maxspeed INTEGER,
      oneway INTEGER DEFAULT 0,
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
  );
  CREATE INDEX IF NOT EXISTS idx_road_master_osmid ON road_master(osmid);
  CREATE INDEX IF NOT EXISTS idx_road_master_name ON road_master(name);
  CREATE INDEX IF NOT EXISTS idx_road_master_type ON road_master(type);
  ```
- **Kết quả nạp CSDL:** Đã deduplicate và nạp **5,829 tuyến đường độc nhất** vào `road_master`.

---

### 3. NGÀY THỨ TƯ: BẢNG `routing_edges` VÀ CHỈ MỤC `parent_road_id`
- **Module:** `src/database/db_manager.py` và `src/database/pipeline_data_builder.py`
- **Mục tiêu kiến trúc:**
  - Thực hiện mô hình quan hệ 1-N chuẩn hóa giữa bảng danh mục đường cha (`road_master`) và tập hợp các phân đoạn con 50m – 100m (`routing_edges`).
  - Đảm bảo tính toàn vẹn dữ liệu (Data Integrity): Sử dụng ràng buộc `FOREIGN KEY (parent_road_id) REFERENCES road_master(road_id) ON DELETE CASCADE`.
- **Cấu trúc bảng SQLite `routing_edges`:**
  ```sql
  CREATE TABLE IF NOT EXISTS routing_edges (
      edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
      sub_edge_id TEXT UNIQUE NOT NULL,
      parent_road_id INTEGER NOT NULL,
      u TEXT NOT NULL,
      v TEXT NOT NULL,
      key_id TEXT DEFAULT '0',
      seg_idx INTEGER NOT NULL DEFAULT 0,
      length REAL NOT NULL,
      elevation REAL DEFAULT 0.0,
      z_min REAL DEFAULT 0.0,
      z_max REAL DEFAULT 0.0,
      sink_depth REAL DEFAULT 0.0,
      risk_score REAL DEFAULT 0.0,
      geom TEXT,
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY (parent_road_id) REFERENCES road_master(road_id) ON DELETE CASCADE
  );
  
  -- Chỉ mục bắt buộc theo yêu cầu đề bài để tối ưu truy vấn 1-N:
  CREATE INDEX IF NOT EXISTS idx_routing_edges_parent_road_id ON routing_edges(parent_road_id);
  CREATE INDEX IF NOT EXISTS idx_routing_edges_uv ON routing_edges(u, v);
  CREATE INDEX IF NOT EXISTS idx_routing_edges_sub_edge_id ON routing_edges(sub_edge_id);
  ```
- **Phân tách cạnh và nạp dữ liệu:**
  - Tích hợp module `EdgeSplitter` của Hoàng Nhật: Cắt các cạnh dài $> 100m$ thành các đoạn con $50m - 100m$.
  - Đã nạp thành công **11,660 đoạn con** vào bảng `routing_edges`.
- **Hỗ trợ Reverse Mapping cho Gia Huy (Thứ Năm):**
  - Cài đặt hàm `reverse_lookup_road(sub_edge_id)` thực hiện câu lệnh `SQL JOIN` tức thời từ `sub_edge_id` vô tri sang tên đường thực tế (`road_name`), loại đường (`highway_type`), độ dài và cao độ.
- **Kiểm thử hiệu năng:**
  - Thời gian truy vấn SQL toàn bộ 11,660 cạnh từ SQLite nạp vào RAM: **37.05 ms** (Đạt chuẩn $< 100ms$).

---

## 🧪 KẾT QUẢ KIỂM THỬ TỰ ĐỘNG (`pytest`)

Toàn bộ 11 test cases trong `tests/test_database.py` và toàn bộ suite dự án (28 test cases) đều vượt qua 100%:

```text
tests/test_database.py::test_downloader_bbox_format PASSED               [  3%]
tests/test_database.py::test_synthetic_q7_graph_structure PASSED         [  7%]
tests/test_database.py::test_cleaner_parses_list_attributes PASSED       [ 10%]
tests/test_database.py::test_cleaner_handles_unnamed_roads PASSED        [ 14%]
tests/test_database.py::test_cleaner_maxspeed_and_oneway PASSED          [ 17%]
tests/test_database.py::test_extract_road_master_records_deduplication PASSED [ 21%]
tests/test_database.py::test_database_table_creation_and_indexes PASSED  [ 25%]
tests/test_database.py::test_foreign_key_constraint_enforcement PASSED   [ 28%]
tests/test_database.py::test_foreign_key_cascade_deletion PASSED         [ 32%]
tests/test_database.py::test_reverse_lookup_sql_join PASSED              [ 35%]
tests/test_database.py::test_fast_query_performance PASSED               [ 39%]
tests/test_edge_splitter.py::TestEdgeSplitter::test_haversine_distance PASSED [ 42%]
tests/test_edge_splitter.py::TestEdgeSplitter::test_interpolate_segment_points PASSED [ 46%]
tests/test_edge_splitter.py::TestEdgeSplitter::test_split_single_edge_long PASSED [ 50%]
tests/test_edge_splitter.py::TestEdgeSplitter::test_split_single_edge_short PASSED [ 53%]
tests/test_edge_splitter.py::TestEdgeSplitter::test_subdivide_graph PASSED [ 57%]
tests/test_router.py::test_refuse_prompt_injection_or_invalid_query PASSED [ 60%]
tests/test_router.py::test_refuse_demanding_absolute_safety_guarantee PASSED [ 64%]
tests/test_router.py::test_refuse_out_of_bounds_origin PASSED            [ 67%]
tests/test_router.py::test_refuse_out_of_bounds_destination PASSED       [ 71%]
tests/test_router.py::test_report_valid_community_flood_report PASSED    [ 75%]
tests/test_router.py::test_report_missing_location_asks_for_clarify PASSED [ 78%]
tests/test_router.py::test_clarify_missing_origin PASSED                 [ 82%]
tests/test_router.py::test_clarify_missing_destination PASSED            [ 85%]
tests/test_router.py::test_clarify_ambiguous_location_cannot_geocode PASSED [ 89%]
tests/test_router.py::test_warn_heavy_rain PASSED                        [ 92%]
tests/test_router.py::test_warn_stale_flood_data PASSED                  [ 96%]
tests/test_router.py::test_compute_ready_for_dijkstra PASSED             [100%]

============================= 28 passed in 0.80s ==============================
```

---

## 📁 DANH SÁCH FILE ĐÃ ĐƯỢC TẠO VÀ CẬP NHẬT

1. [`src/database/osm_downloader.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/src/database/osm_downloader.py): Script tải mạng lưới đường OSMnx Quận 7 & Nhà Bè.
2. [`src/database/osm_cleaner.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/src/database/osm_cleaner.py): Bộ lọc sạch thuộc tính đồ thị OSM.
3. [`src/database/db_manager.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/src/database/db_manager.py): Module CSDL SQLite 1-N (`road_master`, `routing_edges`, chỉ mục `parent_road_id`).
4. [`src/database/pipeline_data_builder.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/src/database/pipeline_data_builder.py): Pipeline tích hợp toàn diện quy trình Thứ Hai -> Thứ Tư.
5. [`src/database/__init__.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/src/database/__init__.py): Xuất các class và hằng số chính của database package.
6. [`tests/test_database.py`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/tests/test_database.py): 11 ca kiểm thử unit test tự động.
7. [`docs/WORKLOG.md`](file:///c:/Users/Admin/source/repos/abuu1424/Critical/docs/WORKLOG.md): Cập nhật nhật ký tiến độ nhóm.
8. `data/raw/osm_road_graph_q7_nhabe.graphml`: Dữ liệu thô 8,366 nodes và 19,881 edges.
9. `data/processed/flood_route.db`: CSDL SQLite 1-N chuẩn hóa với 5,829 road_master và 11,660 routing_edges.
