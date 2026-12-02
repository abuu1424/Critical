"""Ba chỗ sửa nhỏ (28/11): khung bản đồ khi chưa có tuyến, đầu trang trên điện thoại, gợi ý địa chỉ trùng."""

import inspect
from pathlib import Path

from src.ui import liquid_glass_theme, map_page
from src.ui.address_autocomplete import AddressAutocompleteService, AddressSuggestion, _better_label, _same_spot

ROOT = Path(__file__).resolve().parents[1]


def test_map_panel_without_route_hides_useless_mode_picker():
    src = inspect.getsource(map_page._render_map_viewport)
    no_route = src[src.index("if not has_route:"):src.index("        else:")]
    assert "Bản đồ tình hình ngập" in no_route and "Tìm đường để xem 3D" in no_route
    assert "st.selectbox" not in no_route and "render_map_layer_picker" not in no_route


def test_phone_header_keeps_logo_and_weather_on_one_line():
    css = (ROOT / "assets" / "ui_v2.css").read_text(encoding="utf-8")
    block = css[css.index("điện thoại: đầu trang một dòng"):]
    assert ".fa-chip-stat { display: none !important; }" in block and "flex-wrap: nowrap" in block
    header = inspect.getsource(liquid_glass_theme.render_hero_header)
    # mọi nhãn thống kê (khu vực, điểm hay ngập, đoạn từng ngập) đều ẩn trên điện thoại; nhãn thời tiết vẫn hiện
    assert header.count('fa-header-chip fa-chip-stat"') == 3
    assert "chip active fa-header-chip" in header and 'class="chip fa-header-chip" ' not in header


def _s(text, lat=10.7404, lon=106.7009, conf="exact_poi"):
    return AddressSuggestion(text, text, "", "🏢", lat, lon, conf)


def test_same_spot_and_label_preference():
    assert _same_spot(_s("A"), _s("B", lat=10.7406))            # ~22 m
    assert not _same_spot(_s("A"), _s("B", lat=10.7410))        # ~67 m
    curated = {"Lotte Mart Quận 7"}
    assert _better_label(_s("Lotte Mart Quận 7"), _s("Lotte"), curated)
    assert not _better_label(_s("Lotte"), _s("Lotte Mart Quận 7"), curated)
    assert _better_label(_s("Chợ Tân Thuận"), _s("Cho Tan Thuan"), set())


def test_suggestions_have_no_alias_duplicates():
    svc = AddressAutocompleteService()
    lotte = [s.display_text for s in svc.suggest("lotte", limit=4)]
    assert lotte[0] == "Lotte Mart Quận 7"
    assert not {"Lotte", "Lotte Quan 7", "Lotte Mart Q7"} & set(lotte)
    nht = [s.display_text for s in svc.suggest("Nguyễn Hữu Thọ", limit=4)]
    assert "Nguyen Huu Tho" not in nht and nht[0].startswith("Đường Nguyễn Hữu Thọ")
    # gợi ý số nhà không bị ảnh hưởng
    assert svc.suggest("15 trần xuân", limit=2)[0].display_text == "15 Đường Trần Xuân Soạn, Quận 7"


def test_folium_map_fills_its_frame_on_phones(monkeypatch):
    """`_repr_html_` (Jupyter) bọc bản đồ trong khung cao 60% chiều rộng → trên điện thoại chỉ ~204px."""
    import folium

    from src.ui import maps

    captured = {}
    monkeypatch.setattr(maps.st, "iframe", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(maps, "embed_html", lambda html, height, **kw: captured.update(html=html, height=height))
    maps._render_folium_component(folium.Map(location=[10.74, 106.70]), height=580)
    assert captured["height"] == 580
    assert "padding-bottom:60%" not in captured["html"] and "Trust Notebook" not in captured["html"]
    assert "<iframe srcdoc" not in captured["html"]  # không lồng thêm một iframe nữa
