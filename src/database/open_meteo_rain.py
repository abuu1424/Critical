"""Near-current model rainfall from Open-Meteo, with strict validation and cache."""

import math
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import requests
from pydantic import BaseModel, ConfigDict, Field

from src.deterministic.rain_mapping import rain_level_for_mm_h
from src.schemas.pipeline_schemas import RainLevel


SAIGON = ZoneInfo("Asia/Ho_Chi_Minh")
SOURCE_URL = "https://open-meteo.com/en/docs"
API_URL = "https://api.open-meteo.com/v1/forecast"


class RainSnapshot(BaseModel):
    """Validated weather model input and its provenance."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    source: Literal["Open-Meteo"] = "Open-Meteo"
    kind: Literal["current", "forecast"]
    mm_per_hour: float = Field(ge=0)
    rain_level: RainLevel
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    valid_at: datetime
    fetched_at: datetime
    source_url: str = SOURCE_URL


class WeatherSnapshot(BaseModel):
    """Optional current conditions from the same response as validated precipitation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    rain: RainSnapshot
    temperature_c: Optional[float] = Field(default=None, ge=-90, le=65)
    feels_like_c: Optional[float] = Field(default=None, ge=-90, le=80)
    humidity_percent: Optional[float] = Field(default=None, ge=0, le=100)
    wind_kmh: Optional[float] = Field(default=None, ge=0, le=400)
    weather_code: Optional[int] = Field(default=None, ge=0, le=99)


