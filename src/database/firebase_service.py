

from __future__ import annotations

import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse


def _is_offline_test_env() -> bool:
    return os.environ.get("PYTHON_DOTENV_DISABLED") == "1"


def _maybe_load_dotenv() -> None:
    if _is_offline_test_env():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        pass


def load_firebase_config_from_env() -> Dict[str, str]:
    """Doc 7 thong so firebaseConfig tu bien moi truong (.env)."""
    _maybe_load_dotenv()
    return {
        "apiKey": os.environ.get("FIREBASE_API_KEY", "").strip(),
        "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN", "").strip(),
        "databaseURL": os.environ.get("FIREBASE_DATABASE_URL", "").strip(),
        "projectId": os.environ.get("FIREBASE_PROJECT_ID", "").strip(),
        "storageBucket": os.environ.get("FIREBASE_STORAGE_BUCKET", "").strip(),
        "messagingSenderId": os.environ.get("FIREBASE_MESSAGING_SENDER_ID", "").strip(),
        "appId": os.environ.get("FIREBASE_APP_ID", "").strip(),
    }


def load_google_oauth_config_from_env() -> Dict[str, Any]:
    """Doc cau hinh Google OAuth Client Secret cho dang nhap nang cao."""
    _maybe_load_dotenv()
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
    redirect_uri = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "http://localhost:8000/callback").strip()
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uris": [redirect_uri] if redirect_uri else ["http://localhost:8000/callback"],
    }


class _OAuthCallbackState:
    def __init__(self) -> None:
        self.received: bool = False
        self.callback_url: Optional[str] = None
        self.callback_data: Optional[Dict[str, str]] = None


