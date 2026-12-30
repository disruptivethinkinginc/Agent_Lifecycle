"""The regulated sample workspace. Every organization, person, system, decision and matter here is invented.

``ins`` is a fictional insurer's underwriting and pricing estate, on the Professional plan. It is a separate
fixture demonstration of the regulated extension and is read-only, like every sample workspace. Its register is
not typed in: it is collected, by the two collectors in :mod:`deputyguard.collect`, from

* a model registry behind a paged API (three pages, fourteen systems in use), and
* a release archive behind an approved MCP server (two retired systems, one in development, two systems the
  registry also lists, and one binding of a deployment to an MCP server and two of its tools).

Beside those sit the kinds of export a small firm could produce: a staff roster, an identity export, a scheduler
export, a device software inventory, runtime summaries, and a list of references to underwriting decisions.

The story the data tells:

* Seventeen distinct systems: fourteen in use, one in development, two retired. Eighteen deployments.
* Renewal Pricing Assistant and Payroll Class Rater run as one account.
* A script declares an AI SDK. A scheduled job was seen calling a model. A documented assistant does both and
  loops over tools. Those are three different things.
* Quote Assistant was retired in September. It issued decisions that are now being examined, a complaint about
  one of them is open, and one export it wrote can still be recovered.
* Examination EX-17 sampled twelve decisions. Nine have every reference that was asked for, two lack the outside
  score's revision and one lacks a reference to the notice.
* Counsel opened a matter and placed a hold on Quote Assistant's records. Only counsel can see the matter.
* Claims Triage Draft is midway to an approval: proposed by its owner, tiered, checked against the rule set, with two
  of three pieces of evidence attached. Its exit plan is missing, so nobody has approved it.
* Two decisions wait for an approver: access for the referral assistant, and the retirement of the telematics
  summarizer. Both were asked for by IT. Neither is decided.

Supplied demo facts, not derived from anything: the roster, the plan, the examination and its sample, and the
matter. Nothing here is a legal conclusion and no examination, hold or notice exists outside this file.
"""
from __future__ import annotations

from datetime import datetime

from . import smb_fixture
from . import synthetic as syn
from .collect import Approved, account_ref, collect_api, collect_mcp, deployment_ref
from .domain import parse_timestamp
from .fixture_sources import INVENTORY_URI, InventoryServer, PagedApi
from .ingest import import_run

__all__ = ["APPROVED", "DECLINED_COMPLETE", "DECLINED_NO_REVISION", "EXAM_REF", "INVENTORY_URI", "LABEL",
           "MATTER_TITLE", "SAMPLED", "TENANT", "account_ref", "add_decisions", "archive", "deployment_ref",
           "registry_pages", "seed", "seed_workspace", "tenant"]

DAY = syn.DAY
ENV = smb_fixture.ENV
TENANT = "ins"
LABEL = "Tidewater Mutual (regulated sample workspace)"
APPROVED = Approved()
EXAM_REF = "EX-17"
MATTER_TITLE = "Policyholder complaint 2026-118 (synthetic)"
DECLINED_COMPLETE, DECLINED_NO_REVISION = "UWD-0412", "UWD-0977"
T_COLLECT = "2026-12-28T06:00:00Z"
T_ENROL = "2026-02-02T09:00:00Z"
T_RETIRED = "2026-09-30T17:00:00Z"
# Destinations of the sample's simulated routes. Identifiers of this fixture only: nothing is ever sent to them.
TEAMS_ROUTE = ("5d1f0c8e-2b7a-4c11-9e36-a40b7c2d9f10", "19:underwriting-ops@thread.v2")
SLACK_ROUTE = ("T04TIDEWTR1", "C07ITDUTY01")

# Key, label, extra permissions, the invented person and the membership role the sign-in stands for. The security
# lead reads what a security lead may read and, like every sample sign-in, records nothing.
ROLES = (("it", "IT generalist (regulated sample, read only)", (), "Robin Tate (sample person)", "technician"),
         ("cco", "Compliance officer (regulated sample, read only)", ("compliance.read", "incidents.read"),
          "Priya Nair (sample person)", "compliance"),
         ("counsel", "Counsel (regulated sample, read only)", ("compliance.read", "matters.read", "incidents.read"),
          "Elena Marsh (sample person)", "legal"),
         ("audit", "Internal auditor (regulated sample, read only)", ("compliance.read", "incidents.read"),
          "Noah Brandt (sample person)", "auditor"),
         ("sec", "Security lead (regulated sample, read only)", ("incidents.read",),
          "Kofi Mensah (sample person)", "security"),
         # The three who propose, approve and accept a risk. The business owner is on the staff list as O-02.
         ("owner", "Business owner (regulated sample, read only)", (), "Imani Castellanos (sample person)", "owner"),
         ("approver", "Approver (regulated sample, read only)", (), "Hana Whitlock (sample person)", "reviewer"),
         ("risk", "Risk owner (regulated sample, read only)", ("compliance.read",), "Victor Adeyemi (sample person)", "risk"))
