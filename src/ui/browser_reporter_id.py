"""Lưu cứng một mã định danh trình duyệt ẩn danh trong `localStorage` để chống 1 người spam báo ngập."""

from __future__ import annotations

import re
import uuid
from functools import lru_cache
from typing import Any, Optional

import streamlit as st

STORAGE_KEY = "floodaware:reporter-id:v1"
_REPORTER_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")

_BRIDGE_JS = r"""
export default function({ parentElement, setStateValue }) {
  const marker = parentElement.querySelector('[data-reporter-id]');
  if (!marker || marker.dataset.initialized === '1') return;
  marker.dataset.initialized = '1';
  const key = 'floodaware:reporter-id:v1';
  let reporterId = null;
  let available = true;
  try {
    let existing = localStorage.getItem(key);
    if (!existing || !/^[a-zA-Z0-9_-]{8,64}$/.test(existing)) {
      const generated = (typeof crypto !== 'undefined' && crypto.randomUUID)
        ? crypto.randomUUID().replace(/-/g, '').slice(0, 16)
        : (Math.random().toString(36).slice(2) + Date.now().toString(36)).slice(0, 16);
      existing = generated;
      localStorage.setItem(key, existing);
    }
    reporterId = existing;
  } catch (_) {
    available = false;
  }
  setStateValue('snapshot', { reporter_id: reporterId, available });
}
"""


@lru_cache(maxsize=1)
def _component() -> Any:
    """Đăng ký bridge đọc/ghi `localStorage` cho mã người báo ngập một lần mỗi process."""
    return st.components.v2.component(
        "floodaware.reporter_id",
        html='<span data-reporter-id hidden></span>',
        js=_BRIDGE_JS,
    )


def browser_reporter_id() -> Optional[dict[str, Any]]:
    """Đọc hoặc khởi tạo mã định danh cố định trong `localStorage` của trình duyệt."""
    try:
        result = _component()(key="floodaware-reporter-id", data={})
        snapshot = result.get("snapshot") if isinstance(result, dict) else None
        return snapshot if isinstance(snapshot, dict) else None
    except Exception:
        return None


def parse_reporter_id(value: Any) -> Optional[str]:
    """Chỉ chấp nhận chuỗi ID an toàn từ trình duyệt (`[a-zA-Z0-9_-]{8,64}`)."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if _REPORTER_ID_RE.match(cleaned) else None


def resolve_reporter_id(
    state: Any,
    browser_snapshot: Optional[dict[str, Any]] = None,
) -> str:
    """Ưu tiên UID Firebase -> mã lưu cứng trong `localStorage` -> fallback theo phiên."""
    fb_user = state.get("firebase_user") if hasattr(state, "get") else None
    if isinstance(fb_user, dict):
        fb_ident = str(
            fb_user.get("localId") or fb_user.get("uid") or fb_user.get("email") or ""
        ).strip()
        if fb_ident:
            return f"fb:{fb_ident}"

    from_browser = parse_reporter_id((browser_snapshot or {}).get("reporter_id"))
    if from_browser:
        state["browser_reporter_id"] = from_browser
        return f"browser:{from_browser}"

    cached_browser = parse_reporter_id(state.get("browser_reporter_id") if hasattr(state, "get") else None)
    if cached_browser:
        return f"browser:{cached_browser}"

    session_id = parse_reporter_id(state.get("reporter_session_id") if hasattr(state, "get") else None)
    if not session_id:
        session_id = uuid.uuid4().hex[:16]
        state["reporter_session_id"] = session_id
    return f"session:{session_id}"
