"""Nút Sign in | Log in góc trên phải, tự giữ phiên qua F5 và quản lý tài khoản Firebase."""

from __future__ import annotations

import html
import os
import re
from typing import Any, Callable, Dict, Optional

import streamlit as st

from src.database.firebase_service import FirebaseCommunityService
from src.ui.browser_auth_session import (
    auth_session_to_store,
    browser_auth_session,
    parse_saved_auth_session,
)


def format_auth_button_label(fb_user: Optional[Dict[str, Any]]) -> str:
    """Nhãn nút tài khoản ở góc trên phải: 'Sign in | Log in' hoặc tên ngắn kèm trạng thái xác minh."""
    if not isinstance(fb_user, dict) or not fb_user:
        return "Sign in | Log in"

    email = str(fb_user.get("email") or "").strip()
    display_name = str(fb_user.get("displayName") or fb_user.get("display_name") or "").strip()
    is_anon = bool(fb_user.get("isAnonymous", False)) or not email
    if display_name:
        short = display_name
    elif email:
        short = email.split("@", 1)[0]
    else:
        short = "Ẩn danh"

    if len(short) > 12:
        short = short[:11].rstrip() + "…"

    if is_anon:
        badge = "👤"
    elif fb_user.get("emailVerified"):
        badge = "✅"
    else:
        badge = "⚠️"
    return f"👤 {short} {badge}"


def queue_auth_storage_save(state: Any, user: Optional[Dict[str, Any]]) -> None:
    """Đặt lệnh lưu refreshToken sang lượt chạy trình duyệt để giữ đăng nhập qua F5."""
    payload = auth_session_to_store(user)
    if payload is None:
        return
    state["auth_storage_request_id"] = int(state.get("auth_storage_request_id", 0)) + 1
    state["auth_storage_command"] = "save"
    state["auth_storage_payload"] = payload
    state["auth_session_restore_attempted"] = True


def queue_auth_storage_clear(state: Any) -> None:
    """Đặt lệnh xóa phiên lưu trong `localStorage` khi người dùng đăng xuất hoặc xóa tài khoản."""
    state["auth_storage_request_id"] = int(state.get("auth_storage_request_id", 0)) + 1
    state["auth_storage_command"] = "clear"
    state["auth_storage_payload"] = None
    state["auth_session_restore_attempted"] = True


def sync_browser_auth_session(
    fb_svc: Optional[FirebaseCommunityService] = None,
    *,
    st_module: Any = st,
    bridge_fn: Callable[..., Optional[Dict[str, Any]]] = browser_auth_session,
) -> None:
    """Đồng bộ `localStorage` với `session_state['firebase_user']` và tự khôi phục phiên sau F5."""
    svc = fb_svc or FirebaseCommunityService()
    if not svc.is_configured():
        return
    state = st_module.session_state
    cmd = str(state.get("auth_storage_command") or "read")
    req_id = int(state.get("auth_storage_request_id") or 0)
    payload = state.get("auth_storage_payload")

    snapshot = bridge_fn(req_id, cmd, payload)
    if not isinstance(snapshot, dict):
        return
    state["auth_storage_checked"] = True

    if snapshot.get("request_id") == req_id and cmd in ("save", "clear"):
        state["auth_storage_command"] = "read"
        state["auth_storage_payload"] = None

    if state.get("firebase_user") is not None or state.get("auth_session_restore_attempted"):
        return
    if cmd == "clear" or os.environ.get("PYTHON_DOTENV_DISABLED") == "1":
        return

    saved = parse_saved_auth_session(snapshot.get("session"))
    if saved is None:
        return

    state["auth_session_restore_attempted"] = True
    rf_res = svc.refresh_session(saved["refresh_token"])
    if rf_res.get("ok") and isinstance(rf_res.get("user"), dict):
        restored = {
            "email": saved["email"],
            "displayName": saved["display_name"],
            "localId": saved["local_id"],
            "isAnonymous": saved["is_anonymous"],
            **rf_res["user"],
        }
        state["firebase_user"] = restored
        if restored.get("refreshToken") and restored["refreshToken"] != saved["refresh_token"]:
            queue_auth_storage_save(state, restored)
    else:
        queue_auth_storage_clear(state)


