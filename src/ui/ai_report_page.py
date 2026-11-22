"""Tab 2 (`PAGE_AI_REPORT`): Trợ lý AI hội thoại đa lượt và Trung tâm Báo ngập Cộng đồng."""

import html
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import streamlit as st

from src.ai.conversation_context import ChatContext
from src.ai.question_bank import get_question_categories
from src.orchestrator.pipeline_orchestrator import FloodPipelineOrchestrator
from src.ui.browser_route_memory import browser_route_memory, parse_saved_route, route_to_store
from src.ui.liquid_glass_theme import render_chat_history
from src.ui.session_actions import (
    handle_user_chat_submit,
    render_address_autocomplete_suggestions,
    start_quick_chat,
)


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
        """
        <div class="ai-panel-header">
            <div class="ai-title-left">
                <span class="ai-icon-badge">💬</span>
                <span>Trợ lý AI Hội thoại Đa Lượt</span>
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


def _render_agent_ui_actions(last_assistant_msg: Any, msg_count: int) -> None:
    """Render các nút điều hướng nhanh (`ui_actions`) của Web Master Agent."""
    ui_actions = (getattr(last_assistant_msg, "ui_actions", None) or [])[:3] if last_assistant_msg else []
    if not ui_actions:
        return
    st.caption("⚡ Điều hướng & Thao tác nhanh trên Web:")
    act_cols = st.columns(len(ui_actions), gap="small")
    for a_idx, act in enumerate(ui_actions):
        with act_cols[a_idx]:
            if st.button(act["label"], key=f"btn_agent_ui_action_{msg_count}_{a_idx}", width="stretch"):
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
                    st.session_state.pop("ui_report_road_field", None)
                if target_page and target_page != st.session_state.get("active_page"):
                    st.session_state["page_pending"] = target_page
                st.rerun()


def _render_followups_and_question_bank(last_assistant_msg: Any, msg_count: int) -> Optional[str]:
    """Render tối đa 4 gợi ý hỏi tiếp từ Agent và expander 42 câu hỏi gợi ý."""
    quick_chat_prompt: Optional[str] = None
    follow_ups = (getattr(last_assistant_msg, "follow_up_prompts", None) or [])[:4] if last_assistant_msg else []
    if follow_ups:
        st.caption("💡 Gợi ý hỏi tiếp từ Agent (1 chạm):")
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
        if st.button("🧭 Tìm đường", width="stretch"):
            quick_chat_topic = "route"
    with qa2:
        if st.button("🌦️ Kiểm tra mưa", width="stretch"):
            quick_chat_topic = "weather"
    with qa3:
        if st.button("📍 Cách báo ngập", width="stretch"):
            quick_chat_topic = "report"

    qbank_prompt: Optional[str] = None
    with st.expander("📚 Ngân hàng 42 Câu hỏi Gợi ý Chi tiết (6 Chủ đề)", expanded=False):
        categories = get_question_categories()
        cat_names = list(categories.keys())
        chosen_cat = st.selectbox("Chọn nhóm câu hỏi:", options=cat_names, key="ui_question_bank_cat")
        for q_idx, q_text in enumerate(categories.get(chosen_cat, [])):
            if st.button(f"💬 {q_text}", key=f"btn_qbank_{cat_names.index(chosen_cat)}_{q_idx}", width="stretch"):
                qbank_prompt = q_text

    return quick_chat_topic, qbank_prompt


def _render_feedback_submission(orchestrator: FloodPipelineOrchestrator) -> list:
    """Render form báo ngập cộng đồng (Autocomplete + mức ngập + đồng thuận EWMA) và trả về log gần đây."""
    st.markdown(
        """
        <div class="saas-section-title">
            <span>📡 Báo ngập Cộng đồng (Crowdsourcing)</span>
        </div>
        <div class="saas-section-subtitle">
            Mô hình <b>EWMA (α = 0.35)</b> kết hợp chốt chặn <b>Đồng thuận ≥ 3 báo cáo</b> trong 60 phút
        </div>
        """,
        unsafe_allow_html=True,
    )

    rep_road = st.text_input(
        "🛣️ Tuyến đường hoặc địa điểm ghi nhận (hỗ trợ Autocomplete):",
        value=st.session_state.get("report_road_input", ""),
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

    recent_logs = orchestrator.db_manager.get_recent_user_feedback(limit=20)

    report_levels = {
        "dry": "🟦 Khô ráo · 0 cm (an toàn)",
        "shallow": "🟨 Ngập nhẹ · khoảng 20 cm (đi chậm)",
        "deep": "🟥 Ngập sâu · trên 50 cm (nguy hiểm)",
    }
    level_keys = list(report_levels.keys())
    sel_status = st.selectbox(
        "Mức ngập bạn thấy",
        options=level_keys,
        index=level_keys.index(st.session_state.get("selected_report_status", "deep")),
        format_func=lambda k: report_levels[k],
        key="ui_report_level",
    )
    st.session_state["selected_report_status"] = sel_status

    depth_map = {"dry": 0.0, "shallow": 20.0, "deep": 55.0}
    label_map = {"dry": "Khô ráo (0cm)", "shallow": "Ngập nhẹ (20cm)", "deep": "Ngập sâu (55cm)"}
    fb_target_road = st.session_state["report_road_input"].strip()
    if fb_target_road:
        st.caption("Chỉ có tên đường: báo cáo sẽ được lưu là chưa rõ đoạn, không đổi rủi ro định tuyến.")

    if st.button(
        f"📤 Gửi báo cáo: {label_map[sel_status]} tại {fb_target_road}",
        type="primary",
        width="stretch",
        key="btn_submit_flood_report",
        disabled=not fb_target_road,
    ):
        res_fb = orchestrator.record_community_feedback(
            edge_or_road_name=fb_target_road,
            reported_status=sel_status,
            water_depth_cm=depth_map[sel_status],
        )
        cons_ok = res_fb.get("consensus_reached", False)
        cnt = res_fb.get("recent_matching_reports", 1)
        if res_fb.get("routing_eligible"):
            message = f"Đã lưu báo cáo #{res_fb.get('feedback_id')} tại đoạn đường đã chọn. Đồng thuận: {cnt}/3."
            if cons_ok:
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
        st.toast(message, icon="✅" if cons_ok else "📡")
        st.rerun()

    return recent_logs


def _render_feedback_timeline(recent_logs: list) -> None:
    """Hiển thị Timeline Nhật ký báo cáo cộng đồng (6 mục gần nhất hoặc hộp trạng thái rỗng)."""
    st.markdown(
        """
        <div class="saas-section-title" style="font-size:14.5px; margin-top:12px; margin-bottom:4px;">
            <span>📋 Nhật ký Báo cáo Cộng đồng (Timeline Mới nhất)</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not recent_logs:
        st.markdown(
            """
            <div class="empty-state-box">
                <div style="font-size:22px; margin-bottom:4px;">🌤️</div>
                <b>Chưa có báo cáo ngập nào gần đây</b><br>
                Hãy là người đầu tiên gửi cập nhật tình trạng mặt đường để hỗ trợ cộng đồng!
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    badge_styles = {
        "deep": ("var(--risk-high)", lambda d: f'<span class="badge-risk-high">🟥 Ngập sâu ({d:.0f} cm)</span>'),
        "shallow": ("var(--risk-low)", lambda d: f'<span class="badge-risk-low">🟨 Ngập nhẹ ({d:.0f} cm)</span>'),
    }
    tl_html = []
    for row in recent_logs[:6]:
        status_code = str(row.get("reported_status") or "shallow").lower()
        road_display = row.get("location_name") or resolve_display_road_name(row)
        rel_time = format_relative_time_vn(row.get("timestamp") or row.get("created_at"))
        depth_cm_val = float(row.get("water_depth_cm") or 0.0)
        dot_color, badge_fn = badge_styles.get(
            status_code,
            ("var(--risk-safe)", lambda _d: '<span class="badge-risk-safe">🟦 Khô ráo (0 cm)</span>'),
        )
        tl_html.append(
            f'<div class="feedback-timeline-item">'
            f'<span class="feedback-timeline-dot" style="background:{dot_color};"></span>'
            f"<div>"
            f'<div style="font-weight:700; font-size:13px; color:var(--heading);">'
            f'#{row.get("feedback_id")} • {html.escape(road_display)}'
            f"</div>"
            f'<div style="font-size:12px; color:var(--muted-text); margin-top:2px;">'
            f'🕒 {html.escape(rel_time)} · '
            f'{"📍 Điểm do người dùng chọn" if row.get("routing_eligible") else "Chưa rõ đoạn"}'
            f"</div>"
            f"</div>"
            f"{badge_fn(depth_cm_val)}"
            f"</div>"
        )
    st.markdown(f'<div class="feedback-timeline">{"".join(tl_html)}</div>', unsafe_allow_html=True)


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
                force_offline=False,
            )
            st.rerun()

    with col_crowd:
        with st.container(border=True):
            recent_logs = _render_feedback_submission(orchestrator)
            _render_feedback_timeline(recent_logs)
