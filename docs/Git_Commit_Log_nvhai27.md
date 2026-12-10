# Danh sách commit của Nguyễn Văn Hải

**Repo:** `abuu1424/Critical`  
**Nhánh:** Đối chiếu giữa `origin/main` và các nhánh riêng của em (`--no-merges`, kèm phụ lục merge)  
**Sinh viên:** Nguyễn Văn Hải (MSSV: `25127322`)  
**Ngày trích:** 10/12/2026  

## Tổng quan

| Phạm vi nhánh | Trạng thái trên `origin/main` | Số commit (`--no-merges`) | Ghi chú |
|---|---|---:|---|
| `origin/main` | **Đã merge vào `main`** | **41** | Khớp trực tiếp khi đối chiếu trên nhánh `main` |
| `origin/feat/hai-sqlite-database` | Chưa merge (`PR` đang mở) | 5 | `60dd9b4`, `9f6b614`, `7dfc494`, `60bf981`, `0e60c4a` |
| `feat/hai-lab08-hf-sqlite` *(local)* | Chưa push / chưa merge | 5 | Bài tập cá nhân Lab 08 (`a3f9691`..`dd534e5`) |
| `feat/hai-data-flood-places-dem` | Nhánh riêng | 1 | Benchmark chuẩn hóa SQLite 1–N (`e6ef1ec`) |
| **Tổng cộng toàn bộ nhánh của em (`--no-merges`)** | **41 trên `main` + 11 nhánh riêng** | **52** | **Chưa tính 26 merge commit (tổng cả merge là 78 commits)** |

Trong thời gian từ `28/10/2026` đến `10/12/2026`, 52 commit (`--no-merges`) của `nvhai27` đã chỉnh sửa **119 files** (`+748,072` / `-35,227` dòng). Các commit có tiêu đề ngắn như `as`, `asas`, `fix`, `test`, `luu tam` đều đã được bổ sung **chú thích việc thực tế đã làm** bên dưới (nguyên văn commit message vẫn giữ nguyên để khớp Git hash).

---

## Phần A — 41 commit đã merge trên `origin/main` (mới nhất ở trên)

### 1. `a85abce` — 30/11/2026 18:09 · nvhai27 *(`origin/main`)*

**feat(data): ingest Overpass house numbers, unify road_master prefixes, and expand verified corridor anchors**

- *Thay đổi:* `5` file (`+20928` / `-16657` dòng): `data/processed/flood_route.db`, `data/provenance.json`, `data/raw/osm_places_q7_q8_nhabe.csv`, `src/database/osm_places_ingestor.py`, `tests/test_database.py`

### 2. `ac39f17` — 30/11/2026 17:07 · nvhai27 *(`origin/main`)*

**fix(ci): add Pillow fallback when matplotlib is absent in benchmark script**

- *Thay đổi:* `2` file (`+109` / `-9` dòng): `evaluation/db_1n_normalization_benchmark.py`, `tests/test_database.py`

### 3. `a2bdecb` — 28/11/2026 21:31 · nvhai27 *(`origin/main`)*

**feat(week4-5): add 1-N SQLite normalization benchmark chart and reconcile IEEE references [1]-[30]**

- *Thay đổi:* `9` file (`+556` / `-0` dòng): `docs/Flood.docx`, `docs/Flood_EN.docx`, `docs/Group01_Post.docx`, `docs/Group1_Post.docx`, `docs/WORKLOG.md`, `evaluation/db_1n_benchmark_results.json`, `evaluation/db_1n_normalization_benchmark.py`, `evaluation/db_1n_vs_flat_comparison.png`, `tests/test_database.py`

### 4. `d0d19a1` — 27/11/2026 09:55 · nvhai27 *(`origin/main`)*

**feat(week10): upgrade house-number geocoding, directory auto-sync, data badge/SVGs, and quick time sweep**

