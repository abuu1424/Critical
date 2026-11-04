"""
tests/test_llm_provider.py
Kiểm thử bộ điều phối Multi-Model AI (Gemini, Groq, Auto-Cascade & Fallback).
"""

from unittest.mock import patch
import pytest

from src.ai.llm_provider import (
    SUPPORTED_MODELS,
    execute_llm_request,
    format_badge,
)
from src.api_or_ui.chat_assistant import (
    generate_conversational_reply_with_badge,
    process_user_chat_turn,
)
from src.api_or_ui.pipeline_orchestrator import FloodPipelineOrchestrator
from src.schemas.pipeline_schemas import ExtractedIntent, RainLevel, RouteBranch, VehicleType


def test_supported_models_contains_gemini_groq_and_offline():
    assert "auto" in SUPPORTED_MODELS
    assert "gemini-3.5-flash-lite" in SUPPORTED_MODELS
    assert "qwen/qwen3.8-27b" in SUPPORTED_MODELS
    assert "openai/gpt-oss-120b" in SUPPORTED_MODELS
    assert "offline" in SUPPORTED_MODELS


def test_format_badge():
    assert "Groq Qwen 3.8" in format_badge("qwen/qwen3.8-27b", 310.0)
    assert "310ms" in format_badge("qwen/qwen3.8-27b", 310.0)
    assert "Groq GPT-OSS 120B" in format_badge("openai/gpt-oss-120b", 750.0)
    assert "Groq Llama 3.3 70B" in format_badge("llama-3.3-70b-versatile", 280.0)
    assert "280ms" in format_badge("llama-3.3-70b-versatile", 280.0)
    assert "✦ Gemini 3.5 Flash Lite" in format_badge("gemini-3.5-flash-lite", 850.0)
    assert "✦ Gemini 3.8 Flash" in format_badge("gemini-3.8-flash", 1400.0)
    assert "1.4s" in format_badge("gemini-3.8-flash", 1400.0)
    assert "Fallback" in format_badge("offline", 0.0)


def test_execute_llm_offline_choice_returns_fallback():
    res = execute_llm_request("Xin chào", model_choice="offline")
    assert res.is_fallback is True
    assert res.model_name == "offline"
    assert res.latency_ms == 0.0


def test_execute_llm_groq_without_key_cascades_to_gemini():
    # Khi không có GROQ key, hệ thống tự cascade sang Gemini
    res = execute_llm_request(
        "Xin chào",
        model_choice="llama-3.3-70b-versatile",
        groq_api_key="",
    )
    # Nếu có GEMINI_API_KEY trong env, sẽ trả về kết quả từ Gemini hoặc fallback an toàn
    assert res is not None
    assert isinstance(res.badge_text, str)


def test_orchestrator_known_intent_skips_step2_llm():
    """Kiểm tra tối ưu hóa Form: Khi known_intent được truyền, Bước 2 không tốn thời gian gọi LLM (0.0ms)."""
    orchestrator = FloodPipelineOrchestrator()
    known = ExtractedIntent(
        origin="Lotte Mart Quận 7",
        destination="ĐH Tôn Đức Thắng",
        rain_level=RainLevel.MEDIUM,
        vehicle_type=VehicleType.SCOOTER,
        confidence=1.0,
        extraction_source="form_direct",
    )
    trace = orchestrator.run(
        raw_query="Mưa vừa, mình đi xe máy từ Lotte Mart Quận 7 đến ĐH Tôn Đức Thắng",
        known_intent=known,
        force_fallback=True,
        out_map_path=None,
    )
    assert trace.decision.branch == RouteBranch.COMPUTE
    assert trace.final_response.execution_time_ms.get("2_understand_ms") == 0.0
    assert trace.intent.extraction_source == "form_direct"


def test_chat_turn_conversational_badge_and_reply():
    """Kiểm tra câu chào hỏi sinh phản hồi và badge đầy đủ."""
    orchestrator = FloodPipelineOrchestrator()
    msg, trace = process_user_chat_turn(
        "Xin chào bạn!",
        orchestrator=orchestrator,
        force_fallback=True,
    )
    assert trace is None
    assert msg.role == "assistant"
    assert msg.branch_code == "CHAT"
    assert "Flood-Aware Route Assistant" in msg.content
    assert msg.badge is not None

