"""DG-01 acceptance: the first working DeputyGuard build.

One group of tests per criterion DG01-01 to DG01-10, then the brand contract. Everything runs on the
seeded sample workspaces with a fixed clock. Nothing here reads a live system or calls a model.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from deputyguard import brand
from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn
from deputyguard.errors import NotFound
from deputyguard.mcp_server import build_server
from deputyguard.operations import (CASE_TOOLS, CLOCK_TOOLS, COMPLIANCE_TOOLS, DESTRUCTION_TOOLS, MCP_TOOLS, OPEN_TOOLS,
                                    OPERATIONS)
from deputyguard.rest import create_app

from conftest import (CASE_WRITES, COMPLIANCE_WRITES, CONNECTOR_WRITES, DESTRUCTION_WRITES, NO_CASE,
                      NO_DESTRUCTION, NO_RETIREMENT, RETIREMENT_WRITES, no_connector, nowhere, only, seeded_world)
from smbkit import all_findings, asset_id, card, dump, found, impact, person_id, products, today

APP = Path(__file__).resolve().parents[1]
WEB = APP / "deputyguard" / "web"
SAMPLE, PREMIUM, OTHER, EMPTY = "acct-tech", "premium-tech", "north-tech", "lab-tech"


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture(scope="module")
def client(demo) -> TestClient:
    return TestClient(create_app(demo.store, demo.service))


def texts(value) -> list[str]:
    """Every string anywhere in a response."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for v in value.values() for t in texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in texts(v)]
    return []


def turned_off(world, principal: str = SAMPLE, key: str = "INV-02") -> dict:
    return card(world, key, principal)["if_turned_off"]


def gates(world, principal: str = SAMPLE, key: str = "INV-02") -> dict:
    return {g["action"]: g for g in turned_off(world, principal, key)["gates"]}


# --- DG01-01 ---------------------------------------------------------------------------------------

def test_dg01_01_the_first_baseline_shows_exceptions_without_calling_everything_new(demo):
    page = today(demo, SAMPLE)
    assert (page["summary"]["devices_managed"], page["summary"]["devices_reporting"]) == (94, 81)
    assert page["summary"]["coverage_note"] == (
        "81 of 94 managed devices reported. We don’t know what ran on the other 13.")
    # One product arrived after the baseline. What was already there is one grouped review, not a list of news.
    new = [f["subject"]["name"] for f in page["needs_decision"] if f["rule"] == "unreviewed_ai"]
    assert new == ["Perplexity"]
    baseline = page["baseline_review"]
    assert baseline["count"] == len(baseline["findings"]) >= 3 and all(f["baseline"] for f in baseline["findings"])
    assert not any(f["baseline"] for f in page["needs_decision"])
    assert 0 < len(page["needs_decision"]) <= 10
    # Five assets were enrolled at the baseline. None is reported as newly discovered.
    assert page["summary"]["candidates"] == 0
    assert not [f["title"] for f in page["needs_decision"] if f["subject"]["type"] == "asset"
                and re.search(r"\bnew(ly)?\b|\bdiscovered\b", f["title"], re.I)]


def test_dg01_01_replaying_a_snapshot_adds_no_fact_and_no_finding():
    world = seeded_world()
    before = (today(world, SAMPLE), len(list(world.store.observations("acct"))), world.digest("acct"))
    replay = syn.seed_demo(world.store)
    assert all(report.accepted == 0 for reports in replay.values() for report in reports)
    assert (today(world, SAMPLE), len(list(world.store.observations("acct"))), world.digest("acct")) == before


# --- DG01-02 ---------------------------------------------------------------------------------------

def test_dg01_02_a_second_organization_reuses_the_same_agent_id_and_name(demo):
    mine, theirs = card(demo, "INV-02", SAMPLE), card(demo, "INV-02", OTHER)
    native = lambda c: [r["deployment"]["runtime"]["native"]["id"] for r in c["runs_here"]]     # noqa: E731
    assert native(mine) == native(theirs) == ["agent-invoice"]
    assert mine["identity"]["name"] == theirs["identity"]["name"] == "Invoice Assistant"
    assert mine["asset"]["id"] != theirs["asset"]["id"]
    assert mine["context"]["workspace"]["id"] != theirs["context"]["workspace"]["id"]


