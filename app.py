"""
app.py
Giao dien Web Tuong Tac Streamlit cho Do an Flood-Aware Route Assistant (CSC10014).
Ket noi truc tiep voi FloodPipelineOrchestrator (Pipeline 7 buoc), ban do Folium 2D
va bieu do mat cat doc 2D Plotly (Elevation Profile).
"""

import streamlit as st
import folium
from streamlit_folium import st_folium
import plotly.graph_objects as go

from src.api_or_ui.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import RainLevel, RouteBranch


st.set_page_config(
    page_title="Flood-Aware Route Assistant (Quận 7)",
    page_icon="🌊",
    layout="wide",
)


@st.cache_resource
def get_orchestrator() -> FloodPipelineOrchestrator:
    return FloodPipelineOrchestrator()


def build_elevation_chart(computation) -> go.Figure:
    """Dung bieu do mat cat doc 2D (Elevation Profile) bang Plotly."""
    fig = go.Figure()

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile

    if short_pts:
        fig.add_trace(
            go.Scatter(
                x=[p.cumulative_distance_m for p in short_pts],
                y=[p.elevation_m for p in short_pts],
                mode="lines+markers",
                name="Tuyến ngắn nhất (P_short - Rủi ro cao)",
                line=dict(color="#e74c3c", width=3, dash="dash"),
            )
        )
    if safe_pts:
        fig.add_trace(
            go.Scatter(
                x=[p.cumulative_distance_m for p in safe_pts],
                y=[p.elevation_m for p in safe_pts],
                mode="lines+markers",
                name="Tuyến tránh ngập (P_safe - An toàn)",
                line=dict(color="#27ae60", width=3),
            )
        )

    # Duong canh bao ron ngap (Cao do < 1.8m)
    fig.add_hline(
        y=1.8,
        line_dash="dot",
        line_color="blue",
        annotation_text="Ngưỡng trũng tích nước (1.8m)",
        annotation_position="bottom right",
    )

    fig.update_layout(
        title="Biểu đồ Mặt cắt Dọc Địa hình (3D Elevation Profile - Trục Z)",
        xaxis_title="Khoảng cách tích lũy dọc tuyến (m)",
        yaxis_title="Cao độ mặt đường ước lượng (m)",
        height=340,
        margin=dict(l=20, r=20, t=45, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def main():
    st.title("🌊 Flood-Aware Route Assistant — Trợ Lý Tìm Đường Tránh Ngập")
    st.caption(
        "Môn học: CSC10014 - Tư Duy Tính Toán | Khu vực hỗ trợ: Quận 7, Quận 8, Nhà Bè (TP.HCM)"
    )

    orchestrator = get_orchestrator()

    # Chia layout 2 cot: Cot trai nhap lieu & tham so, Cot phai ban do & ket qua
    col_left, col_right = st.columns([1, 1.6], gap="large")

    with col_left:
        st.subheader("💬 1. Nhập yêu cầu của bạn")
        raw_query = st.text_area(
            "Nhập câu hỏi tiếng Việt tự nhiên:",
            value="",
            height=90,
            placeholder="VD: Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?",
        )

        rain_choice = st.selectbox(
            "Tùy chỉnh mức mưa (hoặc để AI tự nhận diện từ câu hỏi):",
            options=["Tự nhận diện từ câu hỏi", "none (Không mưa)", "light (Mưa nhỏ)", "medium (Mưa vừa)", "heavy (Mưa to)"],
            index=0,
        )
        force_offline = st.checkbox("Chạy chế độ Offline Fallback (Không gọi Gemini API)", value=False)

        run_btn = st.button("🚀 Phân tích & Tìm lộ trình (Pipeline 7 bước)", type="primary", use_container_width=True)

    if run_btn:
        if not raw_query or len(raw_query.strip()) < 2:
            st.warning("Vui lòng nhập câu hỏi (ít nhất 2 ký tự) trước khi bấm Phân tích!")
        else:
            override_rain = None
            if rain_choice != "Tự nhận diện từ câu hỏi":
                rain_code = rain_choice.split(" ")[0]
                override_rain = RainLevel(rain_code)

            st.session_state["last_trace"] = orchestrator.run(
                raw_query=raw_query,
                override_rain_level=override_rain,
                force_fallback=force_offline,
            )

    trace = st.session_state.get("last_trace")

    with col_left:
        st.divider()
        st.subheader("🔍 2. Kết quả Pipeline 7 Bước")
        if trace is None:
            st.info("Hãy nhập câu hỏi của bạn vào ô phía trên và nhấn nút **Phân tích & Tìm lộ trình**.")
        else:
            branch_badge = {
                RouteBranch.COMPUTE: "🟢 COMPUTE (Đủ điều kiện tính lộ trình)",
                RouteBranch.WARN: "🟠 WARN (Cảnh báo rủi ro cao)",
                RouteBranch.CLARIFY: "🔵 CLARIFY (Cần bổ sung thông tin)",
                RouteBranch.REPORT: "🟣 REPORT (Ghi nhận báo ngập cộng đồng)",
                RouteBranch.REFUSE: "🔴 REFUSE (Từ chối yêu cầu vi phạm)",
            }
            st.markdown(f"**Nhánh điều phối (`Step 3 - ROUTE`):** {branch_badge.get(trace.decision.branch, trace.decision.branch.value)}")
            st.markdown(trace.final_response.natural_language_answer)
            st.info(trace.final_response.disclaimer)

            with st.expander("Xem chi tiết JSON Bóc tách (Step 2 - UNDERSTAND) & Thời gian thực thi"):
                st.json(trace.intent.model_dump())
                st.write("⏱️ **Thời gian chạy từng bước (ms):**", trace.final_response.execution_time_ms)

    with col_right:
        if trace and trace.computation:
            c = trace.computation
            st.subheader("📊 3. So sánh Định lượng 2 Tuyến đường")
            k1, k2, k3 = st.columns(3)
            k1.metric(
                "Tuyến ngắn nhất (P_short)",
                f"{c.shortest_path.total_length_m:.0f} m",
                f"Rủi ro ngập: {c.shortest_path.average_risk_score*100:.0f}%",
                delta_color="inverse",
            )
            k2.metric(
                "Tuyến tránh ngập (P_safe)",
                f"{c.flood_aware_path.total_length_m:.0f} m",
                f"+{c.distance_overhead_m:.0f}m (+{c.distance_overhead_percent:.1f}%)",
                delta_color="off",
            )
            k3.metric(
                "Mức giảm rủi ro ngập",
                f"-{c.risk_reduction_percent:.1f}%",
                f"Còn {c.flood_aware_path.average_risk_score*100:.0f}% rủi ro",
            )

            # Ban do Folium (Dung Google Maps tiles de hien thi nen ban do ro net)
            orig = trace.decision.resolved_origin_coords
            dest = trace.decision.resolved_dest_coords
            m = folium.Map(
                location=[(orig[0] + dest[0]) / 2, (orig[1] + dest[1]) / 2],
                zoom_start=14,
                tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
                attr="Google Maps",
            )
            folium.PolyLine(
                c.shortest_path.coordinates,
                color="#e74c3c",
                weight=6,
                opacity=0.8,
                dash_array="8, 8",
                tooltip="Tuyến ngắn nhất (Rủi ro cao)",
            ).add_to(m)
            folium.PolyLine(
                c.flood_aware_path.coordinates,
                color="#27ae60",
                weight=7,
                opacity=0.9,
                tooltip="Tuyến tránh ngập (Khuyến nghị)",
            ).add_to(m)
            folium.Marker(orig, popup=f"Xuất phát: {trace.intent.origin}", icon=folium.Icon(color="blue", icon="play")).add_to(m)
            folium.Marker(dest, popup=f"Đích đến: {trace.intent.destination}", icon=folium.Icon(color="green", icon="flag")).add_to(m)

            st_folium(m, width=750, height=380, returned_objects=[])
            st.plotly_chart(build_elevation_chart(c), use_container_width=True)
        else:
            st.subheader("🗺️ Bản đồ Khu vực Hỗ trợ (Quận 7, Quận 8, Nhà Bè)")
            if trace is not None:
                st.warning(
                    f"Nhánh hiện tại là **{trace.decision.branch.value.upper()}** nên hệ thống không kích hoạt thuật toán Dijkstra."
                )
            m_default = folium.Map(
                location=[10.7380, 106.7020],
                zoom_start=14,
                tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
                attr="Google Maps",
            )
            st_folium(m_default, width=750, height=450, returned_objects=[])


if __name__ == "__main__":
    main()

