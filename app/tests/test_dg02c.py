"""DG-02C acceptance: attention and preservation.

Stories DG-L01 to DG-L04, DG-S04, DG-S06 and DG-C04 to DG-C06 of the regulated extension, as a fixture
demonstration. A hold is placed while disposal is pending, Legal and IT read two different views of it, and
notification routes are simulated: one chat service accepts, the other fails, the backup route delivers, a
person acknowledges, and a replay creates no duplicate.

Everything is synthetic. Nothing here is a control in production: DeputyGuard sends no message, preserves
nothing in any other system, releases nothing and disposes of nothing. Destruction does not exist yet in this
build, so "pending disposal" is the disposal hand-offs of a retirement case. No output is a legal conclusion.
"""
from __future__ import annotations

import json
import re

import pytest

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard.authz import context_for_principal
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from conftest import only
from test_dg02 import OP, OP2, create, events, mcp, ok, plan, read, send, status, today
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, err
from test_dg04 import at, build, t
from test_dg05 import approved, case, receipts, retired, task

LEGAL, CCO, AUD, SEC = "counsel", "compliance", "auditor", "security"
TITLE = "Supplier dispute 2026-044 (synthetic)"
SECOND = "Regulator inquiry 2026-051 (synthetic)"
SLACK = {"service": "slack", "workspace_ref": "T04DEPUTY01", "conversation_ref": "C07ONCALL22"}
TEAMS = {"service": "teams", "workspace_ref": "9f3c1a52-7b1e-4a0e-9a55-0c2d6e7f8a91",
         "conversation_ref": "19:finance-ops@thread.v2"}
ROLES = ((LEGAL, "legal"), (CCO, "compliance"), (AUD, "auditor"), (SEC, "security"))


def staffed(world):
    for who, role in ROLES:
        accounts.grant(world.store, world.ws, who, role, actor="fixture", now=world.clock())
    return world


@pytest.fixture
def r(w):  # noqa: F811
    """The operator's estate of DG-04 and DG-05, with counsel, a compliance officer, an auditor and security."""
    return staffed(build(w))


@pytest.fixture
def x(w):  # noqa: F811
    """An operator's own workspace holding the synthetic insurer's sources, loaded by a server-side function."""
    w.ws = create(w, name="Tidewater practice")
    plan(w, w.ws, "Professional")
    rf.seed_workspace(w.store, w.ws, w.clock())
    accounts.grant(w.store, w.ws, REV, "reviewer", actor="fixture", now=w.clock())
    return staffed(w)


def asset(world, key: str, who: str = OP) -> str:
    return only(a["id"] for a in read(world, "/v1/agents", who, limit=200)["agents"] if a["key"] == key)


def matter(world, title: str = TITLE) -> dict:
    return ok(send(world, "/v1/matters", {"title": title}, LEGAL))


def hold(world, matter_id: str, asset_id: str, **over):
    body = {"asset_id": asset_id, "items": ["Assistant memory"],
            "custodians": [{"source": "Storage", "custodian": "Records team"},
                           {"source": "Search index", "custodian": "Vendor: Indexa"}], **over}
    return send(world, f"/v1/matters/{matter_id}/holds", body, LEGAL)


def constraints(world, asset_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/assets/{asset_id}/constraints", who)


def routes(world, primary: dict = TEAMS, fallback: dict | None = SLACK, who: str = OP):
    current = read(world, "/v1/notifications/routes", who)
    body = {"expected_revision": current["revision"], **{f"primary_{k}": v for k, v in primary.items()},
            **({f"fallback_{k}": v for k, v in fallback.items()} if fallback else {})}
    return send(world, "/v1/notifications/routes", body, who)


def trial(world, which: str, who: str = OP):
    return send(world, "/v1/notifications/routes/test", {"route": which}, who)


def notices(world, who: str = OP) -> list[dict]:
    return read(world, "/v1/notifications/deliveries", who)["notices"]


def attention(world, who: str) -> list[dict]:
    return read(world, "/v1/me/attention", who)["items"]


def sinks(world) -> dict:
    return world.service.workspace.notify.sinks


def everything_readable(world, who: str, asset_id: str | None = None) -> str:
    """Every read this sign-in is offered, over REST and over MCP, as one text. Used to look for a leak."""
    ctx = context_for_principal(world.store, who, client="rest", workspace=world.ws)
    text = []
    for op in OPERATIONS:
        if op.method != "GET" or not op.allowed(ctx) or any(p.in_path for p in op.params):
            continue
        response = world.client.get(op.path, headers={"Authorization": f"Bearer local-fixture-{who}"})
        text.append(response.text)
    if asset_id:
        for path in ("/v1/assets/{}", "/v1/assets/{}/constraints", "/v1/assets/{}/retirement-preview",
                     "/v1/assets/{}/quarantine-preview"):
            text.append(world.client.get(path.format(asset_id),
                                         headers={"Authorization": f"Bearer local-fixture-{who}"}).text)
    listed, results = mcp(world, who, [(name, {}) for name in ("findings_list", "my_attention", "source_coverage")],
                          world.ws)
    text += [json.dumps(r.structuredContent) for r in results] + listed
    text.append(world.client.get("/v1/reports/inventory.csv",
                                 headers={"Authorization": f"Bearer local-fixture-{who}"}).text)
    return "\n".join(text)


# --- DG-L01: a hold stops disposal, retries included, and returns nothing to service ---------------------

def test_dg02c_l01_a_hold_placed_after_approval_blocks_disposal_hand_offs_and_their_retries_and_nothing_else(r):
    case_id = approved(r)                                       # the plan is approved: disposal is pending
    assert ok(task(r, case_id, "Its schedule removed", "t1"))["handoffs"]
    opened = matter(r)
    placed = ok(hold(r, opened["id"], r.a1))
    assert only(placed["holds"])["state"] == "in_force" and placed["title"] == TITLE

    # Every hand-off that would dispose of something of this asset's is refused: the first, a repeat, a retry.
    for label, key in (("Assistant memory decided", "d1"), ("Assistant memory decided", "d1"),
                       ("Assistant memory decided", "d2"), ("Its entries in Finance index removed", "d3")):
        refused = task(r, case_id, label, key)
        assert err(refused) == (409, "preservation_required"), label
        assert refused.json()["error"]["message"].startswith("Preservation required. Contact Legal.")
        assert TITLE not in refused.text
    assert not [e for e in events(r, r.ws, "retirement_task") if e.payload["key"] in ("d1", "d2", "d3")]
    # Containment that has nothing to do with the record goes on: stopping it and removing its access.
    after = ok(task(r, case_id, "Access to Invoices folder removed", "t2"))
    assert len(after["handoffs"]) == 2 and after["decision"] != "cancelled"
    assert ok(task(r, case_id, "Credential reference Dedicated API key revoked", "t3"))
    # The case says why, in the neutral words, and names nobody's matter.
    blocker = only(b for b in after["blocked_by"] if b["reason"].startswith("Preservation required."))
    assert blocker["resolver"] == "Legal" and TITLE not in json.dumps(after)
    # Nothing was put back into service by the hold, and nothing was approved by it.
    assert not events(r, r.ws, "quarantine_released") and after["plan"]["approval"]["state"] == "current"


def test_dg02c_l01_the_block_survives_a_downgrade_and_a_new_plan_approval(r):
    case_id = approved(r)
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))
    plan(r, r.ws, "Free")                                       # the plan no longer includes any of this
    assert err(task(r, case_id, "Assistant memory decided", "d1")) == (409, "preservation_required")
    assert constraints(r, r.a1)["blocked"] is True
    # Counsel still reads the matter and can still release it: a restriction is never stranded by a plan.
    assert read(r, f"/v1/matters/{opened['id']}", LEGAL)["holds"][0]["state"] == "in_force"
    plan(r, r.ws, "Professional")
    assert err(task(r, case_id, "Assistant memory decided", "d4")) == (409, "preservation_required")


