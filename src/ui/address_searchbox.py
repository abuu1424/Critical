"""Ô nhập Điểm đi / Điểm đến có gợi ý ngay khi gõ (kiểu Google Maps).

`st.text_input` chỉ gửi chữ về máy chủ khi bấm Enter, nên trước đây gợi ý chỉ hiện sau Enter. Ở đây dùng
component `streamlit-searchbox`: mỗi lần ngừng gõ ~0,2 giây, chữ được gửi đi, `AddressAutocompleteService.suggest`
(không phân biệt dấu, hiểu số nhà, tên viết tắt) trả về danh sách gợi ý hiện ngay dưới ô.

Nếu máy chưa cài `streamlit-searchbox`, `HAS_SEARCHBOX` là False và app dùng lại ô nhập cũ.
"""

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.ui.i18n import t
import streamlit as st

from src.ui.address_autocomplete import get_autocomplete_service

try:  # thư viện tùy chọn
    from streamlit_searchbox import st_searchbox

    HAS_SEARCHBOX = True
except Exception:  # pragma: no cover - chỉ chạy khi thiếu thư viện
    st_searchbox = None
    HAS_SEARCHBOX = False

SEARCHBOX_KEYS = {"ui_origin_field": "sb_origin", "ui_dest_field": "sb_dest"}
MAX_SUGGESTIONS = 7


_DISTRICT_RE = re.compile(r"(Quận\s*\d+|Huyện\s+Nhà\s+Bè|Nhà\s+Bè)", re.IGNORECASE)


def _district_of(secondary: str) -> str:
    """Chỉ giữ tên quận cho dòng gợi ý ngắn gọn (địa chỉ đầy đủ làm ô bị xuống nhiều dòng)."""
    found = _DISTRICT_RE.findall(secondary or "")
    if found:
        return found[-1]
    return (secondary or "").split(", TP.")[0][:28]


def suggestion_options(query: str, limit: int = MAX_SUGGESTIONS) -> List[Tuple[str, str]]:
    """(nhãn hiển thị, chữ điền vào ô) cho chuỗi đang gõ. Ô trống: các địa điểm phổ biến."""
    svc = get_autocomplete_service()
    out: List[Tuple[str, str]] = []
    seen = set()
    for sug in svc.suggest(query or "", limit=limit):
        value = sug.display_text
        if value in seen:
            continue
        seen.add(value)
        area = _district_of(sug.secondary_label)
        label = f"{sug.category_icon} {sug.primary_label}" + (f" · {area}" if area else "")
        out.append((label, value))
    cleaned_q = (query or "").strip()
    if not out and len(cleaned_q) >= 2:
        # Cho phép người dùng gửi nguyên địa chỉ tự gõ (ví dụ ngoài Q7/Q8/Nhà Bè) để hệ thống kiểm tra và từ chối rõ ràng.
        out.append((f"🔎 Tìm theo địa chỉ đã nhập: {cleaned_q}", cleaned_q))
    return out


def _style(dark: bool) -> Dict[str, Any]:
    if dark:
        bg, fg, muted, border, hl = "#1B2430", "#E3E0D8", "#8C939C", "#3A4350", "#143D63"
    else:
        bg, fg, muted, border, hl = "#FFFFFF", "#1B2430", "#5B6573", "#CFCAC0", "#E3EDF6"
    return {
        "wrapper": {"backgroundColor": bg},
        "clear": {"width": 18, "height": 18, "stroke": muted, "fill": muted},
        "dropdown": {"rotate": True, "width": 18, "height": 18, "fill": muted},
        "searchbox": {
            "control": {"backgroundColor": bg, "borderColor": border, "borderRadius": 10, "minHeight": 40, "fontSize": 15},
            "input": {"color": fg, "fontSize": 15},
            "singleValue": {"color": fg, "fontSize": 15, "whiteSpace": "nowrap", "overflow": "hidden", "textOverflow": "ellipsis"},
            "placeholder": {"color": muted, "fontSize": 15, "whiteSpace": "nowrap", "overflow": "hidden", "textOverflow": "ellipsis"},
            "menuList": {"backgroundColor": bg, "fontSize": 14},
            "option": {"color": fg, "backgroundColor": bg, "highlightColor": hl},
        },
    }


def reset_searchbox(widget_key: str) -> None:
    """Xóa trạng thái của searchbox để lần vẽ sau nó hiện giá trị mới (dùng khi bấm ✕, ⇅, tuyến mẫu, danh bạ)."""
    sb_key = SEARCHBOX_KEYS.get(widget_key)
    if sb_key:
        st.session_state.pop(sb_key, None)


def render_address_searchbox(
    label: str,
    placeholder: str,
    widget_key: str,
    current_value: str,
    state_key: str,
    dark: bool = False,
    search_fn: Optional[Callable[[str], List[Tuple[str, str]]]] = None,
) -> str:
    """Vẽ ô có gợi ý; trả về chữ hiện tại của ô (chữ đang gõ hoặc gợi ý đã chọn)."""
    sb_key = SEARCHBOX_KEYS[widget_key]

    def _on_clear() -> None:
        # Dấu ✕ trong ô: thư viện mặc định "đặt lại về giá trị ban đầu" (chính là chữ đang có) nên không xóa được.
        # Xóa hẳn chữ trong app và bỏ trạng thái của ô để lần vẽ sau ô trống.
        st.session_state[state_key] = ""
        st.session_state.pop(sb_key, None)

    value = st_searchbox(
        search_fn or suggestion_options,
        placeholder=t(placeholder),
        label=None,  # nhãn vẽ bên ngoài để cùng phông chữ với app và nút ✕ không bị đẩy lệch
        default=current_value or None,
        default_searchterm=current_value or "",
        default_use_searchterm=True,
        default_options=None,
        edit_after_submit="disabled",
        debounce=60,
        key=sb_key,
        reset_function=_on_clear,
        style_overrides=_style(dark),
    )
    if value is None:
        return ""
    return str(value)