def _apply_authenticated_user(
    state: Any,
    user: Dict[str, Any],
    *,
    st_module: Any = st,
    toast_msg: str = "Đăng nhập thành công!",
    toast_icon: str = "✅",
) -> None:
    state["firebase_user"] = user
    state["firebase_google_login_url"] = None
    state["auth_welcome_popup_shown"] = True
    queue_auth_storage_save(state, user)
    st_module.toast(toast_msg, icon=toast_icon)
    st_module.rerun()


def is_authenticated_reporter(
    fb_user: Optional[Dict[str, Any]],
    *,
    allow_anonymous: bool = False,
) -> bool:
    """Xác nhận người dùng đã đăng nhập tài khoản thật hợp lệ trước khi cho phép gửi báo ngập."""
    if not isinstance(fb_user, dict) or not fb_user:
        return False
    uid = str(fb_user.get("localId") or fb_user.get("uid") or "").strip()
    token = str(fb_user.get("idToken") or fb_user.get("refreshToken") or "").strip()
    if not uid or not token:
        return False
    if not allow_anonymous:
        email = str(fb_user.get("email") or "").strip()
        if bool(fb_user.get("isAnonymous", False)) or not email:
            return False
    return True


def should_auto_open_auth_modal(
    state: Any,
    fb_user: Optional[Dict[str, Any]],
    *,
    is_configured: bool = True,
) -> bool:
    """Chỉ tự bật popup đăng nhập 1 lần sau khi đọc xong localStorage và chắc chắn chưa có phiên."""
    if not is_configured or fb_user:
        return False
    if not bool(state.get("auth_storage_checked", False)):
        return False
    if bool(state.get("auth_welcome_popup_shown", False)):
        return False
    return True


