# KẾ HOẠCH NÂNG CẤP: DỮ LIỆU THẬT CÓ NGUỒN GỐC + TÌM KIẾM ĐỊA CHỈ KIỂU GOOGLE MAPS + FRONTEND ĐA TRANG

> **Ngày lập:** 10/11/2026 · **Người lập:** Phan Gia Huy (Team Leader) · **Trạng thái:** KẾ HOẠCH — chưa code
> **Nhánh dự kiến:** `feat/huy-multipage-real-data` (không đẩy trực tiếp `main`, theo `Agent.md`)
> **Nguyên tắc xuyên suốt:** *Mọi con số hiển thị hoặc đưa vào báo cáo phải thuộc 1 trong 3 loại: **(A) đo/đếm được từ dữ liệu có nguồn**, **(B) chạy lại được bằng 1 lệnh**, hoặc **(C) được gắn nhãn rõ "giả định / mô phỏng"**. Không còn loại thứ 4.*

---

## 0. KIỂM TOÁN HIỆN TRẠNG (đã chạy kiểm tra thật trên repo ngày 10/11)

### 0.1. Dữ liệu nào là THẬT, dữ liệu nào KHÔNG

| Thành phần | Hiện trạng kiểm tra được | Đánh giá |
| :--- | :--- | :---: |
| Mạng đường | `flood_route.db`: **8.620** `road_master`, **45.761** `routing_edges`, **28.455** `routing_nodes` — trích từ OSM (`osmnx`) | ✅ Thật |
| Tên đường | **2.256** tên khác nhau (không tính "Đường nhánh"); "Trần Xuân Soạn" có 10 đoạn chính + ~30 hẻm | ✅ Thật |
| Cao độ `elevation` | Truy vấn SQL: **min = max = 2.5 cho cả 45.761 cạnh** (`pipeline_data_builder.py`: `elevation_est = 2.5 - sink_depth`) | ❌ Hằng số, không phải DEM |
| `risk_score` trong DB | **0 cho cả 45.761 cạnh** → DB hiện **không chứa thông tin ngập nào** | ❌ Rỗng |
| Độ ngập khi tìm đường | Lấy từ ~16 cạnh "hành lang" gõ tay trong `osm_corridor_geometries.py` (`sink_depth` 0.35, 0.42, 0.05…; `historical_flood` 0.85, 0.9…) — **không có nguồn trích dẫn** | ❌ Gán tay |
| Lịch triều Phú An | `data/raw/tide_forecast_phu_an.csv` do code sinh theo giờ; `docs/BAO_CAO_TIEN_DO...` ghi là "hàm điều hòa mô phỏng" | ⚠️ Mô phỏng, cần thay |
| Phản hồi cộng đồng | `user_feedback`: 2 bản ghi (do test/demo) | ⚠️ Gần như trống |
| Từ điển địa danh | `POI_COORDINATES` ~200 mục gõ tay + tra tên đường trong SQLite (lấy điểm đầu đoạn đường) | ⚠️ Thủ công, không có số nhà |

### 0.2. Những con số MÌNH ĐÃ ĐƯA TRƯỚC ĐÂY nhưng KHÔNG có chạy kiểm chứng (cần sửa ngay)

Đây là lỗi của mình khi soạn tài liệu/kịch bản; bạn đang yêu cầu "không bịa số liệu" nên cần nói thẳng:

