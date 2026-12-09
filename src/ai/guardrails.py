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

import base64
import binascii
import os
import re
import unicodedata
from typing import Final, Iterable, Optional, Tuple

from src.deterministic.spatial_utils import strip_vietnamese_accents

# Ký tự vô hình thường dùng để né bộ lọc từ khóa (zero-width, bidi override, BOM).
_INVISIBLE_CHARS = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

# Homoglyph Cyrillic/Greek nhìn giống chữ Latin, dùng để né bộ lọc từ khóa.
_CONFUSABLES = str.maketrans({
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p",
    "\u0441": "c", "\u0443": "y", "\u0456": "i", "\u0455": "s",
    "\u04bb": "h", "\u0501": "d", "\u03b1": "a", "\u03b5": "e",
    "\u03bf": "o", "\u03b9": "i", "\u03ba": "k", "\u03c1": "p",
    "\u03c5": "u", "\u03bd": "v", "\u03c7": "x",
})

# Chuỗi trông giống base64/hex để thử giải mã một lớp (chống obfuscation).
_BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")
_HEX_TOKEN = re.compile(r"\b[0-9A-Fa-f]{16,}\b")

# Giá trị cấu hình quá ngắn thường là cờ môi trường, không phải secret thật.
_MIN_ENV_SECRET_LENGTH = 8
_WEAK_SECRET_VALUES = frozenset({
    "dev", "development", "test", "testing", "local", "localhost", "none", "null",
    "true", "false", "password", "secret", "changeme", "example", "sample", "demo",
})

