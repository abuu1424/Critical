"""Flood-Aware Route Assistant — giao diện Web Streamlit.

Chạy:  streamlit run app.py

Phụ trách giao diện & trực quan hóa: Phạm Thành Lâm (Nhóm 01, CSC10014).
Toàn bộ dữ liệu đi qua ``src/frontend/backend_adapter.py``; app.py chỉ lo hiển thị.

Bố cục: cột trái để nhập, cột phải để xem kết quả.
Kết quả = 1 thẻ (câu trả lời + chỉ số) + 3 tab (Bản đồ / Mặt cắt dọc / Chi tiết) + phản hồi.
"""

from __future__ import annotations

from datetime import time

import streamlit as st
from streamlit_folium import st_folium

from src.frontend import styles, theme
from src.frontend.backend_adapter import run_query, submit_feedback
from src.frontend.demo_data import DEMO_SCENARIOS
from src.frontend.elevation_profile import PLOTLY_CONFIG, build_elevation_figure
from src.frontend.kpi import compute_kpis
from src.frontend.map_view import build_route_map
from src.frontend.view_models import FeedbackLevel, RainLevel, RouteResult, UiRequest, Vehicle

st.set_page_config(page_title="Trợ lý tìm đường tránh ngập", page_icon="🌧️", layout="wide")
st.markdown(styles.GLOBAL_CSS, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Trạng thái phiên
# ---------------------------------------------------------------------------

DEFAULTS = {
    "q": "",
    "vehicle": Vehicle.SCOOTER,
    "rain": RainLevel.DRY,
    "depart": time(7, 30),
    "result": None,
    "feedback_done": {},
    "run_pending": False,
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)


# Nhãn ngắn cho các nút "Thử nhanh" (đủ chỗ trên một hàng)
SCENARIO_SHORT = {
    "Trời khô ráo": "Khô ráo",
    "Mưa lớn": "Mưa lớn",
    "Mưa lớn kèm triều cường": "Mưa + triều",
}


def load_scenario(name: str) -> None:
    sc = DEMO_SCENARIOS[name]
    st.session_state.q = sc["question"]
    st.session_state.vehicle = sc["vehicle"]
    st.session_state.rain = sc["rain"]
    st.session_state.depart = sc["depart_time"]
    st.session_state.run_pending = True


def on_pick_scenario() -> None:
    name = st.session_state.get("scenario_pick")
    if name:
        load_scenario(name)
    st.session_state.scenario_pick = None  # bấm lại cùng kịch bản vẫn chạy được


def queue_run() -> None:
    st.session_state.run_pending = True


def execute_query() -> None:
    question = st.session_state.q.strip()
    if not question:
        st.session_state.form_error = "Nhập câu hỏi trước khi tìm đường, ví dụ: “Từ RMIT về Cầu Kênh Tẻ đi đường nào?”"
        return
    st.session_state.form_error = None
    req = UiRequest(
        question=question,
        vehicle=st.session_state.vehicle,
        rain=st.session_state.rain,
        depart_time=st.session_state.depart,
    )
    with st.spinner("Đang tính hai tuyến đường…"):
        st.session_state.result = run_query(req)


def on_feedback(result: RouteResult) -> None:
    value = st.session_state.get(f"fb_{result.query_id}")
    if not value:
        return
    level = FeedbackLevel(value)
    where = submit_feedback(result, level, route_kind="safe")
    st.session_state.feedback_done[result.query_id] = level.value
    if where == "local-file":
        st.session_state.pending_toast = "Đã lưu phản hồi vào file dự phòng (chưa kết nối CSDL)."


# ---------------------------------------------------------------------------
# Cột trái: nhập liệu
# ---------------------------------------------------------------------------


def render_controls() -> None:
    with st.form("ask", border=False):
        st.text_area(
            "Câu hỏi",
            key="q",
            height=96,
            max_chars=500,
            placeholder="Ví dụ: Mưa to, từ RMIT về Cầu Kênh Tẻ đi đường nào đỡ ngập?",
        )
        st.segmented_control(
            "Phương tiện",
            options=list(Vehicle),
            format_func=lambda v: v.label,
            key="vehicle",
            help="Ngưỡng ngập an toàn: xe tay ga 15 cm, xe số 25 cm, ô tô 45 cm.",
            selection_mode="single",
            required=True,
        )
        rain_col, time_col = st.columns([1.35, 1])
        rain_col.selectbox("Mức mưa", options=list(RainLevel), format_func=lambda r: r.label, key="rain")
        time_col.time_input("Giờ xuất phát", key="depart", step=900)
        st.form_submit_button("Tìm đường", type="primary", width="stretch", on_click=queue_run)
    if st.session_state.get("form_error"):
        st.error(st.session_state.form_error)

    st.pills(
        "Thử nhanh",
        options=list(DEMO_SCENARIOS),
        format_func=lambda name: SCENARIO_SHORT.get(name, name),
        key="scenario_pick",
        on_change=on_pick_scenario,
        selection_mode="single",
    )


# ---------------------------------------------------------------------------
# Cột phải: kết quả
# ---------------------------------------------------------------------------

ROUTE_LEGEND = [
    ("Tuyến ngắn nhất", theme.SHORT, "dashed"),
    ("Tuyến an toàn", theme.SAFE, "solid"),
]


def render_map_tab(result: RouteResult) -> None:
    st.markdown(
        styles.legend_html(
            ROUTE_LEGEND
            + [
                (f"Ngập dưới ngưỡng {result.vehicle.max_depth_cm:.0f} cm", theme.AMBER, "dot"),
                ("Ngập vượt ngưỡng", theme.DANGER, "dot"),
            ]
        ),
        unsafe_allow_html=True,
    )
    st_folium(build_route_map(result), height=460, use_container_width=True, returned_objects=[], key=f"map_{result.query_id}")


def render_profile_tab(result: RouteResult) -> None:
    st.markdown(
        styles.legend_html(
            ROUTE_LEGEND
            + [
                ("Nước đọng", theme.WATER, "solid"),
                ("Mực nước dự báo", theme.DANGER, "solid"),
                (f"Ngưỡng ngập {result.vehicle.label.lower()}", theme.DANGER, "dotted"),
            ]
        ),
        unsafe_allow_html=True,
    )
    st.plotly_chart(build_elevation_figure(result), width="stretch", config=PLOTLY_CONFIG)
    st.caption("Rê chuột lên đường để xem cao độ mặt đất, độ sâu nước và tên đường tại từng điểm.")


def render_details_tab(result: RouteResult) -> None:
    rows = []
    for label, r in (("Tuyến ngắn nhất", result.p_short), ("Tuyến an toàn", result.p_safe)):
        rows.append(
            {
                "Tuyến": label,
                "Đi qua": ", ".join(r.road_names),
                "Dài (km)": round(r.length_m / 1000, 2),
                "Thời gian (phút)": round(r.eta_min, 1),
                "Ngập sâu nhất (cm)": round(r.max_depth_cm),
                "Chiều dài có nước (m)": round(r.flooded_length_m),
                "Điểm rủi ro": round(r.risk_score, 2),
            }
        )
    st.dataframe(rows, hide_index=True, width="stretch")
    meta = [
        f"Phương tiện: {result.vehicle.label}",
        f"Mưa: {result.rain.label}",
        f"Giờ xuất phát: {result.depart_time.strftime('%H:%M')}",
    ]
    if result.tide_level_m is not None:
        meta.append(f"Mực triều Phú An: {result.tide_level_m:.2f} m")
    if result.latency_ms is not None:
        meta.append(f"Thời gian xử lý: {result.latency_ms:.0f} ms")
    if result.query_id:
        meta.append(f"Mã truy vấn: {result.query_id}")
    st.caption(" · ".join(meta))


def render_feedback(result: RouteResult) -> None:
    done = st.session_state.feedback_done.get(result.query_id)
    if done:
        st.caption(f"Đã gửi phản hồi “{FeedbackLevel(done).label}”. Cảm ơn bạn.")
        return
    st.pills(
        "Sau chuyến đi, đường thực tế thế nào?",
        options=[lv.value for lv in FeedbackLevel],
        format_func=lambda v: FeedbackLevel(v).label,
        key=f"fb_{result.query_id}",
        on_change=on_feedback,
        args=(result,),
        selection_mode="single",
    )


def render_results(result: RouteResult | None) -> None:
    if result is None:
        st.markdown(styles.intro_card_html(), unsafe_allow_html=True)
        st_folium(build_route_map(None), height=460, use_container_width=True, returned_objects=[], key="map_empty")
        return

    kpis = compute_kpis(result.p_short, result.p_safe) if result.has_routes else None
    st.markdown(styles.result_card_html(result, kpis), unsafe_allow_html=True)

    if not result.has_routes:
        st_folium(build_route_map(result), height=420, use_container_width=True, returned_objects=[], key=f"map_{result.query_id}")
        return

    tab_map, tab_profile, tab_details = st.tabs(["Bản đồ", "Mặt cắt dọc", "Chi tiết"])
    with tab_map:
        render_map_tab(result)
    with tab_profile:
        render_profile_tab(result)
    with tab_details:
        render_details_tab(result)
    render_feedback(result)


# ---------------------------------------------------------------------------
# Bố cục trang
# ---------------------------------------------------------------------------

# Mở thẳng kịch bản qua link, ví dụ: http://localhost:8501/?scenario=2 (1, 2 hoặc 3)
_sc = st.query_params.get("scenario")
if _sc and not st.session_state.get("scenario_loaded"):
    st.session_state.scenario_loaded = True
    names = list(DEMO_SCENARIOS)
    if _sc.isdigit() and 1 <= int(_sc) <= len(names):
        load_scenario(names[int(_sc) - 1])

if st.session_state.get("pending_toast"):
    st.toast(st.session_state.pop("pending_toast"))

if st.session_state.run_pending:
    st.session_state.run_pending = False
    execute_query()

result: RouteResult | None = st.session_state.result
st.markdown(styles.header_html(result.source if result else None), unsafe_allow_html=True)

col_ctrl, col_main = st.columns([1, 2.5], gap="large")
with col_ctrl:
    render_controls()
with col_main:
    render_results(result)

st.markdown(f'<div class="far-disclaimer">{styles.DISCLAIMER}</div>', unsafe_allow_html=True)
