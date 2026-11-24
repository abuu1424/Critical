"""
src/ui/theme_mode.py
Chuyển đổi giao diện Sáng / Tối cho FloodAware.

- Trạng thái lưu ở `st.session_state["ui_dark_mode"]` và đồng bộ vào query param `?theme=dark`
  để giữ lựa chọn khi tải lại trang hoặc chia sẻ link.
- CSS giao diện tối nằm ở `assets/theme_dark.css` (bảng màu tham khảo GitHub Primer Dark + Tailwind Teal).
- `apply_plotly_theme()` đổi màu nền / chữ / lưới của biểu đồ Plotly theo giao diện hiện tại.
"""

from pathlib import Path
from typing import Any

import streamlit as st

DARK_MODE_KEY = "ui_dark_mode"
THEME_QUERY_PARAM = "theme"

_DARK_CSS_PATH = Path(__file__).resolve().parents[2] / "assets" / "theme_dark.css"

# Bảng màu biểu đồ (GitHub Primer Dark)
DARK_CHART_TEXT = "#E8ECEF"
DARK_CHART_MUTED = "#929CA6"
DARK_CHART_GRID = "#313A43"
DARK_CHART_SURFACE = "#15191E"


def init_theme_state() -> None:
    """Khởi tạo trạng thái giao diện từ query param `?theme=dark` (lần đầu của phiên)."""
    if DARK_MODE_KEY not in st.session_state:
        st.session_state[DARK_MODE_KEY] = st.query_params.get(THEME_QUERY_PARAM) == "dark"


def is_dark_mode() -> bool:
    """True khi người dùng đang chọn giao diện tối."""
    return bool(st.session_state.get(DARK_MODE_KEY, False))


def render_theme_toggle() -> None:
    """Vẽ công tắc Sáng/Tối và đồng bộ query param."""
    st.toggle("🌙 Chế độ tối", key=DARK_MODE_KEY, help="Chuyển giao diện sáng / tối")
    dark = is_dark_mode()
    current = st.query_params.get(THEME_QUERY_PARAM)
    if dark and current != "dark":
        st.query_params[THEME_QUERY_PARAM] = "dark"
    elif not dark and current is not None:
        del st.query_params[THEME_QUERY_PARAM]


def load_dark_css_text() -> str:
    """Đọc nội dung `assets/theme_dark.css` (chuỗi rỗng nếu không có file)."""
    if _DARK_CSS_PATH.exists():
        return _DARK_CSS_PATH.read_text(encoding="utf-8")
    return ""


def inject_dark_theme_css() -> None:
    """Nhúng CSS giao diện tối khi đang bật chế độ tối (gọi SAU khi nhúng theme.css)."""
    if not is_dark_mode():
        return
    css_text = load_dark_css_text()
    if css_text:
        st.markdown(f"<style>\n{css_text}\n</style>", unsafe_allow_html=True)


def apply_plotly_theme(fig: Any) -> Any:
    """Áp màu giao diện tối lên figure Plotly (giữ nguyên figure khi đang ở giao diện sáng)."""
    if not is_dark_mode():
        return fig

    import plotly.graph_objects as go

    fig = go.Figure(fig)  # bản sao: không làm đổi figure gốc (có thể được dùng lại ở giao diện sáng)
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=DARK_CHART_TEXT),
        legend=dict(font=dict(color=DARK_CHART_TEXT), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="#262D35", font=dict(color=DARK_CHART_TEXT)),
    )
    axis_style = dict(
        gridcolor=DARK_CHART_GRID,
        zerolinecolor=DARK_CHART_GRID,
        linecolor=DARK_CHART_GRID,
        tickfont=dict(color=DARK_CHART_MUTED),
    )
    fig.update_xaxes(**axis_style)
    fig.update_yaxes(**axis_style)
    fig.update_xaxes(title_font=dict(color=DARK_CHART_MUTED))
    fig.update_yaxes(title_font=dict(color=DARK_CHART_MUTED))

    scene_axis = dict(
        backgroundcolor=DARK_CHART_SURFACE,
        gridcolor=DARK_CHART_GRID,
        zerolinecolor=DARK_CHART_GRID,
        linecolor=DARK_CHART_GRID,
        tickfont=dict(color=DARK_CHART_MUTED),
        title=dict(font=dict(color=DARK_CHART_MUTED)),
    )
    fig.update_scenes(
        bgcolor=DARK_CHART_SURFACE,
        xaxis=scene_axis,
        yaxis=scene_axis,
        zaxis=scene_axis,
    )
    return fig


def themed_plotly_chart(fig: Any, **kwargs: Any) -> None:
    """`st.plotly_chart` có áp màu theo giao diện Sáng/Tối hiện tại."""
    st.plotly_chart(apply_plotly_theme(fig), **kwargs)
