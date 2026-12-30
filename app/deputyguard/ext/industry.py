"""Samples, rule sets and wording for each kind of organisation.

Gap package ``industry``. Three records, each written by a named person in the workspace's own log:

* **What kind of organisation this is** (G-118). One question, asked once of the person who set the workspace
  up, with nothing chosen beforehand. The answer picks the words used, points at the example rule set written
  for that kind and at the sample to look at. It switches nothing on: a rule set is in force only after counsel
  switches it on, and the compliance profile stays the compliance officer's own record.
* **What this workspace covers** (G-122, G-125). Lines of business and zones, each stated as in scope, left out
  by choice, or not assessed because no source is connected. A part that is left out is a limit of what this
  workspace knows. It is never shown as clear.
* **A risk assessment on a healthcare incident** (G-124). Four factors a person records, the person's own
  reading of them and where the full assessment is kept. DeputyGuard weighs nothing and concludes nothing.

Practice data (G-119) is loaded by a local command only, matches what the workspace said it is, and is named as
practice data wherever the workspace is described.

Rule sets are synthetic examples, never legal advice, and no output here is a legal conclusion.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel

from .. import industry_rules  # noqa: F401  (adds the example state clocks to the healthcare example rule set)
from .. import obligations as ob
from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso, make_id
from ..errors import CaseRefused, InvalidRequest, NotFound, StaleRevision
from ..opkit import Operation, Param, Setting
from ..service import valid_id
from .base import Recorded, WorkspaceName

NAME = "industry"
GRANTS: dict[str, frozenset[str]] = {role: frozenset({"boundary.manage"})
                                     for role in ("technician", "compliance", "security")}

# kind -> (label, what it is, the entity the compliance profile calls it, example rule set, sample workspace)
KINDS: dict[str, dict] = {
    "small_business": dict(label="Small business or studio", about="An office, studio or shop of up to a few dozen "
                           "people, where one person looks after IT beside their own job.", entity="other",
                           rule_set=None, sample="studio"),
    "professional_firm": dict(label="Accounting, law or other professional firm", about="A firm that does client "
                              "work and keeps client files.", entity="other", rule_set=None, sample="acct"),
    "insurer": dict(label="Insurer", about="An insurance company: underwriting, pricing, claims and the rest.",
                    entity="insurer", rule_set="insurer-example", sample="ins"),
    "adviser": dict(label="Investment adviser", about="A firm that advises clients on investments.",
                    entity="adviser", rule_set="adviser-example", sample="adviser"),
    "healthcare": dict(label="Healthcare provider", about="A clinic, practice or hospital that holds patient "
                       "information.", entity="provider", rule_set="clinic-example", sample="clinic"),
    "utility": dict(label="Electric utility", about="A utility with operational technology that is kept apart "
                    "from office IT.", entity="utility", rule_set="utility-example", sample="utility"),
    "other": dict(label="Something else", about="None of these. The general words are used and no example rule "
                  "set is suggested.", entity="other", rule_set=None, sample="acct"),
}
SAMPLE_KINDS = {"acct": "professional_firm", "acct-premium": "professional_firm", "north": "professional_firm",
                "ins": "insurer", "studio": "small_business", "adviser": "adviser", "clinic": "healthcare",
                "utility": "utility"}

# The words a kind of organisation uses for the same things. Read by this package's own screens and offered to
# the others through the ``orgKind`` slot.
_GENERAL = {"customer": "customer", "provider": "vendor", "review": "review", "records": "records",
            "hold": "hold", "disposal": "disposal", "retention": "how long it is kept", "series": "kind of record",
            "line": "part of the business", "zone": "zone"}
WORDS: dict[str, dict[str, str]] = {
    "small_business": {**_GENERAL, "customer": "client", "provider": "supplier"},
    "professional_firm": {**_GENERAL, "customer": "client", "records": "client files"},
    "insurer": {**_GENERAL, "customer": "policyholder", "line": "line of business", "review": "review"},
    "adviser": {**_GENERAL, "customer": "client", "provider": "service provider", "records": "books and records",
                "retention": "retention period", "line": "line of business"},
    "healthcare": {**_GENERAL, "customer": "patient", "provider": "vendor (business associate)",
                   "records": "covered records", "hold": "legal hold", "disposal": "disposition",
                   "retention": "retention schedule", "series": "record series", "line": "service line"},
    "utility": {**_GENERAL, "customer": "customer", "provider": "vendor", "zone": "zone or network",
                "line": "business unit"},
    "other": dict(_GENERAL),
}
# One sentence for the top of a screen, by the screen's place name, where a kind reads a word differently.
NOTES: dict[str, dict[str, str]] = {
    "adviser": {
        "exam": "An examination here is your own firm's internal one. It is not a regulator's examination, and "
                "nobody from outside is arriving.",
        "reports": "Examinations listed here are your own firm's internal ones. Opening one is not a regulator's "
                   "examination.",
        "deadlines": "For an adviser, a service provider's notice to the firm and the firm's notice to clients "
                     "are two separate clocks, each from its own starting fact.",
        "inventory": "Each tool says who runs it. Where a service provider runs it, that provider is shown under "
                     "what the tool can reach.",
    },
    "healthcare": {
        "matters": "In records language, a hold here is a legal hold. \"Preservation required\" on a system means "
                   "a legal hold covers its records.",
        "matter": "In records language, this is a legal hold: nothing it covers is due for disposition until "
                  "counsel releases it.",
        "retirement": "In records language: what a system leaves behind are covered records. The retention "
                      "schedule and the retention period of each record series are your records manager's to "
                      "state. DeputyGuard sets neither.",
        "destruction": "In records language, disposal here is disposition. Each item is one record series or one "
                       "copy, and nothing is due for disposition while a legal hold covers it.",
        "deadlines": "For a healthcare provider, the clocks start from the discovery date, and a vendor's duty to "
                     "tell the clinic is a clock of its own. State clocks shown here are invented examples.",
        "incident": "A healthcare incident records the discovery date, numbers of people only, and a risk "
                    "assessment whose factors a person writes down. The notice decision is counsel's.",
    },
    "utility": {
        "inventory": "Systems inside the operational-technology boundary are listed only if somebody typed them "
                     "in. Nothing is read from the control centre, so they are not assessed, by choice.",
        "sources": "This workspace takes files a person exports and approves. It holds no connection to "
                   "operational technology and issues no command to any system.",
    },
    "insurer": {
        "reports": "An examination covers the lines of business it names. A line with no source connected is not "
                   "assessed, and is never counted as clear.",
    },
}

STATES = {
    "in_scope": ("In scope", "This workspace is given lists and exports for it, and what it shows about it comes "
                             "from them."),
    "out_by_choice": ("Not assessed, by choice", "Nothing about it is read into this workspace, by a decision of "
                                                 "the person named. That is a limit of what this workspace knows. "
                                                 "It is not a finding that anything there is clear."),
    "no_source": ("Not assessed: no source connected", "No list or export about it has been added, so nothing is "
                                                       "known here. That is not a finding that anything there is "
                                                       "clear."),
}
PART_KINDS = {"line": "Line of business", "zone": "Zone"}

FACTORS = {
    "information": "What kind of information was involved, and how easily could a person be identified from it?",
    "recipient": "Who used it or received it, and are they bound to protect it?",
    "acquired": "Was the information actually acquired or viewed, or was there only the chance of it?",
    "mitigation": "How far has the risk been reduced, and what shows that?",
}
WEIGHTS = {"lower": "Points to a lower risk", "higher": "Points to a higher risk", "not_known": "Not known yet"}
READINGS = {
    "not_concluded": "Not concluded yet",
    "low_probability": "The person's reading: a low probability that the information was compromised",
    "not_low": "The person's reading: a low probability cannot be shown",
}
ASSESSMENT_SAYS = ("Four factors, each written down by a named person, with that person's own report of them. "
                   "DeputyGuard weighs nothing and concludes nothing, and this is not a legal conclusion. Whether "
                   "to notify is counsel's decision, recorded on each clock.")


def _kind(value):
    if value is None:
        return None
    if not isinstance(value, str) or value not in KINDS:
        raise InvalidRequest(f"org_kind must be one of: {', '.join(KINDS)}.")
    return value


SETTINGS: tuple[Setting, ...] = (
    Setting("org_kind", "What kind of organisation this workspace belongs to: " + ", ".join(KINDS) + ". It picks "
                        "the words used and the example rule set and sample pointed at. It switches nothing on.",
            _kind),
)


def kind_of(store, tenant_id: str) -> str | None:
    """What the workspace said it is. A sample's kind is a fact of its fixture."""
    if tenant_id in SAMPLE_KINDS:
        return SAMPLE_KINDS[tenant_id]
    said = [e for e in store.events(tenant_id, "setting_set") if e.subject == "org_kind"]
    return said[-1].payload["value"] if said else None