- *Thay đổi:* `39` file (`+17479` / `-16395` dòng): `assets/flood_history/ba_dinh.svg`, `assets/flood_history/ben_binh_dong.svg`, `assets/flood_history/ben_phu_dinh.svg`, `assets/flood_history/bui_van_ba.svg`, `assets/flood_history/dao_su_tich.svg`, `assets/flood_history/dao_tri.svg`, `assets/flood_history/duong_ba_trac.svg`, `assets/flood_history/hung_phu.svg`, `assets/flood_history/huynh_thi_dong.svg`, `assets/flood_history/lam_van_ben.svg` *(+29 file khác)*

### 5. `c9a35aa` — 23/11/2026 21:09 · nvhai27 *(`origin/main`)*

**fix(qa): resolve main QA suite failures after merge and clean Lab 07 comments**

- *Thay đổi:* `5` file (`+119` / `-49` dòng): `data/raw/osm_places_q7_q8_nhabe.csv`, `src/ai/conversation_context.py`, `src/ai/flood_agent.py`, `src/deterministic/spatial_utils.py`, `src/ui/map_page.py`

### 6. `67c3f93` — 23/11/2026 20:34 · nvhai27 *(`origin/main`)*

**ap dung lab7**

- *Thay đổi:* `5` file (`+7` / `-21` dòng): `.env.example`, `requirements.txt`, `src/database/firebase_service.py`, `src/ui/translate_service.py`, `tests/test_lab07_firebase_translate.py`

### 7. `92618c5` — 22/11/2026 20:35 · nvhai27 *(`origin/main`)*

**feat(ui): translate main UI tabs, map controls and report headers live via Google Translate**

- *Thay đổi:* `4` file (`+95` / `-27` dòng): `app.py`, `src/ui/ai_report_page.py`, `src/ui/map_page.py`, `src/ui/translate_service.py`

### 8. `fb533ea` — 22/11/2026 20:22 · nvhai27 *(`origin/main`)*

**fix(lab07): auto-load .env in firebase config loaders**

- *Thay đổi:* `1` file (`+13` / `-0` dòng): `src/database/firebase_service.py`

### 9. `03fa44a` — 22/11/2026 20:20 · nvhai27 *(`origin/main`)*

**test(lab07): add offline unit tests for Firebase Auth/DB and Google Translate**

- *Thay đổi:* `1` file (`+211` / `-0` dòng): `tests/test_lab07_firebase_translate.py`

### 10. `da96501` — 22/11/2026 20:20 · nvhai27 *(`origin/main`)*

**feat(ui): integrate Firebase Cloud sync, Google OAuth2 and Google Translate**

- *Thay đổi:* `4` file (`+204` / `-6` dòng): `app.py`, `src/ui/ai_report_page.py`, `src/ui/map_page.py`, `src/ui/session_actions.py`

### 11. `7cdcfbc` — 22/11/2026 20:20 · nvhai27 *(`origin/main`)*

**fix(lab07): clean up unused import in firebase_service**

- *Thay đổi:* `1` file (`+0` / `-1` dòng): `src/database/firebase_service.py`

### 12. `68dd44f` — 22/11/2026 20:15 · nvhai27 *(`origin/main`)*

**feat(lab07): add Google Translate service with language detection and caching**

- *Thay đổi:* `1` file (`+135` / `-0` dòng): `src/ui/translate_service.py`

### 13. `6b81c3f` — 22/11/2026 20:15 · nvhai27 *(`origin/main`)*

**feat(lab07): add Firebase Auth, Google OAuth2 and Realtime Database service**

- *Thay đổi:* `4` file (`+386` / `-0` dòng): `.env.example`, `.gitignore`, `requirements.txt`, `src/database/firebase_service.py`

### 14. `d524aff` — 21/11/2026 19:52 · nvhai27 *(`origin/main`)*

**fix sau MVP**

