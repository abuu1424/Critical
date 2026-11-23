"""Bộ 8 Web Tools tất định thống nhất cho FloodAware Web Master Agent.

Tất cả công cụ đều đọc/tính toán trực tiếp từ hệ thống tất định (Dijkstra, Shapely, SQLite,
Open-Meteo/MET Norway, 20 điểm ngập lịch sử 2022–2026, kho tri thức Web) — KHÔNG dùng LLM để bịa số liệu.
"""

from __future__ import annotations

import html
import os
import re
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.flood_history_service import FloodHistoryRecord, FloodHistoryService
from src.ai.guardrails import detect_prompt_injection, normalize_for_security
from src.ai.web_knowledge import (
    get_provenance_summary,
    match_weather_ward_area,
    query_web_knowledge,
)
from src.deterministic.spatial_utils import POI_COORDINATES, SpatialService
from src.schemas.pipeline_schemas import RainLevel, VehicleType
from src.weather.areas import AREAS_BY_KEY, Area
from src.weather.forecast_service import WeatherUnavailable, get_forecast, rain_level_from_rate

CANONICAL_TOOL_NAMES = (
    "tool_web_knowledge_and_stats",
    "tool_community_reports",
    "tool_compare_vehicles",
    "tool_weather_forecast",
    "tool_geocode_and_places",
    "tool_tide_schedule",
    "tool_flood_history_media",
    "tool_route_search",
    "tool_live_web_search",
)

TOOL_ALIASES: Dict[str, str] = {
    "geocode_place": "tool_geocode_and_places",
    "get_live_weather": "tool_weather_forecast",
    "get_tide_info": "tool_tide_schedule",
    "get_flood_history": "tool_flood_history_media",
    "get_domain_knowledge": "tool_web_knowledge_and_stats",
    "search_web_news": "tool_live_web_search",
}

_TRUSTED_PRESS_DOMAINS = (
    "vnexpress.net",
    "tuoitre.vn",
    "thanhnien.vn",
    "dantri.com.vn",
    "laodong.vn",
    "nld.com.vn",
    "sggp.org.vn",
    "vietnamplus.vn",
    "vov.vn",
    "vovgiaothong.vn",
    "thoatnuocdothi.com.vn",
    "hochiminhcity.gov.vn",
    "kttvnb.org.vn",
)
_TRUSTED_PUBLISHER_HINTS = (
    "vnexpress", "tuổi trẻ", "tuoi tre", "thanh niên", "thanh nien",
    "dân trí", "dan tri", "lao động", "lao dong", "người lao động",
    "sài gòn giải phóng", "vietnamplus", "vov", "thoát nước", "đài khí tượng",
)
_LIVE_NEWS_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_LIVE_NEWS_TTL_S = 1200.0
_PLACE_DISPLAY_ALIASES: Dict[str, str] = {
    "rmit": "ĐH RMIT",
    "dh rmit": "ĐH RMIT",
    "dai hoc rmit": "ĐH RMIT",
    "cau kenh te": "Cầu Kênh Tẻ",
    "lotte": "Lotte Mart Quận 7",
    "lotte q7": "Lotte Mart Quận 7",
    "lotte mart": "Lotte Mart Quận 7",
    "lotte mart q7": "Lotte Mart Quận 7",
    "dh tdt": "ĐH Tôn Đức Thắng",
    "tdt": "ĐH Tôn Đức Thắng",
    "tdtu": "ĐH Tôn Đức Thắng",
    "ton duc thang": "ĐH Tôn Đức Thắng",
    "crescent mall": "Crescent Mall",
    "sc vivocity": "SC VivoCity",
    "vivocity": "SC VivoCity",
    "kdc trung son": "KDC Trung Sơn",
    "kdc him lam": "KDC Him Lam",
    "ben xe quan 8": "Bến xe Quận 8",
}

_VEHICLE_INFO: Dict[VehicleType, Tuple[str, int]] = {
    VehicleType.SCOOTER: ("Xe tay ga", 15),
    VehicleType.MOTORBIKE: ("Xe số", 25),
    VehicleType.CAR: ("Ô tô", 45),
}

_CLOCK_TIME_RE = re.compile(r"\b(\d{1,2})\s*(?:h|gio|:)\s*(\d{0,2})\b")
_FROM_TO_COMPARE_RE = re.compile(
    r"\btu\s+(?P<orig>.+?)\s+(?:den|toi|ve|sang)\s+(?P<dest>.+?)"
    r"(?:\s+(?:bang|voi|di|nhu the nao|the nao|ra sao|khac gi|khac nhau|luc|vao|duoc khong)\b|\?|,|$)"
)
_DEST_TRAILING_STOP_RE = re.compile(
    r"\s+(?:bang|voi|di|xe tay ga|xe ga|xe so|o to|vs|hay|hoac|va|luc|vao|khi)\b"
)

_ACCENTED_PLACE_DISPLAY: Dict[str, str] = {}
for _loc in StaticFallbackExtractor.KNOWN_LOCATIONS:
    _norm_loc = normalize_for_security(_loc)
    if _norm_loc and _norm_loc not in _ACCENTED_PLACE_DISPLAY:
        _ACCENTED_PLACE_DISPLAY[_norm_loc] = _loc

