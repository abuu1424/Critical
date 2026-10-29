"""
src/ai package
Phan Dinh Quoc (AI, Schemas & QA)
"""

from src.ai.fallback_rules import StaticFallbackExtractor
from src.ai.intent_extractor import GeminiIntentExtractor

__all__ = [
    "StaticFallbackExtractor",
    "GeminiIntentExtractor"
]