# --- DG-L02: where a hold has actually been applied -------------------------------------------------------

def test_dg02c_l02_requested_acknowledged_confirmed_and_unknown_are_four_states_per_custodian(r):
    opened = matter(r)
    placed = ok(hold(r, opened["id"], r.a1))
    held = only(placed["holds"])
    # A new hold has told nobody (gap G-060): each custodian reads "not yet sent" until counsel records telling them.
    assert [(b["source"], b["custodian"], b["state"]) for b in held["bindings"]] == [
        ("Storage", "Records team", "not_sent"), ("Search index", "Vendor: Indexa", "not_sent")]
    for source in ("Storage", "Search index"):
        told = ok(send(r, f"/v1/matters/{opened['id']}/custodian-steps",
                       {"hold_id": held["id"], "source": source, "step": "told", "method": "email"}, LEGAL))
    held = only(told["holds"])
    assert [b["state"] for b in held["bindings"]] == ["requested", "requested"]
    assert held["applied"] == {"confirmed": 0, "of": 2} and "preserved" not in held["says"].lower().split("not ")[0]

    # A custodian's word is an acknowledgement. It is recorded as that, and never as a confirmation.
    said = ok(send(r, f"/v1/matters/{opened['id']}/acknowledgements",
                   {"hold_id": held["id"], "source": "Storage", "by": "Records team", "note": "By phone"}, LEGAL))
    first = only(said["holds"])["bindings"][0]
    assert (first["state"], first["acknowledged_by"]) == ("acknowledged", "Records team")
    # Only a reading from the system itself confirms. A reading from somewhere else counts for nothing.
    body = {"collected_at": t(), "rows": [
        {"hold": held["id"], "source": "Storage", "result": "held", "occurred_at": t()},
        {"hold": held["id"], "source": "Search index", "result": "held", "occurred_at": t(), "reported_by": "Storage"},
        {"hold": held["id"], "source": "Mail archive", "result": "held", "occurred_at": t()}]}
    imported = ok(send(r, f"/v1/matters/{opened['id']}/readings", body, LEGAL))
    assert imported["counted"] == 1 and len(imported["rejected"]) == 2
    states = {b["source"]: b["state"] for b in only(imported["matter"]["holds"])["bindings"]}
    assert states == {"Storage": "confirmed", "Search index": "requested"}

    # A vendor that does not answer becomes an escalation. It is never reported as preserved.
    at(r, 60 * 49)
    late = only(read(r, f"/v1/matters/{opened['id']}", LEGAL)["holds"])
    vendor = only(b for b in late["bindings"] if b["source"] == "Search index")
    assert (vendor["state"], vendor["escalated"]) == ("unknown", True)
    assert late["applied"] == {"confirmed": 1, "of": 2} and "not confirmed" in late["says"]
    # An unreachable system is unknown as well, whatever was said before.
    gone = ok(send(r, f"/v1/matters/{opened['id']}/readings", {"collected_at": t(60 * 49), "rows": [
        {"hold": held["id"], "source": "Storage", "result": "unreachable", "occurred_at": t(60 * 49)}]}, LEGAL))
    assert only(gone["matter"]["holds"])["bindings"][0]["state"] == "unknown"
    # None of it is a client's boolean: there is no field that marks a hold as applied.
    forged = send(r, f"/v1/matters/{opened['id']}/acknowledgements",
                  {"hold_id": held["id"], "source": "Search index", "by": "Vendor", "confirmed": True}, LEGAL)
    assert err(forged) == (400, "invalid_request")


# --- DG-L03: competing holds on a retired asset ------------------------------------------------------------

