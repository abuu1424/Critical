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
import re
from pathlib import Path
from typing import List, Optional
import streamlit as st

from src.ui.chat_assistant import ChatMessage
from src.ui.theme_mode import inject_dark_theme_css
from src.orchestrator.pipeline_orchestrator import PipelineExecutionTrace
from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType
from src.ui.embed import embed_hidden_script
from src.ui.route_depth import depth_badge

_THEME_CSS_PATH = Path(__file__).resolve().parents[2] / "assets" / "theme.css"
_UI_V2_CSS_PATH = _THEME_CSS_PATH.with_name("ui_v2.css")  # giao diện v2, nạp sau theme.css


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
    if _UI_V2_CSS_PATH.exists():
        st.markdown(f"<style>\n{_UI_V2_CSS_PATH.read_text(encoding='utf-8')}\n</style>", unsafe_allow_html=True)
    # Giao diện tối (chỉ nhúng khi người dùng bật công tắc), nạp SAU theme.css và ui_v2.css để ghi đè.
    inject_dark_theme_css()

    # Bộ đếm số 0 -> giá trị thực trong 600ms (60fps requestAnimationFrame, tự tắt khi prefers-reduced-motion)
    try:
        embed_hidden_script(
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
            (function() {
                // Khung chat cuộn được: cho phép dùng bàn phím (Tab rồi phím mũi tên) và đọc như một "log"
                // (lỗi scrollable-region-focusable của axe-core).
                try {
                    const doc = window.parent.document;
                    function a11y() {
                        doc.querySelectorAll('.chat-viewport-tall, .chat-viewport').forEach((el) => {
                            if (!el.hasAttribute('tabindex')) {
                                el.setAttribute('tabindex', '0');
                                el.setAttribute('role', 'log');
                                el.setAttribute('aria-label', 'Lịch sử trò chuyện');
                            }
                        });
                    }
                    a11y();
                    setInterval(a11y, 800);
                } catch (e) {}
            })();
            </script>
            """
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
        f'<div class="fa-header" role="region" aria-label="Thanh đầu trang FloodAware" style="background:#FFFFFF; border:1px solid #E2E8F0; color:#0F172A;">'
        f'<div class="fa-brand-group">'
        f'<div class="fa-logo-box" aria-hidden="true">🌊</div>'
        f'<span class="fa-brand-name" style="color:#0F766E; font-weight:800;">FloodAware</span>'
        f'<div class="fa-brand-divider" style="background:#CBD5E1;" aria-hidden="true"></div>'
        f'<span class="fa-brand-subtitle" style="color:#334155; font-weight:600;">Tìm đường tránh ngập · Quận 7, Quận 8, Nhà Bè</span>'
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
    short_water_cm: Optional[float] = None,
    safe_water_cm: Optional[float] = None,
) -> None:
    """
    Hiển thị KẾT QUẢ GỢI Ý TUYẾN ĐƯỜNG dạng bảng/khối so sánh gọn 2 cột (Ngắn nhất vs An toàn):
    - Quãng đường, thời gian, rủi ro %, độ ngập sâu nhất.
    - Tuyến "Khuyến nghị" có viền xanh + badge ★ Khuyến nghị.
    - Đối chiếu với ngưỡng "Chấp nhận đi vòng tối đa: X%" của người dùng.
    """
    if computation is None:
        st.markdown(
            """
            <div class="empty-state-box">
                Nhập điểm đi, điểm đến rồi bấm <b>Tìm đường an toàn</b>.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    c = computation
    short_len = c.shortest_path.total_length_m
    safe_len = c.flood_aware_path.total_length_m
    short_min = _estimate_travel_minutes(short_len, active_vehicle)
    safe_min = _estimate_travel_minutes(safe_len, active_vehicle)
    diff_min = max(1, safe_min - short_min)

    short_risk = c.shortest_path.average_risk_score * 100.0
    safe_risk = c.flood_aware_path.average_risk_score * 100.0
    clearance_cm = active_vehicle.safe_clearance_m * 100.0
    # Độ sâu nước theo mô hình của lõi tất định (src/ui/route_depth.py), không phải độ trũng mặt đường.
    short_level, short_badge = depth_badge(short_water_cm, clearance_cm, c.shortest_path.max_sink_depth_m * 100.0)
    safe_level, safe_badge = depth_badge(safe_water_cm, clearance_cm, c.flood_aware_path.max_sink_depth_m * 100.0)
    badge_style = {
        "high": "background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5;",
        "mid": "background:#FEF3C7; color:#92400E; border:1px solid #FCD34D;",
        "safe": "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC;",
    }

    detour_str = _format_distance(c.distance_overhead_m)
    actual_detour_pct = (
        ((safe_len - short_len) / short_len * 100.0) if short_len > 0 else 0.0
    )
    within_tolerance = actual_detour_pct <= float(max_detour_pct)
    tol_badge_cls = "badge-risk-safe" if within_tolerance else "badge-risk-mid"
    tol_status_txt = (
        f"Đạt ngưỡng cho phép (≤ {max_detour_pct}%)"
        if within_tolerance
        else f"Vượt ngưỡng {max_detour_pct}% (Cần đi vòng xa để tránh chết máy)"
    )

    short_is_km = short_len >= 1000
    safe_is_km = safe_len >= 1000
    short_target = f"{short_len / 1000.0:.2f}" if short_is_km else f"{short_len:.0f}"
    safe_target = f"{safe_len / 1000.0:.2f}" if safe_is_km else f"{safe_len:.0f}"

    cards_html = (
        f'<div class="route-compare-grid">'
        f'<div class="route-compact-box shortest stagger-1" style="background:#FFFDFD; border:1.5px solid #FCA5A5; border-radius:10px; padding:10px 14px; color:#0F172A;">'
        f'<div class="route-card-top">'
        f'<span class="route-card-label" style="color:#DC2626; font-weight:700;">🔴 Ngắn nhất</span>'
        f'<span class="route-time-meta" style="color:#56687A;">~{short_min} phút</span>'
        f'</div>'
        f'<div class="route-distance-big" style="color:#0F172A; font-weight:800;">'
        f'<span class="count-up-num" data-target="{short_target}" data-decimals="{2 if short_is_km else 0}" data-comma-dec="{1 if short_is_km else 0}" data-suffix="{" km" if short_is_km else " m"}" style="color:#0F172A;">{_format_distance(short_len)}</span>'
        f'</div>'
        f'<div style="margin-bottom:6px;">'
        f'<span class="badge-risk-{short_level}" style="{badge_style[short_level]}">{html.escape(short_badge)}</span>'
        f'</div>'
        f'<div class="route-meta-detail" style="color:#334155;">'
        f'• Rủi ro: <b style="color:#0F172A;">{short_risk:.0f}%</b><br>'
        f'• Gầm xe: <span class="count-up-num" data-target="{clearance_cm:.0f}" data-decimals="0" data-suffix=" cm" style="color:#0F172A; font-weight:700;">{clearance_cm:.0f} cm</span> (Chết máy)'
        f'</div>'
        f'</div>'
        f'<div class="route-compact-box safe stagger-2" style="background:#F0FDF4; border:1.5px solid #86EFAC; border-radius:10px; padding:10px 14px; color:#0F172A;">'
        f'<div class="route-card-top">'
        f'<span class="route-card-label" style="color:#047857; font-weight:700;">🟢 An toàn <span class="route-recommend-badge">★ Khuyến nghị</span></span>'
        f'<span class="route-time-meta" style="color:#56687A;">~{safe_min} phút</span>'
        f'</div>'
        f'<div class="route-distance-big" style="color:#0F172A; font-weight:800;">'
        f'<span class="count-up-num" data-target="{safe_target}" data-decimals="{2 if safe_is_km else 0}" data-comma-dec="{1 if safe_is_km else 0}" data-suffix="{" km" if safe_is_km else " m"}" style="color:#0F172A;">{_format_distance(safe_len)}</span>'
        f'</div>'
        f'<div style="margin-bottom:6px;">'
        f'<span class="badge-risk-{safe_level}" style="{badge_style[safe_level]}">{html.escape(safe_badge)}</span>'
        f'</div>'
        f'<div class="route-meta-detail" style="color:#334155;">'
        f'• Rủi ro: <b style="color:#0F172A;">{safe_risk:.0f}%</b> (Giảm <b style="color:#0F172A;">{c.risk_reduction_percent:.1f}%</b>)<br>'
        f'• Đi vòng: <b style="color:#0F172A;">+{detour_str}</b> (+{diff_min} phút)'
        f'</div>'
        f'</div>'
        f'</div>'
        f'<div class="route-detour-footer stagger-3" style="background:#FFFFFF; border:1px solid #E2E8F0; color:#0F172A;">'
        f'<span>↔️ Đi vòng thực tế: <b style="color:#0F172A;">+{detour_str} (+{actual_detour_pct:.0f}%)</b></span>'
        f'<span class="{tol_badge_cls}">{tol_status_txt}</span>'
        f'</div>'
    )
    st.markdown(cards_html, unsafe_allow_html=True)


def render_glass_kpi_and_comparison(
    computation: ComputationResult,
    active_vehicle: VehicleType,
) -> None:
    """Hàm tương thích ngược: gọi render_route_results_cards."""
    render_route_results_cards(computation, active_vehicle)


def _chat_inline_html(text: str) -> str:
    """Escape untrusted text, then render the two supported bold markers."""
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(text))