_OUT_OF_SCOPE_KEYS = {
    "ho guom", "ha noi", "cho ben thanh", "ben thanh", "quan 1",
    "pho di bo nguyen hue", "san bay tan son nhat", "tan son nhat", "thu duc",
}
_DISTRICT_ONLY_KEYS = {"quan 7", "quan 8", "nha be"}
_SORTED_IN_SCOPE_POIS: List[Tuple[str, Tuple[float, float]]] = sorted(
    (
        (name, coords)
        for name, coords in POI_COORDINATES.items()
        if name not in _OUT_OF_SCOPE_KEYS and name not in _DISTRICT_ONLY_KEYS
    ),
    key=lambda item: len(item[0]),
    reverse=True,
)
_PLACE_PHRASE_RE = re.compile(
    r"\b(?:tai|o|gan|khu vuc|doan|qua|tren)\s+(?P<place>(?:duong|dai lo|cau|cho|kdc|hem|benh vien|bv|dh|dai hoc)?\s*[a-z0-9\s]{3,45})"
)
_ROAD_PHRASE_RE = re.compile(
    r"\b(?P<place>(?:duong|dai lo|cau|cho|kdc|ben|hem)\s+[a-z0-9\s]{3,40})"
)
_PLACE_TAIL_SPLIT_RE = re.compile(
    r"\s+(?:hien tai|hom nay|bay gio|luc nay|chieu nay|sang nay|toi nay|"
    r"co mua|mua|co ngap|ngap|thoi tiet|du bao|ra sao|the nao|ntn|on khong|di duoc|"
    r"khong|ko|k|vay|nhi|nhe|a)\b"
)
_PRONOUN_REF_RE = re.compile(r"\b(?:o do|cho do|duong do|khu do|noi do|tuyen do)\b")
_NON_PLACE_QUESTION_CANDIDATES = {
    "duong nao", "tuyen nao", "tuyen duong", "tuyen duong nao",
    "nhung duong nao", "nhung tuyen duong nao", "cho nao", "noi nao",
    "khu nao", "khu vuc nao", "doan nao", "doan duong nao", "duong gi", "cau nao",
}


def in_south_saigon_bbox(coords: Tuple[float, float]) -> bool:
    """Kiểm tra tọa độ nằm trong vùng hỗ trợ Nam Sài Gòn (Q7, Q8, Nhà Bè)."""
    lat, lon = coords
    return 10.60 <= lat <= 10.77 and 106.60 <= lon <= 106.78


def can_query_db(db_manager: Optional[Any]) -> bool:
    """Chỉ truy vấn SQLite khi an toàn (ngoài pytest hoặc DB tạm/mock trong test)."""
    if db_manager is None:
        return False
    db_path = getattr(db_manager, "db_path", None)
    if db_path is None:
        return True
    if os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
        return True
    try:
        resolved = Path(str(db_path)).resolve()
        tmp_root = Path(tempfile.gettempdir()).resolve()
        return resolved.is_relative_to(tmp_root)
    except Exception:
        return False


def extract_clock_time(raw_query: str) -> Optional[Tuple[int, int]]:
    """Trích xuất giờ/phút từ câu hỏi tiếng Việt (VD: '17h30', '18 giờ', '6:15')."""
    norm = normalize_for_security(raw_query)
    match = _CLOCK_TIME_RE.search(norm)
    if not match:
        return None
    hour = int(match.group(1))
    minute_raw = match.group(2)
    minute = int(minute_raw) if minute_raw else 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def extract_route_metrics(comp: Any) -> Dict[str, Any]:
    """Đọc an toàn các chỉ số định tuyến từ ComputationResult hoặc SimpleNamespace test stub."""
    short_p = comp.shortest_path
    safe_p = comp.flood_aware_path
    short_len = float(getattr(short_p, "total_length_m", 0.0) or 0.0)
    safe_len = float(getattr(safe_p, "total_length_m", 0.0) or 0.0)
    detour_m = float(getattr(comp, "distance_overhead_m", max(0.0, safe_len - short_len)) or 0.0)
    detour_pct_raw = getattr(comp, "distance_overhead_percent", None)
    detour_pct = float(detour_pct_raw) if detour_pct_raw is not None else (
        (detour_m / short_len * 100.0) if short_len > 0 else 0.0
    )
    short_risk = float(getattr(short_p, "average_risk_score", 0.0) or 0.0)
    safe_risk = float(getattr(safe_p, "average_risk_score", 0.0) or 0.0)
    risk_red_raw = getattr(comp, "risk_reduction_percent", None)
    risk_red_pct = float(risk_red_raw) if risk_red_raw is not None else (
        ((short_risk - safe_risk) / short_risk * 100.0) if short_risk > 0 else 0.0
    )
    status_val = getattr(getattr(comp, "route_status", None), "value", getattr(comp, "route_status", "unverified"))
    return {
        "short_p": short_p,
        "safe_p": safe_p,
        "short_len": short_len,
        "safe_len": safe_len,
        "detour_m": detour_m,
        "detour_pct": detour_pct,
        "short_risk": short_risk,
        "safe_risk": safe_risk,
        "risk_red_pct": risk_red_pct,
        "status_val": status_val,
    }