def test_dg01_02_nothing_crosses_between_organizations_by_list_detail_dependency_or_mcp(demo, client):
    theirs_asset, theirs_owner = asset_id(demo, "INV-02", OTHER), person_id(demo, "n-0003", OTHER)
    mine_asset = asset_id(demo, "INV-02", SAMPLE)
    workspace, ctx = demo.service.workspace, demo.ctx(SAMPLE)

    listed = [a["id"] for a in demo.agents(SAMPLE, limit=200)["agents"]]
    assert mine_asset in listed and theirs_asset not in listed

    for call in (lambda: workspace.asset_get(ctx, theirs_asset), lambda: demo.service.agent_dependencies(ctx, theirs_asset),
                 lambda: workspace.owner_impact(ctx, theirs_owner)):
        with pytest.raises(NotFound):
            call()

    missing = client.get("/v1/agents/agt_00000000000000000000/dependencies", headers=auth(SAMPLE))
    for path in (f"/v1/assets/{theirs_asset}", f"/v1/agents/{theirs_asset}/dependencies",
                 f"/v1/owners/{theirs_owner}/impact"):
        foreign = client.get(path, headers=auth(SAMPLE))
        assert (foreign.status_code, foreign.json()) == (404, missing.json()), path

    async def run():
        async with create_connected_server_and_client_session(
                build_server(demo.service, demo.ctx(SAMPLE, client="mcp"))) as session:
            return [await session.call_tool("agent_dependencies", {"agent_id": theirs_asset}),
                    await session.call_tool("owner_impact", {"owner_id": theirs_owner}),
                    await session.call_tool("agents_list", {"limit": 200}),
                    await session.call_tool("findings_list", {})]
    deps, owner, agents, findings = asyncio.run(run())
    assert deps.isError and owner.isError
    assert deps.structuredContent == owner.structuredContent == missing.json()

    # No string from the other organization appears in anything this caller can read, and the reverse.
    here = json.dumps([agents.structuredContent, findings.structuredContent, card(demo, "INV-02", SAMPLE),
                       impact(demo, fx.LEAVER, SAMPLE), demo.deps(SAMPLE, mine_asset)])
    there = json.dumps([today(demo, OTHER), card(demo, "INV-02", OTHER), demo.agents(OTHER, limit=200)])
    assert not [m for m in ("Northfield", "north", "Robin Vale", "n-0003") if m in here]
    assert not [m for m in ("Alder", "Morgan Ellis", "Finance Automation", "FIN-14", "Payroll Runner") if m in there]


def test_dg01_02_the_server_refuses_callers_it_cannot_place(demo, client):
    asset = asset_id(demo, "INV-02", SAMPLE)
    assert client.get(f"/v1/assets/{asset}").status_code == 401
    assert client.get(f"/v1/assets/{asset}", headers={"Authorization": "Bearer local-fixture-nobody"}).status_code == 401
    record = today(demo, SAMPLE)["needs_decision"][0]["evidence"][0]
    # The other organization's reader holds no evidence permission at all: refused before any lookup.
    assert client.get(f"/v1/evidence/{record}", headers=auth(OTHER)).status_code == 403
    assert client.get(f"/v1/evidence/{record}", headers=auth(SAMPLE)).status_code == 200


# --- DG01-03 ---------------------------------------------------------------------------------------

DISABLE_THE_ACCOUNT = re.compile(
    r"\b(disable|delete|remove|switch off|turn off|revoke)\s+(the\s+)?(identity\s+|account\s+)?Finance Automation\b", re.I)


def test_dg01_03_payroll_is_an_affected_survivor_of_the_shared_account(demo):
    c = card(demo, "INV-02", SAMPLE)
    off = c["if_turned_off"]
    survivor = only(off["survivors"])
    assert (survivor["asset"]["key"], survivor["asset"]["display_name"]) == ("PAY-01", "Payroll Runner")
    assert survivor["shares"]["display_name"] == "Finance Automation"
    assert survivor["text"] == "Payroll Runner also uses this account. Turning it off would affect both workflows."

    shared = only(s for s in off["shared"] if s["resource"]["display_name"] == "Finance Automation")
    assert sorted(x["agent_key"] for x in shared["consumers"]) == ["INV-02", "PAY-01"]
    assert (shared["safe_action"], shared["broad_removal"]["allowed"]) == ("detach_binding_only", False)

    # Payroll Runner is something that would break, not something the assistant is shown to reach.
    assert "Payroll Runner" not in json.dumps(c["can_do"])


def test_dg01_03_no_step_anywhere_recommends_disabling_the_shared_account(demo):
    c, preview, page = card(demo, "INV-02", SAMPLE), impact(demo, fx.LEAVER, SAMPLE), today(demo, SAMPLE)
    steps = c["if_turned_off"]["steps"] + [s for a in preview["assets"] for s in a["steps"]]
    assert not [s["text"] for s in steps if DISABLE_THE_ACCOUNT.search(s["text"])]
    assert not [f["next_step"] for f in all_findings(page) if DISABLE_THE_ACCOUNT.search(f["next_step"] + f["detail"])]
    detach = only(s for s in c["if_turned_off"]["steps"] if s["kind"] == "detach_binding")
    assert "Invoice Assistant's connection" in detach["text"] and "Leave the identity in place" in detach["text"]
    keep = only(preview["shared_identities"])
    assert (keep["identity"]["display_name"], keep["rule"]) == ("Finance Automation", "do_not_disable")


def test_dg01_03_shared_account_activity_is_not_all_pinned_on_the_assistant(demo):
    done = card(demo, "INV-02", SAMPLE)["has_done"]
    assert [(o["action"], o["resource"]["display_name"], o["count"]) for o in done["operations"]] == [
        ("read", "Original invoice files", 2)]
    review = only(done["unattributed"])
    assert sorted(x["key"] for x in review["candidates"]) == ["INV-02", "PAY-01"]
    # The payroll write and the unattributed read happened on the same account and are not in the list above.
    assert "Timesheets" not in json.dumps(done["operations"]) and "Payroll export" not in json.dumps(done["operations"])


# --- DG01-04 ---------------------------------------------------------------------------------------

