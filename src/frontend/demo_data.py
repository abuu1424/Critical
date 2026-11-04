"""Bộ máy dữ liệu MINH HỌA cho giao diện (demo engine).

Mục đích:
- Cho phép chạy ``streamlit run app.py`` và phát triển giao diện ngay cả khi
  pipeline thật (router, Dijkstra, SQLite, Gemini) chưa ghép xong.
- Làm phương án dự phòng khi trình diễn nếu backend gặp sự cố.

Mọi con số ở đây là TỔNG HỢP (synthetic), có tính tất định (cùng đầu vào ->
cùng đầu ra), KHÔNG phải dữ liệu đo đạc. Giao diện luôn hiển thị nhãn
"Dữ liệu minh họa" khi kết quả đến từ module này.

Synthetic, deterministic demo data so the UI can run before the real pipeline
is wired in. Never presented as real measurements.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from datetime import time

from .view_models import (
    Place,
    ProfilePoint,
    RainLevel,
    RouteResult,
    RouterStatus,
    RouteView,
    UiRequest,
    Vehicle,
)

# ---------------------------------------------------------------------------
# Địa danh & ranh giới (tọa độ gần đúng, chỉ để minh họa)
# ---------------------------------------------------------------------------

PLACES: dict[str, Place] = {
    "lotte": Place(name="Lotte Mart Quận 7", lat=10.7410, lon=106.7017),
    "tdtu": Place(name="Đại học Tôn Đức Thắng", lat=10.7324, lon=106.6990),
    "rmit": Place(name="RMIT Nam Sài Gòn", lat=10.7297, lon=106.6945),
    "crescent": Place(name="Crescent Mall", lat=10.7287, lon=106.7187),
    "vivo": Place(name="SC VivoCity", lat=10.7300, lon=106.7037),
    "kenhte": Place(name="Cầu Kênh Tẻ", lat=10.7516, lon=106.7046),
    "tanthuan": Place(name="Cầu Tân Thuận", lat=10.7545, lon=106.7225),
    "phumy": Place(name="Chân cầu Phú Mỹ (Quận 7)", lat=10.7393, lon=106.7365),
    "nhabe": Place(name="Trung tâm huyện Nhà Bè", lat=10.6950, lon=106.7400),
}

# Từ khóa (đã bỏ dấu, viết thường) -> mã địa danh
PLACE_ALIASES: dict[str, str] = {
    "lotte": "lotte",
    "ton duc thang": "tdtu",
    "tdtu": "tdtu",
    "rmit": "rmit",
    "crescent": "crescent",
    "vivo": "vivo",
    "kenh te": "kenhte",
    "tan thuan": "tanthuan",
    "phu my": "phumy",
    "nha be": "nhabe",
}

# Địa danh ngoài vùng phục vụ -> REFUSE
OUT_OF_AREA = ("thu duc", "binh thanh", "quan 1", "go vap", "tan binh", "ha noi", "da nang")

# Ranh giới minh họa Quận 7 + Nhà Bè (lat, lon), không phải ranh giới hành chính chính xác
STUDY_AREA_POLYGON: list[tuple[float, float]] = [
    (10.7620, 106.6880),
    (10.7640, 106.7300),
    (10.7480, 106.7520),
    (10.7050, 106.7700),
    (10.6550, 106.7650),
    (10.6450, 106.7150),
    (10.6800, 106.6850),
    (10.7250, 106.6820),
]


# ---------------------------------------------------------------------------
# Tiện ích
# ---------------------------------------------------------------------------


def strip_accents(text: str) -> str:
    """'Cầu Kênh Tẻ' -> 'cau kenh te' (để so khớp không phân biệt dấu)."""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6_371_000.0
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def polyline_length_m(coords: list[tuple[float, float]]) -> float:
    return sum(haversine_m(a, b) for a, b in zip(coords, coords[1:]))


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:8], 16)


# ---------------------------------------------------------------------------
# Thủy triều minh họa (bán nhật triều, chu kỳ ~12.42 giờ)
# ---------------------------------------------------------------------------


def demo_tide_level_m(t: time) -> float:
    """Mực triều minh họa (m). Đỉnh ~1.45m lúc 18:00, chân ~ -0.85m."""
    hours = t.hour + t.minute / 60.0
    return round(0.30 + 1.15 * math.cos(2 * math.pi * (hours - 18.0) / 12.42), 2)


RAIN_WATER_LEVEL_M = {
    RainLevel.DRY: None,
    RainLevel.LIGHT: 1.22,
    RainLevel.MODERATE: 1.36,
    RainLevel.HEAVY: 1.46,
}


def water_surface_m(rain: RainLevel, tide_m: float) -> float | None:
    """Mực nước đọng ở các điểm trũng. None = không có nước."""
    base = RAIN_WATER_LEVEL_M[rain]
    tide_extra = max(0.0, tide_m - 1.0)  # triều cường bắt đầu gây ảnh hưởng
    if base is None:
        if tide_extra <= 0:
            return None
        return 1.10 + tide_extra * 0.6
    return base + tide_extra * 0.55


# ---------------------------------------------------------------------------
# Hình học tuyến đường
# ---------------------------------------------------------------------------


def _interp(a: tuple[float, float], b: tuple[float, float], f: float) -> tuple[float, float]:
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


def _densify(coords: list[tuple[float, float]], step_m: float = 60.0) -> list[tuple[float, float]]:
    out = [coords[0]]
    for a, b in zip(coords, coords[1:]):
        n = max(1, int(haversine_m(a, b) // step_m))
        out.extend(_interp(a, b, i / n) for i in range(1, n + 1))
    return out


def _short_geometry(o: Place, d: Place) -> list[tuple[float, float]]:
    """Tuyến ngắn: đi gần như thẳng, gấp khúc nhẹ theo lưới đường."""
    a, b = (o.lat, o.lon), (d.lat, d.lon)
    k1 = _interp(a, b, 0.33)
    k2 = _interp(a, b, 0.66)
    k1 = (k1[0], k1[1] + (b[1] - a[1]) * 0.08)
    k2 = (k2[0] + (b[0] - a[0]) * 0.06, k2[1])
    return _densify([a, k1, k2, b])


def _safe_geometry(o: Place, d: Place) -> list[tuple[float, float]]:
    """Tuyến an toàn: vòng qua một điểm trung gian lệch sang bên."""
    a, b = (o.lat, o.lon), (d.lat, d.lon)
    mid = _interp(a, b, 0.5)
    dlat, dlon = b[0] - a[0], b[1] - a[1]
    side = 1 if _seed(o.name, d.name) % 2 == 0 else -1
    offset = 0.22 * side
    w1 = (mid[0] - dlon * offset, mid[1] + dlat * offset)
    q1 = _interp(a, w1, 0.5)
    q2 = _interp(w1, b, 0.5)
    q1 = (q1[0] - dlon * offset * 0.25, q1[1] + dlat * offset * 0.25)
    q2 = (q2[0] - dlon * offset * 0.25, q2[1] + dlat * offset * 0.25)
    return _densify([a, q1, w1, q2, b])


# Tên đường minh họa theo từng phần ba tuyến
SHORT_ROADS = ["Nguyễn Hữu Thọ", "Nguyễn Văn Linh", "Huỳnh Tấn Phát"]
SAFE_ROADS = ["Nguyễn Lương Bằng", "Tân Trào", "Nguyễn Thị Thập"]


def _ground_profile(kind: str, length_m: float, seed: int, roads: list[str], step_m: float = 25.0):
    """Cao độ mặt đất (m) dọc tuyến: nền 1.65m + gợn nhẹ + các rốn trũng."""
    if kind == "short":
        dips = [(0.34, 0.50, 140.0), (0.71, 0.34, 110.0)]  # (vị trí, độ trũng m, bề rộng m)
    else:
        dips = [(0.48, 0.13, 120.0)]
    phase = (seed % 360) * math.pi / 180
    n = max(2, int(length_m // step_m) + 1)
    pts = []
    for i in range(n):
        x = min(length_m, i * step_m) if i < n - 1 else length_m
        z = 1.65 + 0.08 * math.sin(x / 210.0 + phase) + 0.04 * math.sin(x / 57.0)
        for pos, depth, width in dips:
            z -= depth * math.exp(-(((x - pos * length_m) / width) ** 2))
        road = roads[min(len(roads) - 1, int(3 * x / length_m))] if length_m else roads[0]
        pts.append((x, round(z, 3), road))
    return pts


def _build_route(kind: str, o: Place, d: Place, req: UiRequest, water_m: float | None) -> RouteView:
    coords = _short_geometry(o, d) if kind == "short" else _safe_geometry(o, d)
    length = polyline_length_m(coords)
    roads = SHORT_ROADS if kind == "short" else SAFE_ROADS
    ground = _ground_profile(kind, length, _seed(o.name, d.name, kind), roads)
    profile = [
        ProfilePoint(
            distance_m=round(x, 1),
            ground_z_m=z,
            water_z_m=round(max(z, water_m), 3) if water_m is not None else z,
            road_name=road,
        )
        for x, z, road in ground
    ]
    speed_kmh = {Vehicle.SCOOTER: 24.0, Vehicle.MANUAL_BIKE: 24.0, Vehicle.CAR: 20.0}[req.vehicle]
    speed_kmh *= {RainLevel.DRY: 1.0, RainLevel.LIGHT: 0.92, RainLevel.MODERATE: 0.82, RainLevel.HEAVY: 0.7}[req.rain]
    view = RouteView(
        kind=kind,
        coords=coords,
        length_m=round(length, 1),
        eta_min=round(length / 1000 / speed_kmh * 60, 1),
        risk_score=0.0,
        road_names=roads,
        profile=profile,
    )
    risk = route_risk(view, req.vehicle.max_depth_cm)
    return view.model_copy(update={"risk_score": risk})


def route_risk(route: RouteView, threshold_cm: float) -> float:
    """Điểm rủi ro 0..1: kết hợp độ sâu lớn nhất (so với ngưỡng xe) và tỷ lệ chiều dài ngập."""
    if route.length_m <= 0:
        return 0.0
    depth_part = min(1.0, route.max_depth_cm / (2 * threshold_cm))
    length_part = min(1.0, route.flooded_length_m / route.length_m * 4)
    return round(min(1.0, 0.7 * depth_part + 0.3 * length_part), 3)


# ---------------------------------------------------------------------------
# Bóc tách ý định tối giản (CHỈ dùng cho demo; bản thật là intent_extractor của Quốc)
# ---------------------------------------------------------------------------


def find_places(question: str) -> list[Place]:
    text = strip_accents(question)
    hits: list[tuple[int, str]] = []
    for alias, key in PLACE_ALIASES.items():
        for m in re.finditer(re.escape(alias), text):
            hits.append((m.start(), key))
    hits.sort()
    seen: list[str] = []
    for _, key in hits:
        if key not in seen:
            seen.append(key)
    return [PLACES[k] for k in seen]


def _override_from_text(req: UiRequest) -> UiRequest:
    text = strip_accents(req.question)
    update = {}
    if "mua to" in text or "mua lon" in text:
        update["rain"] = RainLevel.HEAVY
    elif "mua vua" in text:
        update["rain"] = RainLevel.MODERATE
    elif "mua nho" in text or "mua phun" in text:
        update["rain"] = RainLevel.LIGHT
    if "o to" in text or "xe hoi" in text:
        update["vehicle"] = Vehicle.CAR
    elif "xe so" in text:
        update["vehicle"] = Vehicle.MANUAL_BIKE
    elif "xe ga" in text or "tay ga" in text:
        update["vehicle"] = Vehicle.SCOOTER
    return req.model_copy(update=update) if update else req


REPORT_PATTERN = re.compile(r"(dang ngap|bi ngap|ngap)\s.*?(\d{1,3})\s?(cm|phan)")


def demo_answer(req: UiRequest) -> RouteResult:
    """Mô phỏng toàn bộ pipeline: Understand -> Route -> Compute -> Respond."""
    req = _override_from_text(req)
    text = strip_accents(req.question)
    places = find_places(req.question)
    tide = demo_tide_level_m(req.depart_time)
    common = dict(vehicle=req.vehicle, rain=req.rain, depart_time=req.depart_time, tide_level_m=tide, source="demo")
    qid = f"demo-{_seed(req.model_dump_json()):08x}"

    if any(w in text for w in OUT_OF_AREA):
        return RouteResult(
            status=RouterStatus.REFUSE,
            message="Hiện mình chỉ hỗ trợ tìm đường trong khu vực Quận 7 và huyện Nhà Bè.",
            query_id=qid,
            **common,
        )

    if REPORT_PATTERN.search(text) and len(places) < 2:
        depth = int(REPORT_PATTERN.search(text).group(2))
        return RouteResult(
            status=RouterStatus.REPORT,
            message=f"Đã ghi nhận báo cáo ngập khoảng {depth} cm. Cảm ơn bạn, dữ liệu sẽ được tổng hợp "
            "khi có từ 3 báo cáo trở lên trong cùng khung giờ.",
            query_id=qid,
            **common,
        )

    if len(places) < 2:
        if not places and not any(w in text for w in ("di", "duong", "ngap", "toi", "den")):
            return RouteResult(
                status=RouterStatus.REFUSE,
                message="Câu hỏi này nằm ngoài phạm vi của trợ lý. Hãy hỏi về đường đi hoặc tình trạng ngập.",
                query_id=qid,
                **common,
            )
        known = ", ".join(p.name for p in list(PLACES.values())[:4])
        missing = "điểm đi và điểm đến" if not places else "điểm còn lại"
        return RouteResult(
            status=RouterStatus.CLARIFY,
            message=f"Bạn cho mình biết thêm {missing} nhé. Ví dụ: {known}.",
            origin=places[0] if places else None,
            query_id=qid,
            **common,
        )

    origin, dest = places[0], places[1]
    water = water_surface_m(req.rain, tide)
    p_short = _build_route("short", origin, dest, req, water)
    p_safe = _build_route("safe", origin, dest, req, water)

    warnings: list[str] = []
    status = RouterStatus.COMPUTE
    limit = req.vehicle.max_depth_cm
    if p_safe.max_depth_cm > limit:
        status = RouterStatus.WARN
        warnings.append(
            f"Không tìm được tuyến nào khô hơn ngưỡng {limit:.0f} cm của {req.vehicle.label.lower()}. "
            "Hệ thống đã nới lỏng điều kiện; cân nhắc lùi giờ xuất phát."
        )
    if p_short.max_depth_cm > limit:
        warnings.append(
            f"Tuyến ngắn nhất có đoạn ngập khoảng {p_short.max_depth_cm:.0f} cm, vượt ngưỡng an toàn của xe."
        )
    if tide >= 1.0:
        warnings.append(f"Triều đang ở mức cao ({tide:.2f} m tại trạm Phú An, giá trị minh họa).")

    extra = p_safe.length_m - p_short.length_m
    if p_short.max_depth_cm == 0 and p_safe.max_depth_cm == 0:
        message = (
            f"Đường từ {origin.name} đến {dest.name} hiện khô ráo. Bạn có thể đi tuyến ngắn nhất "
            f"({p_short.length_m / 1000:.1f} km, khoảng {p_short.eta_min:.0f} phút)."
        )
    else:
        message = (
            f"Nên đi tuyến an toàn qua {', '.join(p_safe.road_names[:2])}: dài hơn {extra:.0f} m nhưng "
            f"điểm ngập sâu nhất chỉ khoảng {p_safe.max_depth_cm:.0f} cm, so với {p_short.max_depth_cm:.0f} cm "
            f"trên tuyến ngắn nhất."
        )
    return RouteResult(
        status=status,
        message=message,
        origin=origin,
        destination=dest,
        p_short=p_short,
        p_safe=p_safe,
        warnings=warnings,
        query_id=qid,
        **common,
    )


# 3 kịch bản demo theo kế hoạch Tuần 2 (khô ráo / mưa lớn / mưa lớn + triều cường)
DEMO_SCENARIOS: dict[str, dict] = {
    "Trời khô ráo": dict(
        question="Từ Đại học Tôn Đức Thắng đến Lotte Mart đi đường nào?",
        vehicle=Vehicle.SCOOTER,
        rain=RainLevel.DRY,
        depart_time=time(10, 0),
    ),
    "Mưa lớn": dict(
        question="Mưa to quá, từ RMIT về Cầu Kênh Tẻ đi đường nào đỡ ngập?",
        vehicle=Vehicle.SCOOTER,
        rain=RainLevel.HEAVY,
        depart_time=time(13, 0),
    ),
    "Mưa lớn kèm triều cường": dict(
        question="Mưa lớn, tầm 6 giờ chiều đi xe ga từ Crescent Mall lên Cầu Kênh Tẻ thì sao?",
        vehicle=Vehicle.SCOOTER,
        rain=RainLevel.HEAVY,
        depart_time=time(18, 0),
    ),
}
