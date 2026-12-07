"""Encryption for secrets a company gives HexaIQ (its own AI provider key). AES-256-GCM with a server-side key.

The key comes from KEY_ENCRYPTION_SECRET (falls back to APP_SECRET). Without either, nothing can be stored.
Stored form: "v1:" + base64(nonce || ciphertext+tag). The plaintext never leaves the server and is never returned by an API.
"""
from __future__ import annotations

import base64
import hashlib
import os

from .config import get_settings
from .service import DomainError


def _key() -> bytes:
    s = get_settings()
    secret = s.key_encryption_secret or s.app_secret
    if not secret:
        raise DomainError(503, "no_encryption_key", "This server has no encryption key configured (KEY_ENCRYPTION_SECRET), so it cannot store API keys.")
    return hashlib.sha256(("hexaiq-keybox|" + secret).encode()).digest()


def seal(plain: str, context: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, plain.encode(), context.encode())
    return "v1:" + base64.b64encode(nonce + ct).decode()


def open_(sealed: str, context: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not sealed or not sealed.startswith("v1:"):
        raise ValueError("not a sealed value")
    raw = base64.b64decode(sealed[3:])
    return AESGCM(_key()).decrypt(raw[:12], raw[12:], context.encode()).decode()


def hint(plain: str) -> str:
    """What may be shown: the first few and last four characters."""
    p = plain.strip()
    return (p[:7] + "…" + p[-4:]) if len(p) > 14 else "…" + p[-4:]
