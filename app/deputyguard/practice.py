"""Practice copies of the samples: where a prospect does what a sample only shows.

A sample is read-only and nothing here changes that. A practice copy is made for one sign-in from one sample and is a
database and a service of its own, in memory. That is what keeps it apart, and none of it rests on a check that could
be forgotten:

* It holds the copied rows of one sample and nothing else, so no request to it can reach a sample, a workspace of a
  person's own or another sign-in's copy. The file the workspaces of one's own are kept in is never opened for it.
* It is known by an identifier only the server makes (``pc-`` and sixteen characters). Every other workspace has
  another form of identifier, and the lookup always names the sign-in that made the copy as well.
* What marks it is ``TenantConfig.practice_of``, set when it is built. No request can supply it.
* Starting again deletes nothing in place. A fresh copy is built from the sample, takes the old one's place under a
  new identifier, and the old one is let go. The logs stay append-only everywhere.

In a practice copy one person plays every role of the sample. Each played role is a seat: a member of the copy with a
key of its own, which is the principal the record carries. The rules that keep two people apart (nobody approves what
they proposed, nobody checks their own decision) therefore hold between seats, through the same code as anywhere else.
A seat can be named only together with a practice copy of the caller's own. It is a demo control, not authentication.

A sample's screens also show what each role could do. Those pages are answered from a copy of the sample that nobody
can write to (``shown``), because the service works out who may do what from the workspace it is asked about. A
request that would record something is never answered from it.
"""
from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, replace
from datetime import datetime

import sqlalchemy as sa

from .authz import ROLE_TITLES, AuthContext, permissions_for
from .domain import iso
from .errors import Forbidden, InvalidRequest, NotFound, StaleRevision
from .store import Store, collector_runs, observations, quarantine, run_items, workspace_events

PREFIX = "pc-"
COPIED = (observations, collector_runs, run_items, quarantine, workspace_events)
# The roles every copy can be played in, whether or not its sample has an invented person for them: the ones the
# proposal, evidence-gap and rule-set workflows pass through.
PLAYED = ("technician", "owner", "reviewer", "compliance", "legal", "auditor", "security", "risk")
# Reads a sample answers for itself even where a page shows what a role could do. They are about the sample's own
# people, use, storage and settings, or hold a history the copied rows do not.
OWN_ANSWERS = frozenset({
    "members_list", "people_get", "log_list", "usage_get", "leaving_get", "data_rules", "sources_account",
    "trend_get", "pilot_get", "settings_get", "organisation_get", "schedules_list", "pins_list", "views_list"})


@dataclass(frozen=True)
class Seat:
    """One role as it is played in a copy."""

    key: str
    role: str
    person: str | None                    # the sample's invented person, if it has one for this role
    stands_for: str | None = None         # the sample sign-in this seat takes the place of


@dataclass
class Copy:
    id: str
    owner: str                            # the sign-in that made it
    sample: str                           # the sample's own identifier, which its records keep inside the copy
    label: str
    store: Store
    service: object
    seats: tuple[Seat, ...]
    made_at: datetime
    base: int                             # how many entries it was made with

    def entries(self) -> int:
        """What has been recorded since it was made. Starting again removes these and nothing else."""
        return len(self.store.events(self.sample)) - self.base

    def seat(self, key: str | None) -> AuthContext:
        """The played role as a caller. Only a current member of this copy is one."""
        if key is None:
            raise InvalidRequest("Say which role you are playing in this practice copy.")
        role = self.store.members(self.sample).get(key)
        if role is None:
            raise Forbidden("That is not a role of this practice copy.")
        return AuthContext(tenant_id=self.sample, principal=key, client="rest", permissions=permissions_for(role),
                           environments=frozenset(), all_environments=True, role=role)


def plain_label(label: str) -> str:
    """A sample's name without what is said about it in brackets."""
    return label.partition(" (")[0].strip()