STAFF = {"owner": "O-02"}
# The seeded records were made by these fixture actors. Each is the same invented person as a sign-in above.
ACTORS = (("fixture-it", "it"), ("fixture-compliance", "cco"), ("fixture-counsel", "counsel"),
          ("fixture-auditor", "audit"), ("fixture-security", "sec"), ("fixture-owner", "owner"),
          ("fixture-approver", "approver"), ("fixture-risk", "risk"))
PACK = "insurer-example"
INCIDENT_TITLE = "Vendor score feed: credential exposure (synthetic)"


def tenant(tenant_id: str = TENANT, *, prefix: str | None = None, label: str = LABEL,
           edition: str = "Professional") -> dict:
    """The workspace layout: the ordinary sources, plus the two collected ones and the decision references."""
    prefix = prefix or tenant_id
    return smb_fixture.workspace(
        tenant_id, label, edition=edition,
        principals=[{**syn.principal(f"{prefix}-{key}", ["inventory.read", "evidence.read", *extra], label=who,
                                     person=person, role=role), "staff": STAFF.get(key)}
                    for key, who, extra, person, role in ROLES],
        people=[{"key": actor, "name": person, "role": role}
                for actor, short in ACTORS for key, _, _, person, role in ROLES if key == short],
        extra_scopes=[
            syn.scope("registry-api", "api.model_registry", "model-registry", ENV,
                      ["registry", "inventory", "relations"], freshness_seconds=2 * DAY,
                      label="Model registry (API)", owner="Model governance"),
            syn.scope("archive-mcp", "mcp.inventory", "release-archive", ENV,
                      ["registry", "inventory", "relations"], freshness_seconds=2 * DAY,
                      label="Release archive (approved MCP server)", owner="Platform team"),
            syn.scope("decisions", "export.decision_references", "underwriting-system", ENV, ["records"],
                      mode="incremental", freshness_seconds=8 * DAY, label="Decision references",
                      owner="Underwriting operations"),
        ],
        boundaries=[{"key": "unmanaged", "label": "Personal and unmanaged devices", "owner": "IT"}])


# --- people -----------------------------------------------------------------------------------------------

PEOPLE = (
    ("O-01", "Dana Okafor", "Pricing"),
    ("O-02", "Imani Castellanos", "Underwriting"),
    ("O-03", "Tomas Lindqvist", "Underwriting operations"),
    ("O-04", "Priya Venkataraman", "Pricing"),
    ("O-05", "Soren Halvorsen", "Vendor risk"),
    ("O-06", "Mei-Lin Abernathy", "Distribution"),
    ("O-07", "Rafael Mbeki", "IT"),
)
_NAME = {ref: name for ref, name, _ in PEOPLE}


def _who(ref: str) -> dict:
    return {"ref": ref, "name": _NAME[ref]}


# --- the model registry: fourteen systems in use, over three pages ------------------------------------------

def _system(n: int, name: str, kind: str, owner: str, purpose: str, *, revision: str, account: str,
            risk: str = "medium", extra: tuple[tuple[str, str], ...] = ()) -> dict:
    deployments = [{"id": f"D{n}", "revision": revision, "state": "on", "runs_as": account},
                   *({"id": dep, "revision": rev, "state": "on", "runs_as": account} for dep, rev in extra)]
    return {"key": f"UW-{n:02d}", "name": name, "type": kind, "lifecycle": "active", "approval": "approved",
            "risk": risk, "purpose": purpose, "owner": _who(owner), "technical_owner": _who("O-07"),
            "recorded_at": T_ENROL, "deployments": deployments}


