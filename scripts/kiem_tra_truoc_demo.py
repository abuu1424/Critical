"""Kiểm tra nhanh máy demo trước giờ thuyết trình (chạy ~10–30 giây, chỉ đọc dữ liệu).

Kiểm tra:
  1. Thư viện giao diện cài đủ (streamlit, folium, streamlit-folium, streamlit-searchbox, pydeck, plotly).
  2. File dữ liệu có đủ trong data/processed và CSDL SQLite không hỏng (`PRAGMA quick_check`).
  3. Khóa Gemini/Groq trong .env có dùng được không: gọi thử API liệt kê model (KHÔNG in giá trị khóa).
  4. Mạng tới các dịch vụ app dùng: nền bản đồ Google/Carto, Open-Meteo, Gemini, Nominatim.
     Mạng hỏng thì app vẫn chạy (đã có lớp dự phòng) nhưng bản đồ nền có thể trống: nên đổi sang hotspot.
  5. Chạy thử tuyến demo "Lotte Mart Quận 7 → ĐH Tôn Đức Thắng" ở chế độ offline và đo thời gian.

Cách chạy ở thư mục gốc repo:
    python scripts/kiem_tra_truoc_demo.py
Kết thúc bằng "SẴN SÀNG DEMO" nếu không có mục TRƯỢT. Mục CẢNH BÁO không chặn demo nhưng nên xử lý.
"""

import importlib
import os
import sqlite3
import sys
import time
import urllib.request
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)  # app dùng đường dẫn tương đối data/processed/...

PROCESSED = os.path.join(ROOT, "data", "processed")
DB_PATH = os.path.join(PROCESSED, "flood_route.db")
failures: List[str] = []
warnings: List[str] = []


def report(level: str, title: str, detail: str = "") -> None:
    """level: ĐẠT / CẢNH BÁO / TRƯỢT."""
    if level == "TRƯỢT":
        failures.append(title)
    elif level == "CẢNH BÁO":
        warnings.append(title)
    print(f"[{level:^8}] {title}" + (f"\n           {detail}" if detail else ""), flush=True)


def check_packages() -> None:
    for module in ("streamlit", "folium", "streamlit_folium", "streamlit_searchbox", "pydeck", "plotly"):
        try:
            mod = importlib.import_module(module)
            report("ĐẠT", f"Thư viện {module}", getattr(mod, "__version__", ""))
        except Exception as exc:
            report("TRƯỢT", f"Thư viện {module}", f"{type(exc).__name__}: {exc} → pip install -r requirements.txt")


def check_data() -> None:
    for name in ("flood_route.db", "road_graph_q7.graphml"):
        path = os.path.join(PROCESSED, name)
        if os.path.exists(path):
            report("ĐẠT", f"File {name}", f"{os.path.getsize(path) / 1024:,.0f} KB")
        else:
            report("TRƯỢT", f"File {name}", "thiếu trong data/processed → git pull hoặc chép lại từ nhóm")
    if os.path.exists(DB_PATH):
        try:
            with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True) as conn:
                result = conn.execute("PRAGMA quick_check").fetchone()[0]
            report("ĐẠT" if result == "ok" else "TRƯỢT", "CSDL SQLite quick_check", result)
        except Exception as exc:
            report("TRƯỢT", "CSDL SQLite mở được", f"{type(exc).__name__}: {exc}")


def _key_status(name: str, value: str, url: str, headers: dict) -> bool:
    """Gọi thử endpoint liệt kê model (không tốn lượt sinh văn bản); không bao giờ in giá trị khóa."""
    if not value:
        report("CẢNH BÁO", f"Khóa {name}", "chưa khai báo trong .env")
        return False
    if value.lower().startswith(("your", "xxx", "<", "changeme")) or "here" in value.lower():
        report("CẢNH BÁO", f"Khóa {name}", "vẫn là chữ mẫu trong .env, chưa phải khóa thật")
        return False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "FloodAware-demo-check/1.0", **headers})
        with urllib.request.urlopen(req, timeout=8) as resp:
            code = resp.status
    except urllib.error.HTTPError as exc:
        code = exc.code
    except Exception as exc:
        report("CẢNH BÁO", f"Khóa {name}", f"không kiểm tra được ({type(exc).__name__}), có thể do mạng")
        return False
    if code == 200:
        report("ĐẠT", f"Khóa {name}", "hợp lệ (API trả lời)")
        return True
    report("CẢNH BÁO", f"Khóa {name}", f"API từ chối khóa (HTTP {code}) → xin lại khóa hoặc kiểm tra hạn mức")
    return False


