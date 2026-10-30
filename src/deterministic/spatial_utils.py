"""
src/deterministic/spatial_utils.py
Dinh vi dia danh (Geocoding) va tinh toan khong gian tren ban do OpenStreetMap.
Hoat dong 100% offline, ho tro tieng Viet co dau hoac khong dau.
"""

import math
import unicodedata
from typing import Tuple, Optional, Dict

def strip_vietnamese_accents(text: str) -> str:
    """Xoa dau tieng Viet de tim kiem linh hoat."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.lower().strip()

# Danh muc dia danh thuc te tai Quan 7, Quan 8, Nha Be (Khong dau de tim kiem)
POI_COORDINATES: Dict[str, Tuple[float, float]] = {
    # Quan 7, Quan 8, Nha Be (Trong vung ho tro Bounding Box)
    "lotte mart q7": (10.7420, 106.7012),
    "lotte mart": (10.7420, 106.7012),
    "lotte quan 7": (10.7420, 106.7012),
    "lotte": (10.7420, 106.7012),
    "dai hoc ton duc thang": (10.7325, 106.6992),
    "dh ton duc thang": (10.7325, 106.6992),
    "ton duc thang": (10.7325, 106.6992),
    "tdtu": (10.7325, 106.6992),
    "dai hoc rmit": (10.7295, 106.6945),
    "dh rmit": (10.7295, 106.6945),
    "rmit": (10.7295, 106.6945),
    "cau kenh te": (10.7485, 106.7018),
    "chan cau kenh te": (10.7485, 106.7018),
    "kenh te": (10.7485, 106.7018),
    "crescent mall": (10.7290, 106.7215),
    "phu my hung": (10.7290, 106.7215),
    "nguyen thi thap": (10.7425, 106.6960),
    "le van luong": (10.7350, 106.6958),
    "nguyen huu tho": (10.7380, 106.7010),
    "nguyen van linh": (10.7310, 106.7005),
    "huynh tan phat": (10.7395, 106.7280),
    "tran xuan soan": (10.7510, 106.7015),
    "kdc him lam": (10.7445, 106.7015),
    "him lam": (10.7445, 106.7015),
    "cau rach dia": (10.7280, 106.6955),
    "rach dia": (10.7280, 106.6955),
    "vivo city": (10.7298, 106.7032),
    "sc vivocity": (10.7298, 106.7032),
    # Dia danh ngoai vung ho tro (dung de kiem thu nhanh REFUSE Out-of-Bounds)
    "ho guom": (21.0285, 105.8542),
    "ha noi": (21.0285, 105.8542),
    "cho ben thanh": (10.7725, 106.6980),
    "ben thanh": (10.7725, 106.6980),
    "quan 1": (10.7756, 106.7019),
    "pho di bo nguyen hue": (10.7744, 106.7035),
    "san bay tan son nhat": (10.8185, 106.6588),
    "tan son nhat": (10.8185, 106.6588),
    "thu duc": (10.8494, 106.7537),
}


class SpatialService:
    """Cung cap cac tien ich dinh vi va tinh toan khong gian."""

    @staticmethod
    def geocode(location_name: Optional[str]) -> Optional[Tuple[float, float]]:
        """
        Chuyen ten dia danh tieng Viet (co dau hoac khong dau) thanh toa do (lat, lon).
        """
        if not location_name:
            return None
        
        normalized = strip_vietnamese_accents(location_name)
        
        # 1. Tim kiem khop truc tiep
        if normalized in POI_COORDINATES:
            return POI_COORDINATES[normalized]
        
        # 2. Tim kiem chuoi con (Substring match)
        for poi_name, coords in POI_COORDINATES.items():
            if poi_name in normalized or normalized in poi_name:
                return coords
                
        return None

    @staticmethod
    def haversine_distance_m(coord1: Tuple[float, float], coord2: Tuple[float, float]) -> float:
        """
        Tinh khoang cach giua 2 diem GPS theo duong chim bay (cong thuc Haversine).
        Don vi: met.
        """
        if not coord1 or not coord2:
            return float("inf")

        lat1, lon1 = coord1
        lat2, lon2 = coord2
        R = 6371000  # Ban kinh Trai Dat (met)

        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)

        a = math.sin(delta_phi / 2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2)**2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

        return R * c
