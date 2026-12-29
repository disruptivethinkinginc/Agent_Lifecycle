"""Retirement and disposal cases, what records a system leaves and how long they are kept.

Gap package ``disposal``. Clearances that can be given in part or withdrawn, one recoverable-until date, retention and copies held elsewhere, recipes, restore drills, more kinds of resource, and the documents a case can produce. Nothing is disposed of: the worker records proposed work and reads synthetic receipts.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "disposal"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
