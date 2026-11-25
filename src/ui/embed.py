"""Nhúng HTML/JS vào trang Streamlit (phần việc giao diện của Lâm).

Từ Streamlit 1.66, `st.components.v1.html` bị đánh dấu sẽ gỡ: log máy chủ in
"Please replace `st.components.v1.html` with `st.iframe`. ... will be removed after 2026-06-01".
requirements.txt cài Streamlit mới nhất, nên bản kế tiếp có thể làm hỏng bản đồ và bộ đếm số.
Mọi chỗ nhúng HTML đi qua hàm dưới đây: dùng `st.iframe` khi có, lùi về `components.html` nếu không.
"""

import streamlit as st

try:  # bản Streamlit cũ chưa có st.iframe
    import streamlit.components.v1 as _components
except ImportError:  # pragma: no cover
    _components = None

_HIDDEN_CSS = (
    "<style>.st-key-fa_hidden_js{position:absolute!important;width:1px!important;height:1px!important;"
    "overflow:hidden;opacity:0;pointer-events:none;margin:0!important;padding:0!important;}</style>"
)


def embed_html(html_text: str, height: int, scrolling: bool = False, alt: str = "") -> None:
    """Nhúng một trang HTML trong khung iframe cao `height` px.

    `alt` là mô tả ngắn cho trình đọc màn hình (Streamlit gắn vào khung); bỏ trống thì không truyền.
    """
    if hasattr(st, "iframe"):
        extra = {"alt": alt} if alt else {}
        st.iframe(html_text, height=max(1, int(height)), **extra)
    elif _components is not None:
        _components.html(html_text, height=int(height), scrolling=scrolling)


def embed_hidden_script(html_text: str, key: str = "fa_hidden_js") -> None:
    """Nhúng đoạn mã chạy ngầm (không chiếm chỗ). `st.iframe` không nhận chiều cao 0, nên đặt khung 1 px
    trong một khối có key rồi dùng CSS ẩn khối đó. Gọi nhiều lần trong một lượt chạy thì mỗi lần một `key`."""
    if hasattr(st, "iframe"):
        st.markdown(_HIDDEN_CSS.replace("fa_hidden_js", key), unsafe_allow_html=True)
        with st.container(key=key):
            st.iframe(html_text, height=1)
    elif _components is not None:
        _components.html(html_text, height=0)
