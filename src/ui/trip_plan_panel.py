"""Giao diện "Lên kế hoạch theo dự báo" trong tab Bản đồ (phần việc của Lâm).

Hai phần: biểu mẫu thu gọn ở cột trái (chọn khung giờ, bật/tắt triều, nút "Lên kế hoạch") và khối kết quả
(giờ đề xuất, bảng các mốc giờ; đánh dấu ô "Xem đường đi" ở dòng nào thì bản đồ vẽ tuyến của giờ đó).
Khi có kế hoạch, tab Bản đồ thu gọn bảng tìm đường và đặt kết quả cạnh bản đồ (xem `app.py`).
Phần tính toán nằm ở `src/planning/trip_planner.py`; nơi này không tự tính gì.
"""

import html
from datetime import datetime, timedelta
from typing import Any, List, Optional

import streamlit as st

from src.planning.trip_planner import (
    MAX_HORIZON_H,
    PEAK_COMPARE_TIMES,
    TIDE_BULLETIN,
    TIDE_OFF,
    PlanResult,
    SlotPlan,
    compare_departure_times,
    plan_trip,
)
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.ui.session_actions import run_route_search_from_form
from src.ui.i18n import current_lang, t as _translate
from src.ui.vn_time import now_vn


def tr(text: str) -> str:
    """Dịch một nhãn theo ngôn ngữ đang chọn bằng từ điển của i18n (tiếng Việt giữ nguyên)."""
    return _translate(text, current_lang())


_RAIN_LABEL = {
    RainLevel.NONE: "Không mưa",
    RainLevel.LIGHT: "Mưa nhỏ",
    RainLevel.MEDIUM: "Mưa vừa",
    RainLevel.HEAVY: "Mưa lớn",
}
_CONF_LABEL = {"high": "Cao", "medium": "Vừa", "low": "Thấp"}
_REASON_LABEL = {
    "high_tide": "triều cao",
    "heavy_rain": "mưa lớn",
    "over_clearance": "nước vượt ngưỡng xe",
    "not_verified": "tuyến chưa đạt kiểm chứng",
    "no_route": "không tìm được tuyến",
}
_PLAN_KEY = "trip_plan"
_APPLIED_KEY = "trip_plan_applied"
PLAN_SHOW_FORM_KEY = "trip_plan_show_form"  # đang có kế hoạch mà người dùng mở lại bảng tìm đường


