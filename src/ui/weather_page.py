"""Trang "Dự báo thời tiết" (thay cho trang Kiểm chứng & Tham số cũ). Phần việc giao diện của Lâm.

Bố cục theo kiểu thẻ của shadcn/ui + Tremor: thanh chọn (khu vực, nguồn, mô hình) → thẻ "Bây giờ" →
dải 24 giờ tới → hai biểu đồ 48 giờ (mỗi biểu đồ một trục) → 7 ngày tới → nguồn dữ liệu.
Mọi con số lấy nguyên từ nhà cung cấp (xem src/weather/forecast_service.py).
"""

import html
from datetime import date, datetime
from typing import List, Optional

import plotly.graph_objects as go
import streamlit as st

from src.weather.areas import AREAS, AREAS_BY_KEY, DEFAULT_AREA_KEY
from src.ui.theme_mode import themed_plotly_chart
from src.weather.forecast_service import (
    OPEN_METEO_MODELS,
    PROVIDERS,
    DayPoint,
    Forecast,
    HourPoint,
    clear_cache,
    get_forecast_with_fallback,
    reset_offline_mode,
    icon_data_uri,
    now_vn,
    rain_level_from_rate,
)

WEEKDAYS_VN = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
RAIN_LEVEL_VN = {"none": "Khô ráo", "light": "Mưa nhỏ", "medium": "Mưa vừa", "heavy": "Mưa lớn"}
REFRESH_SECONDS = 600

# Màu biểu đồ (bộ màu đã kiểm tra bằng validate_palette của skill dataviz trên nền trắng).
_TEMP_COLOR = "#A84F18"
_RAIN_COLOR = "#1F5F99"
_GRID = "#E3E0D8"
_INK_MUTED = "#4A5361"


# ---------------------------------------------------------------- định dạng (hàm thuần, có test)
def fmt_num(value: Optional[float], digits: int = 0, unit: str = "") -> str:
    """Số kiểu Việt Nam (dấu phẩy thập phân); thiếu số liệu → "—"."""
    if value is None:
        return "—"
    text = f"{value:.{digits}f}".replace(".", ",")
    return f"{text}{unit}"


def wind_direction_vn(deg: Optional[float]) -> str:
    """Hướng gió thổi tới (theo quy ước khí tượng: hướng gió từ đâu thổi đến)."""
    if deg is None:
        return ""
    names = ["Bắc", "Đông Bắc", "Đông", "Đông Nam", "Nam", "Tây Nam", "Tây", "Tây Bắc"]
    return names[int(((deg % 360) + 22.5) // 45) % 8]


def day_name_vn(day: date, today: date) -> str:
    delta = (day - today).days
    if delta == 0:
        return "Hôm nay"
    if delta == 1:
        return "Ngày mai"
    return WEEKDAYS_VN[day.weekday()]


def uv_label(uv: Optional[float]) -> str:
    """Thang chỉ số UV của WHO."""
    if uv is None:
        return ""
    if uv < 3:
        return "Thấp"
    if uv < 6:
        return "Trung bình"
    if uv < 8:
        return "Cao"
    if uv < 11:
        return "Rất cao"
    return "Cực cao"


def upcoming_hours(forecast: Forecast, start: datetime, count: int) -> List[HourPoint]:
    """Các giờ từ giờ hiện tại (làm tròn xuống) trở đi."""
    floor = start.replace(minute=0, second=0, microsecond=0)
    return [h for h in forecast.hourly if h.time >= floor][:count]


def flood_hint(rate_mm_h: Optional[float]) -> tuple:
    """(mã mức mưa, câu giải thích) — dùng đúng ngưỡng của bộ tìm đường (rain_mapping.py)."""
    level = rain_level_from_rate(rate_mm_h)
    if level is None:
        return None, "Nguồn này chưa có cường độ mưa hiện tại."
    rate_txt = fmt_num(rate_mm_h, 1, " mm/giờ")
    if level == "none":
        return level, f"Hiện không mưa ({rate_txt}). Đường thấp vẫn có thể ngập lúc triều cường."
    return level, (
        f"Cường độ mưa {rate_txt} tương ứng mức <b>{RAIN_LEVEL_VN[level]}</b> trong mô hình tìm đường "
        "(ngưỡng 2,5 và 7,5 mm/giờ)."
    )


def _img(name: str, size: int, alt: str = "", cls: str = "") -> str:
    uri = icon_data_uri(name)
    if not uri:
        return ""
    return (
        f'<img class="{cls}" src="{uri}" width="{size}" height="{size}" alt="{html.escape(alt)}" '
        f'loading="lazy" decoding="async">'
    )


# ---------------------------------------------------------------- biểu đồ
def _base_layout(fig: go.Figure, height: int, y_title: str) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=8, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Arial, sans-serif", size=12, color=_INK_MUTED),
        showlegend=False,
        hovermode="x unified",
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=_GRID, font=dict(color="#1B2430", size=12)),
        xaxis=dict(showgrid=False, linecolor=_GRID, tickformat="%H:%M<br>%d/%m", ticks="", nticks=8),
        yaxis=dict(gridcolor=_GRID, zeroline=False, title=dict(text=y_title, font=dict(size=11)), ticks=""),
    )
    return fig


