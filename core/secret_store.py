"""
Encrypted local secret storage for YouTube OAuth tokens & BYO AI keys.

Windows: DPAPI (CryptProtectData / CryptUnprotectData), bound to the current
Windows user account. Ciphertext is written as ``*.dpapi``.

macOS / Linux: AES-256-GCM authenticated encryption using a 32-byte per-user
machine key stored with ``0600`` permissions (works headless without requiring
a running desktop keyring daemon). Ciphertext files are also written ``0600``.
Legacy ``TDPLAIN1:`` payloads remain readable for migration only.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Union

CRYPTPROTECT_UI_FORBIDDEN = 0x01
_GCM_MAGIC = b"TDGCM1:"
_GCM_NONCE_LEN = 12
_FALLBACK_MAGIC = b"TDPLAIN1:"  # legacy read-only compatibility
_KEY_LEN = 32


def dpapi_available() -> bool:
    return sys.platform == "win32"


def fallback_in_use() -> bool:
    return not dpapi_available()


def _machine_key_path() -> Path:
    override = (os.environ.get("TUBEDESK_SECRET_KEY_PATH") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    data_override = (os.environ.get("TUBEDESK_USER_DATA_ROOT") or "").strip()
    if data_override:
        return Path(data_override).expanduser().resolve() / ".machine_key"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "TubeDesk" / ".machine_key"
    xdg = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".config")
    return base / "tubedesk" / ".machine_key"


def _load_or_create_machine_key() -> bytes:
    key_path = _machine_key_path()
    if key_path.is_file():
        existing = key_path.read_bytes()
        if len(existing) == _KEY_LEN:
            return existing
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(key_path.parent, 0o700)
        except OSError:
            pass
    key = os.urandom(_KEY_LEN)
    tmp = key_path.with_name(f".{key_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        if os.name != "nt":
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(key)
        else:
            tmp.write_bytes(key)
        os.replace(tmp, key_path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return key


def _protect_posix(plain: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _load_or_create_machine_key()
    nonce = os.urandom(_GCM_NONCE_LEN)
    ct = AESGCM(key).encrypt(nonce, plain, None)
    return _GCM_MAGIC + nonce + ct


def _unprotect_posix(cipher: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    body = cipher[len(_GCM_MAGIC) :]
    if len(body) <= _GCM_NONCE_LEN:
        raise OSError("Corrupted AES-GCM secret payload.")
    nonce = body[:_GCM_NONCE_LEN]
    ct = body[_GCM_NONCE_LEN:]
    key = _machine_key_path().read_bytes()
    if len(key) != _KEY_LEN:
        raise OSError("Invalid local secret key length.")
    return AESGCM(key).decrypt(nonce, ct, None)


def _protect_windows(plain: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_buf = ctypes.create_string_buffer(plain, len(plain))
    blob_in = DATA_BLOB(len(plain), ctypes.cast(in_buf, ctypes.c_void_p))
    blob_out = DATA_BLOB()
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "TubeDesk YouTube OAuth",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    ):
        raise OSError(f"CryptProtectData failed (winerr={ctypes.get_last_error()})")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        if blob_out.pbData:
            kernel32.LocalFree(blob_out.pbData)


def _unprotect_windows(cipher: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_buf = ctypes.create_string_buffer(cipher, len(cipher))
    blob_in = DATA_BLOB(len(cipher), ctypes.cast(in_buf, ctypes.c_void_p))
    blob_out = DATA_BLOB()
    descr = wintypes.LPWSTR()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        ctypes.byref(descr),
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    ):
        raise OSError(f"CryptUnprotectData failed (winerr={ctypes.get_last_error()})")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        if blob_out.pbData:
            kernel32.LocalFree(blob_out.pbData)
        if descr:
            kernel32.LocalFree(descr)


def protect_bytes(plain: bytes) -> bytes:
    if dpapi_available():
        return _protect_windows(plain)
    return _protect_posix(plain)


def unprotect_bytes(cipher: bytes) -> bytes:
    if cipher.startswith(_GCM_MAGIC):
        return _unprotect_posix(cipher)
    if cipher.startswith(_FALLBACK_MAGIC):
        return cipher[len(_FALLBACK_MAGIC) :]
    if dpapi_available():
        return _unprotect_windows(cipher)
    raise OSError("Cannot decrypt DPAPI payload on this platform.")


def write_secret_file(path: Union[str, Path], payload: Union[bytes, str, Dict[str, Any]]) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, dict):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = payload
    cipher = protect_bytes(raw)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(cipher)
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    # Verify round-trip before replacing the destination.
    restored = unprotect_bytes(tmp.read_bytes())
    if restored != raw:
        tmp.unlink(missing_ok=True)
        raise OSError("Encrypted token write could not be verified.")
    os.replace(tmp, dest)
    if os.name != "nt":
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass
    return dest


def read_secret_file(path: Union[str, Path]) -> Optional[bytes]:
    src = Path(path)
    if not src.is_file():
        return None
    return unprotect_bytes(src.read_bytes())


def read_secret_json(path: Union[str, Path]) -> Optional[Dict[str, Any]]:
    raw = read_secret_file(path)
    if not raw:
        return None
    data = json.loads(raw.decode("utf-8"))
    return data if isinstance(data, dict) else None


def migrate_plaintext_token(legacy_path: Union[str, Path], dest_dpapi: Union[str, Path]) -> bool:
    """Encrypt a legacy youtube_token.json. Delete plaintext only after verified write."""
    legacy = Path(legacy_path)
    dest = Path(dest_dpapi)
    if dest.is_file():
        return True
    if not legacy.is_file():
        return False
    raw = legacy.read_bytes()
    if not raw.strip():
        return False
    write_secret_file(dest, raw)
    # Re-read destination and confirm it decrypts to the original bytes.
    check = read_secret_file(dest)
    if check != raw:
        raise OSError("Legacy token migration verification failed; plaintext kept.")
    try:
        legacy.unlink()
    except OSError:
        pass
    return True
