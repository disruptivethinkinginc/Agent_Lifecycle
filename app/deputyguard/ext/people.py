"""Who is here, what waits on them, and how the workspace looks from each seat.

Gap package ``people``. Members and invitations kept locally, the owner's and the board reader's views, one ranked queue, the clients board, since-last-looked, trends, the workspace log.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "people"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