- *Thay đổi:* `9` file (`+17616` / `-19` dòng): `data/processed/flood_route.db`, `data/provenance.json`, `data/raw/flood_observations.csv`, `data/raw/osm_places_q7_q8_nhabe.csv`, `src/database/__init__.py`, `src/database/db_manager.py`, `src/database/osm_places_ingestor.py`, `src/database/pipeline_data_builder.py`, `tests/test_database.py`

### 15. `51670f9` — 19/11/2026 17:38 · nvhai27 *(`origin/main`)*

**as**

- *Chú thích việc thực tế đã làm:* Cập nhật kết quả bản đồ so sánh tuyến đường kiểm thử (`data/processed/route_comparison.html`).

- *Thay đổi:* `1` file (`+35` / `-136` dòng): `data/processed/route_comparison.html`

### 16. `dac90cc` — 18/11/2026 08:13 · nvhai27 *(`origin/main`)*

**fix**

- *Chú thích việc thực tế đã làm:* Cập nhật kết quả bản đồ so sánh tuyến đường kiểm thử (`data/processed/route_comparison.html`).

- *Thay đổi:* `1` file (`+35` / `-35` dòng): `data/processed/route_comparison.html`

### 17. `25ac149` — 17/11/2026 21:18 · nvhai27 *(`origin/main`)*

**fix(gis): calibrate real-world GPS coordinates for Crescent Lake park and major South Saigon POIs**

- *Thay đổi:* `3` file (`+63` / `-62` dòng): `docs/WORKLOG.md`, `src/deterministic/spatial_utils.py`, `src/ui/address_autocomplete.py`

### 18. `7835fca` — 17/11/2026 20:50 · nvhai27 *(`origin/main`)*

**test(deterministic): cover token-subset, Nominatim fallback, and SQLite detail pathfinder for CI branch coverage gate**

- *Thay đổi:* `1` file (`+145` / `-0` dòng): `tests/test_database.py`

### 19. `1eaf863` — 17/11/2026 18:25 · nvhai27 *(`origin/main`)*

**feat(geocoding): support partial landmark queries & expand District 7, 8, Nha Be POIs**

- Add non-contiguous token-subset matching in SpatialService.geocode_offline for queries with omitted middle words (e.g. 'Công viên bán nguyệt', 'Bệnh viện Tâm Đức')
- Expand POI_COORDINATES and CURATED_LANDMARKS with 90+ prominent landmarks, condos, parks, and schools (Vietopia, Công viên Hồ Bán Nguyệt, Sunrise City, Học viện Cảnh sát, Midtown, Parc Mall, Zeitgeist)
- Add OpenStreetMap Nominatim bounded geocoding fallback for unlisted locations when running online without Google Maps API key
- Display out-of-bounds / ambiguous location notice under search CTA in Tab 1
- Add unit test coverage verifying landmark geocoding in test_database.py (440/440 tests pass)

- *Thay đổi:* `5` file (`+362` / `-44` dòng): `app.py`, `data/processed/route_comparison.html`, `src/deterministic/spatial_utils.py`, `src/ui/address_autocomplete.py`, `tests/test_database.py`

### 20. `9e635f8` — 17/11/2026 10:26 · nvhai27 *(`origin/main`)*

**feat(routing): add micro-detour via Duong So 3, SQLite detail graph fallback, pin snapping, and centroid geocoding**

- *Thay đổi:* `5` file (`+256` / `-142` dòng): `data/processed/route_comparison.html`, `src/deterministic/osm_corridor_geometries.py`, `src/deterministic/pathfinder.py`, `src/deterministic/spatial_utils.py`, `tests/test_pathfinder.py`

### 21. `5c15100` — 17/11/2026 08:15 · nvhai27 *(`origin/main`)*

**as**

- *Chú thích việc thực tế đã làm:* Cập nhật kịch bản thuyết trình 5 phút (`docs/KICH_BAN_THUYET_TRINH_5_PHUT_KHONG_SLIDE.md`) và bản đồ kiểm thử.

