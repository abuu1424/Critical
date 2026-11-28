"""Giải thích dữ liệu ngập cho người dùng (phần việc giao diện).

Thẻ kết quả hiện "Nước ~X cm", "Rủi ro Y%" nhưng không nói các số đó từ đâu ra, nên người dùng dễ hiểu
nhầm là số đo thật ngoài đường. Module này hiện một khung "Số liệu ngập này từ đâu?" ngay dưới thẻ kết
quả: mỗi con số nghĩa là gì, được ước tính từ những nguồn nào, dữ liệu hiện có bao nhiêu (đếm thẳng
trong SQLite, không ghi cứng) và giới hạn của nó.

Không tự đặt công thức mới: phần giải thích mô tả đúng `FloodAwarePathfinder.estimate_edge_water_depth_m`
(độ trũng × 0,25 × hệ số mưa + phần triều vượt 1,35 m × 0,5).
"""

from __future__ import annotations

import html
import os
import sqlite3
from datetime import datetime
from functools import lru_cache
from typing import Optional

import streamlit as st

DEFAULT_DB_PATH = "data/processed/flood_route.db"

RAIN_LABELS = {
    "none": "Không mưa",
    "light": "Mưa nhỏ",
    "medium": "Mưa vừa",
    "heavy": "Mưa lớn",
}
RAIN_GAMMA = {"none": 0.0, "light": 0.5, "medium": 1.0, "heavy": 2.0}
TIDE_EFFECT_FROM_M = 1.35


def _vn(x: float, digits: int = 2) -> str:
    """Số thập phân kiểu Việt Nam: 1.78 -> '1,78'."""
    return f"{x:.{digits}f}".replace(".", ",")


def _fmt_int(n: Optional[int]) -> str:
    return "?" if n is None else f"{int(n):,}".replace(",", ".")


@lru_cache(maxsize=4)
def flood_data_summary(db_path: str = DEFAULT_DB_PATH) -> dict:
    """Số liệu tổng quan đếm trực tiếp từ SQLite. Thiếu file hay bảng thì trả giá trị None, không báo lỗi."""
    summary = {
        "segments": None,
        "segments_with_history": None,
        "risk_segments": None,
        "flood_points": None,
        "roads_with_history": None,
        "reports": None,
        "tide_start": None,
        "tide_end": None,
    }
    if not os.path.exists(db_path):
        return summary
    try:
        with sqlite3.connect(db_path) as conn:
            cur = conn.cursor()
            row = cur.execute(
                """
                SELECT COUNT(*),
                       SUM(CASE WHEN historical_flood_score > 0 THEN 1 ELSE 0 END),
                       SUM(CASE WHEN risk_score > 0 OR historical_flood_score > 0 THEN 1 ELSE 0 END)
                FROM routing_edges
                """
            ).fetchone()
            summary["segments"] = int(row[0] or 0)
            summary["segments_with_history"] = int(row[1] or 0)
            summary["risk_segments"] = int(row[2] or 0)
            has_obs = cur.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='flood_observations'"
            ).fetchone()
            if has_obs:
                summary["flood_points"] = int(cur.execute("SELECT COUNT(*) FROM flood_observations").fetchone()[0] or 0)
            summary["roads_with_history"] = int(
                cur.execute(
                    """
                    SELECT COUNT(DISTINCT m.name)
                    FROM routing_edges r JOIN road_master m ON m.road_id = r.parent_road_id
                    WHERE r.historical_flood_score > 0
                      AND m.name IS NOT NULL
                      AND m.name NOT IN ('', 'Đường nhánh', 'Đường nội bộ không tên')
                    """
                ).fetchone()[0]
                or 0
            )
            summary["reports"] = int(cur.execute("SELECT COUNT(*) FROM user_feedback").fetchone()[0] or 0)
            t0, t1 = cur.execute("SELECT MIN(thoi_diem), MAX(thoi_diem) FROM tide_schedule").fetchone()
            summary["tide_start"], summary["tide_end"] = t0, t1
    except Exception:
        pass
    return summary


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value)[:19], fmt)
        except ValueError:
            continue
    return None