def test_dg02c_l03_one_hold_ends_while_another_remains_and_nothing_is_disposed_or_approved(r):
    case_id = retired(r)                                        # retired within its checked scope
    first, second = matter(r), matter(r, SECOND)
    one = only(ok(hold(r, first["id"], r.a1))["holds"])
    ok(hold(r, second["id"], r.a1, items=["Invoices folder"], custodians=[{"source": "Storage", "custodian": "Records"}]))
    before = constraints(r, r.a1)
    assert before["blocked"] and len([x for x in before["reasons"] if x["code"] == "preservation_required"]) == 1

    released = ok(send(r, f"/v1/matters/{first['id']}/release",
                       {"hold_id": one["id"], "expected_revision": read(r, f"/v1/matters/{first['id']}", LEGAL)["revision"],
                        "reason": "The dispute was settled"}, LEGAL))
    assert only(released["holds"])["state"] == "released"
    # The asset stays restricted, and IT cannot tell that anything changed: same words, same reference.
    assert constraints(r, r.a1) == {**before, "as_of": constraints(r, r.a1)["as_of"]}
    view = case(r, case_id)
    assert view["decision"] in ("retired_verified_in_scope", "retired_with_obligations")
    assert any(b["reason"].startswith("Preservation required.") for b in view["blocked_by"])
    # Nothing was deleted, nothing was handed off for disposal and no approval was created by the release.
    assert not events(r, r.ws, "retirement_decided")[1:] and len(events(r, r.ws, "hold_released")) == 1

    # When the last hold ends the restriction ends, and that is all: it approves and disposes of nothing.
    other = only(read(r, f"/v1/matters/{second['id']}", LEGAL)["holds"])
    ok(send(r, f"/v1/matters/{second['id']}/release",
            {"hold_id": other["id"], "expected_revision": read(r, f"/v1/matters/{second['id']}", LEGAL)["revision"],
             "reason": "The inquiry closed"}, LEGAL))
    free = constraints(r, r.a1)
    assert not [x for x in free["reasons"] if x["code"] == "preservation_required"]
    assert "not clearance" in free["says"] or free["blocked"]
    assert len(events(r, r.ws, "retirement_decided")) == 1 and not events(r, r.ws, "retirement_task")[20:]
    # Only whoever holds the legal role releases, by revision, with a reason, and never through an assistant.
    assert not [n for n in MCP_TOOLS if re.search(r"hold|matter|release$", n) and n != "quarantine_release_draft"]
    assert err(send(r, f"/v1/matters/{second['id']}/release", {"hold_id": other["id"], "expected_revision": 1,
                                                                "reason": "x"}, OP)) == (403, "forbidden")


# --- DG-L04: legal review that leaks nothing ---------------------------------------------------------------

def test_dg02c_l04_nobody_but_counsel_can_work_out_the_matter_from_any_read_count_or_preview(r):
    case_id = approved(r)
    ok(routes(r, SLACK, None)) and ok(trial(r, "primary"))
    first, second = matter(r), matter(r, SECOND)
    ok(hold(r, first["id"], r.a1))
    one_hold = constraints(r, r.a1)
    ok(hold(r, second["id"], r.a1, items=["Invoices folder"]))
    two_holds = constraints(r, r.a1)

    # One matter or two: the answer is the same. No count, no title, no reference that numbers them.
    assert {**two_holds, "as_of": None} == {**one_hold, "as_of": None}
    reference = only(x for x in two_holds["reasons"] if x["code"] == "preservation_required")["reference"]
    assert re.fullmatch(r"LR-[0-9A-F]{6}", reference)
    for who in (OP, REV, AUD, CCO, SEC):
        seen = everything_readable(r, who, r.a1)
        for secret in (TITLE, SECOND, "Supplier dispute", "Regulator inquiry", "2026-044", "2026-051",
                       first["id"], second["id"]):
            assert secret.lower() not in seen.lower(), (who, secret)
        assert status(r, "/v1/matters", who) == (403, "forbidden")
        assert status(r, f"/v1/matters/{first['id']}", who) == (403, "forbidden")
    assert TITLE not in json.dumps(case(r, case_id)) and TITLE not in json.dumps(today(r))
    # A notification's preview is neutral for everyone, counsel's own included: the title stays in the console.
    for notice in notices(r) + attention(r, LEGAL) + attention(r, OP):
        assert TITLE not in json.dumps(notice) and SECOND not in json.dumps(notice)
    # Counsel is pointed to the console, and an assistant acting for counsel is given no title either.
    _, (mine,) = mcp(r, LEGAL, [("my_attention", {})], r.ws)
    assert not mine.isError and TITLE not in json.dumps(mine.structuredContent)
    assert any(item["destination"].startswith("/matter/") for item in mine.structuredContent["items"])
    assert read(r, "/v1/matters", LEGAL)["matters"][0]["title"] in (TITLE, SECOND)
    # Nothing typed into a matter reaches the event of another record or a log line.
    assert TITLE not in json.dumps([e.payload for e in events(r, r.ws) if not e.kind.startswith("matter_")])


def test_dg02c_separate_legal_and_it_views_of_the_same_hold(r):
    approved(r)
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))
    legal = read(r, f"/v1/matters/{opened['id']}", LEGAL)
    it = constraints(r, r.a1)
    assert legal["title"] == TITLE and only(legal["holds"])["bindings"] and legal["history"]
    assert set(it) == {"asset", "as_of", "blocked", "reasons", "says"}
    assert only(x for x in it["reasons"] if x["code"] == "preservation_required") == {
        "code": "preservation_required", "text": "Preservation required. Contact Legal.", "route": "Legal",
        "reference": it["reasons"][0]["reference"]}
    # The passport and Today say the same neutral thing to IT.
    card = read(r, f"/v1/assets/{r.a1}")
    assert TITLE not in json.dumps(card)
    assert [i for i in attention(r, OP) if i["event"] == "preservation_restriction"
            and i["text"].startswith("Preservation required for Invoice assistant.")]
    # A technician cannot open a matter, place a hold or read one. Counsel operates nothing.
    assert err(send(r, "/v1/matters", {"title": "x"}, OP)) == (403, "forbidden")
    assert err(send(r, f"/v1/matters/{opened['id']}/holds",
                    {"asset_id": r.a2, "items": ["x"], "custodians": []}, OP)) == (403, "forbidden")
    assert err(task(r, read(r, "/v1/retirements")["cases"][0]["id"], "Its schedule removed", "t9", who=LEGAL)) == (403, "forbidden")


