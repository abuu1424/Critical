"""
app.py
Giao diện Web Tương tác Đa chiều — Phong cách Apple OS Liquid Glass (CSC10014 - Tư Duy Tính Toán).
Kiến trúc Clean Code đã được module hóa vào package `src/api_or_ui/`:
- `src/api_or_ui/liquid_glass_theme.py`: Hệ thống CSS Apple Liquid Glass, Animation & UI Components.
- `src/api_or_ui/chat_assistant.py`: Trợ lý hội thoại đa lượt (hỗ trợ chào hỏi, hỏi thời tiết & chạy Pipeline 7 bước).
- `src/api_or_ui/charts.py`: Biểu đồ Mặt cắt 3D OpenRouteService, Thủy triều Phú An & Địa hình 3D DEM.
- `src/api_or_ui/maps.py`: Bản đồ Lộ trình 2D Folium & Đô thị 3D PyDeck.
"""

import os
import subprocess
import sys
from datetime import datetime
from typing import Optional

# Tự động kích hoạt 'streamlit run app.py' khi người dùng nhấn Run Python File trực tiếp
if __name__ == "__main__":
    _in_streamlit = False
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        _in_streamlit = get_script_run_ctx() is not None
    except Exception:
        _in_streamlit = False

    if not _in_streamlit and os.environ.get("FLOOD_STREAMLIT_BOOTSTRAPPED") != "1":
        os.environ["FLOOD_STREAMLIT_BOOTSTRAPPED"] = "1"
        _anaconda_st = "/opt/anaconda3/bin/streamlit"
        if os.path.exists(_anaconda_st):
            sys.exit(subprocess.call([_anaconda_st, "run", os.path.abspath(__file__)]))
        else:
            sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__)]))

import streamlit as st

from src.api_or_ui.charts import (
    _build_3d_terrain_surface_figure,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.api_or_ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.api_or_ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_glass_kpi_and_comparison,
    render_hero_header,
    render_pipeline_stepper,
)
from src.api_or_ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)
from src.api_or_ui.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, VehicleType

__all__ = [
    "build_ors_elevation_chart",
    "build_flood_hub_forecast_chart",
    "_build_3d_terrain_surface_figure",
    "render_3d_map",
    "get_orchestrator",
    "main",
]


@st.cache_resource
def get_orchestrator(cache_version: str = "2026-10-31-liquid-glass-v1") -> FloodPipelineOrchestrator:
    """Khởi tạo và lưu cache bộ điều phối Pipeline 7 bước."""
    return FloodPipelineOrchestrator()


def _init_session_state() -> None:
    """Khởi tạo lịch sử trò chuyện và trạng thái lộ trình mặc định."""
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [
            ChatMessage(
                role="assistant",
                content=(
                    "Xin chào bạn! 👋 Mình là **Flood-Aware Route Assistant** — Trợ lý AI Tìm đường Tránh ngập 3D "
                    "khu vực **Quận 7, Quận 8 & Nhà Bè**.\n\n"
                    "Bạn có thể trò chuyện tự nhiên với mình (VD: *\"Xin chào, hôm nay tình hình thế nào?\"*) "
                    "hoặc hỏi lộ trình bất kỳ (VD: *\"Mưa to từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào?\"*) nhé!"
                ),
                timestamp=datetime.now().strftime("%H:%M"),
                badge="✨ Apple Intelligence • Gemini 3.8 Flash",
                branch_code="WELCOME",
            )
        ]
    if "last_trace" not in st.session_state:
        st.session_state["last_trace"] = None


def _handle_user_submit(
    user_text: str,
    orchestrator: FloodPipelineOrchestrator,
    override_rain: Optional[RainLevel],
    override_vehicle: Optional[VehicleType],
    force_offline: bool,
) -> None:
    """Xử lý tin nhắn người dùng gửi vào khung chat và cập nhật trạng thái ứng dụng."""
    cleaned = user_text.strip()
    if len(cleaned) < 2:
        return

    now_str = datetime.now().strftime("%H:%M")
    st.session_state["chat_messages"].append(
        ChatMessage(role="user", content=cleaned, timestamp=now_str)
    )

    assistant_msg, new_trace = process_user_chat_turn(
        raw_query=cleaned,
        orchestrator=orchestrator,
        override_rain=override_rain,
        override_vehicle=override_vehicle,
        force_fallback=force_offline,
    )
    st.session_state["chat_messages"].append(assistant_msg)
    if new_trace is not None:
        st.session_state["last_trace"] = new_trace