- *Thay đổi:* `2` file (`+31` / `-31` dòng): `data/processed/route_comparison.html`, `docs/KICH_BAN_THUYET_TRINH_5_PHUT_KHONG_SLIDE.md`

### 22. `663c04b` — 11/11/2026 08:10 · nvhai27 *(`origin/main`)*

**docs(slides): add 7-slide English presentation with dedicated Input and Output slides**

- *Thay đổi:* `1` file (`+0` / `-0` dòng): `docs/FloodAware_Presentation_EN_7Slides.pptx`

### 23. `1336afa` — 10/11/2026 20:00 · nvhai27 *(`origin/main`)*

**feat(database): sao luu SQLite va do thi cat canh vao data/processed & gop phan hoi cong dong cap nhat H_e (>=3 cung khung gio)**

- *Thay đổi:* `10` file (`+15170` / `-51` dòng): `.gitignore`, `data/processed/backup_manifest.json`, `data/processed/flood_route.db`, `data/processed/road_graph_q7.graphml`, `data/processed/road_graph_q7_subdivided.graphml`, `docs/WORKLOG.md`, `src/database/__init__.py`, `src/database/db_manager.py`, `src/database/pipeline_data_builder.py`, `tests/test_database.py`

### 24. `4164c32` — 10/11/2026 19:24 · nvhai27 *(`origin/main`)*

**luu tam**

- *Chú thích việc thực tế đã làm:* Lưu tạm chỉnh sửa nhỏ trong `src/orchestrator/pipeline_orchestrator.py` và bản đồ kiểm thử `route_comparison.html`.

- *Thay đổi:* `2` file (`+29` / `-29` dòng): `data/processed/route_comparison.html`, `src/orchestrator/pipeline_orchestrator.py`

### 25. `6bb3682` — 05/11/2026 20:52 · nvhai27 *(`origin/main`)*

**feat(database): hoan thanh bang user_feedback SQLite va 3 kich ban demo mau dai dien (Tuan 2 - Van Hai)**

- *Thay đổi:* `7` file (`+891` / `-45` dòng): `app.py`, `docs/WORKLOG.md`, `src/database/__init__.py`, `src/database/db_manager.py`, `src/database/demo_scenarios.py`, `src/orchestrator/pipeline_orchestrator.py`, `tests/test_database.py`

### 26. `6da6c15` — 04/11/2026 08:39 · nvhai27 *(`origin/main`)*

**feat(gis): expand comprehensive POIs for Q7, Q8, Nha Be and calibrate bounding box**

- *Thay đổi:* `2` file (`+83` / `-13` dòng): `src/deterministic/router.py`, `src/deterministic/spatial_utils.py`

### 27. `941f3f6` — 03/11/2026 21:57 · nvhai27 *(`origin/main`)*

**fix(corridor): correct TA_QUANG_BUU junction coordinates and remove dead-end spur**

- *Thay đổi:* `1` file (`+2` / `-2` dòng): `src/deterministic/osm_corridor_geometries.py`

### 28. `8cf9a2c` — 03/11/2026 21:30 · nvhai27 *(`origin/main`)*

**task thứ 3 tuần 2**

- *Thay đổi:* `2` file (`+36` / `-35` dòng): `data/processed/route_comparison.html`, `src/database/google_maps_service.py`

### 29. `78c6dc4` — 03/11/2026 21:14 · nvhai27 *(`origin/main`)*

**feat(database): implement O(log N) tide lookup with static shift C and Google Maps Platform service**

- *Thay đổi:* `7` file (`+656` / `-57` dòng): `.env.example`, `src/database/__init__.py`, `src/database/db_manager.py`, `src/database/google_maps_service.py`, `src/database/tide_lookup.py`, `src/deterministic/spatial_utils.py`, `tests/test_database.py`

### 30. `82c3a79` — 02/11/2026 19:32 · nvhai27 *(`origin/main`)*

