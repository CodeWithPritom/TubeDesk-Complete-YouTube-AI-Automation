"""YouTube chapter timestamp validation and conservative auto-fix."""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

_TS_RE = re.compile(
    r"(?P<h>\d{1,2}:)?(?P<m>\d{1,2}):(?P<s>\d{2})",
)


def _to_seconds(match: re.Match) -> int:
    hours = int((match.group("h") or "0:").rstrip(":") or 0)
    minutes = int(match.group("m") or 0)
    seconds = int(match.group("s") or 0)
    return hours * 3600 + minutes * 60 + seconds


def _fmt(total: int) -> str:
    total = max(0, int(total))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}" if m >= 10 else f"{m:02d}:{s:02d}"


def extract_timestamps(description: str) -> List[Tuple[int, str, int]]:
    """Return (seconds, original stamp, line index) for timestamp-looking lines."""
    found: List[Tuple[int, str, int]] = []
    for idx, line in enumerate((description or "").splitlines()):
        match = _TS_RE.search(line)
        if not match:
            continue
        # Ignore isolated times that are not chapter-like (must start near line start or after a bullet).
        prefix = line[: match.start()].strip(" \t-•*|")
        if prefix and not prefix.endswith(":"):
            # Still accept "00:00 - Title" style; skip mid-sentence times.
            if match.start() > 4:
                continue
        found.append((_to_seconds(match), match.group(0), idx))
    return found


def validate_chapters(description: str) -> Dict[str, object]:
    stamps = extract_timestamps(description)
    issues: List[str] = []
    if not stamps:
        return {"ok": True, "has_timestamps": False, "issues": [], "count": 0}
    if stamps[0][0] != 0:
        issues.append("Chapters must start at 00:00.")
    if len(stamps) < 3:
        issues.append("YouTube chapters need at least 3 timestamps.")
    prev = -1
    for seconds, stamp, _ in stamps:
        if seconds < prev:
            issues.append(f"Timestamps must be in ascending order (saw {stamp}).")
            break
        if prev >= 0 and seconds - prev < 10:
            issues.append(f"Chapters must be at least 10 seconds apart (near {stamp}).")
            break
        prev = seconds
    return {
        "ok": not issues,
        "has_timestamps": True,
        "issues": issues,
        "count": len(stamps),
    }


def autofix_chapters(description: str) -> str:
    """Rewrite chapter stamps to satisfy YouTube rules when possible."""
    lines = (description or "").splitlines()
    stamps = extract_timestamps(description)
    if not stamps:
        return description or ""
    fixed_seconds: List[int] = []
    for i, (seconds, _stamp, _idx) in enumerate(stamps):
        if i == 0:
            fixed_seconds.append(0)
            continue
        nxt = max(seconds, fixed_seconds[-1] + 10)
        if nxt < fixed_seconds[-1]:
            nxt = fixed_seconds[-1] + 10
        fixed_seconds.append(nxt)
    stamp_iter = iter(fixed_seconds)
    stamp_lines = {idx for _s, _st, idx in stamps}
    out: List[str] = []
    for idx, line in enumerate(lines):
        if idx not in stamp_lines:
            out.append(line)
            continue
        seconds = next(stamp_iter)
        out.append(_TS_RE.sub(_fmt(seconds), line, count=1))
    result = "\n".join(out)
    # If still fewer than 3 stamps, leave as-is after the rewrite; caller warns.
    return result
