"""What members of a workspace have recorded, read back from its event log as of one moment.

Evidence says what sources reported. This module says what people decided: who accepted an asset,
which request was approved and for how long, which new access a reviewer has accepted for a time,
and when an asset is next reviewed. The two are kept apart. A decision never becomes an observation,
and nothing recorded here grants, restores or removes access anywhere.

Everything is folded from the append-only log each time it is read, so a decision cannot be edited
after the fact: a later event can only add to what an earlier one said.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime

from .domain import iso

OWNER_ROLE = {"owner": "business", "backup": "backup"}       # the word a caller uses -> the slot on the asset
ROLE_WORD = {"business": "owner", "backup": "backup"}
OPERATIONS = ("read", "write", "delete", "send")
PENDING = ("in_review", "approved")                           # states a material change can invalidate
OPEN = ("draft", "in_review", "approved", "changes_requested")


def path_key(action: str, resource: str) -> str:
    """One thing an asset can do to one resource, by the granting system's own identifier."""
    return f"{action}:{resource}"


@dataclass(frozen=True)
class Proposal:
    """A person proposed for a role on an asset, and what was recorded as their answer."""

    role: str                        # business | backup
    person_ref: str                  # the roster's staff identifier
    at: datetime
    by: str
    response: str | None = None      # accept | decline
    responded_at: datetime | None = None
    responded_by: str | None = None
    said: str | None = None          # how the answer was confirmed, as the member typed it
    next_review: str | None = None
    own: bool = False                # the proposed person answered for themselves, signed in as a business owner
    question: dict | None = None     # {text, at, by}: what they asked before answering; the proposal stays open


@dataclass(frozen=True)
class Review:
    next_review: str
    at: datetime
    by: str
    attested: bool = True            # False: the date was set from a tier at go-live, and nobody has reviewed it yet


@dataclass
class RequestRecord:
    id: str
    key: str                         # the caller's operation key
    digest: str                      # of the arguments as first received
    body: dict                       # the validated proposal
    held: list[str]                  # operations the asset already had on the resource when it was proposed
    by: str
    client: str
    at: datetime
    state: str = "draft"             # draft | in_review | approved | rejected | changes_requested | withdrawn | invalidated
    revision: int = 1
    baseline: list[str] = field(default_factory=list)    # material paths when it was sent for review
    decision: dict | None = None     # {decision, operations, note, by, at}
    invalidated: dict | None = None  # {at, reasons, paths}
    seen_in_place_at: datetime | None = None
    history: list[dict] = field(default_factory=list)

    @property
    def approved_operations(self) -> list[str]:
        if self.decision is None or self.decision["decision"] != "approve":
            return []
        return list(self.decision["operations"])

    def effective_state(self, today: str) -> str:
        """The recorded state, or ``expired`` once the date it was bounded by has passed."""
        if self.state in OPEN and today > self.body["expires_on"]:
            return "expired"
        return self.state


_HISTORY = {
    "request_proposed": ("proposed", "Drafted. A draft asks for nothing until it is sent for approval."),
    "request_submitted": ("submitted", "Sent for approval."),
    "request_withdrawn": ("withdrawn", "Withdrawn by the workspace."),
    "request_seen_in_place": ("seen_in_place", "The access export listed the approved access for the first time."),
}
_DECIDED = {"approve": "approved", "reject": "rejected", "request_changes": "changes_requested"}


def fold_requests(events) -> dict[str, RequestRecord]:
    """Every access request of a workspace, in the order they were proposed."""
    records: dict[str, RequestRecord] = {}
    for event in events:
        if not event.kind.startswith("request_"):
            continue
        payload = event.payload
        if event.kind == "request_proposed":
            records[event.subject] = RequestRecord(
                id=event.subject, key=payload["key"], digest=payload["digest"], body=payload["body"],
                held=list(payload.get("held", [])), by=event.actor, client=payload["client"], at=event.at)
        record = records.get(event.subject)
        if record is None:
            continue
        entry = {"at": iso(event.at), "by": event.actor}
        if event.kind in _HISTORY:
            kind, text = _HISTORY[event.kind]
            record.history.append({**entry, "type": kind, "text": text})
        if event.kind == "request_submitted":
            record.state, record.baseline = "in_review", list(payload.get("baseline", []))
            record.revision += 1
        elif event.kind == "request_decided":
            record.state = _DECIDED[payload["decision"]]
            record.decision = {**payload, "by": event.actor, "at": iso(event.at)}
            record.revision += 1
            said = {"approved": "Approved: " + ", ".join(payload["operations"]) + ".", "rejected": "Rejected.",
                    "changes_requested": "Sent back for changes."}[record.state]
            record.history.append({**entry, "type": record.state,
                                   "text": said + (f" {payload['note']}" if payload.get("note") else "")})
        elif event.kind == "request_withdrawn":
            record.state = "withdrawn"
            record.revision += 1
        elif event.kind == "request_invalidated":
            record.state = "invalidated"
            record.invalidated = {"at": iso(event.at), "reasons": list(payload["reasons"]), "paths": list(payload["paths"])}
            record.revision += 1
            record.history.append({**entry, "type": "invalidated", "text": " ".join(payload["reasons"])})
        elif event.kind == "request_seen_in_place":
            record.seen_in_place_at = event.at
        elif event.kind == "request_decision_refused":
            record.history.append({**entry, "type": "decision_refused",
                                   "text": "A decision by the person who asked was refused and changed nothing."})
    return records


