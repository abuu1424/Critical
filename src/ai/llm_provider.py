"""
src/ai/llm_provider.py
Engine tích hợp đa mô hình (Multi-Provider LLM Engine) kết hợp Auto-Cascading Failover:
1. Google Gemini (REST API v1beta): gemini-3.5-flash-lite, gemini-flash-lite-latest, gemini-3.8-flash, gemini-3.5-flash.
2. Groq Cloud (OpenAI-compatible REST API): qwen/qwen3.8-27b (~300ms), openai/gpt-oss-120b (~700ms), llama-3.3-70b-versatile.
3. Auto-Cascade Failover: Tự động hạ cấp sang mô hình nhẹ hơn hoặc nhà cung cấp dự phòng khi gặp 429 TooManyRequests, 404 model_not_found hoặc Timeout.
4. Offline Fallback: Quy tắc Regex tĩnh 0ms bảo đảm 100% tính sẵn sàng.

Tác giả: FloodAware AI Core Team (Phan Đình Quốc & Phan Gia Huy)
"""

import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
import requests

from src.ai.guardrails import contains_secret_leak, detect_prompt_injection

logger = logging.getLogger(__name__)

# Session connection pool tái sử dụng kết nối HTTP/TLS
_SESSION = requests.Session()


@dataclass
class LLMResult:
    """Kết quả sinh từ LLM kèm thông tin latency và model badge."""

    text: str
    model_name: str
    provider: str  # "Gemini", "Groq", "Offline"
    latency_ms: float
    badge_text: str
    is_fallback: bool = False
    json_data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


# Danh mục các model hỗ trợ trên UI
SUPPORTED_MODELS = {
    "auto": "🔄 Tự động (Auto-Cascade: Groq ➔ Gemini Flash Lite ➔ Gemini 3.8)",
    "qwen/qwen3.8-27b": "⚡ Groq: Qwen 3.8 27B (Siêu tốc ~0.3s • Khuyên dùng)",
    "openai/gpt-oss-120b": "⚡ Groq: GPT-OSS 120B (~0.7s • Chất lượng cao)",
    "llama-3.3-70b-versatile": "⚡ Groq: Llama 3.3 70B (Nếu tài khoản có quyền)",
    "gemini-3.5-flash-lite": "✦ Gemini: 3.5 Flash Lite (Siêu tốc ~0.8s)",
    "gemini-flash-lite-latest": "✦ Gemini: Flash Lite Latest (~0.8s)",
    "gemini-3.8-flash": "✦ Gemini: 3.8 Flash (Chất lượng cao nhất • 5 RPM)",
    "gemini-3.5-flash": "✦ Gemini: 3.5 Flash (~1.5s)",
    "offline": "🛡️ Offline Fallback (Regex tĩnh 0ms)",
}

# Danh sách candidate cho Groq theo thứ tự ưu tiên
GROQ_MODEL_CANDIDATES = [
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]


class SecretLeakError(ValueError):
    """Provider output contained a credential; never include the output in errors."""


