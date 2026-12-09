"""Tiện ích dùng chung cho các dịch vụ Hugging Face: cache trạng thái 402 và bộ phân loại TF-IDF cục bộ.

Tuân thủ `Agent.md`:
- Hoạt động hoàn toàn ở tầng `src/ai/`, không phụ thuộc mạng cho bộ phân loại cục bộ.
- Không lưu khóa bí mật; cache trạng thái chỉ lưu mã lỗi tóm tắt (`402`, `401`, `ok`).
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.deterministic.spatial_utils import strip_vietnamese_accents

_STATUS_LOCK = threading.Lock()
_PROVIDER_STATE: Dict[str, Any] = {
    "status": "unknown",  # "unknown" | "live_ok" | "payment_required_402" | "auth_error_401"
    "reason": "",
    "updated_at": 0.0,
}
_CACHE_TTL_SECONDS = 600.0


@dataclass(frozen=True)
class HFProviderStatus:
    """Trạng thái kết nối thực tế tới Hugging Face Inference Providers."""

    code: str  # "live_ok" | "payment_required_402" | "auth_error_401" | "missing_token" | "offline_env" | "unverified"
    label_vi: str
    detail: str
    should_skip_remote: bool


def record_hf_provider_result(ok: bool, error: Optional[str] = None) -> None:
    """Cập nhật bộ đệm trạng thái gọi HF API để tránh lặp lại lỗi 402/401 gây trễ."""
    now = time.monotonic()
    with _STATUS_LOCK:
        if ok:
            _PROVIDER_STATE.update({"status": "live_ok", "reason": "", "updated_at": now})
            return
        err = str(error or "")
        low = err.lower()
        if "402" in low or "payment required" in low or "pre-paid credits" in low:
            _PROVIDER_STATE.update(
                {
                    "status": "payment_required_402",
                    "reason": "Tài khoản Hugging Face miễn phí đã hết hạn mức Inference Providers (HTTP 402).",
                    "updated_at": now,
                }
            )
        elif "401" in low or "unauthorized" in low or "invalid token" in low:
            _PROVIDER_STATE.update(
                {
                    "status": "auth_error_401",
                    "reason": "HF_TOKEN không hợp lệ hoặc đã hết hạn (HTTP 401).",
                    "updated_at": now,
                }
            )


def reset_hf_provider_status() -> None:
    """Xóa cache trạng thái để cho phép thử kết nối lại Hugging Face API."""
    with _STATUS_LOCK:
        _PROVIDER_STATE.update({"status": "unknown", "reason": "", "updated_at": 0.0})


def get_hf_provider_status(*, is_configured: bool, is_offline_env: bool) -> HFProviderStatus:
    """Trả trạng thái trung thực cho UI và logic quyết định bỏ qua gọi mạng 402."""
    if is_offline_env:
        return HFProviderStatus(
            code="offline_env",
            label_vi="Chế độ kiểm thử ngoại tuyến",
            detail="PYTHON_DOTENV_DISABLED=1 — chạy Local ML và fallback cục bộ.",
            should_skip_remote=True,
        )
    if not is_configured:
        return HFProviderStatus(
            code="missing_token",
            label_vi="Chưa cấu hình HF_TOKEN",
            detail="Đang chạy Local ML (TF-IDF) và Free Fallback.",
            should_skip_remote=True,
        )

    now = time.monotonic()
    with _STATUS_LOCK:
        status = str(_PROVIDER_STATE["status"])
        reason = str(_PROVIDER_STATE["reason"])
        age = now - float(_PROVIDER_STATE["updated_at"])

    if status != "unknown" and age > _CACHE_TTL_SECONDS:
        reset_hf_provider_status()
        status = "unknown"
        reason = ""

    if status == "live_ok":
        return HFProviderStatus(
            code="live_ok",
            label_vi="Hugging Face API đang hoạt động",
            detail="Kết nối trực tiếp tới Hugging Face Inference Providers thành công.",
            should_skip_remote=False,
        )
    if status == "payment_required_402":
        return HFProviderStatus(
            code="payment_required_402",
            label_vi="HF Free hết hạn mức (HTTP 402) → Tự chuyển AI miễn phí",
            detail=reason,
            should_skip_remote=True,
        )
    if status == "auth_error_401":
        return HFProviderStatus(
            code="auth_error_401",
            label_vi="HF_TOKEN không hợp lệ (HTTP 401) → Tự chuyển AI miễn phí",
            detail=reason,
            should_skip_remote=True,
        )
    return HFProviderStatus(
        code="unverified",
        label_vi="Đã nhận HF_TOKEN (chưa thử gọi)",
        detail="Sẽ thử Hugging Face API ở lượt đầu; nếu gặp 402 tự chuyển sang Local ML + Free LLM.",
        should_skip_remote=False,
    )


def _normalize_vi(text: str) -> str:
    return " ".join(strip_vietnamese_accents(str(text or "")).lower().split())


def _softmax(scores: Dict[str, float], temperature: float = 0.18) -> List[Tuple[str, float]]:
    if not scores:
        return []
    temp = max(0.05, float(temperature))
    max_v = max(scores.values())
    exps = {k: math.exp((v - max_v) / temp) for k, v in scores.items()}
    total = sum(exps.values()) or 1.0
    ranked = [(k, round(v / total, 4)) for k, v in exps.items()]
    ranked.sort(key=lambda item: item[1], reverse=True)
    return ranked


class LocalIntentTopicClassifier:
    """Bộ phân loại cục bộ bằng scikit-learn TF-IDF (word + char n-gram) + Softmax calibration.

    Hoạt động 0đ, không cần GPU hay internet, tốc độ < 5ms. Nếu môi trường thiếu `scikit-learn`,
    tự động rơi về chấm điểm trùng khớp token thuần Python.
    """

    def __init__(self, prototypes: Dict[str, Sequence[str]]) -> None:
        self._labels: List[str] = list(prototypes.keys())
        self._corpus_labels: List[str] = []
        self._corpus_texts: List[str] = []
        for label, samples in prototypes.items():
            for s in samples:
                norm = _normalize_vi(s)
                if norm:
                    self._corpus_labels.append(label)
                    self._corpus_texts.append(norm)

        self._use_sklearn = False
        self._word_vec = None
        self._char_vec = None
        self._word_matrix = None
        self._char_matrix = None
        self._build_index()

    def _build_index(self) -> None:
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer

            self._word_vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
            self._char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
            self._word_matrix = self._word_vec.fit_transform(self._corpus_texts)
            self._char_matrix = self._char_vec.fit_transform(self._corpus_texts)
            self._use_sklearn = True
        except Exception:
            self._use_sklearn = False

    def predict(
        self,
        text: str,
        *,
        candidate_labels: Optional[Sequence[str]] = None,
        rule_boosts: Optional[Dict[str, float]] = None,
        temperature: float = 0.16,
    ) -> List[Dict[str, object]]:
        """Trả danh sách `[{'label': str, 'score': float}]` đã sắp giảm dần và chuẩn hóa xác suất."""
        norm = _normalize_vi(text)
        active_labels = list(candidate_labels) if candidate_labels else list(self._labels)
        raw_scores: Dict[str, float] = {lbl: 0.0 for lbl in active_labels}

        if norm and self._use_sklearn and self._word_vec is not None and self._char_vec is not None:
            from sklearn.metrics.pairwise import cosine_similarity

            q_w = self._word_vec.transform([norm])
            q_c = self._char_vec.transform([norm])
            sim_w = cosine_similarity(q_w, self._word_matrix)[0]
            sim_c = cosine_similarity(q_c, self._char_matrix)[0]
            combined = 0.65 * sim_w + 0.35 * sim_c

            per_label_vals: Dict[str, List[float]] = {lbl: [] for lbl in active_labels}
            for idx, lbl in enumerate(self._corpus_labels):
                if lbl in per_label_vals:
                    per_label_vals[lbl].append(float(combined[idx]))
            for lbl, vals in per_label_vals.items():
                if vals:
                    vals.sort(reverse=True)
                    top_k = vals[:2]
                    raw_scores[lbl] = sum(top_k) / len(top_k)
        elif norm:
            q_tokens = set(norm.split())
            for idx, lbl in enumerate(self._corpus_labels):
                if lbl not in raw_scores:
                    continue
                s_tokens = set(self._corpus_texts[idx].split())
                overlap = len(q_tokens & s_tokens) / max(1, len(q_tokens | s_tokens))
                raw_scores[lbl] = max(raw_scores[lbl], overlap)

        if rule_boosts:
            for lbl, boost in rule_boosts.items():
                if lbl in raw_scores:
                    raw_scores[lbl] += float(boost)

        ranked = _softmax(raw_scores, temperature=temperature)
        return [{"label": lbl, "score": sc} for lbl, sc in ranked]


CHAT_INTENT_PROTOTYPES: Dict[str, Tuple[str, ...]] = {
    "flood-aware route planning": (
        "tu crescent mall di nguyen thi thap bang xe may luc mua lon co ngap khong",
        "tim duong tranh ngap tu lotte mart quan 7 den dai hoc ton duc thang",
        "chi duong tu cau kenh te qua rmit bang xe tay ga",
        "lo trinh an toan tu phu my hung ve quan 8 khi troi mua",
        "di tu nguyen huu tho den le van luong bang o to nen di duong nao",
        "find safe flood aware route from district 7 to district 8 by scooter",
        "tuyen duong it ngap nhat di lam buoi chieu",
    ),
    "weather rain and tide forecast inquiry": (
        "tinh hinh mua va dinh trieu cuong quan 7 hom nay the nao",
        "du bao thoi tiet nha be may gio mua to bao nhieu mm",
        "hom nay co trieu cuong khong dinh trieu tram phu an luc may gio",
        "chieu nay quan 8 co mua lon khong",
        "weather forecast rain and high tide level in district 7 today",
        "luong mua open meteo va lich trieu cuong hom nay",
    ),
    "road flood status and hotspot check": (
        "duong huynh tan phat co hay ngap khong diem ngap lich su",
        "tinh hinh ngap duong tran xuan soan va le van luong",
        "khu vuc quan 7 co nhung diem nao hay bi ngap sau",
        "kiem tra diem ngap do sau lich su tai nha be",
        "nguyen van linh doan nao hay ngap khi mua",
        "flood hotspot history and road water depth status in district 7",
    ),
    "community flood report submission": (
        "bao ngap duong huynh tan phat doan phu thuan dang ngap sau 35 cm",
        "phan anh duong tran xuan soan nuoc dang ngap nua banh xe chet may",
        "gui bao cao ngap tai 120 le van luong ngap nhe khoang 15 cm",
        "bao cao tinh trang duong dang ngap nang ket xe khong di duoc",
        "duong nguyen huu tho hien da kho rao rut nuoc di lai binh thuong",
        "submit community flood report road flooded 40 cm blocking traffic",
    ),
    "assistant usage help and greeting": (
        "xin chao ban la ai ban giup duoc gi",
        "huong dan su dung tro ly tim duong tranh ngap",
        "cam on ban nhe ok cho minh hoi cach dung app",
        "hello hi how to use this flood aware assistant",
        "app nay co nhung tinh nang gi vay",
    ),
}

FLOOD_TOPIC_PROTOTYPES: Dict[str, Tuple[str, ...]] = {
    "severe flooding blocking traffic": (
        "duong huynh tan phat ngap sau nua banh xe chet may hang loat ket xe",
        "ngap nang 40 cm 50 cm khong di qua duoc tac duong nguy hiem",
        "severe deep flooding blocking traffic stalled scooters",
    ),
    "high tide river overflow": (
        "tran xuan soan trieu cuong dang cao nuoc song kenh tran len mat duong",
        "dinh trieu tram phu an 1.7m gay ngap ven kenh te",
        "high tide river overflow along canal road",
    ),
    "heavy rain slow drainage": (
        "mua lon keo dai cong thoat nuoc cham dong nuoc ngap nhe 15 cm",
        "troi mua to nuoc rut cham chay xe cham",
        "heavy rain slow drainage shallow standing water",
    ),
    "road dry and passable": (
        "dai lo nguyen van linh hien da kho rao rut nuoc luu thong binh thuong",
        "duong thong thoang an toan khong con ngap di lai tot",
        "road dry and passable normal traffic flow",
    ),
    "safe route inquiry": (
        "hoi duong nao tranh ngap di tu quan 7 qua quan 8 duoc khong",
        "nen di tuyen nao an toan cho xe tay ga",
        "asking for safe route recommendation to avoid flood",
    ),
}

_CHAT_CLASSIFIER: Optional[LocalIntentTopicClassifier] = None
_REPORT_CLASSIFIER: Optional[LocalIntentTopicClassifier] = None


def get_chat_intent_classifier() -> LocalIntentTopicClassifier:
    """Singleton bộ phân loại ý định Chat bằng TF-IDF cục bộ."""
    global _CHAT_CLASSIFIER
    if _CHAT_CLASSIFIER is None:
        _CHAT_CLASSIFIER = LocalIntentTopicClassifier(CHAT_INTENT_PROTOTYPES)
    return _CHAT_CLASSIFIER


def get_report_topic_classifier() -> LocalIntentTopicClassifier:
    """Singleton bộ phân loại chủ đề báo ngập bằng TF-IDF cục bộ."""
    global _REPORT_CLASSIFIER
    if _REPORT_CLASSIFIER is None:
        _REPORT_CLASSIFIER = LocalIntentTopicClassifier(FLOOD_TOPIC_PROTOTYPES)
    return _REPORT_CLASSIFIER