def build_temperature_chart(hours: List[HourPoint]) -> go.Figure:
    """Nhiệt độ theo giờ — đường 2px, một trục."""
    xs = [h.time for h in hours]
    ys = [h.temperature_c for h in hours]
    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="lines", line=dict(color=_TEMP_COLOR, width=2, shape="spline", smoothing=0.6),
        fill="tozeroy", fillcolor="rgba(168,79,24,0.08)",
        hovertemplate="<b>%{y:.1f} °C</b><extra></extra>", name="Nhiệt độ",
    ))
    valid = [y for y in ys if y is not None]
    if valid:
        fig.update_yaxes(range=[min(valid) - 1.5, max(valid) + 1.5])
    return _base_layout(fig, 220, "°C")


def build_precipitation_chart(hours: List[HourPoint]) -> go.Figure:
    """Lượng mưa theo giờ (mm) — cột mảnh bo góc, xác suất mưa nằm trong chú thích khi rê chuột."""
    xs = [h.time for h in hours]
    ys = [h.precipitation_mm or 0.0 for h in hours]
    probs = ["—" if h.precipitation_probability is None else f"{h.precipitation_probability:.0f}%" for h in hours]
    fig = go.Figure(go.Bar(
        x=xs, y=ys, marker=dict(color=_RAIN_COLOR, cornerradius=3), customdata=probs,
        hovertemplate="<b>%{y:.1f} mm</b> · khả năng mưa %{customdata}<extra></extra>", name="Lượng mưa",
    ))
    fig.update_layout(bargap=0.35)
    fig.update_yaxes(rangemode="tozero", range=[0, max(2.0, max(ys or [0]) * 1.15)])
    return _base_layout(fig, 220, "mm")


# ---------------------------------------------------------------- các khối HTML
def weather_scene(icon: str, is_day: bool) -> str:
    """Cảnh nền của thẻ "Bây giờ" theo biểu tượng thời tiết: clear / partly / cloudy / rain / storm (+ night)."""
    name = (icon or "").lower()
    if "thunder" in name:
        kind = "storm"
    elif any(k in name for k in ("rain", "drizzle", "sleet", "snow")):
        kind = "rain"
    elif any(k in name for k in ("overcast", "fog")):
        kind = "cloudy"
    elif "partly" in name:
        kind = "partly"
    elif "clear" in name:
        kind = "clear"
    else:
        kind = "cloudy"
    night = (not is_day) or "night" in name
    return f"{kind}-night" if night and kind in ("clear", "partly") else kind


