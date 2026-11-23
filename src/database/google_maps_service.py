"""
src/database/google_maps_service.py
Dịch vụ tích hợp Google Maps Platform (Google Maps API & Google Map Tiles).
Phụ trách bởi: Nguyễn Văn Hải (Data Engineer)

Cung cấp:
1. Google Maps Tiles: Đường bộ (Roadmap), Vệ tinh (Satellite), Lai (Hybrid), Địa hình (Terrain).
2. Google Maps Geocoding API: Định vị tọa độ chính xác theo địa chỉ với bộ nhớ đệm (Cache) và Fallback ngoại tuyến.
3. Google Maps Directions API & Deep Links: Tạo liên kết chỉ đường Google Maps trực tiếp cho người lái xe.
4. Chuẩn hóa nguồn bản đồ 100% Google Maps thay cho OpenStreetMap theo chỉ đạo mới nhất.
"""

import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


class GoogleMapsService:
    """
    Quan ly tich hop du lieu va dich vu Google Maps Platform.
    Tuan thu nghiem ngat Agent.md: Co co che Fallback tat dinh ngoai tuyen, khong bao gio crash khi mat mang.
    """

    # Cac URL lop ban do chuan tu may chu Google Maps Tile Server
    ROADMAP_TILE_URL: str = "https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}"
    SATELLITE_TILE_URL: str = "https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}"
    HYBRID_TILE_URL: str = "https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}"
    TERRAIN_TILE_URL: str = "https://mt1.google.com/vt/lyrs=p&x={x}&y={y}&z={z}"
    TRAFFIC_OVERLAY_URL: str = "https://mt1.google.com/vt/lyrs=m,traffic&x={x}&y={y}&z={z}"

    ATTR_LABEL: str = "Google Maps"

    # Bo nho dem toan cuc (In-Memory Geocode Cache) de tiet kiem quota API
    _geocode_cache: Dict[str, Tuple[float, float]] = {}
    _verified_address_cache: Dict[str, Tuple[float, float]] = {}

    @classmethod
    def get_api_key(cls) -> Optional[str]:
        """Lay Google Maps API Key tu bien moi truong."""
        return os.environ.get("GOOGLE_MAPS_API_KEY")

    @classmethod
    def get_tile_layer(cls, layer_type: str = "roadmap") -> Dict[str, str]:
        """
        Tra ve cau hinh URL va ban quyen cua lop ban do Google Maps tuong ung.
        :param layer_type: 'roadmap', 'satellite', 'hybrid', 'terrain', 'traffic'
        """
        urls = {
            "roadmap": cls.ROADMAP_TILE_URL,
            "satellite": cls.SATELLITE_TILE_URL,
            "hybrid": cls.HYBRID_TILE_URL,
            "terrain": cls.TERRAIN_TILE_URL,
            "traffic": cls.TRAFFIC_OVERLAY_URL,
        }
        tile_url = urls.get(layer_type.lower(), cls.ROADMAP_TILE_URL)
        return {
            "tiles": tile_url,
            "attr": cls.ATTR_LABEL,
            "layer_name": f"Google Maps {layer_type.capitalize()}",
        }

    @classmethod
    def geocode(
        cls,
        address: str,
        api_key: Optional[str] = None,
        timeout_seconds: float = 3.0,
        use_fallback: bool = True,
    ) -> Optional[Tuple[float, float]]:
        """
        Dinh vi toa do GPS (lat, lon) tu dia chi bang Google Maps Geocoding API.
        Neu khong co API key hoac mat mang, tu dong chuyen sang Bo dinh vi ngoai tuyen (Offline Fallback).
        """
        if not address or not address.strip():
            return None

        clean_addr = address.strip()
        norm_key = clean_addr.lower()

        # 1. Kiem tra cache trong RAM
        if norm_key in cls._geocode_cache:
            return cls._geocode_cache[norm_key]

        key = api_key or cls.get_api_key()

        # 2. Goi Google Maps Geocoding API neu co Key
        if key:
            try:
                # Gioi han vung tim kiem o khu vuc TP.HCM (Quận 7, Quận 8, Nhà Bè)
                encoded_addr = urllib.parse.quote(f"{clean_addr}, TP. Hồ Chí Minh, Việt Nam")
                bounds_param = "10.60,106.60|10.82,106.78"  # BBox TP.HCM
                url = (
                    f"https://maps.googleapis.com/maps/api/geocode/json?"
                    f"address={encoded_addr}&region=vn&bounds={bounds_param}&key={key}"
                )

                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "FloodAware-Assistant/1.0 (GoogleMapsService)"}
                )
                with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        if data.get("status") == "OK" and data.get("results"):
                            loc = data["results"][0]["geometry"]["location"]
                            lat, lon = round(float(loc["lat"]), 6), round(float(loc["lng"]), 6)
                            cls._geocode_cache[norm_key] = (lat, lon)
                            return (lat, lon)
            except Exception:
                # Khong bao gio crash neu Google Maps API het quota hoac timeout
                pass

        # 3. Fallback tat dinh ngoai tuyen (POI Offline + SQLite 8,620 con duong)
        if use_fallback:
            try:
                from src.deterministic.spatial_utils import SpatialService
                coords = SpatialService.geocode_offline(clean_addr)
                if coords:
                    cls._geocode_cache[norm_key] = coords
                    return coords
            except Exception:
                pass

        return None

    @classmethod
    def geocode_verified_house_number(
        cls, address: str, api_key: Optional[str] = None, timeout_seconds: float = 3.0
    ) -> Optional[Tuple[float, float]]:
        """Return a Google rooftop point only when the requested house number matches."""
        number_match = re.match(r"^\s*(\d+[A-Za-z]?)\s+", address.strip())
        key = api_key or cls.get_api_key()
        if not number_match or not key:
            return None
        def plain_road(value: str) -> str:
            value = "".join(char for char in unicodedata.normalize("NFD", value.casefold())
                            if unicodedata.category(char) != "Mn").replace("đ", "d")
            value = re.sub(r"^\s*duong\s+", "", value)
            return " ".join(re.findall(r"[a-z0-9]+", value))
        requested_road = plain_road(address[number_match.end():].split(",", 1)[0])
        cache_key = address.strip().casefold()
        if cache_key in cls._verified_address_cache:
            return cls._verified_address_cache[cache_key]
        params = urllib.parse.urlencode({
            "address": f"{address.strip()}, TP. Hồ Chí Minh, Việt Nam",
            "region": "vn", "key": key,
        })
        request = urllib.request.Request(
            f"https://maps.googleapis.com/maps/api/geocode/json?{params}",
            headers={"User-Agent": "FloodAware-Assistant/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("status") != "OK":
                return None
            for result in payload.get("results", []):
                if result.get("partial_match") or result.get("geometry", {}).get("location_type") != "ROOFTOP":
                    continue
                numbers = [part.get("long_name", "") for part in result.get("address_components", [])
                           if "street_number" in part.get("types", [])]
                if number_match.group(1).casefold() not in [part.casefold() for part in numbers]:
                    continue
                routes = [part.get("long_name", "") for part in result.get("address_components", [])
                          if "route" in part.get("types", [])]
                if not requested_road or requested_road not in [plain_road(route) for route in routes]:
                    continue
                location = result["geometry"]["location"]
                coords = (float(location["lat"]), float(location["lng"]))
                if 10.64 <= coords[0] <= 10.77 and 106.61 <= coords[1] <= 106.77:
                    cls._verified_address_cache[cache_key] = coords
                    return coords
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    @classmethod
    def generate_directions_url(
        cls,
        origin_coords: Tuple[float, float],
        dest_coords: Tuple[float, float],
        waypoints: Optional[List[Tuple[float, float]]] = None,
        travel_mode: str = "driving",
    ) -> str:
        """
        Tao duong dan mo Google Maps Navigation truc tiep (Deep Link)
        de nguoi dung mo tren dien thoai / trinh duyet dieu huong theo tuyen tranh ngap.
        """
        orig_str = f"{origin_coords[0]:.6f},{origin_coords[1]:.6f}"
        dest_str = f"{dest_coords[0]:.6f},{dest_coords[1]:.6f}"

        base_url = "https://www.google.com/maps/dir/?api=1"
        params = [
            f"origin={orig_str}",
            f"destination={dest_str}",
            f"travelmode={travel_mode}",
        ]

        if waypoints and len(waypoints) > 0:
            # Lay toi da 3 diem trung gian tieu bieu de Google Maps ep lo trinh theo duong an toan
            step = max(1, len(waypoints) // 4)
            sample_wps = waypoints[step::step][:3]
            wp_str = "|".join(f"{lat:.6f},{lon:.6f}" for lat, lon in sample_wps)
            if wp_str:
                params.append(f"waypoints={urllib.parse.quote(wp_str)}")

        return f"{base_url}&{'&'.join(params)}"

    @classmethod
    def get_google_directions(
        cls,
        origin: Tuple[float, float],
        destination: Tuple[float, float],
        api_key: Optional[str] = None,
        timeout_seconds: float = 4.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Goi Google Maps Directions API de lay lo trinh tieu chuan cua Google lam moc doi chieu
        so sanh voi Tuyến đường Tránh ngập (P_safe) cua de tai.
        """
        key = api_key or cls.get_api_key()
        if not key:
            return None

        try:
            orig_str = f"{origin[0]:.6f},{origin[1]:.6f}"
            dest_str = f"{destination[0]:.6f},{destination[1]:.6f}"
            url = (
                f"https://maps.googleapis.com/maps/api/directions/json?"
                f"origin={orig_str}&destination={dest_str}&mode=driving&key={key}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "FloodAware-Assistant/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("status") == "OK" and data.get("routes"):
                        route = data["routes"][0]
                        leg = route["legs"][0]
                        return {
                            "summary": route.get("summary", "Google Maps Route"),
                            "total_distance_m": float(leg["distance"]["value"]),
                            "duration_seconds": float(leg["duration"]["value"]),
                            "duration_text": leg["duration"]["text"],
                            "provider": "Google Maps Platform Directions API",
                        }
        except Exception:
            pass

        return None

