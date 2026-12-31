"""Clocks: a due time worked out from facts a person recorded. Nothing is decided and nothing is submitted.

An **incident** is a record a person opens under an activated pack. It holds *facts*, each kept apart with the
zone it was recorded in and the same instant in UTC: the occurrence, the detection, the discovery, the provider's
awareness, the firm's own, the determination, a payment, a filing, an acknowledgement. A requirement's clock
starts from the one fact its version names, and from no other.

* Every change is a new **calculation**. The earlier ones are kept exactly as they were worked out, with the
  version of the pack they used.
* Nothing gets looser without review. A change that would move a due time later, or end a running clock, is a
  proposal until counsel confirms that calculation. A change that makes a due time earlier applies at once.
* A fact that is unconfirmed, a date with no time of day, an event nobody has classified and a count nobody has
  recorded do not stop a clock. It runs as a precaution, says why, and asks for review at once.
* Elapsed hours are counted in UTC, so a daylight-saving change gains or loses nothing. A calendar day is the day
  in the zone the incident is read in, and ends at 23:59:59 there.
* An affected population is numbers only. People are excluded on evidence, and a missing log excludes nobody.
* A decision to notify, or not to, is counsel's. That something was done is a person's record of where the receipt
  is kept. An action recorded late stays late, whatever a later calculation says.

An incident can also be a plain record with no rule set at all: what happened, in a person's words, the provider
whose incident it is, the systems affected and whether client information was involved. Such an incident has no
clock, because a clock exists only under requirements a named approver activated, and it says so. A rule set
that is active can be attached later. An incident may record the case it was opened from.

The rules come from synthetic example packs. The internal targets are example policy. No output here is a legal
conclusion, and DeputyGuard notifies nobody outside the company and files nothing.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from . import obligations as ob
from .authz import AuthContext
from .domain import iso, make_id
from .errors import CaseRefused, Forbidden, InvalidRequest, NotFound, StaleRevision
from .service import valid_id
from .workspace import WorkspaceRef

UTC = timezone.utc
SHORT = timedelta(hours=24)                 # a clock this short, or an uncertain one, is escalated at once
OPEN = ("running", "precautionary", "overdue")
MAX_PEOPLE = 50_000_000
# Whether client or customer information was involved. "Not known" is an answer; it is never read as "no".
CLIENT_INFORMATION = {"yes": "Yes", "no": "No", "not_known": "Not known"}
# The cases an incident can be opened from, by the prefix of the case's identifier.
ORIGINS = {"quarantine": ("qtn", "an out of service (quarantine) case", "/quarantine/"),
           "retirement": ("ret", "a retirement case", "/retirement/"),
           "destruction": ("dst", "a disposal case", "/destruction/")}
NO_RULE_SET = ("This incident has no rule set, so it has no clocks. A clock exists only under requirements a named "
               "approver switched on. That is not a statement that nothing is due.")
SAYS = ("Due times worked out from facts a person recorded and from example rules a named approver switched on. "
        "Not a legal conclusion: a qualified person checks each classification and each count. DeputyGuard "
        "notifies nobody outside the company and files nothing.")
STATE_CODE = ob.JURISDICTION


# --- time -----------------------------------------------------------------------------------------------------------

def local(moment: datetime, zone: str) -> str:
    return moment.astimezone(ZoneInfo(zone)).isoformat(timespec="seconds")


def instant(value, zone: str, precision: str = "minute", name: str = "at") -> datetime:
    """One instant from what a person typed, read in ``zone`` when it carries no offset of its own."""
    z = ZoneInfo(zone)
    if not isinstance(value, str) or not 10 <= len(value) <= 35:
        raise InvalidRequest(f"{name} must be a date and time such as 2026-12-28T14:20:00-07:00.")
    try:
        if precision == "date":
            if len(value) != 10:
                raise ValueError
            return datetime.combine(date.fromisoformat(value), time(0, 0), tzinfo=z).astimezone(UTC)
        if len(value) == 10:
            raise ValueError
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise InvalidRequest(
            f"{name} must be a date and time such as 2026-12-28T14:20:00-07:00, or a date alone with precision "
            "set to date.") from None
    if parsed.tzinfo is not None:
        return parsed.astimezone(UTC)
    first, second = parsed.replace(tzinfo=z, fold=0), parsed.replace(tzinfo=z, fold=1)
    if first.astimezone(UTC).astimezone(z).replace(tzinfo=None) != parsed:
        raise InvalidRequest(f"{value} does not exist in {zone}: the clocks went forward over it. Give the time "
                             "with its UTC offset.")
    if first.utcoffset() != second.utcoffset():
        raise InvalidRequest(f"{value} happened twice in {zone}: the clocks went back over it. Give the time with "
                             "its UTC offset.")
    return first.astimezone(UTC)


def _end_of(day: date, zone: str) -> datetime:
    return datetime.combine(day, time(23, 59, 59), tzinfo=ZoneInfo(zone)).astimezone(UTC)


def due_time(method: dict, start: datetime, zone: str) -> datetime:
    day = start.astimezone(ZoneInfo(zone)).date()
    if method["kind"] == "elapsed_hours":
        return start + timedelta(hours=method["hours"])
    if method["kind"] == "calendar_days":
        return _end_of(day + timedelta(days=method["days"]), zone)
    if method["kind"] == "end_of_next_calendar_day":
        return _end_of(day + timedelta(days=1), zone)
    return _end_of(date(day.year, 12, 31) + timedelta(days=method["days"]), zone)      # days_after_year_end


def _target(due: datetime, lead: dict | None, start: datetime | None = None) -> datetime:
    target = due - timedelta(**(lead or {}))
    return max(target, start) if start else target


# --- the affected population: numbers only ----------------------------------------------------------------------

def population(in_scope, exclusions, attributable, unlogged, by_state) -> dict:
    def count(value, name: str, least: int = 0) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not least <= value <= MAX_PEOPLE:
            raise InvalidRequest(f"{name} must be a whole number of people.")
        return value

    total = count(in_scope, "in_scope")
    left_out = []
    for row in exclusions or []:
        if not isinstance(row, dict) or set(row) != {"count", "evidence"} or not isinstance(row["evidence"], str) \
                or not 1 <= len(row["evidence"].strip()) <= 200:
            raise InvalidRequest("Each exclusion is {count, evidence}: how many people, and the evidence that shows "
                                 "they were not affected. A missing log excludes nobody.")
        left_out.append({"count": count(row["count"], "An exclusion's count", 1), "evidence": row["evidence"].strip()})
    excluded = sum(row["count"] for row in left_out)
    if excluded > total:
        raise InvalidRequest("More people are excluded than are in scope.")
    potential = total - excluded
    states = []
    for row in by_state or []:
        if not isinstance(row, dict) or set(row) != {"state", "count"} or not isinstance(row["state"], str) \
                or not STATE_CODE.fullmatch(row["state"]):
            raise InvalidRequest("Each row of by_state is {state, count}, with a code such as US-IL.")
        states.append({"state": row["state"], "count": count(row["count"], "A state's count", 1)})
    if len({row["state"] for row in states}) != len(states) or sum(row["count"] for row in states) > potential:
        raise InvalidRequest("The counts by state name each state once and add up to no more people than are "
                             "potentially affected.")
    known = None if attributable is None else count(attributable, "attributable")
    silent = None if unlogged is None else count(unlogged, "unlogged")
    if (known or 0) > potential or (silent or 0) > potential:
        raise InvalidRequest("That is more people than are potentially affected.")
    return {"in_scope": total, "exclusions": left_out, "excluded": excluded, "potential": potential,
            "attributable": known, "unlogged": silent, "by_state": sorted(states, key=lambda r: (-r["count"], r["state"]))}


def _people_says(p: dict) -> str:
    n = p["potential"]
    text = (f"{n} people are potentially affected: {p['in_scope']} in scope"
            + (f" less {p['excluded']} excluded on evidence." if p["excluded"] else "."))
    if p["attributable"] is not None:
        text += f" {p['attributable']} can be tied to individual access records."
    text += " A missing log excludes nobody"
    text += (f": the {p['unlogged']} people whose access cannot be shown either way stay in."
             if p["unlogged"] else ".")
    return text + f" This is a count for a qualified person to check, not a finding that {n} disclosures took place."


# --- one calculation ----------------------------------------------------------------------------------------------

def _condition(rule: dict, event: str | None, people: dict | None, events: dict) -> tuple[bool | None, list[str]]:
    """Does this clock open? True, False, or None when nobody has recorded what decides it."""
    verdicts: list[bool | None] = []
    why: list[str] = []
    if rule["events"] is not None:
        wanted = " or ".join(events[e].lower() for e in rule["events"])
        if event is None:
            verdicts.append(None)
            why.append("The event has not been classified.")
        elif event not in rule["events"]:
            verdicts.append(False)
            why.append(f"The event is classified as {events[event].lower()}. This clock is for {wanted}.")
        else:
            verdicts.append(True)
    test = rule["condition"]
    if test is not None:
        limit, over = test["value"], test["op"]
        words = {">=": f"{limit} or more", "<": f"fewer than {limit}", ">": f"more than {limit}"}[over]
        if test["measure"] == "people_total":
            value = people["potential"] if people else None
            seen = f"{value} people are potentially affected. This clock is for {words}."
        else:
            words += " residents of one state"
            top = people["by_state"][0]["count"] if people and people["by_state"] else None
            # With no split by state, a total at or under the line still settles it: no state can hold more.
            value = top if top is not None else people["potential"] if people and people["potential"] <= limit else None
            seen = (f"The largest count recorded for one state is {top}. This clock is for {words}." if top is not None
                    else f"{value} people are potentially affected in all. This clock is for {words}.")
        if value is None:
            verdicts.append(None)
            why.append("The counts that decide this have not been recorded.")
        else:
            met = {">=": value >= limit, "<": value < limit, ">": value > limit}[over]
            verdicts.append(met)
            if not met:
                why.append(seen + " Not a legal conclusion: a qualified person checks the counts.")
    if False in verdicts:
        return False, [w for w in why if "not been" not in w]
    return (None if None in verdicts else True), why


def calculate(pack: dict, events: dict, event: str | None, facts: dict, people: dict | None, zone: str) -> list[dict]:
    """Every clock of the pack's version, from these facts. Kept with the calculation, exactly as worked out."""
    out = []
    for rule in pack["obligations"]:
        method = rule["method"]
        if method is None or method["kind"] == "annual_fixed_date":
            continue
        entry = {"key": rule["key"], "state": "waiting", "uncertain": False, "why": [], "trigger": None,
                 "method": method["kind"], "start_utc": None, "legal_due_utc": None, "legal_due_local": None,
                 "internal_target_utc": None, "internal_target_local": None}
        fact = facts.get(rule["trigger"])
        if fact is not None:
            opens, why = _condition(rule, event, people, events)
            entry["why"] = why
            entry["trigger"] = {"fact": fact["fact"], "at_utc": fact["utc"], "at_local": fact["local"],
                                "zone": fact["zone"], "precision": fact["precision"], "confirmed": fact["confirmed"]}
            if opens is False:
                entry["state"] = "not_opened"
            else:
                start = datetime.fromisoformat(fact["utc"].replace("Z", "+00:00"))
                due = due_time(method, start, zone)
                target = _target(due, rule["lead"], start)
                if not fact["confirmed"]:
                    entry["why"].append(f"{ob.FACTS[fact['fact']].capitalize()} has not been confirmed.")
                if fact["precision"] == "date" and method["kind"] == "elapsed_hours":
                    entry["why"].append("Only the date is known. The time of day is not known, so the hours are "
                                        "counted from the first minute of that day.")
                entry.update(state="started", uncertain=bool(entry["why"]) or opens is None, start_utc=fact["utc"],
                             legal_due_utc=iso(due), legal_due_local=local(due, zone),
                             internal_target_utc=iso(target), internal_target_local=local(target, zone))
        out.append(entry)
    return out


