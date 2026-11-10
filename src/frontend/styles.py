"""CSS toàn trang và các khối HTML nhỏ (thẻ kết quả, chỉ số so sánh).

Nguyên tắc bố cục (sau góp ý "giao diện hơi rối"):
- Cột trái chỉ để NHẬP; cột phải chỉ để XEM KẾT QUẢ.
- Mỗi kết quả gói trong MỘT thẻ: câu trả lời + cảnh báo (nếu có) + 3 chỉ số.
- Bản đồ, mặt cắt dọc và bảng chi tiết nằm trong các tab, không xếp chồng.
"""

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
.block-container {{ padding-top: 1.4rem; padding-bottom: 1.5rem; max-width: 1320px; }}

.far-header {{ display: flex; align-items: baseline; justify-content: space-between; gap: 1rem;
  flex-wrap: wrap; padding-bottom: .75rem; margin-bottom: 1.25rem; border-bottom: 1px solid {theme.RULE}; }}
.far-header h1 {{ font-size: 1.5rem; font-weight: 700; margin: 0; padding: 0; line-height: 1.2; color: {theme.INK}; }}
.far-header p {{ margin: .15rem 0 0; color: {theme.INK_MUTED}; font-size: .92rem; }}
.far-source {{ font-size: .78rem; color: {theme.INK_MUTED}; white-space: nowrap; }}
.far-source::before {{ content: ""; display: inline-block; width: .5rem; height: .5rem; border-radius: 50%;
  background: {theme.SAFE}; margin-right: .4rem; vertical-align: .05rem; }}
.far-source.demo::before {{ background: {theme.AMBER}; }}

/* Thẻ kết quả: câu trả lời + cảnh báo + chỉ số, gói chung một khối */
.far-card {{ background: {theme.SURFACE}; border: 1px solid {theme.RULE}; border-left: 4px solid {theme.WATER};
  border-radius: 8px; padding: 1rem 1.15rem; margin-bottom: 1rem; }}
