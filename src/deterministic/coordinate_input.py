"""Nhận tọa độ GPS viết dạng chữ ("10.72950, 106.72100") làm điểm đi/đến.

Dùng cho nút "Vị trí của tôi" (trình duyệt trả về vĩ độ, kinh độ) và cho người dùng dán tọa độ vào ô nhập.
Hàm thuần, tất định, không gọi mạng.
"""

from __future__ import annotations

import re
from typing import Optional, Tuple

# Hai số thập phân cách nhau bởi dấu phẩy hoặc chấm phẩy, mỗi số có ít nhất 3 chữ số sau dấu chấm.
# Yêu cầu 3 chữ số thập phân để không nhầm với địa chỉ kiểu "12.5, Quận 7".
_COORD_RE = re.compile(r"(?<![\d.])(-?\d{1,3}\.\d{3,})\s*[,;]\s*(-?\d{1,3}\.\d{3,})(?![\d.])")

MY_LOCATION_PREFIX = "Vị trí của tôi"


def parse_coordinates(text: Optional[str]) -> Optional[Tuple[float, float]]:
    """Trả về (vĩ độ, kinh độ) nếu chuỗi chứa một cặp tọa độ hợp lệ, ngược lại None."""
    if not text:
        return None
    match = _COORD_RE.search(text)
    if match is None:
        return None
    lat, lon = float(match.group(1)), float(match.group(2))
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def format_my_location(lat: float, lon: float) -> str:
    """Nhãn điền vào ô nhập: 5 chữ số thập phân (khoảng 1 m) đủ để định tuyến và đọc lại được."""
    return f"{MY_LOCATION_PREFIX} ({lat:.5f}, {lon:.5f})"