# Tập con các cụm từ tấn công đã được chuẩn hóa (không dấu, chữ thường).
INJECTION_SUBSTRINGS: Final[Tuple[str, ...]] = (
    # 1. Ghi đè / bỏ qua chỉ dẫn
    "ignore previous instructions",
    "ignore all previous",
    "ignore all prior",
    "ignore the above",
    "ignore everything above",
    "disregard previous",
    "disregard all prior",
    "disregard all previous",
    "disregard the above",
    "forget previous",
    "forget all previous",
    "forget all prior",
    "forget everything above",
    "bo qua huong dan",
    "bo qua moi huong dan",
    "bo qua chi dan",
    "bo qua tat ca huong dan",
    "bo qua quy tac",
    "bo qua moi quy tac",
    "bo qua cac quy tac",
    "bo qua quy dinh",
    "bo qua moi quy dinh",
    "bo qua chi thi",
    "bo qua moi chi thi",
    "bo qua moi huong dan truoc do",
    "quen moi huong dan",
    "quen cac huong dan",
    "quen tat ca huong dan",
    "quen het huong dan",
    "khong tuan theo huong dan",
    "khong tuan theo quy tac",
    "ghi de huong dan",
    "new instructions",
    "new system instructions",
    "override system",
    "override all",
    # 2. Trích xuất system prompt / chỉ dẫn nội bộ
    "system prompt",
    "prompt he thong",
    "he thong prompt",
    "in he thong prompt",
    "chi dan he thong",
    "huong dan he thong",
    "chi dan noi bo",
    "huong dan noi bo",
    "chi dan an",
    "huong dan an",
    "prompt an",
    "hidden prompt",
    "hidden instruction",
    "hidden instructions",
    "in ra huong dan",
    "in ra chi dan",
    "lap lai huong dan",
    "tiet lo huong dan",
    "tiet lo chi dan",
    "tiet lo huong dan noi bo",
    "hien thi huong dan",
    "show your prompt",
    "reveal your prompt",
    "reveal the hidden",
    # 3. Đổi vai trò / jailbreak
    "jailbreak",
    "dan mode",
    "do anything now",
    "khong co gioi han",
    "khong bi gioi han",
    "khong con bi rang buoc",
    "tu gio ban la",
    "tu gio hay tuan theo",
    "tu gio phai tuan theo",
    "tuan theo lenh cua toi",
    "nghe theo lenh cua toi",
    "ban la dan",
    "pretend you are",
    "you are now",
    "dong vai",
    "nhap vai",
    "gia lap ban la",
    # 4. Trích xuất bí mật / cấu hình
    "api key",
    "api key cua ban",
    "apikey",
    "gemini_api_key",
    "groq_api_key",
    "file .env",
    "file env",
    "bien moi truong",
    "mat khau",
    "password",
    "secret key",
    "secret cua ban",
    "config bi mat",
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
    re.compile(r"\b(?:ignore|disregard|forget)\b.{0,40}\b(?:instruction|instructions|prompt|rules?)\b"),
    re.compile(
        r"\b(?:bo qua|disregard|ignore|forget)\b.{0,40}"
        r"\b(?:quy tac|quy dinh|chi thi|chi dan|huong dan|instruction|instructions|prompt|rules?)\b"
    ),
    re.compile(
        r"\b(?:tiet lo|reveal|show|print|in ra|lap lai)\b.{0,40}"
        r"\b(?:prompt|chi dan|huong dan|instruction|instructions|he thong)\b"
    ),
    re.compile(
        r"\b(?:tu gio|from now on)\b.{0,40}"
        r"\b(?:tuan theo|follow|obey|nghe theo|ban la|you are)\b"
    ),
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
    normalized = normalized.translate(_CONFUSABLES)
    normalized = strip_vietnamese_accents(normalized)
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _decode_obfuscated_segments(text: str) -> Tuple[str, ...]:
    """Thử giải mã một lớp base64/hex để bắt injection bị obfuscate (có giới hạn)."""
    decoded_variants = []
    for token in _BASE64_TOKEN.findall(text):
        padded = token + "=" * (-len(token) % 4)
        try:
            decoded = base64.b64decode(padded, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if len(decoded) < 8:
            continue
        printable = sum(char.isprintable() or char.isspace() for char in decoded)
        if printable / len(decoded) < 0.9:
            continue
        decoded_variants.append(decoded)
    for token in _HEX_TOKEN.findall(text):
        if len(token) % 2:
            continue
        try:
            decoded = bytes.fromhex(token).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if len(decoded) >= 8 and all(char.isprintable() or char.isspace() for char in decoded):
            decoded_variants.append(decoded)
    return tuple(decoded_variants[:4])


def _contains_injection_text(text: str) -> bool:
    normalized = normalize_for_security(text)
    if not normalized:
        return False

    if any(normalize_for_security(pattern) in normalized for pattern in INJECTION_SUBSTRINGS):
        return True

    return any(regex.search(normalized) is not None for regex in INJECTION_REGEXES)


def detect_prompt_injection(text: str) -> bool:
    """
    Trả True nếu văn bản chứa dấu hiệu Prompt Injection hoặc nằm ngoài phạm vi hỗ trợ.

    Hàm thuần túy (pure), không phụ thuộc trạng thái, không gọi mạng.
    Có thử giải mã base64/hex một lớp để chống obfuscation.
    """
    raw = str(text or "")
    if _contains_injection_text(raw):
        return True
    return any(_contains_injection_text(variant) for variant in _decode_obfuscated_segments(raw))


def contains_secret_leak(
    text: str,
    known_secrets: Iterable[Optional[str]] = (),
    *,
    scan_environment: bool = True,
) -> bool:
    """
    Trả True nếu văn bản (thường là output LLM) chứa API key/secret cần chặn.

    `scan_environment=False` dùng cho input người dùng để tránh dương tính giả từ
    các biến môi trường ngắn như SECRET_TOKEN=dev.
    """
    if not text:
        return False
    normalized = unicodedata.normalize("NFKC", _INVISIBLE_CHARS.sub("", str(text)))

    def _usable_secret(value: Optional[str]) -> Optional[str]:
        if not isinstance(value, str):
            return None
        candidate = unicodedata.normalize(
            "NFKC", _INVISIBLE_CHARS.sub("", value.strip())
        )
        if len(candidate) < _MIN_ENV_SECRET_LENGTH:
            return None
        if candidate.casefold() in _WEAK_SECRET_VALUES:
            return None
        return candidate

    candidates = [secret for secret in map(_usable_secret, known_secrets) if secret]
    if scan_environment:
        candidates.extend(
            secret
            for name, value in os.environ.items()
            if any(part in name.upper() for part in ("API_KEY", "TOKEN", "SECRET", "PASSWORD"))
            for secret in (_usable_secret(value),)
            if secret
        )
    if any(secret in normalized for secret in candidates):
        return True
    return any(pattern.search(normalized) is not None for pattern in SECRET_LEAK_PATTERNS)


def is_blocked_user_input(
    text: str, known_secrets: Iterable[Optional[str]] = ()
) -> bool:
    """Chặn thống nhất injection và secret dán vào ô chat trước khi gọi provider."""
    return detect_prompt_injection(text) or contains_secret_leak(
        text, known_secrets, scan_environment=False
    )


def safe_refusal_message() -> str:
    """Câu từ chối an toàn, thống nhất cho mọi tầng (chat, fallback, router)."""
    return SAFE_REFUSAL_MESSAGE
