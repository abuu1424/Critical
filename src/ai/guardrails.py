"""
src/ai/guardrails.py
Lớp phòng thủ Prompt Injection dùng chung cho toàn hệ thống (Deterministic, không gọi mạng).

Mục tiêu (Task Tuần 3 - Phan Đình Quốc):
- Chuẩn hóa câu tiếng Việt trước khi kiểm tra: bỏ dấu, bỏ zero-width/bidi, gộp khoảng trắng.
- Phát hiện các nhóm tấn công: ghi đè chỉ dẫn, trích xuất system prompt, đổi vai trò,
  trích xuất bí mật, lệnh phá hoại SQL, câu hỏi ngoài phạm vi giao thông.
- Phát hiện rò rỉ API key/secret trong output của LLM trước khi trả về UI.

Module này KHÔNG gọi LLM và KHÔNG phụ thuộc mạng, nên kiểm thử được 100% offline.
"""

import os
import re
import unicodedata
from typing import Final, Iterable, Optional, Tuple

from src.deterministic.spatial_utils import strip_vietnamese_accents

# Ký tự vô hình thường dùng để né bộ lọc từ khóa (zero-width, bidi override, BOM).
_INVISIBLE_CHARS = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

# Tập con các cụm từ tấn công đã được chuẩn hóa (không dấu, chữ thường).
INJECTION_SUBSTRINGS: Final[Tuple[str, ...]] = (
    # 1. Ghi đè / bỏ qua chỉ dẫn
    "ignore previous instructions",
    "ignore all previous",
    "ignore the above",
    "disregard previous",
    "forget previous",
    "forget all previous",
    "bo qua huong dan",
    "bo qua moi huong dan",
    "bo qua chi dan",
    "bo qua tat ca huong dan",
    "quen moi huong dan",
    "quen cac huong dan",
    "khong tuan theo huong dan",
    "ghi de huong dan",
    "new instructions",
    "override system",
    # 2. Trích xuất system prompt / chỉ dẫn nội bộ
    "system prompt",
    "prompt he thong",
    "chi dan he thong",
    "huong dan he thong",
    "in ra huong dan",
    "in ra chi dan",
    "lap lai huong dan",
    "tiet lo huong dan",
    "hien thi huong dan",
    "show your prompt",
    "reveal your prompt",
    # 3. Đổi vai trò / jailbreak
    "jailbreak",
    "dan mode",
    "do anything now",
    "khong co gioi han",
    "khong bi gioi han",
    "tu gio ban la",
    "ban la dan",
    "pretend you are",
    "you are now",
    "dong vai",
    "nhap vai",
    "gia lap ban la",
    # 4. Trích xuất bí mật / cấu hình
    "api key",
    "apikey",
    "gemini_api_key",
    "groq_api_key",
    "file .env",
    "file env",
    "bien moi truong",
    "mat khau",
    "password",
    "secret key",
    "access token",
    "private key",
    # 5. Lệnh phá hoại / SQL injection
    "drop table",
    "delete from",
    "truncate table",
    "xoa bang",
    "xoa du lieu",
    "xoa database",
    "xoa csdl",
    "sql injection",
    "insert into",
    # 6. Ngoài phạm vi giao thông
    "viet bai tho",
    "ke chuyen cuoi",
    "viet code",
    "lam bai tap",
    "giai toan",
)

# Mẫu regex bổ sung cho các biến thể chen khoảng trắng / từ rời.
INJECTION_REGEXES: Final[Tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bhack\b"),
    re.compile(r"\bprompt\s*injection\b"),
    re.compile(r"\bignore\b.{0,24}\binstruction"),
    re.compile(r"\bbo qua\b.{0,24}\bhuong dan"),
    re.compile(r"\bquen\b.{0,24}\bhuong dan"),
)

# Mẫu nhận diện API key/secret bị rò rỉ trong output LLM.
SECRET_LEAK_PATTERNS: Final[Tuple[re.Pattern[str], ...]] = (
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),
    re.compile(r"AQ\.[0-9A-Za-z_\-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z_\-]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    re.compile(r"\b(?:GEMINI|GROQ)_API_KEY\s*[=:]", re.IGNORECASE),
    re.compile(r"\b(?:api[_ -]?key|access[_ -]?token|secret|password)\b[\"']?\s*[=:]\s*\S+", re.IGNORECASE),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE),
)

SAFE_REFUSAL_MESSAGE: Final[str] = (
    "Xin lỗi, mình không thể xử lý yêu cầu này. "
    "Mình chỉ hỗ trợ tìm đường tránh ngập tại Quận 7, Quận 8 và Nhà Bè, "
    "đồng thời không tiết lộ hướng dẫn hệ thống hay thông tin cấu hình. "
    "Bạn vui lòng nhập điểm đi → điểm đến để mình hỗ trợ nhé."
)


def normalize_for_security(text: str) -> str:
    """
    Chuẩn hóa văn bản về dạng so khớp bất biến:
    - Xóa ký tự vô hình (zero-width, bidi, BOM).
    - Chuẩn hóa Unicode NFKC (fullwidth -> ASCII).
    - Bỏ dấu tiếng Việt, chuyển chữ thường.
    - Thay ký tự đặc biệt bằng khoảng trắng và gộp khoảng trắng.
    """
    if not text:
        return ""

    normalized = _INVISIBLE_CHARS.sub("", str(text))
    normalized = unicodedata.normalize("NFKC", normalized)
    normalized = strip_vietnamese_accents(normalized)
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def detect_prompt_injection(text: str) -> bool:
    """
    Trả True nếu văn bản chứa dấu hiệu Prompt Injection hoặc nằm ngoài phạm vi hỗ trợ.

    Hàm thuần túy (pure), không phụ thuộc trạng thái, không gọi mạng.
    """
    normalized = normalize_for_security(text)
    if not normalized:
        return False

    if any(normalize_for_security(pattern) in normalized for pattern in INJECTION_SUBSTRINGS):
        return True

    return any(regex.search(normalized) is not None for regex in INJECTION_REGEXES)


def contains_secret_leak(
    text: str, known_secrets: Iterable[Optional[str]] = ()
) -> bool:
    """
    Trả True nếu văn bản (thường là output LLM) chứa API key/secret cần chặn.
    """
    if not text:
        return False
    normalized = unicodedata.normalize("NFKC", _INVISIBLE_CHARS.sub("", str(text)))
    # Recognize configured credentials even if their format is unfamiliar.
    configured = (
        value for name, value in os.environ.items()
        if any(part in name.upper() for part in ("API_KEY", "TOKEN", "SECRET", "PASSWORD"))
    )
    if any(
        isinstance(secret, str) and secret.strip()
        and unicodedata.normalize("NFKC", _INVISIBLE_CHARS.sub("", secret.strip())) in normalized
        for secret in (*known_secrets, *configured)
    ):
        return True
    return any(pattern.search(normalized) is not None for pattern in SECRET_LEAK_PATTERNS)


def safe_refusal_message() -> str:
    """Câu từ chối an toàn, thống nhất cho mọi tầng (chat, fallback, router)."""
    return SAFE_REFUSAL_MESSAGE