def scene_layer_html(scene: str) -> str:
    """Lớp hiệu ứng động phía sau nội dung thẻ: mặt trời, mây trôi, mưa rơi, chớp, sao đêm (chỉ CSS)."""
    parts: List[str] = []
    if scene == "clear":
        parts.append('<div class="wx-fx-sun"><div class="wx-fx-rays"></div></div>')
    if scene in ("clear-night", "partly-night"):
        parts.append('<div class="wx-fx-moon"></div>')
        stars = [(8, 18, 0.0), (22, 40, 1.2), (35, 12, 0.6), (48, 30, 2.0), (61, 16, 0.9), (72, 44, 1.6),
                 (84, 22, 0.3), (93, 38, 1.9), (15, 62, 1.1), (55, 58, 0.4), (78, 66, 1.4)]
        parts += [f'<span class="wx-fx-star" style="left:{x}%;top:{y}%;animation-delay:{d}s"></span>'
                  for x, y, d in stars]
    if scene == "partly":
        parts.append('<div class="wx-fx-sun wx-fx-sun-sm"><div class="wx-fx-rays"></div></div>')
    if scene in ("partly", "partly-night", "cloudy", "rain", "storm"):
        clouds = {"partly": 2, "partly-night": 2, "cloudy": 4, "rain": 4, "storm": 4}[scene]
        layout = [(6, 1.0, 46, -4), (26, 0.7, 62, -30), (48, 1.25, 54, -18), (16, 0.85, 70, -44)]
        for top, scale, dur, delay in layout[:clouds]:
            parts.append(
                f'<div class="wx-fx-cloud" style="top:{top}%;--s:{scale};'
                f'animation-duration:{dur}s;animation-delay:{delay}s"></div>'
            )
    if scene in ("rain", "storm"):
        n = 70 if scene == "storm" else 54
        for i in range(n):
            left = (i * 37) % 100 + (i % 3) * 0.7
            delay = round((i * 0.173) % 1.4, 2)
            dur = round(0.75 + (i * 0.061) % 0.5, 2)
            parts.append(
                f'<span class="wx-fx-drop" style="left:{left:.1f}%;'
                f'animation-delay:-{delay}s;animation-duration:{dur}s"></span>'
            )
    if scene == "storm":
        parts.append('<div class="wx-fx-flash"></div>')
    return f'<div class="wx-fx" aria-hidden="true">{"".join(parts)}</div>'


def current_card_html(f: Forecast, today: Optional[DayPoint]) -> str:
    c = f.current
    feels = f"Cảm giác như {fmt_num(c.apparent_c, 0, '°')}" if c.apparent_c is not None else ""
    hi_lo = ""
    if today is not None:
        hi_lo = f"Cao {fmt_num(today.temp_max_c, 0, '°')} · Thấp {fmt_num(today.temp_min_c, 0, '°')}"
    sun = ""
    if today is not None and today.sunrise and today.sunset:
        sun = (
            f'<span class="wx-sun">{_img("sunrise", 22, "Mặt trời mọc")} {today.sunrise:%H:%M}</span>'
            f'<span class="wx-sun">{_img("sunset", 22, "Mặt trời lặn")} {today.sunset:%H:%M}</span>'
        )
    wind_dir = wind_direction_vn(c.wind_dir_deg)
    tiles = [
        ("umbrella", "Mưa hiện tại", fmt_num(c.rain_rate_mm_h, 1, " mm/giờ"), "Cường độ trong giờ"),
        ("humidity", "Độ ẩm", fmt_num(c.humidity_pct, 0, "%"), ""),
        ("wind", "Gió", fmt_num(c.wind_kmh, 0, " km/h"), f"Từ hướng {wind_dir}" if wind_dir else ""),
        ("wind", "Gió giật", fmt_num(c.gust_kmh, 0, " km/h"), ""),
        ("overcast-day", "Mây che phủ", fmt_num(c.cloud_cover_pct, 0, "%"), ""),
        ("uv-index", "UV cao nhất hôm nay",
         fmt_num(today.uv_index_max if today else None, 0), uv_label(today.uv_index_max if today else None)),
    ]
    tiles_html = "".join(
        f'<div class="wx-tile">{_img(icon, 28, "", "wx-tile-icon")}'
        f'<div><div class="wx-tile-label">{html.escape(label)}</div>'
        f'<div class="wx-tile-value">{html.escape(value)}</div>'
        f'<div class="wx-tile-sub">{html.escape(sub)}</div></div></div>'
        for icon, label, value, sub in tiles
        if value != "—" or label in ("Mưa hiện tại", "Độ ẩm")
    )
    scene = weather_scene(c.icon, c.is_day)
    area = f.area
    whole = area.name == "Toàn khu"
    place = area.group.replace(" (cũ)", "") if whole else area.name
    place_sub = "Khu vực cũ, điểm giữa khu dân cư chính" if whole else f"{area.group} · gồm {area.note}"
    return (
        f'<section class="wx-now wx-scene-{scene}" aria-label="Thời tiết hiện tại">'
        f'{scene_layer_html(scene)}'
        '<div class="wx-now-main">'
        f'<div class="wx-place"><span class="wx-place-name">{html.escape(place)}</span>'
        f'<span class="wx-place-group">{html.escape(place_sub)}</span></div>'
        '<div class="wx-now-row">'
        f'{_img(c.icon, 112, c.label, "wx-hero-icon")}'
        f'<div><div class="wx-temp">{fmt_num(c.temperature_c, 0, "°")}</div>'
        f'<div class="wx-cond">{html.escape(c.label)}</div>'
        f'<div class="wx-feels">{html.escape(" · ".join(x for x in (feels, hi_lo) if x))}</div></div>'
        '</div>'
        f'<div class="wx-meta"><span>Số liệu lúc <b>{c.time:%H:%M}</b> ngày {c.time:%d/%m} (giờ Việt Nam)</span>{sun}</div>'
        '</div>'
        f'<div class="wx-tiles">{tiles_html}</div>'
        '</section>'
    )


