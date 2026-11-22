"""Kiểm thử offline toàn diện cho Firebase Auth / Realtime DB và Google Translate (Lab 07)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.database.firebase_service import (
    FirebaseCommunityService,
    load_firebase_config_from_env,
    load_google_oauth_config_from_env,
)
from src.ui import translate_service


class _FakeAuth:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def create_user_with_email_and_password(self, email: str, password: str) -> dict:
        self.calls.append(("signup", (email, password)))
        return {"email": email, "idToken": "tok_123", "refreshToken": "ref_123", "localId": "uid_1"}

    def send_email_verification(self, id_token: str) -> dict:
        self.calls.append(("verify", id_token))
        return {"email": "test@example.com"}

    def sign_in_with_email_and_password(self, email: str, password: str) -> dict:
        self.calls.append(("signin", (email, password)))
        return {"email": email, "idToken": "tok_456", "refreshToken": "ref_456", "localId": "uid_1"}

    def sign_in_anonymous(self) -> dict:
        self.calls.append(("anon", None))
        return {"idToken": "tok_anon", "refreshToken": "ref_anon", "localId": "uid_anon"}

    def get_account_info(self, id_token: str) -> dict:
        self.calls.append(("info", id_token))
        return {"users": [{"email": "test@example.com", "emailVerified": True, "displayName": "Hai"}]}

    def refresh(self, refresh_token: str) -> dict:
        self.calls.append(("refresh", refresh_token))
        return {"idToken": "tok_new", "refreshToken": "ref_new"}

    def update_profile(self, id_token: str, display_name: str, photo_url: str = "") -> dict:
        self.calls.append(("update", (id_token, display_name, photo_url)))
        return {"displayName": display_name}

    def change_password(self, id_token: str, new_password: str) -> dict:
        self.calls.append(("pw", (id_token, new_password)))
        return {"idToken": "tok_pw"}

    def delete_user_account(self, id_token: str) -> dict:
        self.calls.append(("delete", id_token))
        return {}

    def authenticate_login_with_google(self) -> str:
        self.calls.append(("google_url", None))
        return "https://accounts.google.com/o/oauth2/v2/auth?state=xyz"

    def sign_in_with_oauth_credential(self, callback_url: str) -> dict:
        self.calls.append(("google_cb", callback_url))
        return {"email": "hai@gmail.com", "idToken": "tok_g", "refreshToken": "ref_g", "localId": "uid_g"}


class _FakeSnap:
    def __init__(self, payload: object) -> None:
        self._payload = payload

    def val(self) -> object:
        return self._payload


class _FakeDB:
    def __init__(self) -> None:
        self.store: dict[str, dict] = {}
        self._child_name = "flood_reports"

    def child(self, name: str) -> "_FakeDB":
        self._child_name = name
        return self

    def push(self, data: dict, token: str) -> dict:
        key = f"-Nkey_{len(self.store) + 1}"
        self.store[key] = {**data, "_token": token}
        return {"name": key}

    def get(self, token: str | None = None) -> _FakeSnap:
        del token
        return _FakeSnap(self.store)


def _make_configured_service(monkeypatch: pytest.MonkeyPatch) -> tuple[FirebaseCommunityService, _FakeAuth, _FakeDB]:
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    fake_auth = _FakeAuth()
    fake_db = _FakeDB()
    svc = FirebaseCommunityService(
        config={
            "apiKey": "fake-key",
            "authDomain": "demo.firebaseapp.com",
            "databaseURL": "https://demo.firebaseio.com",
            "projectId": "demo",
            "storageBucket": "demo.appspot.com",
            "messagingSenderId": "123",
            "appId": "1:123:web:abc",
        },
        google_client_secret={
            "client_id": "cid.apps.googleusercontent.com",
            "client_secret": "csec",
            "redirect_uris": ["http://localhost:18991/callback"],
        },
    )
    svc._app = SimpleNamespace()
    svc._auth = fake_auth
    svc._db = fake_db
    return svc, fake_auth, fake_db


def test_firebase_env_loaders_and_offline_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm tra đọc cấu hình từ biến môi trường và bảo vệ offline khi PYTHON_DOTENV_DISABLED=1."""
    monkeypatch.setenv("FIREBASE_API_KEY", "k1")
    monkeypatch.setenv("FIREBASE_AUTH_DOMAIN", "p.firebaseapp.com")
    monkeypatch.setenv("FIREBASE_DATABASE_URL", "https://p.firebaseio.com")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "p")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "sec")

    cfg = load_firebase_config_from_env()
    ocfg = load_google_oauth_config_from_env()
    assert cfg["apiKey"] == "k1"
    assert ocfg["client_id"] == "cid"

    svc = FirebaseCommunityService()
    assert svc.is_configured() is True
    assert svc.is_google_oauth_configured() is True
    res = svc.sign_in("a@b.com", "123456")
    assert res["ok"] is False


