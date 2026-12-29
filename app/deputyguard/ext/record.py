"""One system's record: its verdict, what stands behind each statement, its owners and its history.

Gap package ``record``. The single verdict per system, how firmly a thing is known, named evidence, approvals, decision cards, offboarding.

Nothing here reaches another system. What a person enters through this package is kept as that person's word,
"entered by a person, not verified": it is never stored as evidence and never turns a check green.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from .record_verdict import Verdicts

NAME = "record"
# ``record.annotate``: entering what only a person knows about a system (an approval, what stops if it is switched
# off, a version, a link to another system). An owner holds it for the systems they answer for and no others.
# ``evidence.source``: tracing an evidence record back to its source. Audit and compliance are the two who do.
GRANTS: dict[str, frozenset[str]] = {
    "technician": frozenset({"record.annotate"}),
    "compliance": frozenset({"record.annotate", "evidence.source"}),
    "risk": frozenset({"record.annotate"}),
    "steward": frozenset({"record.annotate"}),
    "owner": frozenset({"record.annotate"}),
    "auditor": frozenset({"evidence.source"}),
}
SETTINGS: tuple[Setting, ...] = ()           # workspace settings this package keeps


class Service(Verdicts):
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


def _mine(name: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), name)(ctx, **a)


ASSET = Param("asset_id", "System identifier from agents_list.", required=True, in_path=True, max_length=64)

OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="asset_verdict", path="/v1/assets/{asset_id}/verdict", permission="inventory.read",
        title="Say where one system stands",
        description="The one verdict for a system: its stage, how firmly that is known and what remains, worked out "
                    "from its own record and every out-of-service, retirement and disposal case on it. Where two "
                    "records disagree both are named and the more cautious one governs. Reads only.",
        call=_mine("asset_verdict"), params=(ASSET,)),
    Operation(
        name="verdicts_list", path="/v1/verdicts", permission="inventory.read",
        title="List every system's verdict",
        description="One line per system this caller may see: the same verdict its own page and its cases show.",
        call=_mine("verdicts_list")),
)
