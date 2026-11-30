"""Nút "Vị trí của tôi": lấy GPS từ trình duyệt và điền vào ô Điểm xuất phát (phần việc của Lâm).

Trình duyệt hỏi quyền vị trí; tọa độ chỉ đi vào phiên làm việc này, không lưu lại.
Geolocation chỉ chạy trên HTTPS hoặc localhost; mở app qua http://<IP máy> thì trình duyệt sẽ từ chối.
Phần kiểm tra dữ liệu trả về (`location_from_payload`) không cần Streamlit nên kiểm thử được.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Optional, Tuple

import streamlit as st

from src.deterministic.coordinate_input import format_my_location
from src.deterministic.router import ALLOWED_BOUNDING_BOX
from src.ui.i18n import current_lang, t

_JS = r"""
export default function({ parentElement, data, setTriggerValue }) {
  const btn = parentElement.querySelector('button[data-my-location]');
  if (!btn) return;
  if (btn.dataset.busy !== '1') btn.querySelector('span').textContent = data.label;
  btn.title = data.help;
  if (btn.dataset.bound === '1') return;
  btn.dataset.bound = '1';
  btn.addEventListener('click', () => {
    if (!navigator.geolocation) { setTriggerValue('location', { error: 'unsupported' }); return; }
    const label = btn.querySelector('span').textContent;
    btn.dataset.busy = '1';
    btn.disabled = true;
    btn.querySelector('span').textContent = data.busy;
    const done = (value) => {
      btn.dataset.busy = '0';
      btn.disabled = false;
      btn.querySelector('span').textContent = label;
      setTriggerValue('location', value);
    };
    navigator.geolocation.getCurrentPosition(
      (p) => done({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }),
      (e) => done({ error: e.code === 1 ? 'denied' : (e.code === 3 ? 'timeout' : 'unavailable') }),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  });
}
"""

_HTML = (
    '<button type="button" data-my-location>'
    '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" '
    'd="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zm8.94 3A8.99 8.99 0 0 0 13 3.06V1h-2v2.06A8.99 8.99 0 0 0 '
    '3.06 11H1v2h2.06A8.99 8.99 0 0 0 11 20.94V23h2v-2.06A8.99 8.99 0 0 0 20.94 13H23v-2h-2.06zM12 19a7 7 0 1 1 '
    '0-14 7 7 0 0 1 0 14z"/></svg><span></span></button>'
)

_CSS = """
button[data-my-location] {
  display: inline-flex; align-items: center; gap: .35rem;
  background: transparent; border: 0; padding: .15rem .1rem; margin: 0;
  color: var(--primary-text, var(--st-primary-color)); font: inherit; font-size: .875rem; cursor: pointer;
}
button[data-my-location]:hover:not(:disabled) { text-decoration: underline; }
button[data-my-location]:focus-visible { outline: 2px solid var(--primary-text, var(--st-primary-color)); outline-offset: 2px; border-radius: 4px; }
button[data-my-location]:disabled { opacity: .65; cursor: progress; }
"""

# Mã lỗi từ trình duyệt → câu báo cho người dùng
ERROR_MESSAGES = {
    "denied": "Trình duyệt chưa cho phép lấy vị trí. Hãy bật quyền vị trí cho trang này (app cần chạy trên HTTPS hoặc localhost).",
    "timeout": "Lấy vị trí quá lâu. Hãy thử lại ở nơi thoáng hoặc bật GPS.",
    "unavailable": "Thiết bị chưa xác định được vị trí. Hãy bật GPS hoặc định vị rồi thử lại.",
    "unsupported": "Trình duyệt này không hỗ trợ lấy vị trí.",
    "invalid": "Vị trí trả về không hợp lệ. Hãy thử lại.",
    "outside": "Vị trí hiện tại của bạn nằm ngoài vùng có dữ liệu (Quận 7, Quận 8, Nhà Bè), nên chưa tìm đường từ đây được.",
}


def _tr(text: str) -> str:
    return t(text, current_lang())


def in_service_area(lat: float, lon: float) -> bool:
    """Cùng khung tọa độ với router: ngoài khung này router sẽ từ chối tìm đường."""
    box = ALLOWED_BOUNDING_BOX
    return box["min_lat"] <= lat <= box["max_lat"] and box["min_lon"] <= lon <= box["max_lon"]


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def coords_from_payload(payload: Any) -> Tuple[Optional[Tuple[float, float]], Optional[str]]:
    """((vĩ độ, kinh độ), mã lỗi). Đúng một trong hai khác None; payload rỗng thì cả hai None."""
    if not isinstance(payload, dict):
        return None, None
    error = payload.get("error")
    if error is not None:
        return None, error if error in ERROR_MESSAGES else "unavailable"
    lat, lon = _number(payload.get("lat")), _number(payload.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, "invalid"
    if not in_service_area(lat, lon):
        return None, "outside"
    return (lat, lon), None


def location_from_payload(payload: Any) -> Tuple[Optional[str], Optional[str]]:
    """(nhãn điền vào ô Điểm xuất phát, mã lỗi). Đúng một trong hai khác None; payload rỗng thì cả hai None."""
    coords, error = coords_from_payload(payload)
    return (format_my_location(*coords) if coords else None), error


def accuracy_note(payload: Any) -> str:
    """Ghi chú độ chính xác cho thông báo, ví dụ " (sai số khoảng 20 m)"."""
    accuracy = _number(payload.get("accuracy")) if isinstance(payload, dict) else None
    return f" ({_tr('sai số khoảng')} {accuracy:.0f} m)" if accuracy else ""


@lru_cache(maxsize=1)
def _component() -> Any:
    """Đăng ký component một lần cho mỗi tiến trình Python."""
    return st.components.v2.component("floodaware.my_location", html=_HTML, css=_CSS, js=_JS)


def render_my_location_button(
    key: str = "floodaware-my-location",
    label: str = "Dùng vị trí của tôi",
    help_text: str = "Lấy vị trí hiện tại từ trình duyệt làm Điểm xuất phát",
) -> Optional[dict]:
    """Vẽ nút; trả về dữ liệu vị trí ở đúng lượt chạy ngay sau khi người dùng bấm, các lượt khác trả None."""
    result = _component()(
        key=key,
        data={
            "label": _tr(label),
            "busy": _tr("Đang lấy vị trí..."),
            "help": _tr(help_text),
        },
        on_location_change=lambda: None,
    )
    payload = getattr(result, "location", None)
    return payload if isinstance(payload, dict) else None
