"""Lấy dự báo thời tiết từ nhà cung cấp và chuẩn hóa để hiển thị (phần việc giao diện của Lâm).

Nguồn dữ liệu (đều miễn phí, không cần khóa API):
- **Open-Meteo** (https://open-meteo.com): gom các mô hình dự báo quốc gia/quốc tế (ECMWF IFS, NOAA GFS,
  DWD ICON, JMA...). Có thể chọn đúng một mô hình để số liệu khớp 1-1 với mô hình đó. Dữ liệu theo giờ;
  "hiện tại" lấy từ dữ liệu 15 phút (ngoài châu Âu/Bắc Mỹ là nội suy từ dữ liệu theo giờ).
- **MET Norway / yr.no** (https://api.met.no): Viện Khí tượng Na Uy. Ngoài Bắc Âu cập nhật 6 giờ/lần và yêu
  cầu không gọi lại cùng một điểm quá 1 lần/3 giờ, nên được lưu đệm 3 giờ.

Giá trị hiển thị là đúng số nhà cung cấp trả về (chỉ đổi đơn vị gió m/s → km/h cho MET Norway).
Không tự tính hay "làm đẹp" số liệu dự báo.
"""

import base64
import math
import os
import threading
from functools import lru_cache
from pathlib import Path
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.weather.areas import Area

VN_TZ = timezone(timedelta(hours=7))
USER_AGENT = "FloodAware/1.0 (do an CSC10014 HCMUS; https://github.com/abuu1424/Critical)"

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
MET_NORWAY_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

PROVIDERS: Dict[str, str] = {
    "open_meteo": "Open-Meteo (cập nhật mỗi giờ)",
    "met_norway": "MET Norway · yr.no (cập nhật 6 giờ/lần)",
}

# Mô hình của Open-Meteo: "best_match" để Open-Meteo tự chọn; các mục còn lại trả đúng một mô hình.
OPEN_METEO_MODELS: Dict[str, str] = {
    "best_match": "Tự chọn mô hình phù hợp nhất",
    "ecmwf_ifs025": "ECMWF IFS (Trung tâm Dự báo Thời tiết Hạn vừa châu Âu)",
    "gfs_seamless": "NOAA GFS (Cơ quan Khí quyển và Đại dương Hoa Kỳ)",
    "icon_seamless": "DWD ICON (Cơ quan Khí tượng Đức)",
    "jma_seamless": "JMA (Cơ quan Khí tượng Nhật Bản)",
}

CACHE_SECONDS = {"open_meteo": 10 * 60, "met_norway": 3 * 60 * 60}

# ---------------------------------------------------------------- mã thời tiết → chữ + biểu tượng
# Bảng mã WMO dùng trong Open-Meteo (https://open-meteo.com/en/docs, mục "WMO Weather interpretation codes").
WMO_CODES: Dict[int, Tuple[str, str]] = {
    0: ("Trời quang", "clear"),
    1: ("Ít mây", "partly"),
    2: ("Mây rải rác", "partly"),
    3: ("Nhiều mây, u ám", "overcast"),
    45: ("Sương mù", "fog"),
    48: ("Sương mù đóng băng", "fog"),
    51: ("Mưa phùn nhẹ", "drizzle"),
    53: ("Mưa phùn", "drizzle"),
    55: ("Mưa phùn dày", "drizzle"),
    56: ("Mưa phùn băng nhẹ", "sleet"),
    57: ("Mưa phùn băng dày", "sleet"),
    61: ("Mưa nhỏ", "rain"),
    63: ("Mưa vừa", "rain"),
    65: ("Mưa to", "rain"),
    66: ("Mưa băng nhẹ", "sleet"),
    67: ("Mưa băng to", "sleet"),
    71: ("Tuyết nhẹ", "snow"),
    73: ("Tuyết", "snow"),
    75: ("Tuyết dày", "snow"),
    77: ("Hạt tuyết", "snow"),
    80: ("Mưa rào nhẹ", "showers"),
    81: ("Mưa rào", "showers"),
    82: ("Mưa rào rất to", "rain"),
    85: ("Tuyết rào nhẹ", "snow"),
    86: ("Tuyết rào dày", "snow"),
    95: ("Dông", "thunder"),
    96: ("Dông kèm mưa đá nhỏ", "thunder"),
    97: ("Dông mạnh", "thunder"),
    99: ("Dông kèm mưa đá lớn", "thunder"),
}