def _render_route_details(details: str) -> str:
    """Render verified route facts as compact sections without accepting raw HTML."""
    blocks = []
    for raw_line in details.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if " Từ **" in line and not line.startswith("Từ "):
            caveat, line = line.split(" Từ **", 1)
            blocks.append(f'<p class="chat-detail-note">{_chat_inline_html(caveat)}</p>')
            line = "Từ **" + line
        if line.startswith("⚠️"):
            blocks.append(f'<p class="chat-detail-note">{_chat_inline_html(line)}</p>')
        elif line.startswith("Từ ") and " đến " in line:
            blocks.append(f'<p class="chat-detail-title">{_chat_inline_html(line)}</p>')
        elif line.startswith("- "):
            blocks.append(f'<p class="chat-detail-metric">{_chat_inline_html(line[2:])}</p>')
        elif line == "Chỉ dẫn từng chặng:":
            blocks.append('<h4 class="chat-detail-heading">Chỉ dẫn từng chặng</h4>')
        elif step := re.match(r"^(\d+)[.)]\s+(.+)$", line):
            blocks.append(
                '<div class="chat-detail-step">'
                f'<span class="chat-detail-step-number">{step.group(1)}</span>'
                f'<span>{_chat_inline_html(step.group(2))}</span></div>'
            )
        elif line.startswith("🌧️"):
            rain, separator, source = line.partition(" Nguồn:")
            blocks.append(f'<p class="chat-detail-rain">{_chat_inline_html(rain)}</p>')
            if separator:
                blocks.append(f'<p class="chat-detail-source">Nguồn: {_chat_inline_html(source)}</p>')
        elif line.startswith("💬 Gemini:"):
            narration = line.removeprefix("💬 Gemini:").strip()
            blocks.append(
                '<div class="chat-detail-narration"><span>Diễn giải thêm · Gemini</span>'
                f'<p>{_chat_inline_html(narration)}</p></div>'
            )
        elif line.startswith("Số liệu là"):
            blocks.append(f'<p class="chat-detail-note">{_chat_inline_html(line)}</p>')
        else:
            blocks.append(f'<p class="chat-detail-text">{_chat_inline_html(line)}</p>')
    return f'<div class="chat-route-details-body">{"".join(blocks)}</div>'