# --- DG-S06: routes chosen by the company, simulated ---------------------------------------------------------

def test_dg02c_s06_a_route_is_bound_to_identifiers_and_a_test_reaches_only_the_simulated_destination(r):
    empty = read(r, "/v1/notifications/routes")
    assert empty["primary"] is None and empty["in_app"] is True and "sends nothing" in empty["says"]
    # A display name is not a destination.
    for bad in ({**SLACK, "conversation_ref": "#finance-ops"}, {**SLACK, "conversation_ref": "Finance ops"},
                {**SLACK, "service": "pager"}, {**TEAMS, "workspace_ref": "Contoso"}):
        assert err(routes(r, bad, None)) == (400, "invalid_request"), bad
    saved = ok(routes(r, TEAMS, SLACK))
    assert (saved["primary"]["service"], saved["primary"]["verified"]) == ("teams", False)
    assert saved["fallback"]["conversation_ref"] == SLACK["conversation_ref"]

    before = {name: len(sink.received) for name, sink in sinks(r).items()}
    result = ok(trial(r, "fallback"))
    assert result["fallback"]["verified"] is True and result["fallback"]["last_test"]["state"] == "accepted"
    got = sinks(r)["slack"].received[-1]
    assert got["conversation_ref"] == SLACK["conversation_ref"] and "test" in got["text"].lower()
    assert {name: len(sink.received) - before[name] for name, sink in sinks(r).items()} == {
        "slack": 1, "teams": 0, "email": 0}
    assert not re.search(r"Invoice|Ana|DG-\d|sk-", got["text"])            # a nonsensitive fixture, nothing else
    # Only the workspace's technician configures routes, on a plan that includes them. In-app stays on every plan.
    assert err(routes(r, SLACK, None, who=CCO)) == (403, "forbidden")
    plan(r, r.ws, "Essentials")
    assert err(routes(r, SLACK, None)) == (403, "plan_required")
    assert read(r, "/v1/me/attention")["items"] == []
    # A sample sign-in configures nothing.
    assert err(send(r, "/v1/notifications/routes/test", {"route": "primary"}, "acct-tech")) == (403, "forbidden")


def test_dg02c_s06_one_service_accepts_the_other_fails_the_backup_delivers_and_a_replay_adds_nothing(r):
    approved(r)
    ok(routes(r, TEAMS, SLACK))
    assert ok(trial(r, "primary"))["primary"]["verified"] is True
    assert ok(trial(r, "fallback"))["fallback"]["verified"] is True
    sinks(r)["teams"].uninstall(TEAMS["conversation_ref"])       # the chat app is removed from that conversation
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))

    alert = only(n for n in notices(r) if n["event"] == "preservation_restriction" and n["audience"] == "technician")
    assert [(a["route"], a["service"], a["state"]) for a in alert["attempts"]] == [
        ("primary", "teams", "failed"), ("fallback", "slack", "accepted")]
    assert alert["attempts"][0]["reason"] == "app_not_installed"
    assert (alert["state"], alert["delivered_by"]) == ("accepted", "fallback")
    assert alert["text"].startswith("Preservation required for Invoice assistant. Contact Legal.")
    posted = [m for m in sinks(r)["slack"].received if "Preservation required" in m["text"]]
    assert len(posted) == 1 and posted[0]["unfurl"] is False

    # Replayed, retried or read again: the same event is delivered once.
    count = len(events(r, r.ws, "delivery_attempt"))
    ok(send(r, "/v1/notifications/dispatch", {}))
    ok(send(r, "/v1/notifications/dispatch", {}))
    assert len([m for m in sinks(r)["slack"].received if "Preservation required" in m["text"]]) == 1
    assert len(events(r, r.ws, "delivery_attempt")) == count
    # Accepted by a provider is not acknowledged by a person, and acknowledged is not done.
    mine = only(i for i in attention(r, OP) if i["event"] == "preservation_restriction")
    assert (mine["acknowledged"], mine["channel_state"]) == (
        False, "Notice delivered to Slack (backup; Teams failed). Simulated: nothing was sent.")      # G-098
    acked = ok(send(r, f"/v1/me/attention/{mine['id']}/acknowledge", {}))
    still = only(i for i in acked["items"] if i["id"] == mine["id"])
    assert still["acknowledged"] is True and constraints(r, r.a1)["blocked"] is True
    seen = only(n for n in notices(r) if n["id"] == mine["id"])
    assert (seen["state"], seen["acknowledged_by"]) == ("acknowledged", OP)
    # Someone outside the audience cannot acknowledge it, and there is nothing else a notice can do.
    assert err(send(r, f"/v1/me/attention/{mine['id']}/acknowledge", {}, AUD)) == (404, "not_found")
    assert sorted(op.name for op in OPERATIONS if "attention" in op.name) == ["attention_acknowledge", "my_attention"]