def article(kind: str) -> str:
    label = KINDS[kind]["label"].lower()
    return ("an " if label[0] in "aeiou" else "a ") + label


def practice_of(store, tenant_id: str) -> dict | None:
    """Practice data a local command loaded into this workspace, if any."""
    loaded = store.events(tenant_id, "practice_loaded")
    return {**loaded[-1].payload, "at": loaded[-1].at} if loaded else None


def state_part(store, tenant_id: str, actor: str, at, kind: str, label: str, state: str, note: str | None,
               asset_ids=()) -> None:
    """Append one statement of scope. The service checks what a person sends; a fixture calls this directly."""
    assert kind in PART_KINDS and state in STATES
    store.append_event(tenant_id, "boundary_stated", actor=actor, at=at,
                       subject=make_id("bnd", tenant_id, kind, label.casefold()),
                       payload={"kind": kind, "label": label, "state": state, "asset_ids": list(asset_ids),
                                "note": note})


# --- models -----------------------------------------------------------------------------------------------------

class OrganisationPage(BaseModel):
    workspace: WorkspaceName
    kind: str | None
    label: str | None
    asked: bool                       # nobody has answered, and the caller is the one who can
    recorded: Recorded | None
    kinds: list[dict]
    words: dict[str, str]
    notes: dict[str, str]
    rule_set: dict | None
    profile_differs: bool | None      # None: no compliance profile has been saved
    sample: dict | None
    sample_files: dict | None          # files to try an import with, where this kind has its own
    practice: dict | None
    can_change: bool
    says: str


