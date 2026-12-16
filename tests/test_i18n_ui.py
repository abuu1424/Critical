"""Đa ngôn ngữ giao diện (src/ui/i18n.py): mọi nhãn đi qua bản dịch, Tiếng Việt giữ nguyên."""

from pathlib import Path

import pytest

from src.ui import i18n


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "_CACHE_PATH", tmp_path / "ui_i18n.json")
    monkeypatch.setattr(i18n, "_CACHE", {})
    monkeypatch.setattr(i18n, "_CACHE_LOADED", False)
    monkeypatch.setattr(i18n, "_PENDING", {})
    monkeypatch.setattr(i18n, "_FAILED", {})


def test_vietnamese_is_untouched():
    for text in ("Tìm đường an toàn", "<b>Ngập sâu</b> 55 cm", ":material/map: Bản đồ & Tìm đường"):
        assert i18n.t(text, "vi") == text
        assert i18n.t_html(text, "vi") == text


@pytest.mark.parametrize("lang", i18n.LANG_ORDER)
def test_static_labels_translate_for_every_language(lang):
    out = i18n.t(":material/map: Bản đồ & Tìm đường", lang)
    assert out.startswith(":material/map: ") and out != ":material/map: Bản đồ & Tìm đường"
    assert i18n.t("🛵 Xe ga", lang).startswith("🛵 ") and "Xe ga" not in i18n.t("🛵 Xe ga", lang)
    counted = i18n.t("Tuyến mẫu & danh bạ 2.153 đường", lang)
    assert "2.153" in counted and "đường" not in counted
    assert "3" in i18n.t("Bản đồ 3D đô thị", lang)


def test_every_static_entry_has_all_languages_and_placeholders():
    for key, row in i18n.STATIC_TRANSLATIONS.items():
        # mục chỉ có tiếng Anh (i18n_en.py) được phép; các mục còn lại phải đủ mọi ngôn ngữ
        assert set(row) == set(i18n.LANG_ORDER) or set(row) == {"en"}, key
        for value in row.values():
            for k in range(key.count("{")):
                assert "{%d}" % k in value, (key, value)


def test_unknown_text_is_batched_then_cached_with_numbers():
    assert i18n.t("Mốc này không có trong từ điển (1.53m)", "en") == "Mốc này không có trong từ điển (1.53m)"  # chưa có bản dịch: giữ nguyên
    assert i18n.pending_count("en") == 1
    calls = []

    def fake(items, dest):
        calls.append((list(items), dest))
        return [x.replace("Mốc này không có trong từ điển", "Simulated mark") for x in items]

    assert i18n.flush_pending("en", translate_fn=fake) == 1
    assert calls == [(["Mốc này không có trong từ điển (1.53m)"], "en")]
    assert i18n.t("Mốc này không có trong từ điển (1.60m)", "en") == "Simulated mark (1.60m)"  # số khác vẫn dùng lại bản dịch
    assert i18n._CACHE_PATH.exists()


def test_failed_machine_translation_keeps_vietnamese_and_stops_retrying():
    i18n.t("Câu chưa dịch được", "fr")
    assert i18n.flush_pending("fr", translate_fn=lambda items, dest: list(items)) == 0
    assert i18n.t("Câu chưa dịch được", "fr") == "Câu chưa dịch được"
    assert i18n.pending_count("fr") == 0


def test_html_keeps_tags_css_and_attributes():
    html = '<style>.a{content:"Đường"}</style><p class="x" title="Xóa điểm đi">Hỏi trợ lý</p>'
    out = i18n.t_html(html, "en")
    assert '<style>.a{content:"Đường"}</style>' in out
    assert '<p class="x" title="Clear starting point">Ask the assistant</p>' in out


def test_sentence_split_by_bold_tags_is_translated_as_one_sentence():
    html = "<div><b>Từ</b> Lotte Mart Quận 7 <b>đến</b> RMIT</div>"
    i18n.t_html(html, "en")
    i18n.flush_pending("en", translate_fn=lambda items, d: [x.replace("Từ", "From").replace("đến", "to") for x in items])
    assert i18n.t_html(html, "en") == "<div>From Lotte Mart Quận 7 to RMIT</div>"


def test_plotly_figure_is_translated_on_a_copy():
    import plotly.graph_objects as go

    fig = go.Figure(go.Scatter(x=[1], y=[1], name="Mưa vừa"))
    fig.update_layout(title="Thời tiết", xaxis_title="Phương tiện")
    out = i18n.translate_figure(fig, "en")
    assert out.layout.title.text == "Weather" and out.layout.xaxis.title.text == "Vehicle"
    assert out.data[0].name == "Moderate rain"
    assert fig.layout.title.text == "Thời tiết"  # hình gốc (có thể đang được cache) không bị sửa