def test_dg02c_s06_when_every_route_fails_the_failure_is_visible_and_the_queue_still_holds_it(r):
    approved(r)
    ok(routes(r, TEAMS, None)) and ok(trial(r, "primary"))
    sinks(r)["teams"].uninstall(TEAMS["conversation_ref"])
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))
    alert = only(n for n in notices(r) if n["event"] == "preservation_restriction" and n["audience"] == "technician")
    assert alert["state"] == "failed" and alert["delivered_by"] == "in_app_only"
    assert only(i for i in attention(r, OP) if i["id"] == alert["id"])["channel_state"].startswith("Not delivered outside DeputyGuard")
    # Retries are bounded, and a failure is never turned into a success by trying again.
    for _ in range(5):
        ok(send(r, "/v1/notifications/dispatch", {}))
    again = only(n for n in notices(r) if n["id"] == alert["id"])
    assert again["state"] == "failed" and len(again["attempts"]) == 3
    assert read(r, "/v1/notifications/deliveries")["failures"] >= 1


# --- DG-S04: a retired deployment operates again ------------------------------------------------------------

def test_dg02c_s04_fresh_activity_after_retirement_reopens_the_case_and_alerts_the_responder_at_once(r):
    ok(routes(r, SLACK, None)) and ok(trial(r, "primary"))
    case_id = retired(r)
    at(r, 400)
    # An old event that arrives late is judged by when it happened. It reopens nothing and alerts nobody.
    late = ok(receipts(r, case_id, [{"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice",
                                     "attributed": "yes", "occurred_at": t(60)}]))["case"]
    assert late["decision"] != "reopened" and not [n for n in notices(r) if n["event"] == "recurrence"]

    out = ok(receipts(r, case_id, [{"kind": "succeeded", "source": "Audit log", "result": "Posted an invoice",
                                    "attributed": "yes", "occurred_at": t(399)}]))["case"]
    assert (out["decision"], out["generation"]) == ("reopened", 2)
    alert = only(n for n in notices(r) if n["event"] == "recurrence")
    assert (alert["audience"], alert["urgency"], alert["state"], alert["stage"]) == ("security", "immediate", "accepted", 0)
    assert alert["text"] == "DG-1042 · Review required. Activity returned after retirement. Acknowledge and open the case."
    assert alert["destination"] == f"/retirement/{case_id}" and alert["subject_generation"] == 2
    assert only(i for i in attention(r, SEC) if i["event"] == "recurrence")["priority"] == "immediate"
    # A message to a responder is not evidence that anyone outside was told.
    assert "not evidence" in read(r, "/v1/notifications/deliveries")["says"]

    # Nobody acknowledges within the window: it goes to the backup, once, and the first alert stays as it was.
    at(r, 406)
    ok(send(r, "/v1/notifications/dispatch", {}))
    stages = sorted((n["stage"], n["audience"]) for n in notices(r) if n["event"] == "recurrence")
    assert stages == [(0, "security"), (1, "technician")]
    ok(send(r, "/v1/notifications/dispatch", {}))
    assert len([n for n in notices(r) if n["event"] == "recurrence"]) == 2
    # Acknowledged in time, nothing escalates.
    assert only(i for i in attention(r, OP) if i["event"] == "recurrence")["text"].startswith("DG-1042 · Not seen within")


# --- DG-C04: a case per exception ----------------------------------------------------------------------------

def exam(world, who: str = CCO, **over):
    body = {"ref": "EX-21", "title": "Underwriting review, practice run", "period_start": "2026-01-01",
            "period_end": "2026-12-31", **over}
    return send(world, "/v1/exams", body, who)


def frozen(world, exam_id: str, who: str = AUD, **over):
    body = {"method": "random", "size": 12, "seed": "EX-21-seed-7", **over}
    body = {name: value for name, value in body.items() if value is not None}     # None: leave the input out
    return send(world, f"/v1/exams/{exam_id}/samples", body, who)


def test_dg02c_c04_a_gap_is_assigned_once_with_an_owner_interim_protection_and_a_due_date(x):
    made = ok(exam(x))
    sample = ok(frozen(x, made["id"], method="judgment", size=None, seed=None, selected=[row[0] for row in rf.SAMPLED],
                       rationale="The examiner's twelve"))
    gaps = read(x, f"/v1/exams/{made['id']}/gaps", CCO)
    assert (gaps["sampled"], gaps["supported"], gaps["snapshot"]) == (12, 9, sample["snapshot"])
    gap = only(d for d in gaps["decisions"] if d["ref"] == rf.DECLINED_NO_REVISION)
    owner = only(p["id"] for p in read(x, "/v1/owners", CCO)["owners"] if p["display_name"] == "Soren Halvorsen")
    body = {"exam_id": made["id"], "decision_id": gap["id"], "gap": "vendor_revision", "owner_id": owner,
            "interim_protection": "Decisions that use this score are reviewed by a second underwriter",
            "due": "2027-01-11"}

    opened = ok(send(x, "/v1/exceptions", body, CCO))
    assert (opened["state"], opened["owner"]["name"], opened["due"], opened["replayed"]) == (
        "open", "Soren Halvorsen", "2027-01-11", False)
    assert opened["interim_protection"].startswith("Decisions that use this score")
    again = ok(send(x, "/v1/exceptions", {**body, "due": "2027-02-01"}, CCO))
    assert (again["id"], again["replayed"], again["due"]) == (opened["id"], True, "2027-01-11")   # assigned once
    assert len(events(x, x.ws, "exception_opened")) == 1
    # The sample answer names the case beside the gap. The gap is still a gap.
    after = read(x, f"/v1/exams/{made['id']}/gaps", CCO)
    listed = only(d for d in after["decisions"] if d["ref"] == rf.DECLINED_NO_REVISION)
    assert listed["exception"] == {"id": opened["id"], "state": "open"} and after["supported"] == 9
    # A gap that is not there cannot be assigned, and nor can one to somebody who has left.
    whole = only(d for d in gaps["decisions"] if d["ref"] == rf.DECLINED_COMPLETE)
    assert err(send(x, "/v1/exceptions", {**body, "decision_id": whole["id"]}, CCO)) == (409, "no_such_gap")
    assert err(send(x, "/v1/exceptions", body, OP)) == (403, "forbidden")
    assert err(send(x, "/v1/exceptions", {**body, "gap": "notice_reference", "due": "2026-12-01"}, CCO)) == (400, "invalid_request")


