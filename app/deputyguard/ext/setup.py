"""Getting lists in, the inventory, plans, settings and sources.

Gap package ``setup``. Import layouts and guides, adding by typing, what was left out, owners for applications, AI or not for every system, the inventory and settings screens, connectors on scripted sources.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "setup"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