class BoundaryPart(BaseModel):
    id: str
    kind: str
    kind_words: str
    label: str
    state: str
    state_words: str
    note: str | None
    systems: list[dict]
    revision: int
    recorded: Recorded
    history: list[dict]
    says: str


class BoundaryPage(BaseModel):
    workspace: WorkspaceName
    parts: list[BoundaryPart]
    assets: dict[str, dict]           # system id -> the part it is in, where that part is not in scope
    states: list[dict]
    kinds: list[dict]
    can_change: bool
    says: str


class AssessmentPage(BaseModel):
    workspace: WorkspaceName
    incident: dict
    applies: bool
    factors: list[dict]
    weights: list[dict]
    readings: list[dict]
    reading: str | None
    reading_words: str | None
    kept_in: str | None
    disclosures: list[dict]
    revision: int
    recorded: Recorded | None
    history: list[dict]
    can_record: bool
    says: str


# --- the service ------------------------------------------------------------------------------------------------

class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    @property
    def store(self):
        return self.inv.store

    def _name(self, tenant) -> WorkspaceName:
        return WorkspaceName(id=tenant.id, label=tenant.label, synthetic=tenant.synthetic)

    # -- what kind of organisation this is --

    def _sample(self, kind: str) -> dict | None:
        tenant = self.store.tenant(KINDS[kind]["sample"])
        if tenant is None:
            return None
        return {"workspace": tenant.id, "label": tenant.label,
                "sign_ins": [{"key": p.key, "title": ROLE_TITLES.get(p.role or "", p.label or p.key),
                              "person": p.person, "role": p.role} for p in tenant.principals if p.role]}

    @staticmethod
    def _files(kind: str) -> dict | None:
        """Where the sample files written for this kind are. Only a small business has its own so far."""
        if kind != "small_business":
            return None
        from .. import industry_fixture
        return {"folder": industry_fixture.SAMPLE_FOLDER, "names": sorted(industry_fixture.sample_files()),
                "says": (f"Two sample files that look like a small studio are in the {industry_fixture.SAMPLE_FOLDER} "
                         "folder of the repository: studio-devices.csv (25 computers with everyday tools on them) "
                         "and studio-staff-roster.csv (the 25 people who use them). Everything in them is invented. "
                         "Choose them below to try an import, or choose files of your own.")}

    def _rule_set(self, tenant_id: str, kind: str) -> dict | None:
        pack_id = KINDS[kind]["rule_set"]
        if pack_id is None:
            return None
        live = ob.active(self.store, tenant_id, pack_id)
        return {"id": pack_id, "title": ob.CATALOGUE[pack_id]["title"],
                "state": "switched_on" if live else "not_switched_on", "version": live["version"] if live else None,
                "says": ("An example rule set written for this kind of organisation. It is a synthetic example and "
                         "not legal advice. " + ("Counsel switched it on, naming who approved it."
                                                 if live else "It is not switched on. Only counsel can switch it "
                                                              "on, after checking it, and the answer here does "
                                                              "not do it."))}

    def _practice(self, tenant_id: str, kind: str | None) -> dict | None:
        loaded = practice_of(self.store, tenant_id)
        if loaded is None:
            return None
        differs = kind is not None and kind != loaded["kind"]
        says = (f"This workspace holds practice data: the invented systems of {loaded['label']}, "
                f"{article(loaded['kind'])}. A command on this computer loaded them on {iso(loaded['at'])[:10]}. "
                "They are not your organisation's systems.")
        if differs:
            says += (f" You said this is {article(kind)}, so the practice systems do not match it. To see your own, "
                     "start again in an empty workspace.")
        return {"kind": loaded["kind"], "label": loaded["label"], "at": iso(loaded["at"]), "differs": differs,
                "says": says}

    def organisation_get(self, ctx: AuthContext) -> OrganisationPage:
        view = self.inv.view(ctx)
        tenant = view.tenant
        kind = kind_of(self.store, tenant.id)
        said = [e for e in self.store.events(tenant.id, "setting_set") if e.subject == "org_kind"]
        can_change = ctx.allows("settings.manage") and not tenant.synthetic
        entity = ob.profile(self.store, tenant.id)["entity"]
        return OrganisationPage(
            workspace=self._name(tenant), kind=kind, label=KINDS[kind]["label"] if kind else None,
            asked=kind is None and can_change,
            recorded=self.ws.ext("base").recorded(tenant.id, said[-1]) if said and kind else None,
            kinds=[{"kind": key, "label": k["label"], "about": k["about"]} for key, k in KINDS.items()],
            words=WORDS[kind] if kind else dict(_GENERAL), notes=NOTES.get(kind, {}) if kind else {},
            rule_set=self._rule_set(tenant.id, kind) if kind else None,
            profile_differs=None if entity is None or kind is None else KINDS[kind]["entity"] != entity,
            sample=self._sample(kind) if kind and not tenant.synthetic else None,
            sample_files=self._files(kind) if kind and not tenant.synthetic else None,
            practice=self._practice(tenant.id, kind), can_change=can_change,
            says=("What kind of organisation this workspace belongs to, as the person who set it up said. It picks "
                  "the words used here, the example rule set that is pointed at and the sample to look at. It "
                  "switches nothing on, and it is not the compliance profile."))

    # -- what this workspace covers --

    def _parts(self, tenant_id: str) -> dict[str, dict]:
        base = self.ws.ext("base")
        parts: dict[str, dict] = {}
        for event in self.store.events(tenant_id, "boundary_stated"):
            p = event.payload
            row = parts.setdefault(event.subject, {"id": event.subject, "history": [], "revision": 0})
            recorded = base.recorded(tenant_id, event)
            row.update(kind=p["kind"], label=p["label"], state=p["state"], note=p["note"], asset_ids=p["asset_ids"],
                       recorded=recorded)
            row["revision"] += 1
            row["history"].append({"revision": row["revision"], "state": p["state"],
                                   "state_words": STATES[p["state"]][0], "recorded": recorded.model_dump(mode="json")})
        return parts

    def outside(self, tenant_id: str) -> dict[str, dict]:
        """Per system: the part it sits in that a named person stated is not assessed here. Read by the verdict."""
        out: dict[str, dict] = {}
        for row in self._parts(tenant_id).values():
            if row["state"] == "in_scope":
                continue
            words = STATES[row["state"]][0]
            for asset_id in row["asset_ids"]:
                out.setdefault(asset_id, {"part": row["label"], "state": row["state"], "words": words,
                                          "says": f"{words}: it is inside \"{row['label']}\""})
        return out

    def boundary_get(self, ctx: AuthContext) -> BoundaryPage:
        self.inv.require(ctx, "inventory.read")
        view = self.inv.view(ctx)
        tenant = view.tenant
        agents = {a.id: a for a in view.agents()}
        parts, assets = [], {}
        placed = self.ws.ext("inventory")
        for row in self._parts(tenant.id).values():
            # The systems the statement lists, and the ones a person or the systems list put in a line of this name.
            inside = dict.fromkeys(row["asset_ids"])
            inside.update(dict.fromkeys(a.id for a in placed.placed_in(view, row["kind"], row["label"])))
            systems = [{"id": a.id, "key": a.key, "name": a.display_name or a.key}
                       for a in (agents.get(i) for i in inside) if a is not None]
            words, says = STATES[row["state"]]
            parts.append(BoundaryPart(
                id=row["id"], kind=row["kind"], kind_words=PART_KINDS[row["kind"]], label=row["label"],
                state=row["state"], state_words=words, note=row["note"], systems=systems, revision=row["revision"],
                recorded=row["recorded"], history=row["history"], says=says))
            if row["state"] != "in_scope":
                for system in systems:
                    assets[system["id"]] = {"part": row["label"], "state": row["state"],
                                            "says": f"{words}: it is inside \"{row['label']}\". {says}"}
        parts.sort(key=lambda p: (p.kind, p.state != "in_scope", p.label.casefold()))
        out = [p.label for p in parts if p.state != "in_scope"]
        return BoundaryPage(
            workspace=self._name(tenant), parts=parts, assets=assets,
            states=[{"state": key, "words": words, "says": says} for key, (words, says) in STATES.items()],
            kinds=[{"kind": key, "words": words} for key, words in PART_KINDS.items()],
            can_change=ctx.allows("boundary.manage") and not tenant.synthetic,
            says=("Nobody has stated what this workspace covers. Until somebody does, treat anything not listed in "
                  "the inventory as not assessed." if not parts else
                  "What this workspace covers, as a named person stated it. " +
                  (f"Not assessed: {', '.join(out)}. A part that is not assessed is never counted as clear."
                   if out else "Every part listed is in scope.")))

    def boundary_save(self, ctx: AuthContext, kind: str, label: str, state: str, note: str | None = None,
                      asset_ids: list | None = None) -> BoundaryPage:
        self.inv.require(ctx, "boundary.manage")
        view = self.inv.view(ctx)
        if kind not in PART_KINDS:
            raise InvalidRequest(f"kind must be one of: {', '.join(PART_KINDS)}.")
        if state not in STATES:
            raise InvalidRequest(f"state must be one of: {', '.join(STATES)}. There is no state that says a part is "
                                 "clear.")
        name = self.ws.typed_text(label, "label", 80)
        wanted = list(dict.fromkeys(asset_ids or []))
        if len(wanted) > 50:
            raise InvalidRequest("At most 50 systems in one part.")
        for asset_id in wanted:
            self.ws._agent(view, asset_id)                       # noqa: SLF001  (missing and foreign look the same)
        state_part(self.store, view.tenant.id, ctx.principal, self.inv.clock(), kind, name, state,
                   self.ws.typed_text(note, "note", 300, required=False), wanted)
        return self.boundary_get(ctx)

    # -- a risk assessment on a healthcare incident --

    def _incident(self, view, incident_id) -> dict:
        from ..clocks import incidents

        inc = incidents(self.store, view.tenant.id).get(incident_id) if valid_id(incident_id, "inc") else None
        if inc is None:
            raise NotFound()
        return inc

    def _recorded(self, tenant_id: str, incident_id: str) -> list:
        return [e for e in self.store.events(tenant_id, "assessment_recorded") if e.subject == incident_id]

    def assessment_get(self, ctx: AuthContext, incident_id: str) -> AssessmentPage:
        self.inv.require(ctx, "incidents.read")
        view = self.inv.view(ctx)
        tenant = view.tenant
        inc = self._incident(view, incident_id)
        applies = self._healthcare(inc)
        base = self.ws.ext("base")
        made = self._recorded(tenant.id, incident_id)
        last = made[-1].payload if made else None
        found = {f["factor"]: f for f in last["factors"]} if last else {}
        return AssessmentPage(
            workspace=self._name(tenant),
            incident={"id": inc["id"], "number": inc["number"], "title": inc["title"], "pack": inc["pack"]},
            applies=applies,
            factors=[{"factor": key, "asks": asks, "finding": found.get(key, {}).get("finding"),
                      "weight": found.get(key, {}).get("weight"),
                      "weight_words": WEIGHTS.get(found.get(key, {}).get("weight"))}
                     for key, asks in FACTORS.items()] if applies else [],
            weights=[{"weight": key, "words": words} for key, words in WEIGHTS.items()],
            readings=[{"reading": key, "words": words} for key, words in READINGS.items()],
            reading=last["reading"] if last else None, reading_words=READINGS[last["reading"]] if last else None,
            kept_in=last["kept_in"] if last else None, disclosures=last["disclosures"] if last else [],
            revision=len(made), recorded=base.recorded(tenant.id, made[-1]) if made else None,
            history=[{"revision": n + 1, "reading_words": READINGS[e.payload["reading"]],
                      "recorded": base.recorded(tenant.id, e).model_dump(mode="json")} for n, e in enumerate(made)],
            can_record=applies and ctx.allows("incidents.manage") and not tenant.synthetic,
            says=ASSESSMENT_SAYS if applies else
            "A risk assessment with these four factors belongs to an incident opened under a healthcare rule set. "
            + ("This incident was opened under another one." if inc["pack"] else "This incident has no rule set."))

    @staticmethod
    def _healthcare(inc: dict) -> bool:
        """A plain incident has no rule set at all, and so is under no healthcare one."""
        return bool(inc["pack"]) and ob.CATALOGUE[inc["pack"]]["entity"] == "provider"

    def assessment_record(self, ctx: AuthContext, incident_id: str, expected_revision: int, factors: list,
                          reading: str, kept_in: str, disclosures: list | None = None) -> AssessmentPage:
        self.inv.require(ctx, "incidents.manage")
        view = self.inv.view(ctx)
        inc = self._incident(view, incident_id)
        if not self._healthcare(inc):
            raise CaseRefused("not_this_kind", "A risk assessment with these four factors belongs to an incident "
                                               "opened under a healthcare rule set.")
        if expected_revision != len(self._recorded(view.tenant.id, incident_id)):
            raise StaleRevision()
        rows = factors if isinstance(factors, list) else []
        if [r.get("factor") if isinstance(r, dict) else None for r in rows] != list(FACTORS):
            raise InvalidRequest(f"Give all four factors, in this order: {', '.join(FACTORS)}. Each is "
                                 "{factor, finding, weight}.")
        kept = []
        for row in rows:
            if set(row) != {"factor", "finding", "weight"} or row["weight"] not in WEIGHTS:
                raise InvalidRequest(f"Each factor is {{factor, finding, weight}}, with a weight among: "
                                     f"{', '.join(WEIGHTS)}.")
            kept.append({"factor": row["factor"], "weight": row["weight"],
                         "finding": self.ws.typed_text(row["finding"], "finding", 300)})
        if reading not in READINGS:
            raise InvalidRequest(f"reading must be one of: {', '.join(READINGS)}.")
        listed = []
        for row in disclosures or []:
            if not isinstance(row, dict) or set(row) != {"to", "on", "purpose", "people"} \
                    or isinstance(row["people"], bool) or not isinstance(row["people"], int) or row["people"] < 0:
                raise InvalidRequest("Each disclosure is {to, on, purpose, people}: who received it, the date, what "
                                     "for, and a whole number of people. No names of people are kept.")
            try:
                day = date.fromisoformat(row["on"]).isoformat() if isinstance(row["on"], str) else None
            except ValueError:
                day = None
            if day is None:
                raise InvalidRequest("A disclosure's date is a day such as 2026-12-14.")
            listed.append({"to": self.ws.typed_text(row["to"], "to", 120), "on": day,
                           "purpose": self.ws.typed_text(row["purpose"], "purpose", 160), "people": row["people"]})
        self.store.append_event(view.tenant.id, "assessment_recorded", subject=incident_id, actor=ctx.principal,
                                at=self.inv.clock(), payload={
                                    "factors": kept, "reading": reading, "disclosures": listed,
                                    "kept_in": self.ws.typed_text(kept_in, "kept_in", 160)})
        return self.assessment_get(ctx, incident_id)


