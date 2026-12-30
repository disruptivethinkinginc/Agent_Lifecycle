"""How firmly a thing is known, and the one verdict a system has.

One scale, used wherever a statement, a check or a verdict says what it rests on:

* ``system``   read from the system itself. In this build a connection is scripted, and the words say so.
* ``file``     from a file somebody uploaded, with who uploaded it where that was kept.
* ``person``   entered by a person, not verified.
* ``asked``    somebody was asked, and nothing has confirmed it.
* ``open``     not confirmed.
* ``unknown``  not known. An absence of information is never worded "confirmed".

These are shapes only. The verdict itself is made in one place, ``ext.record_verdict``.
"""
from __future__ import annotations

from pydantic import BaseModel

SCALE = {
    "system": "Read from the system itself (a scripted connection in this build)",
    "file": "From an uploaded file",
    "person": "Entered by a person, not verified",
    "asked": "Asked, not confirmed",
    "open": "Not confirmed",
    "unknown": "Not known",
}
# A source read over one of these connections is a system's own answer. Anything else arrived as a file.
SYSTEM_CONNECTORS = ("api.", "mcp.")
# What a person typed into this workspace. It is never called a source's listing or an uploaded file.
TYPED_CONNECTORS = ("typed.",)
# The six stages a system can stand at, in order, with the words for a stage that is reached and one under way.
STAGES = (
    ("found", "Found", "Found"),
    ("owned", "Owned", "Owned"),
    ("exit_plan", "Exit plan agreed", "Exit plan agreed"),
    ("out_of_service", "Out of service (quarantine)", "Going out of service (quarantine)"),
    ("retired", "Retired", "Being retired"),
    ("disposed", "Disposed of", "Being disposed of"),
)
STAGE_ORDER = {key: n for n, (key, _, _) in enumerate(STAGES)}
MARK = {"done": "Recorded", "now": "In progress", "open": "Open", "none": "Not started", "disputed": "Disputed"}


class Known(BaseModel):
    basis: str                       # system | file | person | asked | open | unknown
    says: str                        # the scale's own words for it
    source: str | None = None        # the source or record it rests on, by name
    by: str | None = None            # who brought the file in or entered it, in words
    at: str | None = None            # how far it reaches, or when it was entered


def arrived(connector: str) -> str:
    """How a record came in, on the scale above: a system's own answer, a person's entry, or an uploaded file."""
    return ("system" if connector.startswith(SYSTEM_CONNECTORS) else
            "person" if connector.startswith(TYPED_CONNECTORS) else "file")


def known(basis: str, *, source: str | None = None, by: str | None = None, at: str | None = None) -> Known:
    return Known(basis=basis, says=SCALE[basis], source=source, by=by, at=at)


class Brought(BaseModel):
    """Who brought an extract into the workspace, where that was kept."""

    by: str | None
    by_says: str | None
    at: str | None
    recorded_at: str | None


class Provenance(BaseModel):
    """Which extract an evidence record came from. Metadata only: no row, body or file is kept or shown."""

    source: str                      # the source, by name
    kind: str                        # system | file
    kind_says: str
    extract_at: str | None           # how far the extract reaches
    rows: int | None                 # how many rows of it were stored
    complete: bool | None            # whether the extract said it was whole
    fingerprint: str | None
    fingerprint_of: str              # what the fingerprint covers, in a sentence
    brought: Brought | None


class SystemName(BaseModel):
    id: str | None
    name: str | None


class CaseLine(BaseModel):
    kind: str                        # quarantine | retirement | destruction
    id: str
    number: str
    state: str
    says: str                        # the case's own headline, or "Superseded by ..."
    current: bool                    # the case of its kind that the verdict reads
    superseded_by: str | None        # the number of the case that replaced it
    console: str


class RailStage(BaseModel):
    key: str
    name: str
    state: str                       # done | now | open | none | disputed
    mark: str                        # the state in a word, so that it is never a colour alone
    says: str
    href: str | None = None
    ref: str | None = None


class Reading(BaseModel):
    source: str
    says: str
    at: str | None = None


class Disagreement(BaseModel):
    says: str = "Evidence disagrees"
    readings: list[Reading]          # both readings, each named for the record it comes from
    governs: str                     # the source of the more cautious one
    why: str


class Verdict(BaseModel):
    """Where one system stands: its stage, how firmly that is known, and what remains."""

    asset: SystemName
    stage: str
    stage_says: str
    known: Known
    remains: list[str]
    remains_says: str
    line: str                        # stage · how firmly known · what remains
    disagrees: Disagreement | None
    cases: list[CaseLine]
    rail: list[RailStage]
    as_of: str
    # Set when a named person stated that the part of the organisation this system sits in is not assessed here.
    # It leads the line, and a verdict that carries it never reads as nothing open.
    not_assessed: str | None = None


class VerdictRow(BaseModel):
    asset: SystemName
    stage: str
    stage_says: str
    known: str
    line: str
    disagrees: bool
    rail: list[str]                  # the six stages' states, in order
    console: str
