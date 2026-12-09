"""Dịch vụ phân tích báo cáo ngập cộng đồng qua Hugging Face Inference API (Lab 08).

Tuân thủ kiến trúc `Agent.md`:
- Chỉ chạy ở tầng `src/ai/`, tuyệt đối không thay đổi logic định tuyến tất định trong `src/deterministic/`.
- Đọc `HF_TOKEN` từ biến môi trường (`.env`), không lưu khóa bí mật trong mã nguồn.
- Mọi lời gọi mạng đều có `timeout`, xử lý HTTP 429 retry/backoff, kiểm tra rò rỉ khóa bí mật
  và có chế độ fallback ngoại tuyến để kiểm thử độc lập 100% không cần mạng.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from src.ai.guardrails import contains_secret_leak
from src.ai.hf_shared import (
    HFProviderStatus,
    get_hf_provider_status,
    get_report_topic_classifier,
    record_hf_provider_result,
)
from src.deterministic.spatial_utils import strip_vietnamese_accents

logger = logging.getLogger(__name__)

DEFAULT_SENTIMENT_MODEL = "tabularisai/multilingual-sentiment-analysis"
DEFAULT_ZERO_SHOT_MODEL = "facebook/bart-large-mnli"
DEFAULT_SUMMARIZATION_MODEL = "facebook/bart-large-cnn"
HF_INFERENCE_API_BASE = "https://api-inference.huggingface.co/models"

FLOOD_TOPIC_LABELS: Tuple[str, ...] = (
    "severe flooding blocking traffic",
    "high tide river overflow",
    "heavy rain slow drainage",
    "road dry and passable",
    "safe route inquiry",
)

TOPIC_DISPLAY_VI: Dict[str, str] = {
    "severe flooding blocking traffic": "Ngập sâu / Cản trở giao thông",
    "high tide river overflow": "Triều cường dâng cao",
    "heavy rain slow drainage": "Mưa lớn / Thoát nước chậm",
    "road dry and passable": "Đường khô ráo / Lưu thông bình thường",
    "safe route inquiry": "Hỏi tuyến đường tránh ngập",
}

SENTIMENT_URGENCY_VI: Dict[str, str] = {
    "very negative": "Khẩn cấp cao (Cảnh báo nặng)",
    "negative": "Cần lưu ý (Có trở ngại)",
    "neutral": "Trung lập / Thông tin cập nhật",
    "positive": "Khả quan / Thuận lợi",
    "very positive": "Rất thuận lợi / Thông thoáng",
}


def _is_offline_test_env() -> bool:
    return os.environ.get("PYTHON_DOTENV_DISABLED") == "1"


def load_hf_token_from_env() -> str:
    """Đọc `HF_TOKEN` từ `.env` hoặc biến môi trường (tắt tự động khi `PYTHON_DOTENV_DISABLED=1`)."""
    if not _is_offline_test_env():
        try:
            from dotenv import load_dotenv

            load_dotenv()
        except Exception:
            pass
    return os.environ.get("HF_TOKEN", "").strip()


def _normalize_classification_items(raw: Any) -> List[Dict[str, Any]]:
    """Chuẩn hóa đầu ra từ `InferenceClient` hoặc REST API thành `[{'label': str, 'score': float}]`."""
    if raw is None:
        return []
    if isinstance(raw, list) and raw and isinstance(raw[0], list):
        raw = raw[0]
    if isinstance(raw, dict) and "labels" in raw and "scores" in raw:
        pairs = zip(raw.get("labels", []), raw.get("scores", []))
        return [{"label": str(lbl), "score": float(sc)} for lbl, sc in pairs]

    items: List[Dict[str, Any]] = []
    if isinstance(raw, (list, tuple)):
        for elem in raw:
            if isinstance(elem, dict) and "label" in elem:
                items.append({"label": str(elem["label"]), "score": float(elem.get("score", 0.0))})
            elif hasattr(elem, "label") and hasattr(elem, "score"):
                items.append({"label": str(getattr(elem, "label")), "score": float(getattr(elem, "score"))})
    items.sort(key=lambda x: x["score"], reverse=True)
    return items


@dataclass
class HFReportAnalysis:
    """Kết quả phân tích 1 báo cáo/phản ánh ngập từ Hugging Face Inference API hoặc fallback."""

    text: str
    sentiment_label: str
    sentiment_score: float
    urgency_label_vi: str
    top_topic: str
    top_topic_vi: str
    top_topic_score: float
    topic_scores: List[Dict[str, Any]] = field(default_factory=list)
    source_mode: str = "Hugging Face InferenceClient"
    is_fallback: bool = False
    latency_ms: float = 0.0
    error: Optional[str] = None


@dataclass
class HFBatchSummary:
    """Thống kê tổng hợp nhiều báo cáo ngập cộng đồng (tương tự Example 1 & 3 tài liệu CT)."""

    total_reports: int
    passable_count: int
    passable_rate_pct: float
    urgent_count: int
    top_topics: List[Dict[str, Any]]
    summary_text: str
    source_mode: str
    is_fallback: bool
    analyses: List[HFReportAnalysis] = field(default_factory=list)


class HuggingFaceCommunityService:
    """Dịch vụ gọi Hugging Face Inference API (`InferenceClient` & HTTP fallback) cho báo cáo cộng đồng."""

    def __init__(
        self,
        token: Optional[str] = None,
        sentiment_model: str = DEFAULT_SENTIMENT_MODEL,
        zero_shot_model: str = DEFAULT_ZERO_SHOT_MODEL,
        summarization_model: str = DEFAULT_SUMMARIZATION_MODEL,
        timeout: float = 12.0,
        max_retries: int = 2,
        client_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._token = token.strip() if token is not None else load_hf_token_from_env()
        self.sentiment_model = sentiment_model
        self.zero_shot_model = zero_shot_model
        self.summarization_model = summarization_model
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self._client_factory = client_factory
        self._client: Any = None

    def is_configured(self) -> bool:
        """Trả True nếu đã cấu hình `HF_TOKEN` hợp lệ (khác giá trị mẫu rỗng)."""
        if not self._token:
            return False
        lowered = self._token.lower()
        return lowered not in {"hf_your_token_here", "your_huggingface_token_here", "none"}

    def get_provider_status(self) -> HFProviderStatus:
        """Trả trạng thái kết nối thực tế tới Hugging Face (nhận biết lỗi 402/401 đã cache)."""
        return get_hf_provider_status(
            is_configured=self.is_configured(),
            is_offline_env=_is_offline_test_env(),
        )

    def _get_client(self) -> Any:
        if _is_offline_test_env() and self._client_factory is None and self._client is None:
            raise RuntimeError("Môi trường kiểm thử offline (PYTHON_DOTENV_DISABLED=1).")
        if not self.is_configured() and self._client_factory is None:
            raise RuntimeError("Chưa cấu hình HF_TOKEN trong biến môi trường hoặc tệp .env.")
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory(token=self._token, timeout=self.timeout)
            else:
                from huggingface_hub import InferenceClient

                self._client = InferenceClient(token=self._token, timeout=self.timeout)
        return self._client

    def _safe_call(self, fn: Callable[[], Any]) -> Any:
        """Thực thi lời gọi Hugging Face API kèm retry khi gặp HTTP 429 (Rate Limit)."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                if "429" in msg and attempt < self.max_retries:
                    time.sleep(min(2.0, 0.5 * (attempt + 1)))
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return None

    def _assert_no_secret_leak(self, payload: Any) -> None:
        encoded = str(payload)
        if contains_secret_leak(encoded, (self._token,)):
            raise ValueError("Phát hiện dữ liệu nhạy cảm trong phản hồi từ nhà cung cấp.")

    def query_http_api(self, payload: Dict[str, Any], model_id: str) -> Any:
        """Gọi trực tiếp Hugging Face REST API (`Method 2` trong tài liệu CT)."""
        if _is_offline_test_env():
            raise RuntimeError("Tắt HTTP trực tiếp trong môi trường kiểm thử offline.")
        if not self.is_configured():
            raise RuntimeError("Thiếu HF_TOKEN.")
        url = f"{HF_INFERENCE_API_BASE}/{model_id}"
        headers = {"Authorization": f"Bearer {self._token}"}
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        if resp.status_code == 429:
            raise RuntimeError("HTTP 429 Rate limit exceeded")
        resp.raise_for_status()
        data = resp.json()
        self._assert_no_secret_leak(data)
        return data

    def discover_models(
        self,
        task: str = "text-classification",
        search: str = "sentiment",
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """Tìm kiếm model trên Hugging Face Hub qua `HfApi().list_models(...)` (Mục 5 tài liệu CT)."""
        if _is_offline_test_env():
            return []
        from huggingface_hub import HfApi

        api = HfApi(token=self._token or None)
        models = api.list_models(filter=task, search=search, sort="downloads", direction=-1, limit=limit)
        return [
            {
                "id": getattr(m, "id", ""),
                "downloads": getattr(m, "downloads", 0),
                "pipeline_tag": getattr(m, "pipeline_tag", task),
            }
            for m in models
        ]

    @staticmethod
    def _offline_sentiment(text: str) -> Tuple[str, float]:
        norm = strip_vietnamese_accents(text).lower()
        severe_kw = ("ngap sau", "ngap nang", "chet may", "tac duong", "ket xe", "nguy hiem", "terrible", "deep")
        warn_kw = ("ngap", "mua lon", "trieu cuong", "nuoc dang", "ngap nhe", "cham", "slow")
        safe_kw = ("kho rao", "rut nuoc", "binh thuong", "thong thoang", "an toan", "amazing", "good", "dry")
        if any(k in norm for k in severe_kw):
            return "Very Negative", 0.86
        if any(k in norm for k in warn_kw):
            return "Negative", 0.74
        if any(k in norm for k in safe_kw):
            return "Positive", 0.82
        return "Neutral", 0.65

    @staticmethod
    def _offline_topics(text: str, candidate_labels: Sequence[str]) -> List[Dict[str, Any]]:
        norm = strip_vietnamese_accents(text).lower()
        boosts: Dict[str, float] = {}
        if any(k in norm for k in ("ngap sau", "ngap nang", "ket xe", "chet may", "nua banh", "blocking")):
            boosts["severe flooding blocking traffic"] = 0.28
        if any(k in norm for k in ("trieu", "kenh", "song", "nuoc dang", "tide")):
            boosts["high tide river overflow"] = 0.25
        if any(k in norm for k in ("mua", "thoat nuoc", "rain", "dong nuoc")):
            boosts["heavy rain slow drainage"] = 0.22
        if any(k in norm for k in ("kho rao", "rut nuoc", "thong thoang", "binh thuong", "dry", "passable")):
            boosts["road dry and passable"] = 0.32
        if any(k in norm for k in ("duong nao", "tranh ngap", "di duoc khong", "hoi", "route", "?")):
            boosts["safe route inquiry"] = 0.24

        raw = get_report_topic_classifier().predict(
            text,
            candidate_labels=candidate_labels,
            rule_boosts=boosts,
            temperature=0.16,
        )
        return [{"label": str(item["label"]), "score": round(float(item["score"]), 4)} for item in raw]

    def analyze_report(
        self,
        text: str,
        candidate_labels: Sequence[str] = FLOOD_TOPIC_LABELS,
        force_offline: bool = False,
    ) -> HFReportAnalysis:
        """Phân tích đồng thời sắc thái/mức khẩn cấp và chủ đề của một báo cáo cộng đồng."""
        cleaned = " ".join(str(text or "").split()).strip()
        if not cleaned:
            raise ValueError("Nội dung báo cáo không được để trống.")

        started = time.perf_counter()
        skip_remote = self._client_factory is None and self.get_provider_status().should_skip_remote
        if not force_offline and not skip_remote and (self.is_configured() or self._client_factory is not None):
            try:
                client = self._get_client()
                raw_sent = self._safe_call(
                    lambda: client.text_classification(cleaned, model=self.sentiment_model)
                )
                self._assert_no_secret_leak(raw_sent)
                sent_items = _normalize_classification_items(raw_sent)

                raw_topics = self._safe_call(
                    lambda: client.zero_shot_classification(
                        cleaned,
                        candidate_labels=list(candidate_labels),
                        model=self.zero_shot_model,
                    )
                )
                self._assert_no_secret_leak(raw_topics)
                topic_items = _normalize_classification_items(raw_topics)

                if sent_items and topic_items:
                    if self._client_factory is None:
                        record_hf_provider_result(True)
                    s_lbl = sent_items[0]["label"]
                    s_score = round(float(sent_items[0]["score"]), 4)
                    t_lbl = topic_items[0]["label"]
                    t_score = round(float(topic_items[0]["score"]), 4)
                    return HFReportAnalysis(
                        text=cleaned,
                        sentiment_label=s_lbl,
                        sentiment_score=s_score,
                        urgency_label_vi=SENTIMENT_URGENCY_VI.get(s_lbl.lower(), s_lbl),
                        top_topic=t_lbl,
                        top_topic_vi=TOPIC_DISPLAY_VI.get(t_lbl, t_lbl),
                        top_topic_score=t_score,
                        topic_scores=topic_items,
                        source_mode="Hugging Face InferenceClient (Live)",
                        is_fallback=False,
                        latency_ms=round((time.perf_counter() - started) * 1000.0, 1),
                    )
            except Exception as exc:
                logger.warning("Hugging Face InferenceClient fallback: %s", exc)
                if self._client_factory is None:
                    record_hf_provider_result(False, str(exc))
                err_msg = str(exc)
        else:
            err_msg = None if force_offline else (
                self.get_provider_status().detail if skip_remote else "Chưa cấu hình HF_TOKEN"
            )

        s_lbl, s_score = self._offline_sentiment(cleaned)
        topic_items = self._offline_topics(cleaned, candidate_labels)
        t_lbl = topic_items[0]["label"] if topic_items else candidate_labels[0]
        t_score = topic_items[0]["score"] if topic_items else 0.5
        return HFReportAnalysis(
            text=cleaned,
            sentiment_label=s_lbl,
            sentiment_score=round(s_score, 4),
            urgency_label_vi=SENTIMENT_URGENCY_VI.get(s_lbl.lower(), s_lbl),
            top_topic=t_lbl,
            top_topic_vi=TOPIC_DISPLAY_VI.get(t_lbl, t_lbl),
            top_topic_score=round(float(t_score), 4),
            topic_scores=topic_items,
            source_mode="Chế độ mô phỏng ngoại tuyến (Offline Fallback)",
            is_fallback=True,
            latency_ms=round((time.perf_counter() - started) * 1000.0, 1),
            error=err_msg,
        )

    def summarize_reports(self, texts: Sequence[str], force_offline: bool = False) -> Tuple[str, bool]:
        """Tóm tắt tổng hợp chuỗi báo cáo cộng đồng qua `InferenceClient.summarization` hoặc fallback."""
        valid = [" ".join(str(t).split()) for t in texts if str(t).strip()]
        if not valid:
            return "Chưa có dữ liệu báo cáo cộng đồng để tóm tắt.", True

        combined = " ".join(valid)[:1800]
        skip_remote = self._client_factory is None and self.get_provider_status().should_skip_remote
        if not force_offline and not skip_remote and (self.is_configured() or self._client_factory is not None):
            try:
                client = self._get_client()
                raw = self._safe_call(
                    lambda: client.summarization(combined, model=self.summarization_model)
                )
                self._assert_no_secret_leak(raw)
                summary = (
                    raw.get("summary_text")
                    if isinstance(raw, dict)
                    else getattr(raw, "summary_text", None)
                )
                if isinstance(summary, str) and summary.strip():
                    if self._client_factory is None:
                        record_hf_provider_result(True)
                    return summary.strip(), False
            except Exception as exc:
                logger.warning("Hugging Face summarization fallback: %s", exc)
                if self._client_factory is None:
                    record_hf_provider_result(False, str(exc))

        return (
            f"Tổng hợp {len(valid)} phản ánh gần đây từ cộng đồng tại khu vực Nam Sài Gòn: "
            + "; ".join(valid[:3]),
            True,
        )

    def analyze_batch_reports(
        self,
        texts: Sequence[str],
        force_offline: bool = False,
    ) -> HFBatchSummary:
        """Phân tích hàng loạt báo cáo: tính tỷ lệ tuyến thông thoáng & top chủ đề ngập."""
        valid_texts = [str(t).strip() for t in texts if str(t).strip()]
        if not valid_texts:
            return HFBatchSummary(
                total_reports=0,
                passable_count=0,
                passable_rate_pct=0.0,
                urgent_count=0,
                top_topics=[],
                summary_text="Chưa có phản ánh cộng đồng nào được chọn.",
                source_mode="Chế độ mô phỏng ngoại tuyến (Offline Fallback)",
                is_fallback=True,
                analyses=[],
            )

        analyses: List[HFReportAnalysis] = []
        topic_mentions: Dict[str, Dict[str, Any]] = {}
        for item_text in valid_texts:
            res = self.analyze_report(item_text, force_offline=force_offline)
            analyses.append(res)
            for t_item in res.topic_scores[:2]:
                lbl = t_item["label"]
                sc = float(t_item["score"])
                if lbl not in topic_mentions:
                    topic_mentions[lbl] = {
                        "topic": lbl,
                        "topic_vi": TOPIC_DISPLAY_VI.get(lbl, lbl),
                        "count": 0,
                        "total_score": 0.0,
                    }
                topic_mentions[lbl]["count"] += 1
                topic_mentions[lbl]["total_score"] += sc

        top_topics: List[Dict[str, Any]] = []
        for data in topic_mentions.values():
            cnt = data["count"]
            top_topics.append(
                {
                    "topic": data["topic"],
                    "topic_vi": data["topic_vi"],
                    "count": cnt,
                    "avg_relevance": round(data["total_score"] / cnt, 3),
                }
            )
        top_topics.sort(key=lambda x: (x["count"], x["avg_relevance"]), reverse=True)

        passable_count = sum(
            1
            for a in analyses
            if a.top_topic == "road dry and passable"
            or a.sentiment_label.lower() in {"positive", "very positive"}
        )
        urgent_count = sum(
            1 for a in analyses if a.sentiment_label.lower() in {"negative", "very negative"}
        )
        passable_rate = round((passable_count / len(analyses)) * 100.0, 1)
        any_live = any(not a.is_fallback for a in analyses)

        if any_live and not force_offline:
            summary_text, _ = self.summarize_reports(valid_texts, force_offline=False)
            source_mode = "Hugging Face InferenceClient (Live)"
            is_fallback = False
        else:
            lead_topic = top_topics[0]["topic_vi"] if top_topics else "Thông tin giao thông"
            summary_text = (
                f"Đã phân tích {len(analyses)} báo cáo cộng đồng: "
                f"{urgent_count} phản ánh cần cảnh báo ngập, "
                f"{passable_count} phản ánh đường khô ráo/thuận lợi ({passable_rate}%). "
                f"Chủ đề nổi bật nhất: {lead_topic}."
            )
            source_mode = "Chế độ mô phỏng ngoại tuyến (Offline Fallback)"
            is_fallback = True

        return HFBatchSummary(
            total_reports=len(analyses),
            passable_count=passable_count,
            passable_rate_pct=passable_rate,
            urgent_count=urgent_count,
            top_topics=top_topics,
            summary_text=summary_text,
            source_mode=source_mode,
            is_fallback=is_fallback,
            analyses=analyses,
        )
