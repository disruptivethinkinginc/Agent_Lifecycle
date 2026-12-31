"""Obligations: which approved requirements a workspace has taken on, and which of its systems they reach.

Three records, each written by a named person and replayed from the workspace's own log.

* A **profile** says what kind of entity the workspace is, where, in which time zone, and who its responsible
  official is. It activates nothing.
* A **pack** is a versioned list of requirements. The four packs here are *synthetic examples written for this
  demonstration*. They are not legal advice and not a statement of what applies to any company. A version is
  active in a workspace only after counsel activates it, naming a legal approver and an owner, and only for the
  kind of entity it was written for. Nothing can edit a requirement: there is no operation that takes the
  content of a rule. A newer version is activated the same way and the earlier one is kept, retired, as it was.
* An **applicability decision** brings one system under a pack, or records that it is outside it, for a business
  activity and on a stated basis. Nothing is inferred from where the company is, what it is or what a system is
  called. Not knowing goes to counsel. A decision somebody else disputes goes to the responsible official, and
  neither party to the dispute settles it.

A requirement says what kind of thing it is: a rule, a rule that applies on a condition, guidance, or internal
policy. Guidance and policy are never a filing requirement and never carry a legal due time. Nothing here is a
legal conclusion.
"""
from __future__ import annotations

import re
from zoneinfo import available_timezones

from pydantic import BaseModel

from . import entitlements
from .authz import AuthContext
from .domain import iso, make_id
from .errors import CaseRefused, InvalidRequest, NotFound, StaleRevision
from .service import View, valid_id
from .workspace import WorkspaceRef

ENTITIES = {"insurer": "Insurer", "adviser": "Investment adviser", "provider": "Healthcare provider",
            "utility": "Electric utility", "other": "Something else"}
ACTIVITIES = {
    "underwriting_pricing": "Underwriting and pricing", "client_records": "Client records and advice",
    "patient_information": "Patient information", "bes_operations": "Systems in the approved operational scope",
    "protected_information": "Protected system information", "operations_support": "Operations support",
    "finance": "Finance and accounting", "general_office": "General office work", "other": "Something else",
}
AUTHORITY = {"rule": "Rule", "conditional_rule": "Rule that applies on a condition", "guidance": "Guidance",
             "policy": "Internal policy"}
OUTPUT = {"formal_submission": "A submission to an authority", "notice": "A notice to people or to a counterparty",
          "internal_report": "An internal report", "produced_material": "Records to keep ready"}
# The facts a clock can start from. Each is recorded separately, with the zone it was recorded in.
FACTS = {
    "occurred": "the occurrence", "detected": "the detection", "discovered": "the discovery",
    "provider_aware": "the provider's awareness", "institution_aware": "the firm's own awareness",
    "determined": "the determination", "payment": "the payment", "filed": "the filing",
    "acknowledged": "the acknowledgement", "attributes_determined": "the determination of new or changed details",
}
PACK_SAYS = ("A synthetic example rule set written for this demonstration. It is not legal advice and not a statement "
             "of what applies to any company. Check each version against the current rule before a named legal "
             "approver switches it on.")
SOFT_SAYS = {"guidance": "Guidance. It is not a filing requirement and carries no legal due time: it describes "
                         "records to keep ready.",
             "policy": "Internal policy. It is not a filing requirement and carries no legal due time."}
STATE_SAYS = {
    "not_assessed": "Not assessed. Nothing is inferred from where the company is, what it is or what a system is "
                    "called: a named person decides whether a rule set reaches this system.",
    "decided": "Decided by a named person on the basis shown. Nobody has made the second check yet.",
    "reviewed": "Decided by a named person, and a second person agreed.",
    "with_counsel": "Whether the rule set reaches this system is not known. The question is with counsel, and nobody "
                    "else settles it meanwhile.",
    "disputed": "The classification is disputed and not settled. It is with the responsible official, and neither "
                "party to the dispute settles it.",
}
JURISDICTION = re.compile(r"[A-Z]{2}(-[A-Z0-9]{1,3})?")
_ZONES: frozenset[str] | None = None


def zone_name(value, name: str = "zone") -> str:
    """An IANA zone the standard library knows. Checked against the list, never used to build a path."""
    global _ZONES
    if _ZONES is None:
        _ZONES = frozenset(available_timezones())
    if not isinstance(value, str) or value not in _ZONES:
        raise InvalidRequest(f"{name} must be a time zone name such as America/New_York.")
    return value


def _ob(key: str, title: str, authority: str, output: str, citation: str, recipient: str | None = None, *,
        url: str | None = None, trigger: str | None = None, method: dict | None = None, lead: dict | None = None,
        condition: dict | None = None, events: tuple[str, ...] | None = None, note: str | None = None) -> dict:
    return {"key": key, "title": title, "authority": authority, "output": output, "citation": citation,
            "recipient": recipient, "source_url": url, "trigger": trigger, "method": method, "lead": lead,
            "condition": condition, "events": events, "note": note}


def _hours(n: int) -> dict:
    return {"kind": "elapsed_hours", "hours": n}


def _days(n: int) -> dict:
    return {"kind": "calendar_days", "days": n}


_DFS = "https://www.dfs.ny.gov/industry_guidance/cybersecurity"
_ECFR = "https://www.ecfr.gov/current/"
_NERC = "https://www.nerc.com/standards/reliability-standards/cip"
_REGULATOR = "State financial services regulator"


