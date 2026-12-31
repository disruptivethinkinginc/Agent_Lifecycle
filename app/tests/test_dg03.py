"""DG-03 acceptance: access proposals, backup owners, transfer acceptance, approvals, material change
review and retirement contracts.

Exit condition: a new external send path invalidates a pending approval, and requested, approved and
actual access remain distinct. Everything is synthetic. Nothing here grants, changes or removes access
anywhere: a proposal is a draft, an approval is a record, and what is actually in place is only ever
what a source reports.
"""
from __future__ import annotations

import json
import re

import pytest

from deputyguard import accounts
from deputyguard.operations import (CASE_TOOLS, CLOCK_TOOLS, COMPLIANCE_TOOLS, DESTRUCTION_TOOLS, MCP_TOOLS, OPEN_TOOLS,
                                    OPERATIONS)

from conftest import (CASE_WRITES, COMPLIANCE_WRITES, CONNECTOR_WRITES, DESTRUCTION_WRITES, RETIREMENT_WRITES,
                      only)
from test_dg02 import (OP, OP2, _demo, asset_id, auth, create, events, imp, mcp, ok, person_id, plan, read,
                       send, status, today)
from test_dg02 import register as _register
from test_dg02 import roster as _roster
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)

REV = "reviewer"
# Collected within the week before the fixed clock, so every source is current unless a test moves the clock.
W1, W2, W3 = "2026-12-22T08:00:00Z", "2026-12-24T08:00:00Z", "2026-12-26T08:00:00Z"


def roster(world, rows=None, at: str = W1, key: str = OP):
    return _roster(world, rows, at, key)


def register(world, rows=None, at: str = W1, key: str = OP, **extra):
    return _register(world, rows, at, key, **extra)


READS = ("findings_list", "agents_list", "agent_dependencies", "owner_impact", "changes_list", "change_compare")
CANARY = "ZQ-CANARY-7716"
LATER = "2026-12-28T12:00:00Z"


def grant(asset: str, resource: str, operation: str, **fields) -> dict:
    return {"asset_key": asset, "resource": resource, "operation": operation, **fields}


FOLDER = [grant("A-1", "share-invoices", "read", resource_name="Invoices folder"),
          grant("A-2", "share-invoices", "read", resource_name="Invoices folder")]
LEDGER_WRITE = grant("A-1", "ledger", "write", resource_name="Accounts ledger")
LEDGER_DELETE = grant("A-1", "ledger", "delete", resource_name="Accounts ledger")
SEND_OUT = grant("A-1", "mail-out", "send", resource_name="Outside recipients", resource_type="external")


def access(world, rows, at: str, key: str = OP, **extra):
    return imp(world, rows, at, "access", "access_grants", key, **extra)


def err(response) -> tuple[int, str | None]:
    return response.status_code, (response.json().get("error") or {}).get("code")


@pytest.fixture
def pro(w):  # noqa: F811
    """A Professional operator workspace with a roster, a register, a first access export and a reviewer."""
    w.ws = create(w)
    plan(w, w.ws, "Professional")
    roster(w)
    assert register(w).status_code == 200
    ok(access(w, FOLDER, W1))
    accounts.grant(w.store, w.ws, REV, "reviewer", actor="fixture", now=w.clock())
    w.a1, w.a2 = asset_id(w, "A-1"), asset_id(w, "A-2")
    w.ana, w.cy = person_id(w, "P-1"), person_id(w, "P-3")
    return w


def accept(world, asset: str, person: str, role: str = "owner", who: str = OP, **over):
    ok(send(world, f"/v1/assets/{asset}/owner", {"owner_id": person, "role": role}, who))
    body = {"role": role, "response": "accept", "note": "Confirmed in person", **over}
    if role == "owner":
        body.setdefault("next_review", "2027-06-30")
    return send(world, f"/v1/assets/{asset}/owner/response", body, who)


@pytest.fixture
def owned(pro):
    """The same workspace once Ana Ruiz has accepted the invoice matcher."""
    ok(accept(pro, pro.a1, pro.ana))
    return pro


def proposal(world, key: str = "k1", **over) -> dict:
    body = {"operation_key": key, "asset_id": world.a1, "resource": "ledger", "resource_name": "Accounts ledger",
            "operations": ["write"], "purpose": "Post matched invoices to the ledger", "data_sensitivity": "internal",
            "expires_on": "2027-03-31", "owner_id": world.ana, "verifier_id": world.cy,
            "exit_action": "Remove this automation's write grant on the ledger"}
    body.update(over)
    return {k: v for k, v in body.items() if v is not None}


def propose(world, key: str = "k1", who: str = OP, **over):
    return send(world, "/v1/access-requests", proposal(world, key, **over), who)


