"""Lập kế hoạch lộ trình theo dự báo mưa và mực triều (phần việc của Lâm).

Với một cặp điểm đi/đến và một khung giờ, module này:
1. lấy dự báo mưa theo giờ (Open-Meteo qua `src.weather.forecast_service`) và quy ra mức mưa của bộ tìm đường;
2. lấy mực triều Phú An theo giờ (bản tin đỉnh triều nếu có, không thì bảng/mô phỏng);
3. gọi lại `pathfinder.compute_routes` (lõi tất định, không sửa) cho từng giờ;
4. xếp hạng các giờ và chọn giờ đi tốt nhất.

Giả định của mô hình (không phải số đo thực tế):
- Nước tích dần: mưa của 3 giờ liền trước được cộng thêm `CARRYOVER_FACTOR` lần vào cường độ mưa giờ đang xét.
- Triều theo bản tin: bản tin chỉ nêu mực đỉnh nên đường cong trong ngày được dựng từ các đỉnh đó với chu kỳ
  bán nhật triều 12,42 giờ, chân triều lấy theo mô hình mô phỏng.
- Độ chính xác dự báo giảm theo thời gian chờ; mỗi giờ có nhãn độ tin cậy.
Phần tính toán không phụ thuộc giao diện nên kiểm thử được mà không cần Streamlit.
"""

from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.database.tide_lookup import classify_warning_level, synthetic_tide_height
from src.deterministic.rain_mapping import rain_level_for_mm_h
from src.schemas.pipeline_schemas import RainLevel, RouteStatus, VehicleType
from src.ui.route_depth import path_max_water_depth_cm
from src.weather.areas import AREAS, Area

DEFAULT_BULLETIN_PATH = "data/raw/tide_bulletin_phu_an.csv"
CARRYOVER_HOURS = 3
CARRYOVER_FACTOR = 0.25
TIDAL_PERIOD_H = 12.42
MAX_HORIZON_H = 48
MAX_SLOTS = 48
HIGH_TIDE_M = 1.50  # từ Báo động II trở lên
PEAK_COMPARE_TIMES: Tuple[str, ...] = ("07:00", "17:30")
DEFAULT_QUICK_SWEEP_TIMES: Tuple[str, ...] = ("07:00", "12:00", "17:30", "20:00")

_RAIN_ORDER = {RainLevel.NONE: 0, RainLevel.LIGHT: 1, RainLevel.MEDIUM: 2, RainLevel.HEAVY: 3}

TIDE_BULLETIN = "bulletin"
TIDE_SIMULATED = "simulated"
TIDE_OFF = "off"


# ----------------------------------------------------------------------------- mưa

def effective_rain_mm_h(mm_h: Optional[float], previous_mm: Sequence[Optional[float]]) -> float:
    """Cường độ mưa hiệu dụng = mưa giờ này + 25% tổng mưa 3 giờ liền trước (nước tích dần)."""
    now = max(0.0, float(mm_h or 0.0))
    carry = sum(max(0.0, float(v or 0.0)) for v in list(previous_mm)[-CARRYOVER_HOURS:])
    return round(now + CARRYOVER_FACTOR * carry, 2)


def rain_level_for_slot(mm_h: Optional[float], previous_mm: Sequence[Optional[float]]) -> RainLevel:
    return rain_level_for_mm_h(effective_rain_mm_h(mm_h, previous_mm))


# ----------------------------------------------------------------------------- triều

def load_bulletin_peaks(path: str = DEFAULT_BULLETIN_PATH) -> List[Tuple[datetime, float]]:
    """Đỉnh triều theo bản tin (thoi_diem, muc_nuoc_hon_dau). Thiếu file hoặc dòng hỏng thì bỏ qua."""
    peaks: List[Tuple[datetime, float]] = []
    if not path or not os.path.exists(path):
        return peaks
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    peaks.append((datetime.strptime(row["thoi_diem"].strip()[:19], "%Y-%m-%d %H:%M:%S"),
                                  float(row["muc_nuoc_hon_dau"])))
                except (KeyError, ValueError, AttributeError):
                    continue
    except OSError:
        return []
    return sorted(peaks)


