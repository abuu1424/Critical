"""
src/ai/llm_provider.py
Engine tích hợp đa mô hình (Multi-Provider LLM Engine) kết hợp Auto-Cascading Failover:
1. Google Gemini (REST API v1beta): gemini-3.5-flash-lite, gemini-flash-lite-latest, gemini-3.8-flash, gemini-3.5-flash.
2. Groq Cloud (OpenAI-compatible REST API): llama-3.3-70b-versatile (~300ms), llama-3.1-8b-instant (~200ms).
3. Auto-Cascade Failover: Tự động hạ cấp sang mô hình nhẹ hơn hoặc nhà cung cấp dự phòng khi gặp 429 TooManyRequests hoặc Timeout.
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


# Danh mục các model hỗ trợ
SUPPORTED_MODELS = {
    "auto": "🔄 Tự động (Auto-Cascade: Groq ➔ Gemini Flash Lite ➔ Gemini 3.8)",
    "gemini-3.5-flash-lite": "✦ Gemini: 3.5 Flash Lite (Siêu tốc ~0.8s • Khuyên dùng)",
    "gemini-flash-lite-latest": "✦ Gemini: Flash Lite Latest (~0.8s)",
    "gemini-3.8-flash": "✦ Gemini: 3.8 Flash (Chất lượng cao nhất • 5 RPM)",
    "gemini-3.5-flash": "✦ Gemini: 3.5 Flash (~1.5s)",
    "llama-3.3-70b-versatile": "⚡ Groq: Llama 3.3 70B (Siêu thanh ~0.3s • 30 RPM)",
    "llama-3.1-8b-instant": "⚡ Groq: Llama 3.1 8B (Tốc độ tối đa ~0.2s)",
    "offline": "🛡️ Offline Fallback (Regex tĩnh 0ms)",
}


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

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload: Dict[str, Any] = {
        "contents": [{"parts": [{"text": prompt}]}],
    }
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    if json_mode:
        payload["generationConfig"] = {"responseMimeType": "application/json"}

    headers = {"Content-Type": "application/json"}

    t0 = time.perf_counter()
    resp = _SESSION.post(url, json=payload, headers=headers, timeout=timeout)
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code == 429:
        raise RuntimeError(f"Gemini 429 Quota Exceeded (Too Many Requests): {resp.text[:120]}")
    elif resp.status_code != 200:
        raise RuntimeError(f"Gemini API error {resp.status_code}: {resp.text[:150]}")

    data = resp.json()
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned empty candidates.")
    content_parts = candidates[0].get("content", {}).get("parts", [])
    if not content_parts:
        raise RuntimeError("Gemini returned no content parts.")

    text = content_parts[0].get("text", "").strip()
    return text, latency_ms


def call_groq_rest(
    prompt: str,
    system_prompt: Optional[str] = None,
    model: str = "llama-3.3-70b-versatile",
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
    resp = _SESSION.post(url, json=payload, headers=headers, timeout=timeout)
    latency_ms = (time.perf_counter() - t0) * 1000

    if resp.status_code == 429:
        raise RuntimeError(f"Groq 429 Rate Limit: {resp.text[:120]}")
    elif resp.status_code != 200:
        raise RuntimeError(f"Groq API error {resp.status_code}: {resp.text[:150]}")

    data = resp.json()
    choices = data.get("choices", [])
    if not choices:
        raise RuntimeError("Groq returned empty choices.")

    text = choices[0].get("message", {}).get("content", "").strip()
    return text, latency_ms


def format_badge(model_name: str, latency_ms: float) -> str:
    """Tạo badge hiển thị tên model và độ trễ thực tế cho giao diện người dùng."""
    sec = latency_ms / 1000
    time_str = f"{latency_ms:.0f}ms" if latency_ms < 1000 else f"{sec:.1f}s"

    if "llama" in model_name.lower():
        short_name = "Groq Llama 3.3 70B" if "70b" in model_name.lower() else "Groq Llama 3.1 8B"
        return f"⚡ {short_name} • {time_str}"
    elif "flash-lite" in model_name.lower() or "3.5-flash-lite" in model_name.lower():
        return f"✦ Gemini 3.5 Flash Lite • {time_str}"
    elif "3.8" in model_name.lower():
        return f"✦ Gemini 3.8 Flash • {time_str}"
    elif "gemini" in model_name.lower():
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
        1. Ưu tiên Groq Llama 3.3 70B nếu có GROQ_API_KEY (~300ms).
        2. Tự động hạ xuống Gemini 3.5 Flash Lite (~800ms) nếu không có key hoặc lỗi.
        3. Tự động hạ xuống Gemini Flash Lite Latest.
        4. Tự động hạ xuống Gemini 3.8 Flash.
        5. Nếu tất cả đều lỗi -> Hạ xuống Fallback tĩnh.
    - Nếu chọn model cụ thể: Thử model đó; nếu lỗi 429/timeout thì tự động cascade xuống Gemini 3.5 Flash Lite.
    """
    g_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
    q_key = groq_api_key or os.getenv("GROQ_API_KEY")

    choice = (model_choice or "auto").lower().strip()

    if choice in ("offline", "static", "fallback"):
        return LLMResult(
            text="",
            model_name="offline",
            provider="Offline",
            latency_ms=0.0,
            badge_text=format_badge("offline", 0.0),
            is_fallback=True,
        )

    # Xây dựng danh sách cascade theo thứ tự ưu tiên
    cascade_chain: List[Tuple[str, str, Optional[str]]] = []

    if choice == "auto":
        if q_key:
            cascade_chain.append(("groq", "llama-3.3-70b-versatile", q_key))
        if g_key:
            cascade_chain.append(("gemini", "gemini-3.5-flash-lite", g_key))
            cascade_chain.append(("gemini", "gemini-flash-lite-latest", g_key))
            cascade_chain.append(("gemini", "gemini-3.8-flash", g_key))
    elif "llama" in choice:
        # Người dùng chủ động chọn Groq
        if q_key:
            cascade_chain.append(("groq", choice, q_key))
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
            cascade_chain.append(("groq", "llama-3.3-70b-versatile", q_key))

    # Thực hiện duyệt chuỗi cascade
    last_error: Optional[str] = None
    for provider, model_id, key in cascade_chain:
        try:
            if provider == "groq":
                text, latency_ms = call_groq_rest(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    model=model_id,
                    api_key=key,
                    json_mode=json_mode,
                    timeout=min(timeout, 7.0),
                )
                json_data = None
                if json_mode and text:
                    json_data = json.loads(text)
                return LLMResult(
                    text=text,
                    model_name=model_id,
                    provider="Groq",
                    latency_ms=latency_ms,
                    badge_text=format_badge(model_id, latency_ms),
                    is_fallback=False,
                    json_data=json_data,
                )
            elif provider == "gemini":
                text, latency_ms = call_gemini_rest(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    model=model_id,
                    api_key=key,
                    json_mode=json_mode,
                    timeout=timeout,
                )
                json_data = None
                if json_mode and text:
                    json_data = json.loads(text)
                return LLMResult(
                    text=text,
                    model_name=model_id,
                    provider="Gemini",
                    latency_ms=latency_ms,
                    badge_text=format_badge(model_id, latency_ms),
                    is_fallback=False,
                    json_data=json_data,
                )
        except Exception as exc:
            last_error = f"{provider}:{model_id} failed with {type(exc).__name__}: {exc}"
            logger.warning(f"[AI Provider Cascade] {last_error}. Thử cấp độ tiếp theo...")

    # Tất cả các tầng LLM đều thất bại hoặc không có API key
    logger.warning(f"[AI Provider] Toàn bộ LLM cascade thất bại ({last_error}). Kích hoạt Offline Fallback.")
    return LLMResult(
        text="",
        model_name="offline",
        provider="Offline",
        latency_ms=0.0,
        badge_text=format_badge("offline", 0.0),
        is_fallback=True,
        error=last_error,
    )