# --- models ---------------------------------------------------------------------------------------------------------

class ClockView(BaseModel):
    id: str
    incident: dict | None
    obligation: dict
    recipient: str | None
    owner: ob.Named
    trigger: dict | None
    method: str
    method_words: str | None
    status: str                      # waiting | not_opened | running | precautionary | overdue | met | late | no_notice
    uncertain: bool
    legal_due_utc: str | None
    legal_due_local: str | None
    zone: str
    internal_target_utc: str | None
    internal_target_local: str | None
    calculation: int | None
    review: str | None               # awaiting | confirmed
    proposed: dict | None
    decision: dict | None
    receipt: dict | None
    covers_year: int | None
    says: str


class CalculationView(BaseModel):
    number: int
    at: str
    by: str
    reason: str
    pack_version: str
    event: str | None
    changed: list[str]
    review: dict | None
    in_force: bool
    superseded: bool
    clocks: list[dict]


class IncidentRow(BaseModel):
    id: str
    number: str
    title: str
    pack: str | None                 # None: a plain record with no rule set, and so no clocks
    event: str | None
    event_words: str | None
    zone: str
    opened_at: str
    opened_by: str
    open_clocks: int
    next_due_utc: str | None
    next_due_local: str | None
    awaiting_review: bool


class IncidentView(IncidentRow):
    workspace: WorkspaceRef
    revision: int
    as_of: str
    events: list[dict]
    fact_names: list[dict]
    facts: list[dict]
    population: dict | None
    calculations: list[CalculationView]
    clocks: list[ClockView]
    can: dict[str, bool]
    says: str
    account: dict | None = None      # what happened, the provider, the systems, client information, the sender
    origin: dict | None = None       # the case it was opened from: {kind, words, case_id, href}
    opened: dict | None = None       # who opened it and when this computer stored it
    next: dict | None = None         # the next legal date of this incident: {due_utc, due_local, zone, title, owner}
    chronology: list[dict] = []
    client_information: list[dict] = []
    rule_sets: list[dict] = []       # the active rule sets it could be put under, while it has none
    no_rule_set: str | None = None
    sender: dict | None = None       # {id, name}: the person who gives the notice. DeputyGuard sends nothing.


class NextLegalDate(BaseModel):
    """What every member may know: that a legal date is running and when. Nothing about what it concerns."""

    workspace: dict
    as_of: str
    exists: bool
    due_utc: str | None
    due_local: str | None
    zone: str | None
    overdue: bool
    owner: str | None                # the person named to see it done, or None where nobody is named
    running: int
    says: str


class IncidentsPage(BaseModel):
    workspace: WorkspaceRef
    incidents: list[IncidentRow]
    packs: list[dict]
    zone: str | None
    can: dict[str, bool]
    plan_note: str | None
    says: str


class DeadlinesView(BaseModel):
    workspace: WorkspaceRef
    as_of: str
    before: str | None
    clocks: list[ClockView]
    pending: list[dict]
    can: dict[str, bool]
    says: str


# --- replay ---------------------------------------------------------------------------------------------------------

