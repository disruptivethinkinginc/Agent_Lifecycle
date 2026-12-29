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
           "MATTER_TITLE", "TENANT", "account_ref", "archive", "deployment_ref", "registry_pages", "seed", "tenant"]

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

ROLES = (("it", "IT generalist (regulated sample, read only)", ()),
         ("cco", "Compliance officer (regulated sample, read only)", ("compliance.read",)),
         ("counsel", "Counsel (regulated sample, read only)", ("compliance.read", "matters.read")),
         ("audit", "Internal auditor (regulated sample, read only)", ("compliance.read",)))


def tenant(tenant_id: str = TENANT, *, prefix: str | None = None, label: str = LABEL,
           edition: str = "Professional") -> dict:
    """The workspace layout: the ordinary sources, plus the two collected ones and the decision references."""
    prefix = prefix or tenant_id
    return smb_fixture.workspace(
        tenant_id, label, edition=edition,
        principals=[syn.principal(f"{prefix}-{key}", ["inventory.read", "evidence.read", *extra], label=who)
                    for key, who, extra in ROLES],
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


def seed(store, received_at: datetime | str, tenant_id: str = TENANT, **layout) -> None:
    """Build the regulated sample through the collectors and the ordinary import path."""
    from . import compliance

    received = parse_timestamp(received_at) if isinstance(received_at, str) else received_at
    collected = parse_timestamp(T_COLLECT)
    store.put_tenant(tenant(tenant_id, **layout))
    collect_api(store, tenant_id, "registry-api", PagedApi(registry_pages()), run_id="api-1", at=collected)
    collect_mcp(store, tenant_id, "archive-mcp", archive().connect, approved=APPROVED, run_id="mcp-1", at=collected)
    for envelope in runs():
        import_run(store, tenant_id, envelope, received_at=received)
    compliance.record_exam(
        store, tenant_id, ref=EXAM_REF, title="Underwriting and pricing review, 2026",
        period=("2026-01-01", "2026-12-31"), sample=[row[0] for row in SAMPLED], method="judgment",
        rationale="Twelve decisions chosen by the examiner across outcomes and issuing systems.",
        at=parse_timestamp("2026-12-14T10:00:00Z"), actor="fixture")
    compliance.record_matter(
        store, tenant_id, title=MATTER_TITLE, asset_key="UW-15",
        items=["Underwriting decision file", "Quote Assistant export"],
        at=parse_timestamp("2026-12-10T09:00:00Z"), actor="fixture")
