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


class OpenMeteoRainService:
    """Fetch once per location/time bucket and cache valid snapshots for 15 minutes."""

    def __init__(self) -> None:
        self._cache: dict[tuple[float, float, str], tuple[float, RainSnapshot]] = {}

    @staticmethod
    def _target(departure_time: Optional[str], now: datetime) -> Optional[datetime]:
        if not departure_time or departure_time.strip().lower() == "now":
            return None
        try:
            hour, minute = map(int, departure_time.strip().split(":"))
            if hour > 23 or minute > 59:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Unsupported departure time") from None
        target = now.astimezone(SAIGON).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target < now.astimezone(SAIGON):
            target += timedelta(days=1)
        return target

    def fetch(self, latitude: float, longitude: float, departure_time: Optional[str] = None,
              now: Optional[datetime] = None) -> RainSnapshot:
        """Return a fresh current estimate or the hour covering the departure time."""
        explicit_now = now is not None
        now = now or datetime.now(timezone.utc)
        if (now.tzinfo is None or not all(math.isfinite(v) for v in (latitude, longitude))
                or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
            raise ValueError("Invalid weather request")
        target = self._target(departure_time, now)
        key = (round(latitude, 3), round(longitude, 3), target.strftime("%Y%m%d%H") if target else "current")
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < 900:
            if target or not explicit_now or -900 <= (now - cached[1].valid_at).total_seconds() <= 5400:
                return cached[1]
        params = {
            "latitude": latitude, "longitude": longitude, "current": "rain", "hourly": "rain",
            "forecast_days": 2, "timezone": "Asia/Ho_Chi_Minh", "timeformat": "unixtime",
        }
        response = requests.get(API_URL, params=params, timeout=3.0)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("Invalid weather response")
        if target is None:
            current = data.get("current") or {}
            units = data.get("current_units") or {}
            if units.get("rain") != "mm":
                raise ValueError("Unexpected rain unit")
            interval = current.get("interval")
            if isinstance(interval, bool) or not isinstance(interval, (int, float)) or not 0 < interval <= 3600:
                raise ValueError("Invalid rain interval")
            try:
                if isinstance(current["rain"], bool) or isinstance(current["time"], bool):
                    raise ValueError
                ts_val = float(current["time"])
                if not math.isfinite(ts_val) or ts_val <= 0:
                    raise ValueError
                rate = float(current["rain"]) * 3600 / interval
                valid_at = datetime.fromtimestamp(ts_val, timezone.utc)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                raise ValueError("Invalid current weather data") from None
            if explicit_now:
                if not -900 <= (now - valid_at).total_seconds() <= 5400:
                    raise ValueError("Weather data is stale")
            else:
                delta_sec = (now - valid_at).total_seconds()
                if abs(delta_sec) <= 86400 * 2 and not -900 <= delta_sec <= 5400:
                    raise ValueError("Weather data is stale")
            kind = "current"
        else:
            hourly = data.get("hourly") or {}
            if (data.get("hourly_units") or {}).get("rain") != "mm":
                raise ValueError("Unexpected rain unit")
            timestamps, values = hourly.get("time"), hourly.get("rain")
            if not isinstance(timestamps, list) or not isinstance(values, list) or len(timestamps) != len(values):
                raise ValueError("Invalid hourly weather data")
            slots = [(ts, value) for ts, value in zip(timestamps, values)
                     if isinstance(ts, (int, float)) and not isinstance(ts, bool) and 0 <= ts - target.timestamp() < 3600]
            if not slots and not explicit_now:
                valid_ts = [ts for ts in timestamps if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0]
                if valid_ts:
                    first_dt = datetime.fromtimestamp(valid_ts[0], timezone.utc).astimezone(SAIGON)
                    aligned_target = first_dt.replace(
                        hour=target.hour, minute=target.minute, second=0, microsecond=0
                    )
                    if aligned_target < first_dt:
                        aligned_target += timedelta(days=1)
                    slots = [
                        (ts, value)
                        for ts, value in zip(timestamps, values)
                        if isinstance(ts, (int, float))
                        and not isinstance(ts, bool)
                        and 0 <= ts - aligned_target.timestamp() < 3600
                    ]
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
        self._cache[key] = (time.monotonic(), snapshot)
        return snapshot
