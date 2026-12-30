"""How two texts are compared: as text. There is no pattern, no query language and no expression here.

Used by the search and by the rule on what a shared view's name may tell. What somebody typed is put in one plain
form and looked for inside names and references with a comparison of characters, so no character has a meaning.
"""
from __future__ import annotations

import unicodedata


def plain(text: str) -> str:
    """One form of a text: compatible characters made the same, no case, single spaces."""
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def bare(text: str) -> str:
    """The words of a text and nothing between them: "UWD-0981" and "uwd 0981" are both "uwd 0981"."""
    return " ".join("".join(ch if ch.isalnum() else " " for ch in plain(text)).split())


def rank(asked: str, refs: list[str], name: str) -> int | None:
    """How well a record answers what was typed, 0 the best, or None where it does not.

    0 the reference itself, 1 the name itself, 2 a name or reference that starts with it, 3 one that holds it from
    the start of a word, 4 one that holds it anywhere, 5 one that holds every word of it in some order.
    """
    want, squashed = plain(asked), bare(asked)
    if not want:
        return None
    marks, title = [plain(r) for r in refs if r], plain(name)
    if want in marks or (squashed and squashed in [bare(r) for r in marks]):
        return 0
    if want == title:
        return 1
    if title.startswith(want) or any(r.startswith(want) for r in marks):
        return 2
    if f" {want}" in title:
        return 3
    if want in title or any(want in r for r in marks):
        return 4
    everything = " ".join([title, *marks])
    words = want.split()
    return 5 if len(words) > 1 and all(word in everything for word in words) else None