def test_wrappers_translate_labels_but_not_language_picker(monkeypatch):
    seen = {}

    def fake_selectbox(label, options=None, format_func=str, key=None, help=None, **_):
        seen[key] = (label, [format_func(o) for o in options], help)

    monkeypatch.setattr(i18n, "current_lang", lambda: "ko")
    wrapped = i18n._wrap_label(fake_selectbox)
    wrapped("Phương tiện", options=["a"], format_func=lambda o: "🛵 Xe ga", key="veh", help="Thời tiết")
    wrapped("Ngôn ngữ", options=["vi"], format_func=lambda o: "🇻🇳 Tiếng Việt (Gốc)", key="ui_lang")
    assert seen["veh"] == ("이동 수단", ["🛵 스쿠터"], "날씨")
    assert seen["ui_lang"] == ("Ngôn ngữ", ["🇻🇳 Tiếng Việt (Gốc)"], None)


def test_app_installs_translation_and_nav_css_is_equal_width():
    root = Path(__file__).resolve().parents[1]
    app_src = (root / "app.py").read_text(encoding="utf-8")
    assert "install_ui_translation(st)" in app_src and "_finish_i18n_run(st)" in app_src
    css = (root / "assets" / "ui_v2.css").read_text(encoding="utf-8")
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in css


def test_english_static_dictionary_and_url_in_chat_html():
    # nhãn ngắn có sẵn bản dịch Anh, không cần Google
    assert i18n.t("Ngôn ngữ", "en") == "Language"
    assert i18n.t("Tìm đường: Lotte Mart Quận 7 ➔ ĐH Tôn Đức Thắng (ô tô, trời mưa nhỏ)", "en").startswith("Find route:")
    # đường link trong khung chat không được làm cả đoạn giữ nguyên tiếng Việt
    out = i18n.t_html('<div>Đường nào ngập? <a href="https://x.com/a">link</a></div>', "en")
    assert "Which roads are flooded?" in out and 'href="https://x.com/a"' in out


def test_only_vi_and_en_offered_in_selector():
    import re
    src = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert re.search(r'for k in \("vi", "en"\) if k in SUPPORTED_LANGUAGES', src)


def test_untouched_selectbox_is_refreshed_on_language_change(monkeypatch):
    """Ô sổ xuống chưa bị đụng tới vẫn phải đổi chữ ngay khi đổi ngôn ngữ (không đợi chuyển tab)."""
    import streamlit as st
    from src.ui import i18n

    state = {}
    monkeypatch.setattr(st, "session_state", state, raising=False)
    kwargs = {"key": "ui_x", "options": ["a", "b"], "index": 1}
    i18n._keep_choice_after_language_change(kwargs, (), "vi", "selectbox")  # lần đầu: chỉ ghi nhận ngôn ngữ
    assert "ui_x" not in state and kwargs["index"] == 1
    i18n._keep_choice_after_language_change(kwargs, (), "en", "selectbox")
    assert state["ui_x"] == "b" and "index" not in kwargs


def test_english_ui_covers_header_chat_reports_and_hydrology():
    from src.ui import i18n

    assert i18n.t("🌊 100 điểm ngập / 23.230 phân đoạn rủi ro · 1.361 đường", "en") == (
        "🌊 100 flood spots / 23.230 risk segments · 1.361 roads"
    )
    assert "3D terrain around the route" in i18n.t_html('<h3 class="chart-card-title">Địa hình 3D quanh tuyến</h3>', "en")
    assert i18n.t("Tuyến đã nhớ: Cầu Kênh Tẻ → ĐH RMIT.", "en") == "Saved route: Cầu Kênh Tẻ → ĐH RMIT."
    assert i18n.t("🌐 Bản dịch (🇺🇸 English)", "en") == "🌐 Translation (🇺🇸 English)"
    assert i18n.t("Xem số liệu và chỉ dẫn chi tiết", "en") == "View metrics and turn-by-turn directions"
    assert i18n.t("Nguồn mưa: Open-Meteo.", "en") == "Rain source: Open-Meteo."
    assert i18n.t("14 ngày trước · theo tên đường", "en") == "14 days ago · by street name"
    assert i18n.t("🗺️ Xem lộ trình trên Bản đồ 3D", "en") == "🗺️ View route on 3D Map"
    assert i18n.t("⛰️ Xem Mặt cắt cao độ tuyến", "en") == "⛰️ View route elevation profile"
    assert i18n.t("🌦️ Xem Dự báo 7 ngày · Toàn khu", "en") == "🌦️ View 7-day forecast · Whole area"
    assert "Nguyễn Hữu Thọ" in i18n.t("Đường Nguyễn Hữu Thọ có những điểm ngập lịch sử nào và nguyên nhân gì?", "en")
    assert i18n.t("Đường Nguyễn Hữu Thọ có những điểm ngập lịch sử nào và nguyên nhân gì?", "en").startswith("What historical flood spots")
    step_en = i18n.t(
        "1. 🏁 Chặng 1: Từ Chân Cầu Kênh Tẻ, đi thẳng theo Đường Nguyễn Hữu Thọ (750m – Qua đoạn trũng ngập) → Đến Lotte Mart Quận 7.",
        "en",
    )
    assert "Step 1: From Chân Cầu Kênh Tẻ, go straight on Đường Nguyễn Hữu Thọ" in step_en
    assert "Through low flood-prone section" in step_en
    md_route = i18n.t(
        "- **Tuyến đạt ngưỡng mô hình:** 750m, điểm rủi ro mô hình 37.0/100; trùng tuyến ngắn nhất, không cần đi vòng.",
        "en",
    )
    assert "Route within model threshold: 750m" in md_route and "no detour needed" in md_route
    same_en = i18n.t(
        "Từ Cầu Kênh Tẻ đến ĐH RMIT: tuyến ngắn nhất 2600 m cũng là tuyến ít rủi ro nhất, không cần đi vòng. Đây là ước lượng, không đảm bảo không ngập.",
        "en",
    )
    assert same_en.startswith("From Cầu Kênh Tẻ to ĐH RMIT: the shortest route (2600 m)")
    rain_en = i18n.t(
        "🌧️ Mưa 0.0 mm/giờ (không mưa) lúc 07:30 02/12 tại điểm giữa tuyến. Ước tính/dự báo mưa Open-Meteo: không ghi nhận mưa tại điểm mẫu, không phải đo tại mặt đường. Nguồn: Open-Meteo.",
        "en",
    )
    assert rain_en.startswith("🌧️ Rain 0.0 mm/h (no rain) at 07:30 02/12") and "Source: Open-Meteo." in rain_en


