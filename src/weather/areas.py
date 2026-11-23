"""Khu vực cho trang Dự báo thời tiết.

Từ 2025, TP.HCM bỏ cấp quận/huyện và sắp xếp lại phường/xã:
- Quận 7 cũ → 4 phường: Tân Thuận, Phú Thuận, Tân Mỹ, Tân Hưng.
- Quận 8 cũ → phường Chánh Hưng, Phú Định, Bình Đông (cùng một phần của Bình Phú, Bình Hưng, Tân Nhựt).
- Huyện Nhà Bè cũ → xã Nhà Bè và xã Hiệp Phước.
Danh sách giữ tên quận/huyện cũ làm nhóm vì người dùng vẫn quen gọi như vậy. Tọa độ là điểm giữa gần đúng
của khu dân cư chính; mô hình dự báo có ô lưới cỡ 9–28 km nên hai phường kề nhau có thể cho cùng số liệu.
"""

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Area:
    key: str
    group: str
    name: str
    note: str
    latitude: float
    longitude: float

    @property
    def label(self) -> str:
        return f"{self.group} · {self.name}"


AREAS: List[Area] = [
    Area("q7", "Quận 7 (cũ)", "Toàn khu", "Trung tâm Quận 7 cũ", 10.7375, 106.7215),
    Area("tan_hung", "Quận 7 (cũ)", "P. Tân Hưng", "Tân Phong, Tân Quy, Tân Kiểng, Tân Hưng cũ", 10.7445, 106.7040),
    Area("tan_my", "Quận 7 (cũ)", "P. Tân Mỹ", "Tân Phú, một phần Phú Mỹ cũ (Phú Mỹ Hưng)", 10.7290, 106.7185),
    Area("tan_thuan", "Quận 7 (cũ)", "P. Tân Thuận", "Tân Thuận Đông, Tân Thuận Tây, Bình Thuận cũ", 10.7525, 106.7290),
    Area("phu_thuan", "Quận 7 (cũ)", "P. Phú Thuận", "Phú Thuận, một phần Phú Mỹ cũ", 10.7330, 106.7410),
    Area("q8", "Quận 8 (cũ)", "Toàn khu", "Trung tâm Quận 8 cũ", 10.7240, 106.6286),
    Area("chanh_hung", "Quận 8 (cũ)", "P. Chánh Hưng", "Phường 4, Rạch Ông, Hưng Phú, một phần Phường 5 cũ", 10.7470, 106.6830),
    Area("binh_dong", "Quận 8 (cũ)", "P. Bình Đông", "Phường 6, một phần Phường 5 và 7, An Phú Tây cũ", 10.7310, 106.6480),
    Area("phu_dinh", "Quận 8 (cũ)", "P. Phú Định", "Phường 14, 15, Xóm Củi, một phần Phường 16 cũ", 10.7400, 106.6420),
    Area("nha_be", "Nhà Bè (cũ)", "Xã Nhà Bè", "Thị trấn Nhà Bè, Phú Xuân, Phước Kiển, Phước Lộc cũ", 10.6950, 106.7400),
    Area("hiep_phuoc", "Nhà Bè (cũ)", "Xã Hiệp Phước", "Hiệp Phước, Nhơn Đức, Long Thới cũ", 10.6230, 106.7550),
]

AREAS_BY_KEY: Dict[str, Area] = {a.key: a for a in AREAS}
DEFAULT_AREA_KEY = "q7"
