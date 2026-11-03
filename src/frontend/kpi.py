"""Tính các chỉ số so sánh giữa P_short và P_safe (hàm thuần, dễ kiểm thử)."""

from __future__ import annotations

from dataclasses import dataclass

from .view_models import RouteView


@dataclass(frozen=True)
class RouteKpis:
    extra_length_m: float       # P_safe dài hơn P_short bao nhiêu mét
    extra_length_pct: float     # ... bao nhiêu %
    extra_time_min: float       # chậm hơn bao nhiêu phút
    risk_reduction_pct: float   # rủi ro ngập giảm bao nhiêu %
    short_max_depth_cm: float
    safe_max_depth_cm: float
    same_route: bool            # hai tuyến trùng nhau (trời khô)


def compute_kpis(p_short: RouteView, p_safe: RouteView) -> RouteKpis:
    extra = p_safe.length_m - p_short.length_m
    pct = extra / p_short.length_m * 100 if p_short.length_m else 0.0
    if p_short.risk_score > 0:
        reduction = (p_short.risk_score - p_safe.risk_score) / p_short.risk_score * 100
    else:
        reduction = 0.0
    same = p_short.max_depth_cm == 0 and p_safe.max_depth_cm == 0
    return RouteKpis(
        extra_length_m=round(extra, 0),
        extra_length_pct=round(pct, 1),
        extra_time_min=round(p_safe.eta_min - p_short.eta_min, 1),
        risk_reduction_pct=round(max(-100.0, min(100.0, reduction)), 0),
        short_max_depth_cm=round(p_short.max_depth_cm, 0),
        safe_max_depth_cm=round(p_safe.max_depth_cm, 0),
        same_route=same,
    )


def detour_is_acceptable(kpis: RouteKpis, max_pct: float = 50.0) -> bool:
    """Kế hoạch đặt mục tiêu tuyến an toàn không vòng quá 30–50% độ dài."""
    return kpis.extra_length_pct <= max_pct
