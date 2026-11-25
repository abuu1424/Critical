"""Ô nhập có gợi ý khi đang gõ (streamlit-searchbox) và quay về ô cũ khi thiếu thư viện."""

import inspect

import app as _app_module  # noqa: F401  (đảm bảo app import được với searchbox)
from src.ui import address_searchbox as sb


def test_suggestions_no_accent_and_house_number():
    opts = sb.suggestion_options("15 tran xuan")
    assert opts and opts[0][1].startswith("15 Đường Trần Xuân Soạn")
    assert all(" · " in label for label, _ in opts)


def test_suggestions_landmark_label_is_short():
    label, value = sb.suggestion_options("ton duc")[0]
    assert value == "ĐH Tôn Đức Thắng" and label.endswith("· Quận 7")


def test_empty_query_gives_popular_places():
    assert len(sb.suggestion_options("")) >= 3


def test_district_extraction():
    assert sb._district_of("19 Nguyễn Hữu Thọ, P. Tân Phong, Quận 7") == "Quận 7"
    assert sb._district_of("Huyện Nhà Bè, TP. Hồ Chí Minh") == "Huyện Nhà Bè"


def test_reset_searchbox_clears_state(monkeypatch):
    state = {"sb_origin": {"result": "x"}, "sb_dest": {"result": "y"}}
    monkeypatch.setattr(sb.st, "session_state", state)
    sb.reset_searchbox("ui_origin_field")
    assert "sb_origin" not in state and "sb_dest" in state


def test_app_falls_back_to_text_input_and_syncs_searchbox():
    from src.ui import map_page  # tab Bản đồ (ô Điểm đi/đến) nằm ở map_page.py từ khi gộp với app.py

    src = inspect.getsource(_app_module) + inspect.getsource(map_page)
    assert "if HAS_SEARCHBOX:" in src and 'key="ui_origin_field"' in src and 'key="ui_dest_field"' in src
    assert "reset_searchbox(widget_key)" in src


def test_inner_clear_x_wipes_text_instead_of_resetting_to_current_value():
    src = inspect.getsource(sb.render_address_searchbox)
    assert "reset_function=_on_clear" in src
    assert 'st.session_state[state_key] = ""' in src and "st.session_state.pop(sb_key, None)" in src