def incidents(store, tenant_id: str) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for event in store.events(tenant_id):
        p = event.payload
        if event.kind == "incident_opened":
            found[event.subject] = {
                "id": event.subject, "number": p["number"], "title": p["title"], "pack": p["pack"], "zone": p["zone"],
                "event": p["event"], "opened_at": event.at, "opened_by": event.actor, "facts": {}, "population": None,
                "calculations": [], "decisions": {}, "receipts": {}, "revision": 0, "account": None,
                "sender": None, "targets": {},       # who gives the notice, and this workspace's own earlier date for it
                "origin": p.get("origin"), "log": [event]}
            continue
        inc = found.get(p.get("incident") if isinstance(p, dict) else None) or found.get(event.subject)
        if inc is None:
            continue
        if event.kind in ("incident_recorded", "calculation_reviewed", "clock_decided", "clock_receipt",
                          "incident_account", "incident_notice_plan"):
            inc["log"].append(event)
        if event.kind == "incident_account":
            inc["account"] = {**p["account"], "event": event}
            inc["sender"] = p["account"]["sender"] or inc["sender"]
            if p.get("pack"):
                inc["pack"] = p["pack"]
        elif event.kind == "incident_notice_plan":
            inc["sender"] = p["sender"] or inc["sender"]
            inc["targets"].update({t["clock_id"]: t["at_utc"] for t in p["targets"]})
        elif event.kind == "incident_recorded":
            inc["facts"], inc["population"], inc["event"] = p["facts"], p["population"], p["event"]
            inc["calculations"].append({**p, "number": len(inc["calculations"]) + 1, "at": event.at, "by": event.actor,
                                        "review": None})
        elif event.kind == "calculation_reviewed":
            inc["calculations"][p["calculation"] - 1]["review"] = {
                "by": event.actor, "at": iso(event.at), "outcome": p["outcome"], "note": p.get("note")}
        elif event.kind == "clock_decided":
            inc["decisions"][event.subject] = {"decision": p["decision"], "reason_ref": p["reason_ref"],
                                               "by": event.actor, "at": iso(event.at)}
        elif event.kind == "clock_receipt":
            inc["receipts"][event.subject] = p["receipt"]
        else:
            continue
        inc["revision"] += 1
    return found


def _standalone(store, tenant_id: str) -> tuple[dict, dict]:
    """Decisions and receipts on clocks that belong to no incident: the annual ones."""
    decided, done = {}, {}
    for event in store.events(tenant_id):
        if event.kind == "clock_decided" and event.payload.get("incident") is None:
            decided[event.subject] = {"decision": event.payload["decision"], "reason_ref": event.payload["reason_ref"],
                                      "by": event.actor, "at": iso(event.at)}
        elif event.kind == "clock_receipt" and event.payload.get("incident") is None:
            done[event.subject] = event.payload["receipt"]
    return decided, done


