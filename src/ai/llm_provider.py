"""Gọi Groq trước với tối đa hai lượt trong một ngân sách thời gian.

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
    "auto": "🔄 Tự động (Groq ➔ Gemini nếu cần)",
    "qwen/qwen3.8-27b": "⚡ Groq: Qwen 3.8 27B (Siêu tốc ~0.3s • Khuyên dùng)",
    "openai/gpt-oss-120b": "⚡ Groq: GPT-OSS 120B (~0.7s • Chất lượng cao)",
    "openai/gpt-oss-20b": "⚡ Groq: GPT-OSS 20B",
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
]

# Saved UI choices from older sessions remain usable after Groq retired Llama.
LEGACY_GROQ_MODELS = {
    "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
    "llama-3.1-8b-instant": "openai/gpt-oss-20b",
}

# Ánh xạ tự động sang endpoint model thực tế trên Google / Groq khi mã hiển thị trả về 404
_LIVE_GEMINI_FALLBACK_MODELS: Dict[str, List[str]] = {
    "gemini-3.5-flash-lite": ["gemini-2.5-flash-lite", "gemini-2.0-flash"],
    "gemini-flash-lite-latest": ["gemini-2.5-flash-lite", "gemini-2.0-flash"],
    "gemini-3.8-flash": ["gemini-2.5-flash", "gemini-2.0-flash"],
    "gemini-3.5-flash": ["gemini-2.5-flash", "gemini-2.0-flash"],
}
_LIVE_GROQ_FALLBACK_MODELS: Dict[str, List[str]] = {
    "qwen/qwen3.8-27b": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "openai/gpt-oss-120b": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "openai/gpt-oss-20b": ["llama-3.1-8b-instant", "llama-3.3-70b-versatile"],
}


class ProviderHTTPError(RuntimeError):
    """Only the HTTP status crosses this boundary; never retain the response body."""

    def __init__(self, status_code: int):
        """Giữ mã HTTP để chọn fallback mà không giữ nội dung lỗi.

        Args:
            status_code: Mã trạng thái HTTP từ nhà cung cấp.
        """
        self.status_code = status_code
        super().__init__("provider_http_failed")


class ProviderTimeoutError(RuntimeError):
    """A provider call exhausted its allotted part of the request budget."""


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
    """Gọi Gemini REST API với giới hạn thời gian cho một lượt.

    Args:
        prompt: Nội dung yêu cầu của người dùng.
        system_prompt: Chỉ dẫn của ứng dụng, nếu có.
        model: Mã model Gemini.
        api_key: Khóa Gemini.
        json_mode: Yêu cầu phản hồi JSON khi True.
        timeout: Giới hạn thời gian HTTP, tính bằng giây.

    Returns:
        Nội dung phản hồi và độ trễ tính bằng mili giây.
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
        if isinstance(resp, requests.Response) and resp.status_code in (400, 404):
            for alt_model in _LIVE_GEMINI_FALLBACK_MODELS.get(model, []):
                rem = max(1.0, timeout - (time.perf_counter() - t0))
                alt_url = f"https://generativelanguage.googleapis.com/v1beta/models/{alt_model}:generateContent"
                resp = _SESSION.post(alt_url, json=payload, headers=headers, timeout=rem)
                if resp.status_code == 200:
                    break
    except requests.Timeout:
        raise ProviderTimeoutError("provider_timeout") from None
    except Exception:
        raise RuntimeError("provider_transport_failed") from None
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise ProviderHTTPError(resp.status_code)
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
    """Gọi Groq qua REST API tương thích OpenAI.

    Args:
        prompt: Nội dung yêu cầu của người dùng.
        system_prompt: Chỉ dẫn của ứng dụng, nếu có.
        model: Mã model Groq.
        api_key: Khóa Groq.
        json_mode: Yêu cầu phản hồi JSON khi True.
        timeout: Giới hạn thời gian HTTP, tính bằng giây.

    Returns:
        Nội dung phản hồi và độ trễ tính bằng mili giây.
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
        if isinstance(resp, requests.Response) and resp.status_code in (400, 404):
            for alt_model in _LIVE_GROQ_FALLBACK_MODELS.get(model, []):
                rem = max(1.0, timeout - (time.perf_counter() - t0))
                alt_payload = {**payload, "model": alt_model}
                resp = _SESSION.post(url, json=alt_payload, headers=headers, timeout=rem)
                if resp.status_code == 200:
                    break
    except requests.Timeout:
        raise ProviderTimeoutError("provider_timeout") from None
    except Exception:
        raise RuntimeError("provider_transport_failed") from None
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code != 200:
        raise ProviderHTTPError(resp.status_code)
    data = _read_provider_json(resp, api_key)
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Groq returned empty choices.")

    text = choices[0].get("message", {}).get("content", "").strip()
    _validate_output(text, (api_key,))
    return text, latency_ms


def format_badge(model_name: str, latency_ms: float) -> str:
    """Tạo badge hiển thị tên model và độ trễ thực tế.

    Args:
        model_name: Mã model đã được gọi, hoặc offline.
        latency_ms: Thời gian phản hồi tính bằng mili giây.

    Returns:
        Nhãn ngắn để hiển thị trong giao diện.
    """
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
    max_attempts: int = 2,
) -> LLMResult:
    """Thử tối đa hai model trong một ngân sách thời gian rồi fallback.

    Args:
        prompt: Nội dung yêu cầu của người dùng.
        system_prompt: Chỉ dẫn của ứng dụng, nếu có.
        json_mode: Kiểm tra đầu ra là đối tượng JSON khi True.
        model_choice: Model được chọn hoặc auto/offline.
        gemini_api_key: Khóa Gemini dự phòng, nếu có.
        groq_api_key: Khóa Groq, nếu có.
        timeout: Ngân sách thời gian toàn yêu cầu, tính bằng giây.
        max_attempts: Giới hạn lượt gọi model cho yêu cầu này (1 hoặc 2).

    Returns:
        Phản hồi cùng nhãn model hoặc kết quả fallback tĩnh.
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
    choice = LEGACY_GROQ_MODELS.get(choice, choice)
    if choice not in SUPPORTED_MODELS:
        return _fallback_result("unsupported_model")
    if timeout <= 0:
        return _fallback_result("request_timeout")
    if max_attempts not in (1, 2):
        return _fallback_result("invalid_attempt_limit")

    groq_default = ("groq", GROQ_MODEL_CANDIDATES[0], q_key)
    gemini_default = ("gemini", "gemini-3.5-flash-lite", g_key)
    if choice == "auto":
        candidate = groq_default if q_key else gemini_default
    elif choice in GROQ_MODEL_CANDIDATES:
        candidate = ("groq", choice, q_key) if q_key else gemini_default
    else:
        candidate = ("gemini", choice, g_key) if g_key else groq_default
    if not candidate[2]:
        return _fallback_result("missing_api_key")

    deadline = time.perf_counter() + timeout
    last_error: Optional[str] = None
    attempted = set()
    for attempt in range(max_attempts):
        provider, model_id, key = candidate
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            last_error = "request_timeout"
            break
        # Reserve half the budget for a second attempt when needed.
        call_timeout = remaining / 2 if attempt == 0 and max_attempts == 2 else remaining
        attempted.add((provider, model_id))
        try:
            call = call_groq_rest if provider == "groq" else call_gemini_rest
            text, latency_ms = call(
                prompt=prompt, system_prompt=system_prompt, model=model_id,
                api_key=key, json_mode=json_mode,
                timeout=call_timeout,
            )
            if time.perf_counter() > deadline:
                return _fallback_result("request_timeout")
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
        except Exception as exc:
            # Never log exception text, request URLs, bodies or provider metadata.
            status = exc.status_code if isinstance(exc, ProviderHTTPError) else None
            last_error = (
                "request_timeout" if isinstance(exc, ProviderTimeoutError) else
                "rate_limited" if status == 429 else
                "model_unavailable" if status == 404 else "provider_request_failed"
            )
            if time.perf_counter() >= deadline:
                last_error = "request_timeout"
            logger.warning("[AI Provider] Request failed; considering one fallback attempt.")
            if attempt == max_attempts - 1:
                break
            other_provider = gemini_default if provider == "groq" else groq_default
            if status == 404:
                models = GROQ_MODEL_CANDIDATES if provider == "groq" else [
                    item for item in SUPPORTED_MODELS if item.startswith("gemini-")
                ]
                alternate = next((item for item in models if item != model_id), None)
                candidate = (provider, alternate, key) if alternate else other_provider
            else:
                candidate = other_provider
            if not candidate[2] or (candidate[0], candidate[1]) in attempted:
                break

    logger.warning("[AI Provider] Using offline fallback.")
    return _fallback_result(last_error)