def test_dg01_04_a_removed_register_entry_does_not_end_the_assistant(demo):
    c = card(demo, "INV-02", SAMPLE)
    off, checks = c["if_turned_off"], c["if_turned_off"]["exit_checks"]
    assert (c["identity"]["declared_lifecycle"], c["identity"]["lifecycle_since"]) == ("removed", fx.T_REMOVED)
    assert any("systems list" in s["text"].lower() and "removed" in s["text"] and "not evidence" in s["text"]
               for s in c["summary"])
    assert off["verification"] == "open"

    def one(status: str, needle: str) -> dict:
        return only(x for x in checks if x["status"] == status and needle in x["text"])

    schedule = one("open", "External invoice schedule")
    assert schedule["obligation"] == "execution" and "enabled" in schedule["text"]
    offline = one("unverified", "FIN-14")
    assert (offline["obligation"], offline["source"], offline["responsible"]) == (
        "execution", "Endpoint task inventory", "IT")
    delegated = one("unverified", "Accounts payable mailbox")
    assert (delegated["obligation"], delegated["source"], delegated["responsible"]) == (
        "access", "Delegated access export", "Directory administrator")
    assert "delegated" in delegated["text"].lower()
    assert sorted(off["blocked_by"]) == ["Delegated access export", "Endpoint task inventory"]

    finding = only(found(today(demo, SAMPLE), "exit_incomplete", "Invoice Assistant"))
    assert finding["consequence"] == "high" and "removed from the systems list" in finding["title"]


def test_dg01_04_verified_containment_and_destruction_are_blocked_with_named_gaps(demo):
    by_action = gates(demo)
    assert set(by_action) == {"verified_quarantine", "destroy"}
    for gate in by_action.values():
        assert gate["status"] == "blocked"
        assert {r["status"] for r in gate["reasons"]} == {"open", "unverified"}
        assert all(r["text"] and r["responsible"] for r in gate["reasons"])
    reasons = {r["text"]: r for r in by_action["destroy"]["reasons"]}
    fin14 = only(r for text, r in reasons.items() if "FIN-14" in text)
    assert (fin14["source"], fin14["responsible"], fin14["as_of"]) == ("Endpoint task inventory", "IT", fx.T_FIN14_LAST)
    # The departure preview leads with the same blocker and the next responsible party.
    lead = impact(demo, fx.LEAVER, SAMPLE)["headline"]
    assert "FIN-14" in lead["blocker"] and "delegated access" in lead["blocker"]
    assert lead["next_action"] and lead["responsible"]


def test_dg01_04_missing_or_stale_evidence_never_improves_the_result():
    def schedule(world) -> dict:
        return only(x for x in turned_off(world)["exit_checks"] if "External invoice schedule" in x["text"])

    # An incomplete export that leaves the schedule out says nothing about the schedule.
    partial = seeded_world()
    partial.load("acct", fx.scheduler_run("sched-partial", "2026-12-28T12:00:00Z", omit=("task-invoice-external",),
                                          complete=False))
    assert schedule(partial)["status"] != "met" and turned_off(partial)["verification"] != "clear_in_scope"

    # One complete export that leaves it out is a single absence, not a confirmed removal.
    once = seeded_world()
    once.load("acct", fx.scheduler_run("sched-once", "2026-12-28T12:00:00Z", omit=("task-invoice-external",)))
    assert schedule(once)["status"] == "unverified" and turned_off(once)["verification"] != "clear_in_scope"

    # Time passing with no new evidence makes everything older, never cleaner.
    later = seeded_world("2027-02-01T09:00:00Z")
    count = lambda world, status: sum(x["status"] == status for x in turned_off(world)["exit_checks"])   # noqa: E731
    assert turned_off(later)["verification"] != "clear_in_scope"
    assert {g["status"] for g in gates(later).values()} == {"blocked"}
    assert count(later, "met") <= count(seeded_world(), "met")
    assert len(gates(later)["destroy"]["reasons"]) >= len(gates(seeded_world())["destroy"]["reasons"])


# --- DG01-05 ---------------------------------------------------------------------------------------

def test_dg01_05_what_it_could_do_and_what_it_did_carry_separate_labels(demo):
    c = card(demo, "INV-02", SAMPLE)
    could = {(x["action"], x["resource"]["display_name"]): x for x in c["can_do"]}
    unused = could[("write", "Payroll export folder")]
    used = could[("read", "Original invoice files")]
    assert (unused["label"], unused["observed"]) == ("Could reach it, not seen doing so", False)
    assert (used["label"], used["observed"]) == ("Could reach it · seen in use", True)
    assert c["questions"] == {"can_do": "What can it do?", "has_done": "What did it do?",
                              "if_turned_off": "What else would break if removed?"}
    done = {(o["action"], o["resource"]["display_name"]) for o in c["has_done"]["operations"]}
    assert ("write", "Payroll export folder") not in done and ("read", "Original invoice files") in done


def test_dg01_05_an_ai_sdk_is_capability_and_a_model_response_is_use(demo):
    script, helper = card(demo, "REC-04", SAMPLE), card(demo, "HLP-05", SAMPLE)
    assert (script["identity"]["usage"]["code"], script["identity"]["usage"]["label"]) == ("ai_capable", "AI capable")
    assert script["identity"]["usage"]["signals"] == ["sdk"]
    assert (helper["identity"]["usage"]["code"], helper["identity"]["usage"]["label"]) == (
        "ai_use_observed", "AI use observed")
    assert script["identity"]["asset_type"] == helper["identity"]["asset_type"] == "automation"
    page = today(demo, SAMPLE)
    said = " ".join(texts([script, helper, page])).lower()
    assert not [w for w in ("unauthorized", "unauthorised", "rogue", "shadow ai", "violation") if w in said]
    assert "autonomous" not in " ".join(texts([script["summary"], script["findings"]])).lower()
    assert not found(page, "unreviewed_ai", "Month-end reconciliation script")


