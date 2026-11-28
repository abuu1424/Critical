"""Đợt sửa cho dễ đọc (27/11): thẻ tuyến, báo ngập, tab Thủy văn, nút sao chép (phần việc của Lâm)."""

import ast
import inspect
import re
from unittest import mock

import streamlit as st

from src.schemas.pipeline_schemas import ComputationResult, PathSegmentProfile, VehicleType
from src.ui import ai_report_page, hydrology_page, liquid_glass_theme, map_page, session_actions

A = [(10.7300, 106.7000), (10.7310, 106.7010), (10.7320, 106.7020)]
B = [(10.7300, 106.7000), (10.7290, 106.7030), (10.7320, 106.7020)]


def _comp(same: bool) -> ComputationResult:
    def path(kind, coords, length, risk, nodes):
        return PathSegmentProfile(path_type=kind, node_ids=nodes, coordinates=coords, total_length_m=length,
                                  average_risk_score=risk, max_sink_depth_m=0.05)
    return ComputationResult(
        shortest_path=path("shortest", A, 300.0, 0.85, [1, 2, 3]),
        flood_aware_path=path("flood_aware", A if same else B, 300.0 if same else 390.0, 0.85 if same else 0.1,
                              [1, 2, 3] if same else [1, 4, 3]),
        distance_overhead_m=0.0 if same else 90.0, distance_overhead_percent=0.0 if same else 30.0,
        risk_reduction_percent=0.0 if same else 88.0,
    )


def _card_html(comp, water=0.0) -> str:
    with mock.patch.object(st, "markdown") as md:
        liquid_glass_theme.render_route_results_cards(comp, VehicleType.SCOOTER, short_water_cm=water, safe_water_cm=water)
    return " ".join(str(a) for call in md.call_args_list for a in call.args)


def test_identical_routes_show_one_card_not_two():
    html = _card_html(_comp(same=True))
    assert html.count('class="route-compact-box') == 1
    assert "Tuyến đề xuất" in html and "Ngắn nhất" not in html
    assert "không cần đi vòng" in html


def test_different_routes_show_two_cards_with_one_suggested():
    html = _card_html(_comp(same=False), water=5.0)
    assert html.count('class="route-compact-box') == 2
    assert html.count('class="route-recommend-badge">Đề xuất<') == 1
    assert "Ít ngập nhất" in html and "(Giảm 88%)" in html


def test_card_separates_todays_water_from_flood_prone_score():
    """Trước đây "Gần như khô ráo" đứng cạnh "Điểm rủi ro mô hình: 85/100" nên đọc như mâu thuẫn."""
    text = re.sub(r"<[^>]+>", " ", _card_html(_comp(same=True)))
    assert "Dự kiến: gần như khô ráo" in text
    assert "Mức dễ ngập:" in text and "85/100" in text
    assert "Điểm rủi ro mô hình" not in text
    assert "🔴" not in text and "🟢" not in text and "★" not in text


def test_report_level_has_no_preselected_value():
    src = inspect.getsource(session_actions)
    assert '"selected_report_status": None' in src
    form = inspect.getsource(ai_report_page._render_feedback_submission)
    assert 'placeholder="Chọn mức nước"' in form
    assert "disabled=not (fb_target_road and sel_status)" in form
    assert '"Gửi báo cáo",' in form  # nhãn cố định, không còn "… tại " cụt chữ


def test_firebase_panel_hidden_when_not_configured(monkeypatch):
    class _Svc:
        def is_configured(self):
            return False
    monkeypatch.setattr(ai_report_page, "FirebaseCommunityService", _Svc)
    monkeypatch.setattr(ai_report_page.st, "session_state", {"firebase_user": None})
    calls = []
    monkeypatch.setattr(ai_report_page.st, "expander", lambda *a, **k: calls.append(a))
    ai_report_page._render_firebase_auth_and_sync_panel()
    assert calls == []


def _ui_strings(module) -> str:
    """Mọi chuỗi chữ trong module trừ docstring (docstring là ghi chú cho lập trình viên, người dùng không thấy)."""
    tree = ast.parse(inspect.getsource(module))
    docs = {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body
        and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
    }
    return "\n".join(n.value for n in ast.walk(tree)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs)


