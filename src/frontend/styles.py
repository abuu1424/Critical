"""CSS toàn trang và các khối HTML nhỏ (thước đo nước, nhãn trạng thái, thẻ KPI)."""

from __future__ import annotations

import html

from . import theme
from .kpi import RouteKpis
from .view_models import RouteResult, RouterStatus

GLOBAL_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap');

html, body, .stApp, .stMarkdown, button, input, textarea, select, label, p, li {{
  font-family: {theme.FONT_FAMILY};
}}
[data-testid="stIconMaterial"] {{ font-family: "Material Symbols Rounded" !important; }}
.stApp {{ background: {theme.PAPER}; color: {theme.INK}; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1380px; }}
h1, h2, h3 {{ color: {theme.INK}; letter-spacing: -0.01em; }}

.far-header {{ display: flex; align-items: flex-end; justify-content: space-between;
  gap: 1rem; border-bottom: 2px solid {theme.INK}; padding-bottom: .6rem; margin-bottom: 1.1rem; flex-wrap: wrap; }}
.far-header h1 {{ font-size: 1.75rem; font-weight: 700; margin: 0; line-height: 1.15; }}
.far-header p {{ margin: .2rem 0 0; color: {theme.INK_MUTED}; font-size: .95rem; }}
.far-source {{ font-size: .8rem; color: {theme.INK_MUTED}; border: 1px solid {theme.RULE};
  background: {theme.SURFACE}; padding: .25rem .6rem; border-radius: 999px; white-space: nowrap; }}