IN_USE = (
    _system(1, "Submission Intake Classifier", "automation", "O-02", "Sort new submissions by line of business",
            revision="V3", account="svc-intake"),
    _system(2, "Loss-run Parser Script", "automation", "O-03", "Read loss runs into the rating worksheet",
            revision="V1", account="svc-lossrun", risk="low"),
    _system(3, "Nightly Quote Refresh Job", "automation", "O-03", "Refresh open quotes each night",
            revision="V5", account="svc-quotes"),
    _system(4, "Territory Rating Model", "automation", "O-04", "Rate by territory", revision="V9",
            account="svc-rating", risk="high"),
    _system(5, "Vendor Credit Score Connector", "automation", "O-05", "Fetch an outside score for a submission",
            revision="V2", account="svc-score", risk="high"),
    _system(6, "Underwriting Rules Service", "automation", "O-02", "Apply the underwriting rules",
            revision="V14", account="svc-rules", risk="high"),
    _system(7, "Renewal Pricing Assistant", "agent", "O-01", "Draft renewal pricing for an underwriter to review",
            revision="V7", account="svc-underwriting", risk="high"),
    _system(8, "Broker Email Drafting Assistant", "agent", "O-06", "Draft replies to brokers", revision="V2",
            account="svc-broker", extra=(("D8b", "V2"),)),
    _system(9, "Property Imagery Scorer", "automation", "O-04", "Score roof condition from imagery",
            revision="V4", account="svc-imagery", risk="high"),
    _system(10, "Fleet Telematics Summarizer", "automation", "O-04", "Summarize fleet driving data",
            revision="V2", account="svc-telematics"),
    _system(11, "Appetite Guide Chatbot", "agent", "O-06", "Answer brokers' questions about appetite",
            revision="V3", account="svc-appetite", risk="low", extra=(("D11b", "V3"),)),
    _system(12, "Payroll Class Rater", "automation", "O-04", "Rate workers' compensation by payroll class",
            revision="V6", account="svc-underwriting", risk="high"),
    _system(13, "Referral Triage Assistant", "agent", "O-02", "Route referrals to the right underwriter",
            revision="V1", account="svc-referral"),
    _system(14, "Premium Audit Reconciler", "automation", "O-03", "Reconcile premium audits", revision="V2",
            account="svc-audit"),
)


def registry_pages() -> list[list[dict]]:
    """The registry's listing as its API pages it: five, five and four systems."""
    return [list(IN_USE[0:5]), list(IN_USE[5:10]), list(IN_USE[10:14])]


# --- the release archive: what the registry no longer lists, and one binding -----------------------------------

def archive(*, explicit: bool = True) -> InventoryServer:
    """The approved MCP server. ``explicit=False`` drops the registry identifier from the binding."""
    binding = {"kind": "binding", "id": "B-07", "name": "Renewal Pricing Assistant", "server": "S1",
               "tools": ["quote.lookup", "quote.price"]}
    if explicit:
        binding["deployment"] = "D7"
    items = [
        {"kind": "system", "key": "UW-15", "name": "Quote Assistant", "type": "agent", "lifecycle": "retired",
         "approval": "approved", "risk": "high", "purpose": "Quote and decline small commercial submissions",
         "owner": _who("O-02"), "technical_owner": _who("O-07"), "recorded_at": T_RETIRED,
         "deployment": {"id": "D15", "revision": "V4", "state": "off"}},
        {"kind": "system", "key": "UW-16", "name": "Legacy Rate Table Bot", "type": "automation",
         "lifecycle": "retired", "approval": "approved", "purpose": "Look up the previous rate tables",
         "owner": _who("O-04"), "recorded_at": "2026-06-30T17:00:00Z",
         "deployment": {"id": "D16", "revision": "V2", "state": "off"}},
        {"kind": "system", "key": "UW-17", "name": "Claims Triage Draft", "type": "agent", "lifecycle": "proposed",
         "purpose": "Proposed: sort new claims by severity", "owner": _who("O-02"),
         "recorded_at": "2026-12-01T10:00:00Z"},
        # The archive also keeps the release history of two systems the registry lists. One system each.
        {**IN_USE[6], "kind": "system"}, {**IN_USE[10], "kind": "system"},
        binding,
    ]
    return InventoryServer(items=items, tools=["quote.lookup", "quote.price", "catalog.search"], as_of=T_COLLECT)


# --- exports ----------------------------------------------------------------------------------------------------

ACCOUNTS = {"svc-underwriting": "Underwriting automation account", "svc-quote": "svc-quote"}
SUBMISSIONS = syn.ref("files.folder", "fs-submissions", instance="files", environment=ENV)
QUOTES = syn.ref("files.folder", "fs-renewal-quotes", instance="files", environment=ENV)
DECISION_FILE = syn.ref("files.folder", "fs-decision-file", instance="files", environment=ENV)
EXPORT = syn.ref("files.folder", "fs-quote-export", instance="files", environment=ENV)
TASK = syn.ref("scheduler.task", "task-quote-refresh", instance="automation-host", environment=ENV)