def test_tr_uses_offline_i18n_before_google_translate(monkeypatch):
    from src.ui import translate_service

    monkeypatch.setattr(
        translate_service,
        "_create_translator",
        lambda: (_ for _ in ()).throw(AssertionError("Không được gọi Google Translate cho nhãn đã có trong i18n")),
    )
    assert translate_service.tr("Báo ngập", dest_lang="en") == "Flood report"
    assert i18n.t("Bản đồ tình hình ngập", "en") == "Flood overview map"
    assert i18n.t("Cấp báo động: Báo động I", "en") == "Alert level: Alert I"
    assert i18n.t("Phân tích phản hồi cộng đồng (Hugging Face)", "en") == "Community report analysis (Hugging Face)"
    assert i18n.t("Đang mưa 0,3 mm/giờ, khi tìm đường app tính là Mưa nhỏ", "en") == (
        "Raining 0,3 mm/h; for routing the app counts this as Light rain"
    )


def test_clearance_legend_consensus_and_auth_panel_translate_cleanly():
    assert i18n.t("📐 Ngưỡng ngập (Xe ga · gầm 15 cm):", "en") == "📐 Flood threshold (Scooter · 15 cm clearance):"
    assert i18n.t("🟢 Khô ráo / An toàn", "en") == "🟢 Dry / Safe"
    assert i18n.t("🟡 Ngập dưới gầm xe (≤ 15 cm)", "en") == "🟡 Below clearance (≤ 15 cm)"
    assert i18n.t("🔴 Ngập vượt gầm xe (> 15 cm)", "en") == "🔴 Above clearance (> 15 cm)"
    consensus_en = i18n.t(
        "Một đoạn đường chỉ được xác nhận ngập khi có từ 3 người khác nhau báo trong 60 phút; "
        "báo cáo mới được tính nặng hơn báo cáo cũ.",
        "en",
    )
    assert "3 distinct people" in consensus_en
    assert i18n.t("📩 Gửi link đặt lại mật khẩu", "en") == "📩 Send password reset link"
    assert i18n.t("⚙️ Quản lý tài khoản", "en") == "⚙️ Account settings"


def test_phase2_quick_demo_and_explainer_translate_cleanly():
    assert i18n.t("🌊 Đang giữ triều giả lập 1.78 m khi đổi xe.", "en") == (
        "🌊 Keeping simulated tide 1.78 m when switching vehicles."
    )
    assert i18n.t("Dùng lại triều thực tế", "en") == "Use live tide again"
    route_title = i18n.t(
        "Tìm đường: Lotte Mart Quận 7 ➔ ĐH Tôn Đức Thắng (xe tay ga, trời mưa lớn (kèm triều cường Phú An 1.78m))",
        "en",
    )
    assert route_title == (
        "Find route: Lotte Mart Quận 7 → ĐH Tôn Đức Thắng "
        "(scooter, heavy rain (with Phu An high tide 1.78 m))"
    )
    formula = i18n.t(
        "Mưa lớn (hệ số 2): mỗi đoạn lấy độ trũng của mặt đường × 0,25 × 2; "
        "triều Phú An 1,78 m, cao hơn mức 1,35 m nên cộng thêm khoảng 22 cm nước.",
        "en",
    )
    assert formula.startswith("Heavy rain (factor 2):") and "about 22 cm of tidal water is added" in formula
    warn = i18n.t(
        "⚠️ [CẢNH BÁO RỦI RO CAO] Mưa rất to có thể gây ngập cục bộ trên hầu hết các tuyến đường. "
        "Triều cường đang ở mức cao (1.78 m, từ báo động II trở lên), nguy cơ ngập sâu tại các đoạn đường ven kênh.",
        "en",
    )
    assert warn.startswith("⚠️ [HIGH RISK WARNING]") and "alert level II or above" in warn