def check_env_keys() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(os.path.join(ROOT, ".env"))
    except Exception:
        pass
    gemini = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    groq = (os.environ.get("GROQ_API_KEY") or "").strip()
    gemini_ok = _key_status("Gemini", gemini, "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                {"x-goog-api-key": gemini})
    groq_ok = _key_status("Groq", groq, "https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {groq}"})
    if not (gemini_ok or groq_ok):
        print("           → Không khóa AI nào dùng được: trợ lý chỉ trả lời bằng câu mẫu (chế độ dự phòng). "
              "Tìm đường, bản đồ vẫn chạy bình thường.", flush=True)


def check_network() -> None:
    targets = {
        "Nền bản đồ 2D (Google tiles)": "https://mt1.google.com/vt/lyrs=m&x=0&y=0&z=0",
        "Nền bản đồ 3D (Carto)": "https://basemaps.cartocdn.com/gl/dark-matter-nolabels-gl-style/style.json",
        "Mưa Open-Meteo": "https://api.open-meteo.com/v1/forecast?latitude=10.73&longitude=106.70&current=rain",
        "Gemini API (máy chủ)": "https://generativelanguage.googleapis.com/",
        "Tìm địa chỉ Nominatim": "https://nominatim.openstreetmap.org/status",
    }
    for title, url in targets.items():
        start = time.perf_counter()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "FloodAware-demo-check/1.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                code = resp.status
        except urllib.error.HTTPError as exc:  # máy chủ có trả lời (VD 404 ở trang gốc Gemini) là mạng thông
            code = exc.code
        except Exception as exc:
            report("CẢNH BÁO", title, f"không kết nối được ({type(exc).__name__}) → kiểm tra wifi / dùng hotspot")
            continue
        ms = (time.perf_counter() - start) * 1000
        level = "ĐẠT" if ms < 2500 else "CẢNH BÁO"
        report(level, title, f"HTTP {code}, {ms:.0f} ms" + ("" if level == "ĐẠT" else " (chậm)"))


def check_demo_route() -> None:
    try:
        from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator

        start = time.perf_counter()
        orchestrator = FloodPipelineOrchestrator()
        load_s = time.perf_counter() - start
        start = time.perf_counter()
        trace = orchestrator.run(
            "Trời mưa vừa, mình đi xe tay ga từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng thì đi đường nào an toàn?",
            force_fallback=True,
            out_map_path=None,
        )
        run_s = time.perf_counter() - start
    except Exception as exc:
        report("TRƯỢT", "Tuyến demo Lotte Mart Q7 → ĐH Tôn Đức Thắng", f"{type(exc).__name__}: {exc}")
        return
    if trace.computation is None:
        report("TRƯỢT", "Tuyến demo Lotte Mart Q7 → ĐH Tôn Đức Thắng", "không tìm ra tuyến")
        return
    report("ĐẠT", "Tuyến demo Lotte Mart Q7 → ĐH Tôn Đức Thắng",
           f"nạp dữ liệu {load_s:.1f} s, tìm đường {run_s:.2f} s (offline), "
           f"tuyến an toàn dài hơn {trace.computation.distance_overhead_m:.0f} m")


def main() -> int:
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    print("=== Kiểm tra máy demo FloodAware ===\n", flush=True)
    for step in (check_packages, check_data, check_env_keys, check_network, check_demo_route):
        step()
    print()
    if failures:
        print(f"CHƯA SẴN SÀNG: {len(failures)} mục TRƯỢT → {', '.join(failures)}")
        return 1
    if warnings:
        print(f"SẴN SÀNG DEMO (có {len(warnings)} cảnh báo: {', '.join(warnings)})")
    else:
        print("SẴN SÀNG DEMO")
    return 0


if __name__ == "__main__":
    sys.exit(main())