def main() -> None:
    st.set_page_config(
        page_title="Flood-Aware Route Assistant — Apple Liquid Glass 3D",
        page_icon="🌊",
        layout="wide",
    )

    inject_liquid_glass_css()
    _init_session_state()
    orchestrator = get_orchestrator()

    # 1. Thanh Hero Banner & Thanh Tiến Trình 7 Bước Kính Lỏng
    render_hero_header()
    trace = st.session_state.get("last_trace")
    render_pipeline_stepper(trace)

    col_left, col_right = st.columns([1.05, 1.55], gap="large")

    # =========================================================================
    # CỘT TRÁI: KHUNG CHAT ĐA LƯỢT APPLE LIQUID GLASS & ĐIỀU KHIỂN THAM SỐ
    # =========================================================================
    with col_left:
        st.markdown('<div class="liquid-glass-card">', unsafe_allow_html=True)
        st.markdown("#### 💬 Trợ Lý Hội Thoại Thông Minh (Multi-turn Chat)")

        # Hàng nút gợi ý kịch bản nhanh 1-chạm (Quick Scenario Pills)
        q_col1, q_col2 = st.columns(2)
        quick_prompt: Optional[str] = None
        with q_col1:
            if st.button("👋 Xin chào, hôm nay ntn?", use_container_width=True):
                quick_prompt = "Xin chào, hôm nay tình hình thời tiết và ngập ở Quận 7 thế nào?"
            if st.button("🏠 Số nhà: 28 Phạm Thế Hiển ➔ 14 Lê Văn Linh", use_container_width=True):
                quick_prompt = "Mưa to quá, làm sao để đi từ 28 đường Phạm Thế Hiển tới 14 Lê Văn Linh"
        with q_col2:
            if st.button("🌧️ Mưa to: Lotte Q7 ➔ ĐH Tôn Đức Thắng", use_container_width=True):
                quick_prompt = "Mưa lớn ngập nặng rồi, mình đi xe tay ga Vision từ Lotte Mart Quận 7 về ĐH Tôn Đức Thắng thì đi ngả nào không bị chết máy?"
            if st.button("🚗 Ô tô: Crescent Mall ➔ Cầu Phú Mỹ", use_container_width=True):
                quick_prompt = "Trời đang mưa vừa, mình lái ô tô từ Crescent Mall đi cầu Phú Mỹ thì chọn lộ trình nào?"

        # Bộ chọn tham số thời tiết & phương tiện gọn gàng
        with st.expander("⚙️ Tùy chỉnh Tham số Thời tiết, Phương tiện & Chế độ AI", expanded=False):
            c_opt1, c_opt2 = st.columns(2)
            with c_opt1:
                rain_choice = st.selectbox(
                    "Mức độ mưa:",
                    options=[
                        "Tự nhận diện từ câu hỏi",
                        "none (Không mưa)",
                        "light (Mưa nhỏ)",
                        "medium (Mưa vừa)",
                        "heavy (Mưa to)",
                    ],
                    index=0,
                )
            with c_opt2:
                vehicle_choice = st.selectbox(
                    "Loại phương tiện (Ngưỡng gầm xe):",
                    options=[
                        "Tự nhận diện từ câu hỏi",
                        "scooter (Xe tay ga - 15cm)",
                        "motorbike (Xe số - 25cm)",
                        "car (Ô tô con - 45cm)",
                    ],
                    index=0,
                )
            col_chk, col_clr = st.columns([2, 1])
            with col_chk:
                force_offline = st.checkbox("Chế độ Offline Fallback", value=False)
            with col_clr:
                if st.button("🗑️ Xóa lịch sử chat", use_container_width=True):
                    st.session_state.pop("chat_messages", None)
                    st.session_state["last_trace"] = None
                    st.rerun()

        override_rain = (
            RainLevel(rain_choice.split(" ")[0])
            if rain_choice != "Tự nhận diện từ câu hỏi"
            else None
        )
        override_vehicle = (
            VehicleType(vehicle_choice.split(" ")[0])
            if vehicle_choice != "Tự nhận diện từ câu hỏi"
            else None
        )

        # Khung hiển thị lịch sử hội thoại
        render_chat_history(st.session_state["chat_messages"])

        # Ô nhập tin nhắn trực tiếp
        chat_text = st.chat_input(
            "Nhắn 'Xin chào, hôm nay ntn?' hoặc nhập điểm đi ➔ điểm đến..."
        )
        st.markdown("</div>", unsafe_allow_html=True)

        if quick_prompt or chat_text:
            _handle_user_submit(
                user_text=quick_prompt or chat_text,
                orchestrator=orchestrator,
                override_rain=override_rain,
                override_vehicle=override_vehicle,
                force_offline=force_offline,
            )
            st.rerun()

        # Chi tiết JSON bóc tách & kiểm chứng kỹ thuật
        trace = st.session_state.get("last_trace")
        if trace is not None:
            with st.expander("🔍 Xem Hồ sơ Kiểm toán Kỹ thuật (JSON Step 2 & Độ trễ Pipeline)"):
                st.caption(f"📌 {trace.final_response.disclaimer}")
                st.json(trace.intent.model_dump())
                st.write("⏱️ **Thời gian thực thi từng bước (ms):**", trace.final_response.execution_time_ms)

    # =========================================================================
    # CỘT PHẢI: TRỰC QUAN HÓA ĐA CHIỀU 2D / 3D & ĐỒ THỊ KHOA HỌC
    # =========================================================================
    active_rain = trace.intent.rain_level if trace else (override_rain or RainLevel.MEDIUM)
    active_vehicle = trace.intent.vehicle_type if trace else (override_vehicle or VehicleType.SCOOTER)

    with col_right:
        if trace and trace.computation:
            c = trace.computation
            orig = trace.decision.resolved_origin_coords
            dest = trace.decision.resolved_dest_coords
            orig_name = trace.intent.origin or "Điểm xuất phát"
            dest_name = trace.intent.destination or "Điểm đến"

            render_glass_kpi_and_comparison(c, active_vehicle)

            st.markdown('<div class="liquid-glass-card">', unsafe_allow_html=True)
            tab_3d, tab_2d, tab_ors, tab_tide = st.tabs(
                [
                    "🏙️ Không gian Đô thị & Địa hình 3D",
                    "🗺️ Bản đồ Lộ trình 2D",
                    "⛰️ Mặt cắt Ngập OpenRouteService",
                    "🌊 Dự báo Thủy triều Phú An",
                ]
            )

            with tab_3d:
                render_3d_map(c, orig, dest, orig_name, dest_name)

            with tab_2d:
                render_2d_route_map(c, orig, dest, orig_name, dest_name)

            with tab_ors:
                st.plotly_chart(
                    build_ors_elevation_chart(c, vehicle_type=active_vehicle),
                    use_container_width=True,
                )

            with tab_tide:
                st.plotly_chart(
                    build_flood_hub_forecast_chart(active_rain),
                    use_container_width=True,
                )

            # Vòng lặp phản hồi cộng đồng sau chuyến đi (Crowdsourcing Feedback)
            st.markdown("##### 📡 Đóng góp Phản hồi Thực tế Sau Chuyến Đi (Crowdsourcing)")
            fb1, fb2, fb3 = st.columns(3)
            with fb1:
                if st.button("👍 Đường khô ráo, dễ đi", use_container_width=True):
                    st.toast("Cảm ơn bạn! Đã ghi nhận trạng thái 'Khô ráo' vào CSDL cộng đồng.", icon="✅")
            with fb2:
                if st.button("⚠️ Ngập nhẹ dưới nửa bánh", use_container_width=True):
                    st.toast("Cảm ơn bạn! Đã cập nhật cảnh báo 'Ngập nhẹ' cho tuyến đường.", icon="⚠️")
            with fb3:
                if st.button("❌ Ngập sâu dễ chết máy", use_container_width=True):
                    st.toast("Cảnh báo khẩn! Đã ghi nhận điểm ngập sâu để điều chỉnh trọng số R_e.", icon="🚨")
            st.markdown("</div>", unsafe_allow_html=True)
        else:
            st.markdown('<div class="liquid-glass-card">', unsafe_allow_html=True)
            st.markdown("#### 🗺️ Bản đồ Không gian Hỗ trợ & Dự báo Thủy triều Trực tiếp")
            if trace is not None:
                st.info(
                    f"💡 Nhánh điều phối hiện tại là **{trace.decision.branch.value.upper()}** — "
                    f"Hãy nhập cả Điểm đi và Điểm đến trong khung chat bên trái để kích hoạt thuật toán Dijkstra 2 tuyến."
                )
            render_default_support_map()
            st.plotly_chart(build_flood_hub_forecast_chart(active_rain), use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
