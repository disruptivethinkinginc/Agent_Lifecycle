"""Opaque pagination cursors.

A cursor is signed and bound to the tenant, the caller, the query and the evidence snapshot it
was issued against. Presented anywhere else it is simply invalid, and every reason for being
invalid looks the same from outside.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

from .errors import InvalidCursor

_SHAPE = re.compile(r"^[A-Za-z0-9_-]{16,512}$")
_MAC_BYTES = 16


def _mac(key: bytes, body: bytes) -> bytes:
    return hmac.new(key, body, hashlib.sha256).digest()[:_MAC_BYTES]


def _bind(binding: tuple) -> str:
    return hashlib.sha256(json.dumps(binding, default=str).encode("utf-8")).hexdigest()[:24]


def encode(key: bytes, binding: tuple, position: str) -> str:
    body = json.dumps({"b": _bind(binding), "p": position}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(body + _mac(key, body)).rstrip(b"=").decode("ascii")


def decode(key: bytes, binding: tuple, token: str) -> str:
    try:
        if not isinstance(token, str) or not _SHAPE.match(token):
            raise ValueError
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        body, mac = raw[:-_MAC_BYTES], raw[-_MAC_BYTES:]
        if not hmac.compare_digest(mac, _mac(key, body)):
            raise ValueError
        if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != token:
            raise ValueError  # not the canonical encoding of these bytes
        payload = json.loads(body)
        if not hmac.compare_digest(payload["b"], _bind(binding)) or not isinstance(payload["p"], str):
            raise ValueError
        return payload["p"]
    except (ValueError, KeyError, TypeError):
        raise InvalidCursor() from None