# Nhóm biểu tượng → tên file Meteocons (Bas Milius, MIT) trong assets/weather_icons/
_ICON_FILES: Dict[str, Tuple[str, str]] = {
    "clear": ("clear-day", "clear-night"),
    "partly": ("partly-cloudy-day", "partly-cloudy-night"),
    "overcast": ("overcast-day", "overcast-night"),
    "fog": ("fog-day", "fog-night"),
    "drizzle": ("partly-cloudy-day-drizzle", "partly-cloudy-night-drizzle"),
    "showers": ("partly-cloudy-day-rain", "partly-cloudy-night-rain"),
    "rain": ("rain", "rain"),
    "sleet": ("sleet", "sleet"),
    "snow": ("snow", "snow"),
    "thunder": ("thunderstorms-day-rain", "thunderstorms-night-rain"),
    "unknown": ("not-available", "not-available"),
}


ICON_DIR = Path(__file__).resolve().parents[2] / "assets" / "weather_icons"


@lru_cache(maxsize=64)
def icon_data_uri(name: str) -> str:
    """Biểu tượng dạng data URI để nhúng bằng <img> (mỗi ảnh tách biệt, không đụng id gradient)."""
    path = ICON_DIR / f"{name}.svg"
    if not path.is_file():
        path = ICON_DIR / "not-available.svg"
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def icon_name(group: str, is_day: bool = True) -> str:
    day, night = _ICON_FILES.get(group, _ICON_FILES["unknown"])
    return day if is_day else night


def describe_wmo(code: Optional[int]) -> Tuple[str, str]:
    """(chữ tiếng Việt, nhóm biểu tượng) cho mã WMO; mã lạ → ("Không rõ", "unknown")."""
    if code is None:
        return "Không rõ", "unknown"
    return WMO_CODES.get(int(code), ("Không rõ", "unknown"))


def describe_met_symbol(symbol: Optional[str]) -> Tuple[str, str, Optional[bool]]:
    """(chữ, nhóm biểu tượng, ngày/đêm) cho symbol_code của MET Norway, ví dụ "heavyrainshowers_day"."""
    if not symbol:
        return "Không rõ", "unknown", None
    base, _, variant = symbol.partition("_")
    is_day = None if not variant else variant == "day"
    heavy, light = base.startswith("heavy"), base.startswith("light")
    if "thunder" in base:
        return ("Dông mạnh" if heavy else "Dông kèm mưa"), "thunder", is_day
    if "sleet" in base:
        return "Mưa tuyết", "sleet", is_day
    if "snow" in base:
        return "Tuyết", "snow", is_day
    if "rainshowers" in base:
        return ("Mưa rào to" if heavy else "Mưa rào nhẹ" if light else "Mưa rào"), "showers", is_day
    if "rain" in base:
        return ("Mưa to" if heavy else "Mưa nhỏ" if light else "Mưa vừa"), "rain", is_day
    simple = {
        "clearsky": ("Trời quang", "clear"),
        "fair": ("Ít mây", "partly"),
        "partlycloudy": ("Mây rải rác", "partly"),
        "cloudy": ("Nhiều mây, u ám", "overcast"),
        "fog": ("Sương mù", "fog"),
    }
    label, group = simple.get(base, ("Không rõ", "unknown"))
    return label, group, is_day