def _moment(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _in_force(inc: dict, key: str) -> dict:
    """The calculation that governs one clock. Nothing looser than the last confirmed one applies unreviewed."""
    live = [c for c in inc["calculations"] if not (c["review"] and c["review"]["outcome"] == "returned")]
    confirmed = [c for c in live if c["review"]]
    floor = confirmed[-1]["number"] if confirmed else 0
    candidates = [c for c in live if c["number"] >= floor]

    def entry(calc):
        return next((e for e in calc["clocks"] if e["key"] == key), None)

    started = [(c, entry(c)) for c in candidates if entry(c) and entry(c)["state"] == "started"]
    latest = live[-1] if live else None
    if not started:
        return {"calc": latest, "entry": entry(latest) if latest else None, "proposed": None,
                "review": "confirmed" if latest and latest["review"] else "awaiting" if latest else None}
    calc, chosen = min(started, key=lambda pair: (pair[1]["legal_due_utc"], -pair[0]["number"]))
    proposed = None
    newest = entry(latest)
    if latest["number"] != calc["number"]:
        if newest is None or newest["state"] != "started":
            proposed = {"calculation": latest["number"], "legal_due_utc": None, "legal_due_local": None,
                        "effect": "would_end"}
        elif newest["legal_due_utc"] > chosen["legal_due_utc"]:
            proposed = {"calculation": latest["number"], "legal_due_utc": newest["legal_due_utc"],
                        "legal_due_local": newest["legal_due_local"], "effect": "later"}
    return {"calc": calc, "entry": chosen, "proposed": proposed,
            "review": "confirmed" if calc["review"] else "awaiting"}


class Clocks:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- one clock, as it stands now --

    @staticmethod
    def _requirement(rule: dict, pack_id: str) -> dict:
        return {"id": f"{pack_id}/{rule['key']}", "key": rule["key"], "title": rule["title"],
                "authority": rule["authority"], "output": rule["output"], "citation": rule["citation"],
                "source_url": rule["source_url"]}

    def _clock(self, tenant_id: str, inc: dict, rule: dict, live: dict, now: datetime) -> ClockView:
        clock_id = make_id("clk", tenant_id, inc["id"], rule["key"])
        force = _in_force(inc, rule["key"])
        entry, calc = force["entry"], force["calc"]
        decision, receipt = inc["decisions"].get(clock_id), inc["receipts"].get(clock_id)
        noun = ob.FACTS[rule["trigger"]]
        trigger = dict(entry["trigger"], words=noun.capitalize()) if entry and entry["trigger"] else None
        started = bool(entry and entry["state"] == "started")
        uncertain = bool(started and entry["uncertain"])
        if not started:
            status = entry["state"] if entry else "waiting"
            says = (" ".join(entry["why"]) if status == "not_opened" else
                    f"{noun.capitalize()} has not been recorded, so this clock has not started.")
        elif receipt:
            status = "late" if receipt["late"] else "met"
            says = (f"Recorded as done after the due time in force then ({receipt['due_then_utc']}, calculation "
                    f"{receipt['calculation']}). A later calculation does not change that: it is not relabelled as "
                    "on time." if receipt["late"] else
                    "Recorded as done before the due time in force then. The receipt is kept where the record says.")
        elif decision and decision["decision"] == "no_notice":
            status = "no_notice"
            says = f"Counsel recorded that no notice is required. The reasoning is kept at {decision['reason_ref']}."
        elif now > _moment(entry["legal_due_utc"]):
            status = "overdue"
            says = ("The legal due time has passed and nothing is recorded as done. A message to staff is not a "
                    "notice to anyone outside.")
        elif uncertain:
            status = "precautionary"
            says = " ".join(entry["why"]) + " It runs as a precaution until a named person says otherwise."
        else:
            status = "running"
            says = f"Running from {noun}. Nothing is recorded as done yet."
        if force["proposed"]:
            says += (" The newest calculation would end this clock. It stays in force until counsel checks that."
                     if force["proposed"]["effect"] == "would_end" else
                     " The newest calculation would move the due time later. The earlier one stays in force until "
                     "counsel checks that.")
        # A target a person set stands for as long as it is not after the legal date. That date is never moved by it.
        chosen = inc["targets"].get(clock_id)
        chosen = chosen if started and chosen and _moment(chosen) <= _moment(entry["legal_due_utc"]) else None
        return ClockView(
            id=clock_id, incident={"id": inc["id"], "number": inc["number"]},
            obligation=self._requirement(rule, inc["pack"]), recipient=rule["recipient"], owner=live["owner"],
            trigger=trigger, method=rule["method"]["kind"], method_words=ob.clock_words(rule), status=status,
            uncertain=uncertain, legal_due_utc=entry["legal_due_utc"] if started else None,
            legal_due_local=entry["legal_due_local"] if started else None, zone=inc["zone"],
            internal_target_utc=chosen or (entry["internal_target_utc"] if started else None),
            internal_target_local=local(_moment(chosen), inc["zone"]) if chosen else
            entry["internal_target_local"] if started else None,
            calculation=calc["number"] if calc else None, review=force["review"], proposed=force["proposed"],
            decision=decision, receipt=receipt, covers_year=None, says=says)

    def _incident_clocks(self, tenant_id: str, inc: dict, now: datetime) -> list[ClockView]:
        live = ob.active(self.store, tenant_id, inc["pack"]) if inc["pack"] else None
        if live is None:
            return []
        return [self._clock(tenant_id, inc, rule, live, now) for rule in live["obligations"]
                if rule["method"] is not None and rule["method"]["kind"] != "annual_fixed_date"]

    def _annual(self, tenant_id: str, now: datetime) -> list[ClockView]:
        """A yearly filing covers the calendar year before. One clock for each year, from activation on."""
        zone = ob.profile(self.store, tenant_id)["zone"] or "UTC"
        decided, done = _standalone(self.store, tenant_id)
        today = now.astimezone(ZoneInfo(zone)).date()
        out = []
        for pack_id, made in ob.activations(self.store, tenant_id).items():
            live = ob.active(self.store, tenant_id, pack_id)
            for rule in live["obligations"]:
                method = rule["method"]
                if method is None or method["kind"] != "annual_fixed_date":
                    continue
                for year in range(made[0]["at"].astimezone(ZoneInfo(zone)).year - 1, today.year + 1):
                    due = _end_of(date(year + 1, method["month"], method["day"]), zone)
                    if due < made[0]["at"]:
                        continue                          # that filing fell due before the pack was activated here
                    clock_id = make_id("clk", tenant_id, "annual", pack_id, rule["key"], str(year))
                    receipt, decision = done.get(clock_id), decided.get(clock_id)
                    target = _target(due, rule["lead"])
                    status = (("late" if receipt["late"] else "met") if receipt else
                              "no_notice" if decision and decision["decision"] == "no_notice" else
                              "overdue" if now > due else "running")
                    says = {"met": "Recorded as filed, by a person, with where the receipt is kept.",
                            "late": "Recorded as filed after the due date. It is not relabelled as on time.",
                            "no_notice": "Counsel recorded that this filing is not required.",
                            "overdue": "The due date has passed and no receipt is recorded for this year.",
                            "running": f"Covers the calendar year {year}. No proof of disposal is recorded for it yet."}[status]
                    out.append(ClockView(
                        id=clock_id, incident=None, obligation=self._requirement(rule, pack_id),
                        recipient=rule["recipient"], owner=live["owner"], trigger=None, method=method["kind"],
                        method_words=ob.clock_words(rule), status=status, uncertain=False, legal_due_utc=iso(due),
                        legal_due_local=local(due, zone), zone=zone, internal_target_utc=iso(target),
                        internal_target_local=local(target, zone), calculation=None, review=None, proposed=None,
                        decision=decision, receipt=receipt, covers_year=year,
                        says=f"{says} {rule['note'] or ''}".strip()))
        return out

    def rows(self, tenant_id: str, now: datetime) -> list[ClockView]:
        """Every clock of the workspace as it stands. Read by the lists and by the attention queue."""
        out = []
        for inc in incidents(self.store, tenant_id).values():
            out += self._incident_clocks(tenant_id, inc, now)
        out += self._annual(tenant_id, now)
        order = {"overdue": 0, "precautionary": 1, "running": 1}
        return sorted(out, key=lambda c: (order.get(c.status, 2 if c.legal_due_utc else 3),
                                          c.legal_due_utc or "", c.covers_year or 0, c.id))

    def pending(self, tenant_id: str) -> list[dict]:
        out = []
        for inc in incidents(self.store, tenant_id).values():
            ref = {"id": inc["id"], "number": inc["number"]}
            live = [c for c in inc["calculations"] if not (c["review"] and c["review"]["outcome"] == "returned")]
            if inc["event"] is None and inc["calculations"]:
                out.append({"what": "unclassified_event", "incident": ref, "calculation": None,
                            "says": "Nobody has classified this event yet."})
            for name, fact in inc["facts"].items():
                if not fact["confirmed"]:
                    out.append({"what": "unconfirmed_trigger", "incident": ref, "calculation": None,
                                "says": f"{ob.FACTS[name].capitalize()} has not been confirmed."})
            if live and live[-1]["review"] is None:
                out.append({"what": "unreviewed_calculation", "incident": ref, "calculation": live[-1]["number"],
                            "at": iso(live[-1]["at"]), "says": "The newest calculation has not been checked by counsel."})
        return out

    # -- reads --

    def _row(self, tenant_id: str, inc: dict, now: datetime) -> dict:
        clocks = self._incident_clocks(tenant_id, inc, now)
        running = sorted((c for c in clocks if c.status in OPEN), key=lambda c: c.legal_due_utc)
        events = ob.CATALOGUE[inc["pack"]]["events"] if inc["pack"] else {}
        live = [c for c in inc["calculations"] if not (c["review"] and c["review"]["outcome"] == "returned")]
        return {"id": inc["id"], "number": inc["number"], "title": inc["title"], "pack": inc["pack"],
                "event": inc["event"], "event_words": events.get(inc["event"]), "zone": inc["zone"],
                "opened_at": iso(inc["opened_at"]), "opened_by": inc["opened_by"], "open_clocks": len(running),
                "next_due_utc": running[0].legal_due_utc if running else None,
                "next_due_local": running[0].legal_due_local if running else None,
                "awaiting_review": bool(live and live[-1]["review"] is None), "clocks": clocks}

    def incidents_list(self, ctx: AuthContext) -> IncidentsPage:
        from . import entitlements
        self.inv.require(ctx, "incidents.read")
        view = self.inv.view(ctx)
        tenant_id = view.tenant.id
        rows = [self._row(tenant_id, inc, view.now) for inc in incidents(self.store, tenant_id).values()]
        included = entitlements.includes(view.tenant.edition, "compliance")
        packs = [{"id": pack_id, "title": ob.CATALOGUE[pack_id]["title"],
                  "events": [{"event": e, "words": w} for e, w in ob.CATALOGUE[pack_id]["events"].items()]}
                 for pack_id in ob.activations(self.store, tenant_id)]
        return IncidentsPage(
            workspace=self.ws._workspace(view),
            incidents=[IncidentRow(**{k: v for k, v in row.items() if k != "clocks"})
                       for row in sorted(rows, key=lambda r: r["number"], reverse=True)],
            packs=packs, zone=ob.profile(self.store, tenant_id)["zone"],
            can={"open": ctx.allows("incidents.manage") and included and not view.tenant.synthetic and bool(packs),
                 # A plain record of what happened needs no rule set and no plan: it has no clocks.
                 "report": ctx.allows("incidents.manage") and not view.tenant.synthetic},
            plan_note=None if included else entitlements.FEATURE_SAYS["compliance"],
            says="Events a person recorded, each with the facts that start its clocks. A title stays in "
                 "DeputyGuard: it is never put in a notice or given to an assistant.")

    def _incident(self, view, incident_id) -> dict:
        inc = incidents(self.store, view.tenant.id).get(incident_id) if valid_id(incident_id, "inc") else None
        if inc is None:
            raise NotFound()
        return inc

    def _view(self, ctx: AuthContext, view, inc: dict) -> IncidentView:
        tenant_id = view.tenant.id
        row = self._row(tenant_id, inc, view.now)
        live = [c for c in inc["calculations"] if not (c["review"] and c["review"]["outcome"] == "returned")]
        confirmed = [c["number"] for c in live if c["review"]]
        governing = {c.calculation for c in row["clocks"] if c.legal_due_utc}
        calcs, before = [], {}
        for calc in inc["calculations"]:
            now_facts = {name: fact["utc"] for name, fact in calc["facts"].items()}
            changed = sorted(name for name, stamp in now_facts.items() if before.get(name) != stamp)
            before = now_facts
            calcs.append(CalculationView(
                number=calc["number"], at=iso(calc["at"]), by=calc["by"], reason=calc["reason"],
                pack_version=calc["pack_version"], event=calc["event"], changed=changed, review=calc["review"],
                in_force=calc["number"] in governing,
                superseded=bool(confirmed and calc["number"] < confirmed[-1]), clocks=calc["clocks"]))
        people = inc["population"]
        own = not view.tenant.synthetic
        base = self.ws.ext("base")
        running = sorted((c for c in row["clocks"] if c.status in OPEN), key=lambda c: c.legal_due_utc)
        sender = inc["sender"]
        return IncidentView(
            **{k: v for k, v in row.items() if k != "clocks"}, workspace=self.ws._workspace(view),
            account=self._account(view, inc), origin=self._origin(inc),
            opened=base.recorded(tenant_id, inc["log"][0]).model_dump(),
            next=None if not running else {
                "due_utc": running[0].legal_due_utc, "due_local": running[0].legal_due_local, "zone": running[0].zone,
                "title": running[0].obligation["title"], "owner": running[0].owner.name,
                "sender": sender["name"] if sender else None, "overdue": running[0].status == "overdue"},
            chronology=self._chronology(view, inc, row["clocks"]),
            client_information=[{"key": k, "words": w} for k, w in CLIENT_INFORMATION.items()],
            rule_sets=[] if inc["pack"] else [{"id": pack_id, "title": ob.CATALOGUE[pack_id]["title"]}
                                              for pack_id in ob.activations(self.store, tenant_id)],
            no_rule_set=None if inc["pack"] else NO_RULE_SET,
            revision=inc["revision"], as_of=iso(view.now),
            events=[{"event": e, "words": w} for e, w in
                    (ob.CATALOGUE[inc["pack"]]["events"] if inc["pack"] else {}).items()],
            fact_names=[{"fact": name, "words": words.capitalize()} for name, words in ob.FACTS.items()],
            facts=sorted(inc["facts"].values(), key=lambda f: (f["utc"], f["fact"])),
            population=None if people is None else {
                **people, "not_attributed": None if people["attributable"] is None
                else people["potential"] - people["attributable"],
                "largest_state": people["by_state"][0] if people["by_state"] else None, "says": _people_says(people)},
            calculations=calcs, clocks=row["clocks"],
            can={"record": own and ctx.allows("incidents.manage") and bool(inc["pack"]),
                 "review": own and ctx.allows("clocks.review"),
                 "decide": own and ctx.allows("clocks.review"), "receipt": own and ctx.allows("incidents.manage"),
                 "account": own and ctx.allows("incidents.manage"), "plan": own and ctx.allows("incidents.manage")},
            says=SAYS, sender=sender)

    # -- the account of an incident, where it came from, and what happened in order --

    def _account(self, view, inc: dict) -> dict | None:
        kept = inc["account"]
        if kept is None:
            return None
        systems = []
        for asset_id in kept["asset_ids"]:
            agent = view.p.agents.get(asset_id)
            if agent is not None and view.agent_visible(agent):
                systems.append({"id": agent.id, "name": agent.display_name or agent.key})
        recorded = self.ws.ext("base").recorded(view.tenant.id, kept["event"]).model_dump()
        return {"what_happened": kept["what_happened"], "provider": kept["provider"],
                "provider_told_at": kept["provider_told_at"], "systems": systems,
                "systems_outside_view": len(kept["asset_ids"]) - len(systems),
                "client_information": kept["client_information"],
                "client_information_words": CLIENT_INFORMATION[kept["client_information"]],
                "sender": inc["sender"], "recorded": recorded,
                "says": f"Entered by {recorded['by_says']}, not verified. It is that person's account and no "
                        "finding of fact."}

    @staticmethod
    def _origin(inc: dict) -> dict | None:
        origin = inc["origin"]
        if not origin:
            return None
        _, words, path = ORIGINS[origin["kind"]]
        return {"kind": origin["kind"], "words": words, "case_id": origin["case_id"], "href": path + origin["case_id"],
                "asset_id": origin.get("asset_id")}

    def _chronology(self, view, inc: dict, clocks: list[ClockView]) -> list[dict]:
        """What happened on an incident, in order: facts at the time they happened, records at the time they were
        made, and what is still due. Every row says who recorded it and when this computer stored it."""
        base, tenant_id = self.ws.ext("base"), view.tenant.id
        titles = {c.id: c.obligation["title"] for c in clocks}
        rows, placed = [], set()
        for event in inc["log"]:
            p = event.payload
            recorded = base.recorded(tenant_id, event).model_dump()
            row = {"at": recorded["at"], "who": recorded["by_says"], "recorded_at": recorded["recorded_at"],
                   "source": None, "href": None}
            if event.kind == "incident_opened":
                origin = self._origin(inc)
                rows.append({**row, "kind": "decision", "href": origin["href"] if origin else None,
                             "text": f"Incident {inc['number']} opened" +
                                     (f" from {origin['words']}." if origin else ".")})
            elif event.kind == "incident_account":
                account = p["account"]
                rows.append({**row, "kind": "fact", "source": "a person's account",
                             "text": "An account of what happened was recorded. Entered by a person, not verified."})
                if account["provider_told_at"] and ("told", account["provider_told_at"]) not in placed:
                    placed.add(("told", account["provider_told_at"]))
                    rows.append({**row, "at": account["provider_told_at"], "kind": "fact",
                                 "source": account["provider"] or "the provider",
                                 "text": f"{account['provider'] or 'The provider'} told this organisation of its "
                                         "incident, as a person recorded it."})
                if p.get("pack"):
                    rows.append({**row, "kind": "decision",
                                 "text": f"Put under the rule set {ob.CATALOGUE[p['pack']]['title']}."})
            elif event.kind == "incident_notice_plan":
                if p["sender"]:
                    rows.append({**row, "kind": "decision",
                                 "text": f"{p['sender']['name']} is named to give the notice. DeputyGuard sends nothing."})
                for target in p["targets"]:
                    rows.append({**row, "kind": "decision",
                                 "text": f"Internal target set to {target['at_words']}: "
                                         f"{titles.get(target['clock_id'], 'a requirement')}. Not a legal date."})
            elif event.kind == "incident_recorded":
                number = sum(1 for e in inc["log"] if e.kind == "incident_recorded" and e.seq <= event.seq)
                for name, fact in p["facts"].items():
                    if (name, fact["utc"]) in placed:
                        continue
                    placed.add((name, fact["utc"]))
                    rows.append({**row, "at": fact["utc"], "kind": "fact", "source": fact["source"],
                                 "text": f"{ob.FACTS[name].capitalize()}"
                                         f"{'' if fact['confirmed'] else ' (not confirmed)'}"
                                         f"{' (a date, with no time of day)' if fact['precision'] == 'date' else ''}."})
                rows.append({**row, "kind": "evidence", "source": f"calculation {number}",
                             "text": f"Due times worked out (calculation {number}). Reason given: {p['reason']}"})
            elif event.kind == "calculation_reviewed":
                rows.append({**row, "kind": "decision",
                             "text": f"Calculation {p['calculation']} {'confirmed' if p['outcome'] == 'confirmed' else 'returned'} "
                                     "when it was checked."})
            elif event.kind == "clock_decided":
                title = titles.get(event.subject, "a requirement")
                rows.append({**row, "kind": "decision",
                             "text": (f"Decided that a notice is to be given: {title}." if p["decision"] == "notice"
                                      else f"Decided that no notice is required: {title}.")})
            elif event.kind == "clock_receipt":
                receipt = p["receipt"]
                rows.append({**row, "at": receipt["done_at_utc"], "kind": "evidence", "source": "a person's record",
                             "text": f"Recorded as done{' late' if receipt['late'] else ''}: "
                                     f"{titles.get(event.subject, 'a requirement')}. DeputyGuard submitted nothing."})
        for clock in clocks:
            if clock.status not in OPEN:
                continue
            if clock.internal_target_utc:
                rows.append({"at": clock.internal_target_utc, "kind": "due", "who": None, "recorded_at": None,
                             "source": "this workspace's own target", "href": None,
                             "text": f"Internal target: {clock.obligation['title']}. Not a legal date."})
            rows.append({"at": clock.legal_due_utc, "kind": "due", "who": None, "recorded_at": None,
                         "source": f"calculation {clock.calculation}", "href": None,
                         "text": f"Legal due: {clock.obligation['title']}"
                                 f"{' (not confirmed by counsel)' if clock.review != 'confirmed' else ''}."})
        rows.sort(key=lambda r: _moment(r["at"]))
        return rows

    def legal_date_next(self, ctx: AuthContext) -> NextLegalDate:
        """That a legal date is running, and when. For every member, whatever their role: no incident, no title,
        no requirement and no count of people is in the answer."""
        view = self.inv.view(ctx)
        tenant = view.tenant
        running = sorted((c for c in self.rows(tenant.id, view.now) if c.status in OPEN and c.legal_due_utc),
                         key=lambda c: c.legal_due_utc)
        first = running[0] if running else None
        owner = first.owner.name if first else None
        if first is None:
            says = ("No legal date is running in this workspace's records. That is what the records hold, not a "
                    "statement that nothing is due.")
        else:
            says = (("A legal date has passed with nothing recorded as done. " if first.status == "overdue" else
                     "A legal date is running in this workspace. ") +
                    f"{'Owner: ' + owner if owner else 'Nobody is named as its owner'}. This line says that a date "
                    "exists and when, and nothing about what it concerns. If you are asked for something for it, "
                    "it comes first.")
        return NextLegalDate(
            workspace={"id": tenant.id, "label": tenant.label, "synthetic": tenant.synthetic}, as_of=iso(view.now),
            exists=first is not None, due_utc=first.legal_due_utc if first else None,
            due_local=first.legal_due_local if first else None, zone=first.zone if first else None,
            overdue=bool(first and first.status == "overdue"), owner=owner, running=len(running), says=says)

    def incident_get(self, ctx: AuthContext, incident_id: str) -> IncidentView:
        self.inv.require(ctx, "incidents.read")
        view = self.inv.view(ctx)
        return self._view(ctx, view, self._incident(view, incident_id))

    def deadlines_list(self, ctx: AuthContext, before: str | None = None) -> DeadlinesView:
        self.inv.require(ctx, "incidents.read")
        view = self.inv.view(ctx)
        rows = self.rows(view.tenant.id, view.now)
        if before is not None:
            try:
                day = date.fromisoformat(before) if len(before) == 10 else None
            except ValueError:
                day = None
            if day is None:
                raise InvalidRequest("before must be a date (YYYY-MM-DD).")
            rows = [c for c in rows if c.status in OPEN
                    and _moment(c.legal_due_utc) < datetime.combine(day, time(0, 0), tzinfo=ZoneInfo(c.zone))]
        own = not view.tenant.synthetic
        return DeadlinesView(workspace=self.ws._workspace(view), as_of=iso(view.now), before=before, clocks=rows,
                             pending=self.pending(view.tenant.id),
                             can={"decide": own and ctx.allows("clocks.review"),
                                  "receipt": own and ctx.allows("incidents.manage")}, says=SAYS)

    # -- writes --

    def incident_open(self, ctx: AuthContext, pack: str, title: str, event: str | None = None,
                      zone: str | None = None) -> IncidentView:
        self.inv.require(ctx, "incidents.manage")
        view = self.inv.view(ctx)
        tenant_id = view.tenant.id
        if pack not in ob.CATALOGUE:
            raise NotFound()
        if ob.active(self.store, tenant_id, pack) is None:
            raise CaseRefused("pack_not_active", "That rule set has not been switched on in this workspace. A clock exists "
                                                 "only under requirements a named approver switched on.")
        if event is not None and event not in ob.CATALOGUE[pack]["events"]:
            raise InvalidRequest(f"event must be one of: {', '.join(ob.CATALOGUE[pack]['events'])}, or left out "
                                 "while nobody has classified it.")
        where = ob.zone_name(zone if zone is not None else ob.profile(self.store, tenant_id)["zone"])
        number = f"INC-{len(incidents(self.store, tenant_id)) + 1:04d}"
        incident_id = make_id("inc", tenant_id, number)
        self.store.append_event(tenant_id, "incident_opened", subject=incident_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "number": number, "title": self.ws.typed_text(title, "title", 160), "pack": pack,
                                    "event": event, "zone": where})
        return self.incident_get(ctx, incident_id)

    def _account_body(self, view, an, what_happened, provider, provider_told_at, asset_ids, client_information,
                      sender_id, before: dict | None, named: dict | None = None) -> dict:
        """Check an account. What is left out keeps what was recorded before."""
        before = before or {"what_happened": None, "provider": None, "provider_told_at": None, "asset_ids": [],
                            "client_information": "not_known", "sender": None}
        said = self.ws.typed_text(what_happened, "what_happened", 600, required=False) or before["what_happened"]
        if not said:
            raise InvalidRequest('Fill in "what happened", in a sentence or two.')
        told = before["provider_told_at"]
        if provider_told_at not in (None, ""):
            try:
                moment = datetime.fromisoformat(provider_told_at.replace("Z", "+00:00"))
                assert moment.tzinfo is not None
            except (ValueError, AttributeError, AssertionError):
                raise InvalidRequest("provider_told_at must be an ISO 8601 timestamp with a timezone.") from None
            if moment > view.now:
                raise InvalidRequest("provider_told_at is after now.")
            told = iso(moment)
        systems = before["asset_ids"]
        if asset_ids is not None:
            if not isinstance(asset_ids, list) or len(asset_ids) > 12:
                raise InvalidRequest("asset_ids must be a list of at most twelve systems.")
            systems = list(dict.fromkeys(self.ws._agent(view, asset_id).id for asset_id in asset_ids))
        involved = client_information if client_information is not None else before["client_information"]
        if involved not in CLIENT_INFORMATION:
            raise InvalidRequest("client_information must be yes, no or not_known.")
        sender = named or before["sender"]
        if sender_id not in (None, ""):
            person = self.ws.person_on_roster(view, an, sender_id)
            sender = {"id": person.id, "name": person.display_name}
        return {"what_happened": said,
                "provider": self.ws.typed_text(provider, "provider", 120, required=False) or before["provider"],
                "provider_told_at": told, "asset_ids": systems, "client_information": involved, "sender": sender}

    def incident_report(self, ctx: AuthContext, title: str, what_happened: str, pack: str | None = None,
                        event: str | None = None, zone: str | None = None, provider: str | None = None,
                        provider_told_at: str | None = None, asset_ids: list | None = None,
                        client_information: str | None = None, sender_id: str | None = None,
                        from_kind: str | None = None, from_case_id: str | None = None) -> IncidentView:
        """Open an incident with an account of what happened. With no rule set it is a plain record and has no
        clocks; with an active one it is the incident the clocks hang from. Nobody is notified by this."""
        self.inv.require(ctx, "incidents.manage")
        view, an = self.ws._open(ctx)
        tenant_id = view.tenant.id
        if pack is not None:
            if pack not in ob.CATALOGUE:
                raise NotFound()
            from . import entitlements
            if not entitlements.includes(view.tenant.edition, "compliance") or ob.active(self.store, tenant_id, pack) is None:
                raise CaseRefused("pack_not_active", "That rule set is not active in this workspace. A clock exists "
                                                     "only under requirements a named approver switched on. Leave "
                                                     "it out to record the incident without one.")
            if event is not None and event not in ob.CATALOGUE[pack]["events"]:
                raise InvalidRequest(f"event must be one of: {', '.join(ob.CATALOGUE[pack]['events'])}.")
        elif event is not None:
            raise InvalidRequest("An event is classified under a rule set. Name one, or leave the event out.")
        origin = None
        if from_kind is not None or from_case_id is not None:
            if from_kind not in ORIGINS or not valid_id(from_case_id, ORIGINS[from_kind][0]) \
                    or not any(e.subject == from_case_id for e in self.store.events(tenant_id)):
                raise NotFound()                      # no such case here: missing and foreign look the same
            origin = {"kind": from_kind, "case_id": from_case_id}
        account = self._account_body(view, an, what_happened, provider, provider_told_at, asset_ids,
                                     client_information, sender_id, None)
        where = ob.zone_name(zone if zone is not None else (ob.profile(self.store, tenant_id)["zone"] or "UTC"))
        number = f"INC-{len(incidents(self.store, tenant_id)) + 1:04d}"
        incident_id = make_id("inc", tenant_id, number)
        now = self.inv.clock()
        self.store.append_event(tenant_id, "incident_opened", subject=incident_id, actor=ctx.principal, at=now,
                                payload={"number": number, "title": self.ws.typed_text(title, "title", 160),
                                         "pack": pack, "event": event, "zone": where, "origin": origin})
        self.store.append_event(tenant_id, "incident_account", subject=incident_id, actor=ctx.principal, at=now,
                                payload={"account": account})
        return self.incident_get(ctx, incident_id)

    def incident_account(self, ctx: AuthContext, incident_id: str, what_happened: str | None = None,
                         provider: str | None = None, provider_told_at: str | None = None,
                         asset_ids: list | None = None, client_information: str | None = None,
                         sender_id: str | None = None, pack: str | None = None) -> IncidentView:
        """Record or correct the account of an incident: what happened, the provider, the systems, whether client
        information was involved, who will send any notice. The earlier account stays in the chronology. An
        incident with no rule set can be put under an active one here; one that has a rule set keeps it."""
        self.inv.require(ctx, "incidents.manage")
        view, an = self.ws._open(ctx)
        inc = self._incident(view, incident_id)
        before = inc["account"]
        account = self._account_body(view, an, what_happened, provider, provider_told_at, asset_ids,
                                     client_information, sender_id, before, inc["sender"])
        chosen = None
        if pack is not None:
            from . import entitlements
            if inc["pack"]:
                raise CaseRefused("has_rule_set", "This incident is already under a rule set. Its calculations "
                                                  "were worked out under that one.")
            if pack not in ob.CATALOGUE:
                raise NotFound()
            if not entitlements.includes(view.tenant.edition, "compliance") \
                    or ob.active(self.store, view.tenant.id, pack) is None:
                raise CaseRefused("pack_not_active", "That rule set is not active in this workspace.")
            chosen = pack
        self.store.append_event(view.tenant.id, "incident_account", subject=incident_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={"account": account, "pack": chosen})
        return self.incident_get(ctx, incident_id)

    def incident_notice_plan(self, ctx: AuthContext, incident_id: str, sender_id: str | None = None,
                             targets: list | None = None) -> IncidentView:
        """Name who gives the notice, and this workspace's own earlier date for each clock. The legal date stays as
        it was calculated, and nobody is notified."""
        self.inv.require(ctx, "incidents.manage")
        view, an = self.ws._open(ctx)
        inc = self._incident(view, incident_id)
        sender = None
        if sender_id not in (None, ""):
            person = self.ws.person_on_roster(view, an, sender_id)
            sender = {"id": person.id, "name": person.display_name}
        rows = {c.id: c for c in self._incident_clocks(view.tenant.id, inc, view.now)}
        chosen = []
        for target in targets or []:
            if not isinstance(target, dict) or set(target) != {"clock_id", "at"}:
                raise InvalidRequest("Each target is {clock_id, at}.")
            clock = rows.get(target["clock_id"]) if isinstance(target["clock_id"], str) else None
            if clock is None:
                raise NotFound()
            if clock.status not in OPEN:
                raise CaseRefused("not_running", "That clock is not running, so it has no target to set.")
            moment = instant(target["at"], clock.zone, name="The internal target")
            if moment > _moment(clock.legal_due_utc):
                raise InvalidRequest("The internal target is after the legal date. It is a date of your own, before it.")
            chosen.append({"clock_id": clock.id, "at_utc": iso(moment),
                           "at_words": f"{moment.astimezone(ZoneInfo(clock.zone)):%-d %b %Y, %H:%M}, {clock.zone.replace('_', ' ')} time"})
        if sender is None and not chosen:
            raise InvalidRequest("Name who gives the notice, or set an internal target.")
        self.store.append_event(view.tenant.id, "incident_notice_plan", subject=incident_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={"sender": sender, "targets": chosen})
        return self.incident_get(ctx, incident_id)

    def notices_to_give(self, view, person) -> list[ClockView]:
        """The open clocks this person is named to give the notice for, soonest first."""
        found = [c for inc in incidents(self.store, view.tenant.id).values()
                 if person is not None and inc["sender"] and inc["sender"]["id"] == person.id
                 for c in self._incident_clocks(view.tenant.id, inc, view.now) if c.status in OPEN]
        return sorted(found, key=lambda c: c.legal_due_utc)

    def _fact(self, row, inc: dict, now: datetime) -> dict:
        allowed = {"fact", "at", "zone", "precision", "confirmed", "source"}
        if not isinstance(row, dict) or not set(row) <= allowed or row.get("fact") not in ob.FACTS:
            raise InvalidRequest(f"Each fact is {{fact, at}} with a fact among: {', '.join(ob.FACTS)}. It may add "
                                 "zone, precision (minute or date), confirmed and source.")
        precision = row.get("precision", "minute")
        confirmed = row.get("confirmed", True)
        if precision not in ("minute", "date") or not isinstance(confirmed, bool):
            raise InvalidRequest("precision is minute or date, and confirmed is true or false.")
        zone = ob.zone_name(row["zone"]) if "zone" in row else inc["zone"]
        moment = instant(row.get("at"), zone, precision)
        if moment > now:
            raise InvalidRequest(f"{ob.FACTS[row['fact']].capitalize()} is dated after now. A fact is recorded "
                                 "once it has happened.")
        return {"fact": row["fact"], "at": row["at"], "zone": zone, "utc": iso(moment), "local": local(moment, zone),
                "precision": precision, "confirmed": confirmed,
                "source": self.ws.typed_text(row.get("source"), "source", 120, required=False)}

    def incident_record(self, ctx: AuthContext, incident_id: str, expected_revision: int, reason: str,
                        facts: list | None = None, event: str | None = None, in_scope: int | None = None,
                        exclusions: list | None = None, attributable: int | None = None,
                        unlogged: int | None = None, by_state: list | None = None) -> IncidentView:
        self.inv.require(ctx, "incidents.manage")
        view = self.inv.view(ctx)
        tenant_id = view.tenant.id
        inc = self._incident(view, incident_id)
        if expected_revision != inc["revision"]:
            raise StaleRevision()
        if not inc["pack"]:
            raise CaseRefused("no_rule_set", NO_RULE_SET + " Put it under an active rule set first.")
        live = ob.active(self.store, tenant_id, inc["pack"])
        events = ob.CATALOGUE[inc["pack"]]["events"]
        if event is not None and event not in events:
            raise InvalidRequest(f"event must be one of: {', '.join(events)}.")
        now = self.inv.clock()
        known = dict(inc["facts"])
        for row in facts or []:
            fact = self._fact(row, inc, now)
            known[fact["fact"]] = {**fact, "recorded_by": ctx.principal, "calculation": len(inc["calculations"]) + 1}
        people = inc["population"]
        if in_scope is not None:
            people = population(in_scope, exclusions, attributable, unlogged, by_state)
        elif any(part is not None for part in (exclusions, attributable, unlogged, by_state)):
            raise InvalidRequest("Counts are recorded together, starting from in_scope: of how many people?")
        kind = event if event is not None else inc["event"]
        why = self.ws.typed_text(reason, "reason", 300)
        if not facts and in_scope is None and event is None:
            raise InvalidRequest("Nothing to record: give a fact, the counts or the classification.")
        self.store.append_event(tenant_id, "incident_recorded", subject=incident_id, actor=ctx.principal, at=now,
                                payload={
                                    "reason": why, "facts": known, "event": kind, "population": people,
                                    "pack_version": live["version"],
                                    "clocks": calculate(live, events, kind, known, people, inc["zone"])})
        self.ws.notify.dispatch(tenant_id)
        return self.incident_get(ctx, incident_id)

    def calculation_review(self, ctx: AuthContext, incident_id: str, calculation: int, outcome: str,
                           note: str | None = None) -> IncidentView:
        self.inv.require(ctx, "clocks.review")
        view = self.inv.view(ctx)
        inc = self._incident(view, incident_id)
        calc = next((c for c in inc["calculations"] if c["number"] == calculation), None)
        if calc is None:
            raise NotFound()
        if outcome not in ("confirmed", "returned"):
            raise InvalidRequest("outcome must be confirmed or returned.")
        if calc["review"] is not None:
            raise CaseRefused("already_reviewed", "That calculation has been checked. A change is a new calculation.")
        if calc["by"] == ctx.principal:
            raise CaseRefused("own_calculation", "A second check is somebody else's. You recorded this calculation.")
        if calc["number"] != inc["calculations"][-1]["number"]:
            raise CaseRefused("not_newest", "Only the newest calculation is checked. The earlier ones are kept as "
                                            "they were.")
        self.store.append_event(view.tenant.id, "calculation_reviewed", subject=incident_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "calculation": calculation, "outcome": outcome,
                                    "note": self.ws.typed_text(note, "note", 300, required=False)})
        self.ws.notify.dispatch(view.tenant.id)
        return self.incident_get(ctx, incident_id)

    def _find(self, view, clock_id) -> tuple[ClockView, dict | None]:
        if valid_id(clock_id, "clk"):
            for inc in incidents(self.store, view.tenant.id).values():
                for row in self._incident_clocks(view.tenant.id, inc, view.now):
                    if row.id == clock_id:
                        return row, inc
            for row in self._annual(view.tenant.id, view.now):
                if row.id == clock_id:
                    return row, None
        raise NotFound()

    def _after(self, ctx: AuthContext, inc: dict | None):
        self.ws.notify.dispatch(ctx.tenant_id)
        return self.incident_get(ctx, inc["id"]) if inc else self.deadlines_list(ctx)

    def notice_decision(self, ctx: AuthContext, clock_id: str, decision: str, reason_ref: str | None = None):
        self.inv.require(ctx, "clocks.review")
        view = self.inv.view(ctx)
        row, inc = self._find(view, clock_id)
        if decision not in ("notice", "no_notice"):
            raise InvalidRequest("decision must be notice or no_notice.")
        if row.legal_due_utc is None:
            raise CaseRefused("not_running", "This clock has not started, so there is nothing to decide yet.")
        if row.receipt is not None:
            raise CaseRefused("already_recorded", "A receipt is already recorded for this clock.")
        self.store.append_event(view.tenant.id, "clock_decided", subject=clock_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "incident": inc["id"] if inc else None, "decision": decision,
                                    "reason_ref": self.ws.typed_text(reason_ref, "reason_ref", 200)})
        return self._after(ctx, inc)

    def clock_receipt(self, ctx: AuthContext, clock_id: str, done_at: str, reference: str | None = None,
                      covers_year: int | None = None):
        """Record that a notice was given. Whoever manages incidents does it, or the person named to give this one,
        whatever their role: that person reads the notice they give and nothing else of the incident."""
        view, an = self.ws._open(ctx)
        sender = None
        if not ctx.allows("incidents.manage"):
            sender = self.ws.ext("record").linked_person(view, an, ctx.principal)
            if clock_id not in {c.id for c in self.notices_to_give(view, sender)}:
                raise Forbidden()
        row, inc = self._find(view, clock_id)
        kept = self.ws.typed_text(reference, "reference", 200)
        moment = instant(done_at, row.zone, name="done_at")
        now = self.inv.clock()
        if moment > now:
            raise InvalidRequest("done_at is after now. A receipt is recorded once the thing is done.")
        if row.covers_year is not None:
            if covers_year is None:
                raise InvalidRequest("covers_year is required: say which calendar year this filing covers.")
            if covers_year != row.covers_year:
                raise CaseRefused("wrong_year", f"This clock is for the filing that covers {row.covers_year}. A "
                                                f"receipt for {covers_year} does not close it.")
            if moment.astimezone(ZoneInfo(row.zone)).year <= covers_year:
                raise InvalidRequest(f"A filing that covers {covers_year} cannot have been made before that year "
                                     "ended.")
        elif covers_year is not None:
            raise InvalidRequest("covers_year belongs to a yearly filing.")
        if row.legal_due_utc is None:
            raise CaseRefused("not_running", "This clock has not started, so there is nothing to record against it.")
        if row.receipt is not None:
            raise CaseRefused("already_recorded", "A receipt is already recorded for this clock.")
        if row.status == "no_notice":
            raise CaseRefused("no_notice", "Counsel recorded that no notice is required here.")
        receipt = {"done_at_utc": iso(moment), "done_at_local": local(moment, row.zone), "reference": kept,
                   "late": moment > _moment(row.legal_due_utc), "due_then_utc": row.legal_due_utc,
                   "calculation": row.calculation, "recorded_by": ctx.principal, "submitted_by_deputyguard": False}
        self.store.append_event(view.tenant.id, "clock_receipt", subject=clock_id, actor=ctx.principal, at=now,
                                payload={"incident": inc["id"] if inc else None, "receipt": receipt})
        if sender is not None and not ctx.allows("incidents.read"):
            self.ws.notify.dispatch(ctx.tenant_id)
            return self.ws.ext("casework").me_asked(ctx)
        return self._after(ctx, inc)