def build_avatar_initials(fb_user: Optional[Dict[str, Any]]) -> str:
    """Tạo 1–2 chữ cái viết tắt cho avatar từ tên hiển thị hoặc email."""
    if not isinstance(fb_user, dict) or not fb_user:
        return "?"
    email = str(fb_user.get("email") or "").strip()
    display_name = str(fb_user.get("displayName") or fb_user.get("display_name") or "").strip()
    is_anon = bool(fb_user.get("isAnonymous", False)) or not email
    if is_anon and not display_name:
        return "?"

    if display_name:
        words = [w for w in re.split(r"\s+", display_name) if w]
        if len(words) >= 2:
            return (words[0][0] + words[-1][0]).upper()
        if words:
            return words[0][:2].upper()

    local_part = email.split("@", 1)[0].strip()
    parts = [p for p in re.split(r"[._\-+]+", local_part) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return "?"


def auth_trigger_container_key(fb_user: Optional[Dict[str, Any]]) -> str:
    """Trả về container key theo trạng thái đăng nhập để CSS áp đúng màu pill & hiệu ứng."""
    if not isinstance(fb_user, dict) or not fb_user:
        return "ui_top_auth_guest"
    email = str(fb_user.get("email") or "").strip()
    is_anon = bool(fb_user.get("isAnonymous", False)) or not email
    if is_anon:
        return "ui_top_auth_anon"
    if fb_user.get("emailVerified"):
        return "ui_top_auth_verified"
    return "ui_top_auth_unverified"


def _render_guest_hero_banner() -> None:
    """Banner chào mừng dạng gradient trong modal khi chưa đăng nhập."""
    st.markdown(
        """
        <div class="fa-auth-hero">
            <div class="fa-auth-hero-badge">🌊 FloodAware Cloud</div>
            <div class="fa-auth-hero-title">Đăng nhập hoặc tạo tài khoản</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_profile_hero_card(fb_user: Dict[str, Any]) -> None:
    """Thẻ hồ sơ với avatar chữ cái đầu & chấm trạng thái pulse trong modal khi đã đăng nhập."""
    email_disp = str(fb_user.get("email") or "").strip()
    disp_name = str(fb_user.get("displayName") or fb_user.get("display_name") or "").strip()
    uid_disp = str(fb_user.get("localId") or fb_user.get("uid") or "").strip()
    is_anon = bool(fb_user.get("isAnonymous", False)) or not email_disp

    if disp_name:
        heading = disp_name
        subline = email_disp or "Phiên ẩn danh tạm thời"
    elif email_disp:
        heading = email_disp
        subline = "Tài khoản FloodAware"
    else:
        heading = "Phiên ẩn danh"
        subline = "Tài khoản tạm thời trên trình duyệt"

    if is_anon:
        dot_cls = "is-anon"
        status_chip = "👤 Ẩn danh"
    elif fb_user.get("emailVerified"):
        dot_cls = "is-verified"
        status_chip = "✅ Đã xác minh"
    else:
        dot_cls = "is-unverified"
        status_chip = "⚠️ Chờ xác minh"

    initials = html.escape(build_avatar_initials(fb_user))
    uid_short = html.escape(uid_disp[:10] + ("…" if len(uid_disp) > 10 else ""))

    st.markdown(
        f"""
        <div class="fa-auth-profile">
            <div class="fa-auth-avatar">
                <span>{initials}</span>
                <span class="fa-auth-status-dot {dot_cls}" aria-hidden="true"></span>
            </div>
            <div class="fa-auth-profile-meta">
                <div class="fa-auth-profile-name">{html.escape(heading)}</div>
                <div class="fa-auth-profile-email">{html.escape(subline)}</div>
                <div class="fa-auth-chips">
                    <span class="fa-auth-chip">UID: {uid_short}</span>
                    <span class="fa-auth-chip">✓ Tự giữ phiên</span>
                    <span class="fa-auth-chip">{html.escape(status_chip)}</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_auth_dialog_body(svc: FirebaseCommunityService, fb_user: Optional[Dict[str, Any]]) -> None:
    """Nội dung chính bên trong modal tài khoản FloodAware."""
    if not fb_user:
        _render_guest_hero_banner()
        tab_in, tab_up, tab_adv = st.tabs(["Log in", "Sign in", "Google"])
        with tab_in:
            in_email = st.text_input("Email", key="hdr_fb_login_email", placeholder="name@example.com")
            in_pass = st.text_input("Mật khẩu", type="password", key="hdr_fb_login_pass")
            if st.button("🔓 Đăng nhập", key="hdr_btn_fb_signin", type="primary", width="stretch"):
                res = svc.sign_in(in_email, in_pass)
                if res.get("ok"):
                    _apply_authenticated_user(st.session_state, res["user"], toast_msg="Đăng nhập thành công!")
                else:
                    st.error(f"Đăng nhập thất bại: {res.get('error')}")

            with st.expander("Quên mật khẩu?"):
                reset_email = st.text_input(
                    "Email đặt lại mật khẩu",
                    value=in_email,
                    key="hdr_fb_reset_email",
                    placeholder="name@example.com",
                )
                if st.button("📩 Gửi link đặt lại mật khẩu", key="hdr_btn_fb_reset", width="stretch"):
                    rs_res = svc.send_password_reset(reset_email)
                    if rs_res.get("ok"):
                        st.success("Đã gửi email đặt lại mật khẩu! Kiểm tra hộp thư (kể cả mục Spam).")
                    else:
                        st.error(str(rs_res.get("error")))

        with tab_up:
            up_email = st.text_input("Email đăng ký", key="hdr_fb_signup_email", placeholder="name@example.com")
            up_pass = st.text_input("Mật khẩu (>= 6 ký tự)", type="password", key="hdr_fb_signup_pass")
            send_verify = st.checkbox("Gửi email xác minh sau khi tạo", value=True, key="hdr_fb_send_verify_chk")
            if st.button("📝 Tạo tài khoản", key="hdr_btn_fb_signup", type="primary", width="stretch"):
                res = svc.sign_up(up_email, up_pass, send_verification=send_verify)
                if res.get("ok"):
                    msg = "Đăng ký thành công!"
                    if res.get("verification_sent"):
                        msg += " Đã gửi email xác minh tới hộp thư của bạn."
                    _apply_authenticated_user(st.session_state, res["user"], toast_msg=msg, toast_icon="📧")
                else:
                    st.error(f"Đăng ký thất bại: {res.get('error')}")

        with tab_adv:
            if st.button("🔵 Google Login", key="hdr_btn_fb_google_auto", type="primary", width="stretch"):
                res = svc.sign_in_with_google_browser_flow(timeout_s=60, open_browser=True)
                if res.get("ok"):
                    _apply_authenticated_user(
                        st.session_state, res["user"], toast_msg="Đăng nhập Google thành công!"
                    )
                else:
                    if res.get("login_url"):
                        st.session_state["firebase_google_login_url"] = res["login_url"]
                    st.error(f"Google Login lỗi: {res.get('error')}")

            if st.button("🔗 Tạo link Google OAuth thủ công", key="hdr_btn_fb_google_url", width="stretch"):
                url_res = svc.get_google_login_url()
                if url_res.get("ok"):
                    st.session_state["firebase_google_login_url"] = url_res["login_url"]
                else:
                    st.warning(str(url_res.get("error")))

            if st.session_state.get("firebase_google_login_url"):
                st.caption("Mở link sau để đăng nhập rồi dán Callback URL trả về:")
                st.code(st.session_state["firebase_google_login_url"], language=None)
                cb_url = st.text_input("Callback URL từ Google:", key="hdr_fb_google_cb_input")
                if st.button("✅ Xác nhận Callback URL", key="hdr_btn_fb_google_cb") and cb_url.strip():
                    cb_res = svc.sign_in_with_google_callback_url(cb_url)
                    if cb_res.get("ok"):
                        _apply_authenticated_user(
                            st.session_state, cb_res["user"], toast_msg="Đăng nhập Google thành công!"
                        )
                    else:
                        st.error(f"Lỗi xác thực Callback: {cb_res.get('error')}")

        st.markdown(
            '<div class="fa-auth-foot-note">🔒 Xác thực an toàn qua Firebase · Tự giữ phiên 30 ngày</div>',
            unsafe_allow_html=True,
        )
        if st.button("Để sau, xem bản đồ trước", key="hdr_btn_fb_skip_modal", width="stretch"):
            st.session_state["auth_welcome_popup_shown"] = True
            st.rerun()
        return

    email_disp = str(fb_user.get("email") or "").strip()
    disp_name = str(fb_user.get("displayName") or "").strip()
    is_anon = bool(fb_user.get("isAnonymous", False)) or not email_disp

    _render_profile_hero_card(fb_user)

    if is_anon:
        st.info("👤 Phiên ẩn danh tạm thời — bạn vẫn đồng bộ được báo cáo.")
    elif fb_user.get("emailVerified"):
        st.success("✅ Email đã xác minh")
    else:
        st.warning("⚠️ Email chưa xác minh — bạn vẫn đồng bộ được báo cáo, hãy mở hộp thư để xác minh.")
        v_c1, v_c2 = st.columns(2, gap="small")
        with v_c1:
            if st.button("📧 Gửi lại mail", key="hdr_btn_fb_resend_verify", width="stretch"):
                v_res = svc.send_verification_email(fb_user.get("idToken", ""))
                st.toast("Đã gửi email xác minh!" if v_res.get("ok") else str(v_res.get("error")))
        with v_c2:
            if st.button("🔍 Kiểm tra lại", key="hdr_btn_fb_check_verify", width="stretch"):
                info_res = svc.get_account_info(fb_user.get("idToken", ""))
                if info_res.get("ok"):
                    verified_now = bool(info_res.get("email_verified", False))
                    updated_user = {
                        **fb_user,
                        "emailVerified": verified_now,
                        "displayName": info_res.get("display_name") or fb_user.get("displayName", ""),
                    }
                    st.session_state["firebase_user"] = updated_user
                    queue_auth_storage_save(st.session_state, updated_user)
                    if verified_now:
                        st.toast("Email đã được xác minh! ✅", icon="✅")
                        st.rerun()
                    else:
                        st.info("Vẫn chưa xác minh email ⏳")
                else:
                    st.warning(str(info_res.get("error")))

    c1, c2, c3 = st.columns(3, gap="small")
    with c1:
        if st.button("☁️ Đồng bộ", key="hdr_btn_fb_sync_now", width="stretch"):
            fetch_res = svc.fetch_flood_reports(
                fb_user.get("idToken"),
                limit=20,
                refresh_token=fb_user.get("refreshToken"),
            )
            if fetch_res.get("refreshed_user"):
                merged = {**fb_user, **fetch_res["refreshed_user"]}
                st.session_state["firebase_user"] = merged
                queue_auth_storage_save(st.session_state, merged)
            if fetch_res.get("ok"):
                st.session_state["firebase_cloud_reports"] = fetch_res["reports"]
                st.toast(f"Đã tải {len(fetch_res['reports'])} báo cáo từ Cloud!", icon="☁️")
            else:
                st.warning(f"Chưa tải được: {fetch_res.get('error')}")
    with c2:
        if st.button("♻️ Làm mới", key="hdr_btn_fb_refresh", width="stretch"):
            rf_res = svc.refresh_session(fb_user.get("refreshToken", ""))
            if rf_res.get("ok"):
                merged = {**fb_user, **rf_res["user"]}
                st.session_state["firebase_user"] = merged
                queue_auth_storage_save(st.session_state, merged)
                st.toast("Đã làm mới phiên đăng nhập!", icon="♻️")
                st.rerun()
            else:
                st.warning(str(rf_res.get("error")))
    with c3:
        with st.container(key="fa_auth_logout_btn"):
            if st.button("🚪 Đăng xuất", key="hdr_btn_fb_logout", width="stretch"):
                st.session_state["firebase_user"] = None
                st.session_state["firebase_cloud_reports"] = []
                st.session_state["auth_welcome_popup_shown"] = True
                queue_auth_storage_clear(st.session_state)
                st.rerun()

    with st.expander("⚙️ Quản lý tài khoản"):
        new_disp = st.text_input("Tên hiển thị mới", value=disp_name, key="hdr_fb_new_display_name")
        if st.button("💾 Cập nhật tên", key="hdr_btn_fb_update_name", width="stretch") and new_disp.strip():
            up_res = svc.update_profile(fb_user.get("idToken", ""), new_disp)
            if up_res.get("ok"):
                updated = {**fb_user, "displayName": new_disp.strip()}
                st.session_state["firebase_user"] = updated
                queue_auth_storage_save(st.session_state, updated)
                st.toast("Đã cập nhật tên hiển thị!", icon="💾")
                st.rerun()
            else:
                st.warning(str(up_res.get("error")))

        if not is_anon:
            new_pw = st.text_input("Mật khẩu mới (>= 6 ký tự)", type="password", key="hdr_fb_new_password")
            if st.button("🔑 Đổi mật khẩu", key="hdr_btn_fb_change_pw", width="stretch") and len(new_pw) >= 6:
                pw_res = svc.change_password(fb_user.get("idToken", ""), new_pw)
                if pw_res.get("ok"):
                    pw_user = pw_res.get("user") if isinstance(pw_res.get("user"), dict) else {}
                    updated = {**fb_user, **pw_user}
                    st.session_state["firebase_user"] = updated
                    queue_auth_storage_save(st.session_state, updated)
                    st.toast("Đã đổi mật khẩu thành công!", icon="🔑")
                else:
                    st.warning(str(pw_res.get("error")))

        st.markdown('<div class="fa-auth-danger-note">Khu vực nguy hiểm: xóa vĩnh viễn tài khoản khỏi Firebase</div>', unsafe_allow_html=True)
        if st.checkbox("Tôi chắc chắn muốn xóa tài khoản này", key="hdr_fb_confirm_del"):
            if st.button("🗑️ Xóa tài khoản", key="hdr_btn_fb_delete_acct", width="stretch"):
                del_res = svc.delete_account(fb_user.get("idToken", ""))
                if del_res.get("ok"):
                    st.session_state["firebase_user"] = None
                    st.session_state["firebase_cloud_reports"] = []
                    st.session_state["auth_welcome_popup_shown"] = True
                    queue_auth_storage_clear(st.session_state)
                    st.toast("Đã xóa tài khoản khỏi Firebase!", icon="🗑️")
                    st.rerun()
                else:
                    st.warning(str(del_res.get("error")))


@st.dialog("Tài khoản FloodAware", width="small")
def _open_auth_dialog(svc: FirebaseCommunityService) -> None:
    """Modal căn giữa màn hình cho luồng Sign in / Log in và quản lý hồ sơ."""
    _render_auth_dialog_body(svc, st.session_state.get("firebase_user"))


def render_top_auth_control(fb_svc: Optional[FirebaseCommunityService] = None) -> FirebaseCommunityService:
    """Nút pill 'Sign in | Log in' (hoặc hồ sơ) góc trên phải; tự bật modal 1 lần khi chưa đăng nhập."""
    svc = fb_svc or FirebaseCommunityService()
    if not svc.is_configured():
        return svc

    sync_browser_auth_session(svc)
    fb_user = st.session_state.get("firebase_user")

    with st.container(key=auth_trigger_container_key(fb_user)):
        open_from_button = st.button(
            format_auth_button_label(fb_user),
            key="hdr_btn_open_auth_modal",
            width="stretch",
        )

    open_requested = bool(st.session_state.pop("auth_open_modal_requested", False))
    auto_open = should_auto_open_auth_modal(st.session_state, fb_user, is_configured=True)
    if open_from_button or open_requested or auto_open:
        st.session_state["auth_welcome_popup_shown"] = True
        _open_auth_dialog(svc)

    return svc