def test_dg02c_c04_reminders_escalate_and_an_accepted_risk_is_never_a_passed_test(x):
    ok(routes(x, SLACK, None)) and ok(trial(x, "primary"))
    made = ok(exam(x))
    ok(frozen(x, made["id"], method="judgment", size=None, seed=None, selected=[row[0] for row in rf.SAMPLED],
              rationale="The examiner's twelve"))
    gap = only(d for d in read(x, f"/v1/exams/{made['id']}/gaps", CCO)["decisions"] if d["ref"] == rf.DECLINED_NO_REVISION)
    owner = only(p["id"] for p in read(x, "/v1/owners", CCO)["owners"] if p["display_name"] == "Soren Halvorsen")
    opened = ok(send(x, "/v1/exceptions", {
        "exam_id": made["id"], "decision_id": gap["id"], "gap": "vendor_revision", "owner_id": owner,
        "interim_protection": "Second underwriter reviews", "due": "2026-12-31"}, CCO))

    first = only(n for n in notices(x, CCO) if n["event"] == "missing_evidence")
    assert (first["stage"], first["audience"], first["assignee"]) == (0, "compliance", "Soren Halvorsen")
    # A technician cannot read an examination. What reaches the route, and what IT reads of the notice, names no
    # decision and no person, and leads nowhere IT cannot go.
    for_it = only(n for n in notices(x, OP) if n["event"] == "missing_evidence")
    assert (for_it["id"], for_it["state"], for_it["destination"], for_it["assignee"]) == (first["id"], "accepted", None, None)
    posted = only(m for m in sinks(x)["slack"].received if "EXC-" in m["text"])
    for text in (json.dumps(for_it), posted["text"]):
        assert rf.DECLINED_NO_REVISION not in text and "Soren" not in text and "vendor" not in text.lower()
    assert rf.DECLINED_NO_REVISION in first["text"] and first["destination"] == f"/exception/{opened['id']}"
    at(x, 60 * 24 * 2)                                           # one day before it is due
    ok(send(x, "/v1/notifications/dispatch", {}))
    at(x, 60 * 24 * 4)                                           # past due
    ok(send(x, "/v1/notifications/dispatch", {}))
    stages = sorted(n["stage"] for n in notices(x, CCO) if n["event"] == "missing_evidence")
    assert stages == [0, 1, 2]
    overdue = only(n for n in notices(x, CCO) if n["event"] == "missing_evidence" and n["stage"] == 2)
    assert overdue["urgency"] == "high" and "overdue" in overdue["text"].lower()
    assert read(x, f"/v1/exceptions/{opened['id']}", CCO)["overdue"] is True

    # Accepting the risk until a date is a decision. It supplies no evidence and passes nothing.
    accepted = ok(send(x, f"/v1/exceptions/{opened['id']}/decision",
                       {"expected_revision": opened["revision"] , "outcome": "risk_accepted", "until": "2027-03-31",
                        "note": "The vendor confirms the revision in writing by March"}, CCO))
    assert (accepted["state"], accepted["accepted_until"], accepted["evidence_on_record"]) == (
        "risk_accepted", "2027-03-31", False)
    gaps = read(x, f"/v1/exams/{made['id']}/gaps", CCO)
    listed = only(d for d in gaps["decisions"] if d["ref"] == rf.DECLINED_NO_REVISION)
    assert (gaps["supported"], listed["supported"], listed["exception"]["state"]) == (9, False, "risk_accepted")
    assert "vendor_revision" in listed["missing"] and "accepted" in gaps["statement"]
    # It cannot be closed as resolved while the record still lacks the revision.
    assert err(send(x, f"/v1/exceptions/{opened['id']}/closure",
                    {"expected_revision": accepted["revision"], "note": "Done"}, CCO)) == (409, "evidence_missing")
    assert err(send(x, f"/v1/exceptions/{opened['id']}/decision",
                    {"expected_revision": accepted["revision"], "outcome": "passed"}, CCO)) == (400, "invalid_request")
    # The acceptance lapses on its date and the case is open again, overdue.
    at(x, 60 * 24 * 100)
    assert read(x, f"/v1/exceptions/{opened['id']}", CCO)["state"] == "open"


# --- DG-C05: a reproducible sample ------------------------------------------------------------------------------

