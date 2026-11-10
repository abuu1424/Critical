"""
src/ui/liquid_glass_theme.py
Hệ thống Giao diện Modern GIS SaaS / Smart City Platform cho FloodAware.
Giai đoạn 1:
- Gom toàn bộ định nghĩa CSS về một file duy nhất `assets/theme.css` (Design System, CSS Variables,
  Dark Mode Override, Typography ≥12px và các class tái sử dụng `.card`, `.chip`, `.btn-primary`,
  `.btn-ghost`, `.stat-card`, `.badge-risk-{safe|low|mid|high}`).
- Các hàm render thành phần UI dùng chung trên toàn bộ 4 tab.
"""

import html
from src.ui.route_presentation import route_presentation
from pathlib import Path
from typing import List, Optional
import streamlit as st

from src.ui.chat_assistant import ChatMessage
from src.orchestrator.pipeline_orchestrator import PipelineExecutionTrace
from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType

_THEME_CSS_PATH = Path(__file__).resolve().parents[2] / "assets" / "theme.css"


def load_theme_css_text() -> str:
    """Đọc nội dung file CSS trung tâm `assets/theme.css`."""
    if _THEME_CSS_PATH.exists():
        return _THEME_CSS_PATH.read_text(encoding="utf-8")
    fallback_path = Path("assets/theme.css")
    if fallback_path.exists():
        return fallback_path.read_text(encoding="utf-8")
    return ""


def inject_liquid_glass_css() -> None:
    """Nhúng hệ thống CSS Design System từ file duy nhất `assets/theme.css` và bộ đếm số mượt 600ms."""
    css_text = load_theme_css_text()
    if css_text:
        st.markdown(f"<style>\n{css_text}\n</style>", unsafe_allow_html=True)

    # Bộ đếm số 0 -> giá trị thực trong 600ms (60fps requestAnimationFrame, tự tắt khi prefers-reduced-motion)
    try:
        import streamlit.components.v1 as st_components

        st_components.html(
            """
            <script>
            (function() {
                try {
                    const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
                    if (prefersReduced) return;
                    const parentDoc = window.parent.document;
                    if (!parentDoc) return;

                    function easeOutCubic(t) {
                        return 1 - Math.pow(1 - t, 3);
                    }

                    function animateCounters() {
                        const els = parentDoc.querySelectorAll('.count-up-num:not([data-animated="1"])');
                        els.forEach((el) => {
                            el.setAttribute('data-animated', '1');
                            const rawTarget = parseFloat(el.getAttribute('data-target') || '0');
                            if (isNaN(rawTarget) || rawTarget <= 0) return;
                            const decimals = parseInt(el.getAttribute('data-decimals') || '0', 10);
                            const prefix = el.getAttribute('data-prefix') || '';
                            const suffix = el.getAttribute('data-suffix') || '';
                            const useCommaDec = el.getAttribute('data-comma-dec') === '1';
                            const useThousandSep = el.getAttribute('data-thousand') === '1';
                            const duration = 600;
                            const start = performance.now();

                            function frame(now) {
                                const p = Math.min(1, (now - start) / duration);
                                const eased = easeOutCubic(p);
                                const val = rawTarget * eased;
                                let formatted = val.toFixed(decimals);
                                if (useCommaDec) {
                                    formatted = formatted.replace('.', ',');
                                } else if (useThousandSep) {
                                    formatted = Math.round(val).toLocaleString('en-US');
                                }
                                el.textContent = prefix + formatted + suffix;
                                if (p < 1) {
                                    requestAnimationFrame(frame);
                                }
                            }
                            requestAnimationFrame(frame);
                        });
                    }

                    animateCounters();
                    setTimeout(animateCounters, 120);
                } catch (e) {}
            })();
            </script>
            """,
            height=0,
        )
    except Exception:
        pass