def _validate_output(text: str, secrets: Tuple[Optional[str], ...]) -> None:
    """Reject empty or credential-bearing output before returning it to callers."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty_provider_output")
    if contains_secret_leak(text, secrets):
        raise SecretLeakError("provider_output_blocked")


def _read_provider_json(response: requests.Response, key: Optional[str]) -> Dict[str, Any]:
    """Inspect the complete decoded payload, including ignored metadata fields."""
    try:
        data = response.json()
        encoded = json.dumps(data, ensure_ascii=False)
    except Exception:
        raise ValueError("invalid_provider_json") from None
    if contains_secret_leak(encoded, (key,)):
        raise SecretLeakError("provider_output_blocked")
    if not isinstance(data, dict):
        raise ValueError("invalid_provider_json")
    return data


def _fallback_result(error: Optional[str] = None) -> LLMResult:
    """Return a fixed offline envelope with no untrusted provider content."""
    return LLMResult(
        text="", model_name="offline", provider="Offline", latency_ms=0.0,
        badge_text=format_badge("offline", 0.0), is_fallback=True, error=error,
    )


def call_gemini_rest(
    prompt: str,
    system_prompt: Optional[str] = None,
    model: str = "gemini-3.5-flash-lite",
    api_key: Optional[str] = None,
    json_mode: bool = False,
    timeout: float = 10.0,
) -> Tuple[str, float]:
    """
    Gọi Gemini REST API trực tiếp qua endpoint generativelanguage.googleapis.com.
    Tránh hoàn toàn overhead gRPC và cảnh báo deprecation của thư viện cũ.
    """
    if not api_key:
        raise ValueError("GEMINI_API_KEY không được cung cấp.")

    if detect_prompt_injection(prompt) or contains_secret_leak(prompt, (api_key,)):
        raise ValueError("request_blocked")
    if model not in SUPPORTED_MODELS:
        raise ValueError("unsupported_model")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload: Dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
    }
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    if json_mode:
        payload["generationConfig"] = {"responseMimeType": "application/json"}

    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key.strip()}

    t0 = time.perf_counter()
    try:
        resp = _SESSION.post(url, json=payload, headers=headers, timeout=timeout)
    except Exception:
        raise RuntimeError("provider_transport_failed") from None
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise RuntimeError("provider_http_failed")
    data = _read_provider_json(resp, api_key)
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned empty candidates.")
    content_parts = candidates[0].get("content", {}).get("parts", [])
    if not content_parts:
        raise RuntimeError("Gemini returned no content parts.")

    text = content_parts[0].get("text", "").strip()
    _validate_output(text, (api_key,))
    return text, latency_ms


def call_groq_rest(
    prompt: str,
    system_prompt: Optional[str] = None,
    model: str = "qwen/qwen3.8-27b",
    api_key: Optional[str] = None,
    json_mode: bool = False,
    timeout: float = 8.0,
) -> Tuple[str, float]:
    """
    Gọi Groq Cloud API siêu tốc qua chuẩn OpenAI REST.
    Tốc độ xử lý ~200-400ms trên hạ tầng LPU chuyên dụng.
    """
    if not api_key:
        raise ValueError("GROQ_API_KEY không được cung cấp.")

    if detect_prompt_injection(prompt) or contains_secret_leak(prompt, (api_key,)):
        raise ValueError("request_blocked")
    if model not in GROQ_MODEL_CANDIDATES:
        raise ValueError("unsupported_model")
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    messages: List[Dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    t0 = time.perf_counter()
    try:
        resp = _SESSION.post(url, json=payload, headers=headers, timeout=timeout)
    except Exception:
        raise RuntimeError("provider_transport_failed") from None
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise RuntimeError("provider_http_failed")
    data = _read_provider_json(resp, api_key)
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Groq returned empty choices.")

    text = choices[0].get("message", {}).get("content", "").strip()
    _validate_output(text, (api_key,))
    return text, latency_ms


def format_badge(model_name: str, latency_ms: float) -> str:
    """Tạo badge hiển thị tên model và độ trễ thực tế cho giao diện người dùng."""
    sec = latency_ms / 1000
    time_str = f"{latency_ms:.0f}ms" if latency_ms < 1000 else f"{sec:.1f}s"

    m_low = model_name.lower()
    if "qwen" in m_low:
        return f"⚡ Groq Qwen 3.8 • {time_str}"
    elif "gpt-oss-120b" in m_low:
        return f"⚡ Groq GPT-OSS 120B • {time_str}"
    elif "gpt-oss" in m_low:
        return f"⚡ Groq GPT-OSS • {time_str}"
    elif "llama-3.3" in m_low:
        return f"⚡ Groq Llama 3.3 70B • {time_str}"
    elif "llama" in m_low:
        return f"⚡ Groq Llama • {time_str}"
    elif "flash-lite" in m_low or "3.5-flash-lite" in m_low:
        return f"✦ Gemini 3.5 Flash Lite • {time_str}"
    elif "3.8" in m_low:
        return f"✦ Gemini 3.8 Flash • {time_str}"
    elif "gemini" in m_low:
        return f"✦ Gemini Flash • {time_str}"
    elif model_name == "offline":
        return "🛡️ Fallback Tĩnh • 0ms"
    return f"🤖 {model_name} • {time_str}"


def execute_llm_request(
    prompt: str,
    system_prompt: Optional[str] = None,
    json_mode: bool = False,
    model_choice: str = "auto",
    gemini_api_key: Optional[str] = None,
    groq_api_key: Optional[str] = None,
    timeout: float = 10.0,
) -> LLMResult:
    """
    Điều phối gọi LLM với cơ chế Auto-Cascading Failover:
    - Nếu chọn 'offline' -> Trả về is_fallback=True ngay.
    - Nếu chọn 'auto':
        1. Thử các model Groq khả dụng (qwen/qwen3.8-27b ~300ms, openai/gpt-oss-120b) nếu có GROQ_API_KEY.
        2. Tự động hạ xuống Gemini 3.5 Flash Lite (~800ms) nếu không có Groq key hoặc lỗi 404/429.
        3. Tự động hạ xuống Gemini Flash Lite Latest.
        4. Tự động hạ xuống Gemini 3.8 Flash.
        5. Nếu tất cả đều lỗi -> Hạ xuống Fallback tĩnh.
    - Nếu chọn model cụ thể: Thử model đó; nếu lỗi 404/429/timeout thì tự động cascade.
    """
    g_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
    q_key = groq_api_key or os.getenv("GROQ_API_KEY")

    # This public boundary is mandatory even when callers bypass their own guard.
    # system_prompt is application-owned; scan user-bearing prompt, not policy text.
    if detect_prompt_injection(prompt) or contains_secret_leak(prompt, (g_key, q_key)):
        return _fallback_result("request_blocked")

    choice = (model_choice or "auto").lower().strip()

    if choice in ("offline", "static", "fallback"):
        return _fallback_result()
    if choice not in SUPPORTED_MODELS and choice not in GROQ_MODEL_CANDIDATES:
        return _fallback_result("unsupported_model")

    # Xây dựng danh sách cascade theo thứ tự ưu tiên
    cascade_chain: List[Tuple[str, str, Optional[str]]] = []

    if choice == "auto":
        if q_key:
            # Ưu tiên các model Groq thực tế đã kiểm chứng khả dụng
            cascade_chain.append(("groq", "qwen/qwen3.8-27b", q_key))
            cascade_chain.append(("groq", "openai/gpt-oss-120b", q_key))
            cascade_chain.append(("groq", "llama-3.3-70b-versatile", q_key))
        if g_key:
            cascade_chain.append(("gemini", "gemini-3.5-flash-lite", g_key))
            cascade_chain.append(("gemini", "gemini-flash-lite-latest", g_key))
            cascade_chain.append(("gemini", "gemini-3.8-flash", g_key))
    elif any(k in choice for k in ("qwen", "gpt-oss", "llama", "groq")):
        # Người dùng chủ động chọn Groq
        if q_key:
            target_groq = choice
            if choice == "llama-3.3-70b-versatile":
                target_groq = "llama-3.3-70b-versatile"
            elif "qwen" in choice:
                target_groq = "qwen/qwen3.8-27b"
            elif "gpt-oss-120b" in choice:
                target_groq = "openai/gpt-oss-120b"
            elif "gpt-oss" in choice:
                target_groq = "openai/gpt-oss-20b"

            cascade_chain.append(("groq", target_groq, q_key))
            # Nếu model người dùng chọn bị 404, thử model Groq khả dụng khác
            if target_groq != "qwen/qwen3.8-27b":
                cascade_chain.append(("groq", "qwen/qwen3.8-27b", q_key))
            if target_groq != "openai/gpt-oss-120b":
                cascade_chain.append(("groq", "openai/gpt-oss-120b", q_key))
        else:
            logger.warning("[AI Provider] Chọn Groq nhưng thiếu GROQ_API_KEY, tự cascade sang Gemini.")
        # Dự phòng tự động nếu Groq hết quota
        if g_key:
            cascade_chain.append(("gemini", "gemini-3.5-flash-lite", g_key))
    else:
        # Người dùng chủ động chọn một model Gemini cụ thể
        target_gemini = choice
        if choice in ("gemini-3.8-flash", "gemini-3.8"):
            target_gemini = "gemini-3.8-flash"
        elif "flash-lite" in choice or "3.5-flash-lite" in choice:
            target_gemini = "gemini-3.5-flash-lite"
        elif choice in ("gemini-flash-lite-latest",):
            target_gemini = "gemini-flash-lite-latest"
        elif "3.5" in choice:
            target_gemini = "gemini-3.5-flash"

        if g_key:
            cascade_chain.append(("gemini", target_gemini, g_key))
            if target_gemini != "gemini-3.5-flash-lite":
                cascade_chain.append(("gemini", "gemini-3.5-flash-lite", g_key))
        if q_key:
            cascade_chain.append(("groq", "qwen/qwen3.8-27b", q_key))

    last_error: Optional[str] = None
    for provider, model_id, key in cascade_chain:
        try:
            call = call_groq_rest if provider == "groq" else call_gemini_rest
            text, latency_ms = call(
                prompt=prompt, system_prompt=system_prompt, model=model_id,
                api_key=key, json_mode=json_mode,
                timeout=min(timeout, 7.0) if provider == "groq" else timeout,
            )
            _validate_output(text, (g_key, q_key))
            json_data = None
            if json_mode:
                cleaned_text = text.strip()
                if cleaned_text.startswith("```json"):
                    cleaned_text = cleaned_text[7:]
                if cleaned_text.endswith("```"):
                    cleaned_text = cleaned_text[:-3]
                json_data = json.loads(cleaned_text.strip())
                if not isinstance(json_data, dict):
                    raise ValueError("expected_json_object")
                # JSON escapes can conceal a key from raw-text checks.
                _validate_output(json.dumps(json_data, ensure_ascii=False), (g_key, q_key))
            return LLMResult(
                text=text, model_name=model_id, provider=provider.title(),
                latency_ms=latency_ms, badge_text=format_badge(model_id, latency_ms),
                is_fallback=False, json_data=json_data,
            )
        except SecretLeakError:
            logger.warning("[AI Provider] Output blocked by credential guard.")
            return _fallback_result("provider_output_blocked")
        except Exception:
            # Never log exception text, request URLs, bodies or provider metadata.
            last_error = "provider_request_failed"
            logger.warning("[AI Provider] Request failed; trying fallback provider.")

    logger.warning("[AI Provider] Using offline fallback.")
    return _fallback_result(last_error)
