"""The regulated extension, where it bears on what is already built.

The compliance stories are built in their own slices, on request. These tests hold the parts of them
that fall on capabilities this repository already has: the inventory as a denominator for a review,
what an assistant is told when it connects, and the rules about who may decide what. Nothing here is
a legal conclusion, and no obligation, deadline, hold or notification exists in this build.
"""
from __future__ import annotations

import re

from deputyguard import accounts
from deputyguard.mcp_server import INSTRUCTIONS
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from test_dg02 import OP, asset, create, mcp, ok, plan, read, send
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import W1, W2, access, grant, register, roster

SYSTEMS = [asset("U-1", "Quote helper", type="agent", status="active"),
           asset("U-2", "Renewal sorter", type="automation", status="active"),
           asset("U-3", "Claims reader", type="automation", status="active"),
           asset("U-4", "Old quote helper", type="agent", status="retired"),
           asset("U-5", "Pricing draft", type="automation", status="proposed")]


# --- DG-C01: a denominator for the review population ---------------------------------------------------

def test_dg_c01_retired_and_proposed_systems_stay_in_the_denominator_and_deployments_are_counted_apart(w):  # noqa: F811
    ws = create(w)
    plan(w, ws, "Professional")
    roster(w)
    ok(register(w, SYSTEMS))

    said = read(w, "/v1/agents")["population"]
    assert said["systems"] == 5                                  # the retired one and the proposed one are counted
    assert said["in_register"] == {"active": 3, "proposed": 1, "retired": 1}
    assert (said["not_in_register"], said["deployments"]) == (0, 0)
    assert "5 distinct systems" in said["statement"] and "3 active, 1 proposed and 1 retired" in said["statement"]

    # Two places one system runs are two deployments of one system. Something a source lists that no register
    # entry claims is counted beside the register, never folded into it.
    ok(access(w, [grant("U-1", "quotes", "read"), grant("X-9", "quotes", "read")], W1))
    after = read(w, "/v1/agents")["population"]
    assert (after["systems"], after["in_register"], after["not_in_register"]) == (6, said["in_register"], 1)
    assert after["deployments"] == 2 and "counted separately" in after["statement"]


def test_dg_c01_the_denominator_is_never_called_complete_while_a_source_is_missing_or_stale(w):  # noqa: F811
    create(w)
    roster(w)
    ok(register(w, SYSTEMS))
    page = read(w, "/v1/agents")

    assert page["population"]["complete"] is page["coverage"]["complete"]
    if not page["coverage"]["complete"]:
        assert "not of everything" in page["population"]["statement"]
    assert "100%" not in page["population"]["statement"] and "complete inventory" not in page["population"]["statement"]
    # A page of the listing is not the population: the count does not shrink with the page.
    assert read(w, "/v1/agents", limit=2)["population"] == page["population"]


def test_dg_c01_the_same_denominator_reaches_an_assistant_over_mcp(w):  # noqa: F811
    ws = create(w)
    plan(w, ws, "Essentials")                                    # MCP reads of your own workspace start here
    roster(w)
    ok(register(w, SYSTEMS))

    _, (result,) = mcp(w, OP, [("agents_list", {})])
    assert result.structuredContent["population"] == read(w, "/v1/agents")["population"]


# --- Ask DeputyGuard: what a connecting assistant is told ----------------------------------------------

def test_an_assistant_is_told_to_keep_observation_possibility_and_unknown_apart_and_to_cite():
    text = INSTRUCTIONS.lower()
    for needed in ("observed", "possible", "unknown", "coverage", "evidence identifier"):
        assert needed in text, needed
    # The server computes and withholds. It does not rely on the assistant to enforce anything.
    assert "do not" in text and "conclusion" in text
    for never in ("compliant", "certif", "100%"):
        assert never not in text, never


def test_no_tool_an_assistant_can_reach_decides_releases_files_or_notifies():
    reachable = {op.name: op for op in OPERATIONS if op.name in MCP_TOOLS}
    # What writes records a draft, or a list of readings to ask for. A release can be drafted where an assistant
    # can reach; it is reviewed by a person, elsewhere, and never by whoever drafted it.
    assert {name for name, op in reachable.items() if op.method != "GET"} == {
        "access_propose", "quarantine_request", "quarantine_recheck", "quarantine_release_draft",
        "evidence_request_draft", "report_preview", "destruction_request"}
    for name in reachable:
        for word in ("approve", "decide", "confirm", "close", "hold", "file", "submit", "notify", "send", "destroy",
                     "certif"):
            # One exception, since DG-06: a read of a destruction case's sample document, under the kit's own name.
            assert word not in name or (name, reachable[name].method) == ("certificate_get", "GET"), (name, word)
        assert "release" not in name or name.endswith("_draft"), name
    settling = {op.name for op in OPERATIONS if re.search(r"decide|confirm|close|readings|outcome|extend", op.name)}
    assert settling and not settling & set(reachable)


# --- Small company: several roles in one person, never one person on both sides of a decision ----------

def test_a_reviewer_from_outside_takes_no_paid_place_and_a_requester_cannot_decide_by_changing_role(w):  # noqa: F811
    ws = create(w)
    plan(w, ws, "Professional")
    roster(w)
    ok(register(w))
    ok(access(w, [grant("A-1", "share-invoices", "read")], W1))
    before = read(w, "/v1/workspace")["plan"]["usage"]["technicians"]
    accounts.grant(w.store, ws, "reviewer", "reviewer", actor="fixture", now=w.clock())
    assert read(w, "/v1/workspace")["plan"]["usage"]["technicians"] == before

    a1 = next(a["id"] for a in read(w, "/v1/agents")["agents"] if a["key"] == "A-1")
    cy = next(p["id"] for p in read(w, "/v1/owners")["owners"] if p["person_id"] == "P-3")
    made = ok(send(w, "/v1/access-requests", {
        "operation_key": "k1", "asset_id": a1, "resource": "ledger", "operations": ["write"],
        "purpose": "Post matched invoices", "expires_on": "2027-03-31", "verifier_id": cy,
        "exit_action": "Remove the write grant"}))
    ok(send(w, f"/v1/access-requests/{made['id']}/submit", {"expected_revision": made["revision"]}))
    # The person who asked is given the deciding role as well. It changes nothing: the decision is still not theirs.
    accounts.revoke(w.store, ws, OP, actor="fixture", now=w.clock())
    accounts.grant(w.store, ws, OP, "reviewer", actor="fixture", now=w.clock())
    current = read(w, f"/v1/access-requests/{made['id']}")
    refused = send(w, f"/v1/access-requests/{made['id']}/decision",
                   {"expected_revision": current["revision"], "decision": "approve"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "self_approval")
    assert read(w, f"/v1/access-requests/{made['id']}")["can"]["decide"] is False
    assert W2 > W1