**feat(database): implement tide_schedule table, Phu An tide forecast CSV ingestion, and integrity checks**

- *Thay đổi:* `9` file (`+1365` / `-45` dòng): `data/processed/flood_route.db`, `data/processed/route_comparison.html`, `data/raw/tide_forecast_phu_an.csv`, `src/database/__init__.py`, `src/database/data_integrity_checker.py`, `src/database/db_manager.py`, `src/database/pipeline_data_builder.py`, `src/database/tide_lookup.py`, `tests/test_database.py`

### 31. `05bddc4` — 31/10/2026 20:29 · nvhai27 *(`origin/main`)*

**data: update route_comparison.html**

- *Thay đổi:* `1` file (`+35` / `-35` dòng): `data/processed/route_comparison.html`

### 32. `ee6ea8c` — 31/10/2026 20:24 · nvhai27 *(`origin/main`)*

**fix(ui,maps): safe fallback for streamlit_folium and clean route comparison map**

- *Thay đổi:* `2` file (`+50` / `-32` dòng): `data/processed/route_comparison.html`, `src/api_or_ui/maps.py`

### 33. `86ca90c` — 31/10/2026 20:14 · nvhai27 *(`origin/main`)*

**fix route_comparison**

- *Thay đổi:* `1` file (`+28` / `-28` dòng): `data/processed/route_comparison.html`

### 34. `12fe62a` — 31/10/2026 20:08 · nvhai27 *(`origin/main`)*

**test**

- *Chú thích việc thực tế đã làm:* Cập nhật kết quả bản đồ so sánh tuyến đường kiểm thử (`data/processed/route_comparison.html`).

- *Thay đổi:* `1` file (`+28` / `-28` dòng): `data/processed/route_comparison.html`

### 35. `448d4c3` — 31/10/2026 19:47 · nvhai27 *(`origin/main`)*

**vhai: task thứ 5 6 tuần 1**

- *Thay đổi:* `18` file (`+1660` / `-475` dòng): `app.py`, `data/processed/flood_route.db`, `data/processed/route_comparison.html`, `demo_full_pipeline.py`, `docs/HUONG_DAN_THANH_VIEN.md`, `src/ai/fallback_rules.py`, `src/api_or_ui/pipeline_orchestrator.py`, `src/database/data_integrity_checker.py`, `src/database/db_manager.py`, `src/database/pipeline_data_builder.py` *(+8 file khác)*

### 36. `a9050aa` — 28/10/2026 19:33 · nvhai27 *(`origin/main`)*

**vhai: task thứ 2 3 4 tuần 1**

- *Thay đổi:* `2` file (`+1` / `-141` dòng): `docs/BAO_CAO_NHIEM_VU_VAN_HAI_T2_T3_T4.md`, `src/database/visualizer.py`

### 37. `5c1c3af` — 28/10/2026 19:17 · nvhai27 *(`origin/main`)*

**data: update processed flood_route.db and raw osm graphs for Q7, Q8, Nha Be**

- *Thay đổi:* `3` file (`+450642` / `-0` dòng): `data/processed/flood_route.db`, `data/raw/osm_road_graph_q7_q8_nhabe.graphml`, `data/raw/osm_road_graph_q8.graphml`

### 38. `eff7d49` — 28/10/2026 19:17 · nvhai27 *(`origin/main`)*

**feat(database): mo rong mang luoi sang quan 8, xuat anh truc quan hoa 300dpi va cap nhat csdl 1-n**

- *Thay đổi:* `7` file (`+243` / `-48` dòng): `data/processed/osm_road_network_q7_q8_nhabe.png`, `docs/BAO_CAO_NHIEM_VU_VAN_HAI_T2_T3_T4.md`, `docs/WORKLOG.md`, `pyrightconfig.json`, `src/database/osm_downloader.py`, `src/database/visualizer.py`, `tests/test_database.py`

### 39. `603fc8c` — 28/10/2026 19:05 · nvhai27 *(`origin/main`)*

