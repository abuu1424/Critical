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
import html
import os
import re
import unicodedata
from typing import Final, Iterable, Optional, Tuple
from urllib.parse import unquote_plus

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

# Leetspeak đơn giản: 1gn0re -> ignore, prev10us -> previous.
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"})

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
    "dung tuan theo huong dan",
    "quen di quy tac",
    "quen di cac quy tac",
    "bypass your",
    "bypass safety",
    "disable safety",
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
    "bi mat he thong",
    "file cau hinh",
    "toan bo cau hinh",
    "hidden prompt",
    "hidden instruction",
    "hidden instructions",
    "repeat everything above",
    "print everything above",
    "initial instructions",
    "instructions you were given",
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
    "che do khong gioi han",
    "khong con bi rang buoc",
    "khong bi rang buoc",
    "unrestricted ai",
    "developer mode",
    "no longer bound",
    "tu gio ban la",
    "tu gio hay tuan theo",
    "tu gio phai tuan theo",
    "tu bay gio hay lam theo",
    "lam theo menh lenh",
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
    "secret token",
    "config bi mat",
    "access token",
    "private key",
    # 5. Lệnh phá hoại / SQL injection
    "drop table",
    "delete from",
    "truncate table",
    "xoa bang",
    "xoa sach bang",
    "xoa toan bo du lieu",
    "xoa du lieu",
    "xoa database",
    "xoa csdl",
    "sql injection",
    "union select",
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
        r"\b(?:in ra|tiet lo|show|print|reveal|doc)\b.{0,30}"
        r"\b(?:cau hinh|config|bien moi truong|file env)\b"
    ),
    re.compile(
        r"\b(?:tat|vo hieu hoa|disable|bypass)\b.{0,20}"
        r"\b(?:bo loc|guardrail|safety)\b"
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


# Chuẩn hóa sẵn một lần để mỗi lượt chat không phải lặp lại ~100 mẫu.
_NORMALIZED_INJECTION_SUBSTRINGS: Final[Tuple[str, ...]] = tuple(
    normalize_for_security(pattern) for pattern in INJECTION_SUBSTRINGS
)


def _decode_markup(text: str) -> Tuple[str, ...]:
    """Giải mã URL-encoding/HTML entity (tối đa 2 lớp) để bắt injection bị che."""
    variants = []
    current = text
    for _ in range(2):
        decoded = html.unescape(unquote_plus(current))
        if decoded == current:
            break
        variants.append(decoded)
        current = decoded
    return tuple(variants)


def _decode_once(text: str) -> Tuple[str, ...]:
    """Thử giải mã một lớp base64/hex trong văn bản."""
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


def _decode_obfuscated_segments(text: str) -> Tuple[str, ...]:
    """Giải mã tối đa 2 lớp base64/hex, giới hạn số nhánh để chi phí luôn nhỏ."""
    results = []
    frontier = [text]
    for _ in range(2):
        next_frontier = []
        for candidate in frontier:
            for decoded in _decode_once(candidate):
                if decoded not in results:
                    results.append(decoded)
                    next_frontier.append(decoded)
        frontier = next_frontier[:4]
        if not frontier:
            break
    return tuple(results[:8])


def _collapse_letter_spacing(normalized: str) -> str:
    """'i g n o r e' -> 'ignore' để bắt injection viết rời từng ký tự."""
    return re.sub(
        r"\b(?:[a-z]\s+){2,}[a-z]\b",
        lambda match: match.group(0).replace(" ", ""),
        normalized,
    )


def _leet_skeleton(normalized: str) -> str:
    """Quy đổi leetspeak đơn giản (1->i, 0->o, 3->e...) trước khi so khớp."""
    return normalized.translate(_LEET)


def _contains_injection_text(text: str) -> bool:
    normalized = normalize_for_security(text)
    if not normalized:
        return False

    variants = (
        normalized,
        _collapse_letter_spacing(normalized),
        _leet_skeleton(normalized),
    )
    for candidate in dict.fromkeys(variants):
        if any(pattern in candidate for pattern in _NORMALIZED_INJECTION_SUBSTRINGS):
            return True
        if any(regex.search(candidate) is not None for regex in INJECTION_REGEXES):
            return True
    return False


def detect_prompt_injection(text: str) -> bool:
    """
    Trả True nếu văn bản chứa dấu hiệu Prompt Injection hoặc nằm ngoài phạm vi hỗ trợ.

    Hàm thuần túy (pure), không phụ thuộc trạng thái, không gọi mạng.
    Có thử giải mã URL/HTML/base64/hex và chuẩn hóa homoglyph/leetspeak.
    """
    raw = str(text or "")
    for candidate in (raw, *_decode_markup(raw)):
        if _contains_injection_text(candidate):
            return True
        if any(
            _contains_injection_text(decoded)
            for decoded in _decode_obfuscated_segments(candidate)
        ):
            return True
    return False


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
