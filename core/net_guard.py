"""Centralized URL, redirect, IP, and bounded download security guards."""

from __future__ import annotations

import ipaddress
import socket
import webbrowser
from typing import Any, Callable, Dict, Optional, Set
from urllib.parse import urljoin, urlparse

import httpx

_BLOCKED_HOSTS = frozenset({
    "localhost",
    "metadata",
    "metadata.google.internal",
    "169.254.169.254",
})
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def is_safe_browser_url(url: str) -> bool:
    """Allow only https:// or http://127.0.0.1 / http://localhost URLs without credentials."""
    raw = str(url or "").strip()
    if not raw or _has_control_chars(raw):
        return False
    try:
        parsed = urlparse(raw)
    except Exception:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http" and host in _LOCAL_HOSTS:
        return True
    return False


def safe_open_url(url: str, opener: Optional[Callable[[str], Any]] = None) -> bool:
    """Open a URL in the default browser only after verifying its scheme and host."""
    raw = str(url or "").strip()
    if not is_safe_browser_url(raw):
        return False
    fn = opener or webbrowser.open
    fn(raw)
    return True


def is_blocked_ip(ip_str: str) -> bool:
    """Return True for private, loopback, link-local, CGNAT, multicast, reserved, or unspecified IPs."""
    raw = str(ip_str or "").strip().strip("[]")
    if not raw:
        return True
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return True
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return is_blocked_ip(str(ip.ipv4_mapped))
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def assert_safe_public_https_url(
    url: str,
    *,
    allowed_hosts: Optional[Set[str]] = None,
    resolve_dns: bool = False,
) -> str:
    """Validate that a URL is a public HTTPS endpoint (no credentials, private IPs, or metadata hosts)."""
    raw = str(url or "").strip()
    if not raw or _has_control_chars(raw):
        raise ValueError("Invalid URL.")
    parsed = urlparse(raw)
    if parsed.scheme != "https":
        raise ValueError("Only https:// URLs are allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URL credentials are not allowed.")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError("URL hostname is required.")
    if host in _BLOCKED_HOSTS or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Target host is not allowed.")
    if host.isdigit():
        raise ValueError("Numeric IP host is not allowed.")
    if allowed_hosts is not None and host not in {h.lower().rstrip(".") for h in allowed_hosts}:
        raise ValueError(f"Host '{host}' is not in the allowlist.")

    # Reject literal IPs in blocked ranges directly
    try:
        ipaddress.ip_address(host.strip("[]"))
        if is_blocked_ip(host):
            raise ValueError("Target IP address is blocked.")
    except ValueError as exc:
        if "blocked" in str(exc):
            raise

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"Could not resolve host '{host}'.") from exc
        if not infos:
            raise ValueError(f"Could not resolve host '{host}'.")
        for info in infos:
            sockaddr = info[4]
            if sockaddr and is_blocked_ip(str(sockaddr[0])):
                raise ValueError("Target host resolved to a blocked network address.")

    return raw


def download_capped_bytes(
    url: str,
    *,
    max_bytes: int = 15 * 1024 * 1024,
    timeout: float = 30.0,
    allowed_hosts: Optional[Set[str]] = None,
    headers: Optional[Dict[str, str]] = None,
    max_redirects: int = 3,
    resolve_dns: bool = True,
    client: Optional[httpx.Client] = None,
) -> bytes:
    """Download bytes from a validated public HTTPS URL with redirect checks and a hard size cap."""
    current_url = assert_safe_public_https_url(
        url, allowed_hosts=allowed_hosts, resolve_dns=resolve_dns
    )
    own_client = client is None
    http = client if client is not None else httpx.Client(timeout=timeout, follow_redirects=False)
    try:
        for _ in range(max_redirects + 1):
            with http.stream("GET", current_url, headers=headers, timeout=timeout) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = str(resp.headers.get("location") or "").strip()
                    if not location:
                        raise ValueError("Redirect missing Location header.")
                    next_url = urljoin(current_url, location)
                    current_url = assert_safe_public_https_url(
                        next_url, allowed_hosts=allowed_hosts, resolve_dns=resolve_dns
                    )
                    continue
                if resp.status_code >= 400:
                    raise ValueError(f"HTTP {resp.status_code} downloading resource.")
                cl_raw = resp.headers.get("content-length")
                if cl_raw:
                    try:
                        if int(cl_raw) > max_bytes:
                            raise ValueError(f"Response exceeds size limit ({max_bytes} bytes).")
                    except ValueError as exc:
                        if "exceeds size limit" in str(exc):
                            raise
                chunks = []
                total = 0
                for chunk in resp.iter_bytes(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Response exceeded size limit ({max_bytes} bytes).")
                    chunks.append(chunk)
                return b"".join(chunks)
        raise ValueError("Too many redirects while downloading resource.")
    finally:
        if own_client:
            http.close()
