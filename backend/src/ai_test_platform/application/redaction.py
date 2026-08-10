from __future__ import annotations

import re
from typing import Any

REDACTED = "<redacted>"

SENSITIVE_KEY_PARTS = {
    "access_token",
    "apikey",
    "api_key",
    "authorization",
    "client_secret",
    "cookie",
    "id_token",
    "password",
    "private_token",
    "refresh_token",
    "secret",
    "session_token",
    "token",
}

_REDACTION_PATTERNS = [
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(
        r"(?i)((?:api[_-]?key|password|secret|token|client[_-]?secret|refresh[_-]?token|access[_-]?token)\s*[=:]\s*)[^\s,;&]+"
    ),
]


def redact_sensitive_data(value: Any) -> Any:
    """对敏感数据中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _is_sensitive_key(key_text):
                redacted[key_text] = REDACTED if item is not None else None
                continue
            redacted[key_text] = redact_sensitive_data(item)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


def redact_sensitive_text(text: str) -> str:
    """对敏感文本中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    return _redact_text(text)


def _is_sensitive_key(key: str) -> bool:
    """判断敏感 key条件是否成立，供分支选择、门禁或输入校验使用。"""
    normalized = key.strip().lower().replace("-", "_")
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def _redact_text(text: str) -> str:
    """对文本中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    redacted = text
    for pattern in _REDACTION_PATTERNS:
        redacted = pattern.sub(lambda match: match.group(1) + REDACTED, redacted)
    return redacted