def hourly_strip_html(hours: List[HourPoint]) -> str:
    items = []
    for i, h in enumerate(hours):
        prob = "" if h.precipitation_probability is None else f"{h.precipitation_probability:.0f}%"
        mm = "" if not h.precipitation_mm else fmt_num(h.precipitation_mm, 1, " mm")
        items.append(
            f'<li class="wx-hour{" now" if i == 0 else ""}">'
            f'<span class="wx-hour-time">{"Bây giờ" if i == 0 else f"{h.time:%H} giờ"}</span>'
            f'{_img(h.icon, 40, h.label)}'
            f'<span class="wx-hour-temp">{fmt_num(h.temperature_c, 0, "°")}</span>'
            f'<span class="wx-hour-rain">{html.escape(prob or mm or "·")}</span>'
            "</li>"
        )
    return (
        '<div class="wx-strip-wrap" role="region" aria-label="Dự báo 24 giờ tới" tabindex="0">'
        f'<ul class="wx-strip">{"".join(items)}</ul></div>'
    )


def daily_list_html(days: List[DayPoint], today: date) -> str:
    temps = [t for d in days for t in (d.temp_min_c, d.temp_max_c) if t is not None]
    lo, hi = (min(temps), max(temps)) if temps else (0.0, 1.0)
    span = max(hi - lo, 1.0)
    rows = []
    for d in days:
        left = 0.0 if d.temp_min_c is None else (d.temp_min_c - lo) / span * 100
        width = 0.0 if d.temp_max_c is None or d.temp_min_c is None else (d.temp_max_c - d.temp_min_c) / span * 100
        prob = "" if d.precipitation_probability_max is None else f"{d.precipitation_probability_max:.0f}%"
        mm = fmt_num(d.precipitation_sum_mm, 1, " mm") if d.precipitation_sum_mm is not None else ""
        rain_txt = " · ".join(x for x in (prob, mm) if x) or "—"
        rows.append(
            '<li class="wx-day">'
            f'<span class="wx-day-name">{day_name_vn(d.day, today)}<small>{d.day:%d/%m}</small></span>'
            f'<span class="wx-day-cond">{_img(d.icon, 36, d.label)}<span>{html.escape(d.label)}</span></span>'
            f'<span class="wx-day-rain">{_img("raindrops", 20, "")}{html.escape(rain_txt)}</span>'
            f'<span class="wx-day-temps"><span class="lo">{fmt_num(d.temp_min_c, 0, "°")}</span>'
            f'<span class="wx-range" aria-hidden="true"><span style="left:{left:.1f}%;width:{max(width, 4):.1f}%"></span></span>'
            f'<span class="hi">{fmt_num(d.temp_max_c, 0, "°")}</span></span>'
            "</li>"
        )
    return f'<ul class="wx-days">{"".join(rows)}</ul>'