# --- DG01-06 ---------------------------------------------------------------------------------------

def test_dg01_06_six_installations_are_one_review_and_a_count_invents_no_device(demo):
    page = today(demo, SAMPLE)
    review = only(f for f in all_findings(page) if f["subject"]["name"] == "Perplexity")
    assert (review["supporting_records"], len(review["evidence"]), len(set(review["evidence"]))) == (6, 6, 6)

    listed = {p["name"]: p for p in products(demo, SAMPLE)}
    perplexity, copilot = listed["Perplexity"], listed["Microsoft 365 Copilot"]
    assert [d["device"] for d in perplexity["installations"]["devices"]] == [f"ADV-{n:02d}" for n in range(7, 13)]
    assert (copilot["installations"]["count"], copilot["installations"]["devices"]) == (0, [])
    assert [r["device_count"] for r in copilot["reported"]] == [31]
    assert page["summary"]["devices_managed"] == 94      # the aggregate rows added no device


# --- DG01-07 and DG01-09: a real browser -------------------------------------------------------------

def test_dg01_07_the_file_preview_sends_nothing(browser):
    preview = browser["seen"]["preview"]
    assert preview["recognized"] and preview["rows_shown"] > 0
    assert preview["requests_while_previewing"] == []
    assert browser["seen"]["canary_in_any_request"] is False
    assert browser["seen"]["writes_in_sample"] == []          # a sample sign-in has nothing it could send a file to
    assert preview["cleared"] is True


def test_dg01_07_untrusted_cells_render_as_text(browser):
    hostile = browser["seen"]["preview"]["hostile"]
    assert hostile["markup_shown_as_text"] is True
    assert (hostile["injected_elements"], hostile["script_ran"]) == (0, False)


def test_dg01_07_blank_malformed_and_stale_files_get_a_useful_message(browser):
    said = browser["seen"]["preview"]["messages"]
    assert "empty" in said["blank"].lower()
    assert "does not fit" in said["malformed"].lower()
    assert re.search(r"\b\d+ days old\b", said["stale"]) and "last known" in said["stale"].lower()
    assert all("sent" in said[k].lower() for k in ("blank", "malformed"))


def test_dg01_09_the_departure_preview_opens_and_closes_from_the_keyboard(browser):
    keys = browser["seen"]["keyboard"]
    assert keys["reached_by_tab"] is True and keys["opened_with_enter"] is True
    assert keys["focus_moved_into_preview"] is True
    assert keys["closed_with_escape"] is True and keys["focus_returned_to_link"] is True
    assert keys["close_control"] == "Close record"      # the preview is now part of the one record of a person


def test_dg01_09_a_narrow_screen_keeps_the_blocker_and_the_next_action(browser):
    narrow = browser["seen"]["narrow"]
    assert narrow["width"] <= 400
    for part, label in (("blocker", "Blocker"), ("next_action", "Next action")):
        assert narrow[part]["visible"] is True and narrow[part]["inside_viewport"] is True
        assert narrow[part]["text"].startswith(label)            # words, not colour, carry the meaning
    assert narrow["page_scrolls_sideways"] is False


def test_dg01_09_no_request_leaves_this_machine_and_no_model_is_called(browser):
    assert browser["seen"]["requests_elsewhere"] == []
    assert browser["seen"]["console_errors"] == []
    sources = "\n".join(p.read_text(encoding="utf-8") for p in (APP / "deputyguard").rglob("*.py"))
    assert not re.search(r"\b(import|from)\s+(anthropic|openai|httpx|requests|urllib\.request)\b", sources)


# --- DG01-08 ---------------------------------------------------------------------------------------

