"""
src/ui/clean_layout.py
Giao diện gọn (Phạm Thành Lâm — Frontend & Trực quan hóa).

Làm lại bố cục theo góp ý "giao diện hơi rối" của giảng viên:
- Cột trái chỉ để NHẬP: tab "Tìm đường" và tab "Trợ lý AI".
- Cột phải chỉ để XEM: một thẻ kết quả + một khu vực hiển thị (2D / 3D / mặt cắt / thủy triều).
- Một chú giải duy nhất, ngưỡng ngập lấy đúng theo loại xe (15 / 25 / 45 cm).
- Cài đặt AI và thông tin kỹ thuật dồn xuống cuối trang.

Module chỉ ĐỌC kết quả của pipeline (ComputationResult, RoutingDecision); không tính lại
rủi ro hay tìm đường, đúng quy tắc tất định trong Agent.md.
"""

from __future__ import annotations

import html
from typing import List, Optional, Sequence, Tuple

import folium
import plotly.graph_objects as go
from branca.element import MacroElement, Template

from src.schemas.pipeline_schemas import (
    ComputationResult,
    PathSegmentProfile,
    RainLevel,
    RouteBranch,
    RoutingDecision,
    VehicleType,
)

# ---------------------------------------------------------------------------
# Bảng màu & kiểu chữ
# ---------------------------------------------------------------------------

INK = "#12324A"
INK_MUTED = "#5A7183"
PAPER = "#EEF3F5"
SURFACE = "#FFFFFF"
RULE = "#D3DEE5"
WATER = "#2E7FB8"
WATER_FILL = "rgba(46, 127, 184, 0.28)"
SHORT = "#C8352E"   # tuyến ngắn nhất (đỏ, nét đứt)
SAFE = "#1F8A5B"    # tuyến an toàn (xanh lá, nét liền)
AMBER = "#C98A00"   # ngập dưới ngưỡng xe
DANGER = "#B3261E"  # ngập vượt ngưỡng xe
FONT_FAMILY = "'Be Vietnam Pro', 'Segoe UI', system-ui, sans-serif"

VEHICLE_LABEL = {
    VehicleType.SCOOTER: "Xe tay ga",
    VehicleType.MOTORBIKE: "Xe số",
    VehicleType.CAR: "Ô tô",
}
RAIN_LABEL = {
    RainLevel.NONE: "Không mưa",
    RainLevel.LIGHT: "Mưa nhỏ",
    RainLevel.MEDIUM: "Mưa vừa",
    RainLevel.HEAVY: "Mưa lớn",
}