def departure_datetime(departure_time: Optional[str], now: Optional[datetime] = None) -> datetime:
    """Giờ đi dạng datetime: nhận 'YYYY-MM-DD HH:MM', hoặc 'HH:MM' (tính cho hôm nay); còn lại là lúc này."""
    now = now or datetime.now()
    parsed = _parse_time(departure_time)
    if parsed is not None:
        return parsed
    try:
        t = datetime.strptime(str(departure_time).strip()[:5], "%H:%M")
        return now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    except (TypeError, ValueError):
        return now


def tide_coverage_warning(tide_end: Optional[str], when: Optional[datetime]) -> Optional[str]:
    """Cảnh báo khi giờ đi nằm sau ngày cuối của bảng triều (lúc đó app không có số triều cho giờ đó)."""
    end = _parse_time(tide_end)
    if end is None or when is None:
        return None
    if when > end:
        return (
            f"Bảng triều chỉ có số liệu đến {end:%H:%M ngày %d/%m/%Y}. Sau mốc này, độ sâu nước chưa tính "
            "phần nước triều, nên có thể thấp hơn thực tế."
        )
    return None


def water_formula_text(rain_key: str, tide_level: Optional[float]) -> str:
    """Một câu mô tả đúng phép ước tính của lõi tất định với mưa và triều đang dùng."""
    gamma = RAIN_GAMMA.get(rain_key, 1.0)
    rain_txt = RAIN_LABELS.get(rain_key, "Mưa vừa")
    if tide_level is not None and tide_level > TIDE_EFFECT_FROM_M:
        surge_cm = (tide_level - TIDE_EFFECT_FROM_M) * 0.5 * 100.0
        tide_txt = (
            f"triều Phú An {_vn(tide_level)} m, cao hơn mức {_vn(TIDE_EFFECT_FROM_M)} m nên cộng thêm "
            f"khoảng {surge_cm:.0f} cm nước"
        )
    elif tide_level is not None:
        tide_txt = f"triều Phú An {_vn(tide_level)} m, chưa tới {_vn(TIDE_EFFECT_FROM_M)} m nên chưa cộng nước triều"
    else:
        tide_txt = "không có số triều cho giờ đi nên chưa cộng nước triều"
    return (
        f"{rain_txt} (hệ số {_vn(gamma, 1).rstrip('0').rstrip(',')}): mỗi đoạn lấy độ trũng của mặt đường × 0,25 × "
        f"{_vn(gamma, 1).rstrip('0').rstrip(',')}; "
        f"{tide_txt}."
    )