def test_dg01_08_the_local_mcp_server_offers_reads_and_nothing_else():
    # DG-01 shipped the first four. DG-02 adds the two change reads from the same vocabulary. DG-03 adds one
    # tool that records a draft access request; a draft asks nobody for anything and changes no access. DG-04
    # adds the quarantine case tools: three reads, two drafts and a request for fresh readings. DG-05 adds two
    # retirement reads and no tool that drafts, approves, hands off or imports for a retirement. DG-01C adds seven
    # reads for the regulated extension: three for anyone who reads the inventory, four for the compliance role.
    # The matter list is not among them. DG-02C adds a read of what is waiting for the caller's role, and one tool
    # that drafts a document request for the compliance role. A draft asks nobody for anything.
    # DG-03C adds two reads, of the requirements in force and of the deadlines, and one tool that draws a report
    # preview for a named person to review. Nothing an assistant can reach records a fact, reviews, decides or files.
    # DG-06 adds three reads of a destruction and one tool that records a draft, on the Premium plan only. Nothing
    # an assistant can reach clears a manifest, records a disposal task, imports a receipt, signs or stops a case.
    assert MCP_TOOLS == ("findings_list", "agents_list", "agent_dependencies", "owner_impact", "changes_list",
                         "change_compare", "access_propose", *CASE_TOOLS, *COMPLIANCE_TOOLS, *CLOCK_TOOLS,
                         *DESTRUCTION_TOOLS)
    assert DESTRUCTION_TOOLS == ("destruction_preview", "destruction_request", "destruction_status", "certificate_get")
    assert CLOCK_TOOLS == ("obligations_list", "deadlines_list", "report_preview")
    assert COMPLIANCE_TOOLS == (*OPEN_TOOLS, "exams_list", "audit_population", "evidence_gaps", "decision_trace",
                                "evidence_request_draft")
    assert OPEN_TOOLS == ("source_coverage", "ai_use_list", "disposition_constraints", "my_attention")
    assert CASE_TOOLS == ("quarantine_preview", "quarantine_request", "quarantine_status", "quarantine_recheck",
                          "quarantine_release_draft", "quarantine_disposition_preview",
                          "retirement_preview", "case_status")
    assert [op.name for op in OPERATIONS if op.name in MCP_TOOLS and op.method != "GET"] == [
        "access_propose", "quarantine_request", "quarantine_recheck", "quarantine_release_draft",
        "destruction_request", "evidence_request_draft", "report_preview"]
    by_name = {op.name: op for op in OPERATIONS}
    assert by_name["owner_impact"].path == "/v1/owners/{owner_id}/impact"
    assert all(by_name[name].method == "GET" for name in COMPLIANCE_TOOLS if name != "evidence_request_draft")
    assert not [name for name in MCP_TOOLS if re.search(r"matter|hold|route|deliver|acknowledge", name)]
    assert [by_name[name].path for name in MCP_TOOLS[:3]] == [
        "/v1/findings", "/v1/agents", "/v1/agents/{agent_id}/dependencies"]
    # Nothing anywhere certifies, destroys, deletes, purges or executes. Since DG-04 a quarantine case is a record
    # of this workspace: every operation on one is named for the case, and none contains anything itself. A
    # decision is a person's, through REST and a role the requester cannot use: no MCP tool submits, confirms,
    # decides, approves, imports a reading or closes a case.
    # Since DG-06 one operation reads a destruction case's sample document. It is a GET, the kit names it, and the
    # document says on its first line that it is a sample. No operation issues, destroys, deletes or purges.
    assert not [name for name in by_name if re.search(r"certif|destroy|delete|purge|execute|contain", name)
                and name != "certificate_get"]
    assert by_name["certificate_get"].method == "GET" and by_name["certificate_get"].feature is None
    assert sorted(name for name in by_name if "destruction" in name) == sorted([
        "destruction_preview", "destructions_list", "destruction_request", "destruction_status", "destruction_decide",
        "destruction_task", "destruction_receipts", "destruction_sign", "destruction_cancel",
        # Gap package "disposal": a clearance for part of a list or its withdrawal, reports collected from connected
        # systems, and two reads that make a page and a file. Each is named for the case. None disposes of anything.
        "destruction_clearance", "destruction_collect", "destruction_list_export", "destruction_document"])
    assert all(name.startswith(("quarantine_", "quarantines_")) for name in by_name if "quarantine" in name)
    # Since DG-05 a retirement case is a record too. The operations that mention retiring are exactly these, each
    # named for the case and none for the act; over MCP there are two, both reads.
    assert sorted(name for name in by_name if "retire" in name) == sorted([
        "retirement_preview", "retirements_list", "retirement_request", "retirement_revise", "retirement_decide",
        "retirement_task", "retirement_readings", "retirement_sign", "retirement_cancel",
        # DG-07: ask the connected systems that govern a check for their own reading. A read, recorded on the case.
        "retirement_collect",
        # Gap package "disposal": the record as a page to print, a recovery plan with its review and the drills
        # somebody typed in, and what replaced the system. Nothing here restores or retires anything.
        "retirement_document", "retirement_recovery", "retirement_recovery_plan", "retirement_recovery_review",
        "retirement_recovery_drill", "retirement_replacement"])
    # Since DG-07 a connector is connected, read and disconnected, and a case collects from the connected pair.
    # Every one of them reads. None restricts, pauses, releases or disposes, and none is an MCP tool.
    wired = sorted(name for name in by_name if "connector" in name or "collect" in name)
    assert wired == ["connector_collect", "connector_disconnect", "connector_enroll", "connectors_list",
                     "destruction_collect", "quarantine_collect", "retirement_collect"]   # the first: gap G-104
    assert not [name for name in wired if name in MCP_TOOLS]
    assert [(name, by_name[name].method) for name in MCP_TOOLS if "retire" in name or name == "case_status"] == [
        ("retirement_preview", "GET"), ("case_status", "GET")]
    assert not [name for name in MCP_TOOLS if re.search(
        r"approve|decide|submit|withdraw|route|record|respond|confirm|close|readings|outcome|extend|task|match"
        r"|revise|sign|cancel", name)]
    deciding = {op.permission for op in OPERATIONS if "approve" in op.name or "decide" in op.name}
    assert deciding == {"requests.decide", "quarantine.review", "retirement.review", "destruction.review", "agents.approve"}
    assert not [name for name in MCP_TOOLS if by_name[name].permission.startswith("agents.")]    # a system's own approval