**chore(ide): add pyrightconfig to resolve python site-packages path**

- *Thay đổi:* `1` file (`+11` / `-0` dòng): `pyrightconfig.json`

### 40. `9107fcf` — 28/10/2026 19:00 · nvhai27 *(`origin/main`)*

**fix(downloader): move osmnx import to top-level with safe fallback and configure interpreter**

- *Thay đổi:* `4` file (`+13` / `-6` dòng): `src/database/db_manager.py`, `src/database/osm_cleaner.py`, `src/database/osm_downloader.py`, `tests/test_database.py`

### 41. `744fd5b` — 28/10/2026 18:51 · nvhai27 *(`origin/main`)*

**feat(database): cai dat sqlite 1-n, loc thuoc tinh osm va tai mang luoi q7 nha be**

- Da lam gi:
  * Thu Hai: Tai toan bo mang luoi duong o to / xe may Quan 7 & Nha Be bang OSMnx (src/database/osm_downloader.py)
  * Thu Ba: Loc sach thuoc tinh OSM, khoi tao bang danh muc road_master(road_id, osmid, name, type) (src/database/osm_cleaner.py)
  * Thu Tu: Thiet ke bang SQLite routing_edges luu cac doan cat 50-100m, cao do va chi muc parent_road_id (src/database/db_manager.py)
- Thuat toan / Logic: Chuan hoa danh sach thuoc tinh, ranking loai duong, chi muc 1-N toi uu truy van RAM < 100ms
- Kiem thu: 28/28 tests passed (11 tests moi trong tests/test_database.py)

- *Thay đổi:* `10` file (`+212303` / `-3` dòng): `data/processed/flood_route.db`, `data/raw/osm_road_graph_q7_nhabe.graphml`, `docs/BAO_CAO_NHIEM_VU_VAN_HAI_T2_T3_T4.md`, `docs/WORKLOG.md`, `src/database/__init__.py`, `src/database/db_manager.py`, `src/database/osm_cleaner.py`, `src/database/osm_downloader.py`, `src/database/pipeline_data_builder.py`, `tests/test_database.py`

---

## Phần B — 11 commit trên nhánh riêng chưa merge vào `main` (mới nhất ở trên)

### 1. `60dd9b4` — 10/12/2026 17:11 · nvhai27 *(`feat/hai-sqlite-database`)*

**fix(ci): keep full road_master catalog count while filtering out-of-region suggest() results**

- *Thay đổi:* `1` file (`+3` / `-11` dòng): `src/ui/address_autocomplete.py`

### 2. `9f6b614` — 10/12/2026 17:01 · nvhai27 *(`feat/hai-sqlite-database`)*

**fix(ci): restore clean flood_route.db and align autocomplete street count with South Saigon boundary**

- *Thay đổi:* `3` file (`+36` / `-34` dòng): `data/processed/flood_route.db`, `data/processed/route_comparison.html`, `src/ui/address_autocomplete.py`

### 3. `7dfc494` — 10/12/2026 14:29 · nvhai27 *(`feat/hai-sqlite-database`)*

**fix chức năng để quay video**

- *Chú thích việc thực tế đã làm:* Nâng cấp tô màu ngập theo ngưỡng gầm xe (vàng/đỏ/xanh lá), khóa địa giới Quận 7/Quận 8/Nhà Bè (`boundary.py`, `south_saigon_boundary.geojson`), nâng cấp Firebase Auth Modal + tự giữ phiên `localStorage` + khóa báo ngập tài khoản thật (`auth_panel.py`, `browser_auth_session.py`) và bổ sung 3 bộ test mới.

- *Thay đổi:* `26` file (`+3507` / `-362` dòng): `app.py`, `assets/theme.css`, `assets/theme_dark.css`, `data/processed/flood_route.db`, `data/processed/route_comparison.html`, `data/raw/south_saigon_boundary.geojson`, `docs/Kich_Ban_Quay_4_Video_Demo_Van_Hai.txt`, `src/ai/fallback_rules.py`, `src/database/firebase_service.py`, `src/deterministic/boundary.py` *(+16 file khác)*