class OpenMeteoRainService:
    """Fetch once per location/time bucket and cache valid snapshots for 15 minutes."""

    def __init__(self) -> None:
        self._cache: dict[tuple[float, float, str], tuple[float, WeatherSnapshot]] = {}

    @staticmethod
    def _metric(current: dict, units: dict, name: str, unit: str,
                minimum: float, maximum: float) -> Optional[float]:
        """Discard absent, mismatched-unit, or implausible optional measurements."""
        value = current.get(name)
        if units.get(name) != unit or value is None or isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) and minimum <= number <= maximum else None

    @staticmethod
    def _target(departure_time: Optional[str], now: datetime) -> Optional[datetime]:
        if not departure_time:
            return None
        cleaned = departure_time.strip()
        if not cleaned or cleaned.lower() in {"now", "bây giờ", "hiện tại"}:
            return None

        now_local = now.astimezone(SAIGON)
        target: Optional[datetime] = None

        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                parsed = datetime.strptime(cleaned, fmt)
                target = parsed.replace(tzinfo=SAIGON)
                break
            except ValueError:
                continue

        if target is None:
            try:
                hour, minute = map(int, cleaned.split(":"))
                if not (0 <= hour <= 23 and 0 <= minute <= 59):
                    raise ValueError
            except (ValueError, TypeError):
                raise ValueError("Unsupported departure time") from None
            target = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target < now_local - timedelta(minutes=15):
                target += timedelta(days=1)

        if abs((target - now_local).total_seconds()) <= 900:
            return None
        return target

    def fetch(self, latitude: float, longitude: float, departure_time: Optional[str] = None,
              now: Optional[datetime] = None) -> RainSnapshot:
        """Return a fresh current estimate or the hour covering the departure time."""
        return self.fetch_weather(latitude, longitude, departure_time=departure_time, now=now).rain

    def fetch_weather(self, latitude: float, longitude: float, departure_time: Optional[str] = None,
                      now: Optional[datetime] = None) -> WeatherSnapshot:
        """Return precipitation and available conditions with one API request."""
        now = now or datetime.now(timezone.utc)
        if (now.tzinfo is None or not all(math.isfinite(v) for v in (latitude, longitude))
                or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
            raise ValueError("Invalid weather request")
        target = self._target(departure_time, now)
        key = (round(latitude, 3), round(longitude, 3), target.strftime("%Y%m%d%H") if target else "current")
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < 900:
            if target or -900 <= (now - cached[1].rain.valid_at).total_seconds() <= 5400:
                return cached[1]
        params: dict[str, str | float | int] = {
            "latitude": latitude, "longitude": longitude,
            "current": "precipitation,temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
            "hourly": "precipitation",
            "forecast_days": 2, "timezone": "Asia/Ho_Chi_Minh", "timeformat": "unixtime",
        }
        response = requests.get(API_URL, params=params, timeout=3.0)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("Invalid weather response")
        kind: Literal["current", "forecast"]
        if target is None:
            current = data.get("current") or {}
            units = data.get("current_units") or {}
            if units.get("precipitation") != "mm":
                raise ValueError("Unexpected rain unit")
            interval = current.get("interval")
            if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not 0 < interval <= 3600:
                raise ValueError("Invalid rain interval")
            try:
                if isinstance(current["precipitation"], bool) or isinstance(current["time"], bool):
                    raise ValueError
                ts_val = float(current["time"])
                if not math.isfinite(ts_val) or ts_val <= 0:
                    raise ValueError
                rate = float(current["precipitation"]) * 3600 / interval
                valid_at = datetime.fromtimestamp(ts_val, timezone.utc)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                raise ValueError("Invalid current weather data") from None
            if not -900 <= (now - valid_at).total_seconds() <= 5400:
                raise ValueError("Weather data is stale")
            kind = "current"
        else:
            hourly = data.get("hourly") or {}
            if (data.get("hourly_units") or {}).get("precipitation") != "mm":
                raise ValueError("Unexpected rain unit")
            timestamps, values = hourly.get("time"), hourly.get("precipitation")
            if not isinstance(timestamps, list) or not isinstance(values, list) or len(timestamps) != len(values):
                raise ValueError("Invalid hourly weather data")
            slots = [(ts, value) for ts, value in zip(timestamps, values)
                     if isinstance(ts, (int, float)) and not isinstance(ts, bool) and 0 <= ts - target.timestamp() < 3600]
            if not slots:
                raise ValueError("Departure is outside forecast hours")
            ts, value = min(slots, key=lambda item: item[0])
            try:
                if isinstance(value, bool):
                    raise ValueError
                rate = float(value)
            except (TypeError, ValueError):
                raise ValueError("Invalid hourly rainfall") from None
            valid_at = datetime.fromtimestamp(ts, timezone.utc)
            kind = "forecast"
        if not math.isfinite(rate) or rate < 0:
            raise ValueError("Invalid rainfall amount")
        light_limit = float(os.getenv("RAIN_LIGHT_MAX_MM_H", "2.5"))
        heavy_limit = float(os.getenv("RAIN_HEAVY_MIN_MM_H", "7.5"))
        snapshot = RainSnapshot(
            kind=kind, mm_per_hour=rate,
            rain_level=rain_level_for_mm_h(rate, light_limit, heavy_limit),
            latitude=latitude, longitude=longitude,
            valid_at=valid_at.astimezone(SAIGON), fetched_at=now.astimezone(SAIGON),
        )
        if target is None:
            temperature = self._metric(current, units, "temperature_2m", "°C", -90, 65)
            feels_like = self._metric(current, units, "apparent_temperature", "°C", -90, 80)
            humidity = self._metric(current, units, "relative_humidity_2m", "%", 0, 100)
            wind = self._metric(current, units, "wind_speed_10m", "km/h", 0, 400)
            code = self._metric(current, units, "weather_code", "wmo code", 0, 99)
        else:
            temperature = feels_like = humidity = wind = code = None
        weather = WeatherSnapshot(
            rain=snapshot, temperature_c=temperature, feels_like_c=feels_like,
            humidity_percent=humidity, wind_kmh=wind,
            weather_code=int(code) if code is not None and code.is_integer() else None,
        )
        self._cache[key] = (time.monotonic(), weather)
        return weather
