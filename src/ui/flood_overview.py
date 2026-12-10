"""Lớp "tình hình ngập" cho bản đồ khi chưa tìm đường (phần việc của Lâm).

Trước đây bản đồ mặc định chỉ có 6 điểm mốc, người dùng không biết quanh đây chỗ nào hay ngập nếu chưa tìm đường.
Hai lớp, cùng thang màu độ sâu của toàn app (< 10, 10–30, 30–100, > 100 cm):
1. Nơi hay ngập: 100 điểm ngập lịch sử (data/raw/flood_observations.csv, nguồn thoát nước / báo chí 2022–2026),
   vẽ thành vòng tròn theo bán kính ảnh hưởng, màu theo độ sâu thường gặp.
2. Báo ngập 24 giờ qua: báo cáo của người dùng đã gắn đúng đoạn đường (có tọa độ), màu theo độ sâu báo cáo.
   Báo cáo chỉ có tên đường không có vị trí chính xác nên không vẽ.
Phần chuẩn bị dữ liệu không phụ thuộc Streamlit/folium nên kiểm thử được.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, List, Optional

REPORT_MAX_AGE = timedelta(hours=24)

# Thang màu độ sâu dùng chung (khớp chú giải "Độ sâu ngập (ước tính)" dưới bản đồ)
_SCALE = ((10.0, "#2F7EC1", "dưới 10 cm"), (30.0, "#C9A227", "10–30 cm"),
          (100.0, "#DD7A2B", "30–100 cm"), (float("inf"), "#C8382E", "trên 100 cm"))

_STATUS_VN = {"dry": "Khô ráo", "shallow": "Ngập nhẹ", "deep": "Ngập sâu"}


def depth_color(depth_cm: float, clearance_cm: Optional[float] = None) -> str:
    """Trả về mã màu điểm ngập. Khi truyền clearance_cm: xanh (<1 cm), vàng (<= gầm xe), đỏ (> gầm xe)."""
    if clearance_cm is not None:
        if depth_cm < 1.0:
            return "#2F7EC1"
        if depth_cm <= clearance_cm:
            return "#EAB308"
        return "#C8382E"
    for limit, color, _ in _SCALE:
        if depth_cm < limit:
            return color
    return _SCALE[-1][1]


def depth_band_label(depth_cm: float, clearance_cm: Optional[float] = None) -> str:
    """Mô tả mức ngập tương ứng với màu điểm ngập."""
    if clearance_cm is not None:
        if depth_cm < 1.0:
            return "khô ráo (0 cm)"
        if depth_cm <= clearance_cm:
            return f"ngập dưới gầm xe (≤ {clearance_cm:.0f} cm)"
        return f"ngập vượt gầm xe (> {clearance_cm:.0f} cm)"
    for limit, _, label in _SCALE:
        if depth_cm < limit:
            return label
    return _SCALE[-1][2]


@dataclass(frozen=True)
class OverviewPoint:
    kind: str            # "history" | "report"
    lat: float
    lon: float
    radius_m: float
    color: str
    title: str
    lines: List[str] = field(default_factory=list)


def history_points(
    records: Iterable[Any],
    clearance_cm: Optional[float] = None,
) -> List[OverviewPoint]:
    """Điểm ngập lịch sử → vòng tròn. Bỏ dòng thiếu tọa độ."""
    out: List[OverviewPoint] = []
    for r in records:
        if not (getattr(r, "lat", 0) and getattr(r, "lon", 0)):
            continue
        typical = float(getattr(r, "typical_depth_cm", 0) or 0)
        peak = float(getattr(r, "max_depth_cm", 0) or 0)
        band_note = f" ({depth_band_label(typical, clearance_cm)})" if clearance_cm is not None else ""
        lines = [f"Thường ngập khoảng {typical:.0f} cm{band_note}, sâu nhất {peak:.0f} cm"]
        if getattr(r, "active_time_window", ""):
            lines.append(f"Hay ngập khi: {r.active_time_window}")
        if getattr(r, "source_name", ""):
            lines.append(f"Nguồn: {r.source_name} ({getattr(r, 'recorded_period', '')})".replace(" ()", ""))
        title = r.road_name if not getattr(r, "segment_desc", "") else r.segment_desc
        out.append(OverviewPoint("history", float(r.lat), float(r.lon), max(40.0, float(r.impact_radius_m or 150)),
                                 depth_color(typical, clearance_cm=clearance_cm), title, lines))
    return out


def _parse_utc(raw: Any) -> Optional[datetime]:
    """Thời điểm báo cáo trong SQLite là giờ UTC dạng 'YYYY-MM-DD HH:MM:SS'."""
    try:
        return datetime.strptime(str(raw).strip().replace("T", " ")[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _age_text(age: timedelta) -> str:
    minutes = int(age.total_seconds() // 60)
    if minutes < 2:
        return "vừa xong"
    if minutes < 60:
        return f"{minutes} phút trước"
    return f"{minutes // 60} giờ trước"


def report_points(
    rows: Iterable[dict],
    now: Optional[datetime] = None,
    clearance_cm: Optional[float] = None,
) -> List[OverviewPoint]:
    """Báo cáo trong 24 giờ qua, đã gắn đúng đoạn (có tọa độ) → chấm tròn; mới nhất vẽ sau cùng (nằm trên)."""
    now = now or datetime.now(timezone.utc)
    out: List[OverviewPoint] = []
    for row in rows:
        lat, lon = row.get("latitude"), row.get("longitude")
        if lat is None or lon is None or not row.get("routing_eligible"):
            continue
        when = _parse_utc(row.get("timestamp"))
        if when is None or not (-timedelta(minutes=5) <= now - when <= REPORT_MAX_AGE):  # chừa lệch đồng hồ 5 phút
            continue
        depth = float(row.get("water_depth_cm") or 0.0)
        status = _STATUS_VN.get(str(row.get("reported_status") or "").lower(), "Báo ngập")
        title = str(row.get("location_name") or "Báo cáo của người dùng")
        band_note = f" · {depth_band_label(depth, clearance_cm)}" if clearance_cm is not None else ""
        lines = [f"{status} · {depth:.0f} cm{band_note}", f"Người dùng báo {_age_text(max(timedelta(0), now - when))}"]
        out.append(OverviewPoint("report", float(lat), float(lon), 0.0,
                                 depth_color(depth, clearance_cm=clearance_cm), title, lines))
    out.reverse()  # truy vấn trả mới nhất trước; vẽ cũ trước để chấm mới nằm trên
    return out


@dataclass(frozen=True)
class FloodOverview:
    history: List[OverviewPoint]
    reports: List[OverviewPoint]

    def caption(self) -> str:
        parts = [f"{len(self.history)} nơi hay ngập (chấm màu, theo dữ liệu thoát nước và báo chí 2022–2026)"]
        if self.reports:
            parts.append(f"{len(self.reports)} báo cáo của người dùng trong 24 giờ qua (chấm lớn viền trắng)")
        else:
            parts.append("chưa có báo cáo nào trong 24 giờ qua")
        return "Bản đồ đang hiện " + "; ".join(parts) + ". Bấm vào từng điểm để xem chi tiết."


def load_flood_overview(
    orchestrator: Any,
    now: Optional[datetime] = None,
    clearance_cm: Optional[float] = None,
) -> FloodOverview:
    """Đọc dữ liệu cho hai lớp; lỗi đọc nguồn nào thì lớp đó rỗng, bản đồ vẫn hiện."""
    try:
        from src.ai.flood_history_service import FloodHistoryService

        history = history_points(FloodHistoryService().all_records(), clearance_cm=clearance_cm)
    except Exception:
        history = []
    try:
        rows = orchestrator.db_manager.get_recent_user_feedback(limit=200)
        reports = report_points(rows, now=now, clearance_cm=clearance_cm)
    except Exception:
        reports = []
    return FloodOverview(history, reports)