# ---------------------------------------------------------------- mô hình dữ liệu đã chuẩn hóa
@dataclass
class CurrentWeather:
    time: datetime
    temperature_c: Optional[float]
    apparent_c: Optional[float]
    humidity_pct: Optional[float]
    rain_rate_mm_h: Optional[float]
    cloud_cover_pct: Optional[float]
    wind_kmh: Optional[float]
    wind_dir_deg: Optional[float]
    gust_kmh: Optional[float]
    is_day: bool
    label: str
    icon: str


@dataclass
class HourPoint:
    time: datetime
    temperature_c: Optional[float]
    precipitation_mm: Optional[float]
    precipitation_probability: Optional[float]
    label: str
    icon: str


@dataclass
class DayPoint:
    day: date
    label: str
    icon: str
    temp_max_c: Optional[float]
    temp_min_c: Optional[float]
    precipitation_sum_mm: Optional[float]
    precipitation_probability_max: Optional[float]
    sunrise: Optional[datetime] = None
    sunset: Optional[datetime] = None
    uv_index_max: Optional[float] = None


@dataclass
class Forecast:
    provider: str
    provider_label: str
    model: str
    model_label: str
    area: Area
    latitude: float
    longitude: float
    elevation_m: Optional[float]
    fetched_at: datetime
    provider_updated_at: Optional[datetime]
    current: CurrentWeather
    hourly: List[HourPoint] = field(default_factory=list)
    daily: List[DayPoint] = field(default_factory=list)
    source_url: str = ""
    attribution: str = ""
    update_note: str = ""


class WeatherUnavailable(Exception):
    """Không lấy được hoặc không đọc được dữ liệu từ nhà cung cấp."""


HttpGet = Callable[[str, Dict[str, Any], Dict[str, str]], Any]


def _default_http_get(url: str, params: Dict[str, Any], headers: Dict[str, str]) -> Any:
    import requests

    response = requests.get(url, params=params, headers=headers, timeout=6.0)
    response.raise_for_status()
    return response.json()


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _at(values: Any, i: int) -> Any:
    return values[i] if isinstance(values, list) and i < len(values) else None


def _local(text: str) -> datetime:
    """Giờ dạng "2026-11-18T15:00" (Open-Meteo, đã theo timezone yêu cầu) → datetime không kèm múi giờ."""
    return datetime.fromisoformat(str(text)[:16])


def _utc_to_vn(text: str) -> datetime:
    """"2026-11-18T08:00:00Z" (MET Norway, giờ UTC) → giờ Việt Nam không kèm múi giờ."""
    dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(VN_TZ).replace(tzinfo=None)


def now_vn() -> datetime:
    return datetime.now(VN_TZ).replace(tzinfo=None)


# ---------------------------------------------------------------- Open-Meteo
def open_meteo_params(area: Area, model: str) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "latitude": round(area.latitude, 4),
        "longitude": round(area.longitude, 4),
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,rain,"
        "weather_code,cloud_cover,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
        "precipitation_probability_max,sunrise,sunset,uv_index_max",
        "timezone": "Asia/Ho_Chi_Minh",
        "forecast_days": 7,
    }
    if model and model != "best_match":
        params["models"] = model
    return params


