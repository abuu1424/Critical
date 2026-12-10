"""
src/ui/theme_mode.py
Chuyển đổi giao diện Sáng / Tối cho FloodAware.

- Trạng thái lưu ở `st.session_state["ui_dark_mode"]` và đồng bộ vào query param `?theme=dark`
  để giữ lựa chọn khi tải lại trang hoặc chia sẻ link.
- Lần đầu mở trang (chưa có `?theme=`) mà máy đang để giao diện tối thì tự chuyển sang tối; người dùng tắt
  công tắc thì URL ghi `?theme=light` để không tự bật lại.
- CSS giao diện tối nằm ở `assets/theme_dark.css` (bảng màu tham khảo GitHub Primer Dark + Tailwind Teal).
- `apply_plotly_theme()` đổi màu nền / chữ / lưới của biểu đồ Plotly theo giao diện hiện tại.
"""

import html
from pathlib import Path
from typing import Any

import streamlit as st

from src.ui.embed import embed_hidden_script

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


USER_CHOICE_KEY = "ui_theme_user_set"

# Lần đầu mở trang (URL chưa có ?theme=): nếu máy đang để giao diện tối thì bấm hộ công tắc "Chế độ tối".
# (Khung iframe của Streamlit không được phép điều hướng trang cha, nên không đổi URL trực tiếp được.)
# sessionStorage đảm bảo chỉ bấm một lần mỗi tab; người dùng tắt công tắc thì URL ghi ?theme=light.
_AUTO_DARK_SCRIPT = """
<script>
(function() {
    try {
        const w = window.parent;
        if (new URL(w.location.href).searchParams.has('theme')) return;
        if (!(w.matchMedia && w.matchMedia('(prefers-color-scheme: dark)').matches)) return;
        if (w.sessionStorage.getItem('fa_auto_theme_done')) return;
        let tries = 0;
        const timer = setInterval(function() {
            tries += 1;
            const box = w.document.querySelector('.st-key-ui_dark_mode input[type="checkbox"]');
            if (box || tries > 40) clearInterval(timer);
            if (box && !box.checked) {
                w.sessionStorage.setItem('fa_auto_theme_done', '1');
                box.click();
            }
        }, 150);
    } catch (e) {}
})();
</script>
"""


def _mark_user_theme_choice() -> None:
    """Người dùng tự bấm công tắc: từ đó luôn ghi lựa chọn vào URL (kể cả ?theme=light)."""
    st.session_state[USER_CHOICE_KEY] = True


def render_theme_toggle() -> None:
    """Vẽ công tắc Sáng/Tối và đồng bộ query param."""
    st.toggle(
        "🌙 Chế độ tối",
        key=DARK_MODE_KEY,
        help="Chuyển giao diện sáng / tối",
        on_change=_mark_user_theme_choice,
    )
    dark = is_dark_mode()
    current = st.query_params.get(THEME_QUERY_PARAM)
    user_chose = bool(st.session_state.get(USER_CHOICE_KEY, False))
    if dark and current != "dark":
        st.query_params[THEME_QUERY_PARAM] = "dark"
    elif not dark and user_chose and current != "light":
        st.query_params[THEME_QUERY_PARAM] = "light"
    elif not dark and not user_chose and current not in (None, "light"):
        del st.query_params[THEME_QUERY_PARAM]

    if not dark and current is None and not user_chose:
        try:
            embed_hidden_script(_AUTO_DARK_SCRIPT, key="fa_hidden_js_theme")
        except Exception:  # noqa: BLE001 - không có JS thì chỉ mất tính năng tự theo máy
            pass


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


def _is_dark_hex(color: str) -> bool:
    """Màu xám/đen dạng #RGB/#RRGGBB (tối, ít sắc độ). Màu có sắc (đỏ cảnh báo...) giữ nguyên;
    màu khác dạng hex (rgba, tên màu) coi là không tối."""
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return False
    try:
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return False
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.4 and max(r, g, b) - min(r, g, b) < 0.25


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
    # Nhãn có nền trắng (đặt để chữ không đè lên đường) thành ô trắng chói trên nền tối: đổi sang nền tối.
    for ann in fig.layout.annotations or ():
        bg = str(ann.bgcolor or "").replace(" ", "").lower()
        if bg in ("#fff", "#ffffff", "white") or bg.startswith("rgba(255,255,255"):
            ann.bgcolor = "rgba(38,45,53,0.85)"
            # Chữ tối (đặt cho nền trắng) trên nền tối thì không đọc được, ô nhãn trông như bị trống.
            if _is_dark_hex(str(ann.font.color or "#000000")):
                ann.font.color = DARK_CHART_TEXT
            if str(ann.bordercolor or "").upper() == "#CFCAC0":
                ann.bordercolor = DARK_CHART_GRID
    return fig


def screen_reader_text(text: str) -> None:
    """Một dòng chữ chỉ dành cho trình đọc màn hình (CSS `.sr-only` ẩn khỏi mắt nhìn)."""
    st.markdown(f'<p class="sr-only">{html.escape(text)}</p>', unsafe_allow_html=True)


def themed_plotly_chart(fig: Any, alt: str = "", **kwargs: Any) -> None:
    """`st.plotly_chart` có áp màu theo giao diện Sáng/Tối hiện tại.

    `alt`: mô tả ngắn biểu đồ cho trình đọc màn hình (Plotly vẽ SVG nên không tự có mô tả).
    """
    if alt:
        screen_reader_text(alt)
    st.plotly_chart(apply_plotly_theme(fig), **kwargs)