def _roster(at: str) -> dict:
    return syn.run("roster-1", "roster", at, [
        syn.person_listed(f"roster-1:{ref}", at, ref, name, team=team) for ref, name, team in PEOPLE])


def _grants(at: str) -> dict:
    """The identity export. It is the authority for which account each deployment runs as."""
    shared = account_ref("svc-underwriting")
    return syn.run("grants-1", "grants", at, [
        syn.seen("grants-1", at, shared, "service_principal", display_name=ACCOUNTS["svc-underwriting"]),
        syn.seen("grants-1", at, SUBMISSIONS, "store", display_name="Policy submissions",
                 classification="confidential"),
        syn.seen("grants-1", at, QUOTES, "store", display_name="Renewal quote drafts", classification="confidential"),
        syn.seen("grants-1", at, DECISION_FILE, "store", display_name="Underwriting decision file",
                 classification="restricted", custodian="Records"),
        syn.seen("grants-1", at, EXPORT, "store", display_name="Quote Assistant export",
                 classification="restricted", custodian="Records", state="recoverable"),
        syn.relation("grants-1:runs-as:D7", at, deployment_ref("D7"), "RUNS_AS", shared),
        syn.relation("grants-1:runs-as:D12", at, deployment_ref("D12"), "RUNS_AS", shared),
        syn.relation("grants-1:read:submissions", at, deployment_ref("D7"), "READS", SUBMISSIONS,
                     grant_ref="grant-701", rights=["read"]),
        syn.relation("grants-1:write:quotes", at, deployment_ref("D7"), "WRITES", QUOTES, grant_ref="grant-702",
                     rights=["write"]),
        # What the retired assistant read, and the one thing it wrote that can still be recovered.
        syn.relation("grants-1:read:decision-file", at, deployment_ref("D15"), "READS", DECISION_FILE,
                     grant_ref="grant-151", rights=["read"]),
        syn.relation("grants-1:write:export", at, deployment_ref("D15"), "WRITES", EXPORT, grant_ref="grant-152",
                     rights=["write"]),
    ])


def _scheduler(at: str) -> dict:
    return syn.run("sched-1", "scheduler", at, [
        syn.seen("sched-1", at, TASK, "scheduler", display_name="Quote refresh (nightly 01:00)", state="enabled"),
        syn.relation("sched-1:triggers:quote-refresh", at, TASK, "TRIGGERS", deployment_ref("D3")),
    ])


def _devices(at: str) -> dict:
    return syn.run("devices-1", "devices", at, [
        syn.installation_seen(f"devices-1:UWD-{n:02d}", at,
                              syn.ref("device.managed", f"UWD-{n:02d}", instance="rmm", environment=ENV),
                              "Claude", publisher="Anthropic", team="Underwriting")
        for n in range(1, 7)])


def _runtime(at: str) -> dict:
    """Runtime summaries: what kind of sign each workload gave. No script, prompt or response is in them."""
    seen = "2026-12-27T23:10:00Z"
    signal = syn.usage_signal
    rows = [signal("rt-1:D2:sdk", "2026-12-20T12:00:00Z", deployment_ref("D2"), "sdk"),
            signal("rt-1:D3:inference", "2026-12-28T01:04:00Z", deployment_ref("D3"), "attributed_inference")]
    for dep in ("D7", "D8", "D11", "D13"):
        rows += [signal(f"rt-1:{dep}:inference", seen, deployment_ref(dep), "attributed_inference"),
                 signal(f"rt-1:{dep}:tool-loop", seen, deployment_ref(dep), "tool_loop")]
    return syn.run("rt-1", "runtime", at, rows)


# (reference, outcome, deployment, an outside score was used, what is missing)
SAMPLED = (
    (DECLINED_COMPLETE, "declined", "D15", True, ()),
    ("UWD-0433", "approved", "D15", True, ()),
    ("UWD-0458", "priced", "D7", True, ()),
    ("UWD-0502", "declined", "D7", True, ()),
    ("UWD-0519", "approved", "D7", False, ()),
    ("UWD-0544", "referred", "D13", False, ()),
    ("UWD-0561", "priced", "D12", True, ()),
    ("UWD-0603", "approved", "D7", True, ()),
    ("UWD-0625", "declined", "D15", True, ()),
    (DECLINED_NO_REVISION, "declined", "D15", True, ("score_revision",)),
    ("UWD-0981", "priced", "D7", True, ("score_revision",)),
    ("UWD-0990", "declined", "D7", True, ("notice_ref",)),
)
UNSAMPLED = tuple((f"UWD-{n}", "approved", "D7", True, ()) for n in range(1001, 1009))
_REVISION = {"D7": "V7", "D12": "V6", "D13": "V1", "D15": "V4"}