| Số đã nói/ghi | Thực tế khi chạy `python -m evaluation.benchmark_runner` hôm nay | Nằm ở file |
| :--- | :--- | :--- |
| Latency trung bình **1,43 ms**, SLA **100%** | **6,9 ms** trung bình, tối đa **60,7 ms**, SLA **99%** | `LAB04_VIBE_CODING_REPORT.md`, `KICH_BAN_THUYET_TRINH...` |
| Giảm rủi ro ngập TB **78,5% / 85%** | **39,6%** | cùng 2 file |
| Đi vòng TB **18,2%** | **48,47%** (sát ngưỡng 50%) | cùng 2 file |
| "Quét β 0→10 trên 100 lộ trình, 40% lọt ngập, β=4,5 là điểm gãy" | **Chưa từng chạy** quét β; kịch bản này là mô tả giả định | `KICH_BAN_THUYET_TRINH...`, bonus doc |
| α = 0.125 (bonus doc) vs α = 0.35 (code) | **Mâu thuẫn nội bộ** | `BONUS_POINT_PROPOSAL...` vs `pathfinder.py` |
| Bảng "điểm ngập UDI Maps: 40–55 cm…" | Mình đưa từ trí nhớ, **chưa kiểm chứng nguồn** → không được dùng | tin nhắn tư vấn (chưa vào repo) |
| "QCVN 47:2018 mưa nhỏ <16 mm…" | **Chưa kiểm chứng** ngưỡng và mã quy chuẩn | tin nhắn tư vấn (chưa vào repo) |
| "16.625 đoạn cắt" | DB thực tế hiện có **45.761** cạnh | nhiều docs |

> ⚠️ **Việc đầu tiên (Giai đoạn 0)** là sửa các file trên bằng số đo thật. Vì **ngày mai (11/11) có buổi thuyết trình bonus**, nên làm trước khi nói.

---

## 1. MỤC TIÊU & TIÊU CHÍ ĐẠT

| # | Mục tiêu | Tiêu chí đo được |
| :-: | :--- | :--- |
| G1 | Gõ `15 trần xuân` → gợi ý `15 Trần Xuân Soạn…` như Google Maps | Top-1 đúng ≥ 90% và Top-3 ≥ 97% trên **bộ 100 địa chỉ test có nhãn** (xem 3.4); gợi ý < 100 ms |
| G2 | Dữ liệu ngập/triều/mưa **có nguồn, có ngày lấy** | 100% dòng trong `flood_observations`, `tide_observations` có `source_url` + `retrieved_at`; test CI chặn dòng thiếu nguồn |
| G3 | Frontend tách trang riêng | `app.py` ≤ 60 dòng (chỉ điều hướng); ≥ 6 trang độc lập |
| G4 | Nạp dữ liệu lớn hơn, lặp lại được | Pipeline 1 lệnh, có `data_manifest.json` (số bản ghi, checksum, ngày) |
| G5 | Mô hình rủi ro được **kiểm chứng** thay vì gán tay | Báo precision/recall so với điểm ngập quan sát (3.3), kèm hạn chế |

---

## 2. KIẾN TRÚC ĐÍCH

```mermaid
flowchart LR
  subgraph SRC[Nguồn ngoài - mỗi nguồn có source_id]
    OSM[OpenStreetMap / Overpass]
    DEM[FABDEM / DEM]
    KTTV[Bản tin triều Đài KTTV Nam Bộ]
    RAIN[Open-Meteo mưa]
    OBS[Điểm ngập quan sát: UDI/HSDC, bản đồ triều cường, báo chí]
    CROWD[Người dùng báo ngập]
  end
  subgraph ING[scripts/ingest - idempotent]
    I1[ingest_osm_places] --> DB
    I2[ingest_dem] --> DB
    I3[ingest_tide_bulletins] --> DB
    I4[ingest_rain] --> DB
    I5[ingest_flood_observations.csv] --> DB
  end
  SRC --> ING
  CROWD --> DB[(SQLite flood_route.db)]
  DB --> SEARCH[PlaceSearchService - FTS5]
  DB --> RISK[RiskModel - hiệu chỉnh & kiểm chứng]
  SEARCH --> ORCH[PipelineOrchestrator]
  RISK --> ORCH
  ORCH --> UI[Streamlit multipage]
```

**Bảng mới trong SQLite** (không đụng bảng cũ, thêm migration):