def test_dg02c_c05_a_frozen_sample_reruns_to_the_same_ids_and_later_additions_are_a_separate_delta(x):
    made = ok(exam(x))
    snap = ok(frozen(x, made["id"], exclusions=[{"ref": "UWD-0433", "reason": "Withdrawn by the applicant"}]))
    assert snap["snapshot"] == "EX-21:r1" and snap["method"] == "random" and snap["seed"] == "EX-21-seed-7"
    assert snap["population"]["count"] == 19 and len(snap["selected"]) == 12
    assert snap["exclusions"] == [{"ref": "UWD-0433", "reason": "Withdrawn by the applicant"}]
    assert "UWD-0433" not in snap["selected"] and snap["frozen_by"] == AUD and snap["frozen_at"] == t()
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", snap["evidence_digest"]) and snap["filter"] == {}
    assert snap["rerun"] == {"matches": True, "selected": snap["selected"]}
    assert snap["delta"] == {"added": [], "removed": [], "evidence_changed": []}

    # The same request again draws the same decisions. A different seed is a different, separate snapshot.
    other = ok(frozen(x, made["id"], seed="another-seed"))
    assert other["snapshot"] == "EX-21:r2" and other["selected"] != snap["selected"]
    assert read(x, f"/v1/samples/{snap['id']}", AUD)["selected"] == snap["selected"]

    # A decision that arrives later is not slipped into the frozen population. It is listed as a delta.
    at(x, 60)
    rf.add_decisions(x.store, x.ws, [("UWD-1201", "declined", "UW-07")], x.clock())
    later = read(x, f"/v1/samples/{snap['id']}", AUD)
    assert later["selected"] == snap["selected"] and later["population"] == snap["population"]
    assert later["delta"]["added"] == ["UWD-1201"] and later["rerun"]["matches"] is True
    population = read(x, f"/v1/exams/{made['id']}/population", AUD)
    # The review reports the sample it relies on: the first one frozen, until a compliance officer marks another.
    assert population["frozen"] is True and population["snapshot"] == "EX-21:r1"
    # The auditor freezes a sample and edits nothing that operations own.
    assert context_for_principal(x.store, AUD, workspace=x.ws).permissions & {"inventory.import", "retirement.manage", "compliance.manage",
                                                    "matters.manage", "routes.manage"} == set()
    assert err(frozen(x, made["id"], who=OP)) == (403, "forbidden")
    assert err(frozen(x, made["id"], method="judgment", seed=None, size=None, selected=["UWD-0412"])) == (400, "invalid_request")
    assert err(frozen(x, made["id"], size=500)) == (400, "invalid_request")


# --- DG-C06: a document request list ------------------------------------------------------------------------------

def test_dg02c_c06_each_requested_item_has_its_owner_date_status_redaction_and_delivery_record(x):
    made = ok(exam(x))
    owner = only(p["id"] for p in read(x, "/v1/owners", CCO)["owners"] if p["display_name"] == "Tomas Lindqvist")

    def ask(scope: str, key: str, who: str = CCO, **over):
        return send(x, "/v1/evidence-requests/drafts", {"exam_id": made["id"], "scope": scope, "assignee_id": owner,
                                                        "due": "2027-01-08", "operation_key": key, **over}, who)

    def step(item: dict, status_: str, who: str = CCO, **more):
        return send(x, f"/v1/evidence-requests/{item['id']}/status",
                    {"expected_revision": item["revision"], "status": status_, **more}, who)

    a = ok(ask("Model validation report for the pricing assistant, 2026", "pbc-1"))
    b = ok(ask("Notice templates in force during the period", "pbc-2"))
    c = ok(ask("Vendor score release notes, 2026", "pbc-3"))
    assert (a["status"], a["sent"], a["assignee"]["name"], a["due"]) == ("draft", False, "Tomas Lindqvist", "2027-01-08")
    assert ok(ask("Model validation report for the pricing assistant, 2026", "pbc-1"))["id"] == a["id"]
    # A draft asks nobody. A person confirms it in the console, and only then is it a request.
    a, b, c = (ok(step(i, "requested")) for i in (a, b, c))
    a = ok(step(a, "received", reference="DOC-7781 in the document system"))
    b = ok(step(b, "received", reference="DOC-7790 in the document system"))
    assert err(step(a, "produced")) == (400, "invalid_request")            # a production is its own record
    a = ok(step(a, "approved", redaction="identifiers_removed"))
    assert (a["status"], a["redaction"], a["approved_by"]) == ("approved", "identifiers_removed", CCO)
    assert err(step(b, "approved")) == (400, "invalid_request")            # no approval without a redaction profile

    # A partial production says what went and keeps what did not in view.
    out = ok(send(x, f"/v1/exams/{made['id']}/productions", {"recipient": "Examiner (synthetic)", "note": "First set"}, CCO))
    manifest = out["productions"][-1]
    assert manifest["partial"] is True and manifest["sent"] is False and manifest["digest"].startswith("sha256:")
    assert [i["scope"] for i in manifest["produced"]] == [a["scope"]]
    assert sorted(i["scope"] for i in manifest["missing"]) == sorted([b["scope"], c["scope"]])
    items = {i["id"]: i for i in out["items"]}
    assert items[a["id"]]["status"] == "produced" and items[a["id"]]["delivery"]["recipient"] == "Examiner (synthetic)"
    assert items[b["id"]]["status"] == "received" and items[c["id"]]["status"] == "requested"
    assert out["summary"] == {"requested": 3, "produced": 1, "missing": 2}
    # The same list for the auditor, who changes none of it. An assistant can draft and nothing more.
    assert read(x, f"/v1/exams/{made['id']}/requests", AUD)["summary"] == out["summary"]
    assert err(step(items[b["id"]], "approved", who=AUD, redaction="none")) == (403, "forbidden")
    listed, (drafted,) = mcp(x, CCO, [("evidence_request_draft", {
        "exam_id": made["id"], "scope": "Complaint log extract", "assignee_id": owner, "due": "2027-01-15",
        "operation_key": "pbc-9"})], x.ws)
    assert not drafted.isError and drafted.structuredContent["status"] == "draft" and drafted.structuredContent["sent"] is False
    assert not [n for n in listed if re.search(r"request_status|production|exception_|sample_freeze|exam_open", n)]


# --- across the slice ---------------------------------------------------------------------------------------------