def parse_open_meteo(data: Dict[str, Any], area: Area, model: str, fetched_at: datetime) -> Forecast:
    if not isinstance(data, dict) or data.get("error"):
        raise WeatherUnavailable(str((data or {}).get("reason", "Phản hồi không hợp lệ")) if isinstance(data, dict) else "Phản hồi không hợp lệ")
    cur = data.get("current") or {}
    if "time" not in cur:
        raise WeatherUnavailable("Thiếu dữ liệu hiện tại")
    interval = _num(cur.get("interval")) or 3600.0
    precip = _num(cur.get("precipitation"))
    is_day = bool(cur.get("is_day", 1))
    label, group = describe_wmo(cur.get("weather_code"))
    current = CurrentWeather(
        time=_local(cur["time"]),
        temperature_c=_num(cur.get("temperature_2m")),
        apparent_c=_num(cur.get("apparent_temperature")),
        humidity_pct=_num(cur.get("relative_humidity_2m")),
        rain_rate_mm_h=None if precip is None else round(precip * 3600.0 / interval, 2),
        cloud_cover_pct=_num(cur.get("cloud_cover")),
        wind_kmh=_num(cur.get("wind_speed_10m")),
        wind_dir_deg=_num(cur.get("wind_direction_10m")),
        gust_kmh=_num(cur.get("wind_gusts_10m")),
        is_day=is_day,
        label=label,
        icon=icon_name(group, is_day),
    )
    daily: List[DayPoint] = []
    d = data.get("daily") or {}
    for i, t in enumerate(d.get("time") or []):
        lab, grp = describe_wmo(_at(d.get("weather_code"), i))
        sunrise, sunset = _at(d.get("sunrise"), i), _at(d.get("sunset"), i)
        daily.append(DayPoint(
            day=date.fromisoformat(str(t)[:10]),
            label=lab,
            icon=icon_name(grp, True),
            temp_max_c=_num(_at(d.get("temperature_2m_max"), i)),
            temp_min_c=_num(_at(d.get("temperature_2m_min"), i)),
            precipitation_sum_mm=_num(_at(d.get("precipitation_sum"), i)),
            precipitation_probability_max=_num(_at(d.get("precipitation_probability_max"), i)),
            sunrise=_local(sunrise) if sunrise else None,
            sunset=_local(sunset) if sunset else None,
            uv_index_max=_num(_at(d.get("uv_index_max"), i)),
        ))
    sun_times = {dp.day: (dp.sunrise, dp.sunset) for dp in daily}
    hourly: List[HourPoint] = []
    h = data.get("hourly") or {}
    for i, t in enumerate(h.get("time") or []):
        lab, grp = describe_wmo(_at(h.get("weather_code"), i))
        day_flag = _at(h.get("is_day"), i)
        hour_time = _local(t)
        # Ngày/đêm theo giờ mọc/lặn của chính ngày đó: cờ is_day theo giờ của Open-Meteo có lúc lệch
        # ở giờ giáp mặt trời mọc (VD: 06 giờ hiện mặt trăng dù 05:59 đã mọc).
        rise, set_ = sun_times.get(hour_time.date(), (None, None))
        if rise is not None and set_ is not None:
            hour_is_day = rise <= hour_time < set_
        else:
            hour_is_day = bool(day_flag) if day_flag is not None else True
        hourly.append(HourPoint(
            time=hour_time,
            temperature_c=_num(_at(h.get("temperature_2m"), i)),
            precipitation_mm=_num(_at(h.get("precipitation"), i)),
            precipitation_probability=_num(_at(h.get("precipitation_probability"), i)),
            label=lab,
            icon=icon_name(grp, hour_is_day),
        ))
    return Forecast(
        provider="open_meteo",
        provider_label="Open-Meteo",
        model=model,
        model_label=OPEN_METEO_MODELS.get(model, model),
        area=area,
        latitude=_num(data.get("latitude")) or area.latitude,
        longitude=_num(data.get("longitude")) or area.longitude,
        elevation_m=_num(data.get("elevation")),
        fetched_at=fetched_at,
        provider_updated_at=None,
        current=current,
        hourly=hourly,
        daily=daily,
        source_url="https://open-meteo.com/",
        attribution="Dữ liệu thời tiết: Open-Meteo.com (CC BY 4.0)",
        update_note="Mô hình cập nhật mỗi giờ; số “hiện tại” theo bước 15 phút. Ứng dụng tải lại sau mỗi 10 phút.",
    )


# ---------------------------------------------------------------- MET Norway
def met_norway_params(area: Area) -> Dict[str, Any]:
    # MET Norway yêu cầu tối đa 4 chữ số thập phân để dùng chung bộ đệm của họ.
    return {"lat": round(area.latitude, 4), "lon": round(area.longitude, 4)}


