"""Shared route labels and colors; legacy results default to unverified."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RoutePresentation:
    """Consistent wording and styling for cards, maps, and chart traces."""

    label: str
    color: str
    rgba: tuple[int, int, int, int]
    fill: str
    message: str
    can_navigate: bool = False


def route_presentation(computation: Any) -> RoutePresentation:
    """Endorse only explicitly verified results; pruning alone never suffices."""
    status = getattr(computation, "route_status", "unverified")
    status = getattr(status, "value", status)
    metadata = getattr(computation, "data_provenance_summary", {}) or {}
    report = metadata.get("route_verification", {})
    if metadata.get("pruning_status") == "RELAXED_FALLBACK":
        status = "reference_only"
    if report and report.get("route_status") != "meets_threshold":
        status = report.get("route_status", "unverified")
    if status == "meets_threshold":
        return RoutePresentation(
            "Tuyến đạt ngưỡng ước tính", "#10B981", (16, 185, 129, 255),
            "rgba(16,185,129,0.14)",
            "Độ sâu ước tính trên từng đoạn không vượt ngưỡng phương tiện. "
            "Đây là ước lượng rủi ro, không bảo đảm không ngập.", True,
        )
    label = "Tuyến chỉ tham khảo" if status == "reference_only" else "Tuyến chưa kiểm chứng — chỉ tham khảo"
    return RoutePresentation(
        label, "#D97706", (217, 119, 6, 255), "rgba(217,119,6,0.14)",
        "⚠️ " + label + ". Không dùng để dẫn đường. "
        "Chưa xác nhận mọi đoạn đáp ứng ngưỡng phương tiện; đây chỉ là ước lượng rủi ro.",
    )