def test_dg02c_the_new_writes_change_only_this_workspaces_records_and_no_sample_sign_in_can_make_one(x):
    made = ok(exam(x))
    opened = matter(x)
    writes = [op for op in OPERATIONS if op.method == "POST" and re.search(
        r"matter|hold|notification|attention|exam|exception|evidence-request|sample", op.path)]
    assert len(writes) >= 14
    other = create(x, OP2, "Elsewhere")
    for op in writes:
        path = re.sub(r"{[a-z_]+}", lambda m: {"{matter_id}": opened["id"], "{exam_id}": made["id"]}.get(
            m.group(0), "ntc_" + "0" * 20), op.path)
        for sample in ("acct-tech", "ins-cco", "ins-counsel", "ins-audit"):
            assert x.client.post(path, json={}, headers={"Authorization": f"Bearer local-fixture-{sample}"}).status_code == 403, (op.name, sample)
        assert op.name not in MCP_TOOLS or op.name == "evidence_request_draft", op.name
    # Another workspace finds none of it, by id or by list.
    assert status(x, f"/v1/exams/{made['id']}/gaps", OP2, other) in ((403, "forbidden"), (404, "not_found"))
    assert read(x, "/v1/notifications/deliveries", OP2, other)["notices"] == []
    assert x.store.events(other, "matter_opened") == [] and x.store.events(other, "exam_opened") == []
    # The regulated sample shows the same screens' state, seeded, and still takes no write.
    assert read(x, "/v1/matters", "ins-counsel")["matters"][0]["holds"][0]["bindings"]
    assert [n for n in read(x, "/v1/notifications/deliveries", "ins-it")["notices"] if n["attempts"]]
    assert read(x, "/v1/exceptions", "ins-cco")["cases"] and read(x, "/v1/me/attention", "ins-it")["items"]


def test_dg02c_the_practice_sources_reach_an_operator_workspace_by_a_local_command_and_no_other_way(tmp_path, monkeypatch, capsys):
    from deputyguard import admin
    from test_dg02 import _demo, imp, installs

    first = _demo(tmp_path, monkeypatch)
    empty, used = create(first, name="Practice"), create(first, OP2, "In use")
    ok(imp(first, installs("ChatGPT", range(1, 4)), key=OP2))
    first.store.close()

    # The kind of practice data is named: a workspace that has not said what it is never arrives as an insurer
    # by a guess (gap G-119).
    assert admin.main(["practice", empty]) == 1 and "what kind of organisation" in capsys.readouterr().err
    assert admin.main(["practice", empty, "insurer"]) == 0
    assert "invented" in capsys.readouterr().out
    # Nothing of a workspace's own is replaced, and a sample workspace is nobody's to load into.
    for refused in (["practice", used, "insurer"], ["practice", "acct", "insurer"],
                    ["practice", "ws-0000000000000000", "insurer"]):
        assert admin.main(refused) == 1, refused
    assert capsys.readouterr().err.count("Refused:") == 3

    second = _demo(tmp_path, monkeypatch)
    assert len(read(second, "/v1/agents", limit=200)["agents"]) >= 17
    assert second.store.events(empty, "exam_opened") == [] and second.store.events(empty, "matter_opened") == []
    assert today(second, OP2)["summary"]["devices_managed"] == 3
    # No route and no tool loads a fixture. Since DG-07 three operations ask a connected connector to read. Each
    # takes a key from the fixed catalog or a case and nothing else, and what a source answers is set by a local
    # command only.
    assert not [op.name for op in OPERATIONS if re.search(r"practice|seed|fixture", op.name + op.path)]
    reads = {op.name: [p.name for p in op.params] for op in OPERATIONS if "collect" in op.name + op.path}
    assert reads == {"connector_collect": ["key"], "quarantine_collect": ["case_id"],
                     "retirement_collect": ["case_id"], "destruction_collect": ["case_id"]}   # the last: gap G-104
    second.store.close()


def test_dg02c_nothing_is_sent_anywhere_and_no_text_claims_otherwise(r):
    approved(r)
    ok(routes(r, TEAMS, SLACK)) and ok(trial(r, "primary")) and ok(trial(r, "fallback"))
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))
    page = read(r, "/v1/notifications/deliveries")
    assert page["simulated"] is True and "sends nothing" in page["says"]
    assert all(n["sent"] is False for n in page["notices"])
    body = json.dumps(page) + json.dumps(read(r, "/v1/notifications/routes")) + json.dumps(read(r, f"/v1/matters/{opened['id']}", LEGAL))
    for banned in ("fully compliant", "100% safe", "all traces erased", "notified the regulator", "preserved everywhere"):
        assert banned not in body.lower()
    import deputyguard.notify as notify
    source = open(notify.__file__, encoding="utf-8").read()
    assert not re.search(r"\b(httpx|requests|urllib|socket|smtplib|aiohttp)\b", source)


def test_dg02c_console_counsel_places_a_hold_it_reads_a_neutral_block_and_a_backup_route_delivers(browser):
    seen = browser["dg02c"]
    # A new hold starts with nobody told: DeputyGuard sends nothing, and counsel records each step by hand.
    assert seen["hold_state"] == "In force" and seen["bindings"] == ["Not yet sent", "Not yet sent"]
    assert seen["it_restriction"] == "Preservation required. Contact Legal."
    assert seen["it_sees_title"] is False and seen["it_matter_page"] == "Not available"
    assert seen["route_states"] == ["Teams · failed: app not installed", "Slack · accepted"]
    assert seen["attention_before"] == "Not yet marked as seen" and seen["attention_after"].startswith("Seen by ")
    assert seen["attention_rows"] == 0                    # said once, in the alerts strip, and not as a row as well
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert set(seen["writes"]) <= set(seen["allowed_writes"])


def test_dg02c_console_compliance_freezes_a_sample_opens_an_exception_and_records_a_partial_production(browser):
    seen = browser["dg02c"]
    assert seen["snapshot"] == "EX-21:r1" and seen["sample"].startswith("9 of 12 sampled decisions")
    assert seen["exception_state"] == "Open" and seen["exception_after"] == "Risk accepted until Wed 31 Mar 2027"
    assert seen["still_a_gap"] is True
    assert seen["production"] == "Partial production · 1 produced, 1 missing"
    # Print, and the one thing an auditor may record: a sample, previewed first and then confirmed.
    assert seen["auditor_buttons"] == ["Print or save as PDF", "Preview the sample"]