def render_hero_header(active_rain: RainLevel = RainLevel.HEAVY, active_page: str = "PAGE_MAP") -> None:
    """
    Hiển thị Header Giai đoạn 4 (Sticky trên cùng, nền kính mờ backdrop-filter: blur, gọn 1 dòng):
    - Bên trái: Logo FloodAware + Tên thương hiệu + Phụ đề ngắn gọn.
    - Bên phải: Gom nhóm nhỏ gồm chip "Quận 7, Quận 8 & Nhà Bè (2.256 tuyến)" và trạng thái thời tiết.
    """
    rain_badge_map = {
        RainLevel.NONE: ("☀️", "Khô ráo"),
        RainLevel.LIGHT: ("🌤️", "Mưa nhỏ"),
        RainLevel.MEDIUM: ("🌦️", "Mưa vừa"),
        RainLevel.HEAVY: ("🌧️", "Mưa lớn"),
    }
    w_icon, w_text = rain_badge_map.get(active_rain, ("🌧️", "Mưa lớn"))

    header_html = (
        f'<div class="fa-header" role="banner" aria-label="Thanh đầu trang FloodAware" style="background:#FFFFFF; border:1px solid #E2E8F0; color:#0F172A;">'
        f'<div class="fa-brand-group">'
        f'<div class="fa-logo-box" aria-hidden="true">🌊</div>'
        f'<span class="fa-brand-name" style="color:#0F766E; font-weight:800;">FloodAware</span>'
        f'<div class="fa-brand-divider" style="background:#CBD5E1;" aria-hidden="true"></div>'
        f'<span class="fa-brand-subtitle" style="color:#334155; font-weight:600;">Trợ lý AI Tìm Đường Tránh Ngập 3D</span>'
        f'</div>'
        f'<div class="fa-header-right">'
        f'<span class="chip fa-header-chip" style="background:#F1F5F9; color:#0F172A; border:1px solid #E2E8F0;">📍 Quận 7, Quận 8 &amp; Nhà Bè (2.256 tuyến)</span>'
        f'<span class="chip active fa-header-chip" style="background:#0F766E; color:#FFFFFF; border:1px solid #0F766E;">{w_icon} {w_text}</span>'
        f'</div>'
        f'</div>'
    )
    st.markdown(header_html, unsafe_allow_html=True)


def _format_distance(length_m: float) -> str:
    """Định dạng khoảng cách sang m hoặc km thân thiện với người dùng phổ thông."""
    if length_m < 1000:
        return f"{length_m:.0f} m"
    return f"{length_m / 1000.0:.2f} km".replace(".", ",")


def _estimate_travel_minutes(length_m: float, vehicle: VehicleType) -> int:
    """Ước tính thời gian di chuyển thực tế (phút) trong nội đô TP.HCM."""
    speed_m_per_min = {
        VehicleType.SCOOTER: 330.0,
        VehicleType.MOTORBIKE: 350.0,
        VehicleType.CAR: 300.0,
    }.get(vehicle, 330.0)
    return max(2, round(length_m / speed_m_per_min))


