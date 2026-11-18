"""Test cho các cải tiến giao diện của Lâm (17/11): giờ Việt Nam, triều "bây giờ", độ sâu nước trên thẻ
kết quả, nhúng HTML bằng st.iframe, và độ tương phản chữ."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import streamlit as st

from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui import embed, liquid_glass_theme
from src.ui.route_depth import depth_badge, path_max_water_depth_cm
from src.ui.vn_time import now_vn, tide_now


def test_now_vn_is_utc_plus_7():
    utc = datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs((now_vn() - utc) - timedelta(hours=7)) < timedelta(seconds=5)


class _FakeTideDB:
    def __init__(self, stamp: str, level: float = 1.62):
        self.row = {"thoi_diem": stamp, "muc_nuoc_hon_dau": level, "canh_bao_muc": "Báo động II"}

    def get_tide_by_departure_time_ologn(self, departure_time: str):
        return dict(self.row)


def test_tide_now_rejects_rows_from_another_day():
    """Ngoài khoảng của bảng triều, hàm tra cứu trả về bản ghi cũ nhất phía trước: không được dùng."""
    db = _FakeTideDB("2026-11-20 23:00:00")
    assert tide_now(db, datetime(2026, 12, 1, 8, 0)) is None
    assert tide_now(db, datetime(2026, 11, 20, 23, 40))["muc_nuoc_hon_dau"] == 1.62
    assert tide_now(None, datetime(2026, 11, 20, 23, 0)) is None


@pytest.fixture(scope="module")
def orchestrator():
    return FloodPipelineOrchestrator()


def _run(orchestrator, query, rain, tide=None):
    trace = orchestrator.run(query, override_rain_level=rain, override_vehicle_type=VehicleType.SCOOTER,
                             override_tide_level=tide, force_fallback=True, out_map_path=None)
    assert trace.computation is not None
    return trace


def test_water_depth_follows_engine_model_not_road_dip(orchestrator):
    """Ngày khô: nước ~0 cm dù rốn trũng sâu; mưa lớn + triều cao: nước sâu hơn ngày khô."""
    dry = _run(orchestrator, "Từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng", RainLevel.NONE)
    c = dry.computation
    dry_cm = path_max_water_depth_cm(orchestrator.pathfinder, c.shortest_path, RainLevel.NONE, None)
    assert dry_cm is not None and dry_cm < 1.0
    assert c.shortest_path.max_sink_depth_m * 100.0 > dry_cm  # trước đây thẻ hiện số này là "Ngập"

    wet = _run(orchestrator, "Từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng", RainLevel.HEAVY, 1.70)
    w = wet.computation
    wet_short = path_max_water_depth_cm(orchestrator.pathfinder, w.shortest_path, RainLevel.HEAVY, 1.70)
    wet_safe = path_max_water_depth_cm(orchestrator.pathfinder, w.flood_aware_path, RainLevel.HEAVY, 1.70)
    assert wet_short > dry_cm and wet_safe is not None
    # Đúng bằng hàm của lõi tất định áp lên điểm trũng nhất của tuyến (tuyến lấy từ đồ thị chi tiết SQLite)
    deepest = max(p.sink_depth_m for p in w.shortest_path.elevation_profile)
    expected = orchestrator.pathfinder.estimate_edge_water_depth_m({"sink_depth_m": deepest}, RainLevel.HEAVY, 1.70)
    assert wet_short == pytest.approx(round(expected * 100.0, 1), abs=0.11)


def test_depth_badge_wording():
    assert depth_badge(None, 15.0, 120.0) == ("mid", "Rốn trũng sâu nhất ~120 cm")
    assert depth_badge(0.2, 15.0, 120.0) == ("safe", "Gần như khô ráo")
    assert depth_badge(8.0, 15.0, 120.0) == ("mid", "Nước sâu nhất ~8 cm")
    level, text = depth_badge(32.0, 15.0, 120.0)
    assert level == "high" and "vượt ngưỡng xe 15 cm" in text


def test_route_card_no_longer_invents_flood_depth(orchestrator, monkeypatch):
    shown = []
    monkeypatch.setattr(st, "markdown", lambda body, **kw: shown.append(body))
    trace = _run(orchestrator, "Từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng", RainLevel.NONE)
    liquid_glass_theme.render_route_results_cards(trace.computation, VehicleType.SCOOTER,
                                                  short_water_cm=0.0, safe_water_cm=0.0)
    html = "".join(shown)
    assert "Gần như khô ráo" in html
    assert "Ngập ~" not in html and "Ngập &lt;" not in html
    assert "#DC2626; border" not in html  # chữ đỏ trên nền hồng 3,95:1 đã thay bằng #B91C1C (5,3:1)


def test_embed_uses_st_iframe_when_available(monkeypatch):
    calls = []
    monkeypatch.setattr(st, "iframe", lambda html, height: calls.append(height), raising=False)
    embed.embed_html("<p>x</p>", 470)
    embed.embed_html("<p>x</p>", 0)
    assert calls == [470, 1]  # st.iframe không nhận chiều cao 0


def test_no_deprecated_components_html_left():
    root = Path(__file__).resolve().parents[1]
    offenders = [
        str(p.relative_to(root))
        for p in [root / "app.py", *(root / "src").rglob("*.py")]
        if "components.v1" in p.read_text(encoding="utf-8") and p.name != "embed.py"
    ]
    assert offenders == []


def _contrast(fg: str, bg: str) -> float:
    def lum(h):
        h = h.lstrip("#")
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    a, b = sorted([lum(fg), lum(bg)], reverse=True)
    return (a + 0.05) / (b + 0.05)


def test_text_colors_meet_wcag_aa():
    css = (Path(__file__).resolve().parents[1] / "assets" / "theme.css").read_text(encoding="utf-8")
    assert "--muted-text-on-page: #56687A" in css and "color: var(--muted-text-on-page)" in css
    for fg, bg in [("#56687A", "#F4F7FA"), ("#64748B", "#FFFFFF"), ("#B91C1C", "#FEE2E2"), ("#047857", "#F0FDF4"),
                   ("#92400E", "#FEF3C7"), ("#15803D", "#DCFCE7"), ("#C2410C", "#FFFFFF")]:
        assert _contrast(fg, bg) >= 4.5, (fg, bg)


def test_no_deprecated_use_container_width():
    """Streamlit báo `use_container_width` "will be removed after 2025-12-31"; dùng width="stretch".
    Riêng st_folium (thư viện ngoài) vẫn dùng tham số cũ của chính nó."""
    root = Path(__file__).resolve().parents[1]
    offenders = []
    for p in [root / "app.py", *(root / "src").rglob("*.py")]:
        for no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "use_container_width" in line and "st_folium(" not in line and "getattr(" not in line:
                offenders.append(f"{p.relative_to(root)}:{no}")
    assert offenders == []
