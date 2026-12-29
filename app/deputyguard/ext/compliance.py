"""Reviews, samples, evidence gaps and what is handed to an examiner.

Gap package ``compliance``. Sample revisions, the sampling method, populations, retests, the evidence appendix and binder, release records. No output is a legal conclusion and no row of a register is met by default.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "compliance"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