def _seats(tenant) -> tuple[Seat, ...]:
    """A seat for each invented person of the sample, then one for each role it has nobody for.

    A seat has the key the sample's own records use for that person, where they use one. So the person who decided
    something in the sample is still that person here, and cannot check it as if they were somebody else.
    """
    actors = {person.name: person.key for person in tenant.people}
    seats = [Seat(actors.get(p.person, f"seat-{p.key}"), p.role, p.person, p.key)
             for p in tenant.principals if p.role in ROLE_TITLES]
    have = {seat.role for seat in seats}
    return (*seats, *(Seat(f"seat-{role}", role, None) for role in PLAYED if role not in have))


def _owner_ref(tenant, service) -> tuple[str, str] | None:
    """Who the business owner's seat is on the staff list: whoever the sample says it is, or whoever answers for most."""
    ctx = AuthContext(tenant_id=tenant.id, principal="fixture", client="rest", permissions=permissions_for("technician"),
                      environments=frozenset(), all_environments=True, role="technician")
    view, an = service.workspace._open(ctx)                                                              # noqa: SLF001
    people = {p.person_id: p.display_name for p in service.workspace._visible_people(view)}              # noqa: SLF001
    said = next((p.staff for p in tenant.principals if p.role == "owner" and p.staff in people), None)
    if said:
        return said, people[said]
    held: dict[str, int] = {}
    by_id = {p.id: p.person_id for p in service.workspace._visible_people(view)}                         # noqa: SLF001
    for agent in view.agents():
        owner = an.accountable(agent)
        if owner is not None and owner.person_id in by_id:
            held[by_id[owner.person_id]] = held.get(by_id[owner.person_id], 0) + 1
    if not held:
        return None
    ref = min(held, key=lambda r: (-held[r], r))
    return ref, people[ref]


def build(samples, sample: str, clock, *, ident: str = "", owner: str = "", shown: bool = False) -> Copy:
    """A fresh copy of one sample: its rows, its layout, and a seat for each role. The sample is only read.

    One a sample is `shown` through is never opened as a copy, so it speaks of itself by the sample's own name.
    """
    from .service import InventoryService

    tenant = samples.tenant(sample)
    if tenant is None or not tenant.synthetic:
        raise NotFound()
    home = samples._owner(sample) if hasattr(samples, "_owner") else samples                             # noqa: SLF001
    store = Store("sqlite://")
    for table in COPIED:
        with home._lock, home.engine.connect() as conn:                                                  # noqa: SLF001
            rows = [dict(row) for row in conn.execute(
                sa.select(table).where(table.c.tenant_id == sample).order_by(table.c.seq)).mappings()]
        if rows:
            with store.engine.begin() as conn:
                conn.execute(table.insert(), rows)
    service, now = InventoryService(store, clock=clock), clock()
    seats = _seats(tenant)
    by_sign_in = {seat.stands_for: seat for seat in seats if seat.stands_for}
    label = tenant.label if shown else f"Practice copy of {plain_label(tenant.label)}"
    store.put_tenant(tenant.model_copy(update={
        "synthetic": False, "practice_of": sample, "label": label,
        "principals": tuple(p.model_copy(update={"key": by_sign_in[p.key].key, "token": secrets.token_hex(16)})
                            for p in tenant.principals if p.key in by_sign_in)}))
    link = _owner_ref(store.tenant(sample), service)
    if link and not any(seat.role == "owner" and seat.person for seat in seats):
        seats = tuple(replace(seat, person=f"{link[1]} (sample person)") if seat.role == "owner" else seat for seat in seats)
    for seat in seats:
        store.put_account(seat.key, ROLE_TITLES[seat.role], secrets.token_hex(16))       # nobody is ever given this token
        store.name_account(seat.key, seat.person)
        store.append_event(sample, "membership_granted", subject=seat.key, actor="fixture", at=now, payload={"role": seat.role})
    if link:
        store.append_event(sample, "owner_linked", subject=link[0], actor="fixture", at=now,
                           payload={"member": next(s.key for s in seats if s.role == "owner")})
    zone = service.workspace.ext("base")._sample_zone(tenant)                                            # noqa: SLF001
    if zone:
        store.append_event(sample, "setting_set", subject="time_zone", actor="fixture", at=now, payload={"value": zone})
    return Copy(ident, owner, sample, label, store, service, seats, now, len(store.events(sample)))


