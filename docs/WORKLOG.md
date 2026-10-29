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
| 28/10 | `[QUOC]` | Hoàn thành Schemas Pydantic v2 (VehicleType), Gemini Intent Extractor & Static Fallback Regex | `src/schemas/pipeline_schemas.py`, `src/ai/fallback_rules.py`, `src/ai/intent_extractor.py`, `tests/` | Viết 12 unit tests cho schemas và fallback rules, sẵn sàng cho Bước 2 Pipeline. |
| 27/10 | `[HUY]` | Cài đặt Router 5 nhánh (thêm REPORT) & viết 12 test cases | `src/deterministic/router.py`, `tests/test_router.py` | Pass 12/12 unit tests (pytest). Đảm bảo 100% deterministic. |
| 27/10 | `[HUY]` | Khởi tạo khung sườn chuẩn, Git workflow, PR template | `.github/`, `docs/`, `Agent.md` | Đã thiết lập xong quy chuẩn cộng tác cho cả 5 thành viên. |
| ... | `[NHAT]` | Cắt cạnh đồ thị OSM 50-100m bằng Shapely | `src/deterministic/edge_splitter.py` | Đã test 10 cạnh mẫu, cạnh cắt đều đạt 50-100m. |
| ... | `[HAI]` | Thiết kế CSDL SQLite 1-N và nhập dữ liệu lịch triều Phú An | `src/database/`, `data/processed/` | Bảng `road_master` và `routing_edges` đã liên kết khóa ngoại. |
| ... | `[LAM]` | Dựng layout 2 cột Streamlit, nhúng bản đồ Folium | `app.py` | Giao diện đã hiển thị bản đồ mượt mà trên localhost:8501. |
| ... | `[QUOC]` | Viết Pydantic schemas & Module bóc tách Intent Gemini | `src/schemas/`, `src/ai/` | Có kèm Fallback regex khi API Gemini mất mạng/hết quota. |

---

## 📌 HƯỚNG DẪN CẬP NHẬT
1. Thêm dòng mới lên đầu danh sách hoặc theo thứ tự ngày.
2. Nêu rõ file nào thay đổi để bạn phụ trách module liên quan chú ý kiểm tra tương thích.
3. Nếu có cập nhật thư viện hoặc data mới, phải thông báo ngay cho nhóm trên Zalo/Discord kèm ghi chú tại đây.