| Bảng | Cột chính | Mục đích |
| :--- | :--- | :--- |
| `data_sources` | `source_id, name, url, license, retrieved_at, note` | Truy xuất nguồn gốc |
| `places` | `place_id, name, name_norm, kind(poi/street/address), housenumber, street_norm, lat, lon, confidence(exact/interpolated), source_id` | Tìm kiếm địa chỉ/POI |
| `places_fts` (FTS5) | `name_norm, street_norm, housenumber` | Gợi ý theo tiền tố, ~ms |
| `flood_observations` | `obs_id, road_name, lat, lon, depth_cm, observed_at, kind(official/news/crowd), source_id, source_url` | **Sự thật nền (ground truth)** |
| `tide_observations` | `ts, station, level_m, kind(observed/forecast), bulletin_ref, source_id` | Thay CSV mô phỏng |
| `rain_observations` | `ts, lat, lon, mm_per_h, source_id` | Mưa thực/dự báo |
| `edge_elevation` | `sub_edge_id, z_mean, z_min, dem_source_id` | Thay hằng số 2.5 |

---

## 3. THIẾT KẾ CHI TIẾT

### 3.1. Tìm địa chỉ kiểu Google Maps — "15 Trần Xuân Soạn"

**Luồng xử lý (`src/search/place_search.py`, thuần tất định, chạy offline):**
1. **Chuẩn hóa**: bỏ dấu, hạ chữ thường (đã có `strip_vietnamese_accents`).
2. **Tách số nhà + tên đường**: regex `^(\d+[a-z]?(?:/\d+)*)\s+(.*)$` → `housenumber="15"`, `street_q="tran xuan"`. Nếu không có số → tìm theo tên.
3. **Truy vấn FTS5 theo tiền tố** (`street_q*`) trên `places_fts`; xếp hạng: khớp tiền tố trọn từ > khớp từng token > fuzzy (khoảng cách Levenshtein ≤ 1–2, dùng `rapidfuzz` nếu thêm được).
4. **Ghép số nhà**: 
   - Nếu OSM có điểm `addr:housenumber=15` đúng đường → dùng, `confidence=exact`.
   - Nếu không → **nội suy dọc đường** theo chẵn/lẻ giữa 2 số nhà gần nhất, hoặc theo vị trí tương đối trên polyline; gắn `confidence=interpolated` và **hiển thị rõ "vị trí ước lượng"** (không giả vờ chính xác).
5. **Bám đường (snap)**: gọi `find_nearest_node`; nếu khoảng cách snap > 100 m → cảnh báo "điểm hơi xa đường".
6. **Trả về** 5–8 gợi ý: nhãn `15 Trần Xuân Soạn, <phường>`, tọa độ, `kind`, `confidence`, `source`.

**Nguồn dữ liệu địa chỉ (theo thứ tự ưu tiên):**
| Tầng | Nguồn | Ghi chú trung thực |
| :-: | :--- | :--- |
| 1 | **OSM qua Overpass**: node/way có `addr:housenumber`, `name`, `amenity/shop/tourism/building` trong bbox Q7-Q8-Nhà Bè → `places` | Miễn phí, lưu local. **Độ phủ số nhà ở VN không đầy đủ** → cần nội suy ở bước 4 |
| 2 | Tên đường từ `road_master` (đã có) gom theo tên chuẩn, **bỏ các "Hẻm …/Đường nhánh" ra khỏi gợi ý chính** | Có sẵn |
| 3 | **Nominatim** (dự phòng khi local không có): ≤ **1 yêu cầu/giây**, có `User-Agent` định danh, **cache** kết quả (chính sách OSM Foundation) | Chỉ dùng khi bấm "Tìm online", không gọi mỗi phím gõ |
| 4 | **Google Geocoding API** (tùy chọn, cần key — `GoogleMapsService` đã có) | **Kiểm tra điều khoản lưu cache của Google trước khi lưu kết quả vào DB**; mặc định chỉ dùng tạm thời |
| 5 | **Chọn điểm trên bản đồ** (click) | Lối thoát cuối cùng, 100% chính xác theo ý người dùng |

