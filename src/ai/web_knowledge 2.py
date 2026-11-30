"""Kho tri thức toàn diện về ứng dụng Web FloodAware (Tab, thuật toán, dữ liệu, 11 phường/xã)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.ai.guardrails import normalize_for_security
from src.weather.areas import AREAS, AREAS_BY_KEY, Area

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PROVENANCE_PATH = _PROJECT_ROOT / "data" / "provenance.json"

WEB_TABS_GUIDE: Dict[str, Dict[str, Any]] = {
    "PAGE_MAP": {
        "key": "PAGE_MAP",
        "title": "🗺️ Bản đồ & Tìm đường",
        "summary": "Tìm và so sánh lộ trình ngắn nhất vs lộ trình ít rủi ro ngập dựa trên thuật toán Dijkstra đa trọng số.",
        "map_modes": {
            "2D": "Bản đồ 2D lộ trình — so sánh trực tiếp tuyến ngắn nhất (đỏ) và tuyến an toàn tránh ngập (xanh).",
            "3D": "Bản đồ 3D đô thị (PyDeck) — dựng cột 3D độ sâu ngập ước tính theo phân đoạn đường để quan sát điểm trũng.",
            "ORS": "Mặt cắt cao độ ORS — biểu đồ biến thiên độ cao mặt đường theo quãng đường di chuyển để nhận diện điểm trũng.",
            "DEM3D": "Địa hình 3D DEM — bề mặt cao độ số Copernicus/FABDEM 30m dạng lòng chảo Nam Sài Gòn.",
        },
        "controls": [
            "Điểm xuất phát & Điểm đến (Autocomplete 8.620+ tuyến đường/địa danh, nút đảo chiều ⇅).",
            "Chọn phương tiện theo khoảng sáng gầm xe an toàn: Xe tay ga (≤ 15 cm), Xe số (≤ 25 cm), Ô tô (≤ 45 cm).",
            "Chọn điều kiện mưa: Tự động theo Open-Meteo hoặc giả lập Khô ráo / Mưa nhỏ (≤ 2.5 mm/h) / Mưa vừa (2.5–7.5 mm/h) / Mưa to (> 7.5 mm/h).",
            "Thanh kéo độ đi vòng tối đa (10%–100%, mặc định 50%), Timeline rẽ từng chặng và nút mở Google Maps.",
        ],
    },
    "PAGE_AI_REPORT": {
        "key": "PAGE_AI_REPORT",
        "title": "💬 Trợ lý AI & Báo ngập",
        "summary": "Khung hội thoại FloodAware Web Master Agent đa lượt kết hợp Trung tâm Báo ngập Cộng đồng EWMA.",
        "capabilities": [
            "Trợ lý Web Agent dùng bộ 8 công cụ tất định thật (tìm đường, so sánh 3 loại xe, tra cứu 11 phường/xã, lịch triều Phú An, 20 điểm ngập lịch sử kèm ảnh mặt cắt, đọc báo cáo cộng đồng và tri thức hệ thống).",
            "Gợi ý 4 câu hỏi nối tiếp 1 chạm, Ngân hàng 42 câu hỏi mẫu theo 6 chủ đề và nút điều hướng thẳng sang các Tab Web.",
            "Trung tâm Báo ngập Cộng đồng 3 mức: Khô ráo (0 cm), Ngập nhẹ (20 cm), Ngập sâu (55 cm) với Timeline cập nhật theo phút.",
            "Cơ chế kiểm soát nhiễu: Làm mượt hàm mũ EWMA (α = 0.35) + Chốt chặn đồng thuận ≥ 3 báo cáo trùng khớp trong 60 phút mới cập nhật đồ thị SQLite.",
        ],
    },
    "PAGE_HYDROLOGY": {
        "key": "PAGE_HYDROLOGY",
        "title": "🌊 Thủy văn & Địa hình",
        "summary": "Theo dõi thủy triều trạm Phú An theo giờ, cao độ trắc địa và phân tích mặt cắt địa hình lòng chảo.",
        "features": [
            "4 thẻ KPI trực tiếp: Mực triều Phú An (quy đổi Geoid), Hệ số mưa γ, Ngưỡng gầm xe C_v (15/25/45 cm), Độ sâu ngập cực đại trên tuyến.",
            "Biểu đồ thủy triều trạm Phú An 24h kèm ngưỡng Báo động I (1.40 m), Báo động II (1.50 m) và Báo động III (1.60 m).",
            "Công thức quy đổi trắc địa Z_triều = H_Hòn_Dấu + C với C = -0.18 m để đồng bộ mực triều với mô hình DEM Geoid EGM2008.",
            "Phân tích mặt cắt dọc tuyến (ORS) và bề mặt địa hình 3D DEM.",
        ],
    },
    "PAGE_WEATHER": {
        "key": "PAGE_WEATHER",
        "title": "🌦️ Dự báo thời tiết",
        "summary": "Dự báo mưa, nhiệt độ, gió theo 11 phường/xã mới sau sắp xếp 2025 với Open-Meteo & MET Norway.",
        "features": [
            "Hỗ trợ 11 khu vực hành chính mới 2025 thuộc Quận 7, Quận 8 và Nhà Bè.",
            "Chọn nguồn Open-Meteo (5 mô hình: Tự chọn, ECMWF IFS, NOAA GFS, DWD ICON, JMA) hoặc MET Norway · yr.no.",
            "Hiển thị thời tiết hiện tại, biểu đồ nhiệt độ/lượng mưa 24 giờ tới, 48 giờ tới và dự báo 7 ngày tới.",
            "Nút 'Tìm đường với mức mưa này' đồng bộ cường độ mưa trực tiếp sang Tab Bản đồ & Tìm đường.",
        ],
    },
}

WEB_ALGORITHMS_AND_CT: Dict[str, Any] = {
    "pipeline_7_steps": [
        "Bước 1 — Tiếp nhận ngữ cảnh Web (điểm đi/đến, loại xe, mưa, triều hiện tại, lịch sử hội thoại).",
        "Bước 2 — Suy luận ý định & lập kế hoạch công cụ qua LLM (Gemini Flash-Lite / Groq) hoặc bộ phân tích ngữ nghĩa.",
        "Bước 3 — Chuẩn hóa schema Pydantic & Rào chắn bảo mật (chặn Prompt Injection, rò rỉ khóa API).",
        "Bước 4 — Bộ định tuyến 5 nhánh quyết định (COMPUTE / WARN / CLARIFY / REPORT / REFUSE).",
        "Bước 5 — Tìm đường Dijkstra tất định trên đồ thị tách cạnh Shapely 50–100 m.",
        "Bước 6 — Kiểm định Deontic (cảnh báo WARN khi đi vòng > 50% hoặc còn đoạn ngập vượt gầm xe) & đồng thuận EWMA (α = 0.35, ≥ 3 báo cáo/60 phút).",
        "Bước 7 — Tổng hợp câu trả lời có căn cứ + hậu kiểm chống bịa số liệu và cấm cam kết '100% không ngập'.",
    ],
    "formulas": {
        "edge_weight": "W_e = L_e * (1 + gamma_rain * min(4.0, beta * R_e) * eta_vehicle), với beta* = 4.5",
        "geoid_conversion": "Z_trieu = H_Hon_Dau + C, với C = -0.18 m quy đổi sang Geoid EGM2008",
        "edge_splitting": "Tách đoạn đường OSM dài bằng Shapely thành các tiểu phân đoạn 50–100 m để gán cao độ DEM cục bộ chính xác",
        "crowdsourcing_ewma": "S_t = alpha * D_t + (1 - alpha) * S_{t-1} với alpha = 0.35; yêu cầu >= 3 báo cáo trùng khớp trong 60 phút",
        "vehicle_clearances_cm": {"Xe tay ga": 15, "Xe số": 25, "Ô tô": 45},
        "rain_thresholds_mm_h": {"Khô ráo": 0.0, "Mưa nhỏ": "0.1–2.5", "Mưa vừa": "2.5–7.5", "Mưa to": "> 7.5"},
        "deontic_detour_limit_pct": 50,
    },
    "ct_pillars": [
        "Phân rã (Decomposition): Tách bài toán thành 4 lớp — Thu thập thủy văn/DEM/OSM, Đồ thị tất định, Crowdsourcing EWMA, và Lớp AI giải thích.",
        "Nhận diện mẫu (Pattern Recognition): Đối chiếu khung giờ đỉnh triều Phú An (04:30–07:00 và 16:30–19:30), cường độ mưa và 20 điểm ngập trọng điểm.",
        "Trừu tượng hóa (Abstraction): Biểu diễn mạng lưới giao thông thành đồ thị có hướng G=(V, E) với hàm rủi ro kết hợp DEM Geoid.",
        "Thiết kế thuật toán (Algorithm Design): Dijkstra tối ưu đa tiêu chí kết hợp rào chắn Deontic 50% và vòng lặp ReAct Multi-Tool có hậu kiểm.",
    ],
    "six_reasoning_types": [
        "Diễn dịch (Deductive): Từ mực triều + cao độ DEM + gầm xe suy ra đoạn đường có vượt ngưỡng an toàn không.",
        "Quy nạp (Inductive): Tổng hợp 20 hồ sơ điểm ngập 2022–2026 & chuỗi báo cáo cộng đồng thành mẫu rủi ro đặc trưng.",
        "Loại suy giả thuyết (Abductive): Suy đoán nguyên nhân ngập khả dĩ nhất (mưa lớn, triều cường hay kết hợp tắc thoát nước).",
        "Tương đồng (Analogical): So sánh lộ trình ngắn nhất vs lộ trình an toàn, hoặc giữa Xe tay ga / Xe số / Ô tô.",
        "Nhân quả (Causal): Đánh giá tác động dây chuyền giữa cường độ mưa γ, mực triều Phú An và điểm trũng cục bộ.",
        "Chuẩn tắc (Deontic): Áp đặt luật an toàn — phát WARN khi đi vòng > 50%, cấm cam kết '100% không ngập', cấm LLM tự vẽ tuyến.",
    ],
    "agent_boundaries": [
        "LLM chỉ nằm trong tầng AI (src/ai/) để hiểu ý định, lập kế hoạch gọi tool và tổng hợp văn bản có căn cứ.",
        "Mọi phép tính đường đi, chiều dài, rủi ro và độ sâu nước đều do tầng tất định (Dijkstra, Shapely, SQLite) thực hiện.",
        "Không bao giờ khẳng định tuyến đường '100% không ngập' vì luôn tồn tại sai số mô hình và ngập cục bộ bất ngờ.",
    ],
}

_WARD_PATTERNS: List[tuple[str, re.Pattern[str]]] = [
    ("tan_hung", re.compile(r"\b(?:phuong\s+)?tan hung\b")),
    ("tan_my", re.compile(r"\b(?:phuong\s+)?tan my\b|\bphu my hung\b")),
    ("tan_thuan", re.compile(r"\b(?:phuong\s+)?tan thuan(?:\s+(?:dong|tay))?\b")),
    ("phu_thuan", re.compile(r"\b(?:phuong\s+)?phu thuan\b")),
    ("chanh_hung", re.compile(r"\b(?:phuong\s+)?chanh hung\b")),
    ("binh_dong", re.compile(r"\b(?:phuong\s+)?binh dong\b")),
    ("phu_dinh", re.compile(r"\b(?:phuong\s+)?phu dinh\b")),
    ("hiep_phuoc", re.compile(r"\b(?:xa\s+)?hiep phuoc\b")),
    ("q7", re.compile(r"\b(?:quan\s*7|q\s*\.?\s*7|q7)\b")),
    ("q8", re.compile(r"\b(?:quan\s*8|q\s*\.?\s*8|q8)\b")),
    ("nha_be", re.compile(r"\b(?:huyen\s+|xa\s+)?nha be\b")),
]

_SPECIFIC_WARD_KEYS = {
    "tan_hung", "tan_my", "tan_thuan", "phu_thuan",
    "chanh_hung", "binh_dong", "phu_dinh", "hiep_phuoc",
}


def is_specific_ward_key(area_key: Optional[str]) -> bool:
    """Trả về True nếu area_key là phường/xã cụ thể mới (không phải cấp quận chung)."""
    return bool(area_key and area_key in _SPECIFIC_WARD_KEYS)


def match_weather_ward_area(raw_query: str) -> Optional[Area]:
    """Khớp 1 trong 11 khu vực/phường/xã 2025 từ câu hỏi (ưu tiên phường/xã cụ thể trước quận)."""
    if not raw_query:
        return None
    norm = normalize_for_security(raw_query)
    if not norm:
        return None
    for area_key, pattern in _WARD_PATTERNS:
        if pattern.search(norm):
            return AREAS_BY_KEY.get(area_key)
    return None


def list_supported_wards_summary() -> List[Dict[str, Any]]:
    """Trả về danh sách đầy đủ 11 khu vực/phường sau sắp xếp 2025."""
    return [
        {
            "key": area.key,
            "group": area.group,
            "name": area.name,
            "label": area.label,
            "note": area.note,
            "latitude": area.latitude,
            "longitude": area.longitude,
        }
        for area in AREAS
    ]


def get_provenance_summary() -> Dict[str, Any]:
    """Đọc nguồn dữ liệu chính thức từ data/provenance.json."""
    if not _PROVENANCE_PATH.is_file():
        return {"status": "missing", "datasets": []}
    try:
        data = json.loads(_PROVENANCE_PATH.read_text(encoding="utf-8"))
        records = data.get("provenance_records")
        datasets: List[Dict[str, Any]] = []
        if isinstance(records, dict):
            for rec_id, info in records.items():
                if not isinstance(info, dict):
                    continue
                datasets.append(
                    {
                        "id": rec_id,
                        "name": info.get("source_name") or rec_id,
                        "source": info.get("data_provider") or "",
                        "license": info.get("license") or "",
                        "period_or_date": info.get("recorded_period") or info.get("acquisition_date") or info.get("download_date") or "",
                        "notes": info.get("notes") or "",
                    }
                )
        elif isinstance(data.get("datasets"), list):
            datasets = data["datasets"]
        return {
            "status": "ok",
            "project": data.get("project_name") or data.get("project"),
            "course": data.get("course"),
            "institution": data.get("institution"),
            "datasets": datasets,
        }
    except Exception:
        return {"status": "error", "datasets": []}


def query_web_knowledge(raw_query: str) -> Dict[str, Any]:
    """Truy xuất có chọn lọc tri thức chính xác về nội dung, tính năng và thuật toán của Web FloodAware."""
    norm = normalize_for_security(raw_query or "")

    asks_tabs = any(k in norm for k in (
        "tab", "trang", "tinh nang", "chuc nang", "xem o dau", "lam duoc gi",
        "co gi", "giao dien", "ban do 3d", "pydeck", "mat cat", "ors", "dem3d",
        "thuy van", "cong cu", "tro ly ai", "floodaware", "web",
    ))
    asks_wards = any(k in norm for k in (
        "phuong", "xa", "khu vuc", "sap nhap", "2025", "ho tro o dau", "pham vi",
        "11 ", "tan hung", "tan my", "tan thuan", "phu thuan", "chanh hung",
        "binh dong", "phu dinh", "hiep phuoc",
    ))
    asks_algo = any(k in norm for k in (
        "thuat toan", "dijkstra", "cong thuc", "ewma", "dong thuan", "geoid",
        "hon dau", "egm2008", "shapely", "edge split", "tach canh", "pipeline",
        "7 buoc", "5 nhanh", "4 tru cot", "tu duy may tinh", "reasoning", "lap luan",
        "deontic", "warn", "50%", "w_e", "alpha", "0.35", "beta", "agent.md",
    ))
    asks_data = any(k in norm for k in (
        "csdl", "co so du lieu", "database", "sqlite", "bao nhieu duong", "tong so duong",
        "nguon du lieu", "provenance", "dem", "copernicus", "srtm", "osm", "open-meteo",
        "open meteo", "met norway", "tai lieu", "du lieu lay tu dau",
    ))
    asks_vehicle_rules = any(k in norm for k in (
        "xe tay ga", "xe ga", "xe so", "o to", "gam xe", "chet may", "phan biet", "cm",
    ))

    # Nếu hỏi riêng ngưỡng xe/ngập đường cụ thể mà không hỏi tổng quan web -> chỉ trả bảng quy tắc gọn
    if not (asks_tabs or asks_wards or asks_algo or asks_data):
        if asks_vehicle_rules:
            return {
                "system_name": "FloodAware — Nền tảng Định tuyến Tránh Ngập Thông Minh TP.HCM",
                "recommended_tab": "PAGE_MAP",
                "vehicle_and_flood_rules": {
                    "vehicle_safe_clearance_cm": {"Xe tay ga": 15, "Xe số": 25, "Ô tô": 45},
                    "rain_thresholds_mm_h": WEB_ALGORITHMS_AND_CT["formulas"]["rain_thresholds_mm_h"],
                    "detour_warning_rule": "Cảnh báo WARN khi tuyến an toàn đi vòng > 50% hoặc còn đoạn vượt gầm xe.",
                    "supported_area": "Quận 7, Quận 8 và Huyện Nhà Bè (TP.HCM)",
                },
            }
        asks_tabs = asks_wards = asks_algo = asks_data = True

    recommended_tab = "PAGE_MAP"
    if any(k in norm for k in ("thuy van", "dia hinh", "trieu", "geoid", "dem3d", "ors")):
        recommended_tab = "PAGE_HYDROLOGY"
    elif any(k in norm for k in ("thoi tiet", "du bao", "open-meteo", "met norway", "phuong", "sap nhap")):
        recommended_tab = "PAGE_WEATHER"
    elif any(k in norm for k in ("bao ngap", "ewma", "cong dong", "dong thuan", "tro ly ai")):
        recommended_tab = "PAGE_AI_REPORT"

    result: Dict[str, Any] = {
        "system_name": "FloodAware — Nền tảng Định tuyến Tránh Ngập Thông Minh TP.HCM",
        "recommended_tab": recommended_tab,
    }
    if asks_tabs:
        result["tabs_and_modes"] = WEB_TABS_GUIDE
    if asks_wards:
        result["supported_wards_2025"] = list_supported_wards_summary()
    if asks_algo:
        result["algorithms_and_ct"] = WEB_ALGORITHMS_AND_CT
    if asks_data:
        result["provenance"] = get_provenance_summary()
    return result
