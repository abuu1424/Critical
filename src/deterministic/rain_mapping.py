"""Pure, documented conversions between rainfall and the routing rain enum."""

import math
import re
import unicodedata
from typing import Optional

from src.schemas.pipeline_schemas import RainLevel


def rain_level_for_mm_h(mm_per_hour: float, light_limit: float = 2.5, heavy_limit: float = 7.5) -> RainLevel:
    """Apply model assumptions; these thresholds are not local observations."""
    if not math.isfinite(mm_per_hour) or mm_per_hour < 0:
        raise ValueError("Invalid rainfall rate")
    if not 0 < light_limit < heavy_limit:
        raise ValueError("Invalid rain band limits")
    if mm_per_hour == 0:
        return RainLevel.NONE
    if mm_per_hour < light_limit:
        return RainLevel.LIGHT
    if mm_per_hour < heavy_limit:
        return RainLevel.MEDIUM
    return RainLevel.HEAVY


def explicit_rain_level(query: str) -> Optional[RainLevel]:
    """Only explicit weather words override an external forecast."""
    normalized = unicodedata.normalize("NFD", query.casefold().replace("đ", "d"))
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Mn")
    normalized = re.sub(r"\s+", " ", normalized)
    if re.search(r"\b(khong mua|kho rao|tanh mua|troi nang|nang rao)\b", normalized):
        return RainLevel.NONE
    if re.search(r"\b(mua (?:rat )?(?:to|lon)|mua (?:bao|giong)(?: lon)?|mua nhu trut|troi bao|con bao)\b", normalized):
        return RainLevel.HEAVY
    if re.search(r"\b(mua (?:nho|nhe|phun|lam ram))\b", normalized):
        return RainLevel.LIGHT
    if re.search(r"\bmua\s+\d", normalized):
        return None  # A numerical claim is not a supported manual rain control.
    if re.search(r"\bmua\b", normalized):
        return RainLevel.MEDIUM
    return None