.far-card.warn {{ border-left-color: {theme.AMBER}; }}
.far-card.clarify {{ border-left-color: {theme.WATER}; }}
.far-card.refuse {{ border-left-color: {theme.INK_MUTED}; }}
.far-card.report {{ border-left-color: {theme.SAFE}; }}
.far-card .t {{ font-weight: 600; font-size: .9rem; margin-bottom: .25rem; color: {theme.INK}; }}
.far-card .msg {{ font-size: 1.02rem; line-height: 1.55; color: {theme.INK}; margin: 0; }}
.far-card .warns {{ margin: .6rem 0 0; padding: 0; list-style: none; }}
.far-card .warns li {{ font-size: .88rem; line-height: 1.45; color: #6B4E00; padding-left: 1.1rem; position: relative; margin-top: .2rem; }}
.far-card .warns li::before {{ content: "!"; position: absolute; left: 0; top: 0; font-weight: 700; color: {theme.AMBER}; }}
.far-kpis {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem;
  margin-top: .9rem; padding-top: .85rem; border-top: 1px solid {theme.RULE}; }}
.far-kpi .v {{ font-size: 1.35rem; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.2; color: {theme.INK}; }}
.far-kpi .l {{ font-size: .8rem; color: {theme.INK_MUTED}; margin-top: .15rem; line-height: 1.35; }}
@media (max-width: 640px) {{ .far-kpis {{ grid-template-columns: 1fr; gap: .6rem; }} }}

.far-legend {{ display: flex; flex-wrap: wrap; gap: .4rem 1.2rem; font-size: .82rem; color: {theme.INK_MUTED};
  margin: .1rem 0 .5rem; }}
.far-legend span {{ display: inline-flex; align-items: center; gap: .4rem; }}
.far-legend i {{ display: inline-block; width: 22px; height: 0; border-top-width: 3px; border-top-style: solid; }}
.far-legend i.dot {{ width: 10px; height: 10px; border: none; border-radius: 50%; }}

.far-disclaimer {{ font-size: .78rem; color: {theme.INK_MUTED}; margin-top: 1.5rem; line-height: 1.5; }}

div[data-testid="stForm"] {{ background: {theme.SURFACE}; border: 1px solid {theme.RULE}; border-radius: 8px; padding: 1rem; }}
.stFormSubmitButton > button {{ background: {theme.INK}; color: #fff; border: 1px solid {theme.INK}; border-radius: 6px; font-weight: 600; }}
.stFormSubmitButton > button:hover {{ background: #1C4A6B; color: #fff; border-color: #1C4A6B; }}
button:focus-visible {{ outline: 3px solid {theme.WATER} !important; outline-offset: 2px; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 1.25rem; }}
.stTabs [data-baseweb="tab"] {{ padding-left: 0; padding-right: 0; font-weight: 500; }}
iframe {{ border-radius: 6px; }}
</style>
"""


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def header_html(source: str | None) -> str:
    badge = ""
    if source == "pipeline":
        badge = '<span class="far-source">Đang dùng pipeline của nhóm</span>'
    elif source == "demo":
        badge = '<span class="far-source demo">Dữ liệu minh họa</span>'
    return (
        '<div class="far-header"><div>'
        "<h1>Trợ lý tìm đường tránh ngập</h1>"
        "<p>Quận 7 và huyện Nhà Bè, TP.HCM</p>"
        f"</div>{badge}</div>"
    )


STATUS_STYLE = {
    RouterStatus.COMPUTE: ("", ""),
    RouterStatus.WARN: ("warn", "Cảnh báo"),
    RouterStatus.CLARIFY: ("clarify", "Cần thêm thông tin"),
    RouterStatus.REFUSE: ("refuse", "Ngoài phạm vi hỗ trợ"),
    RouterStatus.REPORT: ("report", "Đã ghi nhận báo cáo ngập"),
}


def _fmt_signed(value: float, unit: str, decimals: int = 0) -> str:
    sign = "+" if value > 0 else ("−" if value < 0 else "")
    return f"{sign}{abs(value):.{decimals}f} {unit}"


def kpi_cells(k: RouteKpis, short_eta_min: float) -> list[tuple[str, str]]:
    """3 chỉ số so sánh hiển thị dưới câu trả lời."""
    if k.same_route:
        return [
            ("Khô ráo", "cả hai tuyến không có nước đọng"),
            (f"{short_eta_min:.0f} phút", "theo tuyến ngắn nhất"),
            ("0 cm", "độ sâu ngập lớn nhất"),
        ]
    return [
        (_fmt_signed(k.extra_length_m, "m"), f"đi thêm, khoảng {_fmt_signed(k.extra_time_min, 'phút', 0)}"),
        (f"{k.safe_max_depth_cm:.0f} cm", f"ngập sâu nhất trên tuyến an toàn (tuyến ngắn: {k.short_max_depth_cm:.0f} cm)"),
        (f"−{k.risk_reduction_pct:.0f}%" if k.risk_reduction_pct > 0 else "0%", "rủi ro ngập so với tuyến ngắn nhất"),
    ]


def result_card_html(result: RouteResult, kpis: RouteKpis | None = None) -> str:
    """Một thẻ duy nhất cho mọi nhánh Router: tiêu đề trạng thái, câu trả lời, cảnh báo, chỉ số."""
    cls, title = STATUS_STYLE[result.status]
    parts = [f'<div class="far-card {cls}" role="status">']
    if title:
        parts.append(f'<div class="t">{title}</div>')
    parts.append(f'<p class="msg">{_e(result.message)}</p>')
    if result.warnings:
        parts.append('<ul class="warns">' + "".join(f"<li>{_e(w)}</li>" for w in result.warnings) + "</ul>")
    if kpis is not None and result.has_routes:
        cells = kpi_cells(kpis, result.p_short.eta_min)
        parts.append(
            '<div class="far-kpis">'
            + "".join(f'<div class="far-kpi"><div class="v">{_e(v)}</div><div class="l">{_e(l)}</div></div>' for v, l in cells)
            + "</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def intro_card_html() -> str:
    return (
        '<div class="far-card"><p class="msg">Nhập điểm đi và điểm đến trong Quận 7 hoặc Nhà Bè, chọn phương tiện '
        "và mức mưa, rồi bấm “Tìm đường”. Hoặc chọn một kịch bản ở mục “Thử nhanh”.</p></div>"
    )


def legend_html(items: list[tuple[str, str, str]]) -> str:
    """items: (nhãn, màu, kiểu) với kiểu là 'solid', 'dashed' hoặc 'dot'."""
    spans = []
    for label, color, kind in items:
        if kind == "dot":
            mark = f'<i class="dot" style="background:{color}"></i>'
        else:
            mark = f'<i style="border-top-color:{color};border-top-style:{kind}"></i>'
        spans.append(f"<span>{mark}{_e(label)}</span>")
    return f'<div class="far-legend">{"".join(spans)}</div>'


DISCLAIMER = (
    "Kết quả là ước lượng rủi ro dựa trên mô hình địa hình, dự báo mưa và lịch triều, có sai số. "
    "Hệ thống không cam kết tuyến đường hoàn toàn không ngập. Hãy quan sát thực tế khi di chuyển."
)
