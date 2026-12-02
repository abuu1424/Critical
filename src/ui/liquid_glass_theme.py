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
from dataclasses import replace
from pathlib import Path
from typing import List, Optional
import streamlit as st

from src.ui.chat_assistant import ChatMessage
from src.ui.theme_mode import inject_dark_theme_css
from src.orchestrator.pipeline_orchestrator import PipelineExecutionTrace
from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType
from src.ui.embed import embed_hidden_script
from src.ui.route_depth import depth_badge
from src.ui.router_text import accent_router_text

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
                        const langBox = doc.querySelector('.st-key-ui_lang');
                        const label = (langBox && /English/.test(langBox.innerText)) ? 'Chat history' : 'Lịch sử trò chuyện';
                        doc.querySelectorAll('.chat-viewport-tall, .chat-viewport').forEach((el) => {
                            if (!el.hasAttribute('tabindex')) {
                                el.setAttribute('tabindex', '0');
                                el.setAttribute('role', 'log');
                            }
                            if (el.getAttribute('aria-label') !== label) el.setAttribute('aria-label', label);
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
    Hiển thị Header Giai đoạn 4 (Sticky trên cùng, nền trắng đặc, viền mảnh, gọn 1 dòng):
    - Bên trái: Logo FloodAware + Tên thương hiệu + Phụ đề ngắn gọn.
    - Bên phải: Gom nhóm nhỏ gồm chip "Quận 7, Quận 8 & Nhà Bè (N tuyến)", chip số đoạn đường có ghi nhận ngập (đếm từ dữ liệu) và trạng thái thời tiết.
    """
    rain_badge_map = {
        RainLevel.NONE: ("☀️", "Khô ráo"),
        RainLevel.LIGHT: ("🌤️", "Mưa nhỏ"),
        RainLevel.MEDIUM: ("🌦️", "Mưa vừa"),
        RainLevel.HEAVY: ("🌧️", "Mưa lớn"),
    }
    w_icon, w_text = rain_badge_map.get(active_rain, ("🌧️", "Mưa lớn"))
    try:
        from src.ui.address_autocomplete import get_autocomplete_service

        street_label = get_autocomplete_service().street_count_label()
    except Exception:
        street_label = ""
    street_chip_suffix = f" ({street_label} tuyến)" if street_label else ""
    flood_chip_html = ""
    try:
        from src.ui.flood_data_explainer import _fmt_int, flood_data_summary

        flood_info = flood_data_summary()
        flood_pts = flood_info.get("flood_points")
        risk_segs = flood_info.get("risk_segments") or flood_info.get("segments_with_history")
        if flood_pts is not None and risk_segs:
            flood_chip_html = (
                # fa-chip-stat: điện thoại ẩn nhãn thống kê (ui_v2.css), nếu không nó đè mất chữ "FloodAware"
                '<span class="chip fa-header-chip fa-chip-stat" '
                f'title="Điểm hay ngập ghi nhận 2022–2026; dữ liệu có {_fmt_int(risk_segs)} đoạn đường có rủi ro ngập" '
                'style="background:#F1EFEA; color:#1B2430; border:1px solid #E3E0D8;">'
                f'{_fmt_int(flood_pts)} điểm hay ngập</span>'
            )
        elif flood_info.get("segments_with_history"):
            flood_chip_html = (
                '<span class="chip fa-header-chip fa-chip-stat" title="Số đoạn đường có ghi nhận ngập trong dữ liệu" '
                'style="background:#F1EFEA; color:#1B2430; border:1px solid #E3E0D8;">'
                f'{_fmt_int(flood_info["segments_with_history"])} đoạn đường từng ngập</span>'
            )
    except Exception:
        flood_chip_html = ""

    header_html = (
        f'<div class="fa-header" role="region" aria-label="Thanh đầu trang FloodAware" style="background:#FFFFFF; border:1px solid #E3E0D8; color:#1B2430;">'
        f'<div class="fa-brand-group">'
        f'<div class="fa-logo-box" aria-hidden="true">🌊</div>'
        f'<span class="fa-brand-name" style="color:#1F5F99; font-weight:800;">FloodAware</span>'
        f'<div class="fa-brand-divider" style="background:#CFCAC0;" aria-hidden="true"></div>'
        f'<span class="fa-brand-subtitle" style="color:#3A4350; font-weight:600;">Tìm đường tránh ngập</span>'
        f'</div>'
        f'<div class="fa-header-right">'
        f'<span class="chip fa-header-chip fa-chip-stat" style="background:#F1EFEA; color:#1B2430; border:1px solid #E3E0D8;">Quận 7, Quận 8 &amp; Nhà Bè{street_chip_suffix}</span>'
        f'{flood_chip_html}'
        f'<span class="chip active fa-header-chip" style="background:#1F5F99; color:#FFFFFF; border:1px solid #1F5F99;">{w_icon} {w_text}</span>'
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


# Trước đây ghi "Rủi ro: 85%" cạnh nhãn "Gần như khô ráo": người xem hiểu là 85% khả năng ngập.
# Đây là điểm so sánh của mô hình (0–100), nên ghi đúng tên và thang điểm, giải thích khi rê chuột.
_RISK_TIP = (
    'title="Tính từ độ trũng mặt đường và báo ngập của cộng đồng, không phụ thuộc trời đang mưa hay không. '
    '0 là cao ráo, 100 là rất dễ ngập; không phải xác suất ngập."'
)


def _expected_badge(water_cm: Optional[float], text: str) -> str:
    """Nhãn độ sâu là ước lượng theo mức mưa đang dùng, nên ghi "Dự kiến: …" (trừ khi chỉ có độ trũng)."""
    if water_cm is None:
        return text
    return "Dự kiến: " + text[:1].lower() + text[1:]


def _risk_line(score: float, suffix: str = "") -> str:
    return (
        f'• <span {_RISK_TIP}>Mức dễ ngập:</span> <b style="color:#1B2430;">{score:.0f}/100</b>{suffix}<br>'
    )


def _route_card_html(
    kind: str, title: str, length_m: float, minutes: int, level: str, badge: str, badge_css: str, lines: str,
    *, recommend: bool = False, reference: bool = False,
) -> str:
    """Một thẻ tuyến: tên, thời gian, quãng đường (số chạy), nhãn độ sâu dự kiến, các dòng chi tiết."""
    palette = {
        "shortest": ("#FFFCFB", "#E9A49D", "#A52D25", "stagger-1"),
        "safe": ("#EDF5EF", "#A9D6B9", "#236B46", "stagger-2"),
    }
    bg, border, title_color, stagger = palette[kind]
    is_km = length_m >= 1000
    target = f"{length_m / 1000.0:.2f}" if is_km else f"{length_m:.0f}"
    tag = ('<span class="route-recommend-badge">Đề xuất</span>' if recommend
           else '<span class="route-reference-badge">Chỉ tham khảo</span>' if reference else "")
    return (
        f'<div class="route-compact-box {kind} {stagger}" style="background:{bg}; border:1.5px solid {border}; '
        f'border-radius:10px; padding:10px 14px; color:#1B2430;">'
        f'<div class="route-card-top">'
        f'<span class="route-card-label" style="color:{title_color}; font-weight:700;">{title} {tag}</span>'
        f'<span class="route-time-meta" style="color:#545E6B;">~{minutes} phút</span>'
        f'</div>'
        f'<div class="route-distance-big" style="color:#1B2430; font-weight:800;">'
        f'<span class="count-up-num" data-target="{target}" data-decimals="{2 if is_km else 0}" '
        f'data-comma-dec="{1 if is_km else 0}" data-suffix="{" km" if is_km else " m"}" style="color:#1B2430;">'
        f'{_format_distance(length_m)}</span>'
        f'</div>'
        f'<div style="margin-bottom:6px;"><span class="badge-risk-{level}" style="{badge_css}">{html.escape(badge)}</span></div>'
        f'<div class="route-meta-detail" style="color:#3A4350;">{lines}</div>'
        f'</div>'
    )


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
                Nhập điểm đi, điểm đến rồi bấm <b>Tìm đường an toàn</b>, hoặc lên kế hoạch theo thời tiết.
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
    # Hai tuyến trùng nhau (tuyến ngắn nhất đã là tuyến ít rủi ro nhất): không hiện "đi vòng +1 phút" hay "Giảm 0%".
    same_route = (
        list(getattr(c.shortest_path, "node_ids", None) or [None]) == list(getattr(c.flood_aware_path, "node_ids", None) or [])
        or abs(safe_len - short_len) < 1.0
    )
    diff_min = max(0, safe_min - short_min)
    diff_min_txt = f"+{diff_min} phút" if diff_min >= 1 else "+&lt;1 phút"

    short_risk = c.shortest_path.average_risk_score * 100.0
    safe_risk = c.flood_aware_path.average_risk_score * 100.0
    clearance_cm = active_vehicle.safe_clearance_m * 100.0
    # Độ sâu nước theo mô hình của lõi tất định (src/ui/route_depth.py), không phải độ trũng mặt đường.
    short_level, short_badge = depth_badge(short_water_cm, clearance_cm, c.shortest_path.max_sink_depth_m * 100.0)
    safe_level, safe_badge = depth_badge(safe_water_cm, clearance_cm, c.flood_aware_path.max_sink_depth_m * 100.0)
    badge_style = {
        "high": "background:#F8E1DE; color:#A52D25; border:1px solid #E9A49D;",
        "mid": "background:#F8EED2; color:#84470F; border:1px solid #E8C36A;",
        "safe": "background:#E1F0E6; color:#276F48; border:1px solid #A9D6B9;",
    }

    detour_str = _format_distance(c.distance_overhead_m)
    actual_detour_pct = (
        ((safe_len - short_len) / short_len * 100.0) if short_len > 0 else 0.0
    )
    if same_route:
        actual_detour_pct = 0.0
    within_tolerance = actual_detour_pct <= float(max_detour_pct)
    tol_badge_cls = "badge-risk-safe" if within_tolerance else "badge-risk-mid"
    tol_status_txt = (
        f"Trong mức bạn chấp nhận (≤ {max_detour_pct}%)"
        if within_tolerance
        else f"Xa hơn mức bạn chấp nhận ({max_detour_pct}%)"
    )

    short_badge = _expected_badge(short_water_cm, short_badge)
    safe_badge = _expected_badge(safe_water_cm, safe_badge)
    clearance_line = f'• Xe chịu được: nước dưới <b style="color:#1B2430;">{clearance_cm:.0f} cm</b>'
    # Tuyến ít ngập nhất vẫn có nước sâu hơn mức xe chịu được: không gọi là "đề xuất" (trước đây luôn gắn nhãn,
    # mâu thuẫn với khung chỉ đường ghi "chỉ để tham khảo").
    safe_over = safe_water_cm is not None and safe_water_cm > clearance_cm

    if same_route:
        # Hai tuyến là một: một thẻ duy nhất thay vì hai thẻ giống hệt nhau.
        cards_html = (
            _route_card_html(
                "safe", "Tuyến tìm được" if safe_over else "Tuyến đề xuất", safe_len, safe_min, safe_level,
                safe_badge, badge_style[safe_level],
                f'{_risk_line(safe_risk)}{clearance_line}', recommend=False,
            )
            + '<div class="route-detour-footer stagger-3" style="background:#FFFFFF; border:1px solid #E3E0D8; color:#1B2430;">'
            '<span>Tuyến ngắn nhất cũng là tuyến ít ngập nhất, không cần đi vòng.</span></div>'
        )
        st.markdown(cards_html, unsafe_allow_html=True)
        return

    safe_lines = (
        f'{_risk_line(safe_risk, f" (Giảm {c.risk_reduction_percent:.0f}%)")}'
        f'• Đi vòng: <b style="color:#1B2430;">+{detour_str}</b> ({diff_min_txt})'
    )
    footer_html = (
        f'<span>Đi vòng thực tế: <b style="color:#1B2430;">+{detour_str} (+{actual_detour_pct:.0f}%)</b></span>'
        f'<span class="{tol_badge_cls}">{tol_status_txt}</span>'
    )
    cards_html = (
        '<div class="route-compare-grid">'
        + _route_card_html(
            "shortest", "Ngắn nhất", short_len, short_min, short_level, short_badge, badge_style[short_level],
            f'{_risk_line(short_risk)}{clearance_line}',
        )
        + _route_card_html(
            "safe", "Ít ngập nhất", safe_len, safe_min, safe_level, safe_badge, badge_style[safe_level],
            safe_lines, recommend=not safe_over, reference=safe_over,
        )
        + '</div>'
        f'<div class="route-detour-footer stagger-3" style="background:#FFFFFF; border:1px solid #E3E0D8; color:#1B2430;">'
        f'{footer_html}'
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
    """Escape untrusted text, preserve explicit line breaks (<br>), and render inline bold/code."""
    br_token = "\u0000BR_TOKEN\u0000"
    prepared = re.sub(r"<br\s*/?>", br_token, text, flags=re.IGNORECASE)
    escaped = html.escape(prepared).replace(br_token, "<br>")
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"`([^`]+?)`", r"<code>\1</code>", escaped)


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


_MD_TABLE_SEP_RE = re.compile(r"^\|(?:\s*:?-{2,}:?\s*\|)+$")


def _is_md_table_row(line: str) -> bool:
    stripped = line.strip()
    return len(stripped) >= 3 and stripped.startswith("|") and stripped.endswith("|")


def _split_md_table_cells(line: str) -> List[str]:
    inner = line.strip()[1:-1]
    return [cell.strip() for cell in inner.split("|")]


def _format_table_cell_html(cell: str) -> tuple[str, str]:
    """Định dạng nội dung 1 ô bảng HTML an toàn và nhận diện cột số / trạng thái."""
    low = cell.strip().lower()
    is_num = bool(re.match(r"^(?:[+\-≤~]|\d)", cell.strip()))
    cls = ' class="num"' if is_num else ""
    if "đạt ngưỡng" in low:
        return cls, f'<span class="chat-table-pill-ok">{_chat_inline_html(cell)}</span>'
    if "warn" in low or "tham khảo" in low:
        return cls, f'<span class="chat-table-pill-warn">{_chat_inline_html(cell)}</span>'
    return cls, _chat_inline_html(cell)


def _render_markdown_table(table_lines: List[str]) -> str:
    """Chuyển khối bảng Markdown `| ... |` sang HTML `<table>` chuẩn SaaS."""
    headers = _split_md_table_cells(table_lines[0])
    body_rows = [
        _split_md_table_cells(r)
        for r in table_lines[1:]
        if not _MD_TABLE_SEP_RE.match(r.strip())
    ]
    th_cells = []
    for idx, head in enumerate(headers):
        col_is_num = any(
            idx < len(row) and bool(re.match(r"^(?:[+\-≤~]|\d)", row[idx].strip()))
            for row in body_rows
        )
        cls = ' class="num"' if col_is_num else ""
        th_cells.append(f"<th{cls}>{_chat_inline_html(head)}</th>")

    tr_html = []
    for row in body_rows:
        tds = []
        for idx in range(len(headers)):
            val = row[idx] if idx < len(row) else ""
            cls, rendered = _format_table_cell_html(val)
            tds.append(f"<td{cls}>{rendered}</td>")
        tr_html.append(f"<tr>{''.join(tds)}</tr>")

    return (
        '<div class="chat-table-wrap">'
        '<table class="chat-md-table">'
        f'<thead><tr>{"".join(th_cells)}</tr></thead>'
        f'<tbody>{"".join(tr_html)}</tbody>'
        "</table></div>"
    )


_MD_HEADING_RE = re.compile(r"^#{1,4}\s+(.+)$")


def _render_markdown_blocks(
    raw_lines: List[str],
    *,
    style_lead: bool = True,
    branch_code: Optional[str] = None,
) -> str:
    """Render dòng văn bản, tiêu đề Markdown (`###`) và bảng Markdown sang HTML an toàn."""
    blocks: List[str] = []
    idx = 0
    total = len(raw_lines)
    while idx < total:
        line = raw_lines[idx]
        if _is_md_table_row(line):
            tbl_lines = [line]
            j = idx + 1
            while j < total and _is_md_table_row(raw_lines[j]):
                tbl_lines.append(raw_lines[j])
                j += 1
            if len(tbl_lines) >= 2 and any(_MD_TABLE_SEP_RE.match(t.strip()) for t in tbl_lines[1:3]):
                blocks.append(_render_markdown_table(tbl_lines))
                idx = j
                continue

        heading_m = _MD_HEADING_RE.match(line)
        if heading_m:
            blocks.append(f'<div class="chat-md-heading">{_chat_inline_html(heading_m.group(1))}</div>')
            idx += 1
            continue

        if re.match(r"^[-*]\s+", line):
            line = "• " + line[2:].strip()

        kind = ""
        if style_lead:
            if line.startswith(("Nguồn:", "Nguồn mưa:")):
                kind = " source"
            elif line.startswith(("Lưu ý:", "Mình hiểu ")):
                kind = " note"
            elif (
                (idx == 0 or (idx == 1 and raw_lines[0].startswith("Mình hiểu ")))
                and total > 1
                and branch_code not in ("CHAT", "CLARIFY")
            ):
                kind = " lead"
        blocks.append(f'<p class="chat-answer-line{kind}">{_chat_inline_html(line)}</p>')
        idx += 1
    return "".join(blocks)


def _render_chat_answer(message: ChatMessage) -> str:
    """Show the lead, Markdown tables, facts, caveats and source as readable, escaped blocks."""
    raw_lines = [line.strip() for line in message.content.splitlines() if line.strip()]
    if len(raw_lines) == 1 and len(raw_lines[0]) > 220 and not _is_md_table_row(raw_lines[0]):
        # Older and model-generated replies may still arrive as one long paragraph.
        raw_lines = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ỹ])", raw_lines[0])
    inner_html = _render_markdown_blocks(raw_lines, style_lead=True, branch_code=message.branch_code)
    return f'<div class="chat-answer">{inner_html}</div>'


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
            # Câu cảnh báo không dấu của router → có dấu (chỉ khi vẽ, không đổi tin nhắn đã lưu)
            answer_html = _render_chat_answer(replace(msg, content=accent_router_text(msg.content)))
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
                        '<div style="border:1px solid rgba(140,147,156,0.35); border-radius:10px; '
                        'padding:8px 10px; margin-top:6px; background:rgba(250,249,246,0.85);">'
                        f'<div style="font-weight:700; font-size:13px; color:#1B2430;">📍 {road_lbl} ({dist_lbl})</div>'
                        f'<div style="font-size:12px; color:#3A4350; margin-top:2px;">{seg_lbl}</div>'
                        f'<div style="font-size:12px; color:#232D3A; margin-top:4px;">'
                        f'🌊 Ngập TB: <b>{float(typ_cm):.0f} cm</b> (Cực đại <b>{float(max_cm):.0f} cm</b>) • '
                        f'⚡ Nguyên nhân: <b>{cause_lbl}</b></div>'
                        f'<div style="font-size:11.5px; color:#4A5361; margin-top:2px;">🕒 {win_lbl}</div>'
                        f'<div style="font-size:11px; color:#5B6573; margin-top:2px;">📚 Nguồn: {src_lbl} ({period_lbl})</div>'
                        '</div>'
                    )
                flood_cards_html = (
                    '<div style="margin-top:8px;">'
                    '<div style="font-size:12.5px; font-weight:700; color:#1B2430;">📊 Hồ sơ điểm ngập lịch sử</div>'
                    f'{"".join(card_rows)}'
                    '</div>'
                )

            articles_html = ""
            articles = getattr(msg, "articles", None) or []
            if articles:
                art_rows = []
                for art in articles[:3]:
                    art_title = html.escape(str(art.get("article_title", "Bài viết tư liệu")))
                    art_pub = html.escape(str(art.get("publisher", "")))
                    art_date = html.escape(str(art.get("published_date", "")))
                    art_sum = html.escape(str(art.get("article_summary", "")))
                    raw_url = str(art.get("article_url", "")).strip()
                    ev_badge = (
                        "🌐 Tin trực tuyến"
                        if art.get("evidence_type") == "live_press"
                        else "📄 Báo cáo kỹ thuật"
                        if art.get("evidence_type") == "official_report"
                        else "📰 Báo chí"
                    )
                    link_html = (
                        f'<div style="margin-top:5px;">'
                        f'<a href="{html.escape(raw_url, quote=True)}" target="_blank" rel="noopener noreferrer" '
                        f'style="font-size:12px; font-weight:600; color:#2F7EC1; text-decoration:none;">'
                        f'Đọc bài viết gốc ↗</a></div>'
                        if raw_url.startswith(("https://", "http://"))
                        else ""
                    )
                    art_rows.append(
                        '<div style="border:1px solid rgba(47,126,193,0.28); border-radius:10px; '
                        'padding:8px 10px; margin-top:6px; background:rgba(234,241,249,0.75);">'
                        f'<div style="font-size:11px; font-weight:600; color:#296FAB;">'
                        f'{ev_badge} • {art_pub} ({art_date})</div>'
                        f'<div style="font-weight:700; font-size:12.5px; color:#1B2430; margin-top:2px;">{art_title}</div>'
                        f'<div style="font-size:12px; color:#3A4350; margin-top:3px; line-height:1.45;">{art_sum}</div>'
                        f'{link_html}'
                        '</div>'
                    )
                articles_html = (
                    '<div style="margin-top:8px;">'
                    '<div style="font-size:12.5px; font-weight:700; color:#1B2430;">Nguồn tin</div>'
                    f'{"".join(art_rows)}'
                    '</div>'
                )

            media_html = ""
            media_items = getattr(msg, "media_items", None) or []
            if media_items:
                real_cards: List[str] = []
                diagram_cards: List[str] = []
                for item in media_items:
                    data_uri = str(item.get("data_uri") or "").strip()
                    image_url = str(item.get("image_url") or "").strip()
                    img_src = (
                        data_uri
                        if data_uri.startswith("data:image/")
                        else image_url
                        if image_url.startswith(("https://", "http://"))
                        else ""
                    )
                    if not img_src:
                        continue
                    is_real_photo = item.get("media_kind") == "real_photo"
                    is_live_photo = bool(item.get("is_live_photo"))
                    kind_badge = (
                        '<span style="display:inline-block; background:#1F6FEB; color:#FFF; '
                        'font-size:10.5px; font-weight:700; padding:2px 7px; border-radius:999px; margin-bottom:4px;">'
                        '🌐 Ảnh báo chí trực tuyến mới nhất</span>'
                        if is_live_photo
                        else '<span style="display:inline-block; background:#C8382E; color:#FFF; '
                        'font-size:10.5px; font-weight:700; padding:2px 7px; border-radius:999px; margin-bottom:4px;">'
                        '📸 Ảnh thực tế hiện trường / báo chí</span>'
                        if is_real_photo
                        else '<span style="display:inline-block; background:#2470AA; color:#FFF; '
                        'font-size:10.5px; font-weight:700; padding:2px 7px; border-radius:999px; margin-bottom:4px;">'
                        '📐 Sơ đồ mặt cắt ngưỡng ngập (15/25/45 cm)</span>'
                    )
                    title_lbl = html.escape(str(item.get("title", "Tư liệu điểm ngập")))
                    cap_lbl = html.escape(str(item.get("photo_credit") or item.get("caption", "")))
                    src_lbl = html.escape(str(item.get("source", "")))
                    per_lbl = html.escape(str(item.get("recorded_period", "")))
                    card_markup = (
                        '<div style="margin-top:8px; border:1px solid rgba(108,166,219,0.35); '
                        'border-radius:10px; overflow:hidden; background:#1B2430;">'
                        f'<img src="{html.escape(img_src, quote=True)}" alt="{title_lbl}" '
                        'style="width:100%; height:auto; max-height:360px; object-fit:cover; display:block;" />'
                        f'<div style="padding:7px 10px; font-size:11.5px; color:#E3E0D8;">'
                        f'{kind_badge}<br><b>{title_lbl}</b><br>{cap_lbl}'
                        f'<div style="color:#8C939C; margin-top:2px;">Nguồn: {src_lbl}'
                        + (f" ({per_lbl})" if per_lbl and per_lbl not in src_lbl else "")
                        + '</div></div></div>'
                    )
                    if is_real_photo:
                        if len(real_cards) < 3:
                            real_cards.append(card_markup)
                    elif len(diagram_cards) < 2:
                        diagram_cards.append(card_markup)

                if real_cards:
                    diagram_toggle = (
                        '<details class="chat-route-details" style="margin-top:8px;">'
                        '<summary>📐 Xem thêm sơ đồ kỹ thuật ngưỡng gầm xe (15/25/45 cm)</summary>'
                        f'<div class="chat-route-details-body">{"".join(diagram_cards)}</div>'
                        '</details>'
                        if diagram_cards
                        else ""
                    )
                    media_html = f'<div style="margin-top:8px;">{"".join(real_cards)}{diagram_toggle}</div>'
                elif diagram_cards:
                    media_html = f'<div style="margin-top:8px;">{"".join(diagram_cards)}</div>'

            analysis_html = ""
            ai_analysis = getattr(msg, "ai_analysis", None)
            if ai_analysis:
                analysis_lines = [ln.strip() for ln in str(ai_analysis).splitlines() if ln.strip()]
                safe_analysis = _render_markdown_blocks(analysis_lines, style_lead=False)
                analysis_html = (
                    '<div style="margin-top:8px; padding:8px 10px; border-radius:10px; '
                    'background:rgba(27,36,48,0.04); border:1px solid rgba(140,147,156,0.3); '
                    'font-size:12.5px; color:#232D3A;">'
                    '<div style="font-weight:700; color:#1B2430; margin-bottom:4px;">'
                    'Phân tích lộ trình và mức ngập</div>'
                    f'<div class="chat-answer">{safe_analysis}</div>'
                    '</div>'
                )

            clarify_html = ""
            clarify_q = getattr(msg, "clarification_question", None)
            if clarify_q:
                clarify_html = (
                    '<div style="margin-top:8px; padding:8px 10px; border-left:3px solid #2F7EC1; '
                    'background:rgba(47,126,193,0.08); border-radius:0 8px 8px 0; font-size:12.5px; color:var(--body-text);">'
                    f'<b>Bạn có thể hỏi tiếp:</b> {html.escape(str(clarify_q))}'
                    '</div>'
                )

            evidence_bundle = f"{analysis_html}{flood_cards_html}{articles_html}{media_html}"
            response_depth = getattr(msg, "response_depth", "detailed")
            branch_code = getattr(msg, "branch_code", None)
            if (
                response_depth == "concise"
                and branch_code not in ("FLOOD_HISTORY", "ROUTE_EXPLANATION")
                and evidence_bundle
            ):
                evidence_block = (
                    '<details class="chat-route-details">'
                    '<summary>Xem chi tiết, ảnh và nguồn tin</summary>'
                    f'<div class="chat-route-details-body">{evidence_bundle}</div>'
                    '</details>'
                )
            else:
                evidence_block = evidence_bundle

            bubbles_html.append(
                f'<div class="chat-row assistant">'
                f'<div class="chat-bubble assistant">'
                f'<div class="chat-meta">'
                f'<span>FloodAware</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"{answer_html}"
                f"{details_html}"
                f"{evidence_block}"
                f"{clarify_html}"
                f"</div>"
                f"</div>"
            )

    if show_typing_indicator:
        bubbles_html.append(
            '<div class="chat-row assistant">'
            '<div class="typing-indicator" title="Đang trả lời">'
            '<span style="margin-right:4px; font-weight:600; color:var(--primary);">Đang trả lời</span>'
            '<span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>'
            "</div>"
            "</div>"
        )

    # Mới chỉ có lời chào: gợi ý vài câu hỏi mẫu để khung chat không trống trơn.
    only_greeting = (
        tall_mode
        and len(messages) == 1
        and messages[0].role == "assistant"
        and not getattr(messages[0], "details", None)
        and not (getattr(messages[0], "flood_records", None) or [])
    )
    if only_greeting:
        bubbles_html.append(
            '<div class="chat-empty-hint">'
            '<div class="chat-empty-hint-title">Bạn có thể hỏi, ví dụ:</div>'
            '<div class="chat-empty-hint-item">Mình đi từ Cầu Kênh Tẻ đến RMIT, đường nào ít ngập?</div>'
            '<div class="chat-empty-hint-item">Quận 7 hiện có mưa không?</div>'
            '<div class="chat-empty-hint-item">Đường nào ngập?</div>'
            '</div>'
        )

    vp_cls = "chat-viewport-tall" if tall_mode else "chat-viewport"
    st.markdown(
        f'<div class="{vp_cls}">{"".join(bubbles_html)}</div>',
        unsafe_allow_html=True,
    )


def render_flood_risk_legend_card() -> None:
    """
    Hiển thị Bảng phân loại Mức độ rủi ro ngập thống nhất toàn ứng dụng (Giai đoạn 5: luôn kèm icon + nhãn chữ):
    - An toàn: #2F7EC1 (< 10 cm)
    - Nhẹ: #C9A227 (10 – 30 cm)
    - Cảnh báo: #DD7A2B (30 – 100 cm)
    - Nguy hiểm: #C8382E (> 100 cm)
    """
    legend_html = (
        '<div>'
        '<div class="saas-section-title" style="font-size:15px; margin-bottom:8px;">'
        '<span>Các mức ngập dùng trong app</span>'
        '</div>'
        '<div class="risk-tier-list">'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-high);"></span>'
        '<div>'
        '<div class="risk-tier-name">Nguy hiểm (Ngập sâu)</div>'
        '<div class="risk-tier-desc">Ngập lút ống pô/gầm xe, tuyệt đối tránh</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-high">⚠️ Nguy hiểm (&gt; 100 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-mid);"></span>'
        '<div>'
        '<div class="risk-tier-name">Cảnh báo (Ngập trung bình)</div>'
        '<div class="risk-tier-desc">Nguy cơ chết máy với xe tay ga/xe số</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-mid">⚡ Cảnh báo (30 – 100 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-low);"></span>'
        '<div>'
        '<div class="risk-tier-name">Nhẹ (Đọng nước mặt đường)</div>'
        '<div class="risk-tier-desc">Có thể di chuyển chậm, chú ý quan sát</div>'
        '</div>'
        '</div>'
        '<span class="badge-risk-low">💧 Nhẹ (10 – 30 cm)</span>'
        '</div>'
        '<div class="risk-tier-item">'
        '<div class="risk-tier-left">'
        '<span class="risk-dot" style="background:var(--risk-safe);"></span>'
        '<div>'
        '<div class="risk-tier-name">An toàn (Cốt nền cao)</div>'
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