class FirebaseCommunityService:
    """Quan ly xac thuc nguoi dung Firebase Auth va dong bo bao cao ngap len Realtime Database."""

    def __init__(
        self,
        config: Optional[Dict[str, str]] = None,
        google_client_secret: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.config = config if config is not None else load_firebase_config_from_env()
        self.google_client_secret = (
            google_client_secret if google_client_secret is not None else load_google_oauth_config_from_env()
        )
        self._app: Any = None
        self._auth: Any = None
        self._db: Any = None

    def is_configured(self) -> bool:
        """Kiem tra da co toi thieu apiKey, authDomain, databaseURL, projectId."""
        required = ("apiKey", "authDomain", "databaseURL", "projectId")
        return all(bool(self.config.get(k)) for k in required)

    def is_google_oauth_configured(self) -> bool:
        """Kiem tra da cau hinh Google OAuth Client ID & Secret."""
        return bool(
            self.is_configured()
            and self.google_client_secret.get("client_id")
            and self.google_client_secret.get("client_secret")
        )

    def _ensure_initialized(self) -> Tuple[Any, Any]:
        """Khoi tao lazy doi tuong `firebase.initialize_app` va auth/database."""
        if _is_offline_test_env() and self._app is None:
            raise RuntimeError("Firebase bi tat trong moi truong kiem thu offline.")
        if not self.is_configured():
            raise RuntimeError("Thieu cau hinh Firebase trong .env (FIREBASE_API_KEY, FIREBASE_DATABASE_URL, ...).")
        if self._app is None:
            import firebase

            self._app = firebase.initialize_app(self.config)
            if self.google_client_secret.get("client_id") and self.google_client_secret.get("client_secret"):
                self._auth = self._app.auth(client_secret=self.google_client_secret)
            else:
                self._auth = self._app.auth()
            self._db = self._app.database()
        return self._auth, self._db

    @staticmethod
    def _format_error(exc: Exception) -> str:
        msg = str(exc)
        friendly_map = {
            "EMAIL_EXISTS": "Email này đã được đăng ký.",
            "INVALID_EMAIL": "Định dạng email không hợp lệ.",
            "WEAK_PASSWORD": "Mật khẩu quá yếu (cần tối thiểu 6 ký tự).",
            "EMAIL_NOT_FOUND": "Không tìm thấy tài khoản với email này.",
            "INVALID_PASSWORD": "Email hoặc mật khẩu không đúng.",
            "INVALID_LOGIN_CREDENTIALS": "Email hoặc mật khẩu không đúng.",
            "USER_DISABLED": "Tài khoản này đã bị vô hiệu hóa.",
            "TOKEN_EXPIRED": "Phiên đăng nhập đã hết hạn, vui lòng làm mới hoặc đăng nhập lại.",
            "TOO_MANY_ATTEMPTS_TRY_LATER": "Thao tác quá nhiều lần, vui lòng thử lại sau ít phút.",
            "CREDENTIAL_TOO_OLD_LOGIN_AGAIN": "Phiên đăng nhập đã cũ — hãy đăng xuất rồi đăng nhập lại trước khi đổi mật khẩu hoặc xóa tài khoản.",
        }
        for known, vi_text in friendly_map.items():
            if known in msg:
                return f"{known}: {vi_text}"
        return msg

    @staticmethod
    def _is_token_expired_error(exc: Exception) -> bool:
        upper = str(exc).upper()
        return any(tok in upper for tok in ("TOKEN_EXPIRED", "INVALID_ID_TOKEN", "401"))

    def _enrich_user_info(self, user: Dict[str, Any]) -> Dict[str, Any]:
        """Bổ sung trạng thái emailVerified, displayName và chuẩn hóa localId từ Firebase."""
        enriched = dict(user or {})
        if not enriched.get("localId") and enriched.get("userId"):
            enriched["localId"] = enriched["userId"]
        elif not enriched.get("localId") and enriched.get("uid"):
            enriched["localId"] = enriched["uid"]

        id_token = str(enriched.get("idToken") or "").strip()
        if id_token:
            info = self.get_account_info(id_token)
            if info.get("ok"):
                enriched["emailVerified"] = bool(info.get("email_verified", False))
                if info.get("display_name") and not enriched.get("displayName"):
                    enriched["displayName"] = info["display_name"]
                if info.get("email") and not enriched.get("email"):
                    enriched["email"] = info["email"]
        return enriched

    def sign_up(self, email: str, password: str, send_verification: bool = True) -> Dict[str, Any]:
        """Dang ky tai khoan Email/Mat khau va tuy chon gui email xac minh."""
        try:
            auth, _ = self._ensure_initialized()
            result = auth.create_user_with_email_and_password(email.strip(), password)
            verified_sent = False
            if send_verification and result.get("idToken"):
                try:
                    auth.send_email_verification(result["idToken"])
                    verified_sent = True
                except Exception:
                    verified_sent = False
            enriched = self._enrich_user_info(result)
            return {"ok": True, "user": enriched, "verification_sent": verified_sent}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def sign_in(self, email: str, password: str) -> Dict[str, Any]:
        """Dang nhap bang Email va Mat khau."""
        try:
            auth, _ = self._ensure_initialized()
            result = auth.sign_in_with_email_and_password(email.strip(), password)
            return {"ok": True, "user": self._enrich_user_info(result)}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def sign_in_anonymous(self) -> Dict[str, Any]:
        """Dang nhap an danh de tao phien tam thoi tren Firebase."""
        try:
            auth, _ = self._ensure_initialized()
            result = auth.sign_in_anonymous()
            enriched = dict(result or {})
            enriched["isAnonymous"] = True
            return {"ok": True, "user": enriched}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def send_verification_email(self, id_token: str) -> Dict[str, Any]:
        """Gui lai email xac minh tai khoan."""
        try:
            auth, _ = self._ensure_initialized()
            auth.send_email_verification(id_token)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def send_password_reset(self, email: str) -> Dict[str, Any]:
        """Gửi email đặt lại mật khẩu qua Firebase Auth."""
        cleaned = str(email or "").strip()
        if not cleaned or "@" not in cleaned:
            return {"ok": False, "error": "INVALID_EMAIL: Vui lòng nhập email hợp lệ."}
        try:
            auth, _ = self._ensure_initialized()
            auth.send_password_reset_email(cleaned)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def get_account_info(self, id_token: str) -> Dict[str, Any]:
        """Kiem tra trang thai xac minh email va ho so tai khoan."""
        try:
            auth, _ = self._ensure_initialized()
            info = auth.get_account_info(id_token)
            users = info.get("users") or []
            user_info = users[0] if users else {}
            return {
                "ok": True,
                "email_verified": bool(user_info.get("emailVerified", False)),
                "display_name": user_info.get("displayName", ""),
                "email": user_info.get("email", ""),
                "raw": info,
            }
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def refresh_session(self, refresh_token: str) -> Dict[str, Any]:
        """Lam moi idToken khi token cu het han."""
        cleaned = str(refresh_token or "").strip()
        if not cleaned:
            return {"ok": False, "error": "TOKEN_EXPIRED: Thiếu refreshToken để làm mới phiên."}
        try:
            auth, _ = self._ensure_initialized()
            refreshed = auth.refresh(cleaned)
            return {"ok": True, "user": self._enrich_user_info(refreshed)}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def update_profile(self, id_token: str, display_name: str, photo_url: str = "") -> Dict[str, Any]:
        """Cap nhat ten hien thi hoac anh dai dien tai khoan."""
        try:
            auth, _ = self._ensure_initialized()
            res = auth.update_profile(id_token, display_name=display_name.strip(), photo_url=photo_url.strip())
            return {"ok": True, "user": res}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def change_password(self, id_token: str, new_password: str) -> Dict[str, Any]:
        """Doi mat khau tai khoan dang dang nhap."""
        try:
            auth, _ = self._ensure_initialized()
            res = auth.change_password(id_token, new_password)
            return {"ok": True, "user": res}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def delete_account(self, id_token: str) -> Dict[str, Any]:
        """Xoa tai khoan Firebase hien tai."""
        try:
            auth, _ = self._ensure_initialized()
            auth.delete_user_account(id_token)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def get_google_login_url(self) -> Dict[str, Any]:
        """Tao duong dan dang nhap Google OAuth2."""
        try:
            if not self.is_google_oauth_configured():
                return {
                    "ok": False,
                    "error": "Chua cau hinh GOOGLE_OAUTH_CLIENT_ID va GOOGLE_OAUTH_CLIENT_SECRET trong .env.",
                }
            auth, _ = self._ensure_initialized()
            login_url = auth.authenticate_login_with_google()
            return {"ok": True, "login_url": login_url}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def sign_in_with_google_callback_url(self, callback_url: str) -> Dict[str, Any]:
        """Doi callback URL sau khi dang nhap Google thanh idToken Firebase."""
        try:
            auth, _ = self._ensure_initialized()
            result = auth.sign_in_with_oauth_credential(callback_url.strip())
            return {"ok": True, "user": self._enrich_user_info(result)}
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def sign_in_with_google_browser_flow(self, timeout_s: int = 60, open_browser: bool = True) -> Dict[str, Any]:
        """Khoi dong HTTP callback server tai localhost:8000, mo Google OAuth va doi callback URL thanh token Firebase."""
        url_res = self.get_google_login_url()
        if not url_res.get("ok"):
            return url_res
        login_url = str(url_res["login_url"])

        redirect_uris = self.google_client_secret.get("redirect_uris") or ["http://localhost:8000/callback"]
        parsed_redir = urlparse(redirect_uris[0])
        host = parsed_redir.hostname or "localhost"
        port = parsed_redir.port or 8000
        state = _OAuthCallbackState()

        class _CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                params = parse_qs(parsed.query)
                self.send_response(200)
                self.send_header("Content-type", "text/html; charset=utf-8")
                self.end_headers()
                if "code" in params and "state" in params:
                    state.received = True
                    state.callback_url = f"http://{host}:{port}{self.path}"
                    state.callback_data = {"code": params["code"][0], "state": params["state"][0]}
                    body = (
                        "<!DOCTYPE html><html><head><meta charset='UTF-8'>"
                        "<title>Google Sign-in Success</title></head>"
                        "<body style='font-family:Arial,sans-serif;text-align:center;padding:48px;'>"
                        "<h2 style='color:#2A7F52;'>Đăng nhập Google thành công ✅</h2>"
                        "<p>Bạn có thể đóng tab này và quay lại ứng dụng FloodAware.</p>"
                        "<script>setTimeout(function(){window.close();}, 2500);</script>"
                        "</body></html>"
                    )
                else:
                    body = (
                        "<!DOCTYPE html><html><head><meta charset='UTF-8'>"
                        "<title>Firebase Auth Callback Server</title></head>"
                        "<body style='font-family:Arial,sans-serif;text-align:center;padding:48px;'>"
                        "<p style='color:#2470AA;'>🔄 Đang chờ callback xác thực từ Google...</p>"
                        "</body></html>"
                    )
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, format: str, *args: Any) -> None:
                return None

        try:
            server = HTTPServer((host, port), _CallbackHandler)
        except OSError as exc:
            return {
                "ok": False,
                "error": f"Cổng {port} đang bận ({exc}). Hãy dùng nút 'Tạo link Google OAuth thủ công' bên dưới.",
                "login_url": login_url,
            }
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if open_browser:
                webbrowser.open(login_url)
            deadline = time.monotonic() + float(max(5, timeout_s))
            while not state.received and time.monotonic() < deadline:
                time.sleep(0.1)
            if not state.received or not state.callback_url:
                return {
                    "ok": False,
                    "error": f"Hết thời gian chờ callback Google OAuth ({timeout_s}s).",
                    "login_url": login_url,
                }
            return self.sign_in_with_google_callback_url(state.callback_url)
        finally:
            server.shutdown()
            server.server_close()

    def push_flood_report(
        self,
        *,
        road_name: str,
        reported_status: str,
        water_depth_cm: float,
        user_session: Dict[str, Any],
        note: str = "",
        timestamp: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Day bao cao ngap cong dong len Firebase Realtime Database kem idToken (tu dong lam moi neu het han)."""
        id_token = str(user_session.get("idToken") or "").strip()
        refresh_token = str(user_session.get("refreshToken") or "").strip()
        if not id_token and not refresh_token:
            return {"ok": False, "error": "Cần đăng nhập Firebase để đồng bộ báo cáo lên Cloud."}
        try:
            _, db = self._ensure_initialized()
            active_session = dict(user_session)
            if not id_token and refresh_token:
                rf = self.refresh_session(refresh_token)
                if not rf.get("ok"):
                    return {"ok": False, "error": rf.get("error", "Không làm mới được phiên đăng nhập.")}
                active_session = {**active_session, **rf["user"]}
                id_token = str(active_session.get("idToken") or "").strip()

            payload = {
                "road_name": str(road_name).strip(),
                "reported_status": str(reported_status).strip().lower(),
                "water_depth_cm": float(water_depth_cm),
                "note": str(note or "").strip(),
                "uid": str(active_session.get("localId") or active_session.get("uid") or ""),
                "reporter_email": str(active_session.get("email") or "anonymous"),
                "timestamp": timestamp or time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            refreshed_user: Optional[Dict[str, Any]] = (
                active_session if active_session.get("idToken") != user_session.get("idToken") else None
            )
            try:
                res = db.child("flood_reports").push(payload, id_token)
            except Exception as exc:
                if self._is_token_expired_error(exc) and refresh_token:
                    rf = self.refresh_session(refresh_token)
                    if rf.get("ok") and rf["user"].get("idToken"):
                        refreshed_user = {**active_session, **rf["user"]}
                        res = db.child("flood_reports").push(payload, refreshed_user["idToken"])
                    else:
                        raise
                else:
                    raise
            out: Dict[str, Any] = {
                "ok": True,
                "firebase_key": res.get("name") if isinstance(res, dict) else str(res),
                "payload": payload,
            }
            if refreshed_user is not None:
                out["refreshed_user"] = refreshed_user
            return out
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc)}

    def fetch_flood_reports(
        self,
        id_token: Optional[str] = None,
        limit: int = 20,
        refresh_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Doc danh sach bao cao ngap moi nhat tu Firebase Realtime Database (tu dong lam moi idToken neu het han)."""
        try:
            _, db = self._ensure_initialized()
            refreshed_user: Optional[Dict[str, Any]] = None
            try:
                snap = db.child("flood_reports").get(id_token) if id_token else db.child("flood_reports").get()
            except Exception as exc:
                if self._is_token_expired_error(exc) and refresh_token:
                    rf = self.refresh_session(refresh_token)
                    if rf.get("ok") and rf["user"].get("idToken"):
                        refreshed_user = rf["user"]
                        snap = db.child("flood_reports").get(refreshed_user["idToken"])
                    else:
                        raise
                else:
                    raise
            raw_val = snap.val() if hasattr(snap, "val") else snap
            if not raw_val or not isinstance(raw_val, dict):
                out_empty: Dict[str, Any] = {"ok": True, "reports": []}
                if refreshed_user is not None:
                    out_empty["refreshed_user"] = refreshed_user
                return out_empty
            reports: List[Dict[str, Any]] = []
            for fb_key, item in raw_val.items():
                if not isinstance(item, dict):
                    continue
                reports.append(
                    {
                        "feedback_id": f"FB-{str(fb_key)[-6:]}",
                        "firebase_key": str(fb_key),
                        "edge_sub_id": item.get("road_name", "UNKNOWN_ROAD"),
                        "location_name": item.get("road_name", ""),
                        "reported_status": item.get("reported_status", "shallow"),
                        "water_depth_cm": float(item.get("water_depth_cm") or 0.0),
                        "note": item.get("note", ""),
                        "uid": item.get("uid", ""),
                        "reporter_email": item.get("reporter_email", "anonymous"),
                        "timestamp": item.get("timestamp", ""),
                        "source": "firebase_cloud",
                        "routing_eligible": True,
                    }
                )
            reports.sort(key=lambda r: str(r.get("timestamp") or ""), reverse=True)
            out: Dict[str, Any] = {"ok": True, "reports": reports[: max(1, int(limit))]}
            if refreshed_user is not None:
                out["refreshed_user"] = refreshed_user
            return out
        except Exception as exc:
            return {"ok": False, "error": self._format_error(exc), "reports": []}