**Giao diện ô tìm:** dùng `streamlit-searchbox` (gợi ý khi gõ). Thêm debounce + `st.cache_data`. Nếu không muốn thêm thư viện: `st.selectbox` có tìm kiếm + nút "Tìm".

> ℹ️ Nhãn phường/quận: từ **1/7/2025 Việt Nam bỏ cấp huyện và sáp nhập phường** — OSM có thể chưa cập nhật hết. Cần kiểm tra tên đơn vị hành chính lấy được trước khi hiển thị (có thể chỉ hiển thị "Quận 7" như cách gọi quen thuộc kèm chú thích).

### 3.2. Dữ liệu thật: nguồn, cách nạp, giới hạn

| Dữ liệu | Nguồn đề xuất | Cách nạp | Giới hạn phải nói thật |
| :--- | :--- | :--- | :--- |
| Mạng đường | OSM (đã có) | Ghi lại **ngày tải** + phiên bản vào `data_sources` | OSM do cộng đồng, có thể thiếu/lỗi |
| **Cao độ** | **FABDEM** (Copernicus GLO-30 đã loại nhà/cây) hoặc DEM địa phương nếu xin được | `rasterio` lấy mẫu dọc từng cạnh → `edge_elevation` | Copernicus GLO-30 thô là **DSM** (gồm nóc nhà), sai số danh định **< 2 m (90%)**; ở đồng bằng phẳng sai 1–2 m đã đủ làm sai bản đồ ngập. **Độ ngập thực tế chỉ vài chục cm ⇒ DEM chỉ dùng được như chỉ số *tương đối* (trũng hơn xung quanh), KHÔNG dùng như độ sâu tuyệt đối.** Kiểm tra giấy phép FABDEM (hạn chế thương mại) |
| **Triều** | Bản tin **Đài KTTV Nam Bộ** / Sở NN&MT / Chi cục Thủy lợi TP.HCM (trạm Phú An) | Nhóm nhập bảng từ bản tin chính thức vào CSV có cột `bulletin_ref, source_url`; script `ingest_tide_bulletins.py` nạp vào `tide_observations`. **Không cào web** để tránh rủi ro pháp lý/kỹ thuật | Bản tin theo ngày/đỉnh triều, không phải từng giờ → nội suy giữa các mốc và **gắn nhãn "nội suy"** |
| **Mưa** | **Open-Meteo** (API miễn phí, có mưa theo giờ, lịch sử + dự báo) — *cần kiểm tra lại điều khoản & độ phủ khi làm* | `ingest_rain.py` + cache; thay ô chọn "mưa nhỏ/vừa/lớn" bằng **mm/h thực** (vẫn cho chọn tay để demo) | Là dự báo mô hình, không phải đo tại điểm |
| **Điểm ngập (ground truth)** | (1) **HSDC/UDI Maps**; (2) bản đồ điểm ngập/triều cường của Thành đoàn; (3) ứng dụng **"Báo cáo ngập HCMC" (FEDS)**; (4) bài báo/thông báo chính thức | **Chưa xác nhận có API công khai** → bước đầu: nhóm **nhập tay có trích dẫn** vào `data/raw/flood_observations.csv` (mỗi dòng: đường, tọa độ, độ sâu, ngày, URL). Mục tiêu 60–100 dòng chia 5 người | Cỡ mẫu nhỏ, thiên lệch về nơi có báo chí đưa tin → ghi rõ trong báo cáo |
| Phản hồi cộng đồng | Có sẵn | Thêm trường ảnh/tọa độ chạm bản đồ; chống spam theo IP/phiên | Cần đủ người dùng thật mới có ý nghĩa thống kê |

**Quy tắc "không bịa" được ép bằng code:**
- Test `tests/test_data_provenance.py`: mọi dòng `flood_observations`/`tide_observations` bắt buộc có `source_id` + `source_url`/`bulletin_ref` + `retrieved_at`.
- UI: giá trị nào lấy từ hằng số/mô phỏng hiển thị nhãn **"Mô phỏng"**; trang *Nguồn dữ liệu* liệt kê toàn bộ nguồn.
- Xóa các hằng số gõ tay (`sink_depth`, `historical_flood` trong `osm_corridor_geometries.py`) khỏi đường tìm đường chính; chỉ giữ làm *dữ liệu test* và đổi tên rõ ràng.

