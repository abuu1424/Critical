"""Dịch vụ Trợ lý Chat thông minh qua Hugging Face Inference API (Lab 08 - Phan Gia Huy).

Tuân thủ kiến trúc `Agent.md`:
- Chỉ hoạt động ở tầng `src/ai/`, không thay đổi logic định tuyến tất định trong `src/deterministic/`.
- Đọc `HF_TOKEN` từ biến môi trường (`.env`), tuyệt đối không lưu khóa bí mật trong mã nguồn.
- Có `timeout`, retry khi gặp HTTP 429, kiểm tra Prompt Injection / rò rỉ khóa bí mật
  và có chế độ fallback ngoại tuyến để kiểm thử 100% không phụ thuộc mạng.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from src.ai.guardrails import contains_secret_leak, detect_prompt_injection
from src.ai.hf_inference_service import (
    DEFAULT_SUMMARIZATION_MODEL,
    DEFAULT_ZERO_SHOT_MODEL,
    _is_offline_test_env,
    _normalize_classification_items,
    load_hf_token_from_env,
)
from src.deterministic.spatial_utils import strip_vietnamese_accents

logger = logging.getLogger(__name__)

DEFAULT_TRANSLATION_VI_EN_MODEL = "Helsinki-NLP/opus-mt-vi-en"
DEFAULT_TRANSLATION_EN_VI_MODEL = "Helsinki-NLP/opus-mt-en-vi"
HF_ROUTER_API_BASE = "https://router.huggingface.co/hf-inference/models"

_RISK_CAVEAT_VI = "Lưu ý: Thông tin chỉ mang tính ước lượng rủi ro, không đảm bảo 100% không ngập."

CHAT_INTENT_LABELS: Tuple[str, ...] = (
    "flood-aware route planning",
    "weather rain and tide forecast inquiry",
    "road flood status and hotspot check",
    "community flood report submission",
    "assistant usage help and greeting",
)

CHAT_INTENT_META: Dict[str, Dict[str, str]] = {
    "flood-aware route planning": {
        "label_vi": "Tìm đường tránh ngập",
        "target_page": "PAGE_MAP",
        "action_hint": "Kiểm tra lộ trình tối ưu trên Bản đồ 2D/3D và so sánh với tuyến ngắn nhất.",
    },
    "weather rain and tide forecast inquiry": {
        "label_vi": "Hỏi thời tiết & triều cường",
        "target_page": "PAGE_WEATHER",
        "action_hint": "Đối chiếu lượng mưa Open-Meteo và biểu đồ đỉnh triều trong ngày.",
    },
    "road flood status and hotspot check": {
        "label_vi": "Kiểm tra điểm ngập lịch sử",
        "target_page": "PAGE_HYDROLOGY",
        "action_hint": "Xem dữ liệu cao độ DEM và các điểm từng ghi nhận ngập tại Quận 7, Quận 8, Nhà Bè.",
    },
    "community flood report submission": {
        "label_vi": "Gửi báo cáo ngập thực tế",
        "target_page": "PAGE_AI_REPORT",
        "action_hint": "Ghi nhận tình trạng ngập theo tuyến đường kèm độ sâu ước lượng để cảnh báo cộng đồng.",
    },
    "assistant usage help and greeting": {
        "label_vi": "Hỏi đáp & hướng dẫn trợ lý",
        "target_page": "PAGE_AI_REPORT",
        "action_hint": "Gợi ý các câu hỏi mẫu về tìm đường, thời tiết hoặc báo ngập.",
    },
}


@dataclass
class HFChatIntentResult:
    """Kết quả phân loại ý định câu hỏi trong Trợ lý Chat."""

    query: str
    top_intent: str
    top_intent_vi: str
    confidence: float
    target_page: str
    action_hint: str
    intent_scores: List[Dict[str, Any]] = field(default_factory=list)
    source_mode: str = "Hugging Face InferenceClient"
    is_fallback: bool = False
    latency_ms: float = 0.0
    error: Optional[str] = None


@dataclass
class HFChatSummaryResult:
    """Kết quả tóm tắt mạch hội thoại của Trợ lý Chat."""

    message_count: int
    summary_text: str
    key_points: List[str] = field(default_factory=list)
    source_mode: str = "Hugging Face InferenceClient"
    is_fallback: bool = False
    latency_ms: float = 0.0
    error: Optional[str] = None


@dataclass
class HFChatTranslationResult:
    """Kết quả dịch nhanh câu trả lời trợ lý (VI <-> EN) qua Hugging Face."""

    source_text: str
    translated_text: str
    direction: str
    model_id: str
    source_mode: str = "Hugging Face InferenceClient"
    is_fallback: bool = False
    latency_ms: float = 0.0
    error: Optional[str] = None


@dataclass
class HFChatCopilotBundle:
    """Gói phân tích tổng hợp cho một lượt hội thoại trong Trợ lý Chat."""

    intent: HFChatIntentResult
    summary: HFChatSummaryResult
    translation: Optional[HFChatTranslationResult] = None


class HuggingFaceChatCopilotService:
    """Dịch vụ Hugging Face hỗ trợ Trợ lý Chat: nhận diện ý định, tóm tắt hội thoại và dịch song ngữ."""

    def __init__(
        self,
        token: Optional[str] = None,
        zero_shot_model: str = DEFAULT_ZERO_SHOT_MODEL,
        summarization_model: str = DEFAULT_SUMMARIZATION_MODEL,
        translation_vi_en_model: str = DEFAULT_TRANSLATION_VI_EN_MODEL,
        translation_en_vi_model: str = DEFAULT_TRANSLATION_EN_VI_MODEL,
        timeout: float = 12.0,
        max_retries: int = 2,
        client_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._token = token.strip() if token is not None else load_hf_token_from_env()
        self.zero_shot_model = zero_shot_model
        self.summarization_model = summarization_model
        self.translation_vi_en_model = translation_vi_en_model
        self.translation_en_vi_model = translation_en_vi_model
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self._client_factory = client_factory
        self._client: Any = None

    def is_configured(self) -> bool:
        """Trả True nếu đã có `HF_TOKEN` hợp lệ (không phải giá trị placeholder)."""
        if not self._token:
            return False
        lowered = self._token.lower()
        return lowered not in {"hf_your_token_here", "your_huggingface_token_here", "none"}

    def _get_client(self) -> Any:
        if _is_offline_test_env() and self._client_factory is None and self._client is None:
            raise RuntimeError("Môi trường kiểm thử offline (PYTHON_DOTENV_DISABLED=1).")
        if not self.is_configured() and self._client_factory is None:
            raise RuntimeError("Chưa cấu hình HF_TOKEN trong biến môi trường hoặc .env.")
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory(token=self._token, timeout=self.timeout)
            else:
                from huggingface_hub import InferenceClient

                self._client = InferenceClient(token=self._token, timeout=self.timeout)
        return self._client

    def _safe_call(self, fn: Callable[[], Any]) -> Any:
        """Thực thi lời gọi Hugging Face API kèm retry ngắn khi gặp HTTP 429."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                if "429" in str(exc) and attempt < self.max_retries:
                    time.sleep(min(2.0, 0.5 * (attempt + 1)))
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return None

    def _assert_no_secret_leak(self, payload: Any) -> None:
        if contains_secret_leak(str(payload), (self._token,)):
            raise ValueError("Phát hiện rò rỉ dữ liệu nhạy cảm trong phản hồi mô hình.")

    def _query_http_router(self, payload: Dict[str, Any], model_id: str) -> Any:
        """Fallback gọi REST API Hugging Face Router khi cần hoặc khi chưa cài `huggingface_hub`."""
        if _is_offline_test_env():
            raise RuntimeError("Tắt HTTP trực tiếp trong môi trường kiểm thử offline.")
        if not self.is_configured():
            raise RuntimeError("Thiếu HF_TOKEN.")
        url = f"{HF_ROUTER_API_BASE}/{model_id}"
        headers = {"Authorization": f"Bearer {self._token}"}
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        if resp.status_code == 429:
            raise RuntimeError("HTTP 429 Rate limit exceeded")
        resp.raise_for_status()
        data = resp.json()
        self._assert_no_secret_leak(data)
        return data

    def _call_with_http_fallback(
        self,
        client_call: Callable[[Any], Any],
        http_payload: Dict[str, Any],
        model_id: str,
    ) -> Tuple[Any, str]:
        """Ưu tiên `InferenceClient`, tự chuyển sang REST Router nếu `huggingface_hub` chưa sẵn sàng."""
        try:
            client = self._get_client()
            result = self._safe_call(lambda: client_call(client))
            self._assert_no_secret_leak(result)
            return result, "Hugging Face InferenceClient"
        except ImportError:
            data = self._safe_call(lambda: self._query_http_router(http_payload, model_id))
            return data, "Hugging Face Router REST"

    @staticmethod
    def _offline_intent_scores(query: str) -> List[Dict[str, Any]]:
        norm = strip_vietnamese_accents(query).lower()
        scores: Dict[str, float] = {lbl: 0.08 for lbl in CHAT_INTENT_LABELS}
        if any(k in norm for k in ("tu ", "den ", "di tu", "tim duong", "lo trinh", "tranh ngap", "route", "xe may", "o to")):
            scores["flood-aware route planning"] = 0.78
        if any(k in norm for k in ("mua", "thoi tiet", "trieu", "du bao", "weather", "tide", "rain", "bao nhieu mm")):
            scores["weather rain and tide forecast inquiry"] = max(scores["weather rain and tide forecast inquiry"], 0.74)
        if any(k in norm for k in ("diem ngap", "co ngap khong", "tinh hinh", "huynh tan phat", "tran xuan soan", "nguyen van linh", "lich su")):
            scores["road flood status and hotspot check"] = max(scores["road flood status and hotspot check"], 0.72)
        if any(k in norm for k in ("bao ngap", "phan anh", "dang ngap", "ngap sau", "nuoc dang", "report")):
            scores["community flood report submission"] = max(scores["community flood report submission"], 0.76)
        if max(scores.values()) < 0.2:
            scores["assistant usage help and greeting"] = 0.75

        total = sum(scores.values()) or 1.0
        ranked = [
            {
                "label": lbl,
                "label_vi": CHAT_INTENT_META[lbl]["label_vi"],
                "score": round(val / total, 4),
            }
            for lbl, val in scores.items()
        ]
        ranked.sort(key=lambda item: item["score"], reverse=True)
        return ranked

    @staticmethod
    def _extract_message_pairs(messages: Sequence[Any]) -> List[Tuple[str, str]]:
        """Chuẩn hóa danh sách `ChatMessage` hoặc `dict` thành cặp `(role, content)`."""
        pairs: List[Tuple[str, str]] = []
        for item in messages:
            if isinstance(item, dict):
                role = str(item.get("role", "assistant")).strip().lower()
                content = str(item.get("content", "")).strip()
            else:
                role = str(getattr(item, "role", "assistant")).strip().lower()
                content = str(getattr(item, "content", "")).strip()
            if content:
                pairs.append((role, content))
        return pairs

    @staticmethod
    def _offline_summary(pairs: Sequence[Tuple[str, str]]) -> Tuple[str, List[str]]:
        if not pairs:
            return (
                f"Chưa có nội dung hội thoại để tóm tắt. {_RISK_CAVEAT_VI}",
                [],
            )
        recent = list(pairs[-4:])
        key_points: List[str] = []
        for role, content in recent:
            first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), content)
            compact = first_line[:140] + ("..." if len(first_line) > 140 else "")
            prefix = "Người dùng" if role == "user" else "Trợ lý"
            key_points.append(f"{prefix}: {compact}")
        last_assistant = next((c for r, c in reversed(recent) if r == "assistant"), recent[-1][1])
        lead = next((ln.strip() for ln in last_assistant.splitlines() if ln.strip()), last_assistant)
        lead_short = lead[:190] + ("..." if len(lead) > 190 else "")
        summary_text = f"{lead_short} {_RISK_CAVEAT_VI}"
        return summary_text, key_points

    @staticmethod
    def _offline_translate(text: str, direction: str) -> str:
        clean = " ".join(text.split())
        if not clean:
            return ""
        if direction == "en-vi":
            replacements = (
                ("flood-aware route", "tuyến đường tránh ngập"),
                ("shortest route", "tuyến ngắn nhất"),
                ("heavy rain", "mưa lớn"),
                ("high tide", "triều cường cao"),
                ("reference only", "chỉ mang tính tham khảo"),
                ("flood risk estimate", "ước lượng rủi ro ngập"),
            )
        else:
            replacements = (
                ("tuyến tránh ngập", "flood-aware route"),
                ("tuyến ngắn nhất", "shortest route"),
                ("tuyến ít rủi ro hơn", "lower-risk route"),
                ("mưa lớn", "heavy rain"),
                ("mưa vừa", "moderate rain"),
                ("mưa nhỏ", "light rain"),
                ("triều cường", "high tide"),
                ("ngập sâu", "deep flooding"),
                ("khô ráo", "dry and passable"),
                ("chỉ để tham khảo", "for reference only"),
                ("ước lượng rủi ro", "risk estimate"),
                ("không đảm bảo không ngập", "does not guarantee flood-free travel"),
                ("Quận 7", "District 7"),
                ("Quận 8", "District 8"),
                ("Nhà Bè", "Nha Be"),
            )
        translated = clean
        for src, dst in replacements:
            translated = translated.replace(src, dst).replace(src.capitalize(), dst.capitalize())
        if translated == clean:
            prefix = "[Bản dịch tham khảo]" if direction == "en-vi" else "[EN Reference Translation]"
            return f"{prefix} {clean}"
        return translated

    def classify_chat_intent(self, query: str) -> HFChatIntentResult:
        """Phân loại ý định câu hỏi chat bằng Hugging Face Zero-Shot Classification."""
        cleaned = (query or "").strip()
        if not cleaned:
            meta = CHAT_INTENT_META["assistant usage help and greeting"]
            return HFChatIntentResult(
                query="",
                top_intent="assistant usage help and greeting",
                top_intent_vi=meta["label_vi"],
                confidence=0.0,
                target_page=meta["target_page"],
                action_hint=meta["action_hint"],
                intent_scores=[],
                source_mode="Input rỗng",
                is_fallback=True,
                error="Vui lòng nhập câu hỏi trước khi phân tích ý định.",
            )

        if detect_prompt_injection(cleaned):
            meta = CHAT_INTENT_META["assistant usage help and greeting"]
            return HFChatIntentResult(
                query=cleaned,
                top_intent="assistant usage help and greeting",
                top_intent_vi="Chặn đầu vào không hợp lệ",
                confidence=1.0,
                target_page=meta["target_page"],
                action_hint="Chỉ xử lý câu hỏi về tìm đường, thời tiết, triều cường và báo cáo ngập.",
                intent_scores=[],
                source_mode="Guardrail cục bộ",
                is_fallback=True,
                error="Phát hiện mẫu prompt injection, đã chặn trước khi gửi ra API ngoài.",
            )

        t0 = time.perf_counter()
        try:
            raw, mode = self._call_with_http_fallback(
                lambda c: c.zero_shot_classification(
                    cleaned,
                    candidate_labels=list(CHAT_INTENT_LABELS),
                    model=self.zero_shot_model,
                ),
                {"inputs": cleaned, "parameters": {"candidate_labels": list(CHAT_INTENT_LABELS)}},
                self.zero_shot_model,
            )
            norm_items = _normalize_classification_items(raw)
            if not norm_items:
                raise ValueError("Hugging Face không trả về nhãn ý định hợp lệ.")
            scores = [
                {
                    "label": item["label"],
                    "label_vi": CHAT_INTENT_META.get(item["label"], {}).get("label_vi", item["label"]),
                    "score": round(float(item["score"]), 4),
                }
                for item in norm_items
            ]
            top_lbl = scores[0]["label"]
            meta = CHAT_INTENT_META.get(top_lbl, CHAT_INTENT_META["assistant usage help and greeting"])
            return HFChatIntentResult(
                query=cleaned,
                top_intent=top_lbl,
                top_intent_vi=meta["label_vi"],
                confidence=float(scores[0]["score"]),
                target_page=meta["target_page"],
                action_hint=meta["action_hint"],
                intent_scores=scores,
                source_mode=mode,
                is_fallback=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            logger.debug("HF chat intent fallback: %s", exc)
            scores = self._offline_intent_scores(cleaned)
            top_lbl = scores[0]["label"]
            meta = CHAT_INTENT_META[top_lbl]
            return HFChatIntentResult(
                query=cleaned,
                top_intent=top_lbl,
                top_intent_vi=meta["label_vi"],
                confidence=float(scores[0]["score"]),
                target_page=meta["target_page"],
                action_hint=meta["action_hint"],
                intent_scores=scores,
                source_mode="Offline Fallback (Quy tắc từ khóa)",
                is_fallback=True,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )

    def summarize_chat_conversation(self, messages: Sequence[Any]) -> HFChatSummaryResult:
        """Tóm tắt các lượt hội thoại gần nhất trong Trợ lý Chat qua Hugging Face Summarization."""
        pairs = self._extract_message_pairs(messages)
        if not pairs:
            text, pts = self._offline_summary(pairs)
            return HFChatSummaryResult(
                message_count=0,
                summary_text=text,
                key_points=pts,
                source_mode="Chưa có lịch sử chat",
                is_fallback=True,
            )

        transcript = "\n".join(
            f"{'User' if role == 'user' else 'Assistant'}: {content}"
            for role, content in pairs[-6:]
        )
        t0 = time.perf_counter()
        _, fallback_points = self._offline_summary(pairs)
        try:
            raw, mode = self._call_with_http_fallback(
                lambda c: c.summarization(transcript[:1600], model=self.summarization_model),
                {"inputs": transcript[:1600]},
                self.summarization_model,
            )
            if isinstance(raw, list) and raw:
                raw = raw[0]
            summary = (
                raw.get("summary_text", "")
                if isinstance(raw, dict)
                else getattr(raw, "summary_text", "")
            )
            summary = str(summary or "").strip()
            if not summary:
                raise ValueError("Hugging Face không trả về nội dung tóm tắt.")
            if "ước lượng" not in summary.lower() and "estimate" not in summary.lower():
                summary = f"{summary} ({_RISK_CAVEAT_VI})"
            return HFChatSummaryResult(
                message_count=len(pairs),
                summary_text=summary,
                key_points=fallback_points,
                source_mode=mode,
                is_fallback=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            logger.debug("HF chat summarization fallback: %s", exc)
            fallback_text, fallback_points = self._offline_summary(pairs)
            return HFChatSummaryResult(
                message_count=len(pairs),
                summary_text=fallback_text,
                key_points=fallback_points,
                source_mode="Offline Fallback (Trích xuất trọng tâm)",
                is_fallback=True,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )

    def translate_chat_reply(self, text: str, direction: str = "vi-en") -> HFChatTranslationResult:
        """Dịch nhanh câu trả lời trợ lý giữa Tiếng Việt và Tiếng Anh qua Hugging Face Translation."""
        clean = (text or "").strip()
        norm_dir = "en-vi" if direction == "en-vi" else "vi-en"
        model_id = self.translation_en_vi_model if norm_dir == "en-vi" else self.translation_vi_en_model
        if not clean:
            return HFChatTranslationResult(
                source_text="",
                translated_text="",
                direction=norm_dir,
                model_id=model_id,
                source_mode="Input rỗng",
                is_fallback=True,
                error="Chưa có nội dung để dịch.",
            )

        t0 = time.perf_counter()
        try:
            raw, mode = self._call_with_http_fallback(
                lambda c: c.translation(clean[:1200], model=model_id),
                {"inputs": clean[:1200]},
                model_id,
            )
            if isinstance(raw, list) and raw:
                raw = raw[0]
            translated = (
                raw.get("translation_text", "")
                if isinstance(raw, dict)
                else getattr(raw, "translation_text", "")
            )
            translated = str(translated or "").strip()
            if not translated:
                raise ValueError("Hugging Face không trả về văn bản dịch.")
            return HFChatTranslationResult(
                source_text=clean,
                translated_text=translated,
                direction=norm_dir,
                model_id=model_id,
                source_mode=mode,
                is_fallback=False,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            logger.debug("HF chat translation fallback: %s", exc)
            return HFChatTranslationResult(
                source_text=clean,
                translated_text=self._offline_translate(clean, norm_dir),
                direction=norm_dir,
                model_id=model_id,
                source_mode="Offline Fallback (Từ điển thuật ngữ ngập)",
                is_fallback=True,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )

    def analyze_chat_turn(
        self,
        query: str,
        messages: Sequence[Any],
        *,
        include_translation: bool = False,
        translation_direction: str = "vi-en",
    ) -> HFChatCopilotBundle:
        """Chạy trọn bộ phân tích câu hỏi + tóm tắt hội thoại (+ dịch song ngữ nếu chọn)."""
        intent_res = self.classify_chat_intent(query)
        summary_res = self.summarize_chat_conversation(messages)
        trans_res = (
            self.translate_chat_reply(summary_res.summary_text, direction=translation_direction)
            if include_translation
            else None
        )
        return HFChatCopilotBundle(intent=intent_res, summary=summary_res, translation=trans_res)