def test_no_course_or_dev_jargon_in_user_facing_titles():
    page_src = _ui_strings(ai_report_page) + _ui_strings(hydrology_page)
    for jargon in ("Lab 07", "(Crowdsourcing)", "Autocomplete):", "Timeline Mới nhất", "Hội thoại Đa Lượt",
                   "từ Agent", "Ngân hàng 42", "Khoảng Sáng Gầm Xe (C_v)", "Hệ số mưa (γ)", "γ = <span"):
        assert jargon not in page_src, jargon
    theme_src = _ui_strings(liquid_glass_theme)
    assert "Agent gợi ý hỏi thêm" not in theme_src and "Chuẩn hóa Toàn App" not in theme_src


def test_timeline_header_has_no_ms_badge_and_copies_for_real():
    src = inspect.getsource(map_page._render_turn_by_turn_timeline)
    assert " ms</span>" not in src
    assert 'copy_button(gmaps_url, "Sao chép link"' in src


# ---- câu trả lời tìm đường trong chat (src/ai: chỉ đổi cách trình bày, số liệu giữ nguyên)

def test_route_answer_rain_line_is_readable():
    from src.ai.response_generator import ResponseGenerator

    gen = ResponseGenerator(api_key=None)
    comp = _comp(same=False)
    decision = mock.MagicMock(branch="COMPUTE", warning_messages=[])
    rain = {
        "source": "Open-Meteo", "mm_per_hour": 0.4, "rain_level": "light",
        "label": "Ước tính/dự báo mưa Open-Meteo, không phải đo tại mặt đường",
        "latitude": 10.737, "longitude": 106.7, "valid_at": "2026-11-27T14:00:00+07:00",
        "fetched_at": "2026-11-27T14:08:04.400631+07:00", "source_url": "https://open-meteo.com/en/docs",
    }
    with mock.patch("src.ai.response_generator.generate_response_fallback", return_value="Tuyến."):
        answer = gen.generate(decision=decision, computation=comp, rain_context=rain, force_fallback=True)
    assert "Mưa 0.4 mm/giờ (mưa nhỏ) lúc 14:00 27/11 tại điểm giữa tuyến." in answer
    assert "Nguồn: Open-Meteo." in answer
    for raw in ("2026-11-27T", "(light)", "https://", "10.737", "truy xuất"):
        assert raw not in answer, raw


def test_route_answer_does_not_print_zero_detour_for_identical_routes():
    from src.ai.fallback_rules import generate_response_fallback

    decision = mock.MagicMock(warning_messages=[])
    decision.branch = __import__("src.schemas.pipeline_schemas", fromlist=["RouteBranch"]).RouteBranch.COMPUTE
    same = generate_response_fallback(decision, _comp(same=True), "A", "B")
    assert "trùng tuyến ngắn nhất, không cần đi vòng" in same
    assert "dài hơn 0m" not in same and "giảm điểm rủi ro 0.0%" not in same
    diff = generate_response_fallback(decision, _comp(same=False), "A", "B")
    assert "dài hơn 90m (30.0%)" in diff and "giảm điểm rủi ro 88.0%" in diff


# ---- điện thoại: tab 2×2 và tự cuộn tới bản đồ sau khi tìm đường

def test_phone_tabs_use_two_by_two_grid_on_one_line():
    from pathlib import Path

    css = Path(__file__).resolve().parents[1].joinpath("assets", "ui_v2.css").read_text(encoding="utf-8")
    block = css[css.index("@media (max-width: 520px)"):]
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in block
    assert "white-space: nowrap" in block and "flex-direction: row" in block


def test_route_search_scrolls_to_map_once_on_phones_only(monkeypatch):
    src = inspect.getsource(map_page.render_page_map)
    # cờ chỉ được đặt khi tìm đường xong (ngay sau _run_route_search, trước nhánh lỗi), rồi st.rerun();
    # sau đó được pop (chỉ cuộn một lần)
    flag = src.index("st.session_state[SCROLL_TO_MAP_FLAG] = True")
    assert src.rindex("_run_route_search(", 0, flag) < flag < src.index("except Exception", flag)
    assert src.index("st.rerun()", flag) < src.index("if st.session_state.get(ROUTE_ERROR_KEY)", flag)
    assert "st.session_state.pop(SCROLL_TO_MAP_FLAG, False)" in src
    js = map_page._SCROLL_TO_MAP_JS
    assert "w.innerWidth >= 768) return" in js            # máy tính không cuộn
    assert ".st-key-map_panel" in js and ".fa-header" in js  # chừa chỗ cho đầu trang được ghim
    assert "prefers-reduced-motion" in js