def extract_in_scope_place_standalone(
    raw_query: str,
    *,
    recent_history: Optional[List[Dict[str, str]]] = None,
    prior_trace: Optional[Any] = None,
) -> Optional[Tuple[str, Tuple[float, float]]]:
    """Tìm tên đường hoặc địa danh cụ thể trong Q7/Q8/Nhà Bè kèm tọa độ GPS."""
    norm = normalize_for_security(raw_query)
    if not norm:
        return None

    for out_key in _OUT_OF_SCOPE_KEYS:
        if re.search(rf"\b{re.escape(out_key)}\b", norm):
            return None

    for name, coords in _SORTED_IN_SCOPE_POIS:
        if re.search(rf"\b{re.escape(name)}\b", norm) and in_south_saigon_bbox(coords):
            display = _ACCENTED_PLACE_DISPLAY.get(name)
            if not display:
                display = name.title()
                if display.startswith("Dai Lo "):
                    display = "Đại lộ " + display[7:]
            if (
                any(w in name for w in ("nguyen ", "huynh ", "tran ", "le ", "pham ", "ta ", "duong ba ", "lam ", "dao ", "cao ", "hung ", "tung "))
                and not display.lower().startswith(("đường ", "đại lộ ", "duong ", "dai lo "))
            ):
                display = "Đường " + display
            return display, coords

    for pat in (_ROAD_PHRASE_RE, _PLACE_PHRASE_RE):
        for match in pat.finditer(norm):
            cand = _PLACE_TAIL_SPLIT_RE.split(match.group("place"), maxsplit=1)[0].strip()
            if (
                len(cand) < 4
                or cand in _DISTRICT_ONLY_KEYS
                or cand in _NON_PLACE_QUESTION_CANDIDATES
                or cand.endswith((" nao", " gi"))
            ):
                continue
            coords = SpatialService.geocode_offline(cand)
            if coords is not None and in_south_saigon_bbox(coords):
                return cand.title(), coords

    if _PRONOUN_REF_RE.search(norm):
        if recent_history:
            for turn in reversed(recent_history):
                content = str(turn.get("content", ""))
                found = extract_in_scope_place_standalone(content)
                if found is not None:
                    return found
        if prior_trace is not None and getattr(prior_trace, "intent", None) is not None:
            for ep in (getattr(prior_trace.intent, "destination", None), getattr(prior_trace.intent, "origin", None)):
                if ep:
                    coords = SpatialService.geocode_offline(ep)
                    if coords is not None and in_south_saigon_bbox(coords):
                        return ep, coords
    return None


def _restore_accented_place_name(raw_span: str) -> str:
    """Khôi phục tên địa điểm tiếng Việt có dấu từ chuỗi đã chuẩn hóa."""
    norm = normalize_for_security(raw_span)
    if norm in _PLACE_DISPLAY_ALIASES:
        return _PLACE_DISPLAY_ALIASES[norm]
    if norm in _ACCENTED_PLACE_DISPLAY:
        return _ACCENTED_PLACE_DISPLAY[norm]
    for candidate_key, display_val in _ACCENTED_PLACE_DISPLAY.items():
        if len(norm) >= 4 and (norm == candidate_key or candidate_key.endswith(f" {norm}")):
            return display_val
    return raw_span.strip().title()


