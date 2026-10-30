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
    """Dung bieu do mat cat doc 2D than thien voi nguoi dung (Elevation Profile + 3 tang canh bao ngap)."""
    fig = go.Figure()

    # 3 Vung canh bao truc quan theo do cao & muc ngap
    # Vung Do: < 1.8m (Ngap sau lut po > 25cm)
    fig.add_hrect(
        y0=1.0, y1=1.8,
        fillcolor="rgba(231, 76, 60, 0.16)",
        line_width=0,
        annotation_text="🔴 VÙNG NGUY HIỂM: Ngập sâu lút pô (>25cm - Xe ga dễ chết máy)",
        annotation_position="bottom left",
        annotation_font=dict(size=11, color="#e74c3c")
    )
    # Vung Vang: 1.8m - 2.2m (Ngap nua banh 10-20cm)
    fig.add_hrect(
        y0=1.8, y1=2.2,
        fillcolor="rgba(241, 196, 15, 0.13)",
        line_width=0,
        annotation_text="🟡 VÙNG CHÚ Ý: Ngập vừa nửa bánh (10-20cm - Đi chậm)",
        annotation_position="top left",
        annotation_font=dict(size=11, color="#d35400")
    )
    # Vung Xanh: > 2.2m (Cao rao < 10cm)
    fig.add_hrect(
        y0=2.2, y1=2.65,
        fillcolor="rgba(39, 174, 96, 0.13)",
        line_width=0,
        annotation_text="🟢 VÙNG AN TOÀN: Đường cao ráo (<10cm - Xe chạy êm)",
        annotation_position="top left",
        annotation_font=dict(size=11, color="#27ae60")
    )

    short_pts = computation.shortest_path.elevation_profile
    safe_pts = computation.flood_aware_path.elevation_profile

    def get_status_desc(sink_depth_m: float) -> str:
        depth_cm = sink_depth_m * 100
        if depth_cm >= 25:
            return f"Ngập sâu ~{depth_cm:.0f}cm (Nguy cơ chết máy!)"
        elif depth_cm >= 10:
            return f"Ngập vừa ~{depth_cm:.0f}cm (Nửa bánh xe)"
        return f"Khô ráo / Mép lốp ~{depth_cm:.0f}cm"

    if short_pts:
        custom_short = [
            ["Tuyến ngắn nhất (P_short)", f"{p.sink_depth_m*100:.0f}", get_status_desc(p.sink_depth_m)]
            for p in short_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=[p.cumulative_distance_m for p in short_pts],
                y=[p.elevation_m for p in short_pts],
                mode="lines+markers",
                name="🔴 Tuyến ngắn nhất (Đi qua rốn ngập)",
                line=dict(color="#e74c3c", width=3.5, dash="dash"),
                marker=dict(size=6, color="#c0392b"),
                customdata=custom_short,
                hovertemplate="<b>%{customdata[0]}</b><br>📍 Cách điểm xuất phát: %{x:.0f}m<br>⛰️ Cao độ mặt đường: %{y:.2f}m<br>🌊 Tình trạng: %{customdata[2]}<extra></extra>",
            )
        )

    if safe_pts:
        custom_safe = [
            ["Tuyến tránh ngập (P_safe)", f"{p.sink_depth_m*100:.0f}", get_status_desc(p.sink_depth_m)]
            for p in safe_pts
        ]
        fig.add_trace(
            go.Scatter(
                x=[p.cumulative_distance_m for p in safe_pts],
                y=[p.elevation_m for p in safe_pts],
                mode="lines+markers",
                name="🟢 Tuyến tránh ngập (Khuyến nghị an toàn)",
                line=dict(color="#27ae60", width=4),
                marker=dict(size=6, color="#1e8449"),
                customdata=custom_safe,
                hovertemplate="<b>%{customdata[0]}</b><br>📍 Cách điểm xuất phát: %{x:.0f}m<br>⛰️ Cao độ mặt đường: %{y:.2f}m<br>🌊 Tình trạng: %{customdata[2]}<extra></extra>",
            )
        )

    # Duong canh bao ron ngap (Cao do < 1.8m)
    fig.add_hline(
        y=1.8,
        line_dash="dot",
        line_color="#2980b9",
        line_width=2,
        annotation_text="Ngưỡng trũng tích nước (1.8m)",
        annotation_position="bottom right",
    )

    fig.update_layout(
        title="<b>Biểu đồ Trắc dọc Địa hình & Mực nước so với Bánh xe (Trục Z)</b>",
        xaxis_title="Khoảng cách di chuyển dọc theo tuyến đường (mét)",
        yaxis_title="Cao độ mặt đường (m)",
        yaxis=dict(range=[1.1, 2.6]),
        height=370,
        margin=dict(l=25, r=25, t=50, b=25),
        legend=dict(orientation="h", yanchor="bottom", y=1.03, xanchor="right", x=1),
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

            # The so sanh thuc chien cho nguoi di xe may
            card_col1, card_col2 = st.columns(2)
            with card_col1:
                st.error(
                    f"🔴 **Tuyến ngắn nhất ({c.shortest_path.total_length_m:.0f}m):**\n\n"
                    f"- ⚠️ **Điểm rốn ngập:** Chạy thẳng vào vùng trũng sâu ~**{c.shortest_path.max_sink_depth_m*100:.0f}cm**.\n"
                    f"- 🛵 **Cảnh báo:** Xe tay ga ngập lút pô, nguy cơ chết máy dắt bộ rất cao!"
                )
            with card_col2:
                overhead_min = max(1.0, round(c.distance_overhead_m / 350.0, 1))
                st.success(
                    f"🟢 **Tuyến tránh ngập ({c.flood_aware_path.total_length_m:.0f}m - Khuyên chọn ⭐):**\n\n"
                    f"- ⏱️ **Đánh đổi:** Đi vòng thêm **+{c.distance_overhead_m:.0f}m** (~{overhead_min:.0f} phút đi xe).\n"
                    f"- 🛵 **An toàn:** Giảm **{c.risk_reduction_percent:.0f}% rủi ro**, giữ xe trên gờ cao, chạy êm về nhà!"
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
            st.caption(
                "💡 **Mẹo đọc biểu đồ cho người đi đường:** "
                "Vùng ĐỎ (dưới vạch xanh biển) là vùng trũng đọng nước sâu nguy hiểm (dễ chết máy xe ga). "
                "Tuyến màu XANH LÁ của nhóm chủ động đi vòng qua các gờ đất cao ráo (vùng Vàng và Xanh), giúp xe bạn không bị lọt vào vũng nước sâu."
            )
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

