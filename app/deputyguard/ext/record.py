"""One system's record: its verdict, what stands behind each statement, its owners and its history.

Gap package ``record``. The single verdict per system, how firmly a thing is known, named evidence, approvals, decision cards, offboarding.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "record"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
