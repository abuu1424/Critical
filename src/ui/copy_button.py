"""Nút sao chép chữ vào bộ nhớ tạm (clipboard) ngay trên trình duyệt (phần việc của Lâm).

Trước đây nút "Sao chép link" chỉ hiện thông báo và một ô chứa link, người dùng phải tự bôi đen để chép.
Trình duyệt chỉ cho ghi clipboard ngay trong lúc người dùng bấm, nên việc chép phải làm bằng JavaScript
(component v2), không chờ Python chạy lại. Không thêm thư viện.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import streamlit as st

from src.ui.i18n import current_lang, t

_JS = r"""
export default function({ parentElement, data }) {
  const btn = parentElement.querySelector('button[data-copy]');
  if (!btn) return;
  btn.dataset.text = data.text;
  const label = btn.querySelector('span');
  if (btn.dataset.state !== 'done') label.textContent = data.label;
  btn.setAttribute('aria-label', data.label);
  if (btn.dataset.bound === '1') return;
  btn.dataset.bound = '1';
  const fallback = (text) => {
    const area = document.createElement('textarea');
    area.value = text; area.setAttribute('readonly', '');
    area.style.position = 'fixed'; area.style.opacity = '0';
    document.body.appendChild(area); area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
    area.remove();
    return ok;
  };
  btn.addEventListener('click', async () => {
    const text = btn.dataset.text || '';
    let ok = false;
    try { await navigator.clipboard.writeText(text); ok = true; } catch (_) { ok = fallback(text); }
    btn.dataset.state = 'done';
    label.textContent = ok ? data.done : data.failed;
    btn.classList.toggle('ok', ok);
    clearTimeout(btn._timer);
    btn._timer = setTimeout(() => {
      btn.dataset.state = '';
      btn.classList.remove('ok');
      label.textContent = btn.getAttribute('aria-label');
    }, 2000);
  });
}
"""

_HTML = (
    '<button type="button" data-copy>'
    '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" '
    'd="M16 1H4a2 2 0 0 0-2 2v14h2V3h12V1zm3 4H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm0 '
    '16H8V7h11v14z"/></svg><span></span></button>'
)

_CSS = """
button[data-copy] {
  display: flex; align-items: center; justify-content: center; gap: .5rem;
  width: 100%; min-height: 2.5rem; padding: .25rem .75rem; margin: 0;
  background: var(--surface, #fff); color: var(--heading, #1B2430);
  border: 1px solid var(--border-color, #E3E0D8); border-radius: .5rem;
  font: inherit; font-size: .875rem; line-height: 1.6; cursor: pointer;
  transition: background-color .16s ease, border-color .16s ease, color .16s ease;
}
button[data-copy]:hover { border-color: var(--primary-text, #1F5F99); color: var(--primary-text, #1F5F99); }
button[data-copy]:focus-visible { outline: 2px solid var(--primary-text, #1F5F99); outline-offset: 2px; }
button[data-copy].ok { border-color: #5DB07E; color: #2F7A4D; }
@media (prefers-reduced-motion: reduce) { button[data-copy] { transition: none; } }
"""


@lru_cache(maxsize=1)
def _component() -> Any:
    """Đăng ký component một lần cho mỗi tiến trình Python."""
    return st.components.v2.component("floodaware.copy_button", html=_HTML, css=_CSS, js=_JS)


def copy_button(text: str, label: str, *, key: str) -> None:
    """Nút bấm là chép `text`; chữ trên nút đổi thành "Đã sao chép" trong 2 giây."""
    lang = current_lang()
    _component()(
        key=key,
        data={
            "text": text,
            "label": t(label, lang),
            "done": t("Đã sao chép", lang),
            "failed": t("Không chép được, hãy thử lại", lang),
        },
    )
