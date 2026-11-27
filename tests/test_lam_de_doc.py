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
