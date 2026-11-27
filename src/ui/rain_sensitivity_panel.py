"""Khối "Nếu mưa to hơn thì sao?" trong tab Bản đồ (phần việc của Lâm).

Sau khi có một tuyến, người dùng bấm "So sánh 4 mức mưa" để xem cùng tuyến đó dưới 4 mức mưa: nước sâu nhất
trên tuyến ngắn nhất và tuyến an toàn, tuyến an toàn đi vòng bao nhiêu, và từ mức nào thì không còn qua được.
Phần tính toán nằm ở `src/planning/rain_sensitivity.py`; nơi này chỉ hiển thị.
"""

import html
from typing import Any, List, Optional, Sequence, Tuple

import streamlit as st

from src.planning.rain_sensitivity import RainRow, compare_rain_levels, first_level
from src.schemas.pipeline_schemas import VehicleType
from src.ui.trip_plan_panel import _RAIN_LABEL, tr

_RESULT_KEY = "rain_sensitivity_result"


def sensitivity_inputs(trace: Any, vehicle: VehicleType) -> Optional[Tuple[Any, ...]]:
    """Khóa đầu vào (điểm đi, điểm đến, xe, triều, mức mưa đang chọn); None nếu tuyến gần nhất chưa đủ dữ liệu."""
    if trace is None or getattr(trace, "computation", None) is None:
        return None
    decision = getattr(trace, "decision", None)
    origin = getattr(decision, "resolved_origin_coords", None)
    dest = getattr(decision, "resolved_dest_coords", None)
    if not origin or not dest:
        return None
    intent = getattr(trace, "intent", None)
    tide = getattr(intent, "tide_level", None)
    return (tuple(origin), tuple(dest), vehicle, tide, getattr(intent, "rain_level", None))


def _depth_cell(depth_cm: Optional[float], passable: bool) -> str:
    if depth_cm is None:
        return "—"
    text = f"{depth_cm:.0f} cm"
    return text if passable else f"{text} ⚠"


def table_rows(rows: Sequence[RainRow]) -> List[dict]:
    """Các dòng của bảng so sánh (đã dịch theo ngôn ngữ đang chọn)."""
    out: List[dict] = []
    for r in rows:
        label = tr(_RAIN_LABEL[r.rain_level]) + (f" · {tr('đang chọn')}" if r.is_current else "")
        if not r.found:
            status = tr("Không tìm được tuyến")
        elif r.safe_passable:
            status = tr("Đi được")
        else:
            status = tr("Không an toàn")
        out.append({
            tr("Mức mưa"): label,
            tr("Tuyến ngắn nhất"): _depth_cell(r.short_depth_cm, r.short_passable),
            tr("Tuyến an toàn"): _depth_cell(r.safe_depth_cm, r.safe_passable),
            tr("Đi vòng"): "—" if r.detour_pct is None else f"+{r.detour_pct:.0f}%",
            tr("Kết luận"): status,
        })
    return out


def summary_lines(rows: Sequence[RainRow], clearance_cm: float) -> List[str]:
    """Hai câu tóm tắt: tuyến ngắn nhất hỏng từ mức mưa nào, tuyến an toàn còn chịu được tới đâu."""
    if not any(r.found for r in rows):
        return [tr("Không tìm được tuyến ở mức mưa nào. Hãy thử điểm đi, điểm đến khác.")]
    lines: List[str] = []
    short_bad = first_level(rows, short=True)
    safe_bad = first_level(rows, short=False)
    if short_bad is None:
        lines.append(tr(f"Tuyến ngắn nhất vẫn dưới ngưỡng an toàn của xe ở cả {len(rows)} mức mưa."))
    else:
        lines.append(
            f"{tr('Tuyến ngắn nhất có chỗ nước vượt ngưỡng xe')} ({clearance_cm:.0f} cm) "
            f"{tr('từ mức')}: {tr(_RAIN_LABEL[short_bad]).lower()}."
        )
    if safe_bad is None:
        lines.append(tr("Tuyến an toàn đi được ở mọi mức mưa."))
    else:
        lines.append(
            f"{tr('Từ mức')} {tr(_RAIN_LABEL[safe_bad]).lower()}, "
            f"{tr('cả tuyến an toàn cũng không đạt: nên đổi giờ đi hoặc dùng xe gầm cao hơn.')}"
        )
    return lines


def render_rain_sensitivity(orchestrator: Any, trace: Any, vehicle: VehicleType) -> None:
    """Khối thu gọn dưới thẻ kết quả tuyến; không vẽ gì khi chưa có tuyến."""
    inputs = sensitivity_inputs(trace, vehicle)
    if inputs is None:
        return
    saved = st.session_state.get(_RESULT_KEY)
    fresh = saved is not None and saved.get("inputs") == inputs
    with st.expander(tr("Nếu mưa to hơn thì sao?"), icon=":material/thunderstorm:", expanded=fresh):
        st.caption(tr("Giữ nguyên điểm đi, điểm đến, xe và triều, chỉ đổi mức mưa để xem tuyến thay đổi thế nào."))
        if st.button(
            tr("So sánh 4 mức mưa"), icon=":material/compare_arrows:", width="stretch", key="btn_rain_sensitivity",
        ):
            origin, dest, veh, tide, current = inputs
            with st.spinner(tr("Đang tính 4 mức mưa...")):
                rows = compare_rain_levels(orchestrator.pathfinder, origin, dest, veh, tide, current)
            saved = {"inputs": inputs, "rows": rows}
            st.session_state[_RESULT_KEY] = saved
            fresh = True
        if not fresh:
            if saved is not None:
                st.caption(tr("Kết quả cũ thuộc tuyến hoặc loại xe khác. Bấm lại để cập nhật."))
            return
        rows = saved["rows"]
        clearance_cm = vehicle.safe_clearance_m * 100.0
        body = "".join(f"<div class='plan-line'>{html.escape(line)}</div>" for line in summary_lines(rows, clearance_cm))
        st.markdown(f"<div class='plan-card plan-ok'>{body}</div>", unsafe_allow_html=True)

        import pandas as pd  # nhập chậm: chỉ cần khi đã bấm so sánh

        st.dataframe(pd.DataFrame(table_rows(rows)), hide_index=True, width="stretch")
        st.caption(
            tr("Số trong bảng là nước sâu nhất dọc tuyến theo mô hình; dấu ⚠ là vượt ngưỡng an toàn của xe."),
            help=tr("Ước lượng từ độ trũng địa hình, mức mưa và triều; không phải số đo thực tế."),
        )