def parse_met_norway(data: Dict[str, Any], area: Area, fetched_at: datetime) -> Forecast:
    try:
        props = data["properties"]
        series = props["timeseries"]
    except (KeyError, TypeError):
        raise WeatherUnavailable("Phản hồi MET Norway không hợp lệ") from None
    if not series:
        raise WeatherUnavailable("MET Norway không có chuỗi dự báo")
    updated = (props.get("meta") or {}).get("updated_at")
    coords = (data.get("geometry") or {}).get("coordinates") or [area.longitude, area.latitude, None]

    def details(entry: Dict[str, Any]) -> Dict[str, Any]:
        return ((entry.get("data") or {}).get("instant") or {}).get("details") or {}

    def next_block(entry: Dict[str, Any], key: str) -> Dict[str, Any]:
        return (entry.get("data") or {}).get(key) or {}

    first = series[0]
    inst = details(first)
    n1 = next_block(first, "next_1_hours")
    label, group, is_day = describe_met_symbol((n1.get("summary") or {}).get("symbol_code"))
    wind_ms = _num(inst.get("wind_speed"))
    gust_ms = _num(inst.get("wind_speed_of_gust"))
    current = CurrentWeather(
        time=_utc_to_vn(first["time"]),
        temperature_c=_num(inst.get("air_temperature")),
        apparent_c=None,
        humidity_pct=_num(inst.get("relative_humidity")),
        rain_rate_mm_h=_num((n1.get("details") or {}).get("precipitation_amount")),
        cloud_cover_pct=_num(inst.get("cloud_area_fraction")),
        wind_kmh=None if wind_ms is None else round(wind_ms * 3.6, 1),
        wind_dir_deg=_num(inst.get("wind_from_direction")),
        gust_kmh=None if gust_ms is None else round(gust_ms * 3.6, 1),
        is_day=True if is_day is None else is_day,
        label=label,
        icon=icon_name(group, True if is_day is None else is_day),
    )
    hourly: List[HourPoint] = []
    per_day: Dict[date, Dict[str, Any]] = {}
    for entry in series:
        when = _utc_to_vn(entry["time"])
        inst = details(entry)
        temp = _num(inst.get("air_temperature"))
        n1 = next_block(entry, "next_1_hours")
        n6 = next_block(entry, "next_6_hours")
        if n1:
            lab, grp, dflag = describe_met_symbol((n1.get("summary") or {}).get("symbol_code"))
            precip = _num((n1.get("details") or {}).get("precipitation_amount"))
            hourly.append(HourPoint(when, temp, precip, None, lab, icon_name(grp, True if dflag is None else dflag)))
        bucket = per_day.setdefault(when.date(), {"temps": [], "precip": 0.0, "has_precip": False, "symbol": None, "symbol_hour": 99})
        if temp is not None:
            bucket["temps"].append(temp)
        if n1:
            amount = _num((n1.get("details") or {}).get("precipitation_amount"))
            if amount is not None:
                bucket["precip"] += amount
                bucket["has_precip"] = True
        elif n6 and when.hour % 6 == 1:  # phần chuỗi 6 giờ/bước (sau ~2,5 ngày đầu)
            amount = _num((n6.get("details") or {}).get("precipitation_amount"))
            if amount is not None:
                bucket["precip"] += amount
                bucket["has_precip"] = True
        sym = (next_block(entry, "next_12_hours").get("summary") or {}).get("symbol_code") or \
              (n6.get("summary") or {}).get("symbol_code") or (n1.get("summary") or {}).get("symbol_code")
        if sym and abs(when.hour - 13) < abs(bucket["symbol_hour"] - 13):  # biểu tượng của buổi trưa
            bucket["symbol"], bucket["symbol_hour"] = sym, when.hour
    daily: List[DayPoint] = []
    for d, b in sorted(per_day.items())[:7]:
        lab, grp, _ = describe_met_symbol(b["symbol"])
        daily.append(DayPoint(
            day=d, label=lab, icon=icon_name(grp, True),
            temp_max_c=max(b["temps"]) if b["temps"] else None,
            temp_min_c=min(b["temps"]) if b["temps"] else None,
            precipitation_sum_mm=round(b["precip"], 1) if b["has_precip"] else None,
            precipitation_probability_max=None,
        ))
    return Forecast(
        provider="met_norway",
        provider_label="MET Norway · yr.no",
        model="met_norway",
        model_label="Viện Khí tượng Na Uy (dựa trên ECMWF ngoài Bắc Âu)",
        area=area,
        latitude=_num(coords[1]) or area.latitude,
        longitude=_num(coords[0]) or area.longitude,
        elevation_m=_num(coords[2]) if len(coords) > 2 else None,
        fetched_at=fetched_at,
        provider_updated_at=_utc_to_vn(updated) if updated else None,
        current=current,
        hourly=hourly,
        daily=daily,
        source_url="https://www.yr.no/",
        attribution="Dữ liệu thời tiết: MET Norway / yr.no (CC BY 4.0)",
        update_note="Ngoài Bắc Âu, MET Norway cập nhật 6 giờ/lần; ứng dụng lưu đệm 3 giờ theo điều khoản của họ. "
        "Bản tóm tắt không có xác suất mưa.",
    )