def render_route_results_cards(
    computation: Optional[ComputationResult],
    active_vehicle: VehicleType = VehicleType.SCOOTER,
    selected_route: str = "safe",
    max_detour_pct: int = 50,
) -> None:
    """Render comparison cards using verified route status, never risk alone."""
    if computation is None:
        st.info("Nhập điểm đi và điểm đến để xem so sánh tuyến đường.")
        return
    presentation = route_presentation(computation)
    if not presentation.can_navigate:
        st.warning(presentation.message)
    c = computation
    actual_detour_pct = (
        c.distance_overhead_m / c.shortest_path.total_length_m * 100.0
        if c.shortest_path.total_length_m > 0 else 0.0
    )
    if actual_detour_pct > max_detour_pct:
        st.warning(
            f"Đi vòng {actual_detour_pct:.1f}%, vượt giới hạn hiển thị {max_detour_pct}%."
        )
    for key, profile, label, color in (
        ("shortest", c.shortest_path, "Tuyến ngắn nhất — đối chiếu", "#DC2626"),
        ("safe", c.flood_aware_path, presentation.label, presentation.color),
    ):
        selected = " selected" if selected_route == key else ""
        note = presentation.message if key == "safe" else "Tuyến đối chiếu khoảng cách; không dùng nhãn này để suy ra khả năng đi qua."
        st.markdown(
            f"""
            <div class="route-result-card{selected}" style="border-color:{color};">
                <div class="route-card-top">
                    <span class="route-card-label" style="color:{color};">{html.escape(label)}</span>
                    <span class="route-time-meta">~{_estimate_travel_minutes(profile.total_length_m, active_vehicle)} phút (ước tính)</span>
                </div>
                <div class="route-distance-big">{_format_distance(profile.total_length_m)}</div>
                <div class="route-meta-detail">Điểm rủi ro tương đối: {profile.average_risk_score:.2f}</div>
                <div class="route-meta-detail" style="color:{color};">{html.escape(note)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    st.caption(
        f"Chênh lệch khoảng cách: {c.distance_overhead_m:+.0f} m. "
        "Kết quả chỉ ước lượng rủi ro, không bảo đảm không ngập."
    )


def render_glass_kpi_and_comparison(
    computation: ComputationResult,
    active_vehicle: VehicleType,
) -> None:
    """Hàm tương thích ngược: gọi render_route_results_cards."""
    render_route_results_cards(computation, active_vehicle)


def render_chat_history(
    messages: List[ChatMessage],
    tall_mode: bool = True,
    show_typing_indicator: bool = False,
) -> None:
    """Hiển thị lịch sử hội thoại trong khung Trợ lý AI (cao ≥70vh ở Tab 2, kèm chỉ báo 3 chấm nhấp nháy)."""
    bubbles_html = []
    for msg in messages:
        safe_text = html.escape(msg.content).replace("\n", "<br>")
        while "**" in safe_text:
            safe_text = safe_text.replace("**", "<b>", 1).replace("**", "</b>", 1)

        if msg.role == "user":
            bubbles_html.append(
                f'<div class="chat-row user">'
                f'<div class="chat-bubble user">'
                f'<div class="chat-meta" style="color: rgba(255,255,255,0.88);">'
                f'<span>Bạn</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"<div>{safe_text}</div>"
                f"</div>"
                f"</div>"
            )
        else:
            summary_html = (
                f'<div class="chat-route-pill">{html.escape(msg.route_summary)}</div>'
                if msg.route_summary
                else ""
            )
            badge_html = (
                f'<span class="chat-badge-pill">{html.escape(msg.badge)}</span>'
                if msg.badge
                else ""
            )
            bubbles_html.append(
                f'<div class="chat-row assistant">'
                f'<div class="chat-bubble assistant">'
                f'<div class="chat-meta">'
                f'<span>🤖 FloodAware AI</span>{badge_html}<span>{msg.timestamp}</span>'
                f"</div>"
                f"<div>{safe_text}</div>"
                f"{summary_html}"
                f"</div>"
                f"</div>"
            )

    if show_typing_indicator:
        bubbles_html.append(
            '<div class="chat-row assistant">'
            '<div class="typing-indicator" title="Trợ lý AI sẵn sàng phản hồi">'
            '<span style="margin-right:4px; font-weight:600; color:var(--primary);">🤖 AI trực tuyến</span>'
            '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>'
            "</div>"
            "</div>"
        )

    vp_cls = "chat-viewport-tall" if tall_mode else "chat-viewport"
    st.markdown(
        f'<div class="{vp_cls}">{"".join(bubbles_html)}</div>',
        unsafe_allow_html=True,
    )


def render_flood_risk_legend_card() -> None:
    """
    Hiển thị Bảng phân loại Mức độ rủi ro ngập thống nhất toàn ứng dụng (Giai đoạn 5: luôn kèm icon + nhãn chữ):
    - An toàn: #2563EB (< 10 cm)
    - Nhẹ: #EAB308 (10 – 30 cm)
    - Cảnh báo: #F97316 (30 – 100 cm)
    - Nguy hiểm: #DC2626 (> 100 cm)
    """
    legend_html = (
        '<div>'
        '<div class="saas-section-title" style="font-size:15px; margin-bottom:8px;">'
        '<span>🌊 Thang Mức độ Rủi ro Ngập (Chuẩn hóa Toàn App)</span>'
        '</div>'
        '<div class="risk-tier-list">'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-high);"></span>'
        '<div>'
        '<div class="risk-tier-name">🟥 Nguy hiểm (Ngập sâu)</div>'
        '<div class="risk-tier-desc">Ngập lút ống pô/gầm xe, tuyệt đối tránh</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-high">⚠️ Nguy hiểm (&gt; 100 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-mid);"></span>'
        '<div>'
        '<div class="risk-tier-name">🟧 Cảnh báo (Ngập trung bình)</div>'
        '<div class="risk-tier-desc">Nguy cơ chết máy với xe tay ga/xe số</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-mid">⚡ Cảnh báo (30 – 100 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-low);"></span>'
        '<div>'
        '<div class="risk-tier-name">🟨 Nhẹ (Đọng nước mặt đường)</div>'
        '<div class="risk-tier-desc">Có thể di chuyển chậm, chú ý quan sát</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-low">💧 Nhẹ (10 – 30 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-safe);"></span>'
        '<div>'
        '<div class="risk-tier-name">🟦 An toàn (Cốt nền cao)</div>'
        '<div class="risk-tier-desc">Đường khô ráo hoặc nước dưới cổ pô xe</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-safe">🛡️ An toàn (&lt; 10 cm)</span>'
        '</div>'
        '</div>'
        '</div>'
    )
    st.markdown(legend_html, unsafe_allow_html=True)


def render_pipeline_stepper(trace: Optional[PipelineExecutionTrace]) -> None:
    """Hiển thị Thanh Tiến Trình Pipeline 7 Bước."""
    t = trace.final_response.execution_time_ms if trace else {}
    has_trace = trace is not None
    has_compute = bool(trace and trace.computation is not None)

    steps = [
        ("Bước 1", "REQUEST", f"{t.get('1_request_ms', 0):.1f}ms" if has_trace else "Sẵn sàng", has_trace),
        ("Bước 2", "UNDERSTAND", f"{t.get('2_understand_ms', 0):.0f}ms" if has_trace else "Gemini AI", has_trace),
        ("Bước 3", "ROUTE", trace.decision.branch.value.upper() if has_trace else "5 Nhánh", has_trace),
        ("Bước 4", "COMPUTE", f"{t.get('4_5_compute_reason_ms', 0):.1f}ms" if has_compute else "Dijkstra", has_compute),
        ("Bước 5", "REASON", f"-{trace.computation.risk_reduction_percent:.0f}% rủi ro" if has_compute else "Đánh đổi", has_compute),
        ("Bước 6", "VERIFY", "Đạt kiểm tra" if (trace and trace.verification and trace.verification.is_valid) else ("Cảnh báo" if has_compute else "Kiểm chứng"), has_compute),
        ("Bước 7", "RESPOND", f"{t.get('7_respond_ms', 0):.0f}ms" if has_trace else "Trả lời", has_trace),
    ]

    pills_html = []
    for idx, (num_label, name_label, sub_label, is_active) in enumerate(steps):
        cls = "step-pill active-step" if is_active else "step-pill"
        pills_html.append(
            f'<div class="{cls}" style="--step-idx: {idx};">'
            f'<div class="step-circle-badge">{idx + 1}</div>'
            f'<div class="step-name">{name_label}</div>'
            f'<div class="step-time">{sub_label}</div>'
            f"</div>"
        )

    st.markdown(
        f'<div class="stepper-connected-track">{"".join(pills_html)}</div>',
        unsafe_allow_html=True,
    )