def _insurer(lead_hours: int) -> list[dict]:
    return [
        _ob("incident-notice", "Notice of a cybersecurity incident", "conditional_rule", "formal_submission",
            "23 NYCRR 500.17(a) (example interpretation)", _REGULATOR, url=_DFS, trigger="determined", method=_hours(72),
            lead={"hours": lead_hours}),
        _ob("extortion-payment-notice", "Notice of an extortion payment", "conditional_rule", "formal_submission",
            "23 NYCRR 500.17(c) (example interpretation)", _REGULATOR, url=_DFS, trigger="payment", method=_hours(24),
            lead={"hours": 6}),
        _ob("extortion-payment-explanation", "Written explanation of an extortion payment", "conditional_rule",
            "formal_submission", "23 NYCRR 500.17(c) (example interpretation)", _REGULATOR, url=_DFS, trigger="payment",
            method=_days(30), lead={"days": 10}),
        _ob("annual-certification", "Annual certification or acknowledgment for the year before", "conditional_rule",
            "formal_submission", "23 NYCRR 500.17(b) (example interpretation)", _REGULATOR, url=_DFS,
            method={"kind": "annual_fixed_date", "month": 4, "day": 15}, lead={"days": 30},
            note="An agent report is one contribution to this filing. DeputyGuard never certifies and never files."),
        _ob("ai-governance-documentation", "Documentation of AI systems used in underwriting and pricing", "guidance",
            "produced_material", "Insurance regulator's circular letter on AI in underwriting and pricing (example "
            "reading)", url="https://www.dfs.ny.gov/industry_guidance/circular_letters"),
        _ob("regulatory-signals", "Regulators' pilots and requests for input: signals to watch", "guidance",
            "internal_report", "Published pilots and requests for information (signals, not requirements)"),
        _ob("quarterly-assurance-brief", "Quarterly AI assurance brief to management", "policy", "internal_report",
            "Internal policy (example)"),
    ]


CATALOGUE: dict[str, dict] = {
    "insurer-example": {
        "title": "Example rule set: insurer, underwriting and pricing", "entity": "insurer", "places": ("US-NY",),
        "covers": ("underwriting_pricing",),
        "events": {"cyber_incident": "Cybersecurity incident", "extortion_payment": "Extortion payment"},
        "versions": {
            "2026.1": {"effective_from": "2026-01-01", "review_by": "2027-06-30", "note": None,
                       "obligations": _insurer(24)},
            "2026.2": {"effective_from": "2026-12-01", "review_by": "2027-12-31",
                       "note": "A synthetic revision for showing change control. Only one internal target differs.",
                       "obligations": _insurer(36)},
        },
    },
    "adviser-example": {
        "title": "Example rule set: investment adviser, client information", "entity": "adviser", "places": ("US",),
        "covers": ("client_records",),
        "events": {"unauthorized_access": "Unauthorized access to client information"},
        "versions": {"2026.1": {"effective_from": "2026-01-01", "review_by": "2027-06-30", "note": None, "obligations": [
            _ob("provider-notice", "Service provider's notice to the adviser", "rule", "notice",
                "17 CFR 248.30(a)(5) (example interpretation)", "The adviser, from its service provider",
                url=_ECFR + "title-17/section-248.30", trigger="provider_aware", method=_hours(72), lead={"hours": 24}),
            _ob("individual-notice", "Notice to affected individuals", "rule", "notice",
                "17 CFR 248.30(a)(4) (example interpretation)", "Affected individuals",
                url=_ECFR + "title-17/section-248.30", trigger="institution_aware", method=_days(30), lead={"days": 10}),
            _ob("annual-review", "Annual review of the compliance policies and procedures", "rule", "internal_report",
                "17 CFR 275.206(4)-7 (example interpretation)", url=_ECFR + "title-17/section-275.206(4)-7",
                note="An internal review, at least once a year. It is not a filing."),
            _ob("incident-records", "Written records of incidents and notifications", "rule", "produced_material",
                "17 CFR 275.204-2 (example interpretation)", url=_ECFR + "title-17/section-275.204-2"),
        ]}},
    },
    "clinic-example": {
        "title": "Example rule set: healthcare provider, patient information", "entity": "provider", "places": ("US",),
        "covers": ("patient_information",),
        "events": {"breach": "Breach of unsecured patient information"},
        "versions": {"2026.1": {"effective_from": "2026-01-01", "review_by": "2027-06-30", "note": None, "obligations": [
            _ob("individual-notice", "Notice to affected individuals", "conditional_rule", "notice",
                "45 CFR 164.404 (example interpretation)", "Affected individuals", url=_ECFR + "title-45/section-164.404",
                trigger="discovered", method=_days(60), lead={"days": 15}),
            _ob("secretary-notice-large", "Notice to the federal health department: 500 or more people",
                "conditional_rule", "formal_submission", "45 CFR 164.408 (example interpretation)",
                "Federal health department", url=_ECFR + "title-45/section-164.408", trigger="discovered",
                method=_days(60), lead={"days": 15}, condition={"measure": "people_total", "op": ">=", "value": 500}),
            _ob("secretary-notice-annual", "Notice to the federal health department: fewer than 500 people",
                "conditional_rule", "formal_submission", "45 CFR 164.408 (example interpretation)",
                "Federal health department", url=_ECFR + "title-45/section-164.408", trigger="discovered",
                method={"kind": "days_after_year_end", "days": 60}, lead={"days": 15},
                condition={"measure": "people_total", "op": "<", "value": 500}),
            _ob("media-notice", "Notice to prominent media: more than 500 residents of one state", "conditional_rule",
                "notice", "45 CFR 164.406 (example interpretation)", "Prominent media outlets serving that state",
                url=_ECFR + "title-45/section-164.406", trigger="discovered", method=_days(60), lead={"days": 15},
                condition={"measure": "people_max_state", "op": ">", "value": 500}),
            _ob("associate-notice", "Business associate's notice to the clinic", "conditional_rule", "notice",
                "45 CFR 164.410 (example interpretation)", "The clinic, from its business associate",
                url=_ECFR + "title-45/section-164.410", trigger="provider_aware", method=_days(60), lead={"days": 15}),
        ]}},
    },
    "utility-example": {
        "title": "Example rule set: electric utility, approved operational scope", "entity": "utility", "places": ("US",),
        "covers": ("bes_operations", "protected_information"),
        "events": {"reportable_incident": "Reportable cyber security incident", "attempt": "Attempt to compromise"},
        "versions": {"2026.1": {"effective_from": "2026-01-01", "review_by": "2027-06-30", "note": None, "obligations": [
            _ob("reportable-incident", "Report of a reportable cyber security incident", "conditional_rule",
                "formal_submission", "NERC CIP-008-6 R4 (example interpretation)",
                "The sector's information sharing centre and the national cyber centre", url=_NERC,
                trigger="determined", method=_hours(1), lead={"minutes": 30}, events=("reportable_incident",)),
            _ob("attempted-compromise", "Report of an attempt to compromise", "conditional_rule", "formal_submission",
                "NERC CIP-008-6 R4 (example interpretation)",
                "The sector's information sharing centre and the national cyber centre", url=_NERC,
                trigger="determined", method={"kind": "end_of_next_calendar_day"}, lead={"hours": 12},
                events=("attempt",)),
            _ob("attribute-update", "Update after new or changed details", "conditional_rule", "formal_submission",
                "NERC CIP-008-6 R4 (example interpretation)",
                "The sector's information sharing centre and the national cyber centre", url=_NERC,
                trigger="attributes_determined", method=_days(7), lead={"days": 2}),
            _ob("access-records", "Authorization and access removal records", "conditional_rule", "produced_material",
                "NERC CIP-004-7 (example interpretation)", url=_NERC),
            _ob("information-protection", "Protection and disposal of protected system information",
                "conditional_rule", "produced_material", "NERC CIP-011-3 (example interpretation)", url=_NERC),
        ]}},
    },
}