# ---------------------------------------------------------------- lấy dữ liệu + bộ đệm chung
_cache: Dict[Tuple[str, str, str], Tuple[float, Forecast]] = {}
_lock = threading.Lock()


def live_enabled() -> bool:
    """Tắt gọi mạng khi WEATHER_LIVE_ENABLED=0 (mặc định theo RAIN_LIVE_ENABLED, test của nhóm đặt = 0)."""
    flag = os.environ.get("WEATHER_LIVE_ENABLED", os.environ.get("RAIN_LIVE_ENABLED", "1"))
    return str(flag).strip().lower() not in {"0", "false", "no", "off"}


def rain_level_from_rate(rate_mm_h: Optional[float]) -> Optional[str]:
    """Đổi cường độ mưa (mm/giờ) sang mức mưa mà bộ tìm đường dùng ("none"/"light"/"heavy"...)."""
    if rate_mm_h is None:
        return None
    from src.deterministic.rain_mapping import rain_level_for_mm_h

    level = rain_level_for_mm_h(rate_mm_h)
    return getattr(level, "value", str(level))


def get_forecast(
    area: Area,
    provider: str = "open_meteo",
    model: str = "best_match",
    http_get: Optional[HttpGet] = None,
    now: Optional[datetime] = None,
    clock: Callable[[], float] = time.monotonic,
) -> Forecast:
    """Dự báo cho một khu vực. Lưu đệm chung cho mọi người dùng (Open-Meteo 10 phút, MET Norway 3 giờ)."""
    if provider not in PROVIDERS:
        raise ValueError(f"Nhà cung cấp không hỗ trợ: {provider}")
    model = model if provider == "open_meteo" else "met_norway"
    key = (provider, model, area.key)
    with _lock:
        hit = _cache.get(key)
        if hit and clock() - hit[0] < CACHE_SECONDS[provider]:
            return hit[1]
    if http_get is None and not live_enabled():
        raise WeatherUnavailable("Ứng dụng đang chạy ngoại tuyến nên không tải dự báo")
    getter = http_get or _default_http_get
    fetched_at = now or now_vn()
    try:
        if provider == "open_meteo":
            raw = getter(OPEN_METEO_URL, open_meteo_params(area, model), {"User-Agent": USER_AGENT})
            forecast = parse_open_meteo(raw, area, model, fetched_at)
        else:
            raw = getter(MET_NORWAY_URL, met_norway_params(area), {"User-Agent": USER_AGENT})
            forecast = parse_met_norway(raw, area, fetched_at)
    except WeatherUnavailable:
        raise
    except Exception as exc:  # mạng, HTTP, JSON
        raise WeatherUnavailable(f"Không kết nối được {PROVIDERS[provider].split(' (')[0]}: {type(exc).__name__}") from None
    with _lock:
        _cache[key] = (clock(), forecast)
    return forecast


def clear_cache() -> None:
    with _lock:
        _cache.clear()