def _bulletin_tide(moment: datetime, peaks: Sequence[Tuple[datetime, float]]) -> Optional[float]:
    """Mực triều dựng từ các đỉnh của bản tin cùng ngày; None nếu ngày đó không có bản tin."""
    day_peaks = [(t, h) for t, h in peaks if t.date() == moment.date()]
    if not day_peaks:
        return None
    # Mỗi đỉnh suy ra thêm đỉnh kế tiếp cách nửa chu kỳ (cùng mực) nếu bản tin không nêu.
    points: List[Tuple[datetime, float]] = list(day_peaks)
    for t, h in day_peaks:
        for sign in (-1, 1):
            mate = t + timedelta(hours=sign * TIDAL_PERIOD_H)
            if all(abs((mate - q).total_seconds()) > 3 * 3600 for q, _ in points):
                points.append((mate, h))
    base_low = min(synthetic_tide_height(moment.replace(hour=hh, minute=0)) for hh in range(24))
    nearest, level = min(points, key=lambda p: abs((moment - p[0]).total_seconds()))
    phase = 2.0 * math.pi * ((moment - nearest).total_seconds() / 3600.0) / TIDAL_PERIOD_H
    return round(base_low + (level - base_low) * 0.5 * (1.0 + math.cos(phase)), 2)


def tide_at(
    moment: datetime,
    peaks: Sequence[Tuple[datetime, float]] = (),
    lookup: Optional[Callable[[datetime], Optional[float]]] = None,
) -> Tuple[float, str]:
    """(mực triều Hòn Dấu, nguồn). Ưu tiên bản tin; sau đó bảng triều (`lookup`); cuối cùng công thức mô phỏng.

    Bảng triều của app cũng là số mô phỏng nên cả hai trường hợp sau đều mang nhãn "simulated".
    """
    from_bulletin = _bulletin_tide(moment, peaks)
    if from_bulletin is not None:
        return from_bulletin, TIDE_BULLETIN
    if lookup is not None:
        try:
            value = lookup(moment)
        except Exception:
            value = None
        if value is not None:
            return float(value), TIDE_SIMULATED
    return synthetic_tide_height(moment), TIDE_SIMULATED


# ----------------------------------------------------------------------------- khu vực, độ tin cậy

def nearest_area(lat: float, lon: float) -> Area:
    """Khu vực dự báo gần nhất với điểm (lat, lon)."""
    def dist2(a: Area) -> float:
        return (a.latitude - lat) ** 2 + ((a.longitude - lon) * math.cos(math.radians(lat))) ** 2
    return min(AREAS, key=dist2)


def confidence_for_lead(hours_ahead: float) -> str:
    """Độ tin cậy dự báo theo thời gian chờ: cao ≤ 6 giờ, vừa ≤ 24 giờ, còn lại thấp."""
    if hours_ahead <= 6:
        return "high"
    if hours_ahead <= 24:
        return "medium"
    return "low"


# ----------------------------------------------------------------------------- kết quả

@dataclass
class SlotPlan:
    start: datetime
    rain_mm_h: float
    rain_probability: Optional[float]
    rain_level: RainLevel
    tide_m: Optional[float]
    tide_source: str
    safe_depth_cm: Optional[float]
    short_depth_cm: Optional[float]
    detour_pct: float
    passable: bool
    verified: bool
    confidence: str
    score: float = 0.0
    is_best: bool = False
    reasons: List[str] = field(default_factory=list)

    @property
    def tide_warning(self) -> Optional[str]:
        return classify_warning_level(self.tide_m) if self.tide_m is not None else None


