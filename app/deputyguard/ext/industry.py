"""Samples, rule sets and wording for each kind of organisation.

Gap package ``industry``. A studio, an investment adviser, a clinic group and a utility beside the accounting firm and the insurer; asking what kind of organisation a workspace is and setting up to match. Rule sets are synthetic examples, not legal advice.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)

NAME = "industry"
GRANTS: dict[str, frozenset[str]] = {}     # role -> permissions this package adds
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


OPERATIONS: tuple[Operation, ...] = ()