# ---------------------------------------------------------------- tự chuyển nguồn khi lỗi
# Thứ tự: (1) nguồn người dùng chọn → (2) nguồn uy tín còn lại → (3) chế độ ngoại tuyến:
# dùng lại số liệu đã tải gần nhất (ghi rõ là cũ); nếu chưa có thì tạm ngừng gọi mạng và báo người dùng.
OFFLINE_COOLDOWN_SECONDS = 5 * 60
_offline_until: float = 0.0


@dataclass
class ForecastResult:
    """Kết quả lấy dự báo kèm trạng thái để giao diện báo cho người dùng biết đang dùng nguồn nào."""

    forecast: Optional[Forecast]
    status: str  # "ok" | "fallback" | "stale" | "offline"
    message: str = ""
    errors: Dict[str, str] = field(default_factory=dict)


def _provider_name(provider: str) -> str:
    return PROVIDERS[provider].split(" (")[0]


def in_offline_mode(clock: Callable[[], float] = time.monotonic) -> bool:
    """True khi mọi nguồn vừa lỗi và ứng dụng đang tạm ngừng gọi mạng."""
    return clock() < _offline_until


def reset_offline_mode() -> None:
    """Thoát chế độ ngoại tuyến để thử lại các nguồn ngay (nút "Thử lại")."""
    global _offline_until
    _offline_until = 0.0


def _latest_cached(area: Area) -> Optional[Forecast]:
    with _lock:
        entries = [(t, f) for (prov, mod, key), (t, f) in _cache.items() if key == area.key]
    return max(entries, key=lambda e: e[0])[1] if entries else None


def get_forecast_with_fallback(
    area: Area,
    provider: str = "open_meteo",
    model: str = "best_match",
    http_get: Optional[HttpGet] = None,
    now: Optional[datetime] = None,
    clock: Callable[[], float] = time.monotonic,
) -> ForecastResult:
    """Lấy dự báo, tự chuyển sang nguồn uy tín khác khi lỗi, cuối cùng rơi về chế độ ngoại tuyến."""
    global _offline_until
    if provider not in PROVIDERS:
        raise ValueError(f"Nhà cung cấp không hỗ trợ: {provider}")

    errors: Dict[str, str] = {}
    if not in_offline_mode(clock):
        order = [provider] + [p for p in PROVIDERS if p != provider]
        for prov in order:
            try:
                f = get_forecast(area, prov, model if prov == provider else "best_match", http_get, now, clock)
            except WeatherUnavailable as exc:
                errors[prov] = str(exc)
                continue
            if prov == provider:
                return ForecastResult(f, "ok", errors=errors)
            note = (f"{_provider_name(provider)} không phản hồi nên tự chuyển sang {_provider_name(prov)}. "
                    + f.update_note).strip()
            return ForecastResult(
                replace(f, update_note=note), "fallback",
                f"{_provider_name(provider)} không phản hồi. Đang dùng số liệu của {_provider_name(prov)}.",
                errors,
            )
        _offline_until = clock() + OFFLINE_COOLDOWN_SECONDS  # mọi nguồn đều lỗi → ngừng gọi mạng một lúc

    cached = _latest_cached(area)
    if cached is not None:
        age = ""
        if cached.fetched_at:
            age = f" (tải lúc {cached.fetched_at:%H:%M %d/%m})"
        return ForecastResult(
            replace(cached, update_note=("Số liệu cũ, không cập nhật được. " + cached.update_note).strip()),
            "stale",
            f"Không nguồn nào phản hồi. Đang hiển thị số liệu đã tải gần nhất{age}.",
            errors,
        )
    return ForecastResult(
        None, "offline",
        "Không nguồn dự báo nào phản hồi, ứng dụng chuyển sang chế độ ngoại tuyến và tạm ngừng gọi mạng "
        f"{OFFLINE_COOLDOWN_SECONDS // 60} phút. Các chức năng tìm đường vẫn dùng mức mưa bạn chọn.",
        errors,
    )

