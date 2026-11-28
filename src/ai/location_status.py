"""Resolve named streets and house numbers for local weather questions."""

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from shapely import wkt

from src.ai.area_status import AREA_REFERENCES, AreaReference, render_area_status
from src.ai.web_tools import in_south_saigon_bbox
from src.database.db_manager import DatabaseManager
from src.database.google_maps_service import GoogleMapsService
from src.database.open_meteo_rain import OpenMeteoRainService
from src.deterministic.spatial_utils import SpatialService, strip_vietnamese_accents
from src.weather import forecast_service
from src.weather.areas import Area


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", strip_vietnamese_accents(text).casefold()))


@dataclass(frozen=True)
class StreetReference:
    road_name: str
    reference: AreaReference
    house_number: Optional[str]
    verified_house: bool


def resolve_street_reference(
    query: str, db: DatabaseManager, *, verify_house: bool = True,
) -> Optional[StreetReference]:
    """Find a road named in text; never treat a catalog suggestion as a house coordinate."""
    words = _plain(query)
    conn = db.get_connection()
    try:
        roads = conn.execute("SELECT road_id, name FROM road_master").fetchall()
        candidates = []
        for row in roads:
            road_words = _plain(str(row["name"]))
            road_words = re.sub(r"^duong\s+", "", road_words)
            if len(road_words) >= 5 and re.search(rf"\b{re.escape(road_words)}\b", words):
                candidates.append((len(road_words), int(row["road_id"]), str(row["name"]), road_words))
        if not candidates:
            return None
        _, road_id, road_name, road_words = max(candidates)
        edge = conn.execute(
            "SELECT geom FROM routing_edges WHERE parent_road_id = ? AND geom IS NOT NULL "
            "ORDER BY seg_idx LIMIT 1", (road_id,),
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        conn.close()
    if not edge:
        return None
    try:
        point = wkt.loads(edge["geom"]).interpolate(0.5, normalized=True)
    except (ValueError, TypeError):
        return None
    house_match = re.search(rf"\b(\d+[a-z]?)\s+(?:duong\s+)?{re.escape(road_words)}\b", words)
    house_number = house_match.group(1) if house_match else None
    verified = None
    if verify_house and house_number and GoogleMapsService.get_api_key():
        verified = GoogleMapsService.geocode_verified_house_number(f"{house_number} {road_name}")
    if verified:
        latitude, longitude = verified
        point_label = f"số {house_number}"
    else:
        latitude, longitude = point.y, point.x
        point_label = "điểm tham chiếu trên đường"
    return StreetReference(
        road_name=road_name,
        reference=AreaReference(road_name, point_label, latitude, longitude),
        house_number=house_number,
        verified_house=bool(verified),
    )


def render_street_status(
    query: str, db: DatabaseManager, *, rain_service: object,
    offline: bool, model_choice: str, groq_api_key: Optional[str],
) -> Optional[tuple[str, str]]:
    """Weather is a point estimate; flood reports remain community observations."""
    street = resolve_street_reference(query, db, verify_house=not offline)
    if street is None:
        return None
    words = _plain(query)
    if re.search(r"\bngap\b", words) and not re.search(r"\b(?:mua|thoi tiet|nhiet do)\b", words):
        recent = db.get_recent_user_feedback(limit=100)
        road_words = _plain(street.road_name).removeprefix("duong ")
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        reports = []
        for row in recent:
            if road_words not in _plain(row.get("location_name") or row.get("edge_sub_id") or ""):
                continue
            try:
                reported_at = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
                if reported_at.tzinfo is None:
                    reported_at = reported_at.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if reported_at >= cutoff:
                reports.append(row)
        if reports:
            latest = reports[0]
            status = {"deep": "ngập sâu", "shallow": "ngập nhẹ", "dry": "khô ráo"}.get(
                latest["reported_status"], latest["reported_status"]
            )
            location = "tại điểm đã chọn" if latest.get("routing_eligible") else "chưa rõ đoạn đường"
            return (
                f"{street.road_name}: có {len(reports)} báo cáo cộng đồng gần đây; "
                f"báo cáo mới nhất ghi {status} ({location}) lúc {latest['timestamp']}.\n"
                "Đây là báo cáo cộng đồng, chưa phải quan trắc ngập đã xác minh.",
                "AREA_STATUS • Báo cáo cộng đồng",
            )
        return (
            f"{street.road_name}: chưa có báo cáo cộng đồng gần đây trong dữ liệu hiện có. "
            "Không thể kết luận đường khô ráo hay ngập chỉ từ lượng mưa.",
            "AREA_STATUS • Chưa có báo cáo",
        )
    reply, badge = render_area_status(
        street.reference, offline=offline, rain_service=rain_service,
        user_query=query, model_choice=model_choice, groq_api_key=groq_api_key,
        compact=True,
    )
    if street.house_number and not street.verified_house:
        reply += "\nVị trí số nhà chưa được xác minh; dữ liệu trên là ước tính tại điểm tham chiếu của đường."
    return reply, badge


def _render_daily_forecast(reference: AreaReference, days_ahead: int, *, offline: bool) -> tuple[str, str]:
    """Read the requested local date from the forecast for this exact reference point."""
    day = forecast_service.now_vn().date() + timedelta(days=days_ahead)
    day_label = day.strftime("%d/%m/%Y")
    unavailable = f"Chưa có dự báo mưa cho {reference.area} ngày {day_label}."
    if offline or not forecast_service.live_enabled():
        return unavailable + " Đang dùng chế độ dự phòng.", "AREA_STATUS • Offline"

    area = Area(
        key=f"chat:{reference.latitude:.4f},{reference.longitude:.4f}",
        group=reference.area, name=reference.point, note="Điểm tham chiếu trong chat",
        latitude=reference.latitude, longitude=reference.longitude,
    )
    try:
        forecast = forecast_service.get_forecast(area, provider="open_meteo")
    except forecast_service.WeatherUnavailable:
        return unavailable, "AREA_STATUS • Nguồn mưa lỗi"

    daily = next((record for record in forecast.daily if record.day == day), None)
    if daily is None or daily.precipitation_sum_mm is None:
        return unavailable, "AREA_STATUS • Thiếu dữ liệu dự báo"
    return (
        f"{reference.area}: dự báo tổng lượng mưa ngày {day_label} là "
        f"{daily.precipitation_sum_mm:.1f} mm tại {reference.point}.\n"
        "Lưu ý: Đây là ước tính tại một điểm, chưa xác nhận ngập mặt đường.\n"
        "Nguồn: Open-Meteo.",
        "AREA_STATUS • Dự báo Open-Meteo",
    )


def render_place_weather(
    place: str, *, offline: bool, rain_service: Optional[OpenMeteoRainService],
    user_query: str, db_path: Optional[str] = None,
) -> tuple[str, str]:
    """Read weather at a saved endpoint using the existing reference data."""
    reference = AREA_REFERENCES.get(_plain(place))
    if reference is None:
        geocode = SpatialService.geocode_offline_with_metadata(place, db_path)
        if geocode is None or not in_south_saigon_bbox(geocode.coords):
            return (
                f"Mình chưa xác định được điểm lấy dữ liệu thời tiết cho {place}.",
                "AREA_STATUS • Chưa rõ vị trí",
            )
        reference = AreaReference(place, "điểm tham chiếu gần đó", *geocode.coords)
    query = _plain(user_query)
    if re.search(r"\b(?:ngay mai|sang mai|chieu mai|toi mai|dem mai)\b|^mai\b", query):
        return _render_daily_forecast(reference, 1, offline=offline)
    if re.search(r"\b(?:ngay mot|ngay kia)\b", query):
        return _render_daily_forecast(reference, 2, offline=offline)
    if re.search(r"\b(?:du bao|theo gio|(?:24|48)\s*(?:h|gio)|7 ngay|tuan toi)\b", query):
        return (
            f"Mình chưa có dự báo mưa cho khoảng thời gian bạn hỏi tại {reference.area}.",
            "AREA_STATUS • Thiếu dữ liệu dự báo",
        )
    return render_area_status(
        reference, offline=offline, rain_service=rain_service, user_query=user_query, compact=True,
    )