def test_dg01_08_a_real_stdio_handshake_returns_what_rest_returns(demo, client):
    asset, owner = asset_id(demo, "INV-02", SAMPLE), person_id(demo, fx.LEAVER, SAMPLE)
    calls = [("findings_list", {}, "/v1/findings", {}), ("agents_list", {"limit": 50}, "/v1/agents", {"limit": 50}),
             ("agent_dependencies", {"agent_id": asset}, f"/v1/agents/{asset}/dependencies", {}),
             ("owner_impact", {"owner_id": owner}, f"/v1/owners/{owner}/impact", {})]

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "deputyguard.mcp_server"],
                                       env={**os.environ, "DEPUTYGUARD_FIXTURE_PRINCIPAL": SAMPLE})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                hello = await session.initialize()
                tools = (await session.list_tools()).tools
                return hello, tools, [await session.call_tool(name, args) for name, args, _, _ in calls]
    hello, tools, results = asyncio.run(run())

    assert hello.serverInfo.name == "deputyguard"
    # A sample sign-in is offered the reads, the case reads among them. It holds no permission to draft anything.
    # It is not a compliance officer either, so the four compliance reads are not offered to it.
    reads = {op.name for op in OPERATIONS if op.method == "GET"
             and op.permission not in ("compliance.read", "incidents.read")}
    # The destruction reads are offered on the Premium plan only, and this sample is on Professional.
    assert [t.name for t in tools] == [name for name in MCP_TOOLS if name in reads and name not in DESTRUCTION_TOOLS]
    assert set(OPEN_TOOLS) <= {t.name for t in tools}
    assert {"quarantine_request", "quarantine_recheck", "quarantine_release_draft", "access_propose"}.isdisjoint(
        t.name for t in tools)
    assert all(t.annotations.readOnlyHint and not t.annotations.destructiveHint for t in tools)
    for (name, _, path, query), result in zip(calls, results):
        rest = client.get(path, headers=auth(SAMPLE), params=query)
        assert rest.status_code == 200 and result.isError is False, name
        assert result.structuredContent == rest.json(), name

    # Facts, blockers and scope, spelled out for the departure preview.
    preview = results[3].structuredContent
    assert preview["headline"] == client.get(calls[3][2], headers=auth(SAMPLE)).json()["headline"]
    assert preview["context"]["workspace"]["label"].startswith("Alder & Finch")
    assert preview["context"]["coverage_complete"] is False
    assert {s["label"]: s["status"] for s in preview["context"]["sources"]}["Endpoint task inventory"] == "degraded"


def test_dg01_08_the_console_shows_the_blocker_the_api_returns(browser):
    shown, rest = browser["seen"]["keyboard"], browser["rest"]
    assert shown["blocker_text"] == f"Blocker: {rest['headline']['blocker']}"
    assert shown["next_action_text"].startswith(f"Next action: {rest['headline']['next_action']}")
    assert rest["headline"]["responsible"] in shown["next_action_text"]
    assert shown["workspace_label"] == rest["context"]["workspace"]["label"]


# --- DG01-10 ---------------------------------------------------------------------------------------

def test_dg01_10_professional_and_premium_stay_blocked_on_the_same_missing_evidence(demo):
    professional, premium = gates(demo, SAMPLE), gates(demo, PREMIUM)
    assert (professional["destroy"]["in_plan"], premium["destroy"]["in_plan"]) == (False, True)
    assert professional["verified_quarantine"]["in_plan"] is premium["verified_quarantine"]["in_plan"] is True
    for action in ("verified_quarantine", "destroy"):
        assert professional[action]["status"] == premium[action]["status"] == "blocked"
        assert professional[action]["reasons"] == premium[action]["reasons"] != []
    # The warnings themselves are never behind a plan.
    # Identifiers are per workspace; everything else must read the same.
    scrub = lambda v: json.loads(re.sub(r"\b([a-z]{2,4})_[0-9a-f]{20}\b", r"\1", json.dumps(v)))   # noqa: E731
    strip = lambda off: scrub({k: v for k, v in off.items() if k != "gates"})          # noqa: E731
    assert strip(turned_off(demo, SAMPLE)) == strip(turned_off(demo, PREMIUM))


def test_dg01_10_the_edition_comes_from_the_workspace_record_and_never_from_the_caller(demo, client):
    def plan(principal: str, **kwargs) -> dict:
        return client.get("/v1/workspace", headers={**auth(principal), **kwargs.get("headers", {})}).json()["plan"]

    assert [plan(p)["edition"] for p in (EMPTY, OTHER, SAMPLE, PREMIUM)] == [
        "Free", "Essentials", "Professional", "Premium"]
    assert plan(SAMPLE)["source"] == "workspace_record"
    assert plan(SAMPLE, headers={"X-Edition": "Premium", "X-Plan": "Premium"})["edition"] == "Professional"
    assert client.get("/v1/workspace", headers=auth(SAMPLE), params={"edition": "Premium"}).status_code == 400
    asset = asset_id(demo, "INV-02", SAMPLE)
    assert client.get(f"/v1/assets/{asset}", headers=auth(SAMPLE), params={"edition": "Premium"}).status_code == 400