@dataclass
class PlanResult:
    slots: List[SlotPlan]
    best_index: Optional[int]
    area: Optional[Area]
    status: str  # "ok" | "no_forecast" | "no_route" | "no_slots"
    message: str = ""
    forecast_note: str = ""

    @property
    def best(self) -> Optional[SlotPlan]:
        return self.slots[self.best_index] if self.best_index is not None else None

    def avoid_ranges(self) -> List[Tuple[datetime, datetime]]:
        """Các khoảng giờ liền nhau không có tuyến đi được (giờ bắt đầu, giờ cuối)."""
        out: List[Tuple[datetime, datetime]] = []
        run: List[SlotPlan] = []
        for s in self.slots:
            if not s.passable:
                if run and (s.start - run[-1].start) > timedelta(hours=1):
                    out.append((run[0].start, run[-1].start))
                    run = []
                run.append(s)
            elif run:
                out.append((run[0].start, run[-1].start))
                run = []
        if run:
            out.append((run[0].start, run[-1].start))
        return out


# ----------------------------------------------------------------------------- chấm điểm

def slot_score(safe_depth_cm: Optional[float], detour_pct: float, rain_level: RainLevel, passable: bool) -> float:
    """Điểm càng thấp càng tốt: nước sâu + 0,2 × % đi vòng + 2 × bậc mưa; giờ không đi được bị cộng 1000."""
    depth = safe_depth_cm if safe_depth_cm is not None else 0.0
    base = depth + 0.2 * max(0.0, detour_pct) + 2.0 * _RAIN_ORDER.get(rain_level, 0)
    return round(base + (0.0 if passable else 1000.0), 2)


def pick_best(slots: List[SlotPlan]) -> Optional[int]:
    """Chỉ số giờ tốt nhất: điểm thấp nhất, bằng điểm thì giờ sớm hơn."""
    if not slots:
        return None
    best = min(range(len(slots)), key=lambda i: (slots[i].score, slots[i].start))
    for i, s in enumerate(slots):
        s.is_best = i == best
    return best


def _reasons(s: SlotPlan, clearance_cm: float) -> List[str]:
    out: List[str] = []
    if s.tide_m is not None and s.tide_m >= HIGH_TIDE_M:
        out.append("high_tide")
    if s.rain_level == RainLevel.HEAVY:
        out.append("heavy_rain")
    elif s.rain_level == RainLevel.MEDIUM:
        out.append("moderate_rain")
    if s.safe_depth_cm is not None and s.safe_depth_cm >= clearance_cm:
        out.append("over_clearance")
    if not s.verified:
        out.append("not_verified")
    return out


# ----------------------------------------------------------------------------- điều phối

def hour_points_in_window(hourly: Sequence[Any], start: datetime, end: datetime) -> List[Tuple[Any, List[Optional[float]]]]:
    """Các điểm dự báo theo giờ trong [start, end], kèm mưa của 3 giờ liền trước (kể cả trước `start`)."""
    ordered = sorted(hourly, key=lambda h: h.time)
    out = []
    for i, h in enumerate(ordered):
        if start <= h.time <= end:
            prev = [p.precipitation_mm for p in ordered[max(0, i - CARRYOVER_HOURS):i]]
            out.append((h, prev))
    return out


