"""Kiểm thử chuyển đổi giao diện Sáng / Tối (src/ui/theme_mode.py, assets/theme_dark.css)."""

import plotly.graph_objects as go
import pytest
import streamlit as st

from src.ui import theme_mode


@pytest.fixture(autouse=True)
def _reset_state():
    st.session_state.pop(theme_mode.DARK_MODE_KEY, None)
    yield
    st.session_state.pop(theme_mode.DARK_MODE_KEY, None)


def test_dark_css_file_defines_palette_and_scopes_overrides():
    css = theme_mode.load_dark_css_text()
    assert css, "assets/theme_dark.css không được rỗng"
    for token in ("--bg-main: #15191E", "--surface: #1D2329", "--border-color: #313A43", "--heading: #E8ECEF"):
        assert token in css
    assert css.count("{") == css.count("}"), "CSS tối bị lệch ngoặc"


def test_default_is_light_and_plotly_figure_untouched():
    assert theme_mode.is_dark_mode() is False
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2]))
    fig.update_layout(paper_bgcolor="#FFFFFF")
    out = theme_mode.apply_plotly_theme(fig)
    assert out.layout.paper_bgcolor == "#FFFFFF"


def test_dark_mode_recolors_plotly_figure():
    st.session_state[theme_mode.DARK_MODE_KEY] = True
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2]))
    fig.update_layout(paper_bgcolor="#FFFFFF", plot_bgcolor="#F8FAFC")
    out = theme_mode.apply_plotly_theme(fig)
    assert out.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert out.layout.font.color == theme_mode.DARK_CHART_TEXT
    assert out.layout.xaxis.gridcolor == theme_mode.DARK_CHART_GRID


def test_dark_mode_recolors_3d_scene():
    st.session_state[theme_mode.DARK_MODE_KEY] = True
    fig = go.Figure(go.Surface(z=[[1, 2], [3, 4]]))
    out = theme_mode.apply_plotly_theme(fig)
    assert out.layout.scene.bgcolor == theme_mode.DARK_CHART_SURFACE


def test_map_ai_bubble_is_a_narrow_vertical_column():
    """Khung "Hỏi trợ lý" ở Tab 1 phải là cột dọc hẹp, không trải ngang che bản đồ."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    css = (root / "assets" / "ui_v2.css").read_text(encoding="utf-8")
    assert '[data-testid="stPopoverBody"]:has(.fab-marker)' in css
    assert "width: 344px !important" in css
    assert "max-height: min(600px" in css
    ui_files = [root / "app.py", root / "src" / "ui" / "map_page.py", root / "src" / "ui" / "ai_report_page.py"]
    app_src = "\n".join(p.read_text(encoding="utf-8") for p in ui_files)
    assert 'class="fab-marker"' in app_src
    # Tab 2 (trợ lý AI) giữ nguyên tỉ lệ cột cũ
    assert 'st.columns([1.35, 1.05], gap="medium")' in app_src