.far-source.demo {{ color: #7A5A00; border-color: #E8D18A; background: #FFF8E1; }}

.far-panel-title {{ font-size: 1rem; font-weight: 600; margin: 0 0 .5rem; color: {theme.INK}; }}

.far-answer {{ background: {theme.SURFACE}; border-left: 4px solid {theme.WATER};
  padding: .85rem 1rem; border-radius: 0 6px 6px 0; font-size: 1.02rem; line-height: 1.55; margin-bottom: .8rem; }}

.far-status {{ padding: .7rem 1rem; border-radius: 6px; margin-bottom: .8rem; line-height: 1.5; font-size: .95rem; }}
.far-status b {{ display: block; margin-bottom: .15rem; }}
.far-status ul {{ margin: .3rem 0 0 1.1rem; padding: 0; }}
.far-status.warn {{ background: #FFF4D6; border: 1px solid #E9C766; color: #5B4300; }}
.far-status.clarify {{ background: #E6F1F8; border: 1px solid #A9CBE2; color: {theme.INK}; }}
.far-status.refuse {{ background: #EEF0F2; border: 1px solid #C8CED3; color: #39434B; }}
.far-status.report {{ background: #E3F3EA; border: 1px solid #9ED0B4; color: #174B33; }}
.far-status.note {{ background: {theme.SURFACE}; border: 1px solid {theme.RULE}; color: {theme.INK}; }}

.far-kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0;
  background: {theme.SURFACE}; border: 1px solid {theme.RULE}; border-radius: 6px; margin-bottom: .9rem; }}
.far-kpi {{ padding: .7rem .9rem; border-right: 1px solid {theme.RULE}; }}
.far-kpi:last-child {{ border-right: none; }}
.far-kpi .v {{ font-size: 1.45rem; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.2; }}
.far-kpi .l {{ font-size: .82rem; color: {theme.INK_MUTED}; margin-top: .1rem; }}
@media (max-width: 760px) {{
  .far-kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .far-kpi:nth-child(2) {{ border-right: none; }}
  .far-kpi:nth-child(-n+2) {{ border-bottom: 1px solid {theme.RULE}; }}
}}

/* Thước đo nước: hai cột nước so với ngưỡng của phương tiện */
.far-gauge {{ background: {theme.SURFACE}; border: 1px solid {theme.RULE}; border-radius: 6px; padding: .8rem .9rem .7rem; }}
.far-gauge .cap {{ font-size: .85rem; color: {theme.INK_MUTED}; margin-bottom: .5rem; line-height: 1.4; }}
.far-gauge .body {{ display: grid; grid-template-columns: 34px 1fr 1fr; gap: .6rem; align-items: end; }}
.far-gauge .scale {{ position: relative; height: 170px; margin-bottom: 1.45rem; }}
.far-gauge .scale span {{ position: absolute; right: 0; transform: translateY(50%); font-size: .7rem;
  color: {theme.INK_MUTED}; font-variant-numeric: tabular-nums; }}
.far-gauge .tube {{ position: relative; height: 170px; border: 1.5px solid {theme.INK}; border-top: none;
  border-radius: 0 0 6px 6px; background:
  repeating-linear-gradient(to top, transparent 0 16px, {theme.RULE} 16px 17px); overflow: hidden; }}
.far-gauge .water {{ position: absolute; left: 0; right: 0; bottom: 0; background: {theme.WATER}; opacity: .75; }}
.far-gauge .over {{ position: absolute; left: 0; right: 0; background: {theme.DANGER}; opacity: .8; }}
.far-gauge .limit {{ position: absolute; left: -4px; right: -4px; border-top: 2px dashed {theme.DANGER}; }}
.far-gauge .val {{ text-align: center; font-weight: 700; font-size: 1.15rem; font-variant-numeric: tabular-nums; }}
.far-gauge .name {{ text-align: center; font-size: .8rem; color: {theme.INK_MUTED}; margin-top: .25rem; height: 1.2rem; line-height: 1.2rem; white-space: nowrap; }}
.far-gauge .key {{ display: flex; align-items: center; gap: .4rem; margin-top: .55rem; font-size: .8rem; color: {theme.INK}; }}
.far-gauge .key i {{ display: inline-block; width: 18px; border-top: 2px dashed {theme.DANGER}; }}

.far-disclaimer {{ font-size: .82rem; color: {theme.INK_MUTED}; border-top: 1px solid {theme.RULE};
  padding-top: .7rem; margin-top: 1.2rem; line-height: 1.5; }}

div[data-testid="stForm"] {{ background: {theme.SURFACE}; border: 1px solid {theme.RULE}; border-radius: 6px; }}
.stButton > button, .stFormSubmitButton > button {{ border-radius: 6px; font-weight: 600; }}
.stFormSubmitButton > button {{ background: {theme.INK}; color: #fff; border: 1px solid {theme.INK}; }}
.stFormSubmitButton > button:hover {{ background: #1C4A6B; color: #fff; border-color: #1C4A6B; }}
button:focus-visible {{ outline: 3px solid {theme.WATER} !important; outline-offset: 2px; }}
iframe {{ border-radius: 6px; }}
</style>
"""


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def header_html(source: str | None) -> str:
    if source == "pipeline":
        badge = '<span class="far-source">Đang dùng pipeline của nhóm</span>'
    elif source == "demo":
        badge = '<span class="far-source demo">Dữ liệu minh họa, chưa kết nối pipeline</span>'
    else:
        badge = ""
    return (
        '<div class="far-header"><div>'
        "<h1>Trợ lý tìm đường tránh ngập</h1>"
        "<p>Quận 7 và huyện Nhà Bè, TP.HCM. Hỏi đường bằng tiếng Việt, xem tuyến ngắn nhất và tuyến ít ngập.</p>"
        f"</div>{badge}</div>"
    )


STATUS_CLASS = {
    RouterStatus.WARN: ("warn", "Cảnh báo"),
    RouterStatus.CLARIFY: ("clarify", "Cần thêm thông tin"),
    RouterStatus.REFUSE: ("refuse", "Ngoài phạm vi hỗ trợ"),
    RouterStatus.REPORT: ("report", "Đã ghi nhận báo cáo ngập"),
    RouterStatus.COMPUTE: ("note", "Lưu ý"),
}


def status_html(result: RouteResult) -> str:
    """Khối trạng thái theo nhánh Router. COMPUTE không có cảnh báo -> chuỗi rỗng."""
    cls, title = STATUS_CLASS[result.status]
    items = list(result.warnings)
    if result.status == RouterStatus.COMPUTE and not items:
        return ""
    body = ""
    if result.status in (RouterStatus.CLARIFY, RouterStatus.REFUSE, RouterStatus.REPORT):
        body = f"<div>{_e(result.message)}</div>"
    if items:
        body += "<ul>" + "".join(f"<li>{_e(w)}</li>" for w in items) + "</ul>"
    return f'<div class="far-status {cls}" role="status"><b>{title}</b>{body}</div>'


def answer_html(message: str) -> str:
    return f'<div class="far-answer">{_e(message)}</div>'


def _fmt_signed(value: float, unit: str, decimals: int = 0) -> str:
    sign = "+" if value > 0 else ("−" if value < 0 else "")
    return f"{sign}{abs(value):.{decimals}f} {unit}"


def kpis_html(k: RouteKpis) -> str:
    if k.same_route:
        cells = [
            ("Khô ráo", "cả hai tuyến không có nước đọng"),
            ("0 cm", "độ sâu ngập lớn nhất"),
            (_fmt_signed(k.extra_length_m, "m"), "tuyến an toàn so với tuyến ngắn"),
            ("Tuyến ngắn", "là lựa chọn phù hợp"),
        ]
    else:
        cells = [
            (_fmt_signed(k.extra_length_m, "m"), f"quãng đường thêm ({k.extra_length_pct:.0f}%)"),
            (_fmt_signed(k.extra_time_min, "phút", 1), "thời gian thêm"),
            (f"{k.risk_reduction_pct:.0f}%", "rủi ro ngập giảm"),
            (f"{k.safe_max_depth_cm:.0f} / {k.short_max_depth_cm:.0f} cm", "ngập sâu nhất: an toàn / ngắn"),
        ]
    inner = "".join(f'<div class="far-kpi"><div class="v">{_e(v)}</div><div class="l">{_e(l)}</div></div>' for v, l in cells)
    return f'<div class="far-kpis">{inner}</div>'


def gauge_html(short_cm: float, safe_cm: float, limit_cm: float, vehicle_label: str) -> str:
    """Thước đo nước: cột nước của từng tuyến, vạch đứt đỏ là ngưỡng của xe."""
    top = max(60.0, limit_cm * 1.4, short_cm * 1.1, safe_cm * 1.1)
    top = float(int((top + 9) // 10 * 10))

    def pct(v: float) -> float:
        return max(0.0, min(100.0, v / top * 100))

    def tube(depth: float, name: str) -> str:
        water_h = pct(min(depth, limit_cm))
        over = ""
        if depth > limit_cm:
            over = f'<div class="over" style="bottom:{pct(limit_cm):.1f}%;height:{pct(depth) - pct(limit_cm):.1f}%"></div>'
        return (
            "<div>"
            f'<div class="val">{depth:.0f} cm</div>'
            f'<div class="tube" role="img" aria-label="{_e(name)}: ngập khoảng {depth:.0f} cm, ngưỡng {limit_cm:.0f} cm">'
            f'<div class="water" style="height:{water_h:.1f}%"></div>{over}'
            f'<div class="limit" style="bottom:{pct(limit_cm):.1f}%"></div></div>'
            f'<div class="name">{_e(name)}</div></div>'
        )

    ticks = "".join(
        f'<span style="bottom:{pct(v):.1f}%">{int(v)}</span>' for v in range(0, int(top) + 1, 10 if top <= 80 else 20)
    )
    return (
        '<div class="far-gauge">'
        f'<div class="cap">Độ sâu nước lớn nhất trên mỗi tuyến, so với ngưỡng an toàn của {_e(vehicle_label.lower())}.</div>'
        f'<div class="body"><div class="scale">{ticks}</div>'
        f"{tube(short_cm, 'Tuyến ngắn nhất')}{tube(safe_cm, 'Tuyến an toàn')}</div>"
        f'<div class="key"><i></i>Ngưỡng {limit_cm:.0f} cm; phần đỏ là nước vượt ngưỡng</div>'
        "</div>"
    )


DISCLAIMER = (
    "Kết quả là ước lượng rủi ro dựa trên mô hình địa hình, dự báo mưa và lịch triều, có sai số. "
    "Hệ thống không cam kết tuyến đường hoàn toàn không ngập. Hãy quan sát thực tế khi di chuyển."
)