def clock_words(ob: dict) -> str | None:
    method = ob["method"]
    if method is None:
        return None
    if method["kind"] == "annual_fixed_date":
        month = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December")[method["month"] - 1]
        return f"By {method['day']} {month} each year, for the calendar year before"
    start = FACTS[ob["trigger"]]
    if method["kind"] == "elapsed_hours":
        n = method["hours"]
        return f"{n} {'hour' if n == 1 else 'hours'} after {start}"
    if method["kind"] == "calendar_days":
        return f"{method['days']} calendar days after {start}, to the end of that day"
    if method["kind"] == "end_of_next_calendar_day":
        return f"The end of the calendar day after {start}"
    return f"{method['days']} days after the end of the calendar year of {start}"


# --- models ---------------------------------------------------------------------------------------------------------

class Named(BaseModel):
    id: str | None
    name: str | None


class ProfileView(BaseModel):
    workspace: WorkspaceRef
    revision: int
    entity: str | None
    entity_words: str | None
    zone: str | None
    jurisdictions: list[str]
    responsible_official: Named | None
    entities: list[dict]
    can_change: bool
    plan_note: str | None
    says: str
    saved: dict | None = None        # who saved it last and when
    keeps: str = ""                  # what happens to a field a caller leaves out


class EarlierVersion(BaseModel):
    version: str
    state: str
    activated_at: str
    retired_at: str
    approver: Named


class PackView(BaseModel):
    id: str
    title: str
    entity: str
    entity_words: str
    covers: list[dict]
    events: list[dict]
    versions: list[str]
    version: str | None
    state: str                       # available | active
    synthetic: bool
    approver: Named | None
    owner: Named | None
    activated_at: str | None
    activated_by: str | None
    effective_from: str | None
    review_by: str | None
    review_due: bool
    note: str | None
    earlier: list[EarlierVersion]
    says: str
    places: list[str] = []           # the places this synthetic example was written around
    place_match: str = ""            # how the profile's jurisdictions compare. It decides nothing.
    matches_profile: bool = False    # written for the kind of organisation the profile says
    validation: dict | None = None   # counsel's record of checking the version in force against the current rule
    validation_says: str = ""


class ObligationView(BaseModel):
    id: str
    pack: str
    version: str
    key: str
    title: str
    authority: str
    authority_words: str
    output: str
    output_words: str
    citation: str
    source_url: str | None
    recipient: str | None
    owner: Named
    trigger: str | None
    trigger_words: str | None
    clock: str | None
    legal: bool                      # a rule; guidance and policy are never one
    activities: list[str]
    says: str
    exemption: dict | None = None    # counsel's record that it is treated as exempt, with where the basis is kept


class ApplicabilityRow(BaseModel):
    id: str
    revision: int
    asset: dict
    pack: str
    decision: str | None             # applies | does_not_apply | unknown
    state: str                       # not_assessed | decided | reviewed | with_counsel | disputed
    activity: str | None
    activity_words: str | None
    basis: str | None
    decided_by: str | None
    decided_at: str | None
    decided_for: Named | None
    reviewed_by: str | None
    reviewed_at: str | None
    note: str | None
    routed_to: dict | None
    history: list[dict]
    says: str