def provenance_html(f: Forecast) -> str:
    updated = (
        f" · nhà cung cấp cập nhật lúc {f.provider_updated_at:%H:%M %d/%m}" if f.provider_updated_at else ""
    )
    elev = f" · độ cao ô lưới {fmt_num(f.elevation_m, 0, ' m')}" if f.elevation_m is not None else ""
    return (
        '<div class="wx-source">'
        f'<b>Nguồn:</b> <a href="{html.escape(f.source_url)}" target="_blank" rel="noopener">{html.escape(f.provider_label)}</a>'
        f' · mô hình {html.escape(f.model_label)} · tải lúc {f.fetched_at:%H:%M:%S}{updated}<br>'
        f'Điểm lấy số liệu {f.latitude:.3f}, {f.longitude:.3f}{elev}. {html.escape(f.update_note)}<br>'
        f'{html.escape(f.attribution)}. Biểu tượng: Meteocons (Bas Milius, MIT).'
        "</div>"
    )


# ---------------------------------------------------------------- trang
def _section_title(text: str, sub: str = "") -> None:
    sub_html = f'<span class="wx-section-sub">{html.escape(sub)}</span>' if sub else ""
    st.markdown(f'<div class="wx-section-title"><h3>{html.escape(text)}</h3>{sub_html}</div>',
                unsafe_allow_html=True)


def _render_controls() -> tuple:
    with st.container(key="wx_toolbar"):
        c1, c2, c3, c4 = st.columns([1.6, 1.25, 1.6, 0.6], vertical_alignment="bottom")
        with c1:
            area_key = st.selectbox(
                "Khu vực",
                options=[a.key for a in AREAS],
                index=[a.key for a in AREAS].index(st.session_state.get("wx_area", DEFAULT_AREA_KEY)),
                format_func=lambda k: AREAS_BY_KEY[k].label,
                key="ui_wx_area",
                help="Tên phường/xã theo sắp xếp hành chính 2025, nhóm theo quận/huyện cũ.",
            )
        with c2:
            provider = st.selectbox(
                "Nguồn dữ liệu",
                options=list(PROVIDERS.keys()),
                index=list(PROVIDERS.keys()).index(st.session_state.get("wx_provider", "open_meteo")),
                format_func=lambda k: PROVIDERS[k],
                key="ui_wx_provider",
            )
        with c3:
            model_keys = list(OPEN_METEO_MODELS.keys())
            model = st.selectbox(
                "Mô hình dự báo",
                options=model_keys,
                index=model_keys.index(st.session_state.get("wx_model", "best_match")),
                format_func=lambda k: OPEN_METEO_MODELS[k],
                key="ui_wx_model",
                disabled=provider != "open_meteo",
                help="Chọn một mô hình để số liệu khớp đúng mô hình đó. MET Norway dùng mô hình riêng của họ.",
            )
        with c4:
            if st.button("↻ Làm mới", key="btn_wx_refresh", width="stretch",
                         help="Tải lại ngay (bỏ qua bộ đệm; MET Norway vẫn giữ 3 giờ theo điều khoản)."):
                if provider == "open_meteo":
                    clear_cache()
    st.session_state["wx_area"], st.session_state["wx_provider"], st.session_state["wx_model"] = area_key, provider, model
    return AREAS_BY_KEY[area_key], provider, model


def _status_notice(result) -> None:
    """Thông báo khi không dùng nguồn người dùng chọn (tự chuyển nguồn / số liệu cũ / ngoại tuyến)."""
    kind = {"fallback": "info", "stale": "warn", "offline": "warn"}.get(result.status)
    if kind is None:
        return
    title = {"fallback": "Đã tự chuyển nguồn dự báo", "stale": "Đang hiển thị số liệu cũ",
             "offline": "Chế độ ngoại tuyến"}[result.status]
    st.markdown(
        f'<div class="wx-notice wx-notice-{kind}" role="status"><b>{title}</b><br>{html.escape(result.message)}</div>',
        unsafe_allow_html=True,
    )
    if result.status in ("stale", "offline") and st.button("Thử lại các nguồn", key="btn_wx_retry"):
        reset_offline_mode()
        st.rerun()