def test_firebase_auth_lifecycle_google_oauth_and_realtime_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm thử đầy đủ Auth (Signup/Verify/Signin/Anon/Refresh/Update/Delete), Google OAuth & Realtime DB."""
    svc, fake_auth, _ = _make_configured_service(monkeypatch)

    up = svc.sign_up("test@example.com", "password123", send_verification=True)
    assert up["ok"] is True and up["verification_sent"] is True
    assert svc.sign_in("test@example.com", "password123")["ok"] is True
    assert svc.sign_in_anonymous()["ok"] is True
    assert svc.send_verification_email("tok_123")["ok"] is True
    info = svc.get_account_info("tok_123")
    assert info["ok"] is True and info["email_verified"] is True
    assert svc.refresh_session("ref_123")["user"]["idToken"] == "tok_new"
    assert svc.update_profile("tok_123", "Van Hai")["ok"] is True
    assert svc.change_password("tok_123", "newpass123")["ok"] is True

    # Google OAuth URL & callback URL exchange (hoàn toàn offline, không mở socket TCP)
    assert svc.get_google_login_url()["ok"] is True
    g_res = svc.sign_in_with_google_callback_url("http://localhost:8000/callback?code=abc&state=xyz")
    assert g_res["ok"] is True and g_res["user"]["email"] == "hai@gmail.com"

    # Realtime DB push & fetch
    push_res = svc.push_flood_report(
        road_name="Đường Huỳnh Tấn Phát",
        reported_status="deep",
        water_depth_cm=55.0,
        user_session=g_res["user"],
        note="Ngập nửa bánh xe",
    )
    assert push_res["ok"] is True
    fetched = svc.fetch_flood_reports(g_res["user"]["idToken"], limit=10)
    assert fetched["ok"] is True and len(fetched["reports"]) == 1
    assert fetched["reports"][0]["location_name"] == "Đường Huỳnh Tấn Phát"
    assert fetched["reports"][0]["source"] == "firebase_cloud"

    assert svc.delete_account("tok_123")["ok"] is True
    assert any(c[0] == "delete" for c in fake_auth.calls)


def test_google_translate_service_async_mock_cache_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm thử Google Translate (detect, translate, translate_bulk, RAM cache và fallback offline)."""
    translate_service._TRANSLATION_CACHE.clear()
    assert translate_service.translate_text("Đường Trần Xuân Soạn", dest_lang="vi") == "Đường Trần Xuân Soạn"
    assert translate_service.detect_language("Xin chào")["offline_fallback"] is True

    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    calls = {"n": 0}

    class _FakeAsyncTranslator:
        async def detect(self, text: str) -> object:
            del text
            return SimpleNamespace(lang="vi", confidence=0.99)

        async def translate(self, text: object, dest: str = "en", src: str = "auto") -> object:
            del src
            calls["n"] += 1
            if isinstance(text, list):
                return [SimpleNamespace(text=f"[{dest}] {item}", src="vi", dest=dest) for item in text]
            return SimpleNamespace(text=f"[{dest}] {text}", src="vi", dest=dest)

    monkeypatch.setattr(translate_service, "_create_translator", lambda: _FakeAsyncTranslator())

    det = translate_service.detect_language("Đường Huỳnh Tấn Phát ngập")
    assert det["ok"] is True and det["lang"] == "vi"

    t1 = translate_service.translate_text("Ngập sâu 55cm", dest_lang="en")
    t2 = translate_service.translate_text("Ngập sâu 55cm", dest_lang="en")
    assert t1 == "[en] Ngập sâu 55cm" and t2 == t1
    assert calls["n"] == 1  # Hit RAM cache ở lần thứ 2

    bulk = translate_service.translate_bulk(["Ngập sâu 55cm", "Đường Trần Xuân Soạn"], dest_lang="en")
    assert bulk == ["[en] Ngập sâu 55cm", "[en] Đường Trần Xuân Soạn"]
    assert calls["n"] == 2