### 4. `60bf981` — 09/12/2026 11:27 · nvhai27 *(`feat/hai-sqlite-database`)*

**fix(feedback): enforce 3 unique reporters via localStorage and Firebase UID for consensus**

- *Thay đổi:* `5` file (`+316` / `-24` dòng): `src/database/db_manager.py`, `src/orchestrator/pipeline_orchestrator.py`, `src/ui/ai_report_page.py`, `src/ui/browser_reporter_id.py`, `tests/test_report_location.py`

### 5. `a3f9691` — 07/12/2026 20:38 · nvhai27 *(`feat/hai-lab08-hf-sqlite`)*

**asas**

- *Chú thích việc thực tế đã làm:* Đồng bộ lại bản PDF báo cáo cá nhân Lab 08 (`docs/Lab08_HuggingFace_SQLite_nvhai27.pdf`).

- *Thay đổi:* `1` file (`+0` / `-0` dòng): `docs/Lab08_HuggingFace_SQLite_nvhai27.pdf`

### 6. `9ad2a80` — 02/12/2026 20:10 · nvhai27 *(`feat/hai-lab08-hf-sqlite`)*

**docs(lab08): add individual Lab 08 report (MD + PDF) and update WORKLOG**

- *Thay đổi:* `3` file (`+147` / `-0` dòng): `docs/Lab08_HuggingFace_SQLite_nvhai27.md`, `docs/Lab08_HuggingFace_SQLite_nvhai27.pdf`, `docs/WORKLOG.md`

### 7. `a0020b0` — 02/12/2026 20:07 · nvhai27 *(`feat/hai-lab08-hf-sqlite`)*

**test(lab08): add offline unit tests for HF flood knowledge service and SQLite cache**

- *Thay đổi:* `1` file (`+289` / `-0` dòng): `tests/test_lab08_hai_hf_sqlite.py`

### 8. `565f2f1` — 02/12/2026 20:07 · nvhai27 *(`feat/hai-lab08-hf-sqlite`)*

**feat(ui): integrate Hugging Face + SQLite flood knowledge hub in Tab 3**

- *Thay đổi:* `1` file (`+160` / `-0` dòng): `src/ui/hydrology_page.py`

### 9. `dd534e5` — 02/12/2026 20:07 · nvhai27 *(`feat/hai-lab08-hf-sqlite`)*

**feat(db,ai): add Hugging Face flood knowledge service and SQLite cache table**

- *Thay đổi:* `2` file (`+929` / `-0` dòng): `src/ai/hf_flood_knowledge_service.py`, `src/database/db_manager.py`

### 10. `0e60c4a` — 01/12/2026 22:51 · nvhai27 *(`feat/hai-sqlite-database`)*

**as**

- *Chú thích việc thực tế đã làm:* Cập nhật nội dung `docs/So_Tay_Chi_Tiet_Tung_Slide_Nhom01.md` và `docs/Van_Noi_Thuyet_Trinh_Demo_Nhom01.md`.

- *Thay đổi:* `2` file (`+99` / `-89` dòng): `docs/So_Tay_Chi_Tiet_Tung_Slide_Nhom01.md`, `docs/Van_Noi_Thuyet_Trinh_Demo_Nhom01.md`

### 11. `e6ef1ec` — 22/11/2026 19:19 · nvhai27 *(`feat/hai-data-flood-places-dem`)*

**fix**

- *Chú thích việc thực tế đã làm:* Bổ sung bộ benchmark đánh giá chuẩn hóa CSDL SQLite 1–N (`evaluation/db_1n_normalization_benchmark.py`, biểu đồ & `tests/test_database.py`).

