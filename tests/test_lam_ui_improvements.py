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
    assert "Dự kiến: gần như khô ráo" in html
    assert "Ngập ~" not in html and "Ngập &lt;" not in html
    assert "#C8382E; border" not in html  # chữ đỏ trên nền hồng phải dùng #A52D25 (5,6:1)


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
    assert "--muted-text-on-page: #545E6B" in css and "color: var(--muted-text-on-page)" in css
    for fg, bg in [("#545E6B", "#F6F5F1"), ("#5B6573", "#FFFFFF"), ("#A52D25", "#F8E1DE"), ("#236B46", "#EDF5EF"),
                   ("#84470F", "#F8EED2"), ("#276F48", "#E1F0E6"), ("#A84F18", "#FFFFFF")]:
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


def test_dry_weather_hides_fake_flood_and_respects_layers_zoom_xss(orchestrator, monkeypatch):
    """Kiểm thử Bug 2 & 3:
    - Trời khô (RainLevel.NONE, tide=None) không vẽ mặt nước giả trên ORS, DEM3D, hay PyDeck 3D.
    - reference_only trên PyDeck 3D không gắn nhãn 'Cốt nền cao an toàn (P_safe)'.
    - 2D escape HTML chống XSS, fit_bounds ôm trọn tuyến và hỗ trợ show_water + height.
    """
    from src.schemas.pipeline_schemas import RouteStatus
    from src.ui.charts import _build_3d_terrain_surface_figure, build_ors_elevation_chart
    from src.ui.maps import render_2d_route_map, render_3d_map

    dry = _run(orchestrator, "Từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng", RainLevel.NONE, tide=None)
    comp_dry = dry.computation

    fig_ors_dry = build_ors_elevation_chart(comp_dry, VehicleType.SCOOTER, rain_level=RainLevel.NONE, tide_level=None)
    assert all("Mặt nước" not in (tr.name or "") for tr in fig_ors_dry.data)

    fig_dem_dry = _build_3d_terrain_surface_figure(comp_dry, "A", "B", rain_level=RainLevel.NONE, tide_level=None, height=640)
    assert all("Mặt nước" not in (tr.name or "") for tr in fig_dem_dry.data)
    assert fig_dem_dry.layout.height == 640

    fig_dem_no_routes = _build_3d_terrain_surface_figure(
        comp_dry, "A", "B", rain_level=RainLevel.HEAVY, tide_level=1.70, show_routes=False
    )
    assert all("Tuyến" not in (tr.name or "") for tr in fig_dem_no_routes.data)

    fig_ors_wet = build_ors_elevation_chart(
        comp_dry, VehicleType.SCOOTER, rain_level=RainLevel.HEAVY, tide_level=1.70, height=660
    )
    assert fig_ors_wet.layout.height == 660
    assert any("Mặt nước" in (tr.name or "") for tr in fig_ors_wet.data)

    captured_decks = []
    monkeypatch.setattr(st, "pydeck_chart", lambda deck, **kw: captured_decks.append((deck, kw)))
    monkeypatch.setattr(st, "markdown", lambda *a, **kw: None)

    comp_dry_ref = comp_dry.model_copy(deep=True, update={"route_status": RouteStatus.REFERENCE_ONLY})
    render_3d_map(
        comp_dry_ref,
        dry.decision.resolved_origin_coords,
        dry.decision.resolved_dest_coords,
        "Lotte Mart",
        "ĐH Tôn Đức Thắng",
        rain_level=RainLevel.NONE,
        tide_level=None,
    )
    deck = captured_decks[-1][0]
    col_layers = [lyr for lyr in deck.layers if lyr.type == "ColumnLayer"]
    assert col_layers[1].data == []  # Không có cột ngập giả trên PyDeck khi trời khô
    assert all("Cốt nền cao an toàn" not in str(row.get("name", "")) for row in col_layers[0].data)

    captured_html = []
    monkeypatch.setattr("src.ui.maps.st_folium", None)
    monkeypatch.setattr("src.ui.maps.embed_html", lambda html_str, height, **kw: captured_html.append((html_str, height)))
    render_2d_route_map(
        comp_dry,
        dry.decision.resolved_origin_coords,
        dry.decision.resolved_dest_coords,
        '<script>alert("x")</script>',
        "ĐH Tôn Đức Thắng",
        map_height=740,
        show_water=True,
        rain_level=RainLevel.NONE,
        tide_level=None,
        flood_observations=[{
            "lat": dry.decision.resolved_origin_coords[0],
            "lon": dry.decision.resolved_origin_coords[1],
            "road_name": "Nguyễn Hữu Thọ",
            "segment_desc": "Đoạn gần Lotte",
            "max_depth_cm": 35.0,
        }],
    )
    import html as _html

    html_out, h_out = captured_html[-1]
    assert h_out == 740
    # Bản đồ được nhúng thẳng bằng trang HTML đầy đủ (không còn iframe srcdoc lồng bên trong như `_repr_html_`),
    # nên tài liệu trình duyệt nhận chính là `html_out`: tên độc hại phải xuất hiện ở dạng đã escape, chỉ hiện chữ.
    assert '<script>alert("x")</script>' not in html_out
    assert _html.escape('<script>alert("x")</script>') in html_out
    assert "&lt;script&gt;alert" in html_out
    assert "fitBounds" in html_out
    assert "Nguyễn Hữu Thọ" in html_out


def test_raw_node_ids_and_ewma_depth_sync_in_ui(orchestrator):
    """Kiểm thử Bug 4: raw_node_ids không bị băm lệch và path_max_water_depth_cm đọc được cập nhật EWMA."""
    trace = _run(orchestrator, "Từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng", RainLevel.NONE, tide=None)
    sp = trace.computation.shortest_path
    assert len(sp.raw_node_ids) == len(sp.node_ids)
    assert all(isinstance(nid, str) and nid for nid in sp.raw_node_ids)
    assert sp.elevation_profile

    # Cập nhật EWMA giả lập trực tiếp lên cạnh đầu tiên tìm thấy trên đồ thị chi tiết SQLite / chính
    pf = orchestrator.pathfinder
    target_graphs = [pf.graph] + [c.graph for c in type(pf)._SQLITE_DETAIL_PATHFINDER_CACHE.values() if c.graph is not None]
    updated_edge = None
    for u, v in zip(sp.raw_node_ids[:-1], sp.raw_node_ids[1:]):
        for g in target_graphs:
            data = g.get_edge_data(u, v)
            if data:
                d = next(iter(data.values())) if g.is_multigraph() else data
                updated_edge = (d, d.get("water_depth_m"))
                d["water_depth_m"] = 0.42
                break
        if updated_edge is not None:
            break
    assert updated_edge is not None
    try:
        depth_cm = path_max_water_depth_cm(pf, sp, RainLevel.NONE, None)
        assert depth_cm is not None and depth_cm >= 41.9
    finally:
        orig_dict, old_val = updated_edge
        if old_val is None:
            orig_dict.pop("water_depth_m", None)
        else:
            orig_dict["water_depth_m"] = old_val

