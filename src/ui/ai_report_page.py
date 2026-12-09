"""Tab 2 (`PAGE_AI_REPORT`): Trợ lý AI hội thoại đa lượt và Trung tâm Báo ngập Cộng đồng."""

import html
import re
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Callable, Optional

import streamlit as st

from src.ai.conversation_context import ChatContext
from src.ai.hf_inference_service import (
    DEFAULT_SENTIMENT_MODEL,
    DEFAULT_ZERO_SHOT_MODEL,
    TOPIC_DISPLAY_VI,
    HuggingFaceCommunityService,
)
from src.ai.question_bank import get_question_categories
from src.database.db_manager import DEFAULT_DB_PATH
from src.database.firebase_service import FirebaseCommunityService
from src.database.report_locator import nearest_road
from src.deterministic.coordinate_input import parse_coordinates
from src.deterministic.spatial_utils import SpatialService
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.ui.browser_reporter_id import browser_reporter_id, resolve_reporter_id
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store
from src.ui.liquid_glass_theme import render_chat_history
from src.ui.my_location import ERROR_MESSAGES as LOCATION_ERRORS, coords_from_payload, render_my_location_button
from src.ui.report_location import ReportPlace, place_caption, resolve_report_place
from src.ui.safe_render import record_ui_error
from src.ui.session_actions import (
    handle_user_chat_submit,
    render_address_autocomplete_suggestions,
    start_quick_chat,
)
from src.ui.translate_service import tr, translate_bulk, translate_text


