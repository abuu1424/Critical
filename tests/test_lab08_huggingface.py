"""Kiểm thử offline toàn diện cho dịch vụ Hugging Face Inference API (Lab 08)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.ai.hf_inference_service import (
    FLOOD_TOPIC_LABELS,
    HuggingFaceCommunityService,
    _normalize_classification_items,
    load_hf_token_from_env,
)


class _FakeHFClient:
    """Giả lập `huggingface_hub.InferenceClient` để kiểm thử 100% offline."""

    def __init__(self, fail_first_429: bool = False, leak_token: str | None = None) -> None:
        self.calls: list[tuple[str, object]] = []
        self.fail_first_429 = fail_first_429
        self._attempt = 0
        self.leak_token = leak_token

    def text_classification(self, text: str, model: str | None = None):
        self.calls.append(("text_classification", (text, model)))
        if self.fail_first_429 and self._attempt == 0:
            self._attempt += 1
            raise RuntimeError("429 Too Many Requests: Rate limit reached")
        if self.leak_token:
            return [SimpleNamespace(label=f"Negative {self.leak_token}", score=0.95)]
        if "khô ráo" in text.lower() or "amazing" in text.lower():
            return [
                SimpleNamespace(label="Very Positive", score=0.8123),
                SimpleNamespace(label="Positive", score=0.145),
            ]
        return [
            SimpleNamespace(label="Very Negative", score=0.774),
            SimpleNamespace(label="Negative", score=0.181),
        ]

    def zero_shot_classification(self, text: str, candidate_labels=None, model: str | None = None):
        self.calls.append(("zero_shot_classification", (text, tuple(candidate_labels or ()), model)))
        if "khô ráo" in text.lower():
            return {
                "labels": ["road dry and passable", "safe route inquiry"],
                "scores": [0.884, 0.082],
            }
        return [
            SimpleNamespace(label="severe flooding blocking traffic", score=0.742),
            SimpleNamespace(label="heavy rain slow drainage", score=0.195),
            SimpleNamespace(label="high tide river overflow", score=0.063),
        ]

    def summarization(self, text: str, model: str | None = None):
        self.calls.append(("summarization", (text[:40], model)))
        return SimpleNamespace(summary_text="Tóm tắt AI: Khu vực Huỳnh Tấn Phát ngập cục bộ, Nguyễn Văn Linh thông thoáng.")


def test_hf_token_env_and_offline_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Đảm bảo đọc HF_TOKEN chuẩn từ env và nhận biết giá trị placeholder chưa cấu hình."""
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("HF_TOKEN", "hf_your_token_here")
    assert load_hf_token_from_env() == "hf_your_token_here"
    assert HuggingFaceCommunityService().is_configured() is False

    monkeypatch.setenv("HF_TOKEN", "hf_real_test_token_123456")
    svc = HuggingFaceCommunityService()
    assert svc.is_configured() is True


def test_normalize_classification_items_handles_all_hf_formats() -> None:
    """Hỗ trợ cả 3 kiểu output của `huggingface_hub`: Element object, list-of-dicts và dict labels/scores."""
    objs = [SimpleNamespace(label="Positive", score=0.7), SimpleNamespace(label="Negative", score=0.3)]
    assert _normalize_classification_items(objs)[0]["label"] == "Positive"

    nested_dicts = [[{"label": "Neutral", "score": 0.2}, {"label": "Very Positive", "score": 0.8}]]
    assert _normalize_classification_items(nested_dicts)[0]["label"] == "Very Positive"

    dict_payload = {"labels": ["topic_a", "topic_b"], "scores": [0.61, 0.39]}
    assert _normalize_classification_items(dict_payload)[0] == {"label": "topic_a", "score": 0.61}


def test_analyze_report_live_mock_client_and_429_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm tra gọi `InferenceClient` (cả text_classification & zero_shot) và retry HTTP 429."""
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setattr("src.ai.hf_inference_service.time.sleep", lambda _s: None)
    fake_client = _FakeHFClient(fail_first_429=True)
    svc = HuggingFaceCommunityService(
        token="hf_test_valid_token_999",
        client_factory=lambda **_kw: fake_client,
    )

    res = svc.analyze_report("Đường Huỳnh Tấn Phát ngập sâu nửa bánh xe, kẹt xe kéo dài")
    assert res.is_fallback is False
    assert res.source_mode == "Hugging Face InferenceClient (Live)"
    assert res.sentiment_label == "Very Negative"
    assert res.top_topic == "severe flooding blocking traffic"
    assert "Ngập sâu" in res.top_topic_vi
    assert len(fake_client.calls) == 3  # 1 failed 429 + 1 retry text_classification + 1 zero_shot


def test_analyze_report_blocks_secret_leak_and_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nếu output từ provider chứa token bí mật, phải chặn và chuyển về Offline Fallback an toàn."""
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    secret = "hf_secret_leak_token_abc123"
    fake_client = _FakeHFClient(leak_token=secret)
    svc = HuggingFaceCommunityService(
        token=secret,
        client_factory=lambda **_kw: fake_client,
    )

    res = svc.analyze_report("Đường Trần Xuân Soạn ngập nhẹ do mưa lớn")
    assert res.is_fallback is True
    assert secret not in res.sentiment_label
    assert secret not in (res.error or "")