def _render_chat_answer(message: ChatMessage) -> str:
    """Show the lead, facts, caveats and source as readable, escaped blocks."""
    lines = [line.strip() for line in message.content.splitlines() if line.strip()]
    if len(lines) == 1 and len(lines[0]) > 220:
        # Older and model-generated replies may still arrive as one long paragraph.
        lines = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ỹ])", lines[0])
    blocks = []
    for index, line in enumerate(lines):
        kind = ""
        if line.startswith(("Nguồn:", "Nguồn mưa:")):
            kind = " source"
        elif line.startswith(("Lưu ý:", "Mình hiểu ")):
            kind = " note"
        elif (
            (index == 0 or (index == 1 and lines[0].startswith("Mình hiểu ")))
            and len(lines) > 1
            and message.branch_code not in ("CHAT", "CLARIFY")
        ):
            kind = " lead"
        blocks.append(f'<p class="chat-answer-line{kind}">{_chat_inline_html(line)}</p>')
    return f'<div class="chat-answer">{"".join(blocks)}</div>'


def render_chat_history(
    messages: List[ChatMessage],
    tall_mode: bool = True,
    show_typing_indicator: bool = False,
) -> None:
    """Hiển thị lịch sử hội thoại trong khung Trợ lý AI (cao ≥70vh ở Tab 2, kèm chỉ báo 3 chấm nhấp nháy)."""
    bubbles_html = []
    for msg in messages:
        if msg.role == "user":
            safe_text = html.escape(msg.content).replace("\n", "<br>")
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
            answer_html = _render_chat_answer(msg)
            details_html = (
                '<details class="chat-route-details"><summary>Xem số liệu và chỉ dẫn chi tiết</summary>'
                f'{_render_route_details(msg.details)}</details>'
                if msg.details else ""
            )

            flood_cards_html = ""
            records = getattr(msg, "flood_records", None) or []
            if records:
                card_rows = []
                for rec in records[:4]:
                    road_lbl = html.escape(str(rec.get("road_name", "")))
                    dist_lbl = html.escape(str(rec.get("district", "")))
                    seg_lbl = html.escape(str(rec.get("segment_desc", "")))
                    cause_lbl = html.escape(str(rec.get("cause_label") or rec.get("cause_type", "")))
                    typ_cm = rec.get("typical_depth_cm", 0)
                    max_cm = rec.get("max_depth_cm", 0)
                    win_lbl = html.escape(str(rec.get("active_time_window", "")))
                    src_lbl = html.escape(str(rec.get("source_name", "")))
                    period_lbl = html.escape(str(rec.get("recorded_period", "2022-2026")))
                    card_rows.append(
                        '<div style="border:1px solid rgba(148,163,184,0.35); border-radius:10px; '
                        'padding:8px 10px; margin-top:6px; background:rgba(248,250,252,0.85);">'
                        f'<div style="font-weight:700; font-size:13px; color:#0F172A;">📍 {road_lbl} ({dist_lbl})</div>'
                        f'<div style="font-size:12px; color:#334155; margin-top:2px;">{seg_lbl}</div>'
                        f'<div style="font-size:12px; color:#1E293B; margin-top:4px;">'
                        f'🌊 Ngập TB: <b>{float(typ_cm):.0f} cm</b> (Cực đại <b>{float(max_cm):.0f} cm</b>) • '
                        f'⚡ Nguyên nhân: <b>{cause_lbl}</b></div>'
                        f'<div style="font-size:11.5px; color:#475569; margin-top:2px;">🕒 {win_lbl}</div>'
                        f'<div style="font-size:11px; color:#64748B; margin-top:2px;">📚 Nguồn: {src_lbl} ({period_lbl})</div>'
                        '</div>'
                    )
                flood_cards_html = (
                    '<div style="margin-top:8px;">'
                    '<div style="font-size:12.5px; font-weight:700; color:#0F172A;">📊 Hồ sơ điểm ngập lịch sử</div>'
                    f'{"".join(card_rows)}'
                    '</div>'
                )

            media_html = ""
            media_items = getattr(msg, "media_items", None) or []
            if media_items:
                media_cards = []
                for item in media_items[:3]:
                    data_uri = str(item.get("data_uri", ""))
                    if not data_uri.startswith("data:image/"):
                        continue
                    title_lbl = html.escape(str(item.get("title", "Tư liệu điểm ngập")))
                    cap_lbl = html.escape(str(item.get("caption", "")))
                    src_lbl = html.escape(str(item.get("source", "")))
                    per_lbl = html.escape(str(item.get("recorded_period", "")))
                    media_cards.append(
                        '<div style="margin-top:8px; border:1px solid rgba(56,189,248,0.35); '
                        'border-radius:10px; overflow:hidden; background:#0F172A;">'
                        f'<img src="{html.escape(data_uri, quote=True)}" alt="{title_lbl}" '
                        'style="width:100%; height:auto; display:block;" />'
                        f'<div style="padding:6px 10px; font-size:11.5px; color:#E2E8F0;">'
                        f'<b>{title_lbl}</b><br>{cap_lbl}'
                        f'<div style="color:#94A3B8; margin-top:2px;">Nguồn: {src_lbl} ({per_lbl})</div>'
                        '</div>'
                        '</div>'
                    )
                if media_cards:
                    media_html = f'<div style="margin-top:8px;">{"".join(media_cards)}</div>'

            analysis_html = ""
            ai_analysis = getattr(msg, "ai_analysis", None)
            if ai_analysis:
                safe_analysis = html.escape(str(ai_analysis)).replace("\n", "<br>")
                while "**" in safe_analysis:
                    safe_analysis = safe_analysis.replace("**", "<b>", 1).replace("**", "</b>", 1)
                analysis_html = (
                    '<div style="margin-top:8px; padding:8px 10px; border-radius:10px; '
                    'background:rgba(15,23,42,0.04); border:1px solid rgba(148,163,184,0.3); '
                    'font-size:12.5px; color:#1E293B;">'
                    '<div style="font-weight:700; color:#0F172A; margin-bottom:4px;">'
                    '🧠 Phân tích lộ trình &amp; Rủi ro từ Agent</div>'
                    f'<div>{safe_analysis}</div>'
                    '</div>'
                )

            clarify_html = ""
            clarify_q = getattr(msg, "clarification_question", None)
            if clarify_q:
                clarify_html = (
                    '<div style="margin-top:8px; padding:8px 10px; border-left:3px solid #2563EB; '
                    'background:rgba(37,99,235,0.08); border-radius:0 8px 8px 0; font-size:12.5px; color:#1E293B;">'
                    f'💡 <b>Agent gợi ý hỏi thêm:</b> {html.escape(str(clarify_q))}'
                    '</div>'
                )

            bubbles_html.append(
                f'<div class="chat-row assistant">'
                f'<div class="chat-bubble assistant">'
                f'<div class="chat-meta">'
                f'<span>🤖 FloodAware AI</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"{answer_html}"
                f"{analysis_html}"
                f"{details_html}"
                f"{flood_cards_html}"
                f"{media_html}"
                f"{clarify_html}"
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
        ("Bước 6", "VERIFY", "An toàn" if (trace and trace.verification and trace.verification.is_valid) else ("Cảnh báo" if has_compute else "Kiểm chứng"), has_compute),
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