### 3.3. Mô hình rủi ro: từ "gán tay" sang "hiệu chỉnh + kiểm chứng"

1. **Đặc trưng cho mỗi cạnh** (đều có nguồn): độ trũng tương đối so với láng giềng (từ `edge_elevation`), khoảng cách tới sông/kênh (OSM `waterway`), loại đường, số lần có báo ngập quan sát trong bán kính 50 m.
2. **Điểm rủi ro** `risk_score ∈ [0,1]` = tổ hợp tuyến tính đơn giản, **trọng số chọn bằng grid search trên một nửa dữ liệu quan sát (train), đo trên nửa còn lại (test)**.
3. **Báo cáo trung thực**: precision/recall/F1 tại bán kính khớp 50 m; nếu kém, **ghi kết quả kém** và nêu lý do (DEM thô, ít mẫu) thay vì chỉnh số cho đẹp.
4. **Quét β thật** (script `evaluation/beta_sweep.py`, lưu CSV + biểu đồ): tập kết quả `{β → % giảm rủi ro, % đi vòng, % cạnh vượt gầm xe}` trên đúng 100 truy vấn; chọn β theo tiêu chí đã nêu *trước khi chạy*. Thống nhất **α** (hiện 0.35 trong code vs 0.125 trong tài liệu) và có thí nghiệm mô phỏng chứng minh lựa chọn.

### 3.4. Bộ kiểm thử độ chính xác tìm địa chỉ (để dám nói "chính xác")
- `tests/data/geocode_gold.csv`: **100 địa chỉ/POI** do nhóm tự chọn ở Q7, Q8, Nhà Bè; tọa độ chuẩn lấy bằng cách **xác minh thủ công trên bản đồ** và ghi `verified_by` + ngày.
- Chỉ số: Top-1/Top-3 đúng (khoảng cách ≤ 50 m), sai số trung vị (m), tỉ lệ `interpolated`. In ra bảng trong trang *Đánh giá*.
- Test biến thể gõ: không dấu, viết tắt (`ĐH TĐT`, `q7`), thừa khoảng trắng, sai 1 ký tự.

---

## 4. FRONTEND ĐA TRANG

Streamlit đang cài là **1.51** → dùng được `st.navigation` / `st.Page` (từ 1.36), không cần thư viện thêm.

```
app.py                      # ≤ 60 dòng: st.set_page_config + st.navigation([...])
src/ui/
  state.py                  # khóa session_state dùng chung (origin, dest, vehicle, rain, last_trace)
  components/
    place_search.py         # ô tìm có gợi ý (streamlit-searchbox)
    route_cards.py          # thẻ P_short / P_safe
    map_layers.py           # lớp ngập, điểm báo cáo, tuyến
  pages/
    1_tim_duong.py          # TRANG CHÍNH: bản đồ lớn + bảng tìm trái, 2 ô gợi ý, chip xe/thời tiết
    2_ban_do_ngap.py        # điểm ngập quan sát + heatmap rủi ro + bộ lọc theo ngày/độ sâu
    3_thuy_trieu_mua.py     # Phú An: quan sát vs dự báo, mưa mm/h
    4_bao_ngap.py           # form báo ngập + chạm bản đồ lấy tọa độ + danh sách báo cáo gần đây + trạng thái đồng thuận
    5_tro_ly_ai.py          # chat toàn trang
    6_nguon_du_lieu.py      # bảng data_sources, số bản ghi, ngày cập nhật, nhãn "mô phỏng"
    7_danh_gia.py           # benchmark thật, quét β, độ chính xác geocode, precision/recall
    8_huong_dan.py
```

