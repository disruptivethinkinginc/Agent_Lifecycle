"""Packaged AI product catalog and the one matching rule used by the server and the browser.

The catalog file is shipped with the web assets so the browser-local preview and the server
apply the same rules. A match says "this product is AI capable". It says nothing about whether
anyone launched it, sent a request or got a response.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).parent / "web" / "catalog.json"

_PARENTHETICAL = re.compile(r"[(\[][^)\]]*[)\]]")
_VERSION = re.compile(r"\bv?\d+(?:\.\d+)+(?:[-+][a-z0-9.]+)?\b")
_ARCH = re.compile(r"\b(?:x64|x86|arm64|amd64|64-bit|32-bit|win32|win64|setup|installer)\b")
_SEPARATORS = re.compile(r"[\s_]+")


def product_token(name: str) -> str:
    """Comparison form of a product name: lower case, without versions, architectures or brackets."""
    value = name.casefold()
    value = _PARENTHETICAL.sub(" ", value)
    value = _VERSION.sub(" ", value)
    value = _ARCH.sub(" ", value)
    return _SEPARATORS.sub(" ", value).strip(" -")


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    name: str
    category: str
    names: tuple[str, ...]
    publishers: tuple[str, ...]


@dataclass(frozen=True)
class Match:
    key: str                    # catalog id, or "name:<token>" for anything else
    status: str                 # "catalog" | "ambiguous" | "unmatched"
    entry: CatalogEntry | None

    @property
    def ai_capable(self) -> bool:
        return self.status == "catalog"


class Catalog:
    def __init__(self, document: dict) -> None:
        self.version: str = document["version"]
        self.entries = [CatalogEntry(id=p["id"], name=p["name"], category=p["category"],
                                     names=tuple(p["names"]), publishers=tuple(p.get("publishers", ())))
                        for p in document["products"]]
        self._by_name: dict[str, list[CatalogEntry]] = {}
        for entry in self.entries:
            for name in entry.names:
                self._by_name.setdefault(product_token(name), []).append(entry)
        self._by_id = {entry.id: entry for entry in self.entries}

    def entry(self, key: str) -> CatalogEntry | None:
        return self._by_id.get(key)

    def match(self, product_name: str, publisher: str | None = None) -> Match:
        token = product_token(product_name)
        fallback = "name:" + token
        candidates = self._by_name.get(token, [])
        if not candidates:
            return Match(fallback, "unmatched", None)
        if len(candidates) > 1:
            return Match(fallback, "ambiguous", None)
        entry = candidates[0]
        if publisher and entry.publishers:
            reported = publisher.casefold()
            if not any(expected in reported for expected in entry.publishers):
                # Same name from an unexpected publisher: not enough to say which product this is.
                return Match(fallback, "ambiguous", None)
        return Match(entry.id, "catalog", entry)


@lru_cache(maxsize=1)
def default_catalog() -> Catalog:
    return Catalog(json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
