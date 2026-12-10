"""Kiểm thử hoàn thiện đăng nhập Firebase: Sign in | Log in góc trên phải, tự giữ phiên F5, quên mật khẩu & auto-refresh."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from pathlib import Path

from src.database.firebase_service import FirebaseCommunityService
from src.ui.auth_panel import (
    auth_trigger_container_key,
    build_avatar_initials,
    format_auth_button_label,
    is_authenticated_reporter,
    queue_auth_storage_clear,
    queue_auth_storage_save,
    should_auto_open_auth_modal,
    sync_browser_auth_session,
)
from src.ui.browser_auth_session import auth_session_to_store, parse_saved_auth_session


class _DummyAuth:
    def __init__(self):
        self.reset_emails = []

    def send_password_reset_email(self, email):
        if "missing" in email:
            raise RuntimeError("EMAIL_NOT_FOUND")
        self.reset_emails.append(email)
        return {"email": email}

    def refresh(self, refresh_token):
        if refresh_token == "bad_refresh":
            raise RuntimeError("TOKEN_EXPIRED")
        return {"idToken": "fresh_tok", "refreshToken": "fresh_ref", "userId": "uid_123"}

    def get_account_info(self, id_token):
        return {
            "users": [
                {
                    "emailVerified": id_token == "fresh_tok",
                    "displayName": "Van Hai",
                    "email": "hai@example.com",
                }
            ]
        }


class _FlakyDB:
    def __init__(self):
        self.calls = 0

    def child(self, name):
        self.child_name = name
        return self

    def push(self, payload, token):
        self.calls += 1
        if token == "expired_tok":
            raise RuntimeError("401 TOKEN_EXPIRED")
        return {"name": "-N_new_report"}

    def get(self, token=None):
        self.calls += 1
        if token == "expired_tok":
            raise RuntimeError("401 TOKEN_EXPIRED")
        return SimpleNamespace(
            val=lambda: {
                "-N_new_report": {
                    "road_name": "Đường Nguyễn Thị Thập",
                    "reported_status": "shallow",
                    "water_depth_cm": 15.0,
                    "uid": "uid_123",
                    "reporter_email": "hai@example.com",
                    "timestamp": "2026-12-09 19:45:00",
                }
            }
        )


def _configured_svc(monkeypatch) -> FirebaseCommunityService:
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    svc = FirebaseCommunityService(
        config={
            "apiKey": "k",
            "authDomain": "p.firebaseapp.com",
            "databaseURL": "https://p.firebaseio.com",
            "projectId": "p",
        },
        google_client_secret={"client_id": "cid", "client_secret": "sec", "redirect_uris": ["http://localhost:8000/callback"]},
    )
    svc._app = object()
    svc._auth = _DummyAuth()
    svc._db = _FlakyDB()
    return svc


def test_format_auth_button_label_variants():
    assert format_auth_button_label(None) == "Sign in | Log in"
    assert format_auth_button_label({"email": "hai@gmail.com", "emailVerified": True}) == "👤 hai ✅"
    assert format_auth_button_label({"email": "hai@gmail.com", "emailVerified": False}) == "👤 hai ⚠️"
    assert format_auth_button_label({"displayName": "Nguyen Van Hai", "email": "h@x.com", "emailVerified": True}) == "👤 Nguyen Van… ✅"
    assert format_auth_button_label({"localId": "anon1", "isAnonymous": True}) == "👤 Ẩn danh 👤"


def test_build_avatar_initials_and_container_keys():
    assert build_avatar_initials(None) == "?"
    assert build_avatar_initials({"localId": "a1", "isAnonymous": True}) == "?"
    assert build_avatar_initials({"displayName": "Nguyen Van Hai", "email": "hai@x.com"}) == "NH"
    assert build_avatar_initials({"displayName": "Hai", "email": "hai@x.com"}) == "HA"
    assert build_avatar_initials({"email": "van.hai@gmail.com"}) == "VH"
    assert build_avatar_initials({"email": "hai@gmail.com"}) == "HA"

    assert auth_trigger_container_key(None) == "ui_top_auth_guest"
    assert auth_trigger_container_key({"localId": "a1", "isAnonymous": True}) == "ui_top_auth_anon"
    assert auth_trigger_container_key({"email": "h@x.com", "emailVerified": True}) == "ui_top_auth_verified"
    assert auth_trigger_container_key({"email": "h@x.com", "emailVerified": False}) == "ui_top_auth_unverified"


def test_auth_modal_and_theme_css_rules_present_and_balanced():
    root = Path(__file__).resolve().parents[1]
    light_css = (root / "assets" / "theme.css").read_text(encoding="utf-8")
    dark_css = (root / "assets" / "theme_dark.css").read_text(encoding="utf-8")

    assert light_css.count("{") == light_css.count("}")
    assert dark_css.count("{") == dark_css.count("}")

    for token in (
        ".st-key-ui_top_auth_guest",
        "faAuthShimmer",
        "faAuthModalIn",
        "faStatusPulse",
        ".fa-auth-hero",
        ".fa-auth-profile",
        ".fa-auth-report-gate",
        "prefers-reduced-motion",
    ):
        assert token in light_css

    for token in (
        ".st-key-ui_top_auth_guest",
        'div[data-testid="stDialog"]',
        ".fa-auth-profile",
        ".fa-auth-report-gate",
    ):
        assert token in dark_css


def test_is_authenticated_reporter_and_auto_open_rules():
    assert is_authenticated_reporter(None) is False
    assert is_authenticated_reporter({}) is False
    assert is_authenticated_reporter({"localId": "anon_1", "idToken": "tok", "isAnonymous": True}) is False
    assert is_authenticated_reporter({"localId": "anon_1", "idToken": "tok", "email": ""}) is False
    assert is_authenticated_reporter({"localId": "u1", "email": "hai@x.com"}) is False
    assert is_authenticated_reporter(
        {"localId": "u1", "email": "hai@x.com", "idToken": "tok_1", "emailVerified": False}
    ) is True
    assert is_authenticated_reporter(
        {"localId": "u1", "email": "hai@x.com", "refreshToken": "ref_1", "emailVerified": True}
    ) is True

    # Chưa đọc xong localStorage -> không bật popup tránh nháy khi F5
    assert should_auto_open_auth_modal({}, None, is_configured=True) is False
    # Đã đọc xong & chưa đăng nhập & chưa hiện lần nào -> bật đúng 1 lần
    assert should_auto_open_auth_modal({"auth_storage_checked": True}, None, is_configured=True) is True
    assert should_auto_open_auth_modal(
        {"auth_storage_checked": True, "auth_welcome_popup_shown": True}, None, is_configured=True
    ) is False
    # Đã khôi phục đăng nhập -> không bật popup
    assert should_auto_open_auth_modal(
        {"auth_storage_checked": True}, {"localId": "u1", "email": "h@x.com"}, is_configured=True
    ) is False
    assert should_auto_open_auth_modal({"auth_storage_checked": True}, None, is_configured=False) is False


def test_parse_and_store_auth_session_never_stores_password():
    stored = auth_session_to_store(
        {
            "idToken": "tok_abc",
            "refreshToken": "ref_secret_12345",
            "email": "hai@example.com",
            "displayName": "Van Hai",
            "localId": "uid_1",
            "password": "should_never_be_kept",
        }
    )
    assert stored is not None
    assert "password" not in stored
    assert "idToken" not in stored
    assert stored["refresh_token"] == "ref_secret_12345"

    now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    valid_raw = {**stored, "saved_at": (now - timedelta(days=5)).timestamp() * 1000}
    parsed = parse_saved_auth_session(valid_raw, now=now)
    assert parsed is not None and parsed["refresh_token"] == "ref_secret_12345"

    expired_raw = {**stored, "saved_at": (now - timedelta(days=31)).timestamp() * 1000}
    assert parse_saved_auth_session(expired_raw, now=now) is None
    assert parse_saved_auth_session({"refresh_token": "short", "saved_at": now.timestamp() * 1000}, now=now) is None


def test_sync_browser_auth_session_restores_across_f5_and_clears_bad_token(monkeypatch):
    svc = _configured_svc(monkeypatch)
    now_ms = datetime.now(timezone.utc).timestamp() * 1000

    fake_st = SimpleNamespace(
        session_state={
            "firebase_user": None,
            "auth_storage_request_id": 0,
            "auth_storage_command": "read",
            "auth_storage_payload": None,
            "auth_session_restore_attempted": False,
        }
    )

    def good_bridge(req_id, cmd, payload):
        return {
            "request_id": req_id,
            "session": {
                "refresh_token": "good_refresh_token_123",
                "email": "hai@example.com",
                "display_name": "Van Hai",
                "local_id": "uid_123",
                "is_anonymous": False,
                "saved_at": now_ms - 10_000,
            },
            "available": True,
        }

    sync_browser_auth_session(svc, st_module=fake_st, bridge_fn=good_bridge)
    assert fake_st.session_state["auth_storage_checked"] is True
    user = fake_st.session_state["firebase_user"]
    assert user is not None
    assert user["idToken"] == "fresh_tok"
    assert user["email"] == "hai@example.com"
    assert user["emailVerified"] is True
    assert fake_st.session_state["auth_storage_command"] == "save"

    # Token bị thu hồi -> xóa khỏi localStorage
    fake_st_bad = SimpleNamespace(
        session_state={
            "firebase_user": None,
            "auth_storage_request_id": 0,
            "auth_storage_command": "read",
            "auth_storage_payload": None,
            "auth_session_restore_attempted": False,
        }
    )

    def bad_bridge(req_id, cmd, payload):
        return {
            "request_id": req_id,
            "session": {"refresh_token": "bad_refresh", "saved_at": now_ms - 10_000},
            "available": True,
        }

    sync_browser_auth_session(svc, st_module=fake_st_bad, bridge_fn=bad_bridge)
    assert fake_st_bad.session_state["firebase_user"] is None
    assert fake_st_bad.session_state["auth_storage_command"] == "clear"

    # Test helper queue save/clear
    queue_auth_storage_save(fake_st_bad.session_state, {"refreshToken": "ref_new_12345", "email": "a@b.com"})
    assert fake_st_bad.session_state["auth_storage_command"] == "save"
    queue_auth_storage_clear(fake_st_bad.session_state)
    assert fake_st_bad.session_state["auth_storage_command"] == "clear"


def test_send_password_reset_auto_refresh_and_port_busy(monkeypatch):
    svc = _configured_svc(monkeypatch)
    assert svc.send_password_reset("hai@example.com") == {"ok": True}
    bad_reset = svc.send_password_reset("missing@example.com")
    assert bad_reset["ok"] is False and "Không tìm thấy tài khoản" in bad_reset["error"]
    assert svc.send_password_reset("bad")["ok"] is False

    # Tự động làm mới token khi push & fetch bị TOKEN_EXPIRED
    pushed = svc.push_flood_report(
        road_name="Đường Nguyễn Thị Thập",
        reported_status="shallow",
        water_depth_cm=15.0,
        user_session={"idToken": "expired_tok", "refreshToken": "ref_ok_123", "localId": "uid_123"},
    )
    assert pushed["ok"] is True
    assert pushed["refreshed_user"]["idToken"] == "fresh_tok"

    fetched = svc.fetch_flood_reports("expired_tok", limit=10, refresh_token="ref_ok_123")
    assert fetched["ok"] is True and len(fetched["reports"]) == 1
    assert fetched["refreshed_user"]["idToken"] == "fresh_tok"

    # Cổng Google OAuth bận -> trả thông báo lỗi thân thiện kèm login_url thủ công, không crash
    svc._auth.authenticate_login_with_google = lambda: "https://accounts.google.com/o/oauth2/auth?x=1"
    monkeypatch.setattr("src.database.firebase_service.HTTPServer", lambda *a, **k: (_ for _ in ()).throw(OSError("Address already in use")))
    g_busy = svc.sign_in_with_google_browser_flow(timeout_s=5, open_browser=False)
    assert g_busy["ok"] is False
    assert "Cổng 8000 đang bận" in g_busy["error"]
    assert g_busy["login_url"].startswith("https://accounts.google.com/")


def test_top_auth_control_renders_cleanly_in_streamlit_apptest(monkeypatch):
    from streamlit.testing.v1 import AppTest

    def _run_logged_out():
        import streamlit as st
        from src.ui.auth_panel import render_top_auth_control

        class _Svc:
            def is_configured(self):
                return True

        st.session_state.setdefault("firebase_user", None)
        render_top_auth_control(fb_svc=_Svc())

    at = AppTest.from_function(_run_logged_out)
    at.run()
    assert not at.exception
    trigger = at.button(key="hdr_btn_open_auth_modal")
    assert trigger.label == "Sign in | Log in"
    trigger.click().run()
    assert not at.exception
    assert any("Quên mật khẩu" in lbl.label for lbl in at.expander)
    assert any(b.label == "🔓 Đăng nhập" for b in at.button)
    assert any(b.label == "Để sau, xem bản đồ trước" for b in at.button)
    assert all("Ẩn danh" not in b.label for b in at.button)

    def _run_guest_auto_popup():
        import streamlit as st
        from src.ui.auth_panel import render_top_auth_control

        class _Svc:
            def is_configured(self):
                return True

        st.session_state["firebase_user"] = None
        st.session_state["auth_storage_checked"] = True
        st.session_state.setdefault("auth_welcome_popup_shown", False)
        render_top_auth_control(fb_svc=_Svc())

    at_auto = AppTest.from_function(_run_guest_auto_popup)
    at_auto.run()
    assert not at_auto.exception
    assert any(b.label == "🔓 Đăng nhập" for b in at_auto.button)
    assert any(b.label == "Để sau, xem bản đồ trước" for b in at_auto.button)
    assert at_auto.session_state["auth_welcome_popup_shown"] is True

    def _run_logged_in_unverified():
        import streamlit as st
        from src.ui.auth_panel import render_top_auth_control

        class _Svc:
            def is_configured(self):
                return True

        st.session_state["firebase_user"] = {
            "email": "hai@example.com",
            "localId": "uid_hai_1",
            "idToken": "tok_1",
            "refreshToken": "ref_1",
            "emailVerified": False,
        }
        st.session_state["auth_storage_checked"] = True
        render_top_auth_control(fb_svc=_Svc())

    at2 = AppTest.from_function(_run_logged_in_unverified)
    at2.run()
    assert not at2.exception
    assert all(b.label != "🔓 Đăng nhập" for b in at2.button)
    trigger2 = at2.button(key="hdr_btn_open_auth_modal")
    assert trigger2.label == "👤 hai ⚠️"
    trigger2.click().run()
    assert not at2.exception
    assert any("Email chưa xác minh" in w.value for w in at2.warning)
    assert any("Quản lý tài khoản" in ex.label for ex in at2.expander)


def test_tab2_report_form_requires_real_account_when_firebase_configured():
    from streamlit.testing.v1 import AppTest

    def _run_report_gate_logged_out():
        from types import SimpleNamespace
        import streamlit as st
        import src.ui.ai_report_page as arp

        class _Svc:
            def is_configured(self):
                return True

        arp.FirebaseCommunityService = _Svc
        st.session_state.setdefault("firebase_user", None)
        st.session_state.setdefault("report_road_input", "")
        st.session_state.setdefault("selected_report_status", None)
        orch = SimpleNamespace(db_manager=SimpleNamespace(get_recent_user_feedback=lambda limit=20: []))
        arp._render_feedback_submission(orch)

    at_locked = AppTest.from_function(_run_report_gate_logged_out)
    at_locked.run()
    assert not at_locked.exception
    btn_keys = [b.key for b in at_locked.button]
    assert "btn_open_auth_from_report" in btn_keys
    assert "btn_submit_flood_report" not in btn_keys

    def _run_report_gate_logged_in():
        from types import SimpleNamespace
        import streamlit as st
        import src.ui.ai_report_page as arp

        class _Svc:
            def is_configured(self):
                return True

        arp.FirebaseCommunityService = _Svc
        st.session_state["firebase_user"] = {
            "localId": "uid_hai_1",
            "email": "hai@example.com",
            "idToken": "tok_1",
            "emailVerified": False,
        }
        st.session_state.setdefault("report_road_input", "")
        st.session_state.setdefault("selected_report_status", None)
        orch = SimpleNamespace(db_manager=SimpleNamespace(get_recent_user_feedback=lambda limit=20: []))
        arp._render_feedback_submission(orch)

    at_unlocked = AppTest.from_function(_run_report_gate_logged_in)
    at_unlocked.run()
    assert not at_unlocked.exception
    btn_keys_ok = [b.key for b in at_unlocked.button]
    assert "btn_submit_flood_report" in btn_keys_ok
    assert "btn_open_auth_from_report" not in btn_keys_ok


def test_chat_submit_blocks_flood_report_when_unauthenticated(monkeypatch):
    from contextlib import nullcontext
    from src.ai.conversation_context import ChatKind
    from src.schemas.pipeline_schemas import ExtractedIntent
    from src.ui.session_actions import handle_user_chat_submit, init_session_state

    class _ConfiguredSvc:
        def is_configured(self):
            return True

    monkeypatch.setattr("src.database.firebase_service.FirebaseCommunityService", _ConfiguredSvc)

    fake_st = SimpleNamespace(session_state={}, spinner=lambda _t: nullcontext())
    init_session_state(st_module=fake_st)
    fake_st.session_state["firebase_user"] = None

    called = []

    def _fake_understand(text, ctx, **_kw):
        return SimpleNamespace(
            kind=ChatKind.REPORT,
            intent=ExtractedIntent(report_location="Đường Huỳnh Tấn Phát"),
            context=ctx,
            source="rule_based_fallback",
        )

    def _fake_process(**_kw):
        called.append(True)
        raise AssertionError("Không được ghi báo ngập khi chưa đăng nhập")

    handle_user_chat_submit(
        "Báo ngập đường Huỳnh Tấn Phát ngập 30cm",
        SimpleNamespace(),
        force_offline=True,
        st_module=fake_st,
        understand_fn=_fake_understand,
        process_chat_fn=_fake_process,
    )

    assert called == []
    assert fake_st.session_state["auth_open_modal_requested"] is True
    last_msg = fake_st.session_state["chat_messages"][-1]
    assert last_msg.branch_code == "AUTH_REQUIRED"
    assert "đăng nhập" in last_msg.content.lower()

