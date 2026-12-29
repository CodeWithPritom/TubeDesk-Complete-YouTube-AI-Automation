"""Redact secrets from log lines before they hit disk or the UI."""

from __future__ import annotations

import logging
import re

_PATTERNS = (
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)\b(td_live_|vs_live_)[A-Za-z0-9_\-]+"),
    re.compile(r"(?i)\b(gsk_)[A-Za-z0-9_\-]+"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\bsk-[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)\bfal_[A-Za-z0-9_\-]{16,}"),
    re.compile(r"(?i)\b((?:td_session|vs_session)\s*=\s*)[^\s;\"']+"),
    re.compile(r"(?i)(key\s+)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{16,}"),
    re.compile(r"(?i)((?:api[_-]?key|x-api-key|cf_token|mistral_api_key)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"(?i)(refresh_token\s*[:=]\s*)[^\s,;\"']+"),
    re.compile(r"(?i)(access_token\s*[:=]\s*)[^\s,;\"']+"),
    re.compile(r"(?i)(client_secret\s*[:=]\s*)[^\s,;\"']+"),
    re.compile(r"(?i)(token_binding\s*[:=]\s*)[^\s,;\"']+"),
)


def redact_secrets(text: str) -> str:
    value = str(text or "")
    for pattern in _PATTERNS:
        if pattern.groups:
            value = pattern.sub(lambda m: f"{m.group(1)}[redacted]", value)
        else:
            value = pattern.sub("[redacted]", value)
    return value


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact_secrets(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True
