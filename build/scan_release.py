"""Fail a TubeDesk onedir build if personal files or founder secrets leaked into dist."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Iterable, List, Sequence, Set, Tuple

FORBIDDEN_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "client_secrets.json",
    "youtube_token.json",
    "token.json",
    "token.dpapi",
    "ai_keys.dpapi",
    ".machine_key",
    "credentials.json",
    "channel_memory.json",
    "user_settings.json",
    "description_footer.txt",
    "character.jpg",
    "characeter.jpg",
    "cartoonize image.jpeg",
}

ALLOWED_EXAMPLE_NAMES = {
    ".env.example",
    "client_secrets.example.json",
    "channel_memory.example.json",
    "description_footer.example.txt",
}

PUBLIC_REPO_URLS = (
    "https://github.com/CodeWithPritom/TubeDesk-Complete-YouTube-AI-Automation",
)

FORBIDDEN_DIR_PARTS = {
    "_vidstudio_cloud",
    "tubedesk-cloud",
    ".chatgpt_browser_profile",
    ".gemini_browser_profile",
    "browser_profiles",
}

SECRET_KEY_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_])(?:"
    r"gsk_[A-Za-z0-9]{20,}"
    r"|td_live_[A-Za-z0-9_\-]{16,}"
    r"|vs_live_[A-Za-z0-9_\-]{16,}"
    r"|AIza[0-9A-Za-z_\-]{20,}"
    r"|sk-[0-9A-Za-z_\-]{20,}"
    r"|fal_[A-Za-z0-9_\-]{16,}"
    r"|Key\s+[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{16,}"
    r"|standard_[a-f0-9]{40,}"
    r")",
    re.IGNORECASE,
)

TEXT_SUFFIXES = {
    ".py",
    ".txt",
    ".json",
    ".md",
    ".env",
    ".example",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".ini",
    ".cfg",
    ".toml",
    ".yml",
    ".yaml",
    ".xml",
    ".csv",
    ".log",
}

SECRET_ENV_NAMES = (
    "KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PRIVATE",
)


def _is_probably_text(path: Path) -> bool:
    if path.suffix.lower() in TEXT_SUFFIXES or path.name.lower() in {".env", ".env.example"}:
        return True
    if path.stat().st_size > 2_000_000:
        return False
    try:
        sample = path.read_bytes()[:2048]
    except OSError:
        return False
    return b"\x00" not in sample


def _parse_env_secrets(path: Path) -> List[str]:
    values: List[str] = []
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if len(value) < 12:
            continue
        upper = name.strip().upper()
        if upper.startswith("APPWRITE_COLLECTION_"):
            continue
        if any(token in upper for token in SECRET_ENV_NAMES):
            values.append(value)
    return values


def _json_secret_values(path: Path) -> List[str]:
    values: List[str] = []
    if not path.is_file():
        return values
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return values

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                lowered = str(key).lower()
                if any(part in lowered for part in ("uri", "url", "cert", "auth_provider")):
                    walk(val)
                    continue
                if isinstance(val, str) and len(val) >= 8 and any(
                    token in lowered
                    for token in ("secret", "password", "client_id", "project_id", "api_key", "refresh_token", "access_token")
                ):
                    values.append(val)
                else:
                    walk(val)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return values


def collect_founder_needles(repo_root: Path) -> List[str]:
    needles: Set[str] = set()
    for env_path in (
        repo_root / ".env",
        repo_root.parent / "tubedesk-cloud" / ".env.local",
        repo_root.parent / "tubedesk-cloud" / ".env",
        repo_root / "_vidstudio_cloud" / ".env.local",
        repo_root / "_vidstudio_cloud" / ".env",
    ):
        needles.update(_parse_env_secrets(env_path))
    needles.update(_json_secret_values(repo_root / "client_secrets.json"))
    memory = repo_root / "data" / "channel_memory.json"
    if memory.is_file():
        try:
            data = json.loads(memory.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        channel = data.get("channel") if isinstance(data, dict) else {}
        entity = data.get("entity") if isinstance(data, dict) else {}
        candidates = [
            (data or {}).get("channel_name"),
            (data or {}).get("channel_id"),
            (data or {}).get("brand"),
            (data or {}).get("handle"),
            (channel or {}).get("id") if isinstance(channel, dict) else "",
            (channel or {}).get("title") if isinstance(channel, dict) else "",
            (channel or {}).get("handle") if isinstance(channel, dict) else "",
            (channel or {}).get("description") if isinstance(channel, dict) else "",
            (entity or {}).get("brand_name") if isinstance(entity, dict) else "",
            (entity or {}).get("creator_persona") if isinstance(entity, dict) else "",
        ]
        for raw in candidates:
            value = str(raw or "").strip()
            if len(value) >= 6:
                needles.add(value)
    channels = repo_root / "channels"
    if channels.is_dir():
        for child in channels.iterdir():
            if child.is_dir() and child.name != "local_workspace" and len(child.name) >= 8:
                needles.add(child.name)
    return sorted(needles)


def scan_dist(dist_root: Path, repo_root: Path) -> List[Tuple[str, str]]:
    findings: List[Tuple[str, str]] = []
    if not dist_root.is_dir():
        return [("missing_dist", str(dist_root))]

    needles = collect_founder_needles(repo_root)
    for path in dist_root.rglob("*"):
        rel = path.relative_to(dist_root).as_posix()
        parts = {p.lower() for p in path.relative_to(dist_root).parts}
        if parts & FORBIDDEN_DIR_PARTS:
            findings.append((rel, "forbidden directory"))
            continue
        if not path.is_file():
            continue
        name = path.name
        if name in FORBIDDEN_NAMES and name not in ALLOWED_EXAMPLE_NAMES:
            findings.append((rel, f"forbidden file {name}"))
            continue
        if name.startswith(".env") and name not in ALLOWED_EXAMPLE_NAMES:
            findings.append((rel, "real env file"))
            continue
        if not _is_probably_text(path):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if SECRET_KEY_RE.search(text) and name not in ALLOWED_EXAMPLE_NAMES:
            findings.append((rel, "secret-looking key pattern"))
            continue
        needle_text = text
        for url in PUBLIC_REPO_URLS:
            needle_text = needle_text.replace(url, "")
        for needle in needles:
            if needle and needle in needle_text:
                findings.append((rel, "founder secret or personal string"))
                break
    return findings


def format_findings(findings: Sequence[Tuple[str, str]]) -> str:
    lines = ["LEAK GUARD FAIL"]
    for rel, reason in findings:
        lines.append(f"  {rel}: {reason}")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan dist\\TubeDesk for leaked secrets")
    parser.add_argument("--dist", required=True)
    parser.add_argument("--repo", required=True)
    args = parser.parse_args(list(argv) if argv is not None else None)
    findings = scan_dist(Path(args.dist), Path(args.repo))
    if findings:
        print(format_findings(findings))
        return 1
    print("LEAK GUARD OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
