"""One system's record: its verdict, what stands behind each statement, its owners and its history.

Gap package ``record``. The single verdict per system, how firmly a thing is known, named evidence, approvals, decision cards, offboarding.

Nothing here reaches another system. What a person enters through this package is kept as that person's word,
"entered by a person, not verified": it is never stored as evidence and never turns a check green.
"""
from __future__ import annotations

from ..opkit import Operation, Param, Setting  # noqa: F401  (what a package declares with)
from .record_notes import MAX_NAMES, RELATIONS, Notes
from .record_verdict import Verdicts
from .record_work import Work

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


class Service(Verdicts, Notes, Work):
    def __init__(self, workspace) -> None:
        self.ws = workspace                  # the workspace service: views, analysis, the other parts
        self.inv = workspace.inv             # the inventory service: store, clock, plan checks


def _mine(name: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), name)(ctx, **a)


ASSET = Param("asset_id", "System identifier from agents_list.", required=True, in_path=True, max_length=64)
PERSON = Param("owner_id", "Person identifier from owners_list.", required=True, in_path=True, max_length=64)
OFFBOARDING = Param("offboarding_id", "Offboarding record identifier from offboardings_list.", required=True,
                    in_path=True, max_length=64)
NOT_VERIFIED = ("Kept as what a person entered, not verified: it is never stored as evidence and no check is met "
                "by it. Changes nothing outside this workspace's own records.")
