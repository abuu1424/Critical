"""Bản đồ 2D Folium: ranh giới khu vực, hai tuyến đường, điểm ngập."""

from __future__ import annotations

from typing import Optional

import folium
from branca.element import MacroElement, Template

from . import theme
from .demo_data import STUDY_AREA_POLYGON, haversine_m
from .view_models import RouteResult, RouteView

DEFAULT_CENTER = (10.7290, 106.7180)  # Phú Mỹ Hưng, Quận 7
TILES = "OpenStreetMap"  # dùng dữ liệu OSM, không cần API key


class MetricScale(MacroElement):
    """Thước tỷ lệ chỉ hiển thị mét (bỏ dòng feet cho gọn)."""

    _template = Template(
        """{% macro script(this, kwargs) %}
        L.control.scale({imperial: false, position: 'bottomleft'}).addTo({{ this._parent.get_name() }});
        {% endmacro %}"""
    )


def base_map(center: tuple[float, float] = DEFAULT_CENTER, zoom: int = 14, show_area: bool = True) -> folium.Map:
    m = folium.Map(location=center, zoom_start=zoom, tiles=TILES, control_scale=False)
    m.add_child(MetricScale())
    if show_area:
        add_study_area(m)
    return m


def add_study_area(m: folium.Map, polygon: Optional[list[tuple[float, float]]] = None) -> None:
    folium.Polygon(
        locations=polygon or STUDY_AREA_POLYGON,
        color=theme.INK,
        weight=1.5,
        dash_array="6 6",
        fill=True,
        fill_color=theme.WATER,
        fill_opacity=0.04,
        tooltip="Khu vực thử nghiệm: Quận 7 & Nhà Bè (ranh giới minh họa)",
        name="Khu vực thử nghiệm",
    ).add_to(m)


def _route_tooltip(route: RouteView, label: str) -> str:
    return (
        f"<b>{label}</b><br>"
        f"{route.length_m / 1000:.2f} km · ~{route.eta_min:.0f} phút<br>"
        f"Ngập sâu nhất: {route.max_depth_cm:.0f} cm"
    )


def add_route(m: folium.Map, route: RouteView, color: str, label: str, weight: int, dash: Optional[str] = None) -> None:
    group = folium.FeatureGroup(name=label, show=True)
    # Viền trắng bên dưới để tuyến nổi trên nền bản đồ
    folium.PolyLine(route.coords, color="#FFFFFF", weight=weight + 4, opacity=0.9).add_to(group)
    folium.PolyLine(
        route.coords,
        color=color,
        weight=weight,
        opacity=0.95,
        dash_array=dash,
        tooltip=folium.Tooltip(_route_tooltip(route, label), sticky=True),
    ).add_to(group)
    group.add_to(m)


def flood_hotspots(route: RouteView, min_depth_cm: float = 1.0) -> list[dict]:
    """Tìm các rốn ngập trên tuyến: điểm có độ sâu lớn nhất trong mỗi đoạn liên tục có nước.

    Trả về danh sách {lat, lon, depth_cm, road_name, distance_m}.
    Vị trí trên bản đồ được nội suy theo tỷ lệ quãng đường.
    """
    if not route.profile:
        return []
    spots: list[dict] = []
    current = None
    for p in route.profile:
        if p.depth_cm >= min_depth_cm:
            if current is None or p.depth_cm > current.depth_cm:
                current = p
        elif current is not None:
            spots.append(current)
            current = None
    if current is not None:
        spots.append(current)
    return [
        {
            **dict(zip(("lat", "lon"), _point_at_fraction(route.coords, p.distance_m / route.length_m))),
            "depth_cm": round(p.depth_cm, 1),
            "road_name": p.road_name,
            "distance_m": p.distance_m,
        }
        for p in spots
    ]


def _point_at_fraction(coords: list[tuple[float, float]], f: float) -> tuple[float, float]:
    f = max(0.0, min(1.0, f))
    seg = [haversine_m(a, b) for a, b in zip(coords, coords[1:])]
    total = sum(seg)
    target = f * total
    acc = 0.0
    for (a, b), length in zip(zip(coords, coords[1:]), seg):
        if acc + length >= target and length > 0:
            t = (target - acc) / length
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        acc += length
    return coords[-1]


def add_hotspots(m: folium.Map, route: RouteView, limit_cm: float, label: str) -> None:
    group = folium.FeatureGroup(name=f"Điểm ngập – {label}", show=True)
    for spot in flood_hotspots(route):
        color = theme.depth_color(spot["depth_cm"], limit_cm)
        folium.CircleMarker(
            location=(spot["lat"], spot["lon"]),
            radius=7,
            color=color,
            weight=2,
            fill=True,
            fill_color=color,
            fill_opacity=0.55,
            tooltip=(
                f"<b>{spot['road_name']}</b><br>Ngập khoảng {spot['depth_cm']:.0f} cm"
                f"<br>Tại mét thứ {spot['distance_m']:.0f} của {label.lower()}"
            ),
        ).add_to(group)
    group.add_to(m)


def _endpoint_marker(m: folium.Map, lat: float, lon: float, text: str, color: str) -> None:
    html = (
        f'<div style="display:inline-block;background:{color};color:#fff;font:600 12px {theme.FONT_FAMILY};'
        f'padding:4px 8px;border-radius:4px;white-space:nowrap;border:2px solid #fff;'
        f'box-shadow:0 1px 3px rgba(18,50,74,.35);transform:translate(-50%,-130%)">{text}</div>'
    )
    folium.Marker((lat, lon), icon=folium.DivIcon(html=html, icon_size=(0, 0), class_name="far-pin"), tooltip=text).add_to(m)


def build_route_map(result: Optional[RouteResult]) -> folium.Map:
    """Bản đồ cho một kết quả. Không có tuyến -> chỉ hiển thị khu vực thử nghiệm."""
    if result is None or not result.has_routes:
        m = base_map()
        if result is not None and result.origin is not None:
            _endpoint_marker(m, result.origin.lat, result.origin.lon, result.origin.name, theme.INK)
        return m

    # Khi đã có tuyến thì ẩn ranh giới khu vực để bản đồ đỡ rối
    m = base_map(show_area=False)
    limit = result.vehicle.max_depth_cm
    add_route(m, result.p_short, theme.SHORT, "Tuyến ngắn nhất", weight=5, dash="8 6")
    add_route(m, result.p_safe, theme.SAFE, "Tuyến an toàn", weight=6)
    add_hotspots(m, result.p_short, limit, "Tuyến ngắn nhất")
    add_hotspots(m, result.p_safe, limit, "Tuyến an toàn")
    _endpoint_marker(m, result.origin.lat, result.origin.lon, f"Đi: {result.origin.name}", theme.INK)
    _endpoint_marker(m, result.destination.lat, result.destination.lon, f"Đến: {result.destination.name}", theme.INK)

    all_pts = result.p_short.coords + result.p_safe.coords
    lats = [p[0] for p in all_pts]
    lons = [p[1] for p in all_pts]
    m.fit_bounds([(min(lats), min(lons)), (max(lats), max(lons))], padding=(48, 48))
    return m