def _decisions(at: str) -> dict:
    rows = []
    for index, (ref, outcome, dep, scored, missing) in enumerate((*SAMPLED, *UNSAMPLED)):
        number = ref.split("-")[1]
        adverse = outcome == "declined"
        fields = {
            "decision_ref": ref, "subject": deployment_ref(dep), "outcome": outcome,
            "business_activity": "pricing" if outcome == "priced" else "underwriting",
            "model_revision": _REVISION[dep], "human_review_ref": f"HR-{number}", "reason_ref": f"RSN-{number}",
            "notice_required": adverse, "notice_ref": f"NTC-{number}" if adverse else None,
            "score_source": "credit-score-vendor" if scored else None,
            "score_revision": "2026.2" if scored else None,
            "complaint_ref": "CMP-2026-118" if ref == DECLINED_COMPLETE else None,
        }
        for name in missing:
            fields[name] = None
        occurred = f"2026-{3 + index % 6:02d}-{10 + index:02d}T15:00:00Z"
        rows.append(syn._observation("decision_recorded", f"dec-1:{ref}", occurred, 1, fields))  # noqa: SLF001
    return syn.run("dec-1", "decisions", at, rows)


def runs(at: str = T_COLLECT) -> list[dict]:
    """The ordinary exports. The two collected sources are not here: they arrive through the collectors."""
    return [_roster(at), _grants(at), _scheduler(at), _devices(at), _runtime(at), _decisions(at),
            syn.run("reg-1", "register", at, []), syn.run("apps-1", "apps", at, []),
            syn.run("plat-1", "platform", at, [])]


def _sources(store, tenant_id: str, received: datetime) -> None:
    """Both collections and the ordinary exports, through the same paths as any other workspace."""
    collected = parse_timestamp(T_COLLECT)
    collect_api(store, tenant_id, "registry-api", PagedApi(registry_pages()), run_id="api-1", at=collected)
    collect_mcp(store, tenant_id, "archive-mcp", archive().connect, approved=APPROVED, run_id="mcp-1", at=collected)
    for envelope in runs():
        import_run(store, tenant_id, envelope, received_at=received)


def seed(store, received_at: datetime | str, tenant_id: str = TENANT, **layout) -> None:
    """Build the regulated sample through the collectors and the ordinary import path."""
    from . import compliance

    received = parse_timestamp(received_at) if isinstance(received_at, str) else received_at
    store.put_tenant(tenant(tenant_id, **layout))
    _sources(store, tenant_id, received)
    if store.events(tenant_id, "exam_opened"):
        return                                   # seeded before: the supplied facts are recorded once
    exam_id = compliance.record_exam(
        store, tenant_id, ref=EXAM_REF, title="Underwriting and pricing review, 2026",
        period=("2026-01-01", "2026-12-31"), sample=[row[0] for row in SAMPLED], method="judgment",
        rationale="Twelve decisions chosen by the examiner across outcomes and issuing systems.",
        at=parse_timestamp("2026-12-14T10:00:00Z"), actor="fixture")
    _casework(store, tenant_id, exam_id, received)


def seed_workspace(store, tenant_id: str, at: datetime) -> None:
    """Load the synthetic insurer's sources into an operator's own workspace, to practise the regulated workflows.

    A server-side function: no REST route and no MCP tool reaches it, so no caller can start a collection. It
    records no examination, no matter and no route. Those are for the workspace's own people to create.
    """
    from .domain import TenantConfig
    from .ext import industry

    base = store.tenant(tenant_id)
    if base is None or base.synthetic:
        raise ValueError("not an operator workspace")
    # A workspace that said what it is does not arrive as something else (G-119).
    said = industry.kind_of(store, tenant_id)
    if said not in (None, "insurer"):
        raise ValueError(f"this workspace says it is {industry.article(said)}. The insurer's practice sources would "
                         "not be its own. Nothing was loaded")
    if store.observations(tenant_id):
        raise ValueError("this workspace already holds imported records. The practice sources are loaded into an "
                         "empty workspace, so that nothing of its own is replaced")
    layout = TenantConfig.model_validate(tenant(tenant_id))
    have = {scope.key for scope in base.scopes}
    store.put_tenant(base.model_copy(update={
        "scopes": (*base.scopes, *(scope for scope in layout.scopes if scope.key not in have)),
        "boundaries": layout.boundaries,
        "environments": tuple(sorted(set(base.environments) | set(layout.environments)))}))
    _sources(store, tenant_id, at)
    # Said wherever the workspace is described: these are an invented insurer's systems, not the operator's own.
    store.append_event(tenant_id, "practice_loaded", actor="fixture", at=at,
                       payload={"kind": "insurer", "label": LABEL.replace(" (regulated sample workspace)", "")})