NOBODY_TOLD = "A record of this workspace: nobody is told by it and nothing changes in any other system."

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
    Operation(
        name="evidence_names", path="/v1/evidence-names", permission="evidence.read",
        title="Name evidence records by source and date",
        description="For a list of evidence identifiers: the source each came from, its date, what it says in a "
                    "sentence and how firmly it is known. One that is not this caller's to read is counted and "
                    "nothing about it is said.",
        call=_mine("evidence_names"),
        params=(Param("ids", f"Up to {MAX_NAMES} evidence identifiers, separated by commas.", required=True,
                      max_length=MAX_NAMES * 26),)),
    Operation(
        name="approval_get", path="/v1/assets/{asset_id}/approval", permission="inventory.read",
        title="Show a system's approval record",
        description="Who approved a system, when, which version and where the approval is kept, as a person "
                    "entered it, beside the version a source reports in place.",
        call=_mine("approval_get"), params=(ASSET,)),
    Operation(
        name="approval_record", path="/v1/assets/{asset_id}/approval", permission="record.annotate", method="POST",
        title="Enter a system's approval",
        description="Enter who approved a system, the date, the version and where the approval is kept. Each entry "
                    "replaces the one before it, which is kept. " + NOT_VERIFIED,
        call=_mine("approval_record"),
        params=(ASSET, Param("approver", "Who approved it: a name and a role.", max_length=120),
                Param("approved_on", "The date of the approval (YYYY-MM-DD), today or earlier.", max_length=10),
                Param("version", "The version that was approved, as its source labels it.", max_length=40),
                Param("kept_in", "Where the approval itself is kept: a ticket, a minute, a folder.", max_length=300))),
    Operation(
        name="purpose_get", path="/v1/assets/{asset_id}/purpose", permission="inventory.read",
        title="Show what stops if a system is switched off",
        description="The work that stops, roughly how much, what people do meanwhile and how to turn it back on, "
                    "as a person entered it, beside who else the evidence shows leaning on the same account.",
        call=_mine("purpose_get"), params=(ASSET,)),
    Operation(
        name="purpose_record", path="/v1/assets/{asset_id}/purpose", permission="record.annotate", method="POST",
        title="Enter what stops if a system is switched off",
        description="Enter the work a system does, roughly how much, the manual fallback and how to turn it back "
                    "on. " + NOT_VERIFIED,
        call=_mine("purpose_record"),
        params=(ASSET, Param("does", "The work that stops.", max_length=300),
                Param("volume", "Roughly how much of it there is.", max_length=300),
                Param("fallback", "What people do meanwhile.", max_length=300),
                Param("restore", "How it is turned back on.", max_length=300))),
    Operation(
        name="versions_get", path="/v1/assets/{asset_id}/versions", permission="inventory.read",
        title="Show a system's version history and links",
        description="Each version a source has reported or a person has entered, newest first, and the links to "
                    "other systems that a person entered.",
        call=_mine("versions_get"), params=(ASSET,)),
    Operation(
        name="version_record", path="/v1/assets/{asset_id}/versions", permission="record.annotate", method="POST",
        title="Enter a version of a system",
        description="Enter a version of a system, the date it changed and what changed. " + NOT_VERIFIED,
        call=_mine("version_record"),
        params=(ASSET, Param("version", "The version, as it is labelled.", max_length=40),
                Param("changed_on", "The date it changed (YYYY-MM-DD), today or earlier.", max_length=10),
                Param("what_changed", "What changed, in a sentence.", max_length=300))),
    Operation(
        name="lineage_record", path="/v1/assets/{asset_id}/lineage", permission="record.annotate", method="POST",
        title="Enter a link between two systems",
        description="Enter that one system of this workspace replaces, or was made from, another. " + NOT_VERIFIED,
        call=_mine("lineage_record"),
        params=(ASSET, Param("relation", "One of: " + ", ".join(RELATIONS) + ".", max_length=20),
                Param("other_asset_id", "The other system's identifier.", max_length=64),
                Param("note", "A sentence about the link.", max_length=300))),
    Operation(
        name="work_get", path="/v1/assets/{asset_id}/work", permission="inventory.read",
        title="List a system's exit-plan items and who each is given to",
        description="The open items of a system's exit plan and the steps that would turn it off, each with the "
                    "role it falls to, the person it was given to and the date it is due.",
        call=_mine("work_get"), params=(ASSET,)),
    Operation(
        name="work_assign", path="/v1/assets/{asset_id}/work", permission="ownership.assign", method="POST",
        title="Give an exit-plan item to a named person",
        description="Give one open item of a system's exit plan to a person on the staff list, with a date. "
                    + NOBODY_TOLD,
        call=_mine("work_assign"),
        params=(ASSET, Param("item", "The item's key from work_get.", max_length=40),
                Param("assignee_id", "Person identifier from owners_list.", max_length=64),
                Param("due", "The date it is due (YYYY-MM-DD), after today.", max_length=10))),
    Operation(
        name="decision_plan", path="/v1/findings/{finding_id}/plan", permission="ownership.assign", method="POST",
        title="Name who decides an item, and by when",
        description="Name the person who decides one item on the Workbench, the date it is due, or both. " + NOBODY_TOLD,
        call=_mine("decision_plan"),
        params=(Param("finding_id", "Item identifier from findings_list.", required=True, in_path=True, max_length=64),
                Param("decider_id", "Person identifier from owners_list.", max_length=64),
                Param("due", "The date it is due (YYYY-MM-DD), after today.", max_length=10))),
    Operation(
        name="owner_link", path="/v1/owners/{owner_id}/sign-in", permission="ownership.assign", method="POST",
        title="Say which person a business owner's sign-in is",
        description="Record that a sign-in holding the business owner role is one person on the staff list, so "
                    "that they are asked about their own systems. What a workspace member says, not a verified "
                    "identity. " + NOBODY_TOLD,
        call=_mine("owner_link"),
        params=(PERSON, Param("member", "The sign-in's key, from members_list.", max_length=64))),
    Operation(
        name="my_systems", path="/v1/me/systems", permission="inventory.read",
        title="Show what is addressed to this sign-in",
        description="For a sign-in that an IT operator has tied to a person on the staff list: the questions "
                    "waiting for that person, their systems with each one's verdict and decisions, and the "
                    "exit-plan items given to them.",
        call=_mine("my_systems")),
    Operation(
        name="owner_answer", path="/v1/assets/{asset_id}/owner/answer", permission="ownership.answer", method="POST",
        title="Answer for yourself as the proposed owner",
        description="The proposed person's own answer for a system that names them: accept, decline, or ask a "
                    "question first, which leaves the proposal open. Accepting grants or restores no access. "
                    "Changes nothing outside this workspace's own records.",
        call=_mine("owner_answer"),
        params=(ASSET, Param("role", "owner or backup.", max_length=10),
                Param("response", "accept, decline or question.", max_length=10),
                Param("note", "A reason, or the question. Needed to decline or to ask.", max_length=300),
                Param("next_review", "When an accountable owner accepts: the next review date (YYYY-MM-DD).",
                      max_length=10))),
    Operation(
        name="offboardings_list", path="/v1/offboardings", permission="inventory.read",
        title="List offboarding records",
        description="One record per person who is leaving: their last day and how many of its tasks are ticked.",
        call=_mine("offboardings_list")),
    Operation(
        name="offboarding_get", path="/v1/offboardings/{offboarding_id}", permission="inventory.read",
        title="Open one offboarding record",
        description="What a leaver answers for, each task with who it was given to and when it is due, the "
                    "picture of their systems and what each touches, and the record as text to copy. Nothing is sent.",
        call=_mine("offboarding_get"), params=(OFFBOARDING,)),
    Operation(
        name="offboarding_open", path="/v1/owners/{owner_id}/offboarding", permission="ownership.assign",
        method="POST", title="Open the offboarding record for a person who is leaving",
        description="Open one record that lists what a leaver answers for as tasks to hand over. Asking again "
                    "while one is open gives that one back. " + NOBODY_TOLD,
        call=_mine("offboarding_open"),
        params=(PERSON, Param("last_day", "Their last day (YYYY-MM-DD). Needed when the staff list gives none.",
                              max_length=10))),
    Operation(
        name="offboarding_task", path="/v1/offboardings/{offboarding_id}/tasks", permission="ownership.assign",
        method="POST", title="Assign, date or tick an offboarding task",
        description="Give one task of an offboarding record to a person, date it, tick it or untick it. A tick is "
                    "a person's word: no source is checked by it. " + NOBODY_TOLD,
        call=_mine("offboarding_task"),
        params=(OFFBOARDING, Param("task", "The task's key from offboarding_get.", max_length=80),
                Param("assignee_id", "Person identifier from owners_list.", max_length=64),
                Param("due", "The date it is due (YYYY-MM-DD), after today.", max_length=10),
                Param("state", "done or open.", max_length=10),
                Param("note", "A sentence about how it was done. Goes with a state.", max_length=300))),
    Operation(
        name="offboarding_close", path="/v1/offboardings/{offboarding_id}/closure", permission="ownership.assign",
        method="POST", title="Close an offboarding record",
        description="Close an offboarding record once every task is ticked. Refused while a task is open. "
                    + NOBODY_TOLD,
        call=_mine("offboarding_close"),
        params=(OFFBOARDING, Param("note", "A closing sentence.", max_length=300))),
)
