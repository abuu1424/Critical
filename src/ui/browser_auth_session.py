"""Giữ phiên đăng nhập Firebase qua F5 bằng `localStorage` (chỉ lưu refreshToken, không bao giờ lưu mật khẩu)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, Optional

import streamlit as st

STORAGE_KEY = "floodaware:auth-session:v1"
MAX_AGE = timedelta(days=30)

_BRIDGE_JS = r"""
export default function({ parentElement, data, setStateValue }) {
  const marker = parentElement.querySelector('[data-auth-session]');
  if (!marker || marker.dataset.request === String(data.request_id)) return;
  marker.dataset.request = String(data.request_id);
  const key = 'floodaware:auth-session:v1';
  let session = null;
  let available = true;
  try {
    if (data.command === 'clear') {
      localStorage.removeItem(key);
    } else if (data.command === 'save' && data.session && data.session.refresh_token) {
      localStorage.setItem(key, JSON.stringify({
        refresh_token: String(data.session.refresh_token),
        email: data.session.email ? String(data.session.email) : '',
        display_name: data.session.display_name ? String(data.session.display_name) : '',
        local_id: data.session.local_id ? String(data.session.local_id) : '',
        is_anonymous: Boolean(data.session.is_anonymous),
        saved_at: Date.now(),
      }));
    }
    const raw = localStorage.getItem(key);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed.refresh_token === 'string' && parsed.refresh_token.length > 0 &&
          typeof parsed.saved_at === 'number' && parsed.saved_at <= Date.now() &&
          Date.now() - parsed.saved_at <= 30 * 24 * 60 * 60 * 1000) {
        session = parsed;
      } else {
        localStorage.removeItem(key);
      }
    }
  } catch (_) {
    available = false;
  }
  setStateValue('snapshot', { request_id: data.request_id, session, available });
}
"""


@lru_cache(maxsize=1)
def _component() -> Any:
    """Đăng ký component đọc/ghi phiên đăng nhập vào `localStorage` một lần mỗi process."""
    return st.components.v2.component(
        "floodaware.auth_session",
        html='<span data-auth-session hidden></span>',
        js=_BRIDGE_JS,
    )


def browser_auth_session(
    request_id: int,
    command: str = "read",
    session: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Đọc, lưu hoặc xóa phiên đăng nhập trình duyệt; an toàn khi chạy kiểm thử không có runtime."""
    try:
        result = _component()(
            key="floodaware-auth-session",
            data={"request_id": request_id, "command": command, "session": session},
        )
        snapshot = result.get("snapshot") if isinstance(result, dict) else None
        return snapshot if isinstance(snapshot, dict) else None
    except Exception:
        return None


def parse_saved_auth_session(
    value: Any,
    now: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Xác thực dữ liệu từ `localStorage`: loại bỏ dữ liệu hỏng, quá hạn (>30 ngày) hoặc quá dài."""
    if not isinstance(value, dict):
        return None
    refresh_token = value.get("refresh_token")
    timestamp = value.get("saved_at")
    if not (
        isinstance(refresh_token, str)
        and 8 <= len(refresh_token.strip()) <= 2048
        and isinstance(timestamp, (int, float))
        and not isinstance(timestamp, bool)
    ):
        return None
    try:
        saved_at = datetime.fromtimestamp(float(timestamp) / 1000.0, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None
    current = now or datetime.now(timezone.utc)
    if saved_at > current or (current - saved_at) > MAX_AGE:
        return None
    return {
        "refresh_token": refresh_token.strip(),
        "email": str(value.get("email") or "").strip()[:200],
        "display_name": str(value.get("display_name") or "").strip()[:120],
        "local_id": str(value.get("local_id") or "").strip()[:128],
        "is_anonymous": bool(value.get("is_anonymous", False)),
    }


def auth_session_to_store(user: Any) -> Optional[Dict[str, Any]]:
    """Chỉ trích `refreshToken` và thông tin hiển thị tối thiểu; tuyệt đối không lưu mật khẩu."""
    if not isinstance(user, dict):
        return None
    refresh_token = str(user.get("refreshToken") or user.get("refresh_token") or "").strip()
    if not refresh_token:
        return None
    return {
        "refresh_token": refresh_token,
        "email": str(user.get("email") or "").strip()[:200],
        "display_name": str(user.get("displayName") or user.get("display_name") or "").strip()[:120],
        "local_id": str(user.get("localId") or user.get("userId") or user.get("uid") or "").strip()[:128],
        "is_anonymous": bool(user.get("isAnonymous", False) or not user.get("email")),
    }