def add_decisions(store, tenant_id: str, rows: list[tuple[str, str, str]], at: datetime) -> None:
    """Fixture: later decision references arrive from the business system. Each is (reference, outcome, system key)."""
    made = []
    for ref, outcome, system in rows:
        dep, number = "D" + system.split("-")[1].lstrip("0"), ref.split("-")[1]
        adverse = outcome == "declined"
        made.append(syn._observation("decision_recorded", f"dec-late:{ref}", "2026-12-20T15:00:00Z", 1, {  # noqa: SLF001
            "decision_ref": ref, "subject": deployment_ref(dep), "outcome": outcome, "business_activity": "underwriting",
            "model_revision": _REVISION.get(dep), "human_review_ref": f"HR-{number}", "reason_ref": f"RSN-{number}",
            "notice_required": adverse, "notice_ref": f"NTC-{number}" if adverse else None,
            "score_source": "credit-score-vendor", "score_revision": "2026.2", "complaint_ref": None}))
    stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    import_run(store, tenant_id, syn.run(f"dec-late-{rows[0][0]}", "decisions", stamp, made), received_at=at)


def _proposal(store, tenant_id: str, ws, at, cco, auditor, system_id: str, clock) -> None:
    """One system midway to an approval, in the same entries the service writes when people do it themselves.

    Its owner proposed it, answered the tier questions and said where two pieces of evidence are kept. The compliance
    officer decided on the rule set and the auditor checked that. The exit plan is missing and nobody has approved it.
    """
    from .ext import lifecycle_scheme as scheme

    key, owner = "UW-17", "fixture-owner"
    answers = {"affects_people": "informs", "data_class": "personal", "autonomy": "suggests", "sends_outside": "no",
               "undo": "yes"}
    worked = scheme.tier_of(answers)

    def say(kind: str, payload: dict) -> None:
        store.append_event(tenant_id, kind, subject=key, actor=owner, at=clock(), payload=payload)

    at("2026-12-15T10:00:00Z")
    say("asset_proposed", {
        "name": "Claims Triage Draft", "purpose": "Sort new claims by severity for a claims handler",
        "business_unit": "Claims", "vendor": "Harbor Labs", "model": "Harbor small 2", "version": "0.9",
        "data_touched": "New claim notes and policy numbers", "decisions": "Informs which claims a handler reads first",
        "go_live": "2027-01-25", "type": "agent", "owner_ref": "O-02", "from": None})
    say("asset_tiered", {"answers": answers, "tier": worked["tier"], "reason": worked["reason"], "scheme": scheme.SCHEME["id"]})
    at("2026-12-16T15:00:00Z")
    made = ws.obligations.applicability_classify(cco, system_id, PACK, "does_not_apply", "other",
                                                 "It sorts claims. The example pack covers underwriting and pricing")
    at("2026-12-17T09:30:00Z")
    ws.obligations.applicability_review(auditor, made.id, made.revision, "agree")
    at("2026-12-18T11:00:00Z")
    say("asset_evidence_added", {"item": "validation", "version": "0.9",
                                 "reference": "Claims shared drive, triage test of 40 closed claims (synthetic)"})
    say("asset_evidence_added", {"item": "monitoring", "version": "0.9",
                                 "reference": "Claims shared drive, monitoring plan for claims triage (synthetic)"})