def build_explainer_html(
    summary: dict,
    rain_key: str,
    tide_level: Optional[float],
    clearance_cm: float,
    short_water_cm: Optional[float],
    safe_water_cm: Optional[float],
    tide_warning: Optional[str] = None,
) -> str:
    """HTML của khung giải thích (tách riêng để kiểm thử, không phụ thuộc Streamlit)."""

    def depth_txt(v: Optional[float]) -> str:
        return "chưa tính được" if v is None else f"~{v:.0f} cm"

    rows = [
        (
            "Nước ~X cm",
            f"Độ sâu nước <b>ước tính</b> ở chỗ sâu nhất của tuyến, không phải số đo bằng cảm biến. "
            f"Lần này: đường ngắn {depth_txt(short_water_cm)}, đường an toàn {depth_txt(safe_water_cm)}.",
        ),
        (
            f"Ngưỡng xe {clearance_cm:.0f} cm",
            "Mức nước xe của bạn còn qua được (xe ga 15 cm, xe số 25 cm, ô tô 45 cm). "
            "Đoạn nào ước tính sâu hơn mức này thì bị loại khỏi đường an toàn.",
        ),
        (
            "Điểm rủi ro mô hình",
            "Điểm rủi ro ngập trung bình của tuyến theo mô hình, từ 0 (khô) đến 100 (ngập sâu). "
            "Dùng để so sánh hai tuyến với nhau, không phải xác suất ngập.",
        ),
    ]
    rows_html = "".join(
        f'<div class="fx-row"><div class="fx-key">{html.escape(k)}</div><div class="fx-val">{v}</div></div>'
        for k, v in rows
    )

    sources = [
        "<b>Địa hình:</b> độ cao mặt đường từ dữ liệu cao độ, so với các đoạn xung quanh để tìm chỗ trũng.",
        "<b>Mưa:</b> Open-Meteo theo giờ đi, hoặc mức mưa bạn chọn.",
        "<b>Triều:</b> bảng mực nước trạm Phú An theo giờ.",
        "<b>Điểm từng ngập:</b> các đoạn có ghi nhận ngập trước đây.",
        "<b>Báo ngập của người dùng:</b> chỉ được tính khi có ít nhất 3 báo cáo khớp nhau trong 60 phút.",
    ]
    sources_html = "".join(f"<li>{s}</li>" for s in sources)

    tide_range = ""
    t0, t1 = _parse_time(summary.get("tide_start")), _parse_time(summary.get("tide_end"))
    if t0 and t1:
        tide_range = f" · Bảng triều: {t0:%d/%m} → {t1:%d/%m/%Y}"
    pts_txt = (
        f"<b>{_fmt_int(summary.get('flood_points'))}</b> điểm ngập lịch sử (Sở XD / HSDC / Báo chí) · "
        if summary.get("flood_points") is not None
        else ""
    )
    risk_seg_val = summary.get("risk_segments") or summary.get("segments_with_history")
    counts_html = (
        f"Dữ liệu hiện có: {pts_txt}"
        f"<b>{_fmt_int(summary.get('segments'))}</b> đoạn đường, trong đó "
        f"<b>{_fmt_int(risk_seg_val)}</b> phân đoạn rủi ro "
        f"(thuộc <b>{_fmt_int(summary.get('roads_with_history'))}</b> tên đường) có ghi nhận ngập / trũng · "
        f"<b>{_fmt_int(summary.get('reports'))}</b> báo ngập của người dùng{tide_range}."
    )

    warn_html = f'<div class="fx-warn">⚠️ {html.escape(tide_warning)}</div>' if tide_warning else ""

    return (
        '<div class="flood-explainer">'
        f"{warn_html}"
        '<div class="fx-title">Các con số trên thẻ nghĩa là gì</div>'
        f"{rows_html}"
        '<div class="fx-title">Độ sâu nước được ước tính thế nào</div>'
        f'<div class="fx-formula">{html.escape(water_formula_text(rain_key, tide_level))}</div>'
        f'<ul class="fx-sources">{sources_html}</ul>'
        f'<div class="fx-counts">{counts_html}</div>'
        '<div class="fx-limit">Giới hạn: độ trũng là ước lượng từ địa hình, chưa có cảm biến đo nước ngoài đường. '
        "Hãy xem đây là gợi ý để chọn đường, và luôn quan sát thực tế khi đi.</div>"
        "</div>"
    )


def render_flood_data_explainer(
    rain_key: str,
    tide_level: Optional[float],
    clearance_cm: float,
    short_water_cm: Optional[float],
    safe_water_cm: Optional[float],
    departure_time: Optional[str] = None,
    db_path: str = DEFAULT_DB_PATH,
) -> None:
    """Khung thu gọn "Số liệu ngập này từ đâu?" đặt ngay dưới thẻ kết quả tuyến."""
    summary = flood_data_summary(db_path)
    when = departure_datetime(departure_time)
    warning = tide_coverage_warning(summary.get("tide_end"), when)
    # Cảnh báo (nếu có) hiện thành một dòng ngắn bên ngoài; phần giải thích dài luôn thu gọn.
    # Trước đây khung tự mở khi có cảnh báo, mà bảng triều hết hạn thì lúc nào cũng có cảnh báo, nên cột trái
    # luôn dài thêm cả trang chữ dưới thẻ kết quả.
    if warning:
        st.caption(f"⚠️ {warning}")
    with st.expander("Số liệu ngập này từ đâu?", icon=":material/info:", expanded=False):
        st.markdown(
            build_explainer_html(
                summary, rain_key, tide_level, clearance_cm, short_water_cm, safe_water_cm, None
            ),
            unsafe_allow_html=True,
        )
