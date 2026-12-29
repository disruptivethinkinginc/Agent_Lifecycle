"""Matters and holds, incidents, deadlines, simulated notices, rule sets and industry samples.

Gap package ``legal``. Hold steps that start at not yet sent, wider holds, linked matters and incidents, notice routes a person can read. Notification routes are simulated and send nothing.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "legal"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
