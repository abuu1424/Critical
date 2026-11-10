"""
src/ui/__init__.py
Tầng Giao diện & Trực quan hóa (Apple Liquid Glass SaaS, Bản đồ 2D/3D, Mặt cắt ORS & Trợ lý AI).
Phụ trách bởi: Phạm Thành Lâm & Phan Gia Huy.
"""

from src.ui.address_autocomplete import (
    AddressAutocompleteService,
    AddressSuggestion,
    get_autocomplete_service,
)
from src.ui.charts import (
    _build_3d_terrain_surface_figure,
    build_alpha_ewma_sensitivity_chart,
    build_beta_pareto_sweep_chart,
    build_flood_hub_forecast_chart,
    build_ors_elevation_chart,
)
from src.ui.chat_assistant import ChatMessage, process_user_chat_turn
from src.ui.liquid_glass_theme import (
    inject_liquid_glass_css,
    render_chat_history,
    render_flood_risk_legend_card,
    render_glass_kpi_and_comparison,
    render_hero_header,
    render_pipeline_stepper,
    render_route_results_cards,
)
from src.ui.maps import (
    render_2d_route_map,
    render_3d_map,
    render_default_support_map,
)

__all__ = [
    "AddressAutocompleteService",
    "AddressSuggestion",
    "get_autocomplete_service",
    "ChatMessage",
    "process_user_chat_turn",
    "inject_liquid_glass_css",
    "render_chat_history",
    "render_flood_risk_legend_card",
    "render_glass_kpi_and_comparison",
    "render_hero_header",
    "render_pipeline_stepper",
    "render_route_results_cards",
    "render_2d_route_map",
    "render_3d_map",
    "render_default_support_map",
    "build_ors_elevation_chart",
    "build_flood_hub_forecast_chart",
    "build_beta_pareto_sweep_chart",
    "build_alpha_ewma_sensitivity_chart",
    "_build_3d_terrain_surface_figure",
]