def _call(name: str):
    return lambda service, ctx, **a: getattr(service.workspace.ext(NAME), name)(ctx, **a)


OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="organisation_get", path="/v1/organisation", permission=None,
        title="Show what kind of organisation this workspace is",
        description="What the person who set the workspace up said it is, with the words that kind uses, the example "
                    "rule set written for it (and whether counsel has switched it on) and the sample to look at. "
                    "Says so where practice data was loaded. The answer switches nothing on.",
        call=_call("organisation_get")),
    Operation(
        name="boundary_get", path="/v1/boundary", permission="inventory.read",
        title="Show what this workspace covers",
        description="Lines of business and zones as a named person stated them: in scope, left out by choice, or "
                    "not assessed because no source is connected. A part that is not assessed is never shown as "
                    "clear.",
        call=_call("boundary_get")),
    Operation(
        name="boundary_save", path="/v1/boundary", permission="boundary.manage", method="POST",
        title="State whether a part of the organisation is in scope",
        description="Record, in this workspace's own log, that a line of business or a zone is in scope, left out by "
                    "choice or has no source connected, with the systems that sit in it. Saying it again makes a "
                    "new revision. It reads nothing, connects nothing and changes no other system.",
        call=_call("boundary_save"),
        params=(Param("kind", "line or zone.", required=True, max_length=10),
                Param("label", "What the part is called, such as Claims or Control room.", required=True, max_length=80),
                Param("state", "in_scope, out_by_choice or no_source.", required=True, max_length=20),
                Param("note", "Why, in a sentence.", max_length=300),
                Param("asset_ids", "The systems that sit in this part.", type="strings", maximum=50))),
    Operation(
        name="assessment_get", path="/v1/incidents/{incident_id}/assessment", permission="incidents.read",
        title="Show the risk assessment recorded on a healthcare incident",
        description="The four factors a person wrote down, that person's own report, where the full assessment is "
                    "kept, the disclosures listed (numbers of people only) and every earlier revision. Not a legal "
                    "conclusion.",
        call=_call("assessment_get"),
        params=(Param("incident_id", "The incident.", required=True, in_path=True, max_length=64),)),
    Operation(
        name="assessment_record", path="/v1/incidents/{incident_id}/assessment", permission="incidents.manage",
        method="POST", title="Record the risk assessment of a healthcare incident",
        description="Write down the four factors, your own report of them and where the full assessment is kept, in "
                    "this workspace's own log. Each recording is a new revision and the earlier ones are kept. "
                    "DeputyGuard weighs nothing, concludes nothing and notifies nobody.",
        call=_call("assessment_record"), feature="compliance",
        params=(Param("incident_id", "The incident.", required=True, in_path=True, max_length=64),
                Param("expected_revision", "The revision you read.", type="integer", required=True, minimum=0),
                Param("factors", "The four factors, each {factor, finding, weight}.", type="list", required=True,
                      maximum=4),
                Param("reading", "not_concluded, low_probability or not_low.", required=True, max_length=20),
                Param("kept_in", "Where the full assessment is kept.", required=True, max_length=160),
                Param("disclosures", "Disclosures to account for, each {to, on, purpose, people}.", type="list",
                      maximum=20))),
)