**Quy ước:** trang chỉ gọi `src/orchestrator` / `src/search`; **không** chứa logic nghiệp vụ. Tái dùng `liquid_glass_theme.py`, `charts.py`, `maps.py`, `chat_assistant.py` (di chuyển phần dựng giao diện vào `components/`).

**Trải nghiệm tìm đường (trang 1):** gõ → gợi ý hiện ngay → chọn → ghim marker → chọn xe/thời tiết (mặc định lấy mưa thực từ Open-Meteo) → "Tìm đường". Đổi điểm đi/đến bằng nút ⇅. Có nút "Chọn trên bản đồ".

**Test UI:** `streamlit.testing.v1.AppTest` cho từng trang (render không lỗi, state truyền giữa các trang).

---

## 5. LỘ TRÌNH & PHÂN CÔNG

| GĐ | Nội dung | Ước lượng | Phụ trách đề xuất | Kết quả nghiệm thu |
| :-: | :--- | :-: | :--- | :--- |
| **0** | Sửa số liệu sai ở docs/kịch bản bằng số đo thật; thống nhất α; chạy lại benchmark | 0,5 ngày (**trước 11/11**) | Huy | Docs khớp output lệnh chạy thật |
| **1** | `places` + FTS5 + `PlaceSearchService` + bộ test 100 địa chỉ | 2 ngày | Hải (ingest) · Quốc (test) · Huy | Top-1/Top-3 đo thật |
| **2** | Frontend đa trang + ô gợi ý | 2 ngày | Lâm · Huy | `app.py` ≤ 60 dòng, AppTest xanh |
| **3** | Nạp triều thật, mưa, `flood_observations`, DEM → `edge_elevation` | 3 ngày | Hải · cả nhóm nhập CSV | `data_manifest.json`, test provenance xanh |
| **4** | Hiệu chỉnh `risk_score`, quét β, kiểm chứng precision/recall | 2 ngày | Nhật · Quốc | Trang *Đánh giá* có số thật |
| **5** | Cập nhật báo cáo + `WORKLOG` + docs; chạy lại toàn bộ test | 1 ngày | Huy | `pytest` xanh, docs khớp |

Thứ tự phụ thuộc: **0 → 1 → 2** (có thể song song một phần) → **3 → 4 → 5**.

---

## 6. RỦI RO & GIỚI HẠN (nói thẳng khi bảo vệ)
1. **Không có DEM mét-chính-xác** ⇒ không thể tính độ sâu ngập tuyệt đối từ vệ tinh; mô hình chỉ xếp hạng tương đối và phải dựa vào quan sát.
2. **Dữ liệu điểm ngập chính thức có thể không có API** ⇒ phải nhập có trích dẫn, cỡ mẫu nhỏ.
3. **OSM thiếu số nhà** ⇒ nhiều địa chỉ chỉ là *nội suy*; luôn hiển thị nhãn độ tin cậy.
4. **Điều khoản dịch vụ** (Nominatim 1 req/s, Google không cho lưu cache tùy ý, giấy phép FABDEM) cần đọc lại trước khi triển khai.
5. **Thời gian**: nếu thiếu, ưu tiên theo thứ tự **0 → 1 → 2 → 3(triều + điểm ngập) → 4**.

---

## 7. CÂU HỎI CẦN BẠN QUYẾT ĐỊNH
1. Có dùng **Google Geocoding API** (cần key + thẻ) không, hay chỉ OSM/Nominatim (miễn phí)? *Đề xuất: OSM local + Nominatim dự phòng; Google để tùy chọn.*
2. Chấp nhận **nhập tay có trích dẫn** 60–100 điểm ngập (chia 5 người) thay vì chờ API không chắc có?
3. Dự án có cần **deploy công khai** không? (ảnh hưởng đến việc dùng file DB ~27 MB, key API, và điều khoản dịch vụ.)
4. Bắt đầu **Giai đoạn 0 ngay hôm nay** (sửa số liệu trong báo cáo Lab04 + kịch bản thuyết trình ngày mai)?

