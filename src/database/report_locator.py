"""Tìm đoạn đường gần một tọa độ để gắn báo cáo ngập vào đúng đoạn (phần việc của Lâm).

Form báo ngập trước đây chỉ gửi tên đường, nên mọi báo cáo từ web đều "chưa rõ đoạn" và không bao giờ được tính
vào luật đồng thuận ≥ 3 báo cáo / 60 phút để đổi tuyến. Module này nhận tọa độ (GPS của người dùng hoặc địa chỉ đã
định vị chính xác) và trả về đoạn đường gần nhất trong bán kính 60 m cùng tên đường trong `road_master`, đúng tên
mà `DatabaseManager.find_nearest_report_segment` dùng để so khớp.

Chỉ mục không gian (shapely STRtree) dựng một lần từ bảng `routing_edges` (~46 nghìn đoạn, ~0,5 s) và được dùng lại
cho tới khi file CSDL thay đổi. Chỉ đọc CSDL, không ghi.
"""

from __future__ import annotations

import math
import os
import sqlite3
import threading
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from shapely import STRtree, wkt
from shapely.geometry import Point
from shapely.ops import nearest_points

from src.database.db_manager import DEFAULT_DB_PATH

MAX_REPORT_DISTANCE_M = 60.0  # cùng bán kính với find_nearest_report_segment


@dataclass(frozen=True)
class NearestRoad:
    sub_edge_id: str
    road_name: str
    distance_m: float


class _Index:
    def __init__(self, tree: STRtree, geoms: list, meta: List[Tuple[str, str]]):
        self.tree, self.geoms, self.meta = tree, geoms, meta


_CACHE: Dict[Tuple[str, float], Optional[_Index]] = {}
_LOCK = threading.Lock()


def _distance_m(lat: float, lon: float, other: Point) -> float:
    """Khoảng cách gần đúng (m) giữa (lat, lon) và một điểm (x = lon, y = lat), đủ chính xác ở phạm vi vài trăm mét."""
    dy = (other.y - lat) * 111_320.0
    dx = (other.x - lon) * 111_320.0 * math.cos(math.radians(lat))
    return math.hypot(dx, dy)


def _load_index(db_path: str) -> Optional[_Index]:
    try:
        mtime = os.path.getmtime(db_path)
    except OSError:
        return None
    key = (os.path.abspath(db_path), mtime)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        index: Optional[_Index] = None
        try:
            conn = sqlite3.connect(db_path)
            try:
                rows = conn.execute(
                    "SELECT e.sub_edge_id, r.name, e.geom FROM routing_edges e "
                    "JOIN road_master r ON r.road_id = e.parent_road_id "
                    "WHERE e.geom IS NOT NULL AND r.name IS NOT NULL AND TRIM(r.name) <> ''"
                ).fetchall()
            finally:
                conn.close()
            geoms, meta = [], []
            for sub_edge_id, name, geom in rows:
                try:
                    geoms.append(wkt.loads(geom))
                except Exception:
                    continue
                meta.append((str(sub_edge_id), str(name)))
            if geoms:
                index = _Index(STRtree(geoms), geoms, meta)
        except sqlite3.Error:
            index = None
        _CACHE.clear()  # chỉ giữ chỉ mục của phiên bản CSDL mới nhất
        _CACHE[key] = index
        return index


def nearest_road(
    latitude: float,
    longitude: float,
    db_path: str = DEFAULT_DB_PATH,
    max_distance_m: float = MAX_REPORT_DISTANCE_M,
) -> Optional[NearestRoad]:
    """Đoạn đường có tên gần (lat, lon) nhất, nếu cách không quá `max_distance_m`; ngược lại None."""
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    index = _load_index(db_path)
    if index is None:
        return None
    point = Point(longitude, latitude)
    i = int(index.tree.nearest(point))
    snapped = nearest_points(index.geoms[i], point)[0]
    distance = _distance_m(latitude, longitude, snapped)
    if distance > max_distance_m:
        return None
    sub_edge_id, name = index.meta[i]
    return NearestRoad(sub_edge_id, name, round(distance, 1))