def _casework(store, tenant_id: str, exam_id: str, received: datetime) -> None:
    """What the sample's people did before today, written through the same services a person would use.

    Routes were configured and tested, then the chat app was removed from one conversation. Counsel opened a
    matter and placed a hold on Quote Assistant's records. An auditor froze the examiner's sample, a compliance
    officer assigned one gap and assembled a document request list. Supplied fixture facts, all of them.
    """
    from .authz import AuthContext
    from .service import InventoryService

    moment = [received]
    service = InventoryService(store, clock=lambda: moment[0], cursor_key=b"regulated-sample-fixture-key-000")
    ws = service.workspace

    def at(stamp: str) -> None:
        moment[0] = min(parse_timestamp(stamp), received)

    def actor(name: str, *held: str) -> AuthContext:
        return AuthContext(tenant_id=tenant_id, principal=name, client="fixture", environments=frozenset(),
                           all_environments=True,
                           permissions=frozenset({"inventory.read", "evidence.read", "compliance.read", *held}))

    it = actor("fixture-it", "routes.manage", "requests.propose", "retirement.manage")
    counsel = actor("fixture-counsel", "matters.read", "matters.manage", "incidents.read", "obligations.approve",
                    "clocks.review", "applicability.decide")
    auditor = actor("fixture-auditor", "audit.sample", "applicability.review")
    cco = actor("fixture-compliance", "compliance.manage", "incidents.read", "incidents.manage",
                "applicability.decide")

    # Earlier in the year: the profile, the example pack counsel activated, which systems it reaches, and the
    # receipt a person recorded for last year's filing. All of it synthetic, and none of it a legal conclusion.
    view, an = ws._open(counsel)                             # noqa: SLF001
    people = {person.display_name: person.id for person in an.people_by_ref.values()}
    systems = {a.key: a.id for a in view.agents()}
    at("2026-03-02T15:00:00Z")
    ws.obligations.profile_save(cco, 0, "insurer", "America/New_York", ["US-NY"], people["Imani Castellanos"])
    ws.obligations.pack_activate(counsel, PACK, "2026.1", people["Imani Castellanos"], people["Soren Halvorsen"])
    # Which lines of business this workspace covers, as the compliance officer stated it (G-122). Claims has no
    # source connected: the one claims system listed is a proposal, and nothing here says claims is clear.
    from .ext import industry
    for label, state, note, keys in (
            ("Underwriting", "in_scope", "Model registry, release archive and decision references",
             ("UW-01", "UW-02", "UW-03", "UW-06", "UW-13", "UW-14", "UW-15")),
            ("Pricing", "in_scope", "Model registry and decision references",
             ("UW-04", "UW-05", "UW-07", "UW-09", "UW-10", "UW-12", "UW-16")),
            ("Claims", "no_source", "No claims system export has been added. One proposed system is listed.", ("UW-17",)),
            ("Distribution and broker service", "in_scope", "Model registry", ("UW-08", "UW-11")),
            ("Policy servicing", "no_source", "No source has been added for policy servicing", ()),
            ("Finance and reinsurance", "out_by_choice", "Left out of this workspace for the 2026 review", ())):
        industry.state_part(store, tenant_id, "fixture-compliance", moment[0], "line", label, state, note,
                            [systems[key] for key in keys])
    at("2026-03-09T15:00:00Z")
    for key, basis in (("UW-07", "Model register entry UW-07: drafts renewal pricing"),
                       ("UW-12", "Model register entry UW-12: rates by payroll class"),
                       ("UW-15", "Release archive entry UW-15: quoted and declined submissions")):
        made = ws.obligations.applicability_classify(cco, systems[key], PACK, "applies", "underwriting_pricing", basis)
        if key != "UW-12":
            ws.obligations.applicability_review(auditor, made.id, made.revision, "agree")
    ws.obligations.applicability_classify(cco, systems["UW-11"], PACK, "unknown", None,
                                        "Brokers sometimes ask it what a risk would cost")
    at("2026-04-09T15:00:00Z")
    last_year = next(c for c in ws.clocks.rows(tenant_id, moment[0]) if c.covers_year == 2025)
    ws.clocks.clock_receipt(cco, last_year.id, "2026-04-09T10:00:00-04:00", "Filing receipt FR-2026-0412 (synthetic)",
                            2025)

    at("2026-12-09T09:00:00Z")
    ws.notify.routes_save(it, 0, "teams", TEAMS_ROUTE[0], TEAMS_ROUTE[1], "slack", SLACK_ROUTE[0], SLACK_ROUTE[1])
    ws.notify.route_test(it, "primary")
    ws.notify.route_test(it, "fallback")
    ws.notify.sinks["teams"].uninstall(TEAMS_ROUTE[1])       # the app was later removed from that conversation

    held = systems["UW-15"]
    at("2026-12-10T09:00:00Z")
    matter = ws.preservation.matter_open(counsel, MATTER_TITLE)
    placed = ws.preservation.hold_place(counsel, matter.id, held, ["Underwriting decision file", "Quote Assistant export"], [
        {"source": "Underwriting system", "custodian": "Records team"},
        {"source": "Document archive", "custodian": "Vendor: Archivum"},
        {"source": "Mail archive", "custodian": "IT"}])
    hold_id = placed.holds[0].id
    at("2026-12-11T10:00:00Z")
    ws.preservation.hold_acknowledge(counsel, matter.id, hold_id, "Underwriting system", "Records team")
    ws.preservation.hold_readings(counsel, matter.id, "2026-12-11T10:00:00Z", [
        {"hold": hold_id, "source": "Underwriting system", "result": "held", "occurred_at": "2026-12-11T08:00:00Z"}])
    ws.preservation.hold_acknowledge(counsel, matter.id, hold_id, "Document archive", "Vendor: Archivum",
                                     "By email; no report from their system yet")

    at("2026-12-14T11:00:00Z")
    ws.examinations.sample_freeze(auditor, exam_id, "judgment", selected=[row[0] for row in SAMPLED],
                                  rationale="Twelve decisions chosen by the examiner across outcomes and issuing systems.")
    at("2026-12-15T09:00:00Z")
    gaps = ws.compliance.evidence_gaps(cco, exam_id)
    gap = next(d for d in gaps.decisions if d.ref == DECLINED_NO_REVISION)
    ws.examinations.exception_open(cco, exam_id, gap.id, "vendor_revision", people["Soren Halvorsen"],
                                   "Decisions that use this score are reviewed by a second underwriter", "2027-01-11")
    asked = [ws.examinations.evidence_request_draft(cco, exam_id, scope, people["Tomas Lindqvist"], "2027-01-08", key)
             for scope, key in (("Model validation report for the pricing assistant, 2026", "pbc-1"),
                                ("Notice templates in force during the period", "pbc-2"),
                                ("Vendor score release notes, 2026", "pbc-3"))]
    asked = [ws.examinations.evidence_request_status(cco, item.id, item.revision, "requested") for item in asked]
    _proposal(store, tenant_id, ws, at, cco, auditor, systems["UW-17"], lambda: moment[0])
    at("2026-12-21T15:00:00Z")
    first = ws.examinations.evidence_request_status(cco, asked[0].id, asked[0].revision, "received",
                                                    reference="DOC-7781 in the document system")
    ws.examinations.evidence_request_status(cco, asked[1].id, asked[1].revision, "received",
                                            reference="DOC-7790 in the document system")
    ws.examinations.evidence_request_status(cco, first.id, first.revision, "approved", redaction="identifiers_removed")
    at("2026-12-22T10:00:00Z")
    ws.examinations.production_record(cco, exam_id, "Examiner (synthetic)", "First set")

    # Yesterday: an incident, the determination that starts its clock, counsel's review, and two previews.
    at("2026-12-27T14:40:00Z")
    opened = ws.clocks.incident_open(cco, PACK, INCIDENT_TITLE, "cyber_incident")
    ws.clocks.incident_record(cco, opened.id, opened.revision, "Determined by the incident team", facts=[
        {"fact": "detected", "at": "2026-12-26T18:05:00-05:00", "source": "Vendor's notice"},
        {"fact": "determined", "at": "2026-12-27T09:30:00-05:00", "source": "Incident log"}])
    at("2026-12-27T15:30:00Z")
    ws.clocks.calculation_review(counsel, opened.id, 1, "confirmed")
    at("2026-12-28T09:00:00Z")                        # after every source was last complete, never before
    ws.ext("compliance").seed_sample(tenant_id, exam_id, compliance=cco, people=people, incident_id=opened.id)
    ws.reports.report_preview(cco, "ai_governance_appendix", people["Imani Castellanos"], exam_id=exam_id)
    ws.reports.report_preview(cco, "deadline_record", people["Dana Okafor"], incident_id=opened.id)
    # Two things IT asked for and nobody has decided yet: one access request and one retirement.
    asked = ws.requests.propose(
        it, operation_key="sample-access-1", asset_id=systems["UW-13"], operations=["read"], resource=SUBMISSIONS["id"],
        resource_name="Policy submissions", purpose="Read a submission before routing it to an underwriter",
        data_sensitivity="confidential", expires_on="2027-06-30", verifier_id=people["Rafael Mbeki"],
        exit_action="Remove the read grant from the referral account")
    ws.requests.submit(it, asked.id, asked.revision)
    ws.retirements.request(it, operation_key="sample-retirement-1", asset_id=systems["UW-10"],
                           reason="The fleet programme moved to the insurer's telematics portal")
    moment[0] = received
    ws.notify.dispatch(tenant_id)