class Practice:
    """The practice copies of one running DeputyGuard. In memory: they are gone when it stops."""

    def __init__(self, store, clock) -> None:
        self.store, self.clock = store, clock
        self._copies: dict[str, Copy] = {}
        self._shown: dict[str, Copy] = {}
        self._lock = threading.RLock()

    # -- finding one: always by the sign-in that made it --

    def copies(self, owner: str) -> list[Copy]:
        with self._lock:
            return sorted((c for c in self._copies.values() if c.owner == owner), key=lambda c: c.label)

    def find(self, owner: str, ident: str) -> Copy:
        with self._lock:
            found = self._copies.get(ident)
        if found is None or found.owner != owner:
            raise NotFound()                # another sign-in's, a sample, a workspace of one's own and nothing look alike
        return found

    # -- making one, and starting it again --

    def make(self, owner: str, sample: str) -> Copy:
        """This sign-in's copy of this sample: the one there is, or a new one."""
        with self._lock:
            held = next((c for c in self._copies.values() if (c.owner, c.sample) == (owner, sample)), None)
            return held or self._add(owner, sample)

    def _add(self, owner: str, sample: str) -> Copy:
        made = build(self.store, sample, self.clock, ident=PREFIX + secrets.token_hex(8), owner=owner)
        self._copies[made.id] = made
        return made

    def restart(self, owner: str, ident: str, entries: int) -> tuple[Copy, int]:
        """Put a fresh copy in the old one's place. ``entries`` is what the person was told would go."""
        with self._lock:
            old = self.find(owner, ident)
            gone = old.entries()
            if gone != entries:
                raise StaleRevision(f"This practice copy now holds {gone} {'entry' if gone == 1 else 'entries'} recorded since it "
                                    "was made, which is not what you were shown. Nothing was removed. Read it again first.")
            fresh = self._add(owner, old.sample)
            del self._copies[old.id]        # let go of, database and all; nothing else refers to it
            return fresh, gone

    # -- what a sample's roles could do --

    def shown(self, sample: str) -> Copy:
        with self._lock:
            if sample not in self._shown:
                self._shown[sample] = build(self.store, sample, self.clock, shown=True)
            return self._shown[sample]


def of(service) -> Practice:
    """The practice copies kept beside this service. One set per running DeputyGuard."""
    return service.workspace.ext("demo").practice


def says(copy: Copy) -> dict:
    """One copy as its owner is told of it."""
    return {"id": copy.id, "label": copy.label, "sample": {"id": copy.sample, "label": plain_label(copy.label.removeprefix("Practice copy of "))},
            "made_at": iso(copy.made_at), "entries": copy.entries(),
            "seats": [{"key": s.key, "role": s.role, "title": ROLE_TITLES[s.role], "person": s.person, "stands_for": s.stands_for}
                      for s in copy.seats],
            "note": "A disposable copy of a sample, kept in memory. It is gone when DeputyGuard stops. It counts against no plan."}


def named(body, copy: Copy, *, label: str, ident: str, synthetic: bool, practice: bool):
    """The same answer with the workspace named as the caller knows it. Inside a copy it keeps the sample's identifier.

    A sample's page says that its records are synthetic wherever it says so at all, whichever copy worked it out.
    """
    if isinstance(body, list):
        return [named(v, copy, label=label, ident=ident, synthetic=synthetic, practice=practice) for v in body]
    if not isinstance(body, dict):
        return body
    if body.get("id") == copy.sample and "label" in body:
        body = {**body, "id": ident, "label": label, **({"practice": True} if practice else {})}
    if synthetic and body.get("synthetic") is False:
        body = {**body, "synthetic": True}
    return {k: named(v, copy, label=label, ident=ident, synthetic=synthetic, practice=practice) for k, v in body.items()}
