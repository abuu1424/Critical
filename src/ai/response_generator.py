"""Render every routing branch through deterministic, shared response templates."""

import os
from typing import Any, Optional

from src.ai.fallback_rules import generate_response_fallback
from src.ai.guardrails import contains_secret_leak, safe_refusal_message
from src.schemas.pipeline_schemas import (
    ComputationResult,
    RoutingDecision,
)


_UNSET = object()


class ResponseGenerator:
    """Compatibility facade for RESPOND; credentials never enable generation.
    """

    def __init__(self, api_key: Any = _UNSET, model_name: Optional[str] = None):
        self.api_key = os.getenv("GEMINI_API_KEY") if api_key is _UNSET else api_key
        self.display_model_name = os.getenv("GEMINI_DISPLAY_MODEL", "Gemini 3.5 Flash Lite")
        self.model_name = model_name or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.api_endpoint = os.getenv("GEMINI_API_ENDPOINT", "gemini-3.5-flash-lite")
        self._genai = None

    def generate(
        self,
        decision: RoutingDecision,
        computation: Optional[ComputationResult] = None,
        origin_name: Optional[str] = None,
        dest_name: Optional[str] = None,
        force_fallback: bool = False,
        model_choice: Optional[str] = None,
        groq_api_key: Optional[str] = None,
    ) -> str:
        """Render computed facts only; legacy model/fallback options are ignored."""
        answer = generate_response_fallback(decision, computation, origin_name, dest_name)
        if contains_secret_leak(answer, (self.api_key, groq_api_key)):
            return safe_refusal_message()
        return answer
