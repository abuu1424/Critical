"""Xác định báo cáo ngập thuộc đoạn đường nào trước khi gửi (phần việc của Lâm).

Thứ tự ưu tiên:
1. GPS: người dùng bấm "Báo tại vị trí của tôi" (chỉ dùng khi ô địa điểm vẫn là tên đường app đã điền từ GPS).
2. Địa chỉ gõ vào mà bộ định vị ngoại tuyến xác định chính xác (tọa độ, số nhà, địa danh, nội suy dọc tuyến).
   Tên đường chung chung (tâm đường) không đủ để biết đoạn nào nên không dùng.
3. Không xác định được: lưu theo tên đường như trước, không đổi tuyến.
Có tọa độ thì lấy tên đường của đoạn gần nhất (≤ 60 m) để `record_community_feedback` gắn đúng đoạn đó.
Không gọi mạng: chỉ dùng bộ định vị ngoại tuyến và CSDL cục bộ.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from src.database.report_locator import NearestRoad

SOURCE_GPS = "gps"
SOURCE_ADDRESS = "address"
SOURCE_NAME_ONLY = "name_only"

# Mức tin cậy của bộ định vị đủ chính xác để chọn một đoạn đường cụ thể
EXACT_CONFIDENCE = {"exact_poi", "exact_housenumber", "interpolated_along_street"}


@dataclass(frozen=True)
class ReportPlace:
    road_name: str
    latitude: Optional[float]
    longitude: Optional[float]
    source: str
    distance_m: Optional[float] = None

    @property
    def pinned(self) -> bool:
        """Có tọa độ và đoạn đường cụ thể: báo cáo được tính vào luật đồng thuận để đổi tuyến."""
        return self.latitude is not None and self.source != SOURCE_NAME_ONLY


def resolve_report_place(
    text: str,
    gps: Optional[dict],
    *,
    geocode: Callable[[str], Any],
    locate: Callable[[float, float], Optional[NearestRoad]],
) -> ReportPlace:
    """Tên đường + tọa độ để gửi báo cáo; `geocode` trả về đối tượng có `coords` và `confidence` (hoặc None)."""
    clean = (text or "").strip()
    if isinstance(gps, dict) and gps.get("label") == clean and clean:
        road = locate(float(gps["lat"]), float(gps["lon"]))
        if road is not None:
            return ReportPlace(road.road_name, float(gps["lat"]), float(gps["lon"]), SOURCE_GPS, road.distance_m)
    if clean:
        try:
            found = geocode(clean)
        except Exception:
            found = None
        if found is not None and getattr(found, "confidence", None) in EXACT_CONFIDENCE:
            lat, lon = found.coords
            road = locate(float(lat), float(lon))
            if road is not None:
                return ReportPlace(road.road_name, float(lat), float(lon), SOURCE_ADDRESS, road.distance_m)
    return ReportPlace(clean, None, None, SOURCE_NAME_ONLY)


def place_caption(place: ReportPlace) -> str:
    """Câu báo trước cho người dùng biết báo cáo sẽ được gắn vào đâu."""
    if not place.pinned:
        return ("Chưa xác định được đoạn đường cụ thể: báo cáo được lưu để mọi người cùng xem nhưng chưa dùng để "
                "đổi tuyến. Gõ số nhà hoặc bấm Báo tại vị trí của tôi để gắn đúng đoạn.")
    where = "vị trí của bạn" if place.source == SOURCE_GPS else "địa chỉ bạn nhập"
    return (f"Sẽ gắn vào đoạn đường {place.road_name} gần {where} (cách khoảng {place.distance_m:.0f} m). "
            "Tuyến chỉ đổi khi đoạn này có đủ 3 báo cáo giống nhau trong 60 phút.")