def test_dg01_10_nothing_here_changes_anything_or_claims_to(demo, client):
    # Since DG-02 a member can write to their own workspace's records, and since DG-03 those records include
    # ownership answers, access requests with their review, retirement contracts, since DG-04 quarantine cases
    # and since DG-05 retirement cases. Nothing else is written anywhere, no route deletes, and every sample
    # workspace stays read-only for every sample sign-in.
    app = create_app(demo.store, demo.service)
    methods = {m for route in app.routes for m in getattr(route, "methods", None) or ()}
    assert methods <= {"GET", "HEAD", "POST"}
    writes = sorted(route.path for route in app.routes if "POST" in (getattr(route, "methods", None) or ()))
    assert writes == sorted(["/v1/imports", "/v1/workspaces", "/v1/groups", "/v1/groups/{group_id}/remove",
                             "/v1/assets/{asset_id}/owner", "/v1/assets/{asset_id}/owner/response",
                             "/v1/assets/{asset_id}/keep", "/v1/assets/{asset_id}/contract", "/v1/access-requests",
                             "/v1/access-requests/{request_id}/submit", "/v1/access-requests/{request_id}/decision",
                             "/v1/access-requests/{request_id}/withdraw", "/v1/findings/{finding_id}/route",
                             "/v1/findings/{finding_id}/approval", *CASE_WRITES, *RETIREMENT_WRITES,
                             *COMPLIANCE_WRITES, *DESTRUCTION_WRITES, *CONNECTOR_WRITES,
                             # What the gap packages add, each listed by the package that owns it.
                             *__import__("pins").writes()])
    # Since DG-06 a destruction case is a record too: a draft, a clearance, a task, receipts, a sign-off and a
    # stop. None of them disposes of anything, and the one path that names a certificate is a read.
    assert not [path for path in writes if re.search(r"certif|destroy|delete|purge|execute|provision", path)]
    # Gap package "disposal" adds a clearance for part of a list and a read of connected systems for a case.
    added = __import__("pins").writes()
    assert [path for path in writes if "destruction" in path] == sorted(
        [*DESTRUCTION_WRITES, *(path for path in added if "destruction" in path)])
    # The only writes that mention retirement are the records of a retirement case. None of them retires anything.
    # Since DG-07 one more asks the connected sources for their readings on a case. It reads.
    assert [path for path in writes if "retire" in path] == sorted(
        [*RETIREMENT_WRITES, "/v1/retirements/{case_id}/collection",
         # The same package: a recovery plan, its review, a restore drill somebody typed in, and what replaced it.
         *(path for path in added if "retire" in path)])
    inv_02, someone = asset_id(demo, "INV-02", SAMPLE), person_id(demo, fx.LEAVER, SAMPLE)
    for principal in (SAMPLE, PREMIUM, OTHER, EMPTY):
        for path, body in (("/v1/imports", {}), ("/v1/workspaces", {"name": "x"}), ("/v1/groups", {}),
                           (f"/v1/assets/{inv_02}/owner", {"owner_id": someone}),
                           (f"/v1/assets/{inv_02}/owner/response", {"role": "owner", "response": "accept", "note": "x"}),
                           (f"/v1/assets/{inv_02}/keep", {"next_review": "2027-06-30"}),
                           (f"/v1/assets/{inv_02}/contract", {"expected_revision": 0}),
                           ("/v1/access-requests", {}), (f"/v1/access-requests/req_{'0' * 20}/submit", {}),
                           (f"/v1/access-requests/req_{'0' * 20}/decision", {}),
                           (f"/v1/access-requests/req_{'0' * 20}/withdraw", {}),
                           (f"/v1/findings/fnd_{'0' * 20}/route", {}), (f"/v1/findings/fnd_{'0' * 20}/approval", {}),
                           *((path.replace("{case_id}", NO_CASE), {}) for path in CASE_WRITES),
                           *((path.replace("{case_id}", NO_RETIREMENT), {}) for path in RETIREMENT_WRITES),
                           *((path.replace("{case_id}", NO_DESTRUCTION), {}) for path in DESTRUCTION_WRITES),
                           *((no_connector(path), {}) for path in CONNECTOR_WRITES),
                           *((nowhere(path), {}) for path in COMPLIANCE_WRITES)):
            assert client.post(path, headers=auth(principal), json=body).status_code == 403, (principal, path)

    c = card(demo, "INV-02", SAMPLE)
    # Nothing is offered to a sample sign-in. A quarantine case is opened by a member of an operator workspace
    # (DG-04), a retirement case drafted by one (DG-05) and a destruction case by one on Premium (DG-06).
    assert c["actions"] and all(a["available"] is False for a in c["actions"])
    assert {a["action"]: a["status"] for a in c["actions"]} == {
        "keep": "not_permitted", "transfer": "not_permitted", "quarantine": "not_permitted",
        "retire": "not_permitted", "destroy": "not_permitted"}
    assert [a["action"] for a in c["actions"]][-1] == "destroy"       # never the first thing offered
    said = " ".join(texts([c, today(demo, SAMPLE), impact(demo, fx.LEAVER, SAMPLE)]))
    web = "\n".join(p.read_text(encoding="utf-8") for p in WEB.iterdir() if p.suffix in (".js", ".html", ".css"))
    for banned in brand.FORBIDDEN_CLAIMS + ("certificate issued", "successfully quarantined", "successfully destroyed",
                                            "production ready", "production-ready"):
        assert banned.lower() not in said.lower() and banned.lower() not in web.lower(), banned
    # No control that looks live and is not. The one exception is a sample (DEMO-1): what would record something is
    # shown visibly off, explained at the top of the page and stopped before the network, all of it in one module.
    # test_nb_demo.py walks every role over it.
    says = {p.name for p in WEB.iterdir() if p.suffix in (".js", ".html", ".css") and "aria-disabled" in p.read_text(encoding="utf-8")}
    assert says <= {"ext-demo.js", "ext-demo.css"}


# --- the brand contract ----------------------------------------------------------------------------

