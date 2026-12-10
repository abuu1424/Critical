"""Khối giao diện Trợ lý Chat thông minh dùng Hugging Face + Local ML & Free LLM Cascade."""

from __future__ import annotations

from typing import Any, Sequence

import streamlit as st

from src.ai.hf_chat_assistant_service import HuggingFaceChatCopilotService
from src.ui.i18n import t

_SAMPLE_CHAT_QUERIES = [
    "Từ Crescent Mall đi Nguyễn Thị Thập bằng xe máy lúc mưa lớn có ngập không?",
    "Tình hình mưa và đỉnh triều cường Quận 7 hôm nay thế nào?",
    "Đường Huỳnh Tấn Phát đoạn Phú Thuận đang ngập khoảng 35 cm.",
]

_TARGET_PAGE_SHORT_NAMES = {
    "PAGE_MAP": "Bản đồ",
    "PAGE_WEATHER": "Thời tiết",
    "PAGE_HYDROLOGY": "Thủy văn",
    "PAGE_AI_REPORT": "Trợ lý & Báo ngập",
}

_TARGET_PAGE_LABELS = {
    "PAGE_MAP": "Mở Tab Bản đồ & Tìm đường",
    "PAGE_WEATHER": "Mở Tab Thời tiết",
    "PAGE_HYDROLOGY": "Mở Tab Thủy văn & Địa hình",
}


def _latest_user_query(messages: Sequence[Any]) -> str:
    for msg in reversed(messages):
        role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", "")
        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", "")
        if role == "user" and str(content or "").strip():
            return str(content).strip()
    return _SAMPLE_CHAT_QUERIES[0]


def _set_hf_chat_query(val: str) -> None:
    st.session_state["hf_chat_query_input"] = val


def render_hf_chat_copilot_panel(messages: Sequence[Any]) -> None:
    """Hiển thị khung phân tích ý định, tóm tắt hội thoại và dịch song ngữ cho Trợ lý Chat."""
    service = HuggingFaceChatCopilotService()

    with st.expander(
        "Trợ lý Chat thông minh (Hugging Face Copilot)",
        icon=":material/smart_toy:",
        expanded=True,
    ):

        p1, p2, p3 = st.columns(3, gap="small")
        p1.button(
            "Mẫu hỏi đường",
            key="hf_chat_preset_route",
            width="stretch",
            on_click=_set_hf_chat_query,
            args=(_SAMPLE_CHAT_QUERIES[0],),
        )
        p2.button(
            "Mẫu hỏi triều/mưa",
            key="hf_chat_preset_weather",
            width="stretch",
            on_click=_set_hf_chat_query,
            args=(_SAMPLE_CHAT_QUERIES[1],),
        )
        p3.button(
            "Mẫu báo ngập",
            key="hf_chat_preset_report",
            width="stretch",
            on_click=_set_hf_chat_query,
            args=(_SAMPLE_CHAT_QUERIES[2],),
        )

        default_query = _latest_user_query(messages)
        user_msg_count = sum(
            1
            for m in messages
            if (m.get("role") if isinstance(m, dict) else getattr(m, "role", "")) == "user"
        )
        if st.session_state.get("_hf_chat_synced_user_count") != user_msg_count:
            st.session_state["_hf_chat_synced_user_count"] = user_msg_count
            if user_msg_count > 0:
                st.session_state["hf_chat_query_input"] = default_query

        if "hf_chat_query_input" in st.session_state:
            query_text = st.text_input(
                "Câu hỏi cần phân loại ý định",
                key="hf_chat_query_input",
                placeholder="Nhập câu hỏi gửi cho Trợ lý Chat...",
            )
        else:
            query_text = st.text_input(
                "Câu hỏi cần phân loại ý định",
                value=default_query,
                key="hf_chat_query_input",
                placeholder="Nhập câu hỏi gửi cho Trợ lý Chat...",
            )

        include_en = st.checkbox(
            "Kèm bản dịch tiếng Anh cho phần tóm tắt",
            key="hf_chat_translate_en",
            value=True,
        )

        b1, b2 = st.columns(2, gap="small")
        run_copilot = b1.button(
            "Phân tích & Tóm tắt Chat (HF)",
            key="btn_hf_chat_copilot",
            type="primary",
            width="stretch",
        )
        run_intent_only = b2.button(
            "Chỉ phân loại ý định",
            key="btn_hf_chat_intent_only",
            width="stretch",
        )

        if run_copilot:
            bundle = service.analyze_chat_turn(
                query_text,
                messages,
                include_translation=include_en,
                translation_direction="vi-en",
            )
            st.session_state["hf_chat_last_intent"] = bundle.intent
            st.session_state["hf_chat_last_summary"] = bundle.summary
            st.session_state["hf_chat_last_translation"] = bundle.translation
            st.rerun()
        elif run_intent_only:
            st.session_state["hf_chat_last_intent"] = service.classify_chat_intent(query_text)
            st.rerun()

        intent_res = st.session_state.get("hf_chat_last_intent")
        if intent_res is not None:
            m1, m2, m3 = st.columns(3, gap="small")
            m1.metric("Ý định chính", intent_res.top_intent_vi)
            m2.metric("Độ tin cậy", f"{intent_res.confidence * 100:.1f}%")
            m3.metric("Tab gợi ý", _TARGET_PAGE_SHORT_NAMES.get(intent_res.target_page, intent_res.target_page))
            st.caption(f"Gợi ý xử lý: {intent_res.action_hint}")
            if intent_res.intent_scores:
                for item in intent_res.intent_scores[:3]:
                    score_val = min(1.0, max(0.0, float(item["score"])))
                    st.progress(score_val, text=f"{t(str(item['label_vi']))}: {score_val * 100:.1f}%")

            nav_label = _TARGET_PAGE_LABELS.get(intent_res.target_page)
            if nav_label and st.button(nav_label, key="btn_hf_chat_jump_tab", icon=":material/open_in_new:"):
                st.session_state["page_pending"] = intent_res.target_page
                st.rerun()

        summary_res = st.session_state.get("hf_chat_last_summary")
        if summary_res is not None:
            st.divider()
            st.markdown(f"**Tóm tắt mạch hội thoại ({summary_res.message_count} lượt tin nhắn):**")
            st.write(summary_res.summary_text)
            if summary_res.key_points:
                for pt in summary_res.key_points:
                    st.caption(f"• {pt}")

        trans_res = st.session_state.get("hf_chat_last_translation")
        if trans_res is not None and trans_res.translated_text:
            st.info(f"**English Summary:**\n\n{trans_res.translated_text}")