CLEAN_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap');
html, body, .stApp, .stMarkdown, button, input, textarea, select, label, p, li {{ font-family: {FONT_FAMILY}; }}
[data-testid="stIconMaterial"] {{ font-family: "Material Symbols Rounded" !important; }}
.stApp {{ background: {PAPER}; color: {INK}; }}
.block-container {{ padding-top: 3.2rem; padding-bottom: 1.5rem; max-width: 1360px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

.fa-head {{ display: flex; align-items: baseline; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
  padding-bottom: .7rem; margin-bottom: 1.1rem; border-bottom: 1px solid {RULE}; }}
.fa-head h1 {{ font-size: 1.5rem; font-weight: 700; margin: 0; padding: 0; line-height: 1.2; color: {INK}; }}
.fa-head p {{ margin: .15rem 0 0; color: {INK_MUTED}; font-size: .92rem; }}
.fa-head .src {{ font-size: .8rem; color: {INK_MUTED}; white-space: nowrap; }}
.fa-head .src::before {{ content: ""; display: inline-block; width: .5rem; height: .5rem; border-radius: 50%;
  background: {SAFE}; margin-right: .4rem; vertical-align: .05rem; }}
.fa-head .src.off::before {{ background: {AMBER}; }}

.fa-card {{ background: {SURFACE}; border: 1px solid {RULE}; border-left: 4px solid {WATER};
  border-radius: 8px; padding: 1rem 1.15rem; margin-bottom: .9rem; }}
.fa-card.warn {{ border-left-color: {AMBER}; }}
.fa-card.refuse {{ border-left-color: {INK_MUTED}; }}
.fa-card.report {{ border-left-color: {SAFE}; }}
.fa-card .t {{ font-weight: 600; font-size: .9rem; margin-bottom: .3rem; color: {INK}; }}
.fa-card .msg {{ font-size: 1.02rem; line-height: 1.55; color: {INK}; margin: 0; }}
.fa-card .warns {{ margin: .55rem 0 0; padding: 0; list-style: none; }}
.fa-card .warns li {{ font-size: .87rem; line-height: 1.45; color: #6B4E00; padding-left: 1.1rem; position: relative; margin-top: .2rem; }}
.fa-card .warns li::before {{ content: "!"; position: absolute; left: 0; font-weight: 700; color: {AMBER}; }}

.fa-routes {{ width: 100%; border-collapse: collapse; margin-top: .8rem; font-size: .92rem; border: none !important; }}
.fa-routes th, .fa-routes td {{ border-left: none !important; border-right: none !important; background: none !important; }}
.fa-routes thead tr, .fa-routes th {{ border-top: none !important; border-bottom: none !important; }}
.fa-routes th {{ text-align: left; font-weight: 500; font-size: .78rem; color: {INK_MUTED}; padding: 0 .5rem .35rem 0; }}
.fa-routes td {{ padding: .5rem .5rem .5rem 0; border-top: 1px solid {RULE}; font-variant-numeric: tabular-nums; }}
.fa-routes td.name {{ font-weight: 600; white-space: nowrap; }}
.fa-routes td.name i {{ display: inline-block; width: 20px; vertical-align: middle; margin-right: .45rem;
  border-top-width: 3px; border-top-style: solid; }}
.fa-routes .tag {{ font-size: .72rem; font-weight: 600; color: {SAFE}; margin-left: .35rem; }}
.fa-routes .over {{ color: {DANGER}; font-weight: 600; }}
.fa-gist {{ margin: .7rem 0 0; font-size: .92rem; color: {INK}; }}

.fa-legend {{ display: flex; flex-wrap: wrap; gap: .35rem 1.2rem; font-size: .8rem; color: {INK_MUTED}; margin: .45rem 0 .2rem; }}
.fa-legend span {{ display: inline-flex; align-items: center; gap: .4rem; }}
.fa-legend i {{ display: inline-block; width: 22px; height: 0; border-top-width: 3px; border-top-style: solid; }}
.fa-legend i.dot {{ width: 10px; height: 10px; border: none; border-radius: 50%; }}

.fa-foot {{ font-size: .78rem; color: {INK_MUTED}; margin-top: 1.2rem; line-height: 1.5; }}
.stButton > button[kind="primary"] {{ background: {INK}; border-color: {INK}; font-weight: 600; }}
.stButton > button[kind="primary"]:hover {{ background: #1C4A6B; border-color: #1C4A6B; }}
button:focus-visible {{ outline: 3px solid {WATER} !important; outline-offset: 2px; }}
.stTabs [data-baseweb="tab-list"] {{ gap: 1.25rem; }}
.stTabs [data-baseweb="tab"] {{ padding-left: 0; padding-right: 0; font-weight: 500; }}
iframe {{ border-radius: 6px; }}
</style>
"""


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def format_distance(length_m: float) -> str:
    """850 -> '850 m'; 1480 -> '1,48 km' (dấu phẩy thập phân kiểu Việt Nam)."""
    if length_m < 1000:
        return f"{length_m:.0f} m"
    return f"{length_m / 1000:.2f} km".replace(".", ",")


def travel_minutes(length_m: float, vehicle: VehicleType) -> int:
    """Ước tính thời gian (phút) với tốc độ nội đô; cùng giả định với liquid_glass_theme."""
    speed = {VehicleType.SCOOTER: 330.0, VehicleType.MOTORBIKE: 350.0, VehicleType.CAR: 300.0}.get(vehicle, 330.0)
    return max(2, round(length_m / speed))


def max_depth_cm(path: PathSegmentProfile) -> float:
    """Độ ngập sâu nhất ước tính trên tuyến (cm), lấy từ max_sink_depth_m của pipeline."""
    return path.max_sink_depth_m * 100.0


# ---------------------------------------------------------------------------
# Khối HTML
# ---------------------------------------------------------------------------


def header_html(area_text: str, offline: bool) -> str:
    src = '<span class="src off">Trợ lý AI: chế độ offline</span>' if offline else '<span class="src">Trợ lý AI: tự chọn mô hình</span>'
    return (
        '<div class="fa-head"><div><h1>Trợ lý tìm đường tránh ngập</h1>'
        f"<p>{_e(area_text)}</p></div>{src}</div>"
    )


def route_card_html(
    computation: ComputationResult,
    decision: Optional[RoutingDecision],
    vehicle: VehicleType,
) -> str:
    """Thẻ kết quả: tóm tắt một câu, bảng 2 tuyến, cảnh báo (nếu có)."""
    c = computation
    limit_cm = vehicle.safe_clearance_m * 100.0
    short, safe = c.shortest_path, c.flood_aware_path
    same = c.distance_overhead_m <= 0 and abs(short.total_length_m - safe.total_length_m) < 1
    warns: Sequence[str] = decision.warning_messages if decision else []
    is_warn = bool(decision and decision.branch == RouteBranch.WARN)

    if same:
        gist = (
            f"Tuyến ngắn nhất cũng là tuyến an toàn nhất hiện có: {format_distance(short.total_length_m)}, "
            f"khoảng {travel_minutes(short.total_length_m, vehicle)} phút."
        )
    else:
        extra_min = max(0, travel_minutes(safe.total_length_m, vehicle) - travel_minutes(short.total_length_m, vehicle))
        gist = (
            f"Nên đi tuyến an toàn: đi thêm {format_distance(c.distance_overhead_m)}"
            f"{f' (khoảng +{extra_min} phút)' if extra_min else ''} để giảm "
            f"{c.risk_reduction_percent:.0f}% rủi ro ngập so với tuyến ngắn nhất."
        )

    def row(label: str, color: str, style: str, path: PathSegmentProfile, tag: str = "") -> str:
        depth = max_depth_cm(path)
        depth_cls = ' class="over"' if depth > limit_cm else ""
        tag_html = f'<span class="tag">{_e(tag)}</span>' if tag else ""
        return (
            "<tr>"
            f'<td class="name"><i style="border-top-color:{color};border-top-style:{style}"></i>{_e(label)}{tag_html}</td>'
            f"<td>{format_distance(path.total_length_m)}</td>"
            f"<td>~{travel_minutes(path.total_length_m, vehicle)} phút</td>"
            f"<td{depth_cls}>{depth:.0f} cm</td>"
            f"<td>{path.average_risk_score * 100:.0f}%</td>"
            "</tr>"
        )

    rows = row("Tuyến an toàn", SAFE, "solid", safe, "khuyến nghị" if not same else "")
    if not same:
        rows += row("Tuyến ngắn nhất", SHORT, "dashed", short)

    parts = [f'<div class="fa-card{" warn" if is_warn else ""}" role="status">']
    if is_warn:
        parts.append('<div class="t">Cảnh báo</div>')
    parts.append(f'<p class="msg">{_e(gist)}</p>')
    if warns:
        parts.append('<ul class="warns">' + "".join(f"<li>{_e(w)}</li>" for w in warns) + "</ul>")
    parts.append(
        '<table class="fa-routes"><thead><tr><th></th><th>Quãng đường</th><th>Thời gian</th>'
        f"<th>Ngập sâu nhất (ngưỡng {limit_cm:.0f} cm)</th><th>Rủi ro TB</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
    )
    parts.append("</div>")
    return "".join(parts)


def decision_card_html(decision: RoutingDecision, answer: str) -> str:
    """Thẻ cho các nhánh không có tuyến: CLARIFY, REFUSE, REPORT."""
    style = {
        RouteBranch.CLARIFY: ("", "Cần thêm thông tin"),
        RouteBranch.REFUSE: (" refuse", "Ngoài phạm vi hỗ trợ"),
        RouteBranch.REPORT: (" report", "Đã ghi nhận báo cáo ngập"),
        RouteBranch.WARN: (" warn", "Cảnh báo"),
    }.get(decision.branch, ("", ""))
    text = (
        decision.clarification_prompt
        or decision.refusal_reason
        or decision.report_ack_message
        or answer
        or ""
    )
    title = f'<div class="t">{style[1]}</div>' if style[1] else ""
    return f'<div class="fa-card{style[0]}" role="status">{title}<p class="msg">{_e(text)}</p></div>'


def intro_card_html() -> str:
    return (
        '<div class="fa-card"><p class="msg">Nhập điểm đi, điểm đến, chọn phương tiện và thời tiết rồi bấm '
        "“Tìm đường”. Hoặc bấm một kịch bản ở mục “Thử nhanh”.</p></div>"
    )


def legend_html(items: List[Tuple[str, str, str]]) -> str:
    """items: (nhãn, màu, kiểu) với kiểu 'solid' | 'dashed' | 'dotted' | 'dot'."""
    spans = []
    for label, color, kind in items:
        mark = (
            f'<i class="dot" style="background:{color}"></i>'
            if kind == "dot"
            else f'<i style="border-top-color:{color};border-top-style:{kind}"></i>'
        )
        spans.append(f"<span>{mark}{_e(label)}</span>")
    return f'<div class="fa-legend">{"".join(spans)}</div>'


def map_legend_items(vehicle: VehicleType) -> List[Tuple[str, str, str]]:
    limit = vehicle.safe_clearance_m * 100
    return [
        ("Tuyến an toàn", SAFE, "solid"),
        ("Tuyến ngắn nhất", SHORT, "dashed"),
        (f"Ngập dưới {limit:.0f} cm", AMBER, "dot"),
        (f"Ngập từ {limit:.0f} cm (vượt ngưỡng {VEHICLE_LABEL[vehicle].lower()})", DANGER, "dot"),
    ]


def profile_legend_items(vehicle: VehicleType) -> List[Tuple[str, str, str]]:
    return [
        ("Tuyến an toàn", SAFE, "solid"),
        ("Tuyến ngắn nhất", SHORT, "dashed"),
        ("Nước đọng", WATER, "solid"),
        (f"Ngưỡng ngập {VEHICLE_LABEL[vehicle].lower()}", DANGER, "dotted"),
    ]


DISCLAIMER = (
    "Kết quả là ước lượng rủi ro dựa trên mô hình địa hình, dự báo mưa và lịch triều, có sai số. "
    "Hệ thống không cam kết tuyến đường hoàn toàn không ngập. Hãy quan sát thực tế khi di chuyển."
)


# ---------------------------------------------------------------------------
# Bản đồ 2D Folium
# ---------------------------------------------------------------------------


class _MetricScale(MacroElement):
    """Thước tỷ lệ chỉ hiển thị mét."""

    _template = Template(
        """{% macro script(this, kwargs) %}
        L.control.scale({imperial: false, position: 'bottomleft'}).addTo({{ this._parent.get_name() }});
        {% endmacro %}"""
    )


def _point_along(coords: Sequence[Tuple[float, float]], fraction: float) -> Tuple[float, float]:
    """Điểm nằm ở tỷ lệ `fraction` (0..1) dọc theo polyline (xấp xỉ phẳng, đủ cho vài km)."""
    if len(coords) == 1:
        return coords[0]
    seg = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(coords, coords[1:])]
    total = sum(seg) or 1.0
    target = max(0.0, min(1.0, fraction)) * total
    acc = 0.0
    for (a, b), length in zip(zip(coords, coords[1:]), seg):
        if length > 0 and acc + length >= target:
            t = (target - acc) / length
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        acc += length
    return coords[-1]


def flood_spots(path: PathSegmentProfile, min_depth_cm: float = 5.0) -> List[dict]:
    """Điểm sâu nhất của mỗi đoạn ngập liên tục trên tuyến, kèm tọa độ để vẽ lên bản đồ."""
    pts = path.elevation_profile
    if not pts or not path.coordinates:
        return []
    groups: List[List] = []
    current: List = []
    for p in pts:
        if p.sink_depth_m * 100 >= min_depth_cm:
            current.append(p)
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    length = path.total_length_m or max(p.cumulative_distance_m for p in pts) or 1.0
    spots = []
    for g in groups:
        deepest = max(g, key=lambda p: p.sink_depth_m)
        lat, lon = _point_along(path.coordinates, deepest.cumulative_distance_m / length)
        spots.append(
            {"lat": lat, "lon": lon, "depth_cm": deepest.sink_depth_m * 100, "distance_m": deepest.cumulative_distance_m}
        )
    return spots


def build_route_map_2d(
    computation: ComputationResult,
    orig_coords: Tuple[float, float],
    dest_coords: Tuple[float, float],
    origin_name: str,
    dest_name: str,
    vehicle: VehicleType,
) -> folium.Map:
    """Bản đồ 2D: hai tuyến, điểm đi/đến, các điểm ngập (màu theo ngưỡng xe). Nền OpenStreetMap."""
    m = folium.Map(location=orig_coords, zoom_start=15, tiles="OpenStreetMap", control_scale=False, height="100%")
    m.add_child(_MetricScale())
    limit_cm = vehicle.safe_clearance_m * 100
    short, safe = computation.shortest_path, computation.flood_aware_path

    for path, color, label, dash, weight in (
        (short, SHORT, "Tuyến ngắn nhất", "8 6", 5),
        (safe, SAFE, "Tuyến an toàn", None, 6),
    ):
        if len(path.coordinates) < 2:
            continue
        folium.PolyLine(path.coordinates, color="#FFFFFF", weight=weight + 4, opacity=0.9).add_to(m)
        folium.PolyLine(
            path.coordinates,
            color=color,
            weight=weight,
            opacity=0.95,
            dash_array=dash,
            tooltip=f"{label}: {format_distance(path.total_length_m)}, ngập sâu nhất ~{max_depth_cm(path):.0f} cm",
        ).add_to(m)

    for path, label in ((short, "tuyến ngắn nhất"), (safe, "tuyến an toàn")):
        for s in flood_spots(path):
            color = DANGER if s["depth_cm"] >= limit_cm else AMBER
            folium.CircleMarker(
                (s["lat"], s["lon"]),
                radius=7,
                color=color,
                weight=2,
                fill=True,
                fill_color=color,
                fill_opacity=0.6,
                tooltip=f"Ngập ~{s['depth_cm']:.0f} cm, mét thứ {s['distance_m']:.0f} của {label}",
            ).add_to(m)

    for coords, text in ((orig_coords, f"Đi: {origin_name}"), (dest_coords, f"Đến: {dest_name}")):
        box = (
            f'<div style="display:inline-block;background:{INK};color:#fff;font:600 12px {FONT_FAMILY};'
            "padding:4px 8px;border-radius:4px;white-space:nowrap;border:2px solid #fff;"
            f'box-shadow:0 1px 3px rgba(18,50,74,.35);transform:translate(-50%,-130%)">{_e(text)}</div>'
        )
        folium.CircleMarker(coords, radius=5, color=INK, fill=True, fill_color="#FFFFFF", fill_opacity=1, weight=3).add_to(m)
        folium.Marker(coords, icon=folium.DivIcon(html=box, icon_size=(0, 0)), tooltip=text).add_to(m)

    pts = list(short.coordinates) + list(safe.coordinates) + [orig_coords, dest_coords]
    lats = [p[0] for p in pts]
    lons = [p[1] for p in pts]
    m.fit_bounds([(min(lats), min(lons)), (max(lats), max(lons))], padding=(48, 48))
    return m


def map_html(m: folium.Map) -> str:
    """HTML đầy đủ của bản đồ để nhúng bằng components.html (bản đồ cao đúng bằng khung, không bị cắt)."""
    return m.get_root().render()


def build_area_map(landmarks: Sequence[Tuple[str, Tuple[float, float]]]) -> folium.Map:
    """Bản đồ khu vực hỗ trợ khi chưa có kết quả: chỉ vài điểm mốc, không thêm lớp phụ."""
    m = folium.Map(location=(10.7365, 106.7025), zoom_start=13, tiles="OpenStreetMap", control_scale=False, height="100%")
    m.add_child(_MetricScale())
    for name, coords in landmarks:
        folium.CircleMarker(coords, radius=6, color=INK, fill=True, fill_color="#FFFFFF", fill_opacity=1, weight=3, tooltip=name).add_to(m)
    return m


# ---------------------------------------------------------------------------
# Mặt cắt dọc Plotly
# ---------------------------------------------------------------------------

PLOTLY_CONFIG = {"displayModeBar": False, "scrollZoom": False}


def build_profile_figure(computation: ComputationResult, vehicle: VehicleType, height: int = 360) -> go.Figure:
    """Mặt cắt dọc hai tuyến.

    Mặt đất = elevation_m; mặt nước tại mỗi điểm = elevation_m + sink_depth_m (độ ngập pipeline đã tính).
    Rê chuột: một đường dóng dọc, đọc cùng lúc cả hai tuyến tại cùng một mét.
    """
    fig = go.Figure()
    limit_cm = vehicle.safe_clearance_m * 100
    all_z: List[float] = []
    max_x = 0.0
    water_levels: List[float] = []

    for path, name, color, dash in (
        (computation.shortest_path, "Tuyến ngắn nhất", SHORT, "dash"),
        (computation.flood_aware_path, "Tuyến an toàn", SAFE, "solid"),
    ):
        pts = path.elevation_profile
        if not pts:
            continue
        xs = [p.cumulative_distance_m for p in pts]
        ground = [p.elevation_m for p in pts]
        water = [p.elevation_m + p.sink_depth_m for p in pts]
        depth = [round(p.sink_depth_m * 100) for p in pts]
        all_z += ground + water
        max_x = max(max_x, xs[-1])
        water_levels += [w for w, d in zip(water, depth) if d > 0]

        fig.add_trace(
            go.Scatter(
                x=xs, y=ground, mode="lines", name=name,
                line=dict(color=color, width=2.5, dash=dash, shape="spline", smoothing=0.6),
                customdata=depth,
                hovertemplate=f"{name}: mặt đất %{{y:.2f}} m, ngập %{{customdata}} cm<extra></extra>",
            )
        )
        if any(d > 0 for d in depth):
            fig.add_trace(
                go.Scatter(
                    x=xs, y=water, mode="lines", line=dict(width=0, color=WATER),
                    fill="tonexty", fillcolor=WATER_FILL, hoverinfo="skip", showlegend=False,
                )
            )

    if water_levels:
        level = max(water_levels)
        fig.add_hline(
            y=level - limit_cm / 100,
            line=dict(color=DANGER, width=1, dash="dot"),
            annotation_text=f"Mặt đất thấp hơn vạch này: ngập từ {limit_cm:.0f} cm",
            annotation_position="bottom right",
            annotation_font=dict(color=INK_MUTED, size=11),
        )
        all_z.append(level - limit_cm / 100)

    lo, hi = (min(all_z), max(all_z)) if all_z else (0.0, 1.0)
    pad = max(0.1, (hi - lo) * 0.12)
    fig.update_layout(
        height=height,
        margin=dict(l=4, r=8, t=8, b=4),
        separators=",.",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=SURFACE,
        font=dict(family=FONT_FAMILY, color=INK, size=12),
        hovermode="x unified",
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=RULE, font=dict(color=INK, size=12)),
        showlegend=False,
    )
    fig.update_xaxes(
        title_text="Quãng đường từ điểm đi (m)", range=[0, max_x * 1.01 if max_x else 1],
        showgrid=False, zeroline=False, linecolor=RULE, ticks="outside", tickcolor=RULE, tickformat=",d",
        showspikes=True, spikemode="across", spikethickness=1, spikecolor=INK_MUTED, spikedash="dot", hoverformat=",.0f",
    )
    fig.update_yaxes(
        title_text="Cao độ (m)", range=[lo - pad, hi + pad], gridcolor="#E4ECF0", zeroline=False, linecolor=RULE, tickformat=".1f",
    )
    return fig


def escape_markdown_dollars(text: str) -> str:
    """Streamlit hiểu `$...$` là công thức; câu trả lời có '$P_short$' nên cần thoát dấu $."""
    return text.replace("$", "\\$")