def luminance(colour: str) -> float:
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_dg01_10_every_screen_the_console_links_to_renders_and_offers_no_dead_control(browser):
    seen = browser["seen"]
    assert seen["brand"] == {"lockup_drawn": True, "name": "DeputyGuard", "height": 28, "tab_icon": "/ui/mark.svg"}
    crawl = seen["crawl"]
    assert crawl["visited"] >= 30 and crawl["left_unvisited"] == 0
    for kind in ("welcome", "today", "inventory", "asset", "owners", "product", "evidence", "groups", "reports", "sources",
                 "preview", "retirement", "destruction"):
        assert crawl["kinds"].get(kind, 0) >= 1, kind
    assert crawl["unavailable"] == [] and crawl["untitled"] == []
    assert crawl["dead_controls"] == []
    # Every button a sample sign-in is offered reads, compares, downloads, prints or rearranges the screen. None changes
    # or proposes anything in a sample. "Create workspace" is the Start screen's: it makes a workspace of the visitor's
    # own as the local operator, and the request log below shows that no sample received a write.
    import pins
    assert set(crawl["buttons"]) == {"Clear preview", "Compare imports", "Download digest (text)",
                                     "Download inventory (CSV)", "Create workspace", "Got it",
                                     "Waiting on others", "Everything", "Map", "Table",
                                     "Print or save as PDF", "Show", "Overview", "Connections", "History"} | pins.buttons()
    assert seen["writes_in_sample"] == [] and seen["requests_elsewhere"] == [] and seen["console_errors"] == []


def test_brand_the_name_is_one_word_everywhere():
    assert (brand.NAME, brand.TAGLINE) == ("DeputyGuard", "Every agent needs supervision.")
    assert brand.CATEGORY == "AI agent management for IT generalists."
    files = [p for p in (APP / "deputyguard").rglob("*") if p.suffix in (".py", ".js", ".html", ".css", ".json", ".svg")]
    files += [APP / "README.md", APP / "pyproject.toml"]
    wrong = [str(p.relative_to(APP)) for p in files
             if re.search(r"Deputy Guard|Deputyguard\b|DEPUTY GUARD|deputy-guard|™|®", p.read_text(encoding="utf-8"))]
    assert wrong == []
    project = tomllib.loads((APP / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["name"] == "deputyguard"
    assert set(project["scripts"]) == {"deputyguard-api", "deputyguard-mcp"}
    assert not (APP / "alm").exists()


def test_brand_the_console_carries_the_wordmark_the_mark_and_the_approved_copy():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    script = (WEB / "app.js").read_text(encoding="utf-8")
    assert "<title>DeputyGuard" in page and ">DeputyGuard<" in page and brand.TAGLINE in page
    for line in ("See every AI tool and automation your team uses, and who answers for each.",
                 "Look around a sample instead", "Preview a file before adding it", "How to turn this off",
                 "Clear preview"):
        assert line in script, line
    # The supplied logo, as vector artwork: the badge with its shield opening and one hexagon, and the lockup.
    art = {name: (WEB / name).read_text(encoding="utf-8") for name in ("mark.svg", "mark-mono.svg", "lockup.svg")}
    for name, text in art.items():
        assert "<svg" in text and "viewBox" in text and "<title>DeputyGuard</title>" in text, name
        assert not re.search(r"<(image|text|script|style|foreignObject)\b", text), name
        assert "evenodd" in text, name                                    # the shield is an opening, not a white shape
    colours = {name: set(re.findall(r'(?:fill|stroke)="([^"]+)"', text)) for name, text in art.items()}
    t = brand.TOKENS
    assert colours["mark.svg"] == {t["action"], t["safety"]}
    assert colours["lockup.svg"] == {t["action"], t["safety"], t["ink"]}
    assert colours["mark-mono.svg"] == {"currentColor"}                   # still reads in one colour
    assert 'src="/ui/lockup.svg" alt="DeputyGuard"' in page and 'href="/ui/mark.svg"' in page
    # The one-colour mark in the footer is the same drawing as the file, so the two cannot drift apart.
    for d in re.findall(r' d="([^"]+)"', art["mark-mono.svg"]):
        assert d in page


def test_brand_the_design_tokens_are_the_agreed_ones_and_readable():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    assert brand.TOKENS == {"ink": "#10243B", "action": "#1455CA", "safety": "#F59A39", "canvas": "#F4F7FA",
                            "surface": "#FFFFFF", "success": "#13684C", "danger": "#B42318"}
    for name, value in brand.TOKENS.items():
        assert re.search(rf"--{name}:\s*{value}\b", css, re.I), name
    t = brand.TOKENS
    for foreground, background in ((t["ink"], t["canvas"]), (t["ink"], t["surface"]), (t["surface"], t["action"]),
                                   (t["ink"], t["safety"]), (t["surface"], t["success"]), (t["surface"], t["danger"]),
                                   (t["action"], t["surface"]), (t["danger"], t["surface"]), (t["success"], t["canvas"])):
        assert contrast(foreground, background) >= 4.5, (foreground, background)
    assert "tabular-nums" in css and ":focus-visible" in css
    # Safety orange highlights; it is never the colour of a destructive state.
    assert not re.search(r"\.(danger|high|error)[^{]*\{[^}]*var\(--safety\)", css)


def test_brand_the_local_console_asks_no_other_server_for_anything():
    for path in WEB.iterdir():
        if path.suffix not in (".js", ".html", ".css", ".svg"):
            continue
        text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert not re.search(r"https?://|@import|url\(\s*['\"]?//|fonts\.|analytics|gtag|sendBeacon", text), path.name