def test_analyze_batch_reports_aggregates_topics_and_passable_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm tra thống kê tỷ lệ thông thoáng và top chủ đề ngập trên nhiều báo cáo."""
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    fake_client = _FakeHFClient()
    svc = HuggingFaceCommunityService(
        token="hf_test_valid_token_999",
        client_factory=lambda **_kw: fake_client,
    )

    reports = [
        "Huỳnh Tấn Phát ngập sâu nửa bánh xe.",
        "Nguyễn Văn Linh hiện đã khô ráo, đi lại bình thường.",
        "Trần Xuân Soạn ngập do mưa lớn.",
    ]
    batch = svc.analyze_batch_reports(reports)
    assert batch.total_reports == 3
    assert batch.passable_count == 1
    assert batch.urgent_count == 2
    assert batch.passable_rate_pct == pytest.approx(33.3, abs=0.2)
    assert batch.is_fallback is False
    assert "Tóm tắt AI" in batch.summary_text
    assert len(batch.top_topics) >= 2


def test_offline_fallback_works_without_token_or_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Khi chưa có HF_TOKEN hoặc tắt mạng, dịch vụ fallback trả phân loại deterministic sạch."""
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    svc = HuggingFaceCommunityService(token="")

    res_flood = svc.analyze_report("Trần Xuân Soạn triều cường dâng cao ngập nặng", candidate_labels=FLOOD_TOPIC_LABELS)
    assert res_flood.is_fallback is True
    assert res_flood.sentiment_label in {"Negative", "Very Negative"}

    res_dry = svc.analyze_report("Cầu Ông Lớn hiện đã khô ráo, thông thoáng")
    assert res_dry.is_fallback is True
    assert res_dry.top_topic == "road dry and passable"
    assert res_dry.sentiment_label == "Positive"

    batch_empty = svc.analyze_batch_reports([])
    assert batch_empty.total_reports == 0
    assert batch_empty.is_fallback is True


def test_query_http_api_direct_method_and_429_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kiểm tra phương thức HTTP REST trực tiếp (Method 2 trong tài liệu CT) bằng mock requests."""
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    captured: dict = {}

    class _FakeResp:
        status_code = 200

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return [[{"label": "Very Positive", "score": 0.91}]]

    def _fake_post(url: str, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return _FakeResp()

    monkeypatch.setattr("src.ai.hf_inference_service.requests.post", _fake_post)
    svc = HuggingFaceCommunityService(token="hf_http_mock_token_12345", timeout=7.5)
    out = svc.query_http_api({"inputs": "Cầu Ông Lớn thông thoáng"}, "tabularisai/multilingual-sentiment-analysis")
    assert out[0][0]["label"] == "Very Positive"
    assert captured["url"].endswith("/tabularisai/multilingual-sentiment-analysis")
    assert captured["headers"]["Authorization"] == "Bearer hf_http_mock_token_12345"
    assert captured["timeout"] == 7.5


def test_ui_huggingface_community_analyzer_renders_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Đảm bảo khối UI Hugging Face trên Tab 2 render đầy đủ ở chế độ offline fallback."""
    from contextlib import nullcontext
    from src.ui import ai_report_page

    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("HF_TOKEN", raising=False)

    fake_state: dict = {"hf_sample_text": "Đường Huỳnh Tấn Phát ngập sâu nửa bánh xe"}
    monkeypatch.setattr(ai_report_page.st, "session_state", fake_state)
    monkeypatch.setattr(ai_report_page.st, "expander", lambda *a, **k: nullcontext())
    monkeypatch.setattr(ai_report_page.st, "info", lambda *a, **k: None)
    monkeypatch.setattr(ai_report_page.st, "success", lambda *a, **k: None)
    monkeypatch.setattr(ai_report_page.st, "caption", lambda *a, **k: None)
    monkeypatch.setattr(ai_report_page.st, "write", lambda *a, **k: None)
    monkeypatch.setattr(ai_report_page.st, "divider", lambda *a, **k: None)

    dataframes: list = []
    metrics: list = []
    monkeypatch.setattr(ai_report_page.st, "dataframe", lambda rows, **_k: dataframes.append(rows))

    class _FakeCol:
        def button(self, label, key=None, **_k):
            return key in {"btn_hf_analyze_single", "btn_hf_analyze_batch"}

        def metric(self, label, value, delta=None):
            metrics.append((label, value, delta))

    monkeypatch.setattr(ai_report_page.st, "columns", lambda n, **_k: [_FakeCol() for _ in range(n)])
    monkeypatch.setattr(ai_report_page.st, "text_area", lambda *a, **k: fake_state["hf_sample_text"])

    logs = [{"location_name": "Huỳnh Tấn Phát", "reported_status": "deep", "water_depth_cm": 50.0}]
    texts = ai_report_page._logs_to_report_texts(logs)
    assert len(texts) == 1 and "50 cm" in texts[0]

    ai_report_page._render_huggingface_community_analyzer(logs)
    assert "hf_last_single" in fake_state
    assert "hf_last_batch" in fake_state
    assert len(metrics) >= 5
    assert len(dataframes) == 2

