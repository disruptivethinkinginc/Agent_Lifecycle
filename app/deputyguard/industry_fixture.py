"""Four more sample workspaces, one for each kind of organisation the persona study brought.

Every organisation, person, system, vendor and incident here is invented for this prototype. None is taken from
a real company or from any planning document.

* ``studio``   Wren & Tamsin Studio: a design studio of 25 people on the Free plan. A chat assistant, a meeting
  note taker and a writing assistant on its computers, and three small automations somebody set up.
* ``adviser``  Calloway Birch Advisers: an investment adviser of about 40 people. Note takers and email assistants run by service
  providers, client information going into some of them, and one provider incident with two separate clocks.
* ``clinic``   Fernhollow Clinics: an outpatient clinic group of about 60 people. A referral assistant run by a vendor, one incident
  from its discovery to a risk assessment a privacy officer recorded, with federal and state example clocks.
* ``utility``  Stonereach Electric: a small electric utility of about 60 people. Corporate assistants in scope, and a control-room
  summarizer inside an operational-technology boundary that this workspace is deliberately not given.

Each is read-only, like every sample workspace: no sample sign-in holds a permission that writes. Each is loaded
through the ordinary import path, and its casework is written as the same workspace events a person's work
would leave. The rule sets they use are the synthetic examples of :mod:`deputyguard.obligations`: not legal
advice, and nothing here is a legal conclusion.

``practice`` loads the sources of one of these (or of the insurer) into an operator's own, empty workspace. It is
a server-side function: no REST route and no MCP tool reaches it. It loads what the workspace said it is, and
refuses to guess.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime

from . import obligations as ob
from . import smb_fixture
from . import synthetic as syn
from .domain import TenantConfig, parse_timestamp
from .ingest import import_run

DAY = syn.DAY
ENV = smb_fixture.ENV
T_ENROL = "2026-12-07T09:00:00Z"      # the register as last exported
T_EXPORT = "2026-12-28T07:00:00Z"
READ = ("inventory.read", "evidence.read")
PRACTICE_KINDS = {"small_business": "studio", "adviser": "adviser", "healthcare": "clinic", "utility": "utility"}

_FIRST = ("Ada", "Bram", "Cleo", "Dev", "Esme", "Finn", "Greta", "Hugo", "Isla", "Jonah", "Kira", "Leo", "Mara",
          "Nico", "Oona", "Pavel", "Quinn", "Rhea", "Sol", "Tove")
_LAST = ("Ashby", "Bellweather", "Corrin", "Dunmore", "Elwood", "Fairlie", "Garrow", "Hartnell", "Inskip", "Jarrow",
         "Kettering", "Lowick", "Merrow", "Norcott", "Oxley")


def _roster(prefix: str, count: int, named: dict[int, tuple[str, str]], teams: tuple[str, ...]) -> list[tuple]:
    """(staff identifier, name, team) for ``count`` invented people. The named ones own or run something."""
    out = []
    for n in range(1, count + 1):
        # Unique while count is under len(_FIRST) * len(_LAST): no two invented people share a name by accident.
        name, team = named.get(n) or (f"{_FIRST[n % len(_FIRST)]} {_LAST[(n // len(_FIRST)) % len(_LAST)]}",
                                      teams[n % len(teams)])
        out.append((f"{prefix}-{n:03d}", name, team))
    return out


def _system(key: str, name: str, kind: str, owner: int, purpose: str, *, risk: str = "medium",
            account: str | None = None, reads: tuple[str, ...] = (), writes: tuple[str, ...] = (),
            sends: str | None = None, lifecycle: str = "active", ai: bool = True, deployed: bool = True) -> dict:
    return {"key": key, "name": name, "kind": kind, "owner": owner, "purpose": purpose, "risk": risk,
            "account": account or f"svc-{key.lower()}", "reads": reads, "writes": writes, "sends": sends,
            "lifecycle": lifecycle, "ai": ai, "deployed": deployed}


def _deployment(system: dict) -> dict:
    return smb_fixture.runtime("agent" if system["kind"] == "agent" else "workflow", f"rt-{system['key'].lower()}")


def _vendor(key: str) -> dict:
    return syn.ref("vendor.service", key, instance="vendors", environment=ENV)


# --- the four estates ---------------------------------------------------------------------------------------------

STUDIO = {
    "id": "studio", "label": "Wren & Tamsin Studio (sample workspace)", "edition": "Free", "prefix": "S",
    "scopes": ("register", "devices", "roster"), "staff": 25, "device_code": "WT",
    "teams": ("Design", "Projects", "Interiors", "Studio management"),
    "named": {1: ("Imogen Wren", "Partners"), 2: ("Tamsin Adeyemi", "Partners"), 3: ("Mina Okonjo", "Studio management"),
              4: ("Rafe Castellan", "Projects")},
    "signins": (("it", "Office manager who looks after IT (studio sample, read only)", (), "Mina Okonjo (sample person)",
                 "technician"),),
    "actors": (("fixture-it", "it"),),
    "systems": (
        _system("ST-01", "Meeting notes to project folders", "automation", 4,
                "Files each meeting's notes in the project's folder", risk="low", ai=False, deployed=False),
        _system("ST-02", "Enquiry inbox auto-reply", "automation", 3, "Answers new enquiries with the studio's hours",
                risk="low", ai=False, deployed=False),
        _system("ST-03", "Fee proposal drafting helper", "agent", 1, "Drafts a first fee proposal from a past one",
                deployed=False),
    ),
    "stores": {}, "vendors": {},
    # product, publisher, version, the computers it is on
    "software": (("ChatGPT", "OpenAI", "1.2026.330", range(1, 10)), ("Otter.ai", "Otter.ai Inc.", "3.4", range(3, 7)),
                 ("Grammarly", "Grammarly Inc.", "1.2.130", range(8, 14)),
                 ("Microsoft 365 Copilot", "Microsoft Corporation", "16.0", range(1, 6))),
    "approved": ("chatgpt-desktop",), "approver": 3,
}

ADVISER = {
    "id": "adviser", "label": "Calloway Birch Advisers (sample workspace)", "edition": "Professional", "prefix": "A",
    "scopes": ("register", "devices", "roster", "platform", "grants", "runtime"), "staff": 42, "device_code": "CB",
    "teams": ("Advisers", "Client service", "Operations", "Compliance", "Research"),
    "named": {1: ("Rosalind Achebe", "Compliance"), 2: ("Teodor Lindgren", "Operations"), 3: ("Marguerite Oyelowo", "Advisers"),
              4: ("Callum Ferreira", "Client service"), 5: ("Sunita Halloran", "Advisers")},
    "signins": (
        ("it", "Outsourced IT (adviser sample, read only)", (), "Teodor Lindgren (sample person)", "technician"),
        ("cco", "Compliance officer (adviser sample, read only)", ("compliance.read", "incidents.read"),
         "Rosalind Achebe (sample person)", "compliance"),
        ("counsel", "Outside counsel (adviser sample, read only)", ("compliance.read", "matters.read", "incidents.read"),
         "Bernard Okafor-Lee (sample person)", "legal")),
    "actors": (("fixture-it", "it"), ("fixture-compliance", "cco"), ("fixture-counsel", "counsel")),
    "systems": (
        _system("AD-01", "Meeting Note Taker", "agent", 3,
                "Records and summarises client meetings. Run by a service provider. Client information goes in.",
                risk="high", reads=("recordings",), writes=("notes",), sends="notewell"),
        _system("AD-02", "Client Email Drafting Assistant", "agent", 4,
                "Drafts replies to clients for an adviser to review. Run by a service provider. Client information "
                "goes in.", risk="high", reads=("mailbox",), sends="draftline"),
        _system("AD-03", "Client Summary Assistant", "agent", 5,
                "Prepares a one-page summary before a review meeting. Client information goes in.", risk="high",
                account="svc-client-automation", reads=("crm", "notes")),
        _system("AD-04", "CRM Data Entry Helper", "automation", 4,
                "Copies meeting outcomes into the client record. Client information goes in.",
                account="svc-client-automation", reads=("notes",), writes=("crm",)),
        _system("AD-05", "Portfolio Commentary Drafter", "agent", 5,
                "Drafts quarterly commentary from published market data. No client information goes in.",
                reads=("research",)),
        _system("AD-06", "Marketing Review Checker", "automation", 1,
                "Checks draft marketing against the firm's own wording rules. No client information goes in.",
                risk="low", reads=("marketing",), ai=False),
    ),
    "stores": {"recordings": ("Client meeting recordings", "restricted"), "notes": ("Client meeting notes", "confidential"),
               "mailbox": ("Adviser mailboxes (delegated access)", "confidential"),
               "crm": ("Client records", "restricted"), "research": ("Published market data", "internal"),
               "marketing": ("Marketing drafts", "internal")},
    "vendors": {"notewell": "Notewell (service provider, invented)", "draftline": "Draftline (service provider, invented)"},
    "software": (("Otter.ai", "Otter.ai Inc.", "3.4", range(1, 13)), ("Microsoft 365 Copilot", "Microsoft Corporation", "16.0", range(8, 24)),
                 ("ChatGPT", "OpenAI", "1.2026.330", range(18, 24))),
    "approved": ("m365-copilot",),
}

CLINIC = {
    "id": "clinic", "label": "Fernhollow Clinics (sample workspace)", "edition": "Professional", "prefix": "C",
    "scopes": ("register", "devices", "roster", "platform", "grants", "runtime"), "staff": 64, "device_code": "FH",
    "teams": ("Clinical operations", "Front desk", "Billing", "Nursing", "Privacy office", "IT"),
    "named": {1: ("Odalys Brennan", "Privacy office"), 2: ("Kwame Stendahl", "IT"), 3: ("Dr. Liesel Amara", "Clinical operations"),
              4: ("Petra Voss-Nakamura", "Billing"), 5: ("Ines Calder", "Privacy office"), 6: ("Bao Trinh", "Front desk")},
    "signins": (
        ("it", "IT operator (clinic sample, read only)", (), "Kwame Stendahl (sample person)", "technician"),
        ("privacy", "Privacy officer (clinic sample, read only)", ("compliance.read", "incidents.read"),
         "Odalys Brennan (sample person)", "privacy"),
        ("counsel", "Privacy counsel (clinic sample, read only)", ("compliance.read", "matters.read", "incidents.read"),
         "Hollis Marchetti (sample person)", "legal"),
        ("records", "Records manager (clinic sample, read only)", (), "Ines Calder (sample person)", "records")),
    "actors": (("fixture-it", "it"), ("fixture-privacy", "privacy"), ("fixture-counsel", "counsel"),
               ("fixture-records", "records")),
    "systems": (
        _system("CL-01", "Referral Assistant", "agent", 3,
                "Routes incoming referrals to the right clinic. Run by a vendor. Patient information goes in.",
                risk="high", reads=("referrals",), writes=("schedule",), sends="carebridge"),
        _system("CL-02", "Visit Note Scribe", "agent", 3,
                "Drafts a visit note for the clinician to correct and sign. Patient information goes in.", risk="high",
                reads=("visits",), writes=("drafts",), sends="scribewell"),
        _system("CL-03", "Appointment Reminder Sender", "automation", 6,
                "Sends appointment reminders by text. Patient names and times go in.", reads=("schedule",), ai=False),
        _system("CL-04", "Billing Code Suggester", "agent", 4,
                "Suggests billing codes for a coder to accept or change. Patient information goes in.", risk="high",
                account="svc-revenue", reads=("drafts",)),
        _system("CL-05", "Claim Status Checker", "automation", 4, "Checks the status of submitted claims each night.",
                account="svc-revenue", reads=("claims",), ai=False),
        _system("CL-06", "Patient Message Drafting Assistant", "agent", 6,
                "Proposed: drafts replies to portal messages for staff to review.", lifecycle="proposed", deployed=False),
    ),
    "stores": {"referrals": ("Incoming referrals", "restricted"), "schedule": ("Appointment schedule", "confidential"),
               "visits": ("Visit recordings", "restricted"), "drafts": ("Draft visit notes", "restricted"),
               "claims": ("Submitted claims", "confidential")},
    "vendors": {"carebridge": "Carebridge Referrals (vendor, invented)", "scribewell": "Scribewell (vendor, invented)"},
    "software": (("Microsoft 365 Copilot", "Microsoft Corporation", "16.0", range(1, 17)), ("ChatGPT", "OpenAI", "1.2026.330", range(18, 24))),
    "approved": ("m365-copilot",),
}

UTILITY = {
    "id": "utility", "label": "Stonereach Electric (sample workspace)", "edition": "Professional", "prefix": "U",
    "scopes": ("register", "devices", "roster", "platform", "grants", "runtime"), "staff": 58, "device_code": "SR",
    "teams": ("Corporate services", "Customer service", "Field operations", "System operations", "Finance", "IT"),
    "named": {1: ("Thaddeus Okoro", "IT"), 2: ("Marisol Engstrom", "System operations"), 3: ("Gideon Farrow-Adebayo", "Finance"),
              4: ("Leonie Varga", "Customer service"), 5: ("Anselm Whitlock", "Field operations"), 6: ("Noor Kessler", "IT")},
    "signins": (
        ("it", "IT operator (utility sample, read only)", (), "Noor Kessler (sample person)", "technician"),
        ("sec", "Security lead (utility sample, read only)", ("incidents.read",), "Thaddeus Okoro (sample person)", "security"),
        ("audit", "Internal audit (utility sample, read only)", ("compliance.read", "incidents.read"),
         "Greer Halvorsen (sample person)", "auditor"),
        ("cco", "Compliance lead (utility sample, read only)", ("compliance.read", "incidents.read"),
         "Marisol Engstrom (sample person)", "compliance")),
    "actors": (("fixture-it", "it"), ("fixture-security", "sec"), ("fixture-auditor", "audit"),
               ("fixture-compliance", "cco")),
    "more_people": ({"key": "fixture-counsel", "name": "Outside counsel (sample person)", "role": "legal"},),
    "systems": (
        _system("UT-01", "Invoice Assistant", "agent", 3, "Reads supplier invoices and drafts ledger entries.",
                reads=("invoices",)),
        _system("UT-02", "Outage Notice Drafter", "agent", 4, "Drafts customer notices for a planned outage.",
                reads=("outages",), sends="mailhouse"),
        _system("UT-03", "Operations Support Assistant", "agent", 2,
                "Summarises maintenance notes for the operations team. Some notes carry protected system information.",
                risk="high", reads=("maintenance",)),
        _system("UT-04", "Vegetation Photo Sorter", "automation", 5, "Sorts line-clearance photos by span.",
                reads=("photos",)),
        _system("UT-05", "Control Room Log Summarizer", "agent", 2,
                "Summarises control room shift logs. It runs inside the control centre.", risk="high",
                deployed=False),
    ),
    "stores": {"invoices": ("Supplier invoices", "confidential"), "outages": ("Planned outage schedule", "internal"),
               "maintenance": ("Maintenance summaries", "restricted"), "photos": ("Line-clearance photos", "internal")},
    "vendors": {"mailhouse": "Postwell Mailhouse (vendor, invented)"},
    "software": (("Microsoft 365 Copilot", "Microsoft Corporation", "16.0", range(1, 19)), ("GitHub Copilot", "GitHub", "1.270.0", range(20, 24))),
    "approved": ("m365-copilot",),
    "boundaries": ({"key": "operational-technology", "label": "Control centre and substations (operational technology)",
                    "owner": "System operations"},),
}

ESTATES = {spec["id"]: spec for spec in (STUDIO, ADVISER, CLINIC, UTILITY)}
SAMPLE_KINDS = {"studio": "small_business", "adviser": "adviser", "clinic": "healthcare", "utility": "utility"}


# --- layout and sources -------------------------------------------------------------------------------------------

SAMPLE_FOLDER = "samples/studio"


def sample_files() -> dict[str, str]:
    """Two small exports a studio of about 25 people could produce, for an operator who said "small business".

    They are the studio sample's own computers and people, with the column headings the other sample files use and
    the day each was exported. Twenty-five computers fit the Free plan. The teams are a studio's and the tools are
    the everyday ones: a chat assistant, a meeting note taker, a writing aid, an office assistant and a chat app.
    """
    spec, day, code = STUDIO, T_EXPORT[:10], STUDIO["device_code"]
    people = _roster(spec["prefix"], spec["staff"], spec["named"], spec["teams"])
    team = {n + 1: row[2] for n, row in enumerate(people)}
    software = (*spec["software"], ("Slack", "Slack Technologies", "4.0", range(14, 26)))
    devices = [("Device ID", "Application", "Publisher", "Version", "Department", "Status", "Report date")]
    devices += [(f"{code}-{n:03d}", product, publisher, version, team[n], "reporting", day)
                for product, publisher, version, numbers in software for n in numbers]
    roster = [("Employee ID", "Name", "Status", "Department", "Last day", "Report date")]
    roster += [(ref, name, "active", group, "", day) for ref, name, group in people]

    def text(rows: list[tuple]) -> str:
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows(rows)
        return out.getvalue()

    return {"studio-devices.csv": text(devices), "studio-staff-roster.csv": text(roster)}


def _scopes(keys: tuple[str, ...]) -> list[dict]:
    by_key = {scope["key"]: scope for scope in smb_fixture.workspace_scopes()}
    return [by_key[key] for key in keys]


def tenant(spec: dict) -> dict:
    short = {"studio": "studio", "adviser": "adv", "clinic": "clinic", "utility": "util"}[spec["id"]]
    return syn.tenant(
        spec["id"], label=spec["label"], environments=[ENV], scopes=_scopes(spec["scopes"]), edition=spec["edition"],
        principals=[syn.principal(f"{short}-{key}", [*READ, *extra], label=who, person=person, role=role)
                    for key, who, extra, person, role in spec["signins"]],
        people=[*({"key": actor, "name": person, "role": role}
                  for actor, short_key in spec["actors"] for key, _, _, person, role in spec["signins"] if key == short_key),
                *spec.get("more_people", ())],
        boundaries=[{"key": "unmanaged", "label": "Personal and unmanaged devices", "owner": "IT"},
                    *spec.get("boundaries", ())])


def tenants() -> list[dict]:
    return [tenant(spec) for spec in ESTATES.values()]


def runs(spec: dict, at: str = T_EXPORT) -> list[dict]:
    """The estate as the exports a firm of that kind could produce, through the ordinary import path."""
    people = _roster(spec["prefix"], spec["staff"], spec["named"], spec["teams"])
    by_number = {n + 1: row for n, row in enumerate(people)}
    code = spec["device_code"]
    software = [{"device_id": f"{code}-{n:03d}", "product": product, "publisher": publisher, "version": version,
                 "team": by_number[n][2], "device_status": "reporting"}
                for product, publisher, version, numbers in spec["software"] for n in numbers]
    devices = [{"device_id": f"{code}-{n:03d}", "team": by_number[n][2], "device_status": "reporting"}
               for n in range(1, min(spec["staff"], 25) + 1)]
    register, platform, grants, signals = [], [], [], []
    seen: set[str] = set()
    for system in spec["systems"]:
        owner_id, owner_name, _ = by_number[system["owner"]]
        register.append(syn.agent_declared(
            f"reg-1:{system['key']}", T_ENROL, system["key"], system["name"], asset_type=system["kind"],
            approval="unreviewed" if system["lifecycle"] == "proposed" else "approved", risk_class=system["risk"],
            purpose=system["purpose"], business_owner=owner_name, business_owner_ref=owner_id,
            lifecycle=system["lifecycle"]))
        if not system["deployed"]:
            continue
        deployment, account = _deployment(system), smb_fixture.identity(system["account"])
        register.append(syn.deployment_mapped(f"reg-1:map:{system['key']}", T_ENROL, deployment, system["key"],
                                              revision_label="r1"))
        platform += [syn.seen("plat-1", at, deployment, display_name=system["name"], state="on"),
                     syn.relation(f"plat-1:runs-as:{system['key']}", at, deployment, "RUNS_AS", account)]
        if system["account"] not in seen:
            seen.add(system["account"])
            grants.append(syn.seen("grants-1", at, account, "service_principal", display_name=system["account"]))
        for verb, keys in (("READS", system["reads"]), ("WRITES", system["writes"])):
            for key in keys:
                name, classification = spec["stores"][key]
                if key not in seen:
                    seen.add(key)
                    grants.append(syn.seen("grants-1", at, smb_fixture.folder(f"fs-{key}"), "store",
                                           display_name=name, classification=classification))
                grants.append(syn.relation(f"grants-1:{verb.lower()}:{system['key']}:{key}", at, deployment, verb,
                                           smb_fixture.folder(f"fs-{key}"), grant_ref=f"grant-{system['key']}-{key}",
                                           rights=["read" if verb == "READS" else "write"]))
        if system["sends"]:
            vendor = _vendor(system["sends"])
            if system["sends"] not in seen:
                seen.add(system["sends"])
                grants.append(syn.seen("grants-1", at, vendor, "external_party",
                                       display_name=spec["vendors"][system["sends"]]))
            grants.append(syn.relation(f"grants-1:sends:{system['key']}", at, deployment, "SENDS_TO", vendor,
                                       grant_ref=f"grant-{system['key']}-out", rights=["send"]))
        if system["ai"]:
            signals.append(syn.usage_signal(f"rt-1:{system['key']}:inference", "2026-12-27T15:00:00Z", deployment,
                                            "attributed_inference"))
    register += [syn.product_reviewed(f"reg-1:approve:{key}", T_ENROL, key, "approved",
                                      decided_by=by_number[spec.get("approver", 2)][1])
                 for key in spec["approved"]]
    made = {
        "roster": syn.run("roster-1", "roster", at, [
            syn.person_listed(f"roster-1:{ref}", at, ref, name, team=team) for ref, name, team in people]),
        "register": syn.run("reg-1", "register", T_ENROL, register),
        "devices": syn.run("devices-1", "devices", at, smb_fixture.device_rows("devices-1", at, software, devices)),
        "platform": syn.run("plat-1", "platform", at, platform),
        "grants": syn.run("grants-1", "grants", at, grants),
        "runtime": syn.run("rt-1", "runtime", at, signals),
    }
    return [made[key] for key in ("roster", "register", "devices", "platform", "grants", "runtime") if key in spec["scopes"]]


# --- casework: what each sample's people recorded before today ----------------------------------------------------

def _casework(store, spec: dict, received: datetime) -> None:
    """What each sample's people recorded before today: the same workspace events their work would leave.

    Written straight to the log, with the due times worked out by the same functions the service uses, so that
    seeding four samples costs one view each. Supplied fixture facts, all of them, and no legal conclusion.
    """
    from . import clocks
    from .authz import AuthContext
    from .domain import iso, make_id
    from .ext import industry
    from .service import InventoryService

    tenant_id = spec["id"]
    if tenant_id == "studio":
        return                                   # a small studio has no compliance casework
    service = InventoryService(store, clock=lambda: received, cursor_key=b"industry-sample-fixture-key-0000")
    reader = AuthContext(tenant_id=tenant_id, principal="fixture", client="fixture", environments=frozenset(),
                         all_environments=True, permissions=frozenset({"inventory.read", "evidence.read"}))
    view, an = service.workspace._open(reader)               # noqa: SLF001
    people = {person.display_name: {"id": person.id, "name": person.display_name}
              for person in an.people_by_ref.values()}
    systems = {a.key: a.id for a in view.agents()}
    named = [name for _, (name, _) in sorted(spec["named"].items())]
    lead = "fixture-privacy" if tenant_id == "clinic" else "fixture-compliance"
    entity, zone, places, pack, version = {
        "adviser": ("adviser", "America/New_York", ["US-MA"], "adviser-example", "2026.1"),
        "clinic": ("provider", "America/Denver", ["US-CO", "US-NM"], "clinic-example", "2026.2"),
        "utility": ("utility", "America/Boise", ["US-ID"], "utility-example", "2026.1")}[tenant_id]

    def log(kind: str, actor: str, stamp: str, subject: str | None = None, **payload) -> None:
        store.append_event(tenant_id, kind, actor=actor, at=min(parse_timestamp(stamp), received), subject=subject,
                           payload=payload)

    def decide(key: str, decision: str, activity: str, basis: str, stamp: str = "2026-10-19T16:00:00Z") -> str:
        row = make_id("apd", tenant_id, systems[key], pack)
        log("applicability_decided", lead, stamp, row, asset_id=systems[key], pack=pack, decision=decision,
            activity=activity, basis=basis, decided_for=None)
        return row

    def incident(number: str, title: str, event: str, stamp: str, reason: str, facts: list[tuple[str, str, str]],
                 counts: dict) -> str:
        incident_id = make_id("inc", tenant_id, number)
        log("incident_opened", lead, stamp, incident_id, number=number, title=title, pack=pack, event=event, zone=zone)
        known = {}
        for fact, at_local, source in facts:
            moment = clocks.instant(at_local, zone)
            known[fact] = {"fact": fact, "at": at_local, "zone": zone, "utc": iso(moment),
                           "local": clocks.local(moment, zone), "precision": "minute", "confirmed": True,
                           "source": source, "recorded_by": lead, "calculation": 1}
        counted = clocks.population(counts["in_scope"], counts.get("exclusions"), counts.get("attributable"), None,
                                    counts.get("by_state"))
        live = ob.active(store, tenant_id, pack)
        log("incident_recorded", lead, stamp, incident_id, reason=reason, facts=known, event=event,
            population=counted, pack_version=live["version"],
            clocks=clocks.calculate(live, ob.CATALOGUE[pack]["events"], event, known, counted, zone))
        return incident_id

    log("profile_saved", lead, "2026-10-12T16:00:00Z", entity=entity, zone=zone, jurisdictions=sorted(places),
        responsible_official=people[named[0]])
    log("pack_activated", "fixture-counsel", "2026-10-12T16:30:00Z", pack, pack=pack, version=version,
        approver=people[named[0]], owner=people[named[1]])

    if tenant_id == "adviser":
        decide("AD-01", "applies", "client_records", "Client meetings are recorded and summarised by a service provider")
        decide("AD-02", "applies", "client_records", "Drafts are written from client email")
        decide("AD-06", "does_not_apply", "general_office", "Marketing drafts only: no client information goes in")
        opened = incident(
            "INC-0001", "Note taker provider: access to recordings (synthetic)", "unauthorized_access",
            "2026-12-21T21:00:00Z", "The provider's notice and the firm's own review",
            [("provider_aware", "2026-12-21T09:10:00-05:00", "Provider's notice"),
             ("institution_aware", "2026-12-21T14:40:00-05:00", "Compliance log")],
            {"in_scope": 64, "attributable": 5,
             "exclusions": [{"count": 14, "evidence": "Recordings made after the provider closed the access"}]})
        log("calculation_reviewed", "fixture-counsel", "2026-12-22T15:00:00Z", opened, calculation=1,
            outcome="confirmed", note=None)
    elif tenant_id == "clinic":
        decide("CL-01", "applies", "patient_information", "Referrals carry patient information to a vendor")
        decide("CL-02", "applies", "patient_information", "Visit recordings and draft notes are patient information")
        opened = incident(
            "INC-0001", "Referral assistant: an unapproved destination (synthetic)", "breach", "2026-12-18T22:00:00Z",
            "Discovery, the vendor's notice and the first counts",
            [("discovered", "2026-12-18T11:20:00-07:00", "Privacy office log"),
             ("provider_aware", "2026-12-16T15:00:00-07:00", "Vendor's notice")],
            {"in_scope": 212, "exclusions": [{"count": 30, "evidence": "Referrals the vendor's log shows were never opened"}],
             "by_state": [{"state": "US-CO", "count": 130}, {"state": "US-NM", "count": 52}]})
        log("calculation_reviewed", "fixture-counsel", "2026-12-19T16:00:00Z", opened, calculation=1,
            outcome="confirmed", note=None)
        log("assessment_recorded", lead, "2026-12-22T17:00:00Z", opened, reading="not_concluded",
            kept_in="Privacy office case file PO-2026-031 (synthetic)",
            factors=[
                {"factor": "information", "weight": "higher",
                 "finding": "Names, dates of birth and the reason for referral. No account numbers."},
                {"factor": "recipient", "weight": "lower",
                 "finding": "A second vendor under contract with the first, bound by the same terms."},
                {"factor": "acquired", "weight": "not_known",
                 "finding": "The vendor's log shows 182 referrals delivered. Whether anyone opened them is not known."},
                {"factor": "mitigation", "weight": "lower",
                 "finding": "The destination was removed on 16 December and the vendor says the copies were deleted. "
                            "No report from the vendor's own system yet."}],
            disclosures=[{"to": "The vendor's subcontractor", "on": "2026-12-14",
                          "purpose": "Referral routing, not approved", "people": 182}])
    else:
        row = decide("UT-01", "does_not_apply", "finance",
                     "No documented connection to the operational environment: network diagram ND-14 (synthetic)")
        log("applicability_reviewed", "fixture-auditor", "2026-10-21T16:00:00Z", row, outcome="agree", note=None,
            official=people[named[0]])
        decide("UT-03", "applies", "protected_information",
               "Maintenance summaries are marked as protected system information")
        at = parse_timestamp("2026-10-20T16:00:00Z")
        industry.state_part(store, tenant_id, "fixture-security", at, "zone", "Corporate IT", "in_scope",
                            "Lists and exports from the corporate network are given to this workspace",
                            [systems[key] for key in ("UT-01", "UT-02", "UT-03", "UT-04")])
        industry.state_part(store, tenant_id, "fixture-security", at, "zone",
                            "Control centre and substations (operational technology)", "out_by_choice",
                            "Nothing is read from the control centre. Only approved evidence references leave it.",
                            [systems["UT-05"]])
    service.workspace.notify.dispatch(tenant_id)


def seed(store, received_at: datetime | str) -> None:
    """Build the four samples. Called once when the demo is seeded, after the samples that were there before."""
    received = parse_timestamp(received_at) if isinstance(received_at, str) else received_at
    for spec in ESTATES.values():
        store.put_tenant(tenant(spec))
        for envelope in runs(spec):
            import_run(store, spec["id"], envelope, received_at=received)
        if not store.events(spec["id"], "profile_saved"):
            _casework(store, spec, received)


# --- practice data for an operator's own workspace ---------------------------------------------------------------

def practice(store, tenant_id: str, at: datetime, kind: str | None = None) -> str:
    """Load practice sources that match what the workspace said it is. Returns the kind that was loaded.

    A server-side function: no REST route and no MCP tool reaches it. It records no profile, no rule set, no
    incident and no statement of scope: those are for the workspace's own people.
    """
    from . import regulated_fixture
    from .ext import industry

    base = store.tenant(tenant_id)
    if base is None or base.synthetic:
        raise ValueError("not an operator workspace")
    said = industry.kind_of(store, tenant_id)
    if kind is not None and kind not in industry.KINDS:
        raise ValueError(f"kind must be one of: {', '.join(k for k in industry.KINDS if k in PRACTICE_KINDS or k == 'insurer')}")
    if kind is None and said is None:
        raise ValueError("nobody has said what kind of organisation this workspace is. Answer the question on its "
                         "Today screen first, or name the kind here: practice <workspace-id> <kind>")
    wanted = kind or said
    if said is not None and wanted != said:
        raise ValueError(f"this workspace says it is {industry.article(said)}. Practice data for "
                         f"{industry.article(wanted)} would not be its own. Nothing was loaded")
    if wanted == "insurer":
        regulated_fixture.seed_workspace(store, tenant_id, at)
        return wanted
    if wanted not in PRACTICE_KINDS:
        raise ValueError(f"there is no practice data for {industry.article(wanted)} in this build")
    if store.observations(tenant_id):
        raise ValueError("this workspace already holds imported records. The practice sources are loaded into an "
                         "empty workspace, so that nothing of its own is replaced")
    spec = ESTATES[PRACTICE_KINDS[wanted]]
    layout = TenantConfig.model_validate(tenant(spec))
    have = {scope.key for scope in base.scopes}
    store.put_tenant(base.model_copy(update={
        "scopes": (*base.scopes, *(scope for scope in layout.scopes if scope.key not in have)),
        "boundaries": layout.boundaries,
        "environments": tuple(sorted(set(base.environments) | set(layout.environments)))}))
    for envelope in runs(spec):
        import_run(store, tenant_id, envelope, received_at=at)
    store.append_event(tenant_id, "practice_loaded", actor="fixture", at=at,
                       payload={"kind": wanted, "label": spec["label"].replace(" (sample workspace)", "")})
    return wanted