def _render_body(area, provider: str, model: str) -> None:
    # Lần tải đầu (chưa có bộ đệm) có thể mất vài giây: hiện chữ "đang tải" thay vì để trang trống.
    with st.spinner("Đang tải dự báo thời tiết..."):
        result = get_forecast_with_fallback(area, provider, model)
    f = result.forecast
    if f is None:
        _status_notice(result)
        st.markdown(
            '<div class="wx-empty" role="status">'
            f'{_img("not-available", 72, "")}'
            "<div><b>Chưa có dữ liệu dự báo</b><br>"
            "Bộ tìm đường vẫn chạy bình thường với mức mưa bạn chọn ở trang Bản đồ.</div></div>",
            unsafe_allow_html=True,
        )
        # Nút thử lại luôn có ở đây (trước chỉ hiện khi số liệu cũ / ngoại tuyến), kể cả khi nguồn lỗi hẳn.
        if result.status not in ("stale", "offline") and st.button(
            "Thử lại", icon=":material/refresh:", key="btn_wx_retry_empty"
        ):
            reset_offline_mode()
            clear_cache()
            st.rerun()
        return
    _status_notice(result)

    now = now_vn()
    today = next((d for d in f.daily if d.day == now.date()), f.daily[0] if f.daily else None)
    st.markdown(current_card_html(f, today), unsafe_allow_html=True)

    level, hint = flood_hint(f.current.rain_rate_mm_h)
    with st.container(key="wx_flood_banner"):
        b1, b2 = st.columns([3.2, 1.0], vertical_alignment="center")
        with b1:
            st.markdown(f'<div class="wx-banner-text">{_img("raindrops", 28, "")}<span>{hint}</span></div>',
                        unsafe_allow_html=True)
        with b2:
            if level is not None and st.button(
                f"Tìm đường với mức {RAIN_LEVEL_VN[level].lower()} →", key="btn_wx_use_rain", width="stretch",
                type="primary",
            ):
                st.session_state["rain_select"] = level
                st.session_state["rain_preset_pending"] = level
                st.session_state["page_pending"] = "PAGE_MAP"
                st.rerun()

    hours = upcoming_hours(f, now, 48)
    if hours:
        _section_title("24 giờ tới", "Kéo ngang để xem thêm · % là khả năng mưa")
        st.markdown(hourly_strip_html(hours[:24]), unsafe_allow_html=True)
        g1, g2 = st.columns(2, gap="medium")
        with g1:
            with st.container(border=True, key="wx_chart_temp"):
                _section_title("Nhiệt độ 48 giờ", "°C")
                themed_plotly_chart(build_temperature_chart(hours),
                                alt="Biểu đồ đường: nhiệt độ theo giờ trong 48 giờ tới.", width="stretch",
                                config={"displayModeBar": False}, key="wx_temp_chart")
        with g2:
            with st.container(border=True, key="wx_chart_rain"):
                _section_title("Lượng mưa 48 giờ", "mm mỗi giờ")
                themed_plotly_chart(build_precipitation_chart(hours),
                                alt="Biểu đồ cột: lượng mưa theo giờ trong 48 giờ tới.", width="stretch",
                                config={"displayModeBar": False}, key="wx_rain_chart")

    if f.daily:
        _section_title(f"{len(f.daily)} ngày tới", "Thấp nhất – cao nhất trong ngày")
        st.markdown(daily_list_html(f.daily, now.date()), unsafe_allow_html=True)

    st.markdown(provenance_html(f), unsafe_allow_html=True)


def render_weather_page() -> None:
    """Trang Dự báo thời tiết: tự làm mới mỗi 10 phút trong lúc đang mở."""
    st.markdown(
        '<div class="page-intro"><h2>Dự báo thời tiết</h2>'
        "<p>Số liệu trực tiếp từ nhà cung cấp, theo phường/xã ở Quận 7, Quận 8 và Nhà Bè (cũ).</p></div>",
        unsafe_allow_html=True,
    )
    area, provider, model = _render_controls()

    @st.fragment(run_every=REFRESH_SECONDS)
    def _live() -> None:
        _render_body(area, provider, model)

    _live()