- *Thay đổi:* `4` file (`+555` / `-0` dòng): `evaluation/db_1n_benchmark_results.json`, `evaluation/db_1n_normalization_benchmark.py`, `evaluation/db_1n_vs_flat_comparison.png`, `tests/test_database.py`

---

## Phụ lục: 26 Merge commit đồng bộ nhánh (đối chiếu tổng 78 commits)

| # | Hash | Thời gian | Nhánh | Thông điệp merge |
|---:|---|---|---|---|
| 1 | `2389a4f` | 10/12/2026 17:01 | `feat/hai-sqlite-database` | Merge remote-tracking branch 'origin/main' into feat/hai-sqlite-database |
| 2 | `0facc6f` | 10/12/2026 14:50 | `feat/hai-sqlite-database` | merge: sync origin/main (dd53159) into feat/hai-sqlite-database |
| 3 | `05941a0` | 07/12/2026 20:36 | `feat/hai-lab08-hf-sqlite` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-lab08-hf-sqlite |
| 4 | `169df1e` | 02/12/2026 20:02 | `feat/hai-sqlite-database` | merge: sync origin/main (8296200) into feat/hai-sqlite-database |
| 5 | `8c74328` | 02/12/2026 19:47 | `feat/hai-sqlite-database` | as |
| 6 | `cdd439a` | 30/11/2026 19:06 | `origin/main` | merge: sync origin/main (233131f) into feat/hai-sqlite-database |
| 7 | `3bce29e` | 30/11/2026 11:28 | `origin/main` | merge: sync main into feat/hai-sqlite-database and resolve WORKLOG conflict |
| 8 | `0d12e80` | 27/11/2026 22:19 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 9 | `b851e1e` | 23/11/2026 21:14 | `origin/main` | Merge branch 'main' into feat/hai-sqlite-database |
| 10 | `c60b2a2` | 23/11/2026 20:37 | `origin/main` | Merge branch 'main' into feat/hai-firebase-translate-lab07 |
| 11 | `2382ff1` | 21/11/2026 21:03 | `origin/main` | fix done |
| 12 | `deabbf5` | 18/11/2026 08:19 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 13 | `bbf3102` | 18/11/2026 08:19 | `origin/main` | c |
| 14 | `a02fa23` | 17/11/2026 18:31 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 15 | `163087a` | 17/11/2026 08:59 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 16 | `c6130e4` | 17/11/2026 08:58 | `origin/main` | fix data thực |
| 17 | `0b04757` | 11/11/2026 07:40 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 18 | `a41ba3a` | 11/11/2026 07:34 | `origin/main` | Merge branch 'main' of https://github.com/abuu1424/Critical into feat/hai-sqlite-database |
| 19 | `870fc1b` | 10/11/2026 19:37 | `origin/main` | Merge branch 'main' into feat/hai-sqlite-database |
| 20 | `815b5fc` | 05/11/2026 20:28 | `origin/main` | Merge remote-tracking branch 'origin/main' into feat/hai-sqlite-database |
| 21 | `2d3cc4f` | 03/11/2026 21:38 | `origin/main` | Merge branch 'origin/feat/hai-sqlite-database' into feat/hai-sqlite-database |
| 22 | `60025e0` | 03/11/2026 21:36 | `origin/main` | Merge branch 'main' into feat/hai-sqlite-database |
| 23 | `79b20bd` | 02/11/2026 19:35 | `origin/main` | Merge branch 'main' into feat/hai-sqlite-database |
| 24 | `d140d69` | 31/10/2026 20:21 | `origin/main` | merge: resolve conflicts with origin/main and sync pipeline tests |
| 25 | `28ddd3f` | 28/10/2026 19:38 | `origin/main` | merge: integrate full pipeline, streamlit app and resolve WORKLOG conflicts |
| 26 | `fb4ffed` | 28/10/2026 18:38 | `origin/main` | merge: integrate Day 2 edge_splitter from origin/Week1_D2 |