def format_relative_time_vn(raw_ts: Optional[str]) -> str:
    """
    Chuyển đổi chuỗi timestamp từ SQLite (`YYYY-MM-DD HH:MM:SS`) sang định dạng tương đối
    thân thiện tiếng Việt: 'Vừa xong', 'x phút trước', 'x giờ trước', 'x ngày trước'.
    """
    if not raw_ts or not str(raw_ts).strip():
        return "Vừa xong"
    ts_clean = str(raw_ts).strip()
    try:
        dt_parsed = datetime.strptime(ts_clean[:19], "%Y-%m-%d %H:%M:%S")
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        now_local = datetime.now()
        # Chọn mốc chênh lệch dương nhỏ nhất giữa UTC (mặc định của SQLite CURRENT_TIMESTAMP) và giờ Local
        diffs = [abs((now_utc - dt_parsed).total_seconds()), abs((now_local - dt_parsed).total_seconds())]
        diff_sec = max(0.0, min(diffs))

        if diff_sec < 90:
            return "Vừa xong"
        minutes = int(diff_sec // 60)
        if minutes < 60:
            return f"{minutes} phút trước"
        hours = int(minutes // 60)
        if hours < 24:
            return f"{hours} giờ trước"
        days = int(hours // 24)
        return f"{days} ngày trước"
    except Exception:
        return ts_clean


def resolve_display_road_name(row: dict) -> str:
    """
    Chuẩn hóa tên tuyến đường trong bảng user_feedback:
    Đọc từ cột `edge_sub_id` (hoặc `road_name`), nếu là mã cạnh kỹ thuật thì chuyển thành nhãn tuyến đường rõ nghĩa.
    """
    raw_val = str(row.get("edge_sub_id") or row.get("road_name") or "").strip()
    if not raw_val or raw_val.upper() == "UNKNOWN_ROAD":
        return "Đường Huỳnh Tấn Phát, Quận 7"
    if "_" in raw_val and raw_val.split("_")[0].isdigit():
        return f"Phân đoạn đường #{raw_val.split('_')[0]} (Quận 7)"
    return raw_val


def _sync_browser_route_memory() -> None:
    """Đồng bộ tuyến đã nhớ với localStorage trình duyệt và cho phép xóa."""
    snapshot = browser_route_memory(
        st.session_state["chat_memory_request_id"],
        st.session_state["chat_memory_command"],
        st.session_state["chat_memory_route"],
    )
    if snapshot and snapshot.get("request_id") == st.session_state["chat_memory_request_id"]:
        if not st.session_state["chat_memory_loaded"]:
            restored = parse_saved_route(snapshot.get("route"))
            if restored is not None and not route_to_store(st.session_state["chat_context"]):
                st.session_state["chat_context"] = restored
            st.session_state["chat_memory_loaded"] = True
        if st.session_state["chat_memory_command"] != "read":
            st.session_state["chat_memory_command"] = "read"
            st.session_state["chat_memory_route"] = None
            st.session_state["chat_memory_request_id"] += 1

    st.markdown(
        f"""
        <div class="ai-panel-header">
            <div class="ai-title-left">
                <span class="ai-icon-badge">💬</span>
                <span>{html.escape(tr("Hỏi trợ lý"))}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    remembered = route_to_store(st.session_state["chat_context"])
    if remembered is not None:
        st.caption(f"Tuyến đã nhớ: {remembered['origin']} → {remembered['destination']}.")
        if st.button("Xóa tuyến đã nhớ", key="clear_chat_route_memory"):
            st.session_state["chat_context"] = ChatContext()
            st.session_state["chat_memory_loaded"] = True
            st.session_state["chat_memory_request_id"] += 1
            st.session_state["chat_memory_command"] = "clear"
            st.session_state["chat_memory_route"] = None
            st.rerun()


_PLAIN_ACTION_LABELS = {
    "Xem lộ trình trên Bản đồ 3D": "Xem tuyến trên bản đồ 3D",
    "Xem Mặt cắt cao độ tuyến": "Xem mặt cắt cao độ",
}


def plain_action_label(label: str) -> str:
    """Nhãn nút gọn, không emoji đầu câu (nhãn gốc do module AI sinh, VD "🗺️ Xem lộ trình trên Bản đồ 3D")."""
    text = re.sub(r"^[^\wÀ-ỹ]+", "", str(label or "")).strip()
    if text.startswith("Xem Dự báo"):
        text = "Dự báo" + text[len("Xem Dự báo"):]
    return _PLAIN_ACTION_LABELS.get(text, text) or str(label)


def _render_agent_ui_actions(last_assistant_msg: Any, msg_count: int) -> None:
    """Render các nút điều hướng nhanh (`ui_actions`) của Web Master Agent."""
    ui_actions = (getattr(last_assistant_msg, "ui_actions", None) or [])[:3] if last_assistant_msg else []
    if not ui_actions:
        return
    st.caption("Mở nhanh:")
    act_cols = st.columns(len(ui_actions), gap="small")
    for a_idx, act in enumerate(ui_actions):
        with act_cols[a_idx]:
            if st.button(plain_action_label(act["label"]), key=f"btn_agent_ui_action_{msg_count}_{a_idx}",
                         width="stretch"):
                act_type = act.get("action_type")
                target_page = act.get("page")
                if act_type == "open_map_mode" and act.get("map_mode"):
                    st.session_state["active_map_mode"] = act["map_mode"]
                    st.session_state.pop("ui_map_mode_radio", None)
                if act_type == "open_weather_area" and act.get("wx_area"):
                    st.session_state["wx_area"] = act["wx_area"]
                    st.session_state.pop("ui_wx_area", None)
                if act_type == "prefill_report" and act.get("report_road"):
                    st.session_state["report_road_input"] = act["report_road"]
                    st.session_state[REPORT_FIELD_SYNC] = True
                if target_page and target_page != st.session_state.get("active_page"):
                    st.session_state["page_pending"] = target_page
                st.rerun()


def _render_followups_and_question_bank(last_assistant_msg: Any, msg_count: int) -> Optional[str]:
    """Render tối đa 4 gợi ý hỏi tiếp từ Agent và expander 42 câu hỏi gợi ý."""
    quick_chat_prompt: Optional[str] = None
    follow_ups = (getattr(last_assistant_msg, "follow_up_prompts", None) or [])[:4] if last_assistant_msg else []
    if follow_ups:
        st.caption("Bạn có thể hỏi tiếp:")
        fu_col1, fu_col2 = st.columns(2, gap="small")
        for fu_idx, fu_text in enumerate(follow_ups):
            target_col = fu_col1 if fu_idx % 2 == 0 else fu_col2
            with target_col:
                if st.button(fu_text, key=f"btn_agent_followup_{msg_count}_{fu_idx}", width="stretch"):
                    quick_chat_prompt = fu_text

    return quick_chat_prompt


def _render_quick_topics_and_qbank() -> tuple:
    """Render 3 nút gợi ý nhanh đồng bộ kích thước và Ngân hàng 42 câu hỏi."""
    qa1, qa2, qa3 = st.columns(3, vertical_alignment="center")
    quick_chat_topic: Optional[str] = None
    with qa1:
        if st.button("Tìm đường", icon=":material/directions:", width="stretch"):
            quick_chat_topic = "route"
    with qa2:
        if st.button("Kiểm tra mưa", icon=":material/rainy:", width="stretch"):
            quick_chat_topic = "weather"
    with qa3:
        if st.button("Cách báo ngập", icon=":material/campaign:", width="stretch"):
            quick_chat_topic = "report"

    qbank_prompt: Optional[str] = None
    with st.expander("Câu hỏi mẫu theo chủ đề", icon=":material/help:", expanded=False):
        categories = get_question_categories()
        cat_names = list(categories.keys())
        chosen_cat = st.selectbox("Chọn nhóm câu hỏi:", options=cat_names, key="ui_question_bank_cat")
        for q_idx, q_text in enumerate(categories.get(chosen_cat, [])):
            if st.button(q_text, key=f"btn_qbank_{cat_names.index(chosen_cat)}_{q_idx}", width="stretch"):
                qbank_prompt = q_text

    return quick_chat_topic, qbank_prompt


def _render_firebase_auth_and_sync_panel() -> FirebaseCommunityService:
    """Khung dang nhap Firebase (Email/Pass, Xac minh Email, Google OAuth2, An danh) & dong bo Cloud."""
    fb_svc = FirebaseCommunityService()
    fb_user = st.session_state.get("firebase_user")

    if not fb_svc.is_configured():
        # Chưa cấu hình Firebase (.env thiếu FIREBASE_*): người dùng không làm được gì ở khối này nên không hiện.
        return fb_svc
    with st.expander(tr("Đăng nhập để đồng bộ báo cáo (tùy chọn)"), icon=":material/cloud_sync:", expanded=bool(fb_user)):

        if not fb_user:
            tab_in, tab_up, tab_adv = st.tabs(["Đăng nhập", "Đăng ký", "Google / Ẩn danh"])
            with tab_in:
                in_email = st.text_input("Email", key="fb_login_email", placeholder="name@example.com")
                in_pass = st.text_input("Mật khẩu", type="password", key="fb_login_pass")
                if st.button("🔓 Đăng nhập Email", key="btn_fb_signin", width="stretch"):
                    res = fb_svc.sign_in(in_email, in_pass)
                    if res.get("ok"):
                        st.session_state["firebase_user"] = res["user"]
                        st.toast("Đăng nhập Firebase thành công!", icon="✅")
                        st.rerun()
                    else:
                        st.error(f"Đăng nhập thất bại: {res.get('error')}")

            with tab_up:
                up_email = st.text_input("Email đăng ký", key="fb_signup_email", placeholder="name@example.com")
                up_pass = st.text_input("Mật khẩu (>= 6 ký tự)", type="password", key="fb_signup_pass")
                send_verify = st.checkbox("Gửi email xác minh sau khi tạo", value=True, key="fb_send_verify_chk")
                if st.button("📝 Tạo tài khoản Firebase", key="btn_fb_signup", width="stretch"):
                    res = fb_svc.sign_up(up_email, up_pass, send_verification=send_verify)
                    if res.get("ok"):
                        st.session_state["firebase_user"] = res["user"]
                        msg = "Đăng ký thành công!"
                        if res.get("verification_sent"):
                            msg += " Đã gửi email xác minh tới hộp thư của bạn."
                        st.toast(msg, icon="📧")
                        st.rerun()
                    else:
                        st.error(f"Đăng ký thất bại: {res.get('error')}")

            with tab_adv:
                col_g1, col_g2 = st.columns(2, gap="small")
                with col_g1:
                    if st.button("🔵 Google Login (Mở trình duyệt)", key="btn_fb_google_auto", width="stretch"):
                        res = fb_svc.sign_in_with_google_browser_flow(timeout_s=60, open_browser=True)
                        if res.get("ok"):
                            st.session_state["firebase_user"] = res["user"]
                            st.toast("Đăng nhập Google thành công!", icon="✅")
                            st.rerun()
                        else:
                            st.error(f"Google Login lỗi: {res.get('error')}")
                with col_g2:
                    if st.button("👤 Đăng nhập Ẩn danh", key="btn_fb_anon", width="stretch"):
                        res = fb_svc.sign_in_anonymous()
                        if res.get("ok"):
                            st.session_state["firebase_user"] = res["user"]
                            st.toast("Đã vào phiên ẩn danh Firebase!", icon="👤")
                            st.rerun()
                        else:
                            st.error(f"Lỗi ẩn danh: {res.get('error')}")

                if st.button("🔗 Tạo link Google OAuth thủ công", key="btn_fb_google_url", width="stretch"):
                    url_res = fb_svc.get_google_login_url()
                    if url_res.get("ok"):
                        st.session_state["firebase_google_login_url"] = url_res["login_url"]
                    else:
                        st.warning(str(url_res.get("error")))

                if st.session_state.get("firebase_google_login_url"):
                    st.caption("Mở link sau để đăng nhập rồi dán Callback URL trả về:")
                    st.code(st.session_state["firebase_google_login_url"], language=None)
                    cb_url = st.text_input("Callback URL từ Google:", key="fb_google_cb_input")
                    if st.button("✅ Xác nhận Callback URL", key="btn_fb_google_cb") and cb_url.strip():
                        cb_res = fb_svc.sign_in_with_google_callback_url(cb_url)
                        if cb_res.get("ok"):
                            st.session_state["firebase_user"] = cb_res["user"]
                            st.session_state["firebase_google_login_url"] = None
                            st.rerun()
                        else:
                            st.error(f"Lỗi xác thực Callback: {cb_res.get('error')}")
        else:
            email_disp = fb_user.get("email") or "Phiên ẩn danh"
            uid_disp = fb_user.get("localId") or fb_user.get("uid") or ""
            st.success(f"☁️ Đã kết nối Firebase: **{email_disp}** (`{uid_disp[:10]}...`)")

            c_act1, c_act2, c_act3 = st.columns(3, gap="small")
            with c_act1:
                if st.button("☁️ Đồng bộ Cloud", key="btn_fb_sync_now", width="stretch"):
                    fetch_res = fb_svc.fetch_flood_reports(fb_user.get("idToken"), limit=20)
                    if fetch_res.get("ok"):
                        st.session_state["firebase_cloud_reports"] = fetch_res["reports"]
                        st.toast(f"Đã tải {len(fetch_res['reports'])} báo cáo từ Firebase!", icon="☁️")
                    else:
                        st.warning(f"Chưa tải được từ Firebase: {fetch_res.get('error')}")
            with c_act2:
                if st.button("♻️ Refresh Token", key="btn_fb_refresh", width="stretch"):
                    rf_res = fb_svc.refresh_session(fb_user.get("refreshToken", ""))
                    if rf_res.get("ok"):
                        st.session_state["firebase_user"] = {**fb_user, **rf_res["user"]}
                        st.toast("Đã làm mới idToken!", icon="♻️")
                    else:
                        st.warning(str(rf_res.get("error")))
            with c_act3:
                if st.button("🚪 Đăng xuất", key="btn_fb_logout", width="stretch"):
                    st.session_state["firebase_user"] = None
                    st.session_state["firebase_cloud_reports"] = []
                    st.rerun()

            with st.popover("⚙️ Quản lý tài khoản & Xác minh Email", width="stretch"):
                if st.button("📧 Gửi lại email xác minh", key="btn_fb_resend_verify", width="stretch"):
                    v_res = fb_svc.send_verification_email(fb_user.get("idToken", ""))
                    st.toast("Đã gửi email xác minh!" if v_res.get("ok") else str(v_res.get("error")))
                if st.button("🔍 Kiểm tra trạng thái xác minh", key="btn_fb_check_verify", width="stretch"):
                    info_res = fb_svc.get_account_info(fb_user.get("idToken", ""))
                    if info_res.get("ok"):
                        st.info("Đã xác minh email ✅" if info_res.get("email_verified") else "Chưa xác minh email ⏳")
                    else:
                        st.warning(str(info_res.get("error")))
                new_disp = st.text_input("Tên hiển thị mới", key="fb_new_display_name")
                if st.button("💾 Cập nhật tên", key="btn_fb_update_name") and new_disp.strip():
                    up_res = fb_svc.update_profile(fb_user.get("idToken", ""), new_disp)
                    st.toast("Đã cập nhật hồ sơ!" if up_res.get("ok") else str(up_res.get("error")))
                new_pw = st.text_input("Mật khẩu mới", type="password", key="fb_new_password")
                if st.button("🔑 Đổi mật khẩu", key="btn_fb_change_pw") and len(new_pw) >= 6:
                    pw_res = fb_svc.change_password(fb_user.get("idToken", ""), new_pw)
                    st.toast("Đã đổi mật khẩu!" if pw_res.get("ok") else str(pw_res.get("error")))
                if st.checkbox("Tôi chắc chắn muốn xóa tài khoản này", key="fb_confirm_del"):
                    if st.button("🗑️ Xóa tài khoản", key="btn_fb_delete_acct"):
                        del_res = fb_svc.delete_account(fb_user.get("idToken", ""))
                        if del_res.get("ok"):
                            st.session_state["firebase_user"] = None
                            st.toast("Đã xóa tài khoản khỏi Firebase!", icon="🗑️")
                            st.rerun()

    return fb_svc


REPORT_FIELD = "ui_report_road_field"
REPORT_FIELD_SYNC = "report_field_sync_pending"


def apply_report_field_sync(state: Any) -> None:
    """Gọi trước khi vẽ ô địa điểm báo ngập: chép `report_road_input` vào ô nếu có hẹn cập nhật.

    Xóa khóa của ô rồi st.rerun() không đủ: trình duyệt gửi lại giá trị cũ nên ô vẫn trống (lỗi tab Bản đồ đã
    gặp, xem `map_page._sync_route_field`). Hẹn bằng cờ riêng, hoặc bằng `_route_field_sync` khi người dùng bấm
    một gợi ý địa chỉ (hàm gợi ý dùng chung với tab Bản đồ).
    """
    pending = list(state.get("_route_field_sync", []) or [])
    if REPORT_FIELD in pending:
        state["_route_field_sync"] = [k for k in pending if k != REPORT_FIELD]
        state[REPORT_FIELD_SYNC] = True
    if state.pop(REPORT_FIELD_SYNC, False) or REPORT_FIELD not in state:
        state[REPORT_FIELD] = state.get("report_road_input", "")


REPORT_GPS_KEY = "report_gps_location"  # {"label": tên đường đã điền, "lat": ..., "lon": ...}


def _db_path(orchestrator: Any) -> str:
    return getattr(getattr(orchestrator, "db_manager", None), "db_path", None) or DEFAULT_DB_PATH


def _resolve_place(orchestrator: Any, text: str) -> ReportPlace:
    """Đoạn đường báo cáo sẽ được gắn vào (chỉ dùng bộ định vị ngoại tuyến, không gọi mạng)."""
    db_path = _db_path(orchestrator)

    def geocode(query: str) -> Any:
        coords = parse_coordinates(query)
        if coords is not None:
            return SimpleNamespace(coords=coords, confidence="exact_poi")
        return SpatialService.geocode_offline_with_metadata(query)

    return resolve_report_place(
        text, st.session_state.get(REPORT_GPS_KEY),
        geocode=geocode, locate=lambda lat, lon: nearest_road(lat, lon, db_path=db_path),
    )


def _render_report_gps_button(orchestrator: Any) -> None:
    """Nút "Báo tại vị trí của tôi": điền tên đường gần nhất và nhớ tọa độ để gắn báo cáo đúng đoạn."""
    payload = render_my_location_button(
        key="floodaware-report-location",
        label="Báo tại vị trí của tôi",
        help_text="Lấy vị trí hiện tại để gắn báo cáo vào đúng đoạn đường bạn đang đứng",
    )
    if payload is None:
        return
    coords, error = coords_from_payload(payload)
    if error is not None:
        st.warning(tr(LOCATION_ERRORS[error]), icon=":material/location_off:")
        return
    road = nearest_road(coords[0], coords[1], db_path=_db_path(orchestrator))
    if road is None:
        st.warning(tr("Không có đoạn đường nào trong khoảng 60 m quanh bạn. Hãy gõ tên đường hoặc số nhà."),
                   icon=":material/location_off:")
        return
    st.session_state[REPORT_GPS_KEY] = {"label": road.road_name, "lat": coords[0], "lon": coords[1]}
    st.session_state["report_road_input"] = road.road_name
    st.session_state[REPORT_FIELD_SYNC] = True
    st.rerun()


def _render_feedback_submission(orchestrator: FloodPipelineOrchestrator) -> list:
    """Render form báo ngập cộng đồng (Autocomplete + mức ngập + đồng thuận EWMA) và trả về log gần đây."""
    fb_svc = FirebaseCommunityService()
    reporter_snapshot = browser_reporter_id()
    active_reporter_id = resolve_reporter_id(st.session_state, reporter_snapshot)

    st.markdown(
        f"""
        <div class="saas-section-title">
            <span>{html.escape(tr("Báo ngập"))}</span>
        </div>
        <div class="saas-section-subtitle" title="Mô hình EWMA (α = 0.35) kết hợp chốt chặn Đồng thuận ≥ 3 người khác nhau báo trong 60 phút">
            Một đoạn đường chỉ được xác nhận ngập khi có từ 3 người khác nhau báo trong 60 phút; báo cáo mới được tính nặng hơn báo cáo cũ.
        </div>
        """,
        unsafe_allow_html=True,
    )

    apply_report_field_sync(st.session_state)
    rep_road = st.text_input(
        "Đường hoặc địa điểm bạn thấy",
        placeholder="Gõ số nhà, tên đường (VD: 15 trần xuân, Huỳnh Tấn Phát)...",
        key="ui_report_road_field",
    )
    st.session_state["report_road_input"] = rep_road

    render_address_autocomplete_suggestions(
        current_val=st.session_state["report_road_input"],
        state_key="report_road_input",
        widget_key="ui_report_road_field",
        prefix_id="report",
    )
    _render_report_gps_button(orchestrator)

    try:
        recent_logs = orchestrator.db_manager.get_recent_user_feedback(limit=20)
    except Exception as exc:  # CSDL bị khóa/thiếu: vẫn cho gửi báo ngập, dòng thời gian để trống
        record_ui_error("Lịch sử báo ngập", exc)
        st.caption("Chưa đọc được lịch sử báo ngập. Bạn vẫn có thể gửi báo ngập mới.")
        recent_logs = []

    report_levels = {
        "dry": "Khô ráo · 0 cm",
        "shallow": "Ngập nhẹ · khoảng 20 cm",
        "deep": "Ngập sâu · trên 50 cm",
    }
    level_keys = list(report_levels.keys())
    sel_status = st.selectbox(
        "Mức ngập bạn thấy",
        options=level_keys,
        # Không chọn sẵn mức nào: trước đây mặc định "Ngập sâu", dễ gửi nhầm báo động.
        index=level_keys.index(st.session_state["selected_report_status"])
        if st.session_state.get("selected_report_status") in level_keys else None,
        placeholder="Chọn mức nước",
        format_func=lambda k: report_levels[k],
        key="ui_report_level",
    )
    st.session_state["selected_report_status"] = sel_status

    depth_map = {"dry": 0.0, "shallow": 20.0, "deep": 55.0}
    fb_target_road = st.session_state["report_road_input"].strip()
    place = _resolve_place(orchestrator, fb_target_road)
    if fb_target_road:
        st.caption(place_caption(place))

    if st.button(
        "Gửi báo cáo",
        icon=":material/send:",
        type="primary",
        width="stretch",
        key="btn_submit_flood_report",
        disabled=not (fb_target_road and sel_status),
    ):
        # Có tọa độ (GPS hoặc địa chỉ chính xác) thì gửi kèm tên đường của đoạn gần nhất để máy chủ gắn đúng đoạn,
        # nhờ đó báo cáo được tính vào luật đồng thuận ≥ 3 báo cáo / 60 phút. Trước đây chỉ gửi tên đường.
        res_fb = orchestrator.record_community_feedback(
            edge_or_road_name=place.road_name,
            reported_status=sel_status,
            water_depth_cm=depth_map[sel_status],
            latitude=place.latitude,
            longitude=place.longitude,
            location_source=place.source,
            reporter_id=active_reporter_id,
        )
        st.session_state.pop(REPORT_GPS_KEY, None)
        fb_user = st.session_state.get("firebase_user")
        cloud_synced = False
        if fb_user and fb_user.get("idToken") and fb_svc.is_configured():
            push_res = fb_svc.push_flood_report(
                road_name=fb_target_road,
                reported_status=sel_status,
                water_depth_cm=depth_map[sel_status],
                user_session=fb_user,
            )
            if push_res.get("ok"):
                cloud_synced = True
                fetch_res = fb_svc.fetch_flood_reports(fb_user.get("idToken"), limit=20)
                if fetch_res.get("ok"):
                    st.session_state["firebase_cloud_reports"] = fetch_res["reports"]

        cons_ok = res_fb.get("consensus_reached", False)
        cnt = res_fb.get("recent_matching_reports", 1)
        is_dup_reporter = bool(res_fb.get("duplicate_reporter", False))
        if res_fb.get("routing_eligible"):
            if is_dup_reporter:
                message = (
                    f"Bạn đã báo đoạn đường này trong 60 phút qua. "
                    f"Đồng thuận hiện tại: {cnt}/3 người (cần 3 người khác nhau)."
                )
            else:
                message = f"Đã lưu báo cáo #{res_fb.get('feedback_id')} tại đoạn đường đã chọn. Đồng thuận: {cnt}/3 người."
            if cons_ok and not is_dup_reporter:
                message += " Đã cập nhật dữ liệu rủi ro đoạn này."
                if res_fb.get("in_memory_edges_updated", 0):
                    message += " Đồ thị tìm đường hiện tại đã cập nhật."
                else:
                    message += " Đồ thị tìm đường hiện tại chưa có đoạn này."
        else:
            message = (
                f"Đã lưu báo cáo #{res_fb.get('feedback_id')} ({fb_target_road}) "
                "nhưng chưa xác định được đoạn đường; rủi ro định tuyến chưa đổi."
            )
        if cloud_synced:
            message += " ☁️ Đã đồng bộ lên Firebase Cloud."
        st.toast(message, icon="✅" if cons_ok else "📡")
        st.rerun()

    cloud_logs = st.session_state.get("firebase_cloud_reports") or []
    return list(cloud_logs) + list(recent_logs)


def _render_feedback_timeline(recent_logs: list) -> None:
    """Hiển thị Timeline Nhật ký báo cáo cộng đồng (6 mục gần nhất hoặc hộp trạng thái rỗng)."""
    st.markdown(
        f"""
        <div class="saas-section-title" style="font-size:14.5px; margin-top:12px; margin-bottom:4px;">
            <span>{html.escape(tr("Báo cáo gần đây"))}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not recent_logs:
        st.markdown(
            """
            <div class="empty-state-box">
                <b>Chưa có báo cáo nào gần đây</b><br>
                Thấy đường ngập hay khô ráo, bạn có thể báo ở form phía trên.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    badge_styles = {
        "deep": ("var(--risk-high)", lambda d: f'<span class="badge-risk-high">Ngập sâu · {d:.0f} cm</span>'),
        "shallow": ("var(--risk-low)", lambda d: f'<span class="badge-risk-low">Ngập nhẹ · {d:.0f} cm</span>'),
    }
    visible_logs = recent_logs[:6]
    active_lang = st.session_state.get("ui_lang", "vi")
    road_names_raw = [row.get("location_name") or resolve_display_road_name(row) for row in visible_logs]
    if active_lang != "vi" and road_names_raw:
        road_names_disp = translate_bulk(road_names_raw, dest_lang=active_lang)
    else:
        road_names_disp = road_names_raw

    tl_html = []
    for row, road_display in zip(visible_logs, road_names_disp):
        status_code = str(row.get("reported_status") or "shallow").lower()
        rel_time = format_relative_time_vn(row.get("timestamp") or row.get("created_at"))
        depth_cm_val = float(row.get("water_depth_cm") or 0.0)
        dot_color, badge_fn = badge_styles.get(
            status_code,
            ("var(--risk-safe)", lambda _d: '<span class="badge-risk-safe">Khô ráo</span>'),
        )
        src_badge = "từ tài khoản đồng bộ" if row.get("source") == "firebase_cloud" else (
            "đúng đoạn đường" if row.get("routing_eligible") else "theo tên đường"
        )
        tl_html.append(
            f'<div class="feedback-timeline-item">'
            f'<span class="feedback-timeline-dot" style="background:{dot_color};"></span>'
            f"<div>"
            f'<div style="font-weight:700; font-size:13px; color:var(--heading);">'
            f'#{row.get("feedback_id")} • {html.escape(road_display)}'
            f"</div>"
            f'<div style="font-size:12px; color:var(--muted-text); margin-top:2px;">'
            f"{html.escape(rel_time)} · {html.escape(src_badge)}"
            f"</div>"
            f"</div>"
            f"{badge_fn(depth_cm_val)}"
            f"</div>"
        )
    st.markdown(f'<div class="feedback-timeline">{"".join(tl_html)}</div>', unsafe_allow_html=True)


def _logs_to_report_texts(recent_logs: list) -> list[str]:
    """Chuyển nhật ký báo ngập gần đây thành danh sách câu mô tả phục vụ phân tích chủ đề."""
    texts: list[str] = []
    for row in recent_logs[:8]:
        road = str(row.get("location_name") or resolve_display_road_name(row) or "").strip()
        status_code = str(row.get("reported_status") or "shallow").lower()
        depth_cm = float(row.get("water_depth_cm") or 0.0)
        if status_code == "deep":
            texts.append(f"{road} đang ngập sâu khoảng {depth_cm:.0f} cm, cản trở giao thông.")
        elif status_code == "shallow":
            texts.append(f"{road} có mưa lớn, ngập nhẹ khoảng {depth_cm:.0f} cm và thoát nước chậm.")
        else:
            texts.append(f"{road} hiện đã khô ráo, đi lại bình thường.")
    return texts


def _render_huggingface_community_analyzer(recent_logs: list) -> None:
    """Khung phân tích sắc thái & chủ đề báo cáo cộng đồng bằng Hugging Face Inference API."""
    hf_svc = HuggingFaceCommunityService()
    is_live = hf_svc.is_configured()

    with st.expander("Phân tích phản hồi cộng đồng (Hugging Face)", icon=":material/psychology:", expanded=True):
        if is_live:
            st.success(
                f"Đã kết nối Hugging Face Inference API (`{DEFAULT_SENTIMENT_MODEL}` & `{DEFAULT_ZERO_SHOT_MODEL}`).",
                icon="🟢",
            )
        else:
            st.info(
                "Đang chạy chế độ mô phỏng ngoại tuyến (chưa cấu hình `HF_TOKEN` trong `.env`). "
                "Vẫn dùng đầy đủ luồng phân loại sắc thái & chủ đề ngập.",
                icon="🟡",
            )

        sample_reports = [
            "Đường Huỳnh Tấn Phát đoạn Phú Thuận ngập sâu nửa bánh xe, xe chết máy nhiều.",
            "Trần Xuân Soạn triều cường dâng cao kèm mưa lớn, thoát nước rất chậm.",
            "Đại lộ Nguyễn Văn Linh qua cầu Ông Lớn hiện đã khô ráo, lưu thông bình thường.",
        ]
        def _set_hf_sample(val: str) -> None:
            st.session_state["hf_sample_text"] = val

        c_pre1, c_pre2, c_pre3 = st.columns(3, gap="small")
        c_pre1.button("Mẫu ngập sâu", key="hf_preset_deep", width="stretch", on_click=_set_hf_sample, args=(sample_reports[0],))
        c_pre2.button("Mẫu triều cường", key="hf_preset_tide", width="stretch", on_click=_set_hf_sample, args=(sample_reports[1],))
        c_pre3.button("Mẫu khô ráo", key="hf_preset_dry", width="stretch", on_click=_set_hf_sample, args=(sample_reports[2],))

        if "hf_sample_text" in st.session_state:
            report_text = st.text_area(
                "Nội dung phản ánh của người dân",
                key="hf_sample_text",
                height=78,
                placeholder="Nhập mô tả tình hình đường ngập hoặc câu hỏi tuyến đường...",
            )
        else:
            report_text = st.text_area(
                "Nội dung phản ánh của người dân",
                value=sample_reports[0],
                key="hf_sample_text",
                height=78,
                placeholder="Nhập mô tả tình hình đường ngập hoặc câu hỏi tuyến đường...",
            )

        col_btn1, col_btn2 = st.columns(2, gap="small")
        run_single = col_btn1.button(
            "Phân tích phản ánh",
            key="btn_hf_analyze_single",
            type="primary",
            width="stretch",
            disabled=not bool(report_text.strip()),
        )
        run_batch = col_btn2.button(
            "Tổng hợp xu hướng báo cáo",
            key="btn_hf_analyze_batch",
            width="stretch",
        )

        if run_single and report_text.strip():
            st.session_state["hf_last_single"] = hf_svc.analyze_report(report_text)

        if run_batch:
            batch_inputs = _logs_to_report_texts(recent_logs) or [
                *sample_reports,
                "Đường Lê Văn Lương gần cầu Rạch Đỉa nước dâng do triều cường buổi chiều.",
                "Cho mình hỏi từ Lotte Mart Quận 7 đi ĐH RMIT có đường nào tránh ngập không?",
            ]
            st.session_state["hf_last_batch"] = hf_svc.analyze_batch_reports(batch_inputs)

        single_res = st.session_state.get("hf_last_single")
        if single_res is not None:
            m1, m2 = st.columns(2, gap="small")
            m1.metric(
                "Mức độ khẩn cấp",
                single_res.urgency_label_vi,
                f"{single_res.sentiment_label} · {single_res.sentiment_score * 100:.1f}%",
            )
            m2.metric(
                "Chủ đề chính",
                single_res.top_topic_vi,
                f"Độ tin cậy {single_res.top_topic_score * 100:.1f}%",
            )
            st.caption(f"Nguồn: {single_res.source_mode} • Thời gian xử lý: {single_res.latency_ms:.1f} ms")
            if single_res.topic_scores:
                topic_rows = [
                    {
                        "Chủ đề": TOPIC_DISPLAY_VI.get(item["label"], item["label"]),
                        "Độ tin cậy": f"{float(item['score']) * 100:.1f}%",
                    }
                    for item in single_res.topic_scores[:4]
                ]
                st.dataframe(topic_rows, hide_index=True, width="stretch")

        batch_res = st.session_state.get("hf_last_batch")
        if batch_res is not None:
            st.divider()
            b1, b2, b3 = st.columns(3, gap="small")
            b1.metric("Số báo cáo", str(batch_res.total_reports))
            b2.metric("Cảnh báo ngập", str(batch_res.urgent_count))
            b3.metric("Thông thoáng", f"{batch_res.passable_rate_pct:.1f}%")
            st.write(batch_res.summary_text)
            if batch_res.top_topics:
                st.dataframe(
                    [
                        {
                            "Chủ đề nổi bật": t["topic_vi"],
                            "Số lần": t["count"],
                            "Liên quan": f"{t['avg_relevance'] * 100:.1f}%",
                        }
                        for t in batch_res.top_topics[:4]
                    ],
                    hide_index=True,
                    width="stretch",
                )


def render_page_ai_and_crowdsourcing(
    orchestrator: FloodPipelineOrchestrator,
    *,
    start_quick_chat_fn: Callable[[str], None] = start_quick_chat,
    handle_chat_submit_fn: Callable[..., None] = handle_user_chat_submit,
) -> None:
    """Render Tab 2: Khung chat Trợ lý AI và Trung tâm Báo ngập Cộng đồng."""
    col_chat, col_crowd = st.columns([1.35, 1.05], gap="medium")

    with col_chat:
        with st.container(border=True):
            _sync_browser_route_memory()
            render_chat_history(
                st.session_state["chat_messages"],
                tall_mode=True,
                show_typing_indicator=False,
            )

            msg_count = len(st.session_state["chat_messages"])
            last_assistant_msg = next(
                (m for m in reversed(st.session_state.get("chat_messages", [])) if m.role == "assistant"),
                None,
            )
            active_lang = st.session_state.get("ui_lang", "vi")
            if active_lang != "vi" and last_assistant_msg and getattr(last_assistant_msg, "content", ""):
                with st.expander("Bản dịch", expanded=True):
                    st.markdown(translate_text(last_assistant_msg.content, dest_lang=active_lang))
            _render_agent_ui_actions(last_assistant_msg, msg_count)
            followup_prompt = _render_followups_and_question_bank(last_assistant_msg, msg_count)
            quick_chat_topic, qbank_prompt = _render_quick_topics_and_qbank()
            quick_chat_prompt = followup_prompt or qbank_prompt
            chat_text = st.chat_input("Hỏi thời tiết Quận 7/8/Nhà Bè, tìm đường hoặc báo ngập...")

        if quick_chat_topic:
            start_quick_chat_fn(quick_chat_topic)
            st.rerun()

        # Câu soạn từ nút "Hỏi AI" trên bản đồ → gửi ngay khi mở tab này.
        pending_prompt = st.session_state.pop("chat_pending_prompt", None)
        if quick_chat_prompt or chat_text or pending_prompt:
            handle_chat_submit_fn(
                user_text=quick_chat_prompt or chat_text or pending_prompt,
                orchestrator=orchestrator,
                force_offline=bool(st.session_state.get("force_offline_mode", False)),
            )
            st.rerun()

    with col_crowd:
        with st.container(border=True):
            recent_logs = _render_feedback_submission(orchestrator)
            _render_feedback_timeline(recent_logs)
            _render_huggingface_community_analyzer(recent_logs)
            _render_firebase_auth_and_sync_panel()