@dataclass
class Decisions:
    today: str
    proposals: dict[tuple[str, str], Proposal] = field(default_factory=dict)   # (asset key, role) -> latest
    accepted: dict[tuple[str, str], Proposal] = field(default_factory=dict)    # (asset key, role) -> stands
    reviews: dict[str, Review] = field(default_factory=dict)                   # asset key -> next review
    kept: dict[str, datetime] = field(default_factory=dict)                    # asset key -> last keep decision
    covered: dict[str, dict[str, str]] = field(default_factory=dict)           # asset key -> path -> until
    routed: dict[str, dict] = field(default_factory=dict)                      # asset key -> latest routing
    change_approvals: dict[str, list[dict]] = field(default_factory=dict)      # asset key -> approvals of a change
    contracts: dict[str, dict] = field(default_factory=dict)                   # asset key -> latest answers
    requests: dict[str, RequestRecord] = field(default_factory=dict)
    log: dict[str, list] = field(default_factory=dict)                         # asset key -> events about it

    def covers(self, asset_key: str | None, path: str) -> bool:
        """Whether a current approval or a reviewer's time-limited acceptance covers this exact path."""
        until = self.covered.get(asset_key or "", {}).get(path)
        return until is not None and until >= self.today

    def _cover(self, asset_key: str, path: str, until: str) -> None:
        held = self.covered.setdefault(asset_key, {})
        if until > held.get(path, ""):
            held[path] = until


def build(store, tenant_id: str, now: datetime) -> Decisions:
    """Fold the workspace log up to ``now``. Anything recorded later is left out, so an earlier week reads as it was."""
    out = Decisions(today=now.date().isoformat())
    events = [e for e in store.events(tenant_id) if e.at <= now]
    for event in events:
        kind, key, payload = event.kind, event.subject, event.payload
        if kind == "owner_assigned":
            role = payload.get("role", "business")
            out.proposals[(key, role)] = Proposal(role=role, person_ref=payload["person_id"], at=event.at, by=event.actor)
        elif kind == "owner_responded":
            role = payload["role"]
            proposal = out.proposals.get((key, role))
            if proposal is None or proposal.response is not None:
                continue                # an answer always follows the proposal it answers
            answered = Proposal(role=role, person_ref=proposal.person_ref, at=proposal.at, by=proposal.by,
                                response=payload["response"], responded_at=event.at, responded_by=event.actor,
                                said=payload.get("note"), next_review=payload.get("next_review"),
                                own=bool(payload.get("own")), question=proposal.question)
            out.proposals[(key, role)] = answered
            if answered.response == "accept":
                out.accepted[(key, role)] = answered
                if answered.next_review:
                    out.reviews[key] = Review(answered.next_review, event.at, event.actor)
        elif kind == "owner_asked":
            proposal = out.proposals.get((key, payload["role"]))
            if proposal is None or proposal.response is not None:
                continue                # a question is about a proposal that is still waiting
            out.proposals[(key, payload["role"])] = replace(proposal, question={
                "text": payload["text"], "at": iso(event.at), "by": event.actor})
        elif kind == "asset_kept":
            out.reviews[key] = Review(payload["next_review"], event.at, event.actor)
            out.kept[key] = event.at
        elif kind == "asset_went_live":
            out.reviews[key] = Review(payload["next_review"], event.at, event.actor, attested=False)
        elif kind == "contract_recorded":
            out.contracts[key] = {**payload, "at": iso(event.at), "by": event.actor}
            if payload.get("review_on"):
                out.reviews[key] = Review(payload["review_on"], event.at, event.actor)
        elif kind == "change_routed":
            out.routed[key] = {**payload, "at": iso(event.at), "by": event.actor}
        elif kind == "change_approved":
            out.change_approvals.setdefault(key, []).append({**payload, "at": iso(event.at), "by": event.actor})
            out.routed.pop(key, None)       # the review that was asked for has happened; what comes later is new
            for path in payload["paths"]:
                out._cover(key, path, payload["until"])
        if kind in ("owner_assigned", "owner_responded", "owner_asked", "asset_kept", "contract_recorded",
                    "change_routed", "change_approved") and key:
            out.log.setdefault(key, []).append(event)
    out.requests = fold_requests(events)
    for record in out.requests.values():
        # Only an approval that still stands covers anything: not one that was invalidated or withdrawn, and not
        # one whose date has passed.
        if record.effective_state(out.today) == "approved":
            for operation in record.approved_operations:
                out._cover(record.body["asset_key"], path_key(operation, record.body["resource"]),
                           record.body["expires_on"])
    return out
