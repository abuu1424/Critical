
from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import os
from typing import Any, Dict, List, Optional, Tuple

import requests

SUPPORTED_LANGUAGES: Dict[str, str] = {
    "vi": "🇻🇳 Tiếng Việt (Gốc)",
    "en": "🇺🇸 English",
    "ko": "🇰🇷 한국어 (Korean)",
    "ja": "🇯🇵 日本語 (Japanese)",
    "zh-cn": "🇨🇳 中文 (Chinese)",
    "fr": "🇫🇷 Français (French)",
}

_TRANSLATION_CACHE: Dict[Tuple[str, str], str] = {}


def _is_offline_test_env() -> bool:
    return os.environ.get("PYTHON_DOTENV_DISABLED") == "1"


def _run_maybe_async(value: Any) -> Any:
    """Ho tro ca `googletrans==4.0.2` (async) lan mock/3.1.0a0 (sync)."""
    if not inspect.isawaitable(value):
        return value
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(value)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, value).result(timeout=8.0)


def _create_translator() -> Any:
    from googletrans import Translator

    return Translator(service_urls=["translate.googleapis.com"])


def detect_language(text: str) -> Dict[str, Any]:
    """Nhan dien ngon ngu tu dong tu chuoi van ban."""
    cleaned = (text or "").strip()
    if not cleaned:
        return {"ok": False, "lang": "vi", "confidence": 0.0}
    if _is_offline_test_env():
        return {"ok": True, "lang": "vi", "confidence": 1.0, "offline_fallback": True}
    try:
        translator = _create_translator()
        detected = _run_maybe_async(translator.detect(cleaned))
        return {
            "ok": True,
            "lang": str(getattr(detected, "lang", "vi") or "vi"),
            "confidence": float(getattr(detected, "confidence", 1.0) or 1.0),
        }
    except Exception as exc:
        return {"ok": False, "lang": "vi", "confidence": 0.0, "error": str(exc)}


def _translate_via_http(text: str, dest: str, src_lang: str = "auto") -> Optional[str]:
    """Fallback nhẹ qua endpoint Google Translate HTTP khi môi trường chưa cài `googletrans`."""
    try:
        resp = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": src_lang, "tl": dest, "dt": "t", "q": text[:3000]},
            timeout=5.0,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            joined = "".join(
                str(part[0]) for part in data[0] if isinstance(part, list) and part and part[0] is not None
            ).strip()
            if joined:
                return joined
    except Exception:
        pass
    return None


def translate_text(
    text: str,
    dest_lang: str = "en",
    src_lang: str = "auto",
) -> str:
    """Dich 1 doan van ban sang ngon ngu muc tieu; tra ve nguyen van neu dang o 'vi' hoac loi mang."""
    raw = text or ""
    dest = (dest_lang or "vi").strip().lower()
    if not raw.strip() or dest == "vi":
        return raw

    cache_key = (raw, dest)
    if cache_key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[cache_key]

    if _is_offline_test_env():
        return raw

    try:
        translator = _create_translator()
        res = _run_maybe_async(translator.translate(raw, dest=dest, src=src_lang))
        translated = str(getattr(res, "text", raw) or raw)
        _TRANSLATION_CACHE[cache_key] = translated
        return translated
    except Exception:
        http_out = _translate_via_http(raw, dest=dest, src_lang=src_lang)
        if http_out:
            _TRANSLATION_CACHE[cache_key] = http_out
            return http_out
        return raw


def translate_bulk(
    texts: List[str],
    dest_lang: str = "en",
    src_lang: str = "auto",
) -> List[str]:
    """Dich hang loat danh sach van ban, tan dung RAM cache de tranh goi API thua."""
    dest = (dest_lang or "vi").strip().lower()
    if not texts or dest == "vi" or _is_offline_test_env():
        return list(texts)

    output: List[str] = list(texts)
    missing_indices: List[int] = []
    missing_texts: List[str] = []
    for idx, item in enumerate(texts):
        clean = item or ""
        if not clean.strip():
            continue
        cached = _TRANSLATION_CACHE.get((clean, dest))
        if cached is not None:
            output[idx] = cached
        else:
            missing_indices.append(idx)
            missing_texts.append(clean)

    if not missing_texts:
        return output

    try:
        translator = _create_translator()
        results = _run_maybe_async(translator.translate(missing_texts, dest=dest, src=src_lang))
        if not isinstance(results, list):
            results = [results]
        for idx, res_obj in zip(missing_indices, results):
            orig = texts[idx]
            tr_text = str(getattr(res_obj, "text", orig) or orig)
            _TRANSLATION_CACHE[(orig, dest)] = tr_text
            output[idx] = tr_text
    except Exception:
        pass
    return output


def warm_ui_translations(texts: List[str], dest_lang: str) -> None:
    """Dich truoc mot luot cac nhan giao dien chinh vao RAM cache de render tuc thi."""
    dest = (dest_lang or "vi").strip().lower()
    if dest == "vi" or not texts:
        return
    translate_bulk(texts, dest_lang=dest)


def _active_ui_lang(dest_lang: Optional[str] = None) -> str:
    if dest_lang:
        return dest_lang.strip().lower()
    try:
        import streamlit as st

        return str(st.session_state.get("ui_lang", "vi") or "vi").strip().lower()
    except Exception:
        return "vi"


def _translate_ui_label(text: str, lang: str) -> str:
    """Ưu tiên tra từ điển ngoại tuyến i18n trước khi gọi Google Translate để tránh lag/HTTP 429."""
    if not text or lang == "vi":
        return text
    try:
        from src.ui.i18n import t as _i18n_t

        offline = _i18n_t(text, lang)
        if isinstance(offline, str) and offline != text:
            return offline
    except Exception:
        pass
    return translate_text(text, dest_lang=lang)


def tr(text: str, dest_lang: Optional[str] = None) -> str:
    """Dich nhanh 1 nhan UI theo ngon ngu dang chon trong session_state['ui_lang']."""
    return _translate_ui_label(text, _active_ui_lang(dest_lang))


def tr_icon_label(raw_label: str, dest_lang: Optional[str] = None) -> str:
    """Giu nguyen prefix `:material/icon:` cua Streamlit va chi dich phan chu."""
    lang = _active_ui_lang(dest_lang)
    if lang == "vi" or not raw_label:
        return raw_label
    if raw_label.startswith(":") and ": " in raw_label:
        icon_prefix, text_part = raw_label.split(": ", 1)
        return f"{icon_prefix}: {_translate_ui_label(text_part, lang)}"
    return _translate_ui_label(raw_label, lang)