def _prepare_plan_context(
    origin_text: str,
    dest_text: str,
    now: Optional[datetime],
    geocode: Optional[Callable[[str], Optional[Tuple[float, float]]]],
    get_forecast: Optional[Callable[[Area], Any]],
) -> Tuple[datetime, Optional[Tuple[float, float]], Optional[Tuple[float, float]], Optional[Area], Any, str, Optional[PlanResult]]:
    """Định vị hai đầu tuyến và lấy dự báo mưa khu vực dùng chung cho lập kế hoạch & quét khung giờ."""
    from src.ui.vn_time import now_vn

    now_dt = now or now_vn()
    if geocode is None:
        from src.deterministic.spatial_utils import SpatialService
        geocode = SpatialService.geocode
    origin = geocode(origin_text)
    dest = geocode(dest_text)
    if origin is None or dest is None:
        return now_dt, None, None, None, None, "", PlanResult(
            [], None, None, "no_route", "Không định vị được điểm đi hoặc điểm đến."
        )

    area = nearest_area((origin[0] + dest[0]) / 2, (origin[1] + dest[1]) / 2)
    if get_forecast is None:
        from src.weather.forecast_service import get_forecast_with_fallback

        def _fetch_forecast(a: Area) -> Any:
            return get_forecast_with_fallback(a)

        get_forecast = _fetch_forecast

    result = get_forecast(area)
    forecast = getattr(result, "forecast", result)
    if forecast is None:
        return now_dt, origin, dest, area, None, "", PlanResult(
            [], None, area, "no_forecast", getattr(result, "message", "") or "Chưa có dự báo mưa."
        )
    note = getattr(result, "message", "") or ""
    return now_dt, origin, dest, area, forecast, note, None


def _evaluate_slots(
    orchestrator: Any,
    origin: Tuple[float, float],
    dest: Tuple[float, float],
    area: Area,
    vehicle: VehicleType,
    moment_points: Sequence[Tuple[datetime, Any, List[Optional[float]]]],
    note: str,
    *,
    include_tide: bool,
    now: datetime,
    bulletin_path: str,
) -> PlanResult:
    """Chấm điểm từng mốc thời gian (mưa + tích lũy + triều tại phút chính xác + tìm đường)."""
    if not moment_points:
        return PlanResult([], None, area, "no_slots", "Khung giờ đã chọn không có dự báo.", note)

    peaks = load_bulletin_peaks(bulletin_path) if include_tide else []
    db = getattr(orchestrator, "db_manager", None)

    def table_lookup(moment: datetime) -> Optional[float]:
        from src.ui.vn_time import tide_now
        row = tide_now(db, when=moment) if db is not None else None
        return float(row["muc_nuoc_hon_dau"]) if row else None

    pathfinder = orchestrator.pathfinder
    clearance_cm = vehicle.safe_clearance_m * 100.0
    cache: Dict[Tuple[str, Optional[float]], Any] = {}
    slots: List[SlotPlan] = []
    for target_dt, h, prev in moment_points:
        level = rain_level_for_slot(h.precipitation_mm, prev)
        if include_tide:
            tide_m, source = tide_at(target_dt, peaks, table_lookup)
            tide_key: Optional[float] = round(tide_m, 2)
        else:
            tide_m, source, tide_key = None, TIDE_OFF, None
        key = (level.value, tide_key)
        if key not in cache:
            try:
                cache[key] = pathfinder.compute_routes(origin, dest, level, vehicle, tide_key)
            except Exception:
                cache[key] = None
        comp = cache[key]
        if comp is None:
            slots.append(SlotPlan(target_dt, float(h.precipitation_mm or 0.0), h.precipitation_probability, level,
                                  tide_m, source, None, None, 0.0, False, False,
                                  confidence_for_lead((target_dt - now).total_seconds() / 3600.0),
                                  score=slot_score(None, 0.0, level, False), reasons=["no_route"]))
            continue
        safe_cm = path_max_water_depth_cm(pathfinder, comp.flood_aware_path, level, tide_key)
        short_cm = path_max_water_depth_cm(pathfinder, comp.shortest_path, level, tide_key)
        verified = comp.route_status == RouteStatus.MEETS_THRESHOLD
        passable = verified and (safe_cm is None or safe_cm < clearance_cm)
        slot = SlotPlan(
            start=target_dt, rain_mm_h=float(h.precipitation_mm or 0.0), rain_probability=h.precipitation_probability,
            rain_level=level, tide_m=tide_m, tide_source=source, safe_depth_cm=safe_cm, short_depth_cm=short_cm,
            detour_pct=round(float(comp.distance_overhead_percent), 1), passable=passable, verified=verified,
            confidence=confidence_for_lead((target_dt - now).total_seconds() / 3600.0),
        )
        slot.score = slot_score(safe_cm, slot.detour_pct, level, passable)
        slot.reasons = _reasons(slot, clearance_cm)
        slots.append(slot)

    best = pick_best(slots)
    return PlanResult(slots, best, area, "ok", "", note)