def get(world, request_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/access-requests/{request_id}", who)


def submit(world, request_id: str, who: str = OP):
    return send(world, f"/v1/access-requests/{request_id}/submit", {"expected_revision": get(world, request_id, who)["revision"]}, who)


def decide(world, request_id: str, decision: str = "approve", who: str = REV, **over):
    body = {"expected_revision": get(world, request_id, who)["revision"], "decision": decision, **over}
    return send(world, f"/v1/access-requests/{request_id}/decision", body, who)


def in_review(world, key: str = "k1", **over) -> str:
    request_id = ok(propose(world, key, **over))["id"]
    assert ok(submit(world, request_id))["state"] == "in_review"
    return request_id


def approved(world, key: str = "k1", approve: list[str] | None = None, **over) -> str:
    request_id = in_review(world, key, **over)
    extra = {"operations": approve} if approve else {}
    assert ok(decide(world, request_id, **extra))["state"] == "approved"
    return request_id


def rule(page: dict, name: str, section: str = "needs_decision") -> list[dict]:
    return [f for f in page[section] if f["rule"] == name]


def can_do(world, asset: str) -> list[tuple]:
    return sorted((c["action"], c["resource"]["display_name"], c["certainty"])
                  for c in read(world, f"/v1/assets/{asset}")["can_do"])


# --- DG03-01: the access export -------------------------------------------------------------------------

def test_dg03_01_an_access_export_says_what_an_asset_could_do_and_nothing_about_what_it_did(pro):
    card = read(pro, f"/v1/assets/{pro.a1}")
    path = only(card["can_do"])
    assert (path["action"], path["resource"]["display_name"], path["certainty"], path["external"]) == (
        "read", "Invoices folder", "confirmed", False)
    assert path["observed"] is False and path["label"] == "Could reach it, not seen doing so"      # a grant is not a use
    assert path["new_since_baseline"] is False and card["has_done"]["operations"] == []
    assert rule(today(pro), "material_access_change") == []
    offered = {s["format"]: (s["source"], s["label"]) for s in read(pro, "/v1/workspace")["imports"]["sources"]}
    assert offered["access_grants"] == ("access", "Access export")

    # Text in a cell is data. Markup comes back as the text it is, and a secret-looking value is not stored.
    hostile = FOLDER + [grant("A-1", "wiki", "read", resource_name='<img src=x onerror="alert(1)">'),
                        grant("A-1", "vault", "read", resource_name=f"password = {CANARY}hunter2")]
    result = ok(access(pro, hostile, W2))
    assert result["complete"] is False and sum(result["rejected"].values()) == 1
    names = [c["resource"]["display_name"] for c in read(pro, f"/v1/assets/{pro.a1}")["can_do"]]
    assert '<img src=x onerror="alert(1)">' in names
    assert CANARY not in json.dumps([e.payload for e in events(pro, pro.ws)]) + pro.client.get(
        "/v1/reports/inventory.csv", headers=auth(OP)).text


def test_dg03_01_the_access_export_is_not_an_inventory_source_and_needs_no_plan(w):  # noqa: F811
    create(w)                                                                      # a Free workspace
    roster(w)
    assert register(w).status_code == 200
    ok(imp(w, [{"device_id": "D-001", "product": "ChatGPT"}], W1))                 # the one inventory source
    assert ok(access(w, FOLDER, W1))["baseline"] is True
    assert ok(access(w, FOLDER + [SEND_OUT], W2))["complete"] is True
    change = only(rule(today(w), "material_access_change"))                        # a known risk on every plan
    assert change["title"] == "Invoice matcher can now send outside the company"
    assert change["confidence"] == "potential" and "No sending has been observed" in change["detail"]


# --- DG03-02: a proposal is a draft ---------------------------------------------------------------------

def test_dg03_02_a_proposal_is_a_draft_and_changes_nothing(owned):
    before = (can_do(owned, owned.a1), today(owned)["needs_decision"], len(owned.store.observations(owned.ws)))

    draft = ok(propose(owned))

    assert re.fullmatch(r"req_[0-9a-f]{20}", draft["id"]) and (draft["state"], draft["revision"]) == ("draft", 1)
    assert draft["asset"] == {"id": owned.a1, "name": "Invoice matcher"}
    assert draft["resource"]["ref"] == "ledger" and draft["resource"]["name"] == "Accounts ledger"
    assert draft["requested"]["operations"] == ["write"] and draft["requested"]["expires_on"] == "2027-03-31"
    assert (draft["requested"]["by"], draft["requested"]["client"]) == (OP, "rest")
    assert draft["approved"] is None and draft["actual"]["operations"] == []
    assert draft["actual"]["status"] == "not_in_place"
    assert draft["owner"]["name"] == "Ana Ruiz" and draft["verifier"]["name"] == "Cy Okoro"
    assert draft["exit_action"] == "Remove this automation's write grant on the ledger"
    assert draft["context"]["console"] == f"/#/requests/{draft['id']}"
    assert (can_do(owned, owned.a1), today(owned)["needs_decision"], len(owned.store.observations(owned.ws))) == before
    assert get(owned, draft["id"]) == {**draft, "replayed": False}
    listed = read(owned, "/v1/access-requests")
    assert [(r["id"], r["state"]) for r in listed["requests"]] == [(draft["id"], "draft")]
    assert listed["can_propose"] is True and listed["can_decide"] is False

    # The same key with the same body is the same proposal. The same key with another body is refused.
    kept = len(events(owned, owned.ws))
    again = ok(propose(owned))
    assert again["id"] == draft["id"] and again["replayed"] is True and len(events(owned, owned.ws)) == kept
    assert err(propose(owned, operations=["write", "delete"])) == (409, "key_conflict")
    assert len(events(owned, owned.ws)) == kept


@pytest.mark.parametrize("change", [
    {"expires_on": None}, {"expires_on": "2026-12-01"}, {"expires_on": "2028-06-30"}, {"expires_on": "soon"},
    {"operations": []}, {"operations": ["admin"]}, {"operations": ["write", "write"]}, {"operations": "write"},
    {"purpose": None}, {"purpose": "   "}, {"exit_action": None}, {"data_sensitivity": "everything"},
    {"resource": "has spaces"}, {"operation_key": "bad key!"}, {"operation_key": None},
    {"token": "anything"}, {"password": "anything"}, {"approved": True}, {"state": "approved"}, {"edition": "Premium"},
])
def test_dg03_02_an_unbounded_or_malformed_proposal_is_refused_and_leaves_nothing(owned, change):
    kept = len(events(owned, owned.ws))
    assert propose(owned, **change).status_code == 400
    assert len(events(owned, owned.ws)) == kept and read(owned, "/v1/access-requests")["requests"] == []


def test_dg03_02_a_proposal_never_carries_a_secret_and_names_real_people_and_assets(owned):
    kept = len(events(owned, owned.ws))
    for field in ("purpose", "exit_action", "narrower_reason", "resource_name"):
        refused = propose(owned, **{field: f"api_key = {CANARY}abcdef"})
        assert refused.status_code == 400 and CANARY not in refused.text, field
    bo = person_id(owned, "P-2")                                    # left on 30 November
    assert propose(owned, owner_id=bo).status_code == 400
    assert propose(owned, verifier_id=bo).status_code == 400
    for missing in ({"asset_id": "agt_" + "0" * 20}, {"asset_id": "not-an-id"}, {"owner_id": "per_" + "0" * 20}):
        assert propose(owned, **missing).status_code == 404, missing
    assert len(events(owned, owned.ws)) == kept
    assert CANARY not in json.dumps([e.payload for e in events(owned, owned.ws)])


def test_dg03_02_the_mcp_tool_drafts_the_same_proposal_and_can_do_nothing_more(owned):
    listed, (made,) = mcp(owned, OP, [("access_propose", proposal(owned, "k-mcp"))])

    # Everything an assistant can be offered, less the four reads that need the compliance role.
    assert listed == [*READS, "access_propose", *CASE_TOOLS, *OPEN_TOOLS]
    assert tuple(listed) == tuple(n for n in MCP_TOOLS
                                  if n not in CLOCK_TOOLS and n not in DESTRUCTION_TOOLS      # Premium only
                                  and (n not in COMPLIANCE_TOOLS or n in OPEN_TOOLS))
    draft = made.structuredContent
    assert not made.isError and (draft["state"], draft["requested"]["client"]) == ("draft", "mcp")
    assert get(owned, draft["id"]) == {**draft, "replayed": False}
    assert ok(propose(owned, "k-mcp"))["replayed"] is True               # one proposal, whichever client asked
    # Nothing on the MCP surface submits, decides, withdraws, approves or removes. What writes records a draft,
    # (DG-04) a list of readings to ask for, (DG-03C) a report preview for a named person to review, or (DG-06)
    # a draft destruction case that someone else has to clear.
    writes = {op.name for op in OPERATIONS if op.method == "POST"}
    assert writes & set(MCP_TOOLS) == {"access_propose", "quarantine_request", "quarantine_recheck",
                                       "quarantine_release_draft", "evidence_request_draft", "report_preview",
                                       "destruction_request"}
    assert not [name for name in MCP_TOOLS
                if re.search(r"submit|decid|approv|withdraw|delete|remove|execute|confirm|close", name)]
    _, (refused,) = mcp(owned, OP, [("access_request_decide", {"request_id": draft["id"], "decision": "approve"})])
    assert refused.isError and get(owned, draft["id"])["state"] == "draft"
    # A reviewer and a sample sign-in are offered the reads, the case reads among them, and no way to draft.
    case_reads = ["quarantine_preview", "quarantine_status", "quarantine_disposition_preview",
                  "retirement_preview", "case_status"]
    offered = [*READS, *case_reads, *OPEN_TOOLS]
    assert mcp(owned, REV, [])[0] == offered and mcp(owned, "acct-tech", [])[0] == offered
    _, (blocked,) = mcp(owned, REV, [("access_propose", proposal(owned, "k-rev"))])
    assert blocked.isError and blocked.structuredContent["error"]["code"] == "forbidden"


# --- DG03-03: evaluate ----------------------------------------------------------------------------------

def test_dg03_03_the_draft_is_set_against_what_the_asset_holds_today(owned):
    draft = ok(propose(owned, resource="share-invoices", resource_name=None, operations=["read", "write"]))

    assessed = draft["evaluation"]
    assert assessed["additional"] == ["write"] and assessed["already_held"] == ["read"]
    assert assessed["shared_with"] == ["Timesheet reminder"]             # another asset reaches the same folder
    assert assessed["material"] is True and "independent approver" in assessed["needs"]
    assert draft["resource"]["name"] == "Invoices folder"                 # the source's own name for it
    assert draft["actual"]["operations"] == ["read"] and draft["actual"]["status"] == "not_in_place"
    quiet = ok(propose(owned, "k2", resource="new-share", resource_name="Scans", operations=["read"]))["evaluation"]
    assert quiet["additional"] == ["read"] and quiet["already_held"] == [] and quiet["shared_with"] == []
    assert quiet["material"] is False


# --- DG03-04: submit and decide -------------------------------------------------------------------------

def test_dg03_04_a_reviewer_who_did_not_ask_decides_and_may_approve_less_than_was_asked(owned):
    draft = ok(propose(owned, operations=["write", "delete"]))
    assert err(send(owned, f"/v1/access-requests/{draft['id']}/submit", {"expected_revision": 7})) == (
        409, "stale_revision")
    assert err(decide(owned, draft["id"])) == (409, "not_pending")       # a draft is not before a reviewer
    sent = ok(submit(owned, draft["id"]))
    assert (sent["state"], sent["revision"]) == ("in_review", 2)
    assert read(owned, "/v1/access-requests", REV)["can_decide"] is True

    assert err(decide(owned, draft["id"], operations=["send"])) == (400, "invalid_request")     # never more than asked
    assert err(decide(owned, draft["id"], approved_by="someone")) == (400, "invalid_request")
    assert err(send(owned, f"/v1/access-requests/{draft['id']}/decision",
                    {"expected_revision": 1, "decision": "approve"}, REV)) == (409, "stale_revision")
    done = ok(decide(owned, draft["id"], operations=["write"], note="Write only. Deleting was not justified."))

    assert (done["state"], done["revision"]) == ("approved", 3)
    assert done["requested"]["operations"] == ["delete", "write"] and done["approved"]["operations"] == ["write"]
    assert (done["approved"]["by"], done["approved"]["until"]) == (REV, "2027-03-31")
    assert done["actual"]["operations"] == [] and done["actual"]["status"] == "not_in_place"
    assert "not the same as in place" in done["actual"]["statement"]
    assert can_do(owned, owned.a1) == [("read", "Invoices folder", "confirmed")]    # approving granted nothing
    assert [h["type"] for h in done["history"]] == ["proposed", "submitted", "approved"]
    assert err(decide(owned, draft["id"], "reject", note="Too late")) == (409, "not_pending")
    assert err(decide(owned, draft["id"], "reject")) == (400, "invalid_request")       # a refusal says why

    other = in_review(owned, "k2", resource="scans", resource_name="Scans", operations=["read"])
    assert ok(decide(owned, other, "reject", note="Use the shared folder instead"))["state"] == "rejected"
    third = in_review(owned, "k3", resource="scans", resource_name="Scans", operations=["read"])
    assert ok(decide(owned, third, "request_changes", note="Say why"))["state"] == "changes_requested"
    assert err(decide(owned, third, "approve")) == (409, "not_pending")
    assert err(decide(owned, in_review(owned, "k4"), "maybe")) == (400, "invalid_request")


def test_dg03_04_nobody_approves_their_own_request_under_any_role(owned):
    accounts.grant(owned.store, owned.ws, OP2, "technician", actor="fixture", now=owned.clock())
    mine = ok(propose(owned, "k-op2", who=OP2))["id"]
    assert ok(submit(owned, mine, OP2))["state"] == "in_review"

    # A technician has no say in a decision at all, their own request or anyone else's.
    assert err(decide(owned, mine, who=OP2)) == (403, "forbidden")
    assert err(decide(owned, mine, who=OP)) == (403, "forbidden")
    # The same person, later given the reviewer role, still cannot decide what they asked for.
    accounts.revoke(owned.store, owned.ws, OP2, actor="fixture", now=owned.clock())
    accounts.grant(owned.store, owned.ws, OP2, "reviewer", actor="fixture", now=owned.clock())
    refused = decide(owned, mine, who=OP2)
    assert err(refused) == (403, "self_approval")
    after = get(owned, mine)
    assert after["state"] == "in_review" and after["approved"] is None
    attempt = after["history"][-1]
    assert (attempt["type"], attempt["by"]) == ("decision_refused", OP2)        # the attempt is on the record
    assert ok(decide(owned, mine, who=REV))["approved"]["by"] == REV            # someone else can

    # A reviewer cannot propose, a viewer and a sample sign-in can do none of it.
    assert err(propose(owned, "k-rev", who=REV)) == (403, "forbidden")
    for who in ("acct-tech", "lab-tech"):
        assert err(propose(owned, "k-s", who=who)) == (403, "forbidden")
        assert owned.client.post(f"/v1/access-requests/{mine}/decision", headers=auth(who),
                                 json={"expected_revision": 1, "decision": "approve"}).status_code == 403


def test_dg03_04_an_asset_without_an_accountable_owner_cannot_be_approved(pro):
    request_id = in_review(pro)                     # the register still names Bo Lind, who has left

    assert err(decide(pro, request_id)) == (409, "owner_required")
    assert get(pro, request_id)["state"] == "in_review"
    ok(accept(pro, pro.a1, pro.ana))
    assert ok(decide(pro, request_id))["state"] == "approved"


# --- DG03-05: a material change invalidates what was pending --------------------------------------------

def test_dg03_05_a_new_external_send_path_invalidates_a_pending_approval(owned):
    request_id = in_review(owned)

    ok(access(owned, FOLDER, W2))                                   # the same access again changes nothing
    assert get(owned, request_id)["state"] == "in_review"
    ok(access(owned, FOLDER + [SEND_OUT], W3))

    after = get(owned, request_id)
    assert after["state"] == "invalidated"
    assert after["invalidated"]["reasons"] == ["Invoice matcher can now send to Outside recipients, outside the company."]
    assert after["history"][-1]["type"] == "invalidated"
    assert err(decide(owned, request_id)) == (409, "approval_invalidated")
    assert get(owned, request_id)["state"] == "invalidated" and get(owned, request_id)["approved"] is None
    page = today(owned)
    assert only(rule(page, "material_access_change"))["title"] == "Invoice matcher can now send outside the company"
    note = only(page["access_requests"])
    assert (note["id"], note["state"]) == (request_id, "invalidated") and "Propose it again" in note["next_step"]

    # It stays invalidated when the path later goes away: the reviewer was shown a different state.
    owned.clock.set("2027-01-12T14:00:00Z")
    ok(access(owned, FOLDER, "2027-01-04T08:00:00Z"))
    ok(access(owned, FOLDER, "2027-01-11T08:00:00Z"))
    assert rule(today(owned), "material_access_change") == []
    assert get(owned, request_id)["state"] == "invalidated"
    # A fresh proposal, made against the state as it is now, can be decided.
    assert ok(decide(owned, in_review(owned, "k2")))["state"] == "approved"


def test_dg03_05_an_approval_not_yet_in_place_is_invalidated_too_and_small_changes_invalidate_nothing(owned):
    waiting = approved(owned)                                                       # write to the ledger
    reading = in_review(owned, "k2", resource="hr-share", resource_name="HR share", operations=["read"])

    # A plain read of something that is not sensitive is not a material change.
    ok(access(owned, FOLDER + [grant("A-1", "wiki", "read", resource_name="Team wiki")], W2))
    assert (get(owned, waiting)["state"], get(owned, reading)["state"]) == ("approved", "in_review")
    # Another asset's change is not this asset's change.
    ok(access(owned, FOLDER + [grant("A-1", "wiki", "read", resource_name="Team wiki"),
                               grant("A-2", "mail-out", "send", resource_type="external")], W3))
    assert (get(owned, waiting)["state"], get(owned, reading)["state"]) == ("approved", "in_review")
    # A newly discovered write capability invalidates a pending read-only approval, and the approved one.
    ok(access(owned, FOLDER + [grant("A-1", "wiki", "write", resource_name="Team wiki")], LATER))
    for request_id in (waiting, reading):
        after = get(owned, request_id)
        assert after["state"] == "invalidated", request_id
        assert after["invalidated"]["reasons"] == ["Invoice matcher can now write to Team wiki."]
    assert get(owned, waiting)["approved"]["operations"] == ["write"]               # the record of it is kept


# --- DG03-06: requested, approved and actual ------------------------------------------------------------

def test_dg03_06_requested_approved_and_actual_access_stay_three_separate_records(owned):
    request_id = approved(owned, operations=["write", "delete"], approve=["write"])

    def three() -> tuple:
        r = get(owned, request_id)
        return r["requested"]["operations"], r["approved"]["operations"], r["actual"]["operations"], r["actual"]["status"]

    assert three() == (["delete", "write"], ["write"], [], "not_in_place")

    ok(access(owned, FOLDER + [LEDGER_WRITE], W2))                  # the source now reports the grant
    assert three() == (["delete", "write"], ["write"], ["write"], "in_place")
    seen = get(owned, request_id)["actual"]
    assert seen["source"] == "Access export" and seen["as_of"] == W2 and seen["evidence"] and seen["in_use"] == []
    assert rule(today(owned), "material_access_change") == []        # a reviewed approval covers exactly this
    assert today(owned)["access_requests"] == []

    ok(access(owned, FOLDER + [LEDGER_WRITE, LEDGER_DELETE], W3))    # more was granted than was approved
    assert three() == (["delete", "write"], ["write"], ["delete", "write"], "broader_than_approved")
    current = get(owned, request_id)
    assert current["state"] == "approved" and "delete" in current["actual"]["statement"]
    page = today(owned)
    assert only(rule(page, "material_access_change"))["title"] == "Invoice matcher can now delete from Accounts ledger"
    assert only(page["access_requests"])["state"] == "broader_than_approved"

    # A source that is no longer current is the last known state, never confirmation.
    owned.clock.set("2027-02-20T14:00:00Z")
    stale = get(owned, request_id)["actual"]
    assert stale["status"] == "unknown" and stale["operations"] == ["delete", "write"] and "last known" in stale["statement"]


def test_dg03_06_access_without_an_approval_and_access_after_expiry_are_both_reported(owned):
    scans = grant("A-1", "scans", "write", resource_name="Scans")
    refused = in_review(owned, "k1")
    assert ok(decide(owned, refused, "reject", note="Not needed"))["state"] == "rejected"
    granted = approved(owned, "k2", resource="scans", resource_name="Scans", operations=["write"])
    ok(access(owned, FOLDER + [scans], W2))
    assert get(owned, granted)["actual"]["status"] == "in_place"
    assert rule(today(owned), "material_access_change") == [] and today(owned)["access_requests"] == []

    ok(access(owned, FOLDER + [scans, LEDGER_WRITE], W3))             # what was refused is in place anyway

    assert get(owned, refused)["actual"]["status"] == "in_place_without_approval"
    assert get(owned, refused)["state"] == "rejected" and get(owned, refused)["approved"] is None
    page = today(owned)
    assert only(rule(page, "material_access_change"))["title"] == "Invoice matcher can now write to Accounts ledger"
    assert [(n["id"], n["state"]) for n in page["access_requests"]] == [(refused, "in_place_without_approval")]
    # An approval that was already seen in place is not undone by a later, separate change.
    assert (get(owned, granted)["state"], get(owned, granted)["actual"]["status"]) == ("approved", "in_place")

    # The approval ran to 31 March. On 2 April the source still reports the grant: that is escalated.
    owned.clock.set("2027-04-02T14:00:00Z")
    ok(access(owned, FOLDER + [scans, LEDGER_WRITE], "2027-04-01T08:00:00Z"))
    late = get(owned, granted)
    assert (late["state"], late["actual"]["status"]) == ("expired", "still_in_place_after_expiry")
    assert [n["state"] for n in today(owned)["access_requests"] if n["id"] == granted] == ["still_in_place_after_expiry"]
    assert "write Scans" in only(rule(today(owned), "material_access_change"))["detail"]
    assert err(decide(owned, granted)) == (409, "not_pending")


# --- DG03-07: owners, backups, acceptance and keep ------------------------------------------------------

def test_dg03_07_an_owner_is_accountable_only_once_acceptance_is_recorded(pro):
    path = f"/v1/assets/{pro.a1}/owner"
    assert err(send(pro, f"{path}/response", {"role": "owner", "response": "accept", "note": "x",
                                              "next_review": "2027-06-30"})) == (409, "nothing_proposed")
    before = can_do(pro, pro.a1)
    ok(send(pro, path, {"owner_id": pro.ana}))
    assert [f["subject"]["id"] for f in today(pro)["awaiting_acceptance"]] == [pro.a1]

    # Acceptance needs to say how it was confirmed and when the asset is next reviewed.
    for bad in ({"role": "owner", "response": "accept", "next_review": "2027-06-30"},
                {"role": "owner", "response": "accept", "note": "Confirmed in person"},
                {"role": "owner", "response": "accept", "note": "Confirmed in person", "next_review": "2026-01-01"},
                {"role": "owner", "response": "accept", "note": "Confirmed in person", "next_review": "2029-01-01"},
                {"role": "owner", "response": "yes", "note": "Confirmed in person", "next_review": "2027-06-30"},
                {"role": "owner", "response": "accept", "note": f"password: {CANARY}123456", "next_review": "2027-06-30"}):
        assert send(pro, f"{path}/response", bad).status_code == 400, bad
    assert [f["subject"]["id"] for f in today(pro)["awaiting_acceptance"]] == [pro.a1]

    done = ok(send(pro, f"{path}/response", {"role": "owner", "response": "accept", "note": "Confirmed in person",
                                             "next_review": "2027-06-30"}))

    assert (done["state"], done["owner"]["name"], done["recorded_by"], done["next_review"]) == (
        "accepted", "Ana Ruiz", OP, "2027-06-30")
    assert "on their behalf" in done["note"] and "restores or grants no access" in done["note"]
    page = today(pro)
    assert pro.a1 not in [f["subject"]["id"] for f in page["needs_decision"] + page["awaiting_acceptance"]
                          if f["rule"] == "owner_missing"]
    card = read(pro, f"/v1/assets/{pro.a1}")
    slot = only(s for s in card["identity"]["owners"] if s["role"] == "business")
    assert (slot["name"], slot["roster_status"], slot["basis"], slot["person_id"]) == (
        "Ana Ruiz", "active", "accepted", pro.ana)
    assert card["assignment"]["state"] == "accepted" and card["review"]["next_review"] == "2027-06-30"
    assert can_do(pro, pro.a1) == before                              # an ownership change restores no access
    assert read(pro, f"/v1/owners/{pro.ana}/impact")["person"]["owned_assets"] == 1
    assert read(pro, f"/v1/owners/{person_id(pro, 'P-2')}/impact")["person"]["owned_assets"] == 0

    # If the person who accepted later leaves, the asset is without an owner again.
    departed = [{"person_id": "P-1", "name": "Ana Ruiz", "status": "departed", "team": "Finance", "end_date": "2026-12-20"},
                {"person_id": "P-3", "name": "Cy Okoro", "status": "active", "team": "Tax"}]
    roster(pro, departed, W2)
    left = only(f for f in rule(today(pro), "owner_missing") if f["subject"]["id"] == pro.a1)
    assert left["variant"] == "owner_left" and "Ana Ruiz" in left["detail"]


def test_dg03_07_declining_backups_and_keep(pro):
    path = f"/v1/assets/{pro.a2}/owner"                                # the timesheet reminder has no owner
    ok(send(pro, path, {"owner_id": pro.cy}))
    declined = ok(send(pro, f"{path}/response", {"role": "owner", "response": "decline", "note": "No capacity"}))
    assert declined["state"] == "declined"
    back = only(f for f in rule(today(pro), "owner_missing") if f["subject"]["id"] == pro.a2)
    assert back["status"] == "open" and "declined" in back["detail"]
    assert err(send(pro, f"/v1/assets/{pro.a2}/keep", {"next_review": "2027-06-30"})) == (409, "owner_required")

    # A backup owner is proposed and accepted separately, and stands in for nobody until then.
    ok(accept(pro, pro.a2, pro.ana))
    ok(send(pro, path, {"owner_id": pro.cy, "role": "backup"}))
    card = read(pro, f"/v1/assets/{pro.a2}")
    assert card["backup_assignment"]["state"] == "awaiting_acceptance"
    assert only(s for s in card["identity"]["owners"] if s["role"] == "backup")["roster_status"] == "unassigned"
    ok(send(pro, f"{path}/response", {"role": "backup", "response": "accept", "note": "Agreed by email"}))
    card = read(pro, f"/v1/assets/{pro.a2}")
    backup = only(s for s in card["identity"]["owners"] if s["role"] == "backup")
    assert (backup["name"], backup["basis"]) == ("Cy Okoro", "accepted")
    assert only(s for s in card["identity"]["owners"] if s["role"] == "business")["name"] == "Ana Ruiz"
    assert err(send(pro, path, {"owner_id": pro.ana, "role": "backup"})) == (400, "invalid_request")   # not both roles

    # Keep: the accountable owner stays, with a date for the next look. When it passes, Today says so.
    kept = ok(send(pro, f"/v1/assets/{pro.a2}/keep", {"next_review": "2027-02-01"}))
    assert kept["review"] == {"next_review": "2027-02-01", "recorded_at": pro.clock().isoformat().replace("+00:00", "Z"),
                              "recorded_by": OP, "overdue": False}
    assert today(pro)["reviews_due"] == []
    for bad in ("2026-12-01", "2029-01-01", "tomorrow"):
        assert send(pro, f"/v1/assets/{pro.a2}/keep", {"next_review": bad}).status_code == 400
    pro.clock.set("2027-02-02T09:00:00Z")
    due = only(today(pro)["reviews_due"])
    assert (due["asset"]["id"], due["next_review"]) == (pro.a2, "2027-02-01")
    for who in (REV, "acct-tech"):
        assert err(send(pro, f"/v1/assets/{pro.a2}/keep", {"next_review": "2027-06-30"}, who)) == (403, "forbidden")


# --- DG03-08: reviewing a material change ---------------------------------------------------------------

def test_dg03_08_a_material_change_is_routed_or_approved_for_a_time_and_never_quietly_closed(owned):
    ok(access(owned, FOLDER + [SEND_OUT], W2))
    change = only(rule(today(owned), "material_access_change"))
    path, revision = f"/v1/findings/{change['id']}", change["revision"]
    assert revision and change["status"] == "open"

    assert err(send(owned, f"{path}/route", {"decision": "ask_removal", "expected": "0" * 16, "note": "Asked"})) == (
        409, "stale_revision")
    routed = ok(send(owned, f"{path}/route", {"decision": "ask_removal", "expected": revision,
                                              "note": "Asked Ana to remove the mail connector"}))
    assert routed["status"] == "awaiting_removal"
    page = today(owned)
    assert rule(page, "material_access_change") == []
    waiting = only(page["awaiting_review"])
    assert (waiting["id"], waiting["status"]) == (change["id"], "awaiting_removal") and "Asked Ana" in waiting["detail"]
    referred = ok(send(owned, f"{path}/route", {"decision": "refer", "expected": revision, "refer_to": owned.cy}))
    assert referred["status"] == "referred" and "Cy Okoro" in only(today(owned)["awaiting_review"])["detail"]

    # Routing is the technician's. Approving is a reviewer's, and only for a stated time.
    assert err(send(owned, f"{path}/approval", {"expected": revision, "until": "2027-03-31"})) == (403, "forbidden")
    assert err(send(owned, f"{path}/route", {"decision": "refer", "expected": revision, "refer_to": owned.cy}, REV)) == (
        403, "forbidden")
    for bad in ({"expected": revision}, {"expected": revision, "until": "2029-01-01"},
                {"expected": revision, "until": "2026-12-01"}):
        assert send(owned, f"{path}/approval", bad, REV).status_code == 400
    ok(send(owned, f"{path}/approval", {"expected": revision, "until": "2027-03-31", "note": "Supplier statements"}, REV))
    page = today(owned)
    assert rule(page, "material_access_change") == [] and page["awaiting_review"] == []
    assert any(h["type"] == "change_approved" and "2027-03-31" in h["text"]
               for h in read(owned, f"/v1/assets/{owned.a1}")["history"])
    assert ("send", "Outside recipients", "confirmed") in can_do(owned, owned.a1)       # still shown as what it can do

    # A further change is a new decision. What was approved is not raised again.
    ok(access(owned, FOLDER + [SEND_OUT, LEDGER_DELETE], W3))
    further = only(rule(today(owned), "material_access_change"))
    assert further["title"] == "Invoice matcher can now delete from Accounts ledger"
    assert "Outside recipients" not in further["detail"] and further["revision"] != revision
    # When the approval runs out, the path is a decision again.
    owned.clock.set("2027-04-02T14:00:00Z")
    ok(access(owned, FOLDER + [SEND_OUT], "2027-03-25T08:00:00Z"))
    ok(access(owned, FOLDER + [SEND_OUT], "2027-04-01T08:00:00Z"))
    assert only(rule(today(owned), "material_access_change"))["title"] == "Invoice matcher can now send outside the company"


def test_dg03_08_a_finding_of_another_kind_or_another_workspace_cannot_be_reviewed(owned):
    missing = only(f for f in rule(today(owned), "owner_missing"))
    body = {"decision": "refer", "expected": "0" * 16, "refer_to": owned.cy}
    assert send(owned, f"/v1/findings/{missing['id']}/route", body).status_code == 404
    assert send(owned, f"/v1/findings/fnd_{'0' * 20}/route", body).status_code == 404
    assert send(owned, "/v1/findings/not-an-id/route", body).status_code == 404


# --- DG03-09: the retirement contract -------------------------------------------------------------------

def test_dg03_09_a_contract_is_rebuilt_from_evidence_and_its_gaps_are_named(pro):
    contract = read(pro, f"/v1/assets/{pro.a1}/contract")

    assert (contract["state"], contract["revision"], contract["recorded"]) == ("missing", 0, None)
    binding = only(contract["bindings"])
    assert (binding["kind"], binding["text"], binding["shared_with"], binding["exit_action"]) == (
        "access", "Reads Invoices folder", ["Timesheet reminder"], None)
    assert binding["evidence"]
    assert contract["gaps"] == [
        "The accountable owner, Bo Lind, has left.",
        "No deputy has accepted.",
        "Nobody is named to confirm that it has stopped.",
        "What starts it is not known.",
        "The account it runs as is not known.",
        "No way to disconnect recorded for: Reads Invoices folder.",
        "What happens to the data it leaves is not stated.",
        "No review date.",
    ]
    listed = read(pro, "/v1/contracts")
    assert listed["totals"] == {"assets": 2, "complete": 0, "incomplete": 0, "missing": 2, "needs_refresh": 0}
    assert read(pro, f"/v1/assets/{pro.a1}")["contract"] == {"state": "missing", "gaps": 8}


def test_dg03_09_recorded_answers_close_gaps_and_a_material_change_reopens_the_contract(pro):
    path = f"/v1/assets/{pro.a1}/contract"
    key = only(read(pro, path)["bindings"])["key"]
    answers = {"expected_revision": 0, "verifier_id": pro.cy, "starts": "schedule", "runs_as": "svc-invoices",
               "retention": "kept_under_policy", "review_on": "2027-06-30",
               "exits": [{"binding": key, "action": "Remove the automation from the folder's access list"}]}
    for bad in ({**answers, "exits": [{"binding": "access:read:nope", "action": "x"}]},
                {**answers, "retention": "shredded"}, {**answers, "starts": "magic"},
                {**answers, "review_on": "2029-01-01"}, {**answers, "runs_as": f"password={CANARY}123"},
                {**answers, "verifier_id": person_id(pro, "P-2")}, {**answers, "owner": "me"}):
        assert send(pro, path, bad).status_code == 400, bad
    assert err(send(pro, path, {**answers, "expected_revision": 3})) == (409, "stale_revision")

    first = ok(send(pro, path, answers))

    assert (first["state"], first["revision"], first["recorded"]["by"]) == ("incomplete", 1, OP)
    assert first["gaps"] == ["The accountable owner, Bo Lind, has left.", "No deputy has accepted."]
    assert only(first["bindings"])["exit_action"] == "Remove the automation from the folder's access list"
    assert (first["verifier"]["name"], first["starts"], first["runs_as"], first["retention"], first["review_on"]) == (
        "Cy Okoro", "schedule", "svc-invoices", "kept_under_policy", "2027-06-30")
    ok(accept(pro, pro.a1, pro.ana))
    ok(accept(pro, pro.a1, pro.cy, "backup"))
    whole = read(pro, path)
    assert whole["state"] == "complete" and whole["gaps"] == []
    # "Not known" is an answer that stays a gap.
    unsure = ok(send(pro, path, {**answers, "expected_revision": 1, "starts": "not_known", "retention": "not_known"}))
    assert unsure["state"] == "incomplete" and unsure["gaps"] == [
        "What starts it is not known.", "What happens to the data it leaves is not stated."]
    ok(send(pro, path, {**answers, "expected_revision": 2}))

    # An approved request brings its exit action with it; a change nobody recorded reopens the contract.
    request_id = approved(pro, "k1")
    ok(access(pro, FOLDER + [LEDGER_WRITE], W2))
    assert get(pro, request_id)["actual"]["status"] == "in_place"
    after = read(pro, path)
    ledger = only(b for b in after["bindings"] if b["text"] == "Writes to Accounts ledger")
    assert (ledger["exit_action"], ledger["exit_source"]) == ("Remove this automation's write grant on the ledger", "request")
    assert after["state"] == "needs_refresh" and after["changed_since_recorded"] == ["Writes to Accounts ledger"]
    ok(access(pro, FOLDER + [LEDGER_WRITE, SEND_OUT], W3))
    after = read(pro, path)
    assert after["changed_since_recorded"] == ["Sends to Outside recipients, outside the company", "Writes to Accounts ledger"]
    assert "No way to disconnect recorded for: Sends to Outside recipients, outside the company." in after["gaps"]
    assert read(pro, "/v1/contracts")["totals"]["needs_refresh"] == 1

    for who in (REV, "acct-tech"):
        assert err(send(pro, path, {**answers, "expected_revision": 3}, who)) == (403, "forbidden")


# --- DG03-10: plans and separate workspaces -------------------------------------------------------------

def test_dg03_10_approvals_need_professional_and_ownership_and_contracts_need_no_plan(w):  # noqa: F811
    ws = create(w)
    roster(w)
    assert register(w).status_code == 200
    ok(access(w, FOLDER, W1))
    w.a1, w.ana, w.cy = asset_id(w, "A-1"), person_id(w, "P-1"), person_id(w, "P-3")
    # A reviewer is not a seat: the one-person Free workspace can have one.
    accounts.grant(w.store, ws, REV, "reviewer", actor="fixture", now=w.clock())
    with pytest.raises(Exception):
        accounts.grant(w.store, ws, OP2, "technician", actor="fixture", now=w.clock())

    for edition in ("Free", "Essentials"):
        plan(w, ws, edition)
        refused = propose(w)
        assert err(refused) == (403, "plan_required") and refused.json()["error"]["included_from"] == "Professional"
        assert err(propose(w, operations=[])) == (403, "plan_required")            # the plan is checked first
        assert read(w, "/v1/access-requests")["requests"] == []
        assert "access_propose" not in read(w, "/v1/workspace")["operations"]
    plan(w, ws, "Free")
    ok(accept(w, w.a1, w.ana))                                                       # basic ownership
    assert ok(send(w, f"/v1/assets/{w.a1}/keep", {"next_review": "2027-06-30"}))["review"]["overdue"] is False
    assert ok(send(w, f"/v1/assets/{w.a1}/contract", {"expected_revision": 0, "verifier_id": w.cy}))["revision"] == 1
    assert read(w, "/v1/contracts")["totals"]["assets"] == 2

    plan(w, ws, "Professional")
    pending, granted = in_review(w, "k1"), approved(w, "k2", resource="scans", resource_name="Scans")
    ok(access(w, FOLDER + [SEND_OUT], W2))
    change = only(rule(today(w), "material_access_change"))
    def record(request_id: str) -> dict:          # the request itself, apart from where and on which plan it is read
        return {k: v for k, v in get(w, request_id).items() if k not in ("context", "can")}

    before = [record(pending), record(granted)]
    assert [r["state"] for r in before] == ["invalidated", "invalidated"]
    fresh = in_review(w, "k3")

    plan(w, ws, "Essentials")                                                        # a downgrade

    # Nothing recorded is hidden, nothing new can be decided, and no restriction is lifted.
    assert [record(pending), record(granted)] == before and get(w, fresh)["state"] == "in_review"
    assert err(decide(w, fresh)) == (403, "plan_required") and err(propose(w, "k4")) == (403, "plan_required")
    assert err(send(w, f"/v1/findings/{change['id']}/approval", {"expected": change["revision"], "until": "2027-03-31"},
                    REV)) == (403, "plan_required")
    assert only(rule(today(w), "material_access_change"))["id"] == change["id"]      # the warning is on every plan
    ok(access(w, FOLDER + [SEND_OUT, LEDGER_DELETE], W3))
    assert get(w, fresh)["state"] == "invalidated"                                   # still invalidated by a change
    assert any("request" in n for n in read(w, "/v1/workspace")["plan"]["notices"])
    withdrawn = ok(send(w, f"/v1/access-requests/{pending}/withdraw", {"expected_revision": get(w, pending)["revision"]}))
    assert withdrawn["state"] == "withdrawn"
    assert mcp(w, OP, [])[0] == [*READS, *OPEN_TOOLS]

    plan(w, ws, "Professional")
    assert ok(decide(w, in_review(w, "k5")))["state"] == "approved"


def test_dg03_10_another_workspace_sees_and_reaches_none_of_it(owned):
    request_id = in_review(owned)
    ok(access(owned, FOLDER + [SEND_OUT], W2))
    change = only(rule(today(owned), "material_access_change"))
    theirs = create(owned, OP2, "Other & Co")
    plan(owned, theirs, "Professional")

    assert read(owned, "/v1/access-requests", OP2)["requests"] == [] and read(owned, "/v1/contracts", OP2)["assets"] == []
    for path in (f"/v1/access-requests/{request_id}", f"/v1/assets/{owned.a1}/contract"):
        assert status(owned, path, OP2) == (404, "not_found"), path
    for path, body in ((f"/v1/access-requests/{request_id}/submit", {"expected_revision": 2}),
                       (f"/v1/access-requests/{request_id}/withdraw", {"expected_revision": 2}),
                       (f"/v1/findings/{change['id']}/route", {"decision": "ask_removal", "expected": change["revision"]}),
                       (f"/v1/assets/{owned.a1}/contract", {"expected_revision": 0}),
                       (f"/v1/assets/{owned.a1}/keep", {"next_review": "2027-06-30"}),
                       (f"/v1/assets/{owned.a1}/owner/response", {"role": "owner", "response": "decline", "note": "x"})):
        assert send(owned, path, body, OP2).status_code == 404, path
    assert status(owned, f"/v1/access-requests/{request_id}", OP, workspace=theirs)[0] == 404   # not a member there
    assert get(owned, request_id)["state"] == "invalidated"


# --- DG03-11: persistence ---------------------------------------------------------------------------------

def test_dg03_11_every_decision_survives_a_restart(tmp_path, monkeypatch):
    first = _demo(tmp_path, monkeypatch)
    first.ws = create(first)
    plan(first, first.ws, "Professional")
    roster(first)
    assert register(first).status_code == 200
    ok(access(first, FOLDER, W1))
    accounts.grant(first.store, first.ws, REV, "reviewer", actor="fixture", now=first.clock())
    first.a1, first.ana, first.cy = asset_id(first, "A-1"), person_id(first, "P-1"), person_id(first, "P-3")
    ok(accept(first, first.a1, first.ana))
    ok(accept(first, first.a1, first.cy, "backup"))
    granted, pending = approved(first, "k1"), in_review(first, "k2", resource="scans", resource_name="Scans")
    ok(send(first, f"/v1/assets/{first.a1}/contract", {"expected_revision": 0, "verifier_id": first.cy,
                                                        "retention": "none_kept", "review_on": "2027-06-30"}))
    ok(access(first, FOLDER + [LEDGER_WRITE, SEND_OUT], W2))
    change = only(rule(today(first), "material_access_change"))
    ok(send(first, f"/v1/findings/{change['id']}/route", {"decision": "ask_removal", "expected": change["revision"]}))

    def everything(world) -> dict:
        return {"requests": read(world, "/v1/access-requests"), "one": get(world, granted), "two": get(world, pending),
                "today": today(world), "card": read(world, f"/v1/assets/{first.a1}"),
                "contract": read(world, f"/v1/assets/{first.a1}/contract"), "contracts": read(world, "/v1/contracts"),
                "reviewer": read(world, "/v1/access-requests", REV)}

    before = everything(first)
    first.store.close()
    second = _demo(tmp_path, monkeypatch)

    assert everything(second) == before
    assert before["one"]["state"] == "invalidated" and before["today"]["awaiting_review"]


# --- DG03-12: what this build still does not do -----------------------------------------------------------

def test_dg03_12_reads_write_nothing_and_no_route_acts_on_another_system(owned):
    request_id = approved(owned)
    ok(access(owned, FOLDER + [LEDGER_WRITE, SEND_OUT], W2))
    kept = (len(events(owned, owned.ws)), len(owned.store.observations(owned.ws)))

    for who in (OP, REV):
        for path in ("/v1/access-requests", f"/v1/access-requests/{request_id}", "/v1/contracts",
                     f"/v1/assets/{owned.a1}/contract", f"/v1/assets/{owned.a1}", "/v1/findings", "/v1/workspace"):
            assert owned.client.get(path, headers=auth(who)).status_code == 200, path
    assert (len(events(owned, owned.ws)), len(owned.store.observations(owned.ws))) == kept

    posts = sorted(op.path for op in OPERATIONS if op.method == "POST")
    assert posts == sorted([
        "/v1/access-requests", "/v1/access-requests/{request_id}/decision", "/v1/access-requests/{request_id}/submit",
        "/v1/access-requests/{request_id}/withdraw", "/v1/assets/{asset_id}/contract", "/v1/assets/{asset_id}/keep",
        "/v1/assets/{asset_id}/owner", "/v1/assets/{asset_id}/owner/response", "/v1/findings/{finding_id}/approval",
        "/v1/findings/{finding_id}/route", "/v1/groups", "/v1/groups/{group_id}/remove", *CASE_WRITES,
        *RETIREMENT_WRITES, *COMPLIANCE_WRITES, *DESTRUCTION_WRITES, *CONNECTOR_WRITES,
        # What the gap packages add, each listed by the package that owns it.
        *__import__("pins").operation_writes()])
    # A quarantine case (DG-04) is a record here. No operation provisions, revokes, contains or removes anything.
    names = " ".join(op.name for op in OPERATIONS)
    assert not re.search(r"provision|execute|revoke|grant_|contain|retire_|destroy|delete|send_", names)
    for method in ("put", "patch", "delete"):
        assert owned.client.request(method, f"/v1/access-requests/{request_id}", headers=auth(REV)).status_code == 405
    text = json.dumps(get(owned, request_id)) + json.dumps(read(owned, f"/v1/assets/{owned.a1}/contract"))
    assert not re.search(r"\b(provisioned|granted by DeputyGuard|revoked|100% safe|fully compliant)\b", text)


# --- the console, in a real browser -------------------------------------------------------------------------

def test_dg03_console_a_request_is_drafted_invalidated_by_a_send_path_and_then_approved_by_someone_else(browser):
    seen = browser["dg03"]
    assert seen["console_errors"] == [] and seen["requests_elsewhere"] == [] and seen["dead_controls"] == []
    assert seen["nav"].count("Cases") == 1 and "Requests" not in seen["nav"]        # requests are a type of case now
    assert seen["draft"]["state"] == "Draft" and seen["draft"]["decide_controls"] == []
    assert seen["submitted"]["state"] == "Waiting for a decision"
    assert seen["invalidated"]["state"] == "Invalidated"
    assert "can now send to Outside recipients" in seen["invalidated"]["text"]
    assert seen["invalidated"]["decide_controls_for_reviewer"] == []          # nothing to press on a dead approval
    assert seen["own_request"]["technician_can_decide"] is False
    assert seen["approved"]["state"] == "Approved" and "not the same as in place" in seen["approved"]["actual"]
    assert seen["approved"]["approved_by"] == "the approver role, no person recorded"
    assert seen["in_place"]["actual"].startswith("In place as approved")
    assert seen["columns"] == ["Requested", "Approved", "Actual"]


def test_dg03_console_ownership_contract_and_change_review(browser):
    seen = browser["dg03"]
    assert "Accepted" in seen["owner"]["after"] and "Ana Ruiz" in seen["owner"]["after"]
    assert "on their behalf" in seen["owner"]["after"]
    assert seen["owner"]["today_waiting_before"].startswith("Waiting on acceptance · ") and seen["owner"]["today_waiting_after"] is None
    assert seen["contract"]["before"]["state"] == "Missing" and seen["contract"]["before"]["gaps"] >= 6
    assert seen["contract"]["after"]["gaps"] < seen["contract"]["before"]["gaps"]
    assert seen["change"]["routed"].startswith("Waiting on a decision · ")
    assert seen["hostile"] == {"injected_elements": 0, "script_ran": False}
    assert sorted(set(seen["writes"])) == sorted(set(seen["writes"]) & set(seen["allowed_writes"]))
    # The page offers what every page of Cases does, the type filter and New case, and nothing of the feature left out.
    assert seen["plan_gate_on_free"]["controls"] == ["case-type", "new-case"] and "Professional" in seen["plan_gate_on_free"]["text"]