def _extract_origin_dest_pair(
    raw_query: str,
    *,
    prior_trace: Optional[Any] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Trích xuất cặp Điểm đi -> Điểm đến từ câu hỏi hoặc lộ trình đang mở."""
    norm = normalize_for_security(raw_query)
    if norm:
        m = _FROM_TO_COMPARE_RE.search(norm)
        if m:
            orig = m.group("orig").strip(" ,.?")
            dest_raw = m.group("dest").strip(" ,.?")
            dest = _DEST_TRAILING_STOP_RE.split(dest_raw, maxsplit=1)[0].strip(" ,.?")
            if len(orig) >= 2 and len(dest) >= 2:
                return _restore_accented_place_name(orig), _restore_accented_place_name(dest)

    if prior_trace is not None and getattr(prior_trace, "intent", None) is not None:
        intent = prior_trace.intent
        o = getattr(intent, "origin", None)
        d = getattr(intent, "destination", None)
        if o and d:
            return str(o), str(d)
    return None, None


class WebMasterToolkit:
    """Bộ 8 Web Tools chuyên biệt cho FloodAware Web Master Agent."""

    def __init__(self, flood_service: Optional[FloodHistoryService] = None) -> None:
        self.flood_service = flood_service or FloodHistoryService()

    def tool_web_knowledge_and_stats(
        self,
        raw_query: str,
        *,
        db_manager: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Tool 8: Đọc cấu trúc 4 Tab, thuật toán, 6 lập luận CT, provenance.json & thống kê CSDL."""
        payload = query_web_knowledge(raw_query)
        payload["historical_hotspot_stats"] = self.flood_service.get_summary_stats()

        if can_query_db(db_manager) and hasattr(db_manager, "get_db_stats"):
            try:
                stats = db_manager.get_db_stats()
                if isinstance(stats, dict):
                    payload["database_stats"] = stats
            except Exception:
                payload["database_stats_note"] = "Chưa truy xuất được thống kê bảng SQLite tại thời điểm này."
        return payload

    def tool_community_reports(
        self,
        raw_query: str = "",
        *,
        db_manager: Optional[Any] = None,
        limit: int = 8,
    ) -> Dict[str, Any]:
        """Tool 7: Đọc trực tiếp bảng user_feedback & thông tin cơ chế EWMA α=0.35 (đồng thuận ≥ 3)."""
        ewma_rule = {
            "ewma_alpha": 0.35,
            "consensus_reports_required": 3,
            "consensus_window_minutes": 60,
            "levels_cm": {"dry": 0, "shallow": 20, "deep": 55},
        }
        if not can_query_db(db_manager) or not hasattr(db_manager, "get_recent_user_feedback"):
            return {
                "status": "db_unavailable",
                "reports": [],
                "total_returned": 0,
                "ewma_consensus_rule": ewma_rule,
                "note": "Chưa thể đọc bảng user_feedback trong ngữ cảnh ngoại tuyến/cách ly hiện tại.",
            }

        status_labels = {
            "deep": "Ngập sâu",
            "shallow": "Ngập nhẹ",
            "dry": "Khô ráo",
        }
        try:
            raw_rows = db_manager.get_recent_user_feedback(limit=limit) or []
            norm_q = normalize_for_security(raw_query)
            formatted: List[Dict[str, Any]] = []
            for row in raw_rows:
                code = str(row.get("reported_status") or "shallow").lower()
                road_label = str(row.get("road_name") or row.get("edge_sub_id") or "Đoạn đường chưa xác định")
                depth_val = row.get("water_depth_cm")
                formatted.append(
                    {
                        "feedback_id": row.get("feedback_id"),
                        "road_or_segment": road_label,
                        "edge_sub_id": row.get("edge_sub_id"),
                        "reported_status": code,
                        "status_label_vn": status_labels.get(code, code),
                        "water_depth_cm": float(depth_val) if depth_val is not None else None,
                        "timestamp": row.get("timestamp") or row.get("created_at"),
                    }
                )

            matched = [
                r for r in formatted
                if norm_q and normalize_for_security(r["road_or_segment"]) in norm_q
            ]
            summary = None
            if hasattr(db_manager, "get_user_feedback_summary"):
                try:
                    summary = db_manager.get_user_feedback_summary()
                except Exception:
                    summary = None

            return {
                "status": "live_db" if formatted else "empty_db",
                "total_returned": len(formatted),
                "reports": formatted,
                "matched_query_reports": matched,
                "summary": summary,
                "ewma_consensus_rule": ewma_rule,
            }
        except Exception:
            return {
                "status": "error",
                "reports": [],
                "total_returned": 0,
                "ewma_consensus_rule": ewma_rule,
                "note": "Lỗi đọc nhật ký phản hồi cộng đồng từ SQLite.",
            }

    def tool_compare_vehicles(
        self,
        raw_query: str,
        *,
        orchestrator: Optional[Any] = None,
        origin: Optional[str] = None,
        destination: Optional[str] = None,
        rain_level: Optional[RainLevel] = None,
        tide_level: Optional[float] = None,
        prior_trace: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Tool 2: So sánh tuyến & ngưỡng lội nước cho 3 loại xe (Xe tay ga 15cm, Xe số 25cm, Ô tô 45cm)."""
        if not origin or not destination:
            ext_orig, ext_dest = _extract_origin_dest_pair(raw_query, prior_trace=prior_trace)
            origin = origin or ext_orig
            destination = destination or ext_dest

        eff_rain = rain_level
        if eff_rain is None and prior_trace is not None and getattr(prior_trace, "intent", None) is not None:
            eff_rain = getattr(prior_trace.intent, "rain_level", None)
        if eff_rain is None:
            norm = normalize_for_security(raw_query)
            if "mua to" in norm or "mua lon" in norm:
                eff_rain = RainLevel.HEAVY
            elif "mua nho" in norm or "mua nhe" in norm:
                eff_rain = RainLevel.LIGHT
            elif "khong mua" in norm or "kho rao" in norm:
                eff_rain = RainLevel.NONE
            else:
                eff_rain = RainLevel.MEDIUM

        static_specs = [
            {"vehicle_type": "scooter", "label": "Xe tay ga", "safe_clearance_cm": 15, "guidance": "Dễ tắt máy ở đoạn ngập > 15 cm; ưu tiên tránh các rốn ngập triều."},
            {"vehicle_type": "motorbike", "label": "Xe số", "safe_clearance_cm": 25, "guidance": "Chịu ngập tốt hơn xe tay ga đến ~25 cm nếu giữ đều ga."},
            {"vehicle_type": "car", "label": "Ô tô", "safe_clearance_cm": 45, "guidance": "Ngưỡng mô hình đến 45 cm; ít phải đi vòng nhất trong điều kiện mưa vừa."},
        ]

        orig_coords = dest_coords = None
        if origin and destination:
            spatial = getattr(orchestrator, "spatial", None) if orchestrator is not None else None
            try:
                orig_coords = spatial.resolve_coordinates(origin) if spatial is not None else SpatialService.geocode_offline(origin)
            except Exception:
                orig_coords = SpatialService.geocode_offline(origin)
            try:
                dest_coords = spatial.resolve_coordinates(destination) if spatial is not None else SpatialService.geocode_offline(destination)
            except Exception:
                dest_coords = SpatialService.geocode_offline(destination)

        pathfinder = getattr(orchestrator, "pathfinder", None) if orchestrator is not None else None
        comparisons: List[Dict[str, Any]] = []
        if (
            orig_coords is not None
            and dest_coords is not None
            and in_south_saigon_bbox(orig_coords)
            and in_south_saigon_bbox(dest_coords)
            and pathfinder is not None
            and hasattr(pathfinder, "compute_routes")
        ):
            for vt in (VehicleType.SCOOTER, VehicleType.MOTORBIKE, VehicleType.CAR):
                v_label, v_cm = _VEHICLE_INFO[vt]
                try:
                    comp = pathfinder.compute_routes(
                        orig_coords,
                        dest_coords,
                        rain_level=eff_rain,
                        vehicle_type=vt,
                        tide_level=tide_level,
                    )
                    m = extract_route_metrics(comp)
                    safe_p = m["safe_p"]
                    comparisons.append(
                        {
                            "vehicle_type": vt.value,
                            "vehicle_label": v_label,
                            "safe_clearance_cm": v_cm,
                            "shortest_length_m": round(m["short_len"], 1),
                            "safe_length_m": round(m["safe_len"], 1),
                            "detour_m": round(m["detour_m"], 1),
                            "detour_percent": round(m["detour_pct"], 1),
                            "risk_reduction_percent": round(m["risk_red_pct"], 1),
                            "route_status": m["status_val"],
                            "recommended_steps": (getattr(safe_p, "turn_by_turn_steps", None) or [])[:4],
                        }
                    )
                except Exception as exc:
                    comparisons.append(
                        {
                            "vehicle_type": vt.value,
                            "vehicle_label": v_label,
                            "safe_clearance_cm": v_cm,
                            "error": str(exc),
                        }
                    )

        return {
            "status": "computed_3_vehicles" if comparisons else "clearance_reference_only",
            "origin": origin,
            "destination": destination,
            "rain_level": eff_rain.value,
            "tide_level_m": tide_level,
            "comparisons": comparisons,
            "vehicle_specs": static_specs,
        }

    def tool_geocode_and_places(
        self,
        raw_query: str,
        *,
        recent_history: Optional[List[Dict[str, str]]] = None,
        prior_trace: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Tool 3: Định vị đường/POI Nam Sài Gòn và khớp 11 khu vực/phường mới 2025."""
        ward_area = match_weather_ward_area(raw_query)
        place_info = extract_in_scope_place_standalone(
            raw_query,
            recent_history=recent_history,
            prior_trace=prior_trace,
        )
        return {
            "place": (
                {"name": place_info[0], "latitude": place_info[1][0], "longitude": place_info[1][1]}
                if place_info is not None else None
            ),
            "ward_area": (
                {
                    "key": ward_area.key,
                    "group": ward_area.group,
                    "name": ward_area.name,
                    "label": ward_area.label,
                    "note": ward_area.note,
                    "latitude": ward_area.latitude,
                    "longitude": ward_area.longitude,
                }
                if ward_area is not None else None
            ),
        }

    def tool_weather_forecast(
        self,
        raw_query: str,
        *,
        orchestrator: Optional[Any] = None,
        place_info: Optional[Tuple[str, Tuple[float, float]]] = None,
        ward_area: Optional[Area] = None,
        force_fallback: bool = False,
    ) -> Dict[str, Any]:
        """Tool 4: Tra cứu thời tiết hiện tại + dự báo 24h/7 ngày theo 11 phường hoặc điểm GPS đường."""
        ward = ward_area or match_weather_ward_area(raw_query)
        live_flag = os.getenv("WEATHER_LIVE_ENABLED", os.getenv("RAIN_LIVE_ENABLED", "1"))
        live_enabled = str(live_flag).strip().lower() not in {"0", "false", "no", "off"}

        if force_fallback or not live_enabled:
            target_label = (
                ward.label if ward is not None else
                (place_info[0] if place_info is not None else "Quận 7 / Nhà Bè")
            )
            return {
                "status": "offline",
                "target_label": target_label,
                "ward_key": ward.key if ward is not None else None,
                "ward_note": ward.note if ward is not None else None,
                "note": "Chế độ offline: chưa thể gọi API dự báo trực tiếp Open-Meteo.",
            }

        # Ưu tiên lấy dự báo theo giờ & 7 ngày nếu khớp khu vực/phường (hoặc câu hỏi dự báo dài hạn)
        if ward is not None:
            try:
                from src.ui.vn_time import now_vn

                forecast = get_forecast(ward, provider="open_meteo", model="best_match")
                cur = forecast.current
                now_naive = now_vn().replace(tzinfo=None, minute=0, second=0, microsecond=0)
                upcoming_24 = [
                    h for h in forecast.hourly
                    if (h.time.replace(tzinfo=None) if getattr(h.time, "tzinfo", None) is not None else h.time) >= now_naive
                ][:24]
                if not upcoming_24:
                    upcoming_24 = forecast.hourly[:24]

                rain_vals = [float(h.precipitation_mm or 0.0) for h in upcoming_24]
                temps_24 = [float(h.temperature_c) for h in upcoming_24 if h.temperature_c is not None]
                peak_hour_obj = max(upcoming_24, key=lambda h: float(h.precipitation_mm or 0.0), default=None)

                return {
                    "status": "live",
                    "mode": "area_forecast_24h_7d",
                    "area_key": ward.key,
                    "area_label": ward.label,
                    "area_note": ward.note,
                    "latitude": forecast.latitude,
                    "longitude": forecast.longitude,
                    "provider": forecast.provider_label,
                    "current": {
                        "time_vn": cur.time.strftime("%d/%m/%Y %H:%M"),
                        "label": cur.label,
                        "temperature_c": cur.temperature_c,
                        "apparent_c": cur.apparent_c,
                        "humidity_pct": cur.humidity_pct,
                        "rain_rate_mm_h": cur.rain_rate_mm_h,
                        "rain_level": rain_level_from_rate(cur.rain_rate_mm_h),
                        "wind_kmh": cur.wind_kmh,
                    },
                    "next_24h_summary": {
                        "total_rain_mm": round(sum(rain_vals), 1),
                        "max_hourly_rain_mm": round(max(rain_vals), 1) if rain_vals else 0.0,
                        "peak_rain_time_vn": peak_hour_obj.time.strftime("%H:%M %d/%m") if peak_hour_obj else None,
                        "temp_min_c": round(min(temps_24), 1) if temps_24 else None,
                        "temp_max_c": round(max(temps_24), 1) if temps_24 else None,
                        "notable_slots": [
                            {
                                "time_vn": h.time.strftime("%H:%M %d/%m"),
                                "label": h.label,
                                "temp_c": h.temperature_c,
                                "precip_mm": h.precipitation_mm,
                                "prob_pct": h.precipitation_probability,
                            }
                            for h in upcoming_24[::4]
                        ],
                    },
                    "next_7d_summary": [
                        {
                            "day": d.day.strftime("%d/%m"),
                            "label": d.label,
                            "temp_min_c": d.temp_min_c,
                            "temp_max_c": d.temp_max_c,
                            "precip_sum_mm": d.precipitation_sum_mm,
                            "precip_prob_max_pct": d.precipitation_probability_max,
                        }
                        for d in forecast.daily[:7]
                    ],
                }
            except WeatherUnavailable as exc:
                return {
                    "status": "error",
                    "area_key": ward.key,
                    "area_label": ward.label,
                    "note": str(exc),
                }
            except Exception:
                return {
                    "status": "error",
                    "area_key": ward.key,
                    "area_label": ward.label,
                    "note": "Không tải được dữ liệu dự báo khu vực.",
                }

        # Fallback: điểm đường cụ thể hoặc điểm tham chiếu Quận 7
        place_name, (lat, lon) = (
            place_info
            if place_info is not None else
            ("Quận 7 (Lotte Mart - điểm tham chiếu)", (AREAS_BY_KEY["q7"].latitude, AREAS_BY_KEY["q7"].longitude))
        )
        try:
            from src.database.open_meteo_rain import OpenMeteoRainService

            svc = getattr(orchestrator, "rain_service", None) if orchestrator is not None else None
            if svc is None:
                svc = OpenMeteoRainService()
            weather_snap = None
            if hasattr(svc, "fetch_weather"):
                weather_snap = svc.fetch_weather(lat, lon)
                rain_snap = weather_snap.rain
            else:
                rain_snap = svc.fetch(lat, lon)

            result: Dict[str, Any] = {
                "status": "live",
                "mode": "point_realtime",
                "location_name": place_name,
                "latitude": lat,
                "longitude": lon,
                "mm_per_hour": round(float(rain_snap.mm_per_hour), 2),
                "rain_level": getattr(rain_snap.rain_level, "value", str(rain_snap.rain_level)),
                "valid_at_vn": rain_snap.valid_at.strftime("%d/%m/%Y %H:%M"),
                "fetched_at_vn": rain_snap.fetched_at.strftime("%d/%m/%Y %H:%M"),
                "source": "Open-Meteo",
                "source_url": getattr(rain_snap, "source_url", "https://open-meteo.com"),
            }
            if weather_snap is not None:
                result.update(
                    {
                        "temperature_c": weather_snap.temperature_c,
                        "feels_like_c": weather_snap.feels_like_c,
                        "humidity_percent": weather_snap.humidity_percent,
                        "wind_kmh": weather_snap.wind_kmh,
                        "weather_code": weather_snap.weather_code,
                    }
                )
            return result
        except Exception:
            return {
                "status": "error",
                "location_name": place_name,
                "note": "Không kết nối được nguồn Open-Meteo tại thời điểm hiện tại.",
            }

    def tool_tide_schedule(
        self,
        raw_query: str,
        *,
        db_manager: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Tool 5: Tra lịch triều Phú An theo giờ yêu cầu + Geoid C=-0.18m."""
        from src.ui.vn_time import now_vn, tide_now

        parsed_clock = extract_clock_time(raw_query)
        now_local = now_vn()
        target_dt = (
            now_local.replace(hour=parsed_clock[0], minute=parsed_clock[1], second=0, microsecond=0)
            if parsed_clock else now_local
        )
        minutes_of_day = target_dt.hour * 60 + target_dt.minute
        in_peak_window = (4 * 60 + 30 <= minutes_of_day <= 7 * 60 + 30) or (
            16 * 60 <= minutes_of_day <= 19 * 60 + 30
        )
        tide_row = tide_now(db_manager, when=target_dt) if can_query_db(db_manager) else None
        return {
            "requested_time_vn": target_dt.strftime("%H:%M") if parsed_clock else "Hiện tại / quy luật ngày",
            "in_documented_peak_window": in_peak_window,
            "observation": tide_row,
            "phu_an_peak_windows": ["04:30–07:00", "16:30–19:30 (kỳ Rằm & Mùng 1 âm lịch)"],
            "warning_thresholds_m": {"Báo động I": 1.40, "Báo động II": 1.50, "Báo động III": 1.60},
            "geoid_offset_C_m": -0.18,
        }

    def tool_flood_history_media(
        self,
        raw_query: str,
        *,
        place_name: Optional[str] = None,
        origin: Optional[str] = None,
        destination: Optional[str] = None,
        limit: int = 4,
    ) -> Dict[str, Any]:
        """Tool 6: Truy xuất điểm ngập trọng điểm 2022–2026, bài báo dẫn chứng & ảnh hiện trường."""
        stats = self.flood_service.get_summary_stats()
        hints = [h for h in (place_name, origin, destination) if h]
        if place_name:
            records = self.flood_service.query_by_road_names([place_name], limit=limit)
        elif hints:
            records = self.flood_service.query_by_road_names(hints, limit=limit)
            if not records:
                records = self.flood_service.query(raw_query, limit=min(3, limit))
        else:
            records = self.flood_service.query(raw_query, limit=limit)

        road_hints = [r.road_name for r in records] or hints
        articles = self.flood_service.query_articles(raw_query, road_names=road_hints, limit=3)
        svg_items = self.flood_service.get_media_for_records(records, max_items=3)
        real_photos = self.flood_service.get_real_photo_media(articles, max_items=2)
        media_items = svg_items + real_photos
        return {
            "stats": stats,
            "queried_hints": hints,
            "records": [r.to_dict() for r in records],
            "articles": [a.to_dict() for a in articles],
            "real_photos": real_photos,
            "media_items": media_items,
            "_raw_records": records,
            "_raw_articles": articles,
        }

    def tool_route_search(
        self,
        raw_query: str,
        *,
        orchestrator: Optional[Any] = None,
        origin: Optional[str] = None,
        destination: Optional[str] = None,
        rain_level: Optional[RainLevel] = None,
        vehicle_type: Optional[VehicleType] = None,
        force_fallback: bool = False,
        model_choice: str = "auto",
        groq_api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Tool 1: Chạy Pipeline Dijkstra 2 tuyến (Ngắn nhất vs Ít ngập) qua orchestrator."""
        if not origin or not destination:
            origin, destination = _extract_origin_dest_pair(raw_query)
        if not origin or not destination or orchestrator is None or not hasattr(orchestrator, "run"):
            return {
                "status": "missing_endpoints",
                "note": "Cần đủ Điểm đi và Điểm đến trong Quận 7, Quận 8 hoặc Nhà Bè để chạy Dijkstra.",
            }
        try:
            trace = orchestrator.run(
                raw_query=raw_query,
                override_rain_level=rain_level,
                override_vehicle_type=vehicle_type,
                force_fallback=force_fallback,
                model_choice=model_choice,
                groq_api_key=groq_api_key,
            )
            comp = getattr(trace, "computation", None)
            if comp is None:
                return {
                    "status": getattr(getattr(trace, "decision", None), "branch", "no_route"),
                    "answer": getattr(getattr(trace, "final_response", None), "natural_language_answer", ""),
                }
            metrics = extract_route_metrics(comp)
            return {
                "status": "computed",
                "origin": getattr(trace.intent, "origin", origin),
                "destination": getattr(trace.intent, "destination", destination),
                "shortest_length_m": round(metrics["short_len"], 1),
                "safe_length_m": round(metrics["safe_len"], 1),
                "detour_m": round(metrics["detour_m"], 1),
                "detour_percent": round(metrics["detour_pct"], 1),
                "risk_reduction_percent": round(metrics["risk_red_pct"], 1),
                "route_status": metrics["status_val"],
                "trace": trace,
            }
        except Exception as exc:
            return {"status": "error", "note": str(exc)}

    def build_ui_actions(
        self,
        raw_query: str,
        *,
        tools_executed: Optional[List[str]] = None,
        observations: Optional[Dict[str, Any]] = None,
        prior_trace: Optional[Any] = None,
        ward_area: Optional[Area] = None,
    ) -> List[Dict[str, Any]]:
        """Tạo danh sách nút điều hướng / thao tác thẳng trên các Tab Web cho ChatMessage."""
        norm = normalize_for_security(raw_query or "")
        tools = set(tools_executed or [])
        obs = observations or {}
        actions: List[Dict[str, Any]] = []
        seen_keys: set[str] = set()

        def _add(act: Dict[str, Any]) -> None:
            k = f"{act['action_type']}:{act.get('page', '')}:{act.get('map_mode', '')}:{act.get('wx_area', '')}"
            if k not in seen_keys and len(actions) < 3:
                seen_keys.add(k)
                actions.append(act)

        if ward_area is None and isinstance(obs.get("weather"), dict) and obs["weather"].get("area_key"):
            ward_area = AREAS_BY_KEY.get(str(obs["weather"]["area_key"]))
        if ward_area is None:
            ward_area = match_weather_ward_area(raw_query)

        # 1. Nút chuyển sang Tab Bản đồ 3D / ORS / DEM3D nếu liên quan lộ trình hoặc bản đồ
        has_route = prior_trace is not None and getattr(prior_trace, "computation", None) is not None
        if "3d" in norm or "pydeck" in norm:
            _add({"label": "🏙️ Mở Bản đồ 3D đô thị", "action_type": "open_map_mode", "page": "PAGE_MAP", "map_mode": "3D"})
        elif "dem" in norm or "dia hinh 3d" in norm:
            _add({"label": "🏔️ Xem Địa hình 3D DEM", "action_type": "open_map_mode", "page": "PAGE_MAP", "map_mode": "DEM3D"})
        elif "ors" in norm or "mat cat" in norm:
            _add({"label": "⛰️ Mở Mặt cắt cao độ ORS", "action_type": "open_map_mode", "page": "PAGE_MAP", "map_mode": "ORS"})
        elif has_route or "tool_compare_vehicles" in tools or "tool_route_search" in tools:
            _add({"label": "🗺️ Xem lộ trình trên Bản đồ 3D", "action_type": "open_map_mode", "page": "PAGE_MAP", "map_mode": "3D"})
            _add({"label": "⛰️ Xem Mặt cắt cao độ tuyến", "action_type": "open_map_mode", "page": "PAGE_MAP", "map_mode": "ORS"})

        # 2. Nút chuyển sang Tab Dự báo thời tiết (chọn sẵn đúng phường)
        if ward_area is not None:
            _add(
                {
                    "label": f"🌦️ Xem Dự báo 7 ngày · {ward_area.name}",
                    "action_type": "open_weather_area",
                    "page": "PAGE_WEATHER",
                    "wx_area": ward_area.key,
                }
            )
        elif "tool_weather_forecast" in tools or any(k in norm for k in ("thoi tiet", "du bao", "mua")):
            _add(
                {
                    "label": "🌦️ Mở Tab Dự báo 11 phường/xã",
                    "action_type": "open_tab",
                    "page": "PAGE_WEATHER",
                }
            )

        # 3. Nút chuyển sang Tab Thủy văn & Triều Phú An
        if "tool_tide_schedule" in tools or any(k in norm for k in ("trieu", "thuy van", "geoid", "phu an", "bao dong")):
            _add({"label": "🌊 Mở Tab Thủy văn & Lịch triều", "action_type": "open_tab", "page": "PAGE_HYDROLOGY"})

        # 4. Nút điền sẵn tên đường vào form Báo ngập Cộng đồng
        if "tool_community_reports" in tools or "tool_flood_history_media" in tools:
            road_prefill = None
            place_d = obs.get("resolved_place")
            if isinstance(place_d, dict) and place_d.get("name"):
                road_prefill = str(place_d["name"])
            else:
                fh_recs = (obs.get("flood_history") or {}).get("records") or []
                if fh_recs and isinstance(fh_recs[0], dict):
                    road_prefill = fh_recs[0].get("road_name")
            if road_prefill:
                _add(
                    {
                        "label": f"📡 Báo ngập nhanh: {road_prefill}",
                        "action_type": "prefill_report",
                        "page": "PAGE_AI_REPORT",
                        "report_road": road_prefill,
                    }
                )

        # 5. Nếu câu hỏi về tính năng Web / CSDL chung, thêm nút Tab Bản đồ nếu chưa đủ
        if "tool_web_knowledge_and_stats" in tools and len(actions) < 2:
            _add({"label": "🗺️ Mở Tab Bản đồ & Tìm đường", "action_type": "open_tab", "page": "PAGE_MAP"})

        return actions

    def tool_live_web_search(
        self,
        raw_query: str,
        *,
        place_name: Optional[str] = None,
        limit: int = 3,
        force_fallback: bool = False,
    ) -> Dict[str, Any]:
        """Tool 9: Tự tìm kiếm bài báo ngập lụt TP.HCM mới nhất qua Google News RSS (lọc nguồn uy tín)."""
        if force_fallback or os.getenv("LIVE_WEB_SEARCH_ENABLED", "1") == "0":
            return {"status": "offline_skipped", "query": raw_query, "articles": []}

        norm_q = normalize_for_security(raw_query)
        focus = place_name or ""
        if not focus:
            for candidate in (
                "Huỳnh Tấn Phát", "Trần Xuân Soạn", "Nguyễn Hữu Thọ", "Nguyễn Thị Thập",
                "Nguyễn Văn Linh", "Lê Văn Lương", "Nguyễn Bình", "Đào Trí", "Phú Thuận",
                "Bến Phú Định", "Phạm Thế Hiển", "Quốc lộ 50", "Bến Bình Đông", "Dương Bá Trạc",
                "Quận 7", "Quận 8", "Nhà Bè",
            ):
                if normalize_for_security(candidate) in norm_q:
                    focus = candidate
                    break
        if not focus:
            focus = "Quận 7 Quận 8 Nhà Bè"

        search_phrase = f"{focus} ngập TP HCM".strip()
        cache_key = normalize_for_security(search_phrase)
        now_ts = time.time()
        cached = _LIVE_NEWS_CACHE.get(cache_key)
        if cached and (now_ts - cached[0]) < _LIVE_NEWS_TTL_S:
            return {"status": "cached_live", "query": search_phrase, "articles": cached[1][:limit]}

        rss_url = (
            "https://news.google.com/rss/search?"
            + urllib.parse.urlencode({"q": search_phrase, "hl": "vi", "gl": "VN", "ceid": "VN:vi"})
        )
        try:
            resp = requests.get(
                rss_url,
                headers={"User-Agent": "FloodAware-WebAgent/1.0"},
                timeout=3.2,
            )
            resp.raise_for_status()
            root = ET.fromstring(resp.text)
        except Exception:
            return {"status": "network_unavailable", "query": search_phrase, "articles": []}

        live_articles: List[Dict[str, Any]] = []
        seen_titles: set[str] = set()
        for item in root.findall(".//item"):
            title_raw = html.unescape((item.findtext("title") or "").strip())
            link_raw = (item.findtext("link") or "").strip()
            pub_date_raw = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            publisher = html.unescape((source_el.text or "").strip()) if source_el is not None else ""
            source_url_attr = (source_el.attrib.get("url", "") if source_el is not None else "").lower()
            desc_raw = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or "")).strip()

            if not title_raw or not link_raw.startswith(("https://", "http://")):
                continue
            if detect_prompt_injection(title_raw) or detect_prompt_injection(desc_raw):
                continue

            pub_norm = normalize_for_security(publisher)
            trusted = any(d in source_url_attr or d in link_raw.lower() for d in _TRUSTED_PRESS_DOMAINS) or any(
                hint in pub_norm for hint in _TRUSTED_PUBLISHER_HINTS
            )
            if not trusted:
                continue

            clean_title = title_raw.rsplit(" - ", 1)[0].strip() if publisher and title_raw.endswith(f" - {publisher}") else title_raw
            title_key = normalize_for_security(clean_title)
            if not title_key or title_key in seen_titles:
                continue
            seen_titles.add(title_key)

            iso_date = pub_date_raw[:16] if pub_date_raw else "Mới cập nhật"
            live_articles.append(
                {
                    "article_id": f"LIVE_{len(live_articles) + 1:03d}",
                    "road_name": focus,
                    "district": "TP.HCM (Nam Sài Gòn)",
                    "evidence_type": "live_press",
                    "article_title": clean_title,
                    "publisher": publisher or "Báo chí chính thống",
                    "published_date": iso_date,
                    "article_url": link_raw,
                    "article_summary": desc_raw[:240] if desc_raw else f"Tin cập nhật về tình trạng ngập tại {focus}.",
                    "real_image_file": "",
                    "photo_credit": "",
                }
            )
            if len(live_articles) >= max(limit, 5):
                break

        _LIVE_NEWS_CACHE[cache_key] = (now_ts, live_articles)
        return {"status": "live_ok", "query": search_phrase, "articles": live_articles[:limit]}
