"""Package ``demo``: samples a prospect can try, on a practice copy.

The package adds no operation: a practice copy answers the same operations as any workspace. What it adds is where the
copies are kept (:mod:`deputyguard.practice`) and three routes of the REST adapter, which are answered before any
workspace is resolved.
"""
from __future__ import annotations

from ..opkit import Operation, Setting
from ..practice import Practice

NAME = "demo"
GRANTS: dict[str, frozenset[str]] = {}
SETTINGS: tuple[Setting, ...] = ()
OPERATIONS: tuple[Operation, ...] = ()


class Service:
    def __init__(self, workspace) -> None:
        self.practice = Practice(workspace.inv.store, workspace.inv.clock)