class ObligationsView(BaseModel):
    workspace: WorkspaceRef
    as_of: str
    profile: dict
    packs: list[PackView]
    obligations: list[ObligationView]
    applicability: list[ApplicabilityRow]
    asset: dict | None
    activities: list[dict]
    can: dict[str, bool]
    says: str
    next_step: dict | None = None    # a rule set written for this kind of organisation exists and is not on


# --- replay ---------------------------------------------------------------------------------------------------------

def profile(store, tenant_id: str) -> dict:
    state = {"revision": 0, "entity": None, "zone": None, "jurisdictions": [], "responsible_official": None}
    for event in store.events(tenant_id, "profile_saved"):
        state.update(event.payload)
        state["revision"] += 1
    return state


def activations(store, tenant_id: str) -> dict[str, list[dict]]:
    """Every activation of every pack, oldest first. The last of each is the one in force."""
    out: dict[str, list[dict]] = {}
    for event in store.events(tenant_id, "pack_activated"):
        out.setdefault(event.payload["pack"], []).append({**event.payload, "at": event.at, "by": event.actor})
    return out


def active(store, tenant_id: str, pack: str) -> dict | None:
    """The pack's version in force, with its requirements, its owner and its approver."""
    made = activations(store, tenant_id).get(pack)
    if not made or pack not in CATALOGUE:
        return None
    last = made[-1]
    return {**last, **CATALOGUE[pack]["versions"][last["version"]], "pack": pack}


def decisions(store, tenant_id: str) -> dict[str, dict]:
    """Applicability, replayed: one row for each system and pack somebody has decided about."""
    rows: dict[str, dict] = {}
    for event in store.events(tenant_id):
        if event.kind == "applicability_decided":
            p = event.payload
            row = rows.setdefault(event.subject, {"id": event.subject, "asset_id": p["asset_id"], "pack": p["pack"],
                                                  "history": [], "revision": 0})
            row.update(decision=p["decision"], activity=p["activity"], basis=p["basis"], decided_by=event.actor,
                       decided_at=event.at, decided_for=p.get("decided_for"), reviewed_by=None, reviewed_at=None,
                       note=None, disputed_by=None,
                       state="with_counsel" if p["decision"] == "unknown" else "decided")
            row["history"].append({"what": "decided", "decision": p["decision"], "by": event.actor, "at": iso(event.at)})
            row["revision"] += 1
        elif event.kind == "applicability_reviewed" and event.subject in rows:
            row = rows[event.subject]
            agreed = event.payload["outcome"] == "agree"
            row.update(reviewed_by=event.actor, reviewed_at=event.at, note=event.payload.get("note"),
                       state="reviewed" if agreed else "disputed", disputed_by=None if agreed else event.actor,
                       routed_official=event.payload.get("official"))
            row["history"].append({"what": "reviewed" if agreed else "disputed", "decision": None, "by": event.actor,
                                   "at": iso(event.at)})
            row["revision"] += 1
    return rows


def exemptions(store, tenant_id: str) -> dict[str, dict]:
    """Counsel's records that a requirement is treated as exempt: the last word on each, by requirement id."""
    found: dict[str, dict] = {}
    for event in store.events(tenant_id, "exemption_recorded"):
        found[event.subject] = {**event.payload, "event": event}
    return {key: row for key, row in found.items() if row["state"] == "recorded"}


def validations(store, tenant_id: str) -> dict[tuple[str, str], dict]:
    """Counsel's records of checking a version of a rule set against the current rule."""
    return {(e.payload["pack"], e.payload["version"]): {**e.payload, "event": e}
            for e in store.events(tenant_id, "pack_validated")}


def routed(store, tenant_id: str) -> list[dict]:
    """What waits for counsel or for the responsible official. Read by the attention queue."""
    return [row for row in decisions(store, tenant_id).values() if row["state"] in ("with_counsel", "disputed")]


