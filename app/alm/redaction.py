"""Screening that runs before anything is validated, logged or stored.

The observation schema is an allowlist, so an unknown field is already rejected.
This module adds two earlier, more specific checks so that the reason recorded for
a rejected row says what went wrong without ever recording the offending value:

* a field whose *name* marks it as content or a credential;
* a value that *looks like* a credential, even inside an allowed field.

The value patterns are heuristics. They reduce the chance of storing a secret that a
source put in a display name; they are not a data-loss-prevention control.
"""
from __future__ import annotations

import re
from typing import Any, Iterator

FORBIDDEN_FIELD_NAMES = frozenset({
    "prompt", "prompts", "system_prompt", "instructions", "transcript", "messages", "conversation",
    "password", "passwd", "secret", "client_secret", "token", "access_token", "refresh_token",
    "id_token", "bearer", "api_key", "apikey", "private_key", "credential", "credentials",
    "authorization", "cookie", "body", "content", "payload", "document", "source_code",
    "arguments", "args", "env", "environment_variables", "shell_history",
})

_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:password|passwd|secret|api[_-]?key)\s*[=:]\s*\S{6,}", re.IGNORECASE),
)

_SAFE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,39}$")


def _normal(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def safe_name(name: Any) -> str:
    """A field name fit to store in a rejection reason. Anything unusual becomes '?'."""
    if isinstance(name, int):
        return "[]"
    return name if isinstance(name, str) and _SAFE_NAME.match(name) else "?"


def _walk(value: Any, path: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield path + (key,), item
            yield from _walk(item, path + (key,))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _walk(item, path + (index,))


def screen(payload: Any) -> tuple[str, str] | None:
    """Return ``(reason_code, safe_detail)`` if the payload must be quarantined, else ``None``.

    The detail names fields only. It never contains a value from the payload.
    """
    entries = list(_walk(payload))
    forbidden = sorted({
        _normal(path[-1]) for path, _ in entries
        if isinstance(path[-1], str) and _normal(path[-1]) in FORBIDDEN_FIELD_NAMES
    })
    if forbidden:
        return "forbidden_field", "fields: " + ", ".join(forbidden)
    for path, value in entries:
        if isinstance(value, str) and any(pattern.search(value) for pattern in _SECRET_PATTERNS):
            return "secret_like_value", "field: " + ".".join(safe_name(part) for part in path)
    return None


def describe_validation_errors(errors: list[dict]) -> str:
    """Summarise schema errors as field paths and error types. Input values are never included."""
    parts = []
    for error in errors[:8]:
        location = ".".join(safe_name(part) for part in error.get("loc", ())) or "row"
        parts.append(f"{location}: {safe_name(error.get('type', ''))}")
    return "; ".join(parts)[:300]