def _hour_options(now: datetime) -> List[str]:
    base = now.replace(minute=0, second=0, microsecond=0)
    return [(base + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M") for i in range(MAX_HORIZON_H)]


def _day_word(when: datetime, today: datetime) -> str:
    delta = (when.date() - today.date()).days
    if delta == 0:
        return "hôm nay"
    if delta == 1:
        return "ngày mai"
    return when.strftime("%d/%m")


def _hour_label(value: str, today: Optional[datetime] = None, lang: Optional[str] = None) -> str:
    """Nhãn giờ trong ô chọn. `lang` được chốt lúc vẽ: Streamlit gọi lại hàm này khi so lựa chọn trình duyệt
    gửi về, nên nhãn phải giống hệt lúc vẽ dù được gọi ở đâu."""
    when = datetime.strptime(value, "%Y-%m-%d %H:%M")
    day = _day_word(when, today or now_vn())
    return f"{when:%H:%M} {_translate(day, lang or current_lang())}"


def _tide_text(slot: SlotPlan) -> str:
    if slot.tide_m is None or slot.tide_source == TIDE_OFF:
        return "—"
    mark = "" if slot.tide_source == TIDE_BULLETIN else "~"
    text = f"{mark}{slot.tide_m:.2f} m"
    return text.replace(".", ",") if current_lang() == "vi" else text


def _depth_text(slot: SlotPlan) -> str:
    return "—" if slot.safe_depth_cm is None else f"{slot.safe_depth_cm:.0f} cm"


def _range_text(first: datetime, last: datetime) -> str:
    return f"{first:%H:%M}" if first == last else f"{first:%H:%M}–{last:%H:%M}"


def render_trip_plan_form(orchestrator: Any, vehicle: VehicleType, origin: str, dest: str) -> None:
    """Khối thu gọn dưới nút "Tìm đường an toàn"; bấm "Lên kế hoạch" để tính và vẽ sẵn giờ tốt nhất."""
    with st.expander(tr("Lên kế hoạch theo dự báo"), expanded=False, icon=":material/schedule:"):
        st.caption(tr("So sánh các giờ đi theo dự báo mưa và triều để chọn giờ ít ngập nhất."))
        now = now_vn()
        lang = current_lang()
        options = _hour_options(now)
        col_from, col_to = st.columns(2, gap="small")
        with col_from:
            start_val = st.selectbox(
                tr("Từ giờ"), options, index=0, key="ui_plan_from", format_func=lambda v: _hour_label(v, now, lang)
            )
        with col_to:
            end_val = st.selectbox(
                tr("Đến giờ"), options, index=min(6, len(options) - 1), key="ui_plan_to",
                format_func=lambda v: _hour_label(v, now, lang),
                help="Chọn cùng một giờ ở hai ô nếu chỉ muốn xem một giờ cụ thể.",
            )
        include_tide = st.toggle(
            tr("Tính cả triều cường"), value=True, key="ui_plan_tide",
            help="Triều Phú An ảnh hưởng mạnh ở khu vực ven sông, kênh. Tắt để chỉ tính theo mưa.",
        )
        order_ok = options.index(end_val) >= options.index(start_val)
        if not order_ok:
            st.caption(tr("Giờ kết thúc phải sau hoặc bằng giờ bắt đầu."))
        has_endpoints = bool(origin.strip() and dest.strip())
        can_run = has_endpoints and order_ok
        btn_col1, btn_col2 = st.columns(2, gap="small")
        with btn_col1:
            run_range = st.button(
                tr("Lên kế hoạch"), icon=":material/event_available:", type="primary", width="stretch",
                disabled=not can_run, key="btn_plan_run",
            )
        with btn_col2:
            run_sweep = st.button(
                tr("Quét nhanh 07:00 vs 17:30"), icon=":material/bolt:", width="stretch",
                disabled=not has_endpoints, key="btn_plan_quick_sweep",
                help=tr("So sánh nhanh hai khung giờ cao điểm sáng (07:00) và chiều triều cường (17:30)."),
            )

        if run_range or run_sweep:
            spinner_txt = tr("Đang quét nhanh các khung giờ...") if run_sweep else tr("Đang lấy dự báo và tính từng giờ...")
            with st.spinner(spinner_txt):
                if run_sweep:
                    result = compare_departure_times(
                        orchestrator, origin, dest, vehicle, PEAK_COMPARE_TIMES,
                        include_tide=include_tide, now=now,
                    )
                else:
                    result = plan_trip(
                        orchestrator, origin, dest, vehicle,
                        datetime.strptime(start_val, "%Y-%m-%d %H:%M"), datetime.strptime(end_val, "%Y-%m-%d %H:%M"),
                        include_tide=include_tide, now=now,
                    )
            st.session_state[_PLAN_KEY] = {
                "result": result, "origin": origin.strip(), "dest": dest.strip(),
                "vehicle": vehicle, "tide": include_tide, "token": int(now_vn().timestamp()),
            }
            st.session_state.pop(_APPLIED_KEY, None)
            st.session_state[PLAN_SHOW_FORM_KEY] = False  # vừa lên kế hoạch: thu gọn bảng tìm đường
            if result.status == "ok" and result.best_index is not None:
                _apply_slot(orchestrator, st.session_state[_PLAN_KEY], result.slots[result.best_index])
                st.session_state[_APPLIED_KEY] = result.best_index
            st.rerun()


def _apply_slot(orchestrator: Any, plan: dict, slot: SlotPlan) -> None:
    """Vẽ tuyến của một giờ lên bản đồ: dùng đúng luồng "Tìm đường" với mức mưa và triều của giờ đó."""
    use_tide = bool(plan["tide"]) and slot.tide_m is not None
    run_route_search_from_form(
        orchestrator=orchestrator,
        origin_text=plan["origin"],
        dest_text=plan["dest"],
        rain_level=slot.rain_level,
        vehicle_type=plan["vehicle"],
        force_offline=bool(st.session_state.get("force_offline_mode", False)),
        tide_level=slot.tide_m if use_tide else None,
        departure_time=slot.start.strftime("%Y-%m-%d %H:%M") if use_tide else None,
    )


def _summary_html(result: PlanResult, today: datetime) -> str:
    best = result.best
    parts: List[str] = []
    if best is not None and best.passable:
        head = f"{tr('Nên xuất phát lúc')} {best.start:%H:%M} {tr(_day_word(best.start, today))}"
        tone = "ok"
        facts = [tr(_RAIN_LABEL[best.rain_level]), f"{tr('nước sâu nhất')} {tr('khoảng')} {_depth_text(best)}"]
        if best.tide_m is not None:
            facts.append(f"{tr('triều')} {_tide_text(best)}")
        if best.confidence != "high":
            facts.append(f"{tr('độ tin cậy')} {tr(_CONF_LABEL[best.confidence]).lower()}")
        parts.append(", ".join(facts))
    else:
        head = tr("Không có giờ nào an toàn trong khung giờ đã chọn")
        tone = "bad"
        parts.append(tr("Hãy thử khung giờ khác, loại xe có gầm cao hơn hoặc chờ nước rút."))
    avoid = result.avoid_ranges()
    if avoid:
        reasons = sorted({r for s in result.slots if not s.passable for r in s.reasons if r in _REASON_LABEL})
        why = f" ({', '.join(tr(_REASON_LABEL[r]) for r in reasons)})" if reasons else ""
        parts.append(f"{tr('Nên tránh')}: " + ", ".join(_range_text(a, b) for a, b in avoid) + why)
    body = "".join(f"<div class='plan-line'>{html.escape(p)}</div>" for p in parts)
    return f"<div class='plan-card plan-{tone}'><div class='plan-head'>{html.escape(head)}</div>{body}</div>"


def _table_rows(result: PlanResult, today: datetime) -> List[dict]:
    slots = result.slots
    show_detour = len({round(s.detour_pct) for s in slots}) > 1
    show_conf = any(s.confidence != "high" for s in slots)
    rows = []
    for s in slots:
        status = tr("Tốt nhất") if s.is_best and s.passable else (tr("Đi được") if s.passable else tr("Không an toàn"))
        row = {
            tr("Giờ"): f"{s.start:%H:%M} {tr(_day_word(s.start, today))}",
            tr("Mưa"): tr(_RAIN_LABEL[s.rain_level]) + (f" ({s.rain_mm_h:g} mm)" if s.rain_mm_h else ""),
            tr("Triều"): _tide_text(s),
            tr("Nước sâu nhất"): _depth_text(s),
        }
        if show_detour:
            row[tr("Đi vòng")] = f"+{s.detour_pct:.0f}%"
        row[tr("Trạng thái")] = status
        if show_conf:
            row[tr("Tin cậy")] = tr(_CONF_LABEL[s.confidence])
        rows.append(row)
    return rows


def render_trip_plan_results(orchestrator: Any, vehicle: VehicleType, origin: str, dest: str) -> None:
    """Khối kết quả phía trên bản đồ; không vẽ gì nếu chưa lên kế hoạch."""
    plan = st.session_state.get(_PLAN_KEY)
    if not plan:
        return
    result: PlanResult = plan["result"]
    today = now_vn()
    with st.container(border=True, key="trip_plan_results"):
        st.markdown(
            f"<div class='saas-section-title'><span>{html.escape(tr('Kế hoạch lộ trình theo dự báo'))}</span></div>",
            unsafe_allow_html=True,
        )
        stale = (plan["origin"], plan["dest"], plan["vehicle"]) != (origin.strip(), dest.strip(), vehicle)
        if stale:
            st.caption(tr("Kế hoạch này tính cho điểm đi, điểm đến hoặc loại xe khác. Bấm Lên kế hoạch để cập nhật."))
            return
        if result.status != "ok":
            st.warning(tr(result.message or "Chưa lên được kế hoạch."))
            return
        st.markdown(_summary_html(result, today), unsafe_allow_html=True)
        _render_slot_table(orchestrator, plan, result, today)
        notes = []
        if plan["tide"] and any(s.tide_source != TIDE_BULLETIN for s in result.slots):
            notes.append("Dấu ~ là triều ước tính theo quy luật (chưa có bản tin cho giờ đó), chỉ để tham khảo.")
        if any(s.confidence == "low" for s in result.slots):
            notes.append("Các giờ cách hơn 24 giờ có độ tin cậy thấp vì dự báo mưa xa kém chính xác.")
        if any(s.rain_level != RainLevel.NONE and s.rain_mm_h == 0 or s.rain_mm_h > 0 for s in result.slots):
            notes.append("Mức mưa đã cộng thêm nước còn tích từ 3 giờ trước, nên có thể cao hơn số mm ghi trong ngoặc.")
        if not plan["tide"]:
            notes.append("Kế hoạch này chưa tính triều cường.")
        if result.forecast_note:
            notes.append(result.forecast_note)
        st.caption(
            tr("Đánh dấu ô Xem đường đi ở một dòng để vẽ tuyến của giờ đó lên bản đồ."),
            help="\n\n".join(tr(n) for n in notes) or None,
        )


_TABLE_MAX_ROWS = 8  # bảng cao tối đa 8 dòng rồi cuộn bên trong, để bản đồ không bị đẩy xuống


def view_column_values(n_rows: int, applied: Optional[int]) -> List[bool]:
    """Giá trị cột "Xem đường đi": chỉ dòng đang vẽ trên bản đồ được đánh dấu."""
    return [i == applied for i in range(n_rows)]


def picked_row(values: List[bool], applied: Optional[int]) -> Optional[int]:
    """Dòng người dùng vừa đánh dấu (khác dòng đang vẽ); None nếu không có."""
    for i, checked in enumerate(values):
        if bool(checked) and i != applied:
            return i
    return None


def _num(value: float, digits: int) -> str:
    """Số thập phân theo ngôn ngữ đang chọn (tiếng Việt dùng dấu phẩy)."""
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if current_lang() == "vi" else text


def applied_route_summary(slot: SlotPlan, computation: Any) -> Optional[str]:
    """Một dòng tóm tắt tuyến đang vẽ trên bản đồ cho mốc giờ được chọn.

    Ở bố cục kế hoạch, thẻ so sánh hai tuyến bị thu gọn cùng bảng tìm đường, nên người dùng cần thấy ngay
    quãng đường, phần đi vòng và nước sâu nhất của tuyến đang xem. None nếu chưa có tuyến.
    """
    safe = getattr(computation, "flood_aware_path", None)
    short = getattr(computation, "shortest_path", None)
    if safe is None or short is None:
        return None
    safe_m = float(getattr(safe, "total_length_m", 0.0) or 0.0)
    short_m = float(getattr(short, "total_length_m", 0.0) or 0.0)
    detour_m = max(0.0, safe_m - short_m)
    nb = " "  # khoảng trắng không ngắt dòng: số và đơn vị không bị tách sang hai dòng ("~0" / "cm")
    parts = [f"{tr('Tuyến đang xem')} {slot.start:%H:%M}", f"{_num(safe_m / 1000.0, 2)}{nb}km"]
    parts.append(f"{tr('đi vòng')} +{detour_m:.0f}{nb}m" if detour_m >= 1 else tr("trùng tuyến ngắn nhất"))
    if slot.safe_depth_cm is not None:
        parts.append(f"{tr('nước sâu nhất')} ~{slot.safe_depth_cm:.0f}{nb}cm")
    return " · ".join(parts)


def _render_slot_table(orchestrator: Any, plan: dict, result: PlanResult, today: datetime) -> None:
    """Bảng các mốc giờ, cột đầu "Xem đường đi" là ô đánh dấu: đánh dấu dòng nào thì vẽ tuyến giờ đó.

    Chỉ một dòng được đánh dấu: khóa (key) của bảng đổi theo dòng đang vẽ, nên sau mỗi lần chọn bảng vẽ lại
    với đúng một ô được đánh dấu.
    """
    import pandas as pd  # nhập chậm: chỉ cần khi có kế hoạch

    applied = st.session_state.get(_APPLIED_KEY)
    view_col = tr("Xem đường đi")
    frame = pd.DataFrame(_table_rows(result, today))
    frame.insert(0, view_col, view_column_values(len(frame), applied))
    shown = min(len(frame), _TABLE_MAX_ROWS)
    nonce = st.session_state.get("trip_plan_table_nonce", 0)
    edited = st.data_editor(
        frame,
        hide_index=True,
        width="stretch",
        height=38 + 35 * shown + 2,
        disabled=[c for c in frame.columns if c != view_col],
        column_config={
            view_col: st.column_config.CheckboxColumn(
                view_col, help=tr("Đánh dấu để vẽ tuyến của giờ này lên bản đồ."), width=96,
            ),
            tr("Giờ"): st.column_config.TextColumn(width=104),
            tr("Triều"): st.column_config.TextColumn(width=64),
            tr("Nước sâu nhất"): st.column_config.TextColumn(width=96),
        },
        # cột quan trọng lên trước để bảng hẹp cạnh bản đồ vẫn thấy ngay; các cột còn lại cuộn ngang
        column_order=[
            c for c in (view_col, tr("Giờ"), tr("Trạng thái"), tr("Nước sâu nhất"), tr("Mưa"), tr("Triều"),
                        tr("Đi vòng"), tr("Tin cậy"))
            if c in frame.columns
        ],
        key=f"ui_plan_table_{plan.get('token', 0)}_{applied}_{nonce}",
    )
    values = list(edited[view_col])
    if applied is not None and applied < len(result.slots):
        computation = getattr(st.session_state.get("last_trace"), "computation", None)
        line = applied_route_summary(result.slots[applied], computation)
        if line:
            st.markdown(f"<div class='plan-current' role='status'>{html.escape(line)}</div>", unsafe_allow_html=True)
    row = picked_row(values, applied)
    if row is not None and row < len(result.slots):
        _apply_slot(orchestrator, plan, result.slots[row])
        st.session_state[_APPLIED_KEY] = row
        st.rerun()
    if applied is not None and applied < len(values) and not values[applied]:
        # Bỏ đánh dấu dòng đang vẽ: tuyến vẫn giữ trên bản đồ, nên đánh dấu lại cho khớp.
        st.session_state["trip_plan_table_nonce"] = nonce + 1
        st.rerun()


def has_trip_plan() -> bool:
    """Đã có kế hoạch đang hiển thị chưa (dùng để đổi bố cục tab Bản đồ)."""
    return bool(st.session_state.get(_PLAN_KEY))


def close_trip_plan() -> None:
    """Đóng kế hoạch: bỏ kết quả và dòng đang vẽ; tuyến đang có trên bản đồ vẫn giữ."""
    st.session_state.pop(_PLAN_KEY, None)
    st.session_state.pop(_APPLIED_KEY, None)