class Obligations:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv
        self.store = workspace.inv.store

    # -- the profile --

    def _named(self, view: View, an, person_id) -> dict:
        person = self.ws.person_on_roster(view, an, person_id)
        return {"id": person.id, "name": person.display_name}

    def profile_get(self, ctx: AuthContext) -> ProfileView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        state = profile(self.store, view.tenant.id)
        included = entitlements.includes(view.tenant.edition, "compliance")
        return ProfileView(
            workspace=self.ws._workspace(view), revision=state["revision"], entity=state["entity"],
            entity_words=ENTITIES.get(state["entity"]), zone=state["zone"], jurisdictions=state["jurisdictions"],
            responsible_official=state["responsible_official"],
            entities=[{"entity": key, "words": words} for key, words in ENTITIES.items()],
            can_change=ctx.allows("compliance.manage") and included and not view.tenant.synthetic,
            plan_note=None if included else entitlements.FEATURE_SAYS["compliance"],
            says="What kind of entity this workspace is, where, and in which time zone its deadlines are read. "
                 "A profile switches nothing on: no requirement follows from it until counsel switches a rule set on.",
            saved=self._saved(view.tenant.id),
            keeps="A field you leave out keeps its saved value. To remove the responsible official, say none.")

    def _saved(self, tenant_id: str) -> dict | None:
        events = self.store.events(tenant_id, "profile_saved")
        return self.ws.ext("base").recorded(tenant_id, events[-1]).model_dump() if events else None

    def profile_save(self, ctx: AuthContext, expected_revision: int, entity: str, zone: str,
                     jurisdictions: list | None = None, responsible_official_id: str | None = None) -> ProfileView:
        view, an = self.ws._open(ctx, "compliance.manage")
        before = profile(self.store, view.tenant.id)
        if expected_revision != before["revision"]:
            raise StaleRevision()
        if entity not in ENTITIES:
            raise InvalidRequest(f"entity must be one of: {', '.join(ENTITIES)}.")
        # What a caller leaves out keeps its saved value: changing one field never clears another.
        places = list(before["jurisdictions"] if jurisdictions is None else jurisdictions)
        if len(places) > 8 or any(not isinstance(j, str) or not JURISDICTION.fullmatch(j) for j in places):
            raise InvalidRequest("jurisdictions are short codes such as US-NY, at most eight.")
        if responsible_official_id is None:
            official = before["responsible_official"]
        elif responsible_official_id in ("none", ""):
            official = None
        else:
            official = self._named(view, an, responsible_official_id)
        self.store.append_event(view.tenant.id, "profile_saved", actor=ctx.principal, at=self.inv.clock(), payload={
            "entity": entity, "zone": zone_name(zone), "jurisdictions": sorted(set(places)),
            "responsible_official": official})
        return self.profile_get(ctx)

    # -- packs --

    def _packs(self, tenant_id: str, now) -> list[PackView]:
        made = activations(self.store, tenant_id)
        checked = validations(self.store, tenant_id)
        state = profile(self.store, tenant_id)
        base = self.ws.ext("base")
        out = []
        for pack_id, pack in CATALOGUE.items():
            history = made.get(pack_id, [])
            last = history[-1] if history else None
            version = pack["versions"][last["version"]] if last else None
            newest = last["version"] if last else list(pack["versions"])[-1]
            check = checked.get((pack_id, newest))
            recorded = base.recorded(tenant_id, check["event"]).model_dump() if check else None
            mine, theirs = state["jurisdictions"], list(pack.get("places", ()))
            shared = [j for j in mine if any(j == place or j.startswith(place + "-") for place in theirs)]
            place_match = ("No jurisdiction is recorded in the profile, so there is nothing to compare."
                           if not mine else
                           f"The profile lists {', '.join(shared)}, which this example was written around. That "
                           "decides nothing: a named person decides whether a requirement reaches a system."
                           if shared else
                           f"The profile lists {', '.join(mine)}; this example was written around "
                           f"{', '.join(theirs)}. Nothing is inferred from that either way.")
            out.append(PackView(
                id=pack_id, title=pack["title"], entity=pack["entity"], entity_words=ENTITIES[pack["entity"]],
                covers=[{"activity": a, "words": ACTIVITIES[a]} for a in pack["covers"]],
                events=[{"event": e, "words": w} for e, w in pack["events"].items()],
                versions=list(pack["versions"]), version=last["version"] if last else None,
                state="active" if last else "available", synthetic=True,
                approver=last["approver"] if last else None, owner=last["owner"] if last else None,
                activated_at=iso(last["at"]) if last else None, activated_by=last["by"] if last else None,
                effective_from=version["effective_from"] if version else None,
                review_by=version["review_by"] if version else None,
                review_due=bool(version and now.date().isoformat() > version["review_by"]),
                note=version["note"] if version else None,
                earlier=[EarlierVersion(version=a["version"], state="retired", activated_at=iso(a["at"]),
                                        retired_at=iso(b["at"]), approver=a["approver"])
                         for a, b in zip(history, history[1:])],
                says=PACK_SAYS, places=theirs, place_match=place_match,
                matches_profile=state["entity"] == pack["entity"],
                validation=None if not check else {"version": newest, "checked_ref": check["checked_ref"],
                                                   "recorded": recorded},
                validation_says=(
                    f"Version {newest} was checked against the current rule by {recorded['by_says']}, whose note is "
                    f"kept at {check['checked_ref']}. That is their record: DeputyGuard checked nothing, and this "
                    "is not legal advice." if check else
                    f"Nobody has recorded checking version {newest} against the current rule. It is a synthetic "
                    "example that no lawyer has checked.")))
        return out

    def _next_step(self, view: View, packs: list[PackView], ctx: AuthContext) -> dict | None:
        """A rule set written for this kind of organisation exists and is not on: say so, and who can switch it
        on. Only counsel can. Nothing is switched on by reading this."""
        waiting = [p for p in packs if p.matches_profile and p.state == "available"]
        if not waiting:
            return None
        base, tenant = self.ws.ext("base"), view.tenant
        known = base._known(tenant.id)                                              # noqa: SLF001
        holders = [base.person(tenant.id, key, known=known) for key, (_, role) in known.items() if role == "legal"]
        counsel = [person.says for person in holders if person.name]
        unnamed = len(holders) - len(counsel)
        titles = " and ".join(p.title for p in waiting)
        who = (f"Counsel here: {', '.join(counsel)}." if counsel else
               f"The counsel role is held here by {unnamed} sign-in{'s' if unnamed != 1 else ''} with no name "
               "recorded." if unnamed else
               "Nobody holds the counsel role in this workspace, so nobody can switch it on yet.")
        text = (f"The organisation profile of {tenant.label} now says {ENTITIES[waiting[0].entity].lower()}. "
                f"DeputyGuard holds a synthetic example written for that: {titles}. It is not switched on, so no "
                "requirement and no deadline follows from it. Only counsel can switch it on, after checking the "
                "version against the current rule and naming a legal approver and an owner. Please look at Rule "
                "sets and scope.")
        return {"rule_sets": [{"id": p.id, "title": p.title} for p in waiting], "who": "Counsel",
                "holders": counsel, "holders_unnamed": unnamed, "can_you": ctx.allows("obligations.approve") and not tenant.synthetic,
                "says": f"A rule set written for this kind of organisation exists and is not switched on: {titles}. "
                        f"Only counsel can switch one on, naming a legal approver and an owner. {who} Until then no "
                        "requirement follows from the profile.",
                "message": {"key": f"rule-set:{waiting[0].id}:{tenant.id}", "to": "Counsel",
                            "about": "A rule set that matches our profile is not switched on", "text": text}}

    def _requirements(self, tenant_id: str, only: set[str] | None = None) -> list[ObligationView]:
        out = []
        exempt = exemptions(self.store, tenant_id)
        for pack_id in CATALOGUE:
            live = active(self.store, tenant_id, pack_id)
            if live is None or (only is not None and pack_id not in only):
                continue
            for ob in live["obligations"]:
                soft = SOFT_SAYS.get(ob["authority"])
                out.append(ObligationView(
                    id=f"{pack_id}/{ob['key']}", pack=pack_id, version=live["version"], key=ob["key"],
                    title=ob["title"], authority=ob["authority"], authority_words=AUTHORITY[ob["authority"]],
                    output=ob["output"], output_words=OUTPUT[ob["output"]], citation=ob["citation"],
                    source_url=ob["source_url"], recipient=ob["recipient"], owner=live["owner"],
                    trigger=ob["trigger"], trigger_words=FACTS.get(ob["trigger"]),
                    clock=None if soft else clock_words(ob), legal=soft is None,
                    activities=list(CATALOGUE[pack_id]["covers"]),
                    says=soft or ob["note"] or "A requirement of this example rule set, as its approver switched it on. "
                                               "Whether it applies to a given event is a named person's decision.",
                    exemption=self._exemption(tenant_id, exempt.get(f"{pack_id}/{ob['key']}"))))
        return out

    def _exemption(self, tenant_id: str, row: dict | None) -> dict | None:
        if row is None:
            return None
        recorded = self.ws.ext("base").recorded(tenant_id, row["event"]).model_dump()
        return {"basis_ref": row["basis_ref"], "review_by": row["review_by"], "recorded": recorded,
                "says": f"Treated as exempt by {recorded['by_says']}. The basis is kept at {row['basis_ref']}"
                        f"{', to be looked at again by ' + row['review_by'] if row['review_by'] else ''}. This is "
                        "counsel's record and not a legal conclusion. It stops no clock: a running clock is ended "
                        "only by counsel's decision on that clock."}

    def exemption_record(self, ctx: AuthContext, pack: str, key: str, basis_ref: str | None = None,
                         review_by: str | None = None, state: str = "recorded") -> "ObligationsView":
        """Counsel records that a requirement is treated as exempt, with where the basis is kept, or withdraws
        that record. A record and nothing more: no clock is stopped and nothing is concluded by it."""
        view, _ = self.ws._open(ctx, "obligations.approve")
        tenant_id = view.tenant.id
        live = active(self.store, tenant_id, pack) if pack in CATALOGUE else None
        if live is None or not any(ob["key"] == key for ob in live["obligations"]):
            raise NotFound()
        if state not in ("recorded", "withdrawn"):
            raise InvalidRequest("state must be recorded or withdrawn.")
        subject = f"{pack}/{key}"
        current = exemptions(self.store, tenant_id).get(subject)
        if state == "withdrawn" and current is None:
            raise CaseRefused("no_exemption", "No exemption is recorded for that requirement.")
        day = None
        if state == "recorded":
            if current is not None:
                raise CaseRefused("already_recorded", "An exemption is already recorded for that requirement. "
                                                      "Withdraw it first to record another.")
            day = self.ws.future_date(review_by, "review_by") if review_by else None
        self.store.append_event(tenant_id, "exemption_recorded", subject=subject, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "pack": pack, "key": key, "state": state, "review_by": day,
                                    "basis_ref": self.ws.typed_text(basis_ref, "basis_ref", 200,
                                                                    required=state == "recorded")})
        return self.obligations_list(ctx)

    def pack_validate(self, ctx: AuthContext, pack: str, version: str, checked_ref: str) -> "ObligationsView":
        """Counsel records having checked a version of a rule set against the current rule, and where the note of
        that check is kept. DeputyGuard checks nothing itself."""
        view, _ = self.ws._open(ctx, "obligations.approve")
        if pack not in CATALOGUE or version not in CATALOGUE[pack]["versions"]:
            raise NotFound()
        self.store.append_event(view.tenant.id, "pack_validated", subject=pack, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "pack": pack, "version": version,
                                    "checked_ref": self.ws.typed_text(checked_ref, "checked_ref", 200)})
        return self.obligations_list(ctx)

    def pack_activate(self, ctx: AuthContext, pack: str, version: str, approver_id: str, owner_id: str) -> "ObligationsView":
        view, an = self.ws._open(ctx, "obligations.approve")
        if pack not in CATALOGUE or version not in CATALOGUE[pack]["versions"]:
            raise NotFound()
        state = profile(self.store, view.tenant.id)
        if state["entity"] is None:
            raise CaseRefused("profile_required", "Record what kind of entity this workspace is first. A rule set is "
                                                  "switched on for an entity, never for a name or a place alone.")
        wanted = CATALOGUE[pack]["entity"]
        if state["entity"] != wanted:
            raise CaseRefused("entity_mismatch", f"This example rule set is written for {ENTITIES[wanted].lower()}s. The "
                                                 f"profile says {ENTITIES[state['entity']].lower()}. Correct the "
                                                 "profile first if it is wrong.")
        current = activations(self.store, view.tenant.id).get(pack)
        if current and current[-1]["version"] == version:
            raise CaseRefused("already_active", "That version is already the one in force.")
        self.store.append_event(view.tenant.id, "pack_activated", subject=pack, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "pack": pack, "version": version, "approver": self._named(view, an, approver_id),
                                    "owner": self._named(view, an, owner_id)})
        return self.obligations_list(ctx)

    # -- applicability --

    def _row(self, view: View, agent, pack_id: str, known: dict[str, dict], official: dict | None) -> ApplicabilityRow:
        row_id = make_id("apd", view.tenant.id, agent.id, pack_id)
        row = known.get(row_id)
        asset = {"id": agent.id, "key": agent.key, "name": agent.display_name or agent.key}
        if row is None:
            return ApplicabilityRow(
                id=row_id, revision=0, asset=asset, pack=pack_id, decision=None, state="not_assessed", activity=None,
                activity_words=None, basis=None, decided_by=None, decided_at=None, decided_for=None, reviewed_by=None,
                reviewed_at=None, note=None, routed_to=None, history=[], says=STATE_SAYS["not_assessed"])
        routed_to = None
        if row["state"] == "with_counsel":
            routed_to = {"role": "Counsel", "id": None, "name": None}
        elif row["state"] == "disputed":
            named = row.get("routed_official") or official or {"id": None, "name": None}
            routed_to = {"role": "Responsible official", "id": named["id"], "name": named["name"]}
        return ApplicabilityRow(
            id=row_id, revision=row["revision"], asset=asset, pack=pack_id, decision=row["decision"],
            state=row["state"], activity=row["activity"], activity_words=ACTIVITIES.get(row["activity"]),
            basis=row["basis"], decided_by=row["decided_by"], decided_at=iso(row["decided_at"]),
            decided_for=row["decided_for"], reviewed_by=row["reviewed_by"], reviewed_at=iso(row["reviewed_at"]),
            note=row["note"], routed_to=routed_to, history=row["history"], says=STATE_SAYS[row["state"]])

    def _rows(self, view: View) -> list[ApplicabilityRow]:
        tenant_id = view.tenant.id
        known = decisions(self.store, tenant_id)
        official = profile(self.store, tenant_id)["responsible_official"]
        live = [pack_id for pack_id in CATALOGUE if active(self.store, tenant_id, pack_id)]
        agents = sorted(view.agents(), key=lambda a: (a.key or "~", a.id))
        return [self._row(view, agent, pack_id, known, official) for pack_id in live for agent in agents]

    def obligations_list(self, ctx: AuthContext, asset_id: str | None = None) -> ObligationsView:
        self.inv.require(ctx, "compliance.read")
        view = self.inv.view(ctx)
        tenant_id = view.tenant.id
        rows = self._rows(view)
        asset = None
        only = None
        if asset_id is not None:
            agent = self.ws._agent(view, asset_id)
            mine = [r for r in rows if r.asset["id"] == agent.id]
            only = {r.pack for r in mine if r.decision == "applies" and r.state in ("decided", "reviewed")}
            states = sorted({r.state for r in mine})
            state = states[0] if len(states) == 1 else "mixed" if states else "not_assessed"
            asset = {"id": agent.id, "key": agent.key, "name": agent.display_name or agent.key, "state": state,
                     "says": STATE_SAYS.get(state, "Decided rule set by rule set: see each row."),
                     "rows": [r.model_dump(mode="json") for r in mine]}
            rows = mine
        state = profile(self.store, tenant_id)
        included = entitlements.includes(view.tenant.edition, "compliance")
        own = included and not view.tenant.synthetic
        packs = self._packs(tenant_id, view.now)
        return ObligationsView(
            workspace=self.ws._workspace(view), as_of=iso(view.now),
            profile={"revision": state["revision"], "entity": state["entity"],
                     "entity_words": ENTITIES.get(state["entity"]), "zone": state["zone"],
                     "jurisdictions": state["jurisdictions"], "responsible_official": state["responsible_official"],
                     "saved": self._saved(tenant_id),
                     "keeps": "A field you leave as it is keeps its saved value. Removing the responsible official "
                              "is done only by choosing nobody, and is said above before you save."},
            packs=packs, obligations=self._requirements(tenant_id, only), next_step=self._next_step(view, packs, ctx),
            applicability=rows, asset=asset,
            activities=[{"activity": key, "words": words} for key, words in ACTIVITIES.items()],
            can={"profile": own and ctx.allows("compliance.manage"), "activate": own and ctx.allows("obligations.approve"),
                 "decide": own and ctx.allows("applicability.decide"), "review": own and ctx.allows("applicability.review"),
                 "settle_unknown": own and ctx.allows("applicability.decide") and ctx.allows("matters.manage"),
                 "exempt": own and ctx.allows("obligations.approve"),
                 "validate": own and ctx.allows("obligations.approve")},
            says="Requirements a named approver switched on, from synthetic example rule sets, and which systems a named "
                 "person brought under them. Nothing is inferred from the company's name, place or size, guidance "
                 "is never shown as a filing requirement, and nothing here is a legal conclusion.")

    def applicability_classify(self, ctx: AuthContext, asset_id: str, pack: str, decision: str,
                             activity: str | None = None, basis: str | None = None,
                             decided_for_id: str | None = None) -> ApplicabilityRow:
        view, an = self.ws._open(ctx, "applicability.decide")
        row_id, payload = self.classification(ctx, view, an, asset_id, pack, decision, activity, basis, decided_for_id)
        self.keep_classifications(ctx, [(row_id, payload)])
        return next(r for r in self._rows(self.inv.view(ctx)) if r.id == row_id)

    def keep_classifications(self, ctx: AuthContext, decided: list[tuple[str, dict]]) -> None:
        for row_id, payload in decided:
            self.store.append_event(ctx.tenant_id, "applicability_decided", subject=row_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        self.ws.notify.dispatch(ctx.tenant_id)

    def classification(self, ctx: AuthContext, view, an, asset_id: str, pack: str, decision: str,
                       activity: str | None = None, basis: str | None = None,
                       decided_for_id: str | None = None) -> tuple[str, dict]:
        """Every check on one decision, and what would be stored. Nothing is stored here, so that a list of
        decisions is recorded whole or not at all."""
        tenant_id = view.tenant.id
        agent = self.ws._agent(view, asset_id)
        if pack not in CATALOGUE:
            raise NotFound()
        if active(self.store, tenant_id, pack) is None:
            raise CaseRefused("pack_not_active", "That rule set has not been switched on in this workspace.")
        if decision not in ("applies", "does_not_apply", "unknown"):
            raise InvalidRequest("decision must be applies, does_not_apply or unknown.")
        why = self.ws.typed_text(basis, "basis", 300)
        if decision == "unknown":
            activity = activity if activity in ACTIVITIES else None
        elif activity not in ACTIVITIES:
            raise InvalidRequest(f"activity must be one of: {', '.join(ACTIVITIES)}.")
        row_id = make_id("apd", tenant_id, agent.id, pack)
        current = decisions(self.store, tenant_id).get(row_id)
        for_whom = None
        if current and current["state"] == "with_counsel" and not ctx.allows("matters.manage"):
            raise CaseRefused("routed", "This question is with counsel. Nobody else settles it meanwhile.")
        if current and current["state"] == "disputed":
            official = current.get("routed_official") or profile(self.store, tenant_id)["responsible_official"]
            party = ctx.principal in (current["decided_by"], current["disputed_by"])
            if party or official is None or decided_for_id != official["id"]:
                raise CaseRefused("routed", "This classification is disputed and is with the responsible official. "
                                            "It is settled in that person's name, by someone who was not a party "
                                            "to the dispute.")
            for_whom = official
        elif decided_for_id is not None:
            for_whom = self._named(view, an, decided_for_id)
        if decision == "applies" and activity not in CATALOGUE[pack]["covers"]:
            covered = " and ".join(ACTIVITIES[a].lower() for a in CATALOGUE[pack]["covers"])
            raise CaseRefused("activity_not_covered", f"This rule set covers {covered}. Where the company is does not "
                                                      f"bring {ACTIVITIES[activity].lower()} under it.")
        return row_id, {"asset_id": agent.id, "pack": pack, "decision": decision, "activity": activity,
                        "basis": why, "decided_for": for_whom}

    def applicability_review(self, ctx: AuthContext, applicability_id: str, expected_revision: int, outcome: str,
                             note: str | None = None) -> ApplicabilityRow:
        view, _ = self.ws._open(ctx, "applicability.review")
        self.keep_checks(ctx, [(applicability_id, self.second_check(
            ctx, view, applicability_id, expected_revision, outcome, note))])
        return next(r for r in self._rows(self.inv.view(ctx)) if r.id == applicability_id)

    def keep_checks(self, ctx: AuthContext, checked: list[tuple[str, dict]]) -> None:
        for row_id, payload in checked:
            self.store.append_event(ctx.tenant_id, "applicability_reviewed", subject=row_id, actor=ctx.principal,
                                    at=self.inv.clock(), payload=payload)
        self.ws.notify.dispatch(ctx.tenant_id)

    def second_check(self, ctx: AuthContext, view, applicability_id: str, expected_revision: int, outcome: str,
                     note: str | None = None) -> dict:
        """Every check on one second check, and what would be stored. Never by the person who decided."""
        tenant_id = view.tenant.id
        row = decisions(self.store, tenant_id).get(applicability_id) if valid_id(applicability_id, "apd") else None
        if row is None or row["asset_id"] not in {a.id for a in view.agents()}:
            raise NotFound()
        if expected_revision != row["revision"]:
            raise StaleRevision()
        if outcome not in ("agree", "dispute"):
            raise InvalidRequest("outcome must be agree or dispute.")
        if row["state"] != "decided":
            raise CaseRefused("not_reviewable", "There is no decision waiting for a second check here.")
        if row["decided_by"] == ctx.principal:
            raise CaseRefused("own_decision", "A second check is somebody else's. You recorded this decision.")
        words = self.ws.typed_text(note, "note", 300, required=outcome == "dispute")
        return {"outcome": outcome, "note": words, "official": profile(self.store, tenant_id)["responsible_official"]}