def plan_trip(
    orchestrator: Any,
    origin_text: str,
    dest_text: str,
    vehicle: VehicleType,
    start: datetime,
    end: datetime,
    *,
    include_tide: bool = True,
    now: Optional[datetime] = None,
    geocode: Optional[Callable[[str], Optional[Tuple[float, float]]]] = None,
    get_forecast: Optional[Callable[[Area], Any]] = None,
    bulletin_path: str = DEFAULT_BULLETIN_PATH,
) -> PlanResult:
    """So sánh các giờ đi trong [start, end] (tối đa 48 giờ tới, mỗi giờ một mốc)."""
    now_dt, origin, dest, area, forecast, note, err = _prepare_plan_context(
        origin_text, dest_text, now, geocode, get_forecast
    )
    if err is not None:
        return err

    start_win = max(start, now_dt.replace(minute=0, second=0, microsecond=0))
    end_win = min(end, now_dt + timedelta(hours=MAX_HORIZON_H))
    points = hour_points_in_window(forecast.hourly, start_win, end_win)[:MAX_SLOTS]
    moment_points = [(h.time, h, prev) for h, prev in points]
    return _evaluate_slots(
        orchestrator, origin, dest, area, vehicle, moment_points, note,
        include_tide=include_tide, now=now_dt, bulletin_path=bulletin_path,
    )


def compare_departure_times(
    orchestrator: Any,
    origin_text: str,
    dest_text: str,
    vehicle: VehicleType,
    clock_times: Sequence[str] = PEAK_COMPARE_TIMES,
    *,
    include_tide: bool = True,
    now: Optional[datetime] = None,
    geocode: Optional[Callable[[str], Optional[Tuple[float, float]]]] = None,
    get_forecast: Optional[Callable[[Area], Any]] = None,
    bulletin_path: str = DEFAULT_BULLETIN_PATH,
) -> PlanResult:
    """Quét nhanh nhiều khung giờ xuất phát tiêu biểu (VD: 07:00 vs 17:30) trong một lần bấm."""
    now_dt, origin, dest, area, forecast, note, err = _prepare_plan_context(
        origin_text, dest_text, now, geocode, get_forecast
    )
    if err is not None:
        return err

    ordered = sorted(forecast.hourly, key=lambda h: h.time)
    if not ordered:
        return PlanResult([], None, area, "no_slots", "Khung giờ đã chọn không có dự báo.", note)

    horizon_end = now_dt + timedelta(hours=MAX_HORIZON_H)
    moment_points: List[Tuple[datetime, Any, List[Optional[float]]]] = []
    for raw_t in clock_times:
        try:
            hh, mm = (int(p) for p in str(raw_t).strip()[:5].split(":"))
            candidate = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        except (TypeError, ValueError):
            continue
        if candidate < now_dt - timedelta(minutes=30):
            candidate += timedelta(days=1)
        if candidate > horizon_end:
            continue
        nearest_idx = min(range(len(ordered)), key=lambda i: abs((ordered[i].time - candidate).total_seconds()))
        prev = [p.precipitation_mm for p in ordered[max(0, nearest_idx - CARRYOVER_HOURS):nearest_idx]]
        moment_points.append((candidate, ordered[nearest_idx], prev))

    moment_points.sort(key=lambda item: item[0])
    return _evaluate_slots(
        orchestrator, origin, dest, area, vehicle, moment_points, note,
        include_tide=include_tide, now=now_dt, bulletin_path=bulletin_path,
    )
