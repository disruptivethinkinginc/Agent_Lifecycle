"""DG-03C acceptance: clocks and reports.

Stories DG-L05, DG-F01, DG-F02, DG-H01, DG-E01 and DG-E02 of the regulated extension, the obligations mapping of
DG-C02 that they stand on, and the insurer's annual evidence appendix, as a fixture demonstration.

Everything is synthetic. The rule packs are examples written for this demonstration: they are not legal advice,
not a statement of what applies to any company, and each is inactive until a named legal approver activates it.
DeputyGuard works out a due time from facts a person recorded. It decides nothing, notifies nobody outside the
company and submits nothing to a regulator. No output is a legal conclusion, a filing or a certification.
"""
from __future__ import annotations

import json

import pytest

from deputyguard import accounts
from deputyguard import regulated_fixture as rf
from deputyguard.authz import context_for_principal
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from conftest import only
from test_dg02 import OP, OP2, create, events, mcp, ok, plan, read, register, send, status
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg02c import AUD, CCO, LEGAL, SEC, SLACK, TEAMS, attention, notices, routes, sinks, trial
from test_dg02c import exam, frozen
from test_dg02c import r, x  # noqa: F401  (fixtures: the staffed operator estate, and the insurer practice workspace)
from test_dg03 import err
from test_dg04 import SYSTEMS, asset as system

S_CCO, S_COUNSEL, S_AUDIT, S_IT = "ins-cco", "ins-counsel", "ins-audit", "ins-it"
NY, CHICAGO, DENVER = "America/New_York", "America/Chicago", "America/Denver"


# --- helpers ----------------------------------------------------------------------------------------------------

def person(world, name: str, who: str = OP) -> str:
    return only(p["id"] for p in read(world, "/v1/owners", who)["owners"] if p["display_name"] == name)


def somebody(world, n: int = 0, who: str = OP) -> dict:
    """An active person on the roster, by position."""
    return [p for p in read(world, "/v1/owners", who)["owners"] if p["status"] == "active"][n]


def profile(world, entity: str, zone: str = NY, who: str = CCO, **over):
    current = read(world, "/v1/profile", who)
    body = {"expected_revision": current["revision"], "entity": entity, "zone": zone, "jurisdictions": ["US-NY"],
            **over}
    return send(world, "/v1/profile", body, who)


def activate(world, pack: str, version: str = "2026.1", who: str = LEGAL, **over):
    body = {"pack": pack, "version": version, "approver_id": somebody(world, 0)["id"],
            "owner_id": somebody(world, 1)["id"], **over}
    return send(world, "/v1/obligations/packs", body, who)


def ready(world, entity: str, pack: str, zone: str = NY, **over) -> None:
    """A profile and one activated example pack: what has to be true before a clock can exist."""
    ok(profile(world, entity, zone, **over))
    ok(activate(world, pack))


def obligations(world, who: str = CCO, **params) -> dict:
    return read(world, "/v1/obligations", who, **params)


def decide(world, asset_id: str, pack: str, decision: str, who: str = CCO, **over):
    return send(world, "/v1/applicability", {"asset_id": asset_id, "pack": pack, "decision": decision, **over}, who)


def review(world, row: dict, outcome: str, who: str = AUD, **over):
    return send(world, f"/v1/applicability/{row['id']}/review",
                {"expected_revision": row["revision"], "outcome": outcome, **over}, who)


def applicability(world, asset_id: str, pack: str, who: str = CCO) -> dict:
    return only(a for a in obligations(world, who)["applicability"]
                if a["asset"]["id"] == asset_id and a["pack"] == pack)


def incident(world, pack: str, who: str = CCO, **over) -> dict:
    return ok(send(world, "/v1/incidents", {"pack": pack, "title": "Practice event (synthetic)", **over}, who))


def fact(name: str, when: str, **over) -> dict:
    return {"fact": name, "at": when, **over}


def record(world, inc: dict, reason: str, who: str = CCO, **parts):
    current = read(world, f"/v1/incidents/{inc['id']}", who)
    return send(world, f"/v1/incidents/{inc['id']}/record",
                {"expected_revision": current["revision"], "reason": reason, **parts}, who)


def confirm(world, inc: dict, number: int | None = None, who: str = LEGAL, outcome: str = "confirmed"):
    current = read(world, f"/v1/incidents/{inc['id']}", who)
    number = number or current["calculations"][-1]["number"]
    return send(world, f"/v1/incidents/{inc['id']}/review", {"calculation": number, "outcome": outcome}, who)


def clock(view: dict, key: str) -> dict:
    return only(c for c in view["clocks"] if c["obligation"]["key"] == key)


def deadlines(world, who: str = CCO, **params) -> dict:
    return read(world, "/v1/deadlines", who, **params)


def due(view: dict, key: str) -> tuple[str, str]:
    row = clock(view, key)
    return row["legal_due_utc"], row["legal_due_local"]


def staff(world):
    for who, role in ((LEGAL, "legal"), (CCO, "compliance"), (AUD, "auditor"), (SEC, "security")):
        accounts.grant(world.store, world.ws, who, role, actor="fixture", now=world.clock())
    return world


@pytest.fixture
def u(r):  # noqa: F811
    """The operator's estate with a third system: an assistant that supports operations."""
    rows = [*SYSTEMS, system("A-3", "Operations support assistant", owner_id="P-3", owner="Cy Okoro",
                             purpose="Summarises maintenance notes")]
    assert register(r, rows, "2026-12-28T13:00:00Z").status_code == 200
    r.a3 = only(a["id"] for a in read(r, "/v1/agents", limit=200)["agents"] if a["key"] == "A-3")
    return r


# --- DG-C02 and change control: an obligation exists only once a named person has approved it ------------

def test_dg03c_an_example_pack_is_inactive_until_counsel_activates_a_version_for_the_right_kind_of_entity(x):
    first = obligations(x)
    assert first["obligations"] == [] and first["profile"]["entity"] is None
    assert {p["id"]: p["state"] for p in first["packs"]} == {
        "insurer-example": "available", "adviser-example": "available", "clinic-example": "available",
        "utility-example": "available"}
    assert all(p["synthetic"] is True and "not legal advice" in p["says"] for p in first["packs"])
    # Nothing is inferred: with no profile there is nothing to activate, and a profile alone activates nothing.
    assert err(activate(x, "insurer-example")) == (409, "profile_required")
    ok(profile(x, "adviser"))
    assert obligations(x)["obligations"] == []
    assert err(activate(x, "insurer-example")) == (409, "entity_mismatch")
    ok(profile(x, "insurer"))
    # Activation is counsel's, names a legal approver and an owner from the roster, and takes a catalogue version.
    assert err(activate(x, "insurer-example", who=CCO)) == (403, "forbidden")
    assert err(activate(x, "insurer-example", who=OP)) == (403, "forbidden")
    assert err(activate(x, "insurer-example", approver_id="per_" + "0" * 20)) == (404, "not_found")
    assert err(activate(x, "insurer-example", version="2031.9")) == (404, "not_found")
    assert err(activate(x, "no-such-pack")) == (404, "not_found")
    done = ok(activate(x, "insurer-example"))
    pack = only(p for p in done["packs"] if p["id"] == "insurer-example")
    assert pack["state"] == "active" and pack["version"] == "2026.1" and pack["activated_by"] == LEGAL
    assert pack["approver"]["name"] == somebody(x, 0)["display_name"] and pack["owner"]["name"]
    assert pack["effective_from"] and pack["review_by"] and pack["review_due"] is False
    # Each requirement says what kind of thing it is, where it comes from, who it goes to and what starts it.
    rows = {o["key"]: o for o in done["obligations"]}
    notice = rows["incident-notice"]
    assert notice["authority"] == "conditional_rule" and notice["output"] == "formal_submission"
    assert notice["trigger"] == "determined" and "72 hours" in notice["clock"] and notice["legal"] is True
    assert notice["citation"] and notice["source_url"].startswith("https://") and notice["recipient"]
    assert notice["owner"]["name"] == pack["owner"]["name"] and notice["version"] == "2026.1"
    assert rows["extortion-payment-notice"]["trigger"] == "payment" and "24 hours" in rows["extortion-payment-notice"]["clock"]
    assert rows["annual-certification"]["output"] == "formal_submission"


def test_dg03c_guidance_and_internal_policy_never_become_a_filing_or_a_legal_deadline(x):
    ready(x, "insurer", "insurer-example")
    rows = obligations(x)["obligations"]
    soft = [o for o in rows if o["authority"] in ("guidance", "policy")]
    assert {o["authority"] for o in rows} >= {"conditional_rule", "guidance", "policy"} and soft
    for o in soft:
        assert o["legal"] is False and o["output"] != "formal_submission", o["key"]
        assert "not a filing requirement" in o["says"], o["key"]
    listed = deadlines(x)
    assert not [c for c in listed["clocks"] if c["obligation"]["authority"] in ("guidance", "policy")
                and c["legal_due_utc"]]
    assert "not a legal conclusion" in listed["says"].lower()


def test_dg03c_a_new_version_is_activated_by_counsel_again_and_never_overwrites_the_live_one(x):
    ready(x, "insurer", "insurer-example")
    x.clock.set("2026-12-28T14:10:00Z")
    opened = incident(x, "insurer-example", event="cyber_incident")
    ok(record(x, opened, "First facts", facts=[fact("determined", "2026-12-28T09:05:00-05:00")]))
    # No operation takes the content of a rule. The only write is counsel activating a catalogue version.
    for op in OPERATIONS:
        if op.method == "POST":
            assert not {p.name for p in op.params} & {"hours", "days", "lead", "citation", "source_url", "authority",
                                                      "trigger", "condition", "clock"}, op.name
    assert err(activate(x, "insurer-example", "2026.2", who=CCO)) == (403, "forbidden")
    x.clock.set("2026-12-28T15:00:00Z")
    after = ok(activate(x, "insurer-example", "2026.2"))
    pack = only(p for p in after["packs"] if p["id"] == "insurer-example")
    assert pack["version"] == "2026.2" and pack["state"] == "active"
    assert [(e["version"], e["state"]) for e in pack["earlier"]] == [("2026.1", "retired")]
    assert pack["earlier"][0]["retired_at"] == "2026-12-28T15:00:00Z" and pack["earlier"][0]["approver"]["name"]
    assert all(o["version"] == "2026.2" for o in after["obligations"])
    # What was worked out under the earlier version is kept as it was worked out.
    kept = read(x, f"/v1/incidents/{opened['id']}", CCO)
    assert kept["calculations"][0]["pack_version"] == "2026.1"
    assert clock(kept, "incident-notice")["legal_due_utc"] == "2026-12-31T14:05:00Z"
    # A version past its review date says so. It is not silently trusted, and it is not silently switched off.
    x.clock.set("2028-01-05T10:00:00Z")
    stale = only(p for p in obligations(x)["packs"] if p["id"] == "insurer-example")
    assert stale["review_due"] is True and stale["state"] == "active"


def test_dg03c_c02_a_pricing_workflow_gets_the_pack_and_an_office_chatbot_does_not_inherit_it(x):
    ready(x, "insurer", "insurer-example")
    listed = {a["key"]: a["id"] for a in read(x, "/v1/agents", limit=200)["agents"]}
    pricing, chatbot = listed["UW-07"], listed["UW-11"]
    # Being a New York insurer brings nothing under the pack by itself. Every system starts as not assessed.
    assert {a["state"] for a in obligations(x)["applicability"]} == {"not_assessed"}
    none = obligations(x, asset_id=chatbot)
    assert none["obligations"] == [] and none["asset"]["state"] == "not_assessed"
    assert "nothing is inferred" in none["asset"]["says"].lower()
    # The pricing workflow is brought under it by a person, for a business activity the pack covers.
    assert err(decide(x, pricing, "insurer-example", "applies")) == (400, "invalid_request")       # no activity, no basis
    made = ok(decide(x, pricing, "insurer-example", "applies", activity="underwriting_pricing",
                     basis="Model register entry UW-07: prices renewals"))
    row = applicability(x, pricing, "insurer-example")
    assert row["decision"] == "applies" and row["state"] == "decided" and row["decided_by"] == CCO
    assert made["id"] == row["id"]
    mine = obligations(x, asset_id=pricing)
    assert {o["key"] for o in mine["obligations"]} >= {"incident-notice", "ai-governance-documentation"}
    # Geography is not an activity: a general office assistant cannot be brought under the pricing pack that way.
    refused = decide(x, chatbot, "insurer-example", "applies", activity="general_office", basis="The firm is in New York")
    assert err(refused) == (409, "activity_not_covered")
    assert obligations(x, asset_id=chatbot)["obligations"] == []
    # Not knowing is an answer, and it goes to counsel. Nobody else settles it meanwhile.
    ok(decide(x, chatbot, "insurer-example", "unknown", basis="Brokers sometimes ask it about pricing"))
    row = applicability(x, chatbot, "insurer-example")
    assert row["state"] == "with_counsel" and row["routed_to"]["role"] == "Counsel"
    assert [i for i in attention(x, LEGAL) if i["event"] == "applicability_question"]
    assert err(decide(x, chatbot, "insurer-example", "does_not_apply", activity="general_office",
                      basis="General questions only")) == (409, "routed")
    ok(decide(x, chatbot, "insurer-example", "does_not_apply", who=LEGAL, activity="general_office",
              basis="Answers appetite questions; prices nothing"))
    row = applicability(x, chatbot, "insurer-example")
    assert row["decision"] == "does_not_apply" and row["state"] == "decided" and row["decided_by"] == LEGAL
    assert not [i for i in attention(x, LEGAL) if i["event"] == "applicability_question"]
    assert obligations(x, asset_id=chatbot)["obligations"] == []


# --- DG-E01: office AI apart from what is in the approved scope --------------------------------------------

def test_dg03c_e01_a_finance_bot_is_out_of_scope_on_evidence_and_a_dispute_goes_to_the_responsible_official(u):
    ana = person(u, "Ana Ruiz")
    ok(profile(u, "utility", DENVER, responsible_official_id=ana))
    ok(activate(u, "utility-example"))
    finance, ops = u.a1, u.a3
    # Nothing is in scope because of what the company is, and nothing is out of scope by default either.
    assert applicability(u, finance, "utility-example")["state"] == "not_assessed"
    assert obligations(u, asset_id=finance)["obligations"] == []
    assert err(decide(u, finance, "utility-example", "does_not_apply", activity="finance")) == (400, "invalid_request")
    ok(decide(u, finance, "utility-example", "does_not_apply", activity="finance",
              basis="Network diagram ND-12: no connection to the control network"))
    row = applicability(u, finance, "utility-example")
    assert row["state"] == "decided" and row["basis"].startswith("Network diagram") and row["reviewed_by"] is None
    # The review is somebody else's. The person who decided cannot review their own decision.
    assert err(review(u, row, "agree", who=CCO)) == (409, "own_decision")
    assert err(review(u, row, "agree", who=OP)) == (403, "forbidden")
    ok(review(u, row, "agree"))
    row = applicability(u, finance, "utility-example")
    assert row["state"] == "reviewed" and row["reviewed_by"] == AUD and row["decision"] == "does_not_apply"

    # The operations assistant: one person says out, another disagrees. It goes to the official the profile names.
    ok(decide(u, ops, "utility-example", "does_not_apply", activity="operations_support",
              basis="Reads maintenance notes only"))
    row = applicability(u, ops, "utility-example")
    ok(review(u, row, "dispute", note="The notes it receives are marked as protected information"))
    row = applicability(u, ops, "utility-example")
    assert row["state"] == "disputed" and row["routed_to"] == {"role": "Responsible official", "id": ana, "name": "Ana Ruiz"}
    waiting = only(i for i in attention(u, CCO) if i["event"] == "applicability_dispute")
    assert "Ana Ruiz" in waiting["text"]
    seen = obligations(u, asset_id=ops)
    assert seen["obligations"] == [] and seen["asset"]["state"] == "disputed"
    assert "not settled" in seen["asset"]["says"]
    # Neither party to the dispute settles it, and it is settled only in the named official's name.
    settle = {"activity": "protected_information", "basis": "Decision of the responsible official, memo RO-7"}
    assert err(decide(u, ops, "utility-example", "applies", who=CCO, decided_for_id=ana, **settle)) == (409, "routed")
    assert err(decide(u, ops, "utility-example", "applies", who=LEGAL, **settle)) == (409, "routed")
    assert err(decide(u, ops, "utility-example", "applies", who=LEGAL, decided_for_id=person(u, "Cy Okoro"),
                      **settle)) == (409, "routed")
    ok(decide(u, ops, "utility-example", "applies", who=LEGAL, decided_for_id=ana, **settle))
    row = applicability(u, ops, "utility-example")
    assert row["state"] == "decided" and row["decision"] == "applies" and row["decided_for"]["name"] == "Ana Ruiz"
    assert {o["key"] for o in obligations(u, asset_id=ops)["obligations"]} >= {"reportable-incident"}
    assert len(row["history"]) == 3 and [h["what"] for h in row["history"]] == ["decided", "disputed", "decided"]


# --- DG-L05: each clock starts from its own fact ---------------------------------------------------------------

def test_dg03c_l05_occurrence_discovery_determination_and_payment_are_separate_facts_with_separate_clocks(x):
    ready(x, "insurer", "insurer-example")
    opened = incident(x, "insurer-example", event="cyber_incident")
    assert opened["number"] == "INC-0001" and opened["zone"] == NY and opened["calculations"] == []
    assert {c["status"] for c in opened["clocks"]} == {"waiting"}
    seen = ok(record(x, opened, "Facts as first reported", facts=[
        fact("occurred", "2026-12-20T03:10:00-05:00"), fact("detected", "2026-12-22T11:00:00-05:00"),
        fact("discovered", "2026-12-23T16:45:00-05:00"), fact("determined", "2026-12-27T09:30:00-05:00")]))
    assert [(f["fact"], f["utc"]) for f in seen["facts"]] == [
        ("occurred", "2026-12-20T08:10:00Z"), ("detected", "2026-12-22T16:00:00Z"),
        ("discovered", "2026-12-23T21:45:00Z"), ("determined", "2026-12-27T14:30:00Z")]
    assert all(f["zone"] == NY and f["local"].endswith("-05:00") for f in seen["facts"])
    notice = clock(seen, "incident-notice")
    # Seventy-two hours run from the determination: not from the occurrence, the detection or the discovery.
    assert notice["status"] == "running" and notice["trigger"]["fact"] == "determined"
    assert notice["trigger"]["at_utc"] == "2026-12-27T14:30:00Z"
    assert (notice["legal_due_utc"], notice["legal_due_local"]) == ("2026-12-30T14:30:00Z", "2026-12-30T09:30:00-05:00")
    assert notice["internal_target_utc"] < notice["legal_due_utc"] and notice["zone"] == NY
    assert notice["recipient"] and notice["owner"]["name"] and notice["calculation"] == 1
    # No payment has been recorded, so neither payment clock has started. It is not "not applicable": it waits.
    for key in ("extortion-payment-notice", "extortion-payment-explanation"):
        waiting = clock(seen, key)
        assert waiting["status"] == "waiting" and waiting["legal_due_utc"] is None and "payment" in waiting["says"]
    # A payment starts two clocks of its own: twenty-four elapsed hours, and thirty calendar days.
    x.clock.set("2026-12-28T14:30:00Z")
    paid = ok(record(x, opened, "A payment was made", event="extortion_payment",
                     facts=[fact("payment", "2026-12-28T08:00:00-05:00")]))
    assert due(paid, "extortion-payment-notice") == ("2026-12-29T13:00:00Z", "2026-12-29T08:00:00-05:00")
    assert due(paid, "extortion-payment-explanation") == ("2027-01-28T04:59:59Z", "2027-01-27T23:59:59-05:00")
    assert clock(paid, "extortion-payment-explanation")["method"] == "calendar_days"
    assert clock(paid, "extortion-payment-notice")["method"] == "elapsed_hours"
    assert due(paid, "incident-notice")[0] == "2026-12-30T14:30:00Z"            # untouched by the payment
    assert [c["number"] for c in paid["calculations"]] == [1, 2]
    # A fact dated after now is refused, and so is a fact DeputyGuard has no name for.
    assert err(record(x, opened, "Later", facts=[fact("filed", "2026-12-29T09:00:00-05:00")])) == (400, "invalid_request")
    assert err(record(x, opened, "Other", facts=[fact("noticed", "2026-12-27T09:00:00-05:00")])) == (400, "invalid_request")


def test_dg03c_l05_a_changed_trigger_is_a_new_calculation_and_only_counsel_s_review_moves_a_deadline_later(x):
    ready(x, "insurer", "insurer-example")
    opened = incident(x, "insurer-example", event="cyber_incident")
    ok(record(x, opened, "Facts as first reported", facts=[fact("determined", "2026-12-27T09:30:00-05:00")]))
    # The determination is corrected to six hours later. That is a new calculation. The first one is kept.
    later = ok(record(x, opened, "The committee minutes give 15:30", facts=[fact("determined", "2026-12-27T15:30:00-05:00")]))
    assert [c["number"] for c in later["calculations"]] == [1, 2]
    first, second = later["calculations"]
    assert only(c for c in first["clocks"] if c["key"] == "incident-notice")["legal_due_utc"] == "2026-12-30T14:30:00Z"
    assert only(c for c in second["clocks"] if c["key"] == "incident-notice")["legal_due_utc"] == "2026-12-30T20:30:00Z"
    assert second["reason"] == "The committee minutes give 15:30" and second["by"] == CCO and second["review"] is None
    # Nothing has reviewed it, so the earlier deadline is still the one in force.
    notice = clock(later, "incident-notice")
    assert notice["legal_due_utc"] == "2026-12-30T14:30:00Z" and notice["calculation"] == 1
    assert notice["proposed"] == {"calculation": 2, "legal_due_utc": "2026-12-30T20:30:00Z",
                                  "legal_due_local": "2026-12-30T15:30:00-05:00", "effect": "later"}
    assert notice["review"] == "awaiting"
    assert [i for i in attention(x, LEGAL) if i["event"] == "calculation_review"]
    # The review is counsel's alone.
    assert err(confirm(x, opened, who=CCO)) == (403, "forbidden")
    assert err(confirm(x, opened, who=SEC)) == (403, "forbidden")
    assert err(confirm(x, opened, number=7)) == (404, "not_found")
    done = ok(confirm(x, opened))
    notice = clock(done, "incident-notice")
    assert notice["legal_due_utc"] == "2026-12-30T20:30:00Z" and notice["calculation"] == 2
    assert notice["proposed"] is None and notice["review"] == "confirmed"
    first, second = done["calculations"]
    assert first["superseded"] is True and second["in_force"] is True and second["review"]["by"] == LEGAL
    assert only(c for c in first["clocks"] if c["key"] == "incident-notice")["legal_due_utc"] == "2026-12-30T14:30:00Z"
    assert not [i for i in attention(x, LEGAL) if i["event"] == "calculation_review"]
    # A correction that makes a deadline earlier applies at once: nobody has to review a stricter clock.
    sooner = ok(record(x, opened, "The call log gives 08:00", facts=[fact("determined", "2026-12-27T08:00:00-05:00")]))
    notice = clock(sooner, "incident-notice")
    assert notice["legal_due_utc"] == "2026-12-30T13:00:00Z" and notice["calculation"] == 3
    assert notice["review"] == "awaiting" and notice["proposed"] is None
    # A calculation counsel sends back is kept, and is not in force.
    back = ok(record(x, opened, "A guess", facts=[fact("determined", "2026-12-27T20:00:00-05:00")]))
    assert clock(back, "incident-notice")["proposed"]["effect"] == "later"
    returned = ok(confirm(x, opened, outcome="returned"))
    assert returned["calculations"][-1]["review"]["outcome"] == "returned"
    notice = clock(returned, "incident-notice")
    assert notice["legal_due_utc"] == "2026-12-30T13:00:00Z" and notice["proposed"] is None
    assert len(returned["calculations"]) == 4


def test_dg03c_l05_a_late_action_stays_late_and_a_message_to_staff_is_not_a_notice_to_anyone_outside(x):
    ready(x, "insurer", "insurer-example")
    routed(x)
    opened = incident(x, "insurer-example", event="cyber_incident")
    seen = ok(record(x, opened, "Facts as first reported", facts=[fact("determined", "2026-12-27T09:30:00-05:00")]))
    row = clock(seen, "incident-notice")
    # However many alerts were accepted or acknowledged, nothing says that the regulator was told.
    x.clock.set("2026-12-30T16:00:00Z")
    ok(send(x, "/v1/notifications/dispatch", {}, OP))
    for item in attention(x, CCO):
        if item["can_acknowledge"]:
            ok(send(x, f"/v1/me/attention/{item['id']}/acknowledge", {}, CCO))
    late = clock(read(x, f"/v1/incidents/{opened['id']}", CCO), "incident-notice")
    assert late["status"] == "overdue" and late["receipt"] is None and late["decision"] is None
    # Counsel records the decision. A person records what was done elsewhere, with where the receipt is kept.
    assert err(send(x, f"/v1/deadlines/{row['id']}/decision", {"decision": "notice", "reason_ref": "MEMO-1"}, CCO)) \
        == (403, "forbidden")
    ok(send(x, f"/v1/deadlines/{row['id']}/decision", {"decision": "notice", "reason_ref": "Memo LC-88"}, LEGAL))
    assert err(send(x, f"/v1/deadlines/{row['id']}/receipt", {"done_at": "2026-12-30T10:00:00-05:00"}, CCO)) \
        == (400, "invalid_request")                                              # no reference to a receipt
    done = ok(send(x, f"/v1/deadlines/{row['id']}/receipt",
                   {"done_at": "2026-12-30T10:00:00-05:00", "reference": "Portal receipt PR-5521 (synthetic)"}, CCO))
    filed = clock(done, "incident-notice")
    assert filed["status"] == "late" and filed["decision"]["decision"] == "notice" and filed["decision"]["by"] == LEGAL
    assert filed["receipt"] == {"done_at_utc": "2026-12-30T15:00:00Z", "done_at_local": "2026-12-30T10:00:00-05:00",
                                "reference": "Portal receipt PR-5521 (synthetic)", "late": True,
                                "due_then_utc": "2026-12-30T14:30:00Z", "calculation": 1, "recorded_by": CCO,
                                "submitted_by_deputyguard": False}
    # A later calculation would have made that deadline later. The action is not relabelled as on time.
    ok(record(x, opened, "Corrected afterwards", facts=[fact("determined", "2026-12-27T15:30:00-05:00")]))
    after = clock(ok(confirm(x, opened)), "incident-notice")
    assert after["legal_due_utc"] == "2026-12-30T20:30:00Z"
    assert after["status"] == "late" and after["receipt"]["late"] is True
    assert after["receipt"]["due_then_utc"] == "2026-12-30T14:30:00Z" and "not relabelled" in after["says"]
    # The decision not to notify is recorded just the same, by counsel, with where the reasoning is kept.
    other = incident(x, "insurer-example", event="cyber_incident")
    quiet = clock(ok(record(x, other, "Facts", facts=[fact("determined", "2026-12-30T09:00:00-05:00")])), "incident-notice")
    assert err(send(x, f"/v1/deadlines/{quiet['id']}/decision", {"decision": "no_notice"}, LEGAL)) == (400, "invalid_request")
    closed = ok(send(x, f"/v1/deadlines/{quiet['id']}/decision", {"decision": "no_notice", "reason_ref": "Memo LC-91"}, LEGAL))
    assert clock(closed, "incident-notice")["status"] == "no_notice"
    assert clock(closed, "incident-notice")["decision"]["reason_ref"] == "Memo LC-91"


def routed(world) -> None:
    """Two tested routes: Teams first, Slack as the backup."""
    ok(routes(world))
    ok(trial(world, "primary"))
    ok(trial(world, "fallback"))


def test_dg03c_an_unconfirmed_trigger_starts_a_precautionary_clock_and_asks_for_review_at_once(x):
    ready(x, "insurer", "insurer-example")
    opened = incident(x, "insurer-example")                         # nobody has classified the event yet
    assert opened["event"] is None
    seen = ok(record(x, opened, "Heard by phone; not confirmed",
                     facts=[fact("determined", "2026-12-28T08:30:00-05:00", confirmed=False, source="Phone call")]))
    notice = clock(seen, "incident-notice")
    assert notice["status"] == "precautionary" and notice["uncertain"] is True
    assert notice["legal_due_utc"] == "2026-12-31T13:30:00Z" and notice["trigger"]["confirmed"] is False
    assert "has not been confirmed" in notice["says"]
    listed = deadlines(x)
    assert [p for p in listed["pending"] if p["what"] == "unconfirmed_trigger" and p["incident"]["number"] == "INC-0001"]
    assert [p for p in listed["pending"] if p["what"] == "unclassified_event"]
    # The escalation does not wait for the confirmation, for counsel or for any assistant.
    for who in (SEC, CCO):
        alert = only(i for i in attention(x, who) if i["event"] == "short_clock")
        assert alert["priority"] == "immediate" and "INC-0001" in alert["text"]
    assert [i for i in attention(x, LEGAL) if i["event"] == "calculation_review"]
    # Confirming the fact is a new calculation. The seventy-two hours are no longer a short or uncertain clock.
    x.clock.set("2026-12-28T15:00:00Z")
    firm = ok(record(x, opened, "Confirmed by the incident lead", event="cyber_incident",
                     facts=[fact("determined", "2026-12-28T08:30:00-05:00", confirmed=True, source="Incident log")]))
    notice = clock(firm, "incident-notice")
    assert notice["status"] == "running" and notice["uncertain"] is False and notice["calculation"] == 2
    assert not [i for i in attention(x, SEC) if i["event"] == "short_clock"]
    assert not deadlines(x)["pending"] or all(p["what"] == "unreviewed_calculation" for p in deadlines(x)["pending"])


# --- DG-F01 and DG-F02: the adviser ----------------------------------------------------------------------------

def test_dg03c_f01_the_provider_s_awareness_and_the_adviser_s_are_two_clocks_with_two_recipients(r):
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access")
    seen = ok(record(r, opened, "From the provider's notice and our own ticket", facts=[
        fact("provider_aware", "2026-12-28T09:00:00-05:00", source="Provider notice"),
        fact("institution_aware", "2026-12-28T11:00:00-05:00", source="Service desk ticket")]))
    provider, people = clock(seen, "provider-notice"), clock(seen, "individual-notice")
    assert provider["trigger"]["fact"] == "provider_aware" and provider["trigger"]["at_utc"] == "2026-12-28T14:00:00Z"
    assert people["trigger"]["fact"] == "institution_aware" and people["trigger"]["at_utc"] == "2026-12-28T16:00:00Z"
    assert provider["recipient"] != people["recipient"] and provider["id"] != people["id"]
    assert (provider["legal_due_utc"], provider["method"]) == ("2026-12-31T14:00:00Z", "elapsed_hours")
    assert (people["legal_due_utc"], people["legal_due_local"]) == ("2027-01-28T04:59:59Z", "2027-01-27T23:59:59-05:00")
    assert provider["status"] == people["status"] == "running"
    # Neither of them is a filing with a regulator, and the pack holds no seventy-two-hour filing at all.
    rows = obligations(r)["obligations"]
    assert {o["key"]: o["output"] for o in rows if o["key"] in ("provider-notice", "individual-notice")} == {
        "provider-notice": "notice", "individual-notice": "notice"}
    assert not [o for o in rows if o["output"] == "formal_submission"]
    assert only(o for o in rows if o["key"] == "annual-review")["output"] == "internal_report"
    # A committee meeting two days later is a fact of its own. It moves neither clock.
    r.clock.set("2026-12-30T16:00:00Z")
    met = ok(record(r, opened, "Committee met", facts=[fact("determined", "2026-12-30T10:00:00-05:00")]))
    assert clock(met, "provider-notice")["legal_due_utc"] == "2026-12-31T14:00:00Z"
    assert clock(met, "individual-notice")["legal_due_utc"] == "2027-01-28T04:59:59Z"
    assert len(met["calculations"]) == 2
    # Two reminder chains: each clock has its own notice, and acknowledging one says nothing about the other.
    r.clock.set("2026-12-31T15:00:00Z")                              # the provider's clock has run out
    mine = [i for i in attention(r, CCO) if i["event"] == "deadline"]
    assert len(mine) == 2 and len({i["id"] for i in mine}) == 2
    overdue = only(i for i in mine if i["priority"] == "immediate")
    ok(send(r, f"/v1/me/attention/{overdue['id']}/acknowledge", {}, CCO))
    again = {i["id"]: i for i in attention(r, CCO) if i["event"] == "deadline"}
    assert again[overdue["id"]]["acknowledged"] is True
    assert [i for i in again.values() if not i["acknowledged"]]
    assert clock(read(r, f"/v1/incidents/{opened['id']}", CCO), "provider-notice")["status"] == "overdue"


def test_dg03c_f02_missing_logs_exclude_nobody_from_the_affected_population(r):
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access")
    seen = ok(record(r, opened, "Scope from the repository listing", in_scope=120, attributable=8, unlogged=82,
                     exclusions=[{"count": 30, "evidence": "Access log AL-2291: these accounts were not opened"}],
                     facts=[fact("institution_aware", "2026-12-28T11:00:00-05:00")]))
    people = seen["population"]
    assert (people["in_scope"], people["excluded"], people["potential"], people["attributable"]) == (120, 30, 90, 8)
    assert people["unlogged"] == 82 and people["not_attributed"] == 82
    assert "90 people are potentially affected" in people["says"] and "missing log" in people["says"]
    assert "not a finding that 90" in people["says"]
    # An exclusion is a number with evidence behind it. Without evidence nobody is excluded.
    for bad in ([{"count": 30}], [{"count": 30, "evidence": ""}], [{"count": 121, "evidence": "AL-1"}],
                [{"count": 0, "evidence": "AL-1"}], [{"count": 30, "evidence": "AL-1", "name": "A. Client"}]):
        assert err(record(r, opened, "Try", in_scope=120, exclusions=bad)) == (400, "invalid_request"), bad
    assert err(record(r, opened, "Try", in_scope=120, attributable=121)) == (400, "invalid_request")
    assert err(record(r, opened, "Try", attributable=8)) == (400, "invalid_request")       # of how many?
    # Only numbers are kept. There is no list of people anywhere in the record.
    text = json.dumps(read(r, f"/v1/incidents/{opened['id']}", CCO))
    assert '"people"' not in text and '"names"' not in text and '"subjects"' not in text
    assert len(read(r, f"/v1/incidents/{opened['id']}", CCO)["calculations"]) == 1


# --- DG-H01: the five-hundred-person boundary ----------------------------------------------------------------

def test_dg03c_h01_five_hundred_split_across_two_states_opens_the_large_path_and_not_the_media_path(r):
    ready(r, "provider", "clinic-example", CHICAGO)
    opened = incident(r, "clinic-example", event="breach")
    first = ok(record(r, opened, "Discovery", facts=[fact("discovered", "2026-12-21T10:00:00-06:00")]))
    # Until somebody records how many people and where, no threshold can be read either way.
    assert clock(first, "individual-notice")["status"] == "running"
    assert {clock(first, k)["status"] for k in ("secretary-notice-large", "secretary-notice-annual", "media-notice")} \
        == {"precautionary"}
    ok(confirm(r, opened))
    ok(record(r, opened, "Counts from the review", in_scope=500,
              by_state=[{"state": "US-IL", "count": 320}, {"state": "US-WI", "count": 180}]))
    seen = ok(confirm(r, opened))
    assert due(seen, "individual-notice") == ("2027-02-20T05:59:59Z", "2027-02-19T23:59:59-06:00")
    large, annual, media = (clock(seen, k) for k in ("secretary-notice-large", "secretary-notice-annual", "media-notice"))
    assert large["status"] == "running" and large["legal_due_utc"] == "2027-02-20T05:59:59Z"
    assert annual["status"] == "not_opened" and annual["legal_due_utc"] is None
    assert media["status"] == "not_opened" and "320" in media["says"] and "more than 500" in media["says"]
    assert "a qualified person checks the counts" in media["says"]
    # 501 in one state: the media path opens as well. Stricter, so it applies before anyone reviews it.
    more = ok(record(r, opened, "One more person identified", in_scope=501, by_state=[{"state": "US-IL", "count": 501}]))
    assert clock(more, "media-notice")["status"] == "running" and clock(more, "media-notice")["review"] == "awaiting"
    assert clock(more, "secretary-notice-large")["status"] == "running"
    ok(confirm(r, opened))
    # 499: under the line. The change would end a running clock, so it waits for counsel.
    fewer = ok(record(r, opened, "Three duplicates removed", in_scope=499, by_state=[{"state": "US-IL", "count": 499}]))
    large = clock(fewer, "secretary-notice-large")
    assert large["status"] == "running" and large["proposed"]["effect"] == "would_end"
    assert clock(fewer, "media-notice")["proposed"]["effect"] == "would_end"
    assert clock(fewer, "secretary-notice-annual")["status"] == "running"              # the stricter reading, at once
    done = ok(confirm(r, opened))
    assert clock(done, "secretary-notice-large")["status"] == "not_opened"
    assert clock(done, "media-notice")["status"] == "not_opened"
    assert due(done, "secretary-notice-annual") == ("2027-03-02T05:59:59Z", "2027-03-01T23:59:59-06:00")
    assert clock(done, "secretary-notice-annual")["method"] == "days_after_year_end"
    assert len(done["calculations"]) == 4 and all(c["clocks"] for c in done["calculations"])
    # The counts by state cannot add up to more people than are in scope.
    assert err(record(r, opened, "Try", in_scope=10, by_state=[{"state": "US-IL", "count": 11}])) == (400, "invalid_request")


def test_dg03c_h01_the_question_about_media_notice_is_answered_with_the_counts_and_no_list_of_people(r):
    ready(r, "provider", "clinic-example", CHICAGO)
    opened = incident(r, "clinic-example", event="breach", title="Referral assistant: unapproved destination (synthetic)")
    ok(record(r, opened, "Discovery and counts", facts=[fact("discovered", "2026-12-21T10:00:00-06:00")], in_scope=500,
              by_state=[{"state": "US-IL", "count": 320}, {"state": "US-WI", "count": 180}]))
    ok(confirm(r, opened))
    listed, (result,) = mcp(r, CCO, [("deadlines_list", {})], r.ws)
    assert "deadlines_list" in listed
    answer = result.structuredContent
    assert answer == deadlines(r)                                     # the assistant is told what the console shows
    media = clock(answer, "media-notice")
    assert media["status"] == "not_opened" and "320" in media["says"]
    assert clock(answer, "secretary-notice-large")["status"] == "running"
    text = json.dumps(answer)
    assert "Referral assistant" not in text                           # the title a person typed stays in the console
    assert "not a legal conclusion" in answer["says"].lower() and "qualified" in answer["says"]


# --- DG-E02: the short clock ---------------------------------------------------------------------------------------

def test_dg03c_e02_a_determination_at_14_20_is_due_at_15_20_there_and_in_utc_and_an_attempt_has_its_own_rule(r):
    ready(r, "utility", "utility-example", DENVER)
    r.clock.set("2026-12-28T21:21:00Z")
    opened = incident(r, "utility-example", SEC, event="reportable_incident")
    seen = ok(record(r, opened, "Determined by the incident team", SEC,
                     facts=[fact("determined", "2026-12-28T14:20:00-07:00")]))
    hour = clock(seen, "reportable-incident")
    assert (hour["legal_due_local"], hour["legal_due_utc"]) == ("2026-12-28T15:20:00-07:00", "2026-12-28T22:20:00Z")
    assert hour["zone"] == DENVER and hour["status"] == "running" and hour["method"] == "elapsed_hours"
    assert clock(seen, "attempted-compromise")["status"] == "not_opened"
    # Not knowing the full scope stops nothing: no count and no system list is needed for the hour to run.
    assert seen["population"] is None
    # The same determination, classified as an attempt, runs to the end of the next calendar day there.
    other = incident(r, "utility-example", SEC, event="attempt")
    tried = ok(record(r, other, "Determined by the incident team", SEC,
                      facts=[fact("determined", "2026-12-28T14:20:00-07:00")]))
    attempt = clock(tried, "attempted-compromise")
    assert (attempt["legal_due_local"], attempt["legal_due_utc"]) == ("2026-12-29T23:59:59-07:00", "2026-12-30T06:59:59Z")
    assert attempt["method"] == "end_of_next_calendar_day" and clock(tried, "reportable-incident")["status"] == "not_opened"
    # New or changed attributes start a clock of their own.
    r.clock.set("2026-12-29T18:00:00Z")
    more = ok(record(r, opened, "Scope widened", SEC, facts=[fact("attributes_determined", "2026-12-29T10:30:00-07:00")]))
    assert due(more, "attribute-update") == ("2027-01-06T06:59:59Z", "2027-01-05T23:59:59-07:00")
    assert clock(more, "reportable-incident")["legal_due_utc"] == "2026-12-28T22:20:00Z"


def test_dg03c_e02_the_alert_needs_no_assistant_and_survives_a_route_outage_and_a_silent_duty_officer(r):
    ready(r, "utility", "utility-example", DENVER)
    routed(r)
    sinks(r)["teams"].uninstall(TEAMS["conversation_ref"])            # the first route is down
    r.clock.set("2026-12-28T21:21:00Z")
    opened = incident(r, "utility-example", SEC, event="reportable_incident")
    before = len(sinks(r)["slack"].received)
    ok(record(r, opened, "Determined by the incident team", SEC, facts=[fact("determined", "2026-12-28T14:20:00-07:00")]))
    # Recording the fact is what raises the alert. No assistant, no model and no second request is involved.
    for who in (SEC, CCO):
        alert = only(i for i in attention(r, who) if i["event"] == "short_clock")
        assert alert["priority"] == "immediate" and alert["deadline"] == "2026-12-28T22:20:00Z"
        assert "15:20" in alert["text"] and "22:20 UTC" in alert["text"] and "INC-0001" in alert["text"]
        assert alert["destination"] == f"/incident/{opened['id']}"
    posted = sinks(r)["slack"].received[before:]
    assert len(posted) == 2 and all("INC-0001" in m["text"] and m["unfurl"] is False for m in posted)
    assert all("Practice event" not in m["text"] for m in posted)
    log = [n for n in notices(r) if n["event"] == "short_clock"]
    assert len(log) == 2 and all(n["sent"] is False for n in log)
    for n in log:      # both routes were tried at once: the failure of one did not hold the other back
        assert [(a["route"], a["state"]) for a in n["attempts"]] == [("primary", "failed"), ("fallback", "accepted")]
    # A replay delivers nothing twice.
    ok(send(r, "/v1/notifications/dispatch", {}, OP))
    assert len(sinks(r)["slack"].received) == before + 2
    # Nobody acknowledges within the window: the administrator on call is told, in neutral words.
    assert not [i for i in attention(r, OP) if i["event"] == "short_clock"]
    r.clock.set("2026-12-28T21:27:00Z")
    backup = only(i for i in attention(r, OP) if i["event"] == "short_clock")
    assert backup["priority"] == "immediate" and "not seen within" in backup["text"].lower()
    assert backup["destination"] is None and "15:20" not in backup["text"]
    # Every outside route down: the alert is still in the console, and the failure is shown, not hidden.
    sinks(r)["slack"].uninstall(SLACK["conversation_ref"])
    other = incident(r, "utility-example", SEC, event="reportable_incident")
    ok(record(r, other, "A second determination", SEC, facts=[fact("determined", "2026-12-28T14:25:00-07:00")]))
    alert = only(i for i in attention(r, SEC) if i["event"] == "short_clock" and "INC-0002" in i["text"])
    assert alert["channel_state"].startswith("Not delivered outside DeputyGuard")
    assert read(r, "/v1/notifications/deliveries")["failures"] >= 2
    # The technician is told that something waits. Nothing here says a regulator was told, and nothing was sent.
    assert not [e for e in events(r, r.ws) if e.kind in ("submission", "regulator_notified", "filed")]


def test_dg03c_a_deadline_that_changes_supersedes_its_reminders_and_keeps_the_earlier_ones_on_record(r):
    ready(r, "utility", "utility-example", DENVER)
    r.clock.set("2026-12-28T21:21:00Z")
    opened = incident(r, "utility-example", SEC, event="reportable_incident")
    ok(record(r, opened, "Determined", SEC, facts=[fact("determined", "2026-12-28T14:20:00-07:00")]))
    first = only(i for i in attention(r, SEC) if i["event"] == "short_clock")
    ok(record(r, opened, "The log gives 14:05", SEC, facts=[fact("determined", "2026-12-28T14:05:00-07:00")]))
    now = only(i for i in attention(r, SEC) if i["event"] == "short_clock")
    assert now["id"] != first["id"] and now["deadline"] == "2026-12-28T22:05:00Z" and "15:05" in now["text"]
    old = only(n for n in notices(r) if n["id"] == first["id"])
    assert old["resolved"] is True and "15:20" in old["text"]


# --- time zones, daylight saving, midnight and the year's end -----------------------------------------------

def test_dg03c_elapsed_hours_cross_a_daylight_saving_change_without_gaining_or_losing_an_hour(x):
    ready(x, "insurer", "insurer-example")
    x.clock.set("2027-03-12T22:00:00Z")
    spring = incident(x, "insurer-example", event="cyber_incident")
    seen = ok(record(x, spring, "Determined", facts=[fact("determined", "2027-03-12T16:00:00-05:00")]))
    # Clocks go forward on 14 March 2027. Seventy-two elapsed hours later the wall clock reads 17:00, not 16:00.
    assert due(seen, "incident-notice") == ("2027-03-15T21:00:00Z", "2027-03-15T17:00:00-04:00")
    x.clock.set("2027-11-07T03:00:00Z")
    autumn = incident(x, "insurer-example", event="extortion_payment")
    paid = ok(record(x, autumn, "Paid", facts=[fact("payment", "2027-11-06T20:00:00-04:00")]))
    assert due(paid, "extortion-payment-notice") == ("2027-11-08T00:00:00Z", "2027-11-07T19:00:00-05:00")
    # Thirty calendar days end at the end of a day there, whatever the offset is by then.
    assert due(paid, "extortion-payment-explanation") == ("2027-12-07T04:59:59Z", "2027-12-06T23:59:59-05:00")


def test_dg03c_a_local_time_that_never_happened_or_happened_twice_is_refused_until_its_offset_is_given(x):
    ready(x, "insurer", "insurer-example")
    x.clock.set("2027-11-08T12:00:00Z")
    opened = incident(x, "insurer-example", event="cyber_incident")
    gap = record(x, opened, "Typed from a wall clock", facts=[fact("determined", "2027-03-14T02:30:00")])
    assert err(gap) == (400, "invalid_request") and "does not exist" in gap.json()["error"]["message"]
    twice = record(x, opened, "Typed from a wall clock", facts=[fact("determined", "2027-11-07T01:30:00")])
    assert err(twice) == (400, "invalid_request") and "twice" in twice.json()["error"]["message"]
    plain = ok(record(x, opened, "Typed from a wall clock", facts=[fact("occurred", "2027-11-05T09:15:00")]))
    assert only(plain["facts"])["utc"] == "2027-11-05T13:15:00Z" and only(plain["facts"])["local"] == "2027-11-05T09:15:00-04:00"
    first = ok(record(x, opened, "With its offset", facts=[fact("determined", "2027-11-07T01:30:00-04:00")]))
    assert clock(first, "incident-notice")["trigger"]["at_utc"] == "2027-11-07T05:30:00Z"
    # A zone nobody has heard of, or anything that looks like a path, is refused.
    for zone in ("Mars/Olympus", "../etc/passwd", "America/New_York/../..", ""):
        assert err(send(x, "/v1/incidents", {"pack": "insurer-example", "title": "T", "zone": zone}, CCO)) \
            == (400, "invalid_request"), zone
    assert err(record(x, opened, "Zone", facts=[fact("occurred", "2027-11-05T09:15:00", zone="Not/AZone")])) \
        == (400, "invalid_request")
    # A fact recorded in another zone keeps the zone it was recorded in, and is one instant.
    far = ok(record(x, opened, "From the vendor in Chicago",
                    facts=[fact("detected", "2027-11-05T08:00:00", zone=CHICAGO)]))
    seen = only(f for f in far["facts"] if f["fact"] == "detected")
    assert (seen["zone"], seen["utc"], seen["local"]) == (CHICAGO, "2027-11-05T13:00:00Z", "2027-11-05T08:00:00-05:00")


def test_dg03c_a_calendar_day_is_the_day_there_so_two_minutes_across_midnight_are_a_day_apart(r):
    ready(r, "utility", "utility-example", DENVER)
    r.clock.set("2026-12-29T08:00:00Z")
    before, after = (incident(r, "utility-example", SEC, event="attempt") for _ in range(2))
    late = ok(record(r, before, "Determined", SEC, facts=[fact("determined", "2026-12-27T23:59:00-07:00")]))
    early = ok(record(r, after, "Determined", SEC, facts=[fact("determined", "2026-12-28T00:01:00-07:00")]))
    assert due(late, "attempted-compromise") == ("2026-12-29T06:59:59Z", "2026-12-28T23:59:59-07:00")
    assert due(early, "attempted-compromise") == ("2026-12-30T06:59:59Z", "2026-12-29T23:59:59-07:00")


def test_dg03c_the_year_of_a_discovery_is_the_year_there_and_a_date_without_a_time_is_read_strictly(r):
    ready(r, "provider", "clinic-example", CHICAGO)
    r.clock.set("2027-01-04T15:00:00Z")
    small = {"in_scope": 40, "by_state": [{"state": "US-IL", "count": 40}]}
    old, new = (incident(r, "clinic-example", event="breach") for _ in range(2))
    # 23:30 on 31 December in Chicago is already 1 January in UTC. The year that counts is the year there.
    last = ok(record(r, old, "Discovery", facts=[fact("discovered", "2026-12-31T23:30:00-06:00")], **small))
    assert only(last["facts"])["utc"] == "2027-01-01T05:30:00Z"
    assert due(last, "secretary-notice-annual") == ("2027-03-02T05:59:59Z", "2027-03-01T23:59:59-06:00")
    first = ok(record(r, new, "Discovery", facts=[fact("discovered", "2027-01-01T00:10:00-06:00")], **small))
    assert due(first, "secretary-notice-annual") == ("2028-03-01T05:59:59Z", "2028-02-29T23:59:59-06:00")
    # Only the day is known. A clock counted in days needs no more than that.
    vague = incident(r, "clinic-example", event="breach")
    seen = ok(record(r, vague, "The memo gives a date only", facts=[fact("discovered", "2026-12-21", precision="date")],
                     **small))
    row = clock(seen, "individual-notice")
    assert row["trigger"]["precision"] == "date" and row["uncertain"] is False and row["status"] == "running"
    assert row["legal_due_local"] == "2027-02-19T23:59:59-06:00"


def test_dg03c_a_date_without_a_time_starts_an_hour_counted_clock_at_the_first_minute_of_that_day(x):
    ready(x, "insurer", "insurer-example")
    vague = incident(x, "insurer-example", event="cyber_incident")
    seen = ok(record(x, vague, "The memo gives a date only", facts=[fact("determined", "2026-12-27", precision="date")]))
    row = clock(seen, "incident-notice")
    assert row["trigger"]["precision"] == "date" and row["uncertain"] is True and row["status"] == "precautionary"
    assert (row["trigger"]["at_utc"], row["legal_due_utc"]) == ("2026-12-27T05:00:00Z", "2026-12-30T05:00:00Z")
    assert "time of day is not known" in row["says"]
    assert err(record(x, vague, "Bad", facts=[fact("determined", "2026-12-27T10:00:00-05:00", precision="date")])) \
        == (400, "invalid_request")
    assert err(record(x, vague, "Bad", facts=[fact("determined", "2026-12-27", precision="week")])) \
        == (400, "invalid_request")


def test_dg03c_the_annual_filing_covers_the_year_before_and_one_year_s_receipt_does_not_close_another(x):
    ready(x, "insurer", "insurer-example")
    listed = deadlines(x)
    annual = only(c for c in listed["clocks"] if c["obligation"]["key"] == "annual-certification")
    assert annual["covers_year"] == 2026 and annual["incident"] is None and annual["status"] == "running"
    assert (annual["legal_due_local"], annual["legal_due_utc"]) == ("2027-04-15T23:59:59-04:00", "2027-04-16T03:59:59Z")
    assert annual["method"] == "annual_fixed_date" and "one contribution" in annual["says"]
    # A receipt names the year it covers. Last year's does not close this year's, and nothing is filed from here.
    receipt = {"reference": "Filing receipt FR-1 (synthetic)"}
    assert err(send(x, f"/v1/deadlines/{annual['id']}/receipt",
                    {"done_at": "2026-12-20T10:00:00-05:00", "covers_year": 2026, **receipt}, CCO)) == (400, "invalid_request")
    x.clock.set("2027-04-16T12:00:00Z")
    assert err(send(x, f"/v1/deadlines/{annual['id']}/receipt",
                    {"done_at": "2027-04-09T10:00:00-04:00", "covers_year": 2025, **receipt}, CCO)) == (409, "wrong_year")
    late = only(c for c in deadlines(x)["clocks"] if c["id"] == annual["id"])
    assert late["status"] == "overdue"
    x.clock.set("2027-04-20T15:00:00Z")
    ok(send(x, f"/v1/deadlines/{annual['id']}/receipt",
            {"done_at": "2027-04-20T10:00:00-04:00", "covers_year": 2026, **receipt}, CCO))
    rows = sorted((c for c in deadlines(x)["clocks"] if c["obligation"]["key"] == "annual-certification"),
                  key=lambda c: c["covers_year"])
    assert [(c["covers_year"], c["status"]) for c in rows] == [(2026, "late"), (2027, "running")]
    assert rows[0]["receipt"]["submitted_by_deputyguard"] is False and rows[1]["legal_due_local"].startswith("2028-04-15")


# --- the questions an assistant may ask, and what nobody may do ----------------------------------------------

def test_dg03c_which_deadlines_fall_before_friday_and_what_started_each_clock(x):
    ready(x, "insurer", "insurer-example")
    opened = incident(x, "insurer-example", event="cyber_incident")
    ok(record(x, opened, "Facts", facts=[fact("determined", "2026-12-27T09:30:00-05:00")]))
    everything = deadlines(x)
    assert {c["obligation"]["key"] for c in everything["clocks"]} >= {"incident-notice", "annual-certification"}
    week = deadlines(x, before="2027-01-01")                         # Friday
    assert week["before"] == "2027-01-01"
    row = only(week["clocks"])
    assert row["obligation"]["key"] == "incident-notice" and row["incident"]["number"] == "INC-0001"
    assert row["trigger"]["words"] and row["trigger"]["fact"] == "determined" and row["owner"]["name"] and row["recipient"]
    assert row["legal_due_local"] == "2026-12-30T09:30:00-05:00" and row["legal_due_utc"] == "2026-12-30T14:30:00Z"
    assert row["obligation"]["source_url"].startswith("https://") and row["obligation"]["citation"]
    assert only(week["pending"])["what"] == "unreviewed_calculation"
    listed, results = mcp(x, CCO, [("deadlines_list", {"before": "2027-01-01"}), ("obligations_list", {})], x.ws)
    assert {"deadlines_list", "obligations_list", "report_preview"} <= set(listed)
    assert results[0].structuredContent == week and results[1].structuredContent == obligations(x)
    assert status(x, "/v1/deadlines", CCO, before="next friday") == (400, "invalid_request")
    assert status(x, "/v1/obligations", CCO, asset_id="agt_" + "0" * 20) == (404, "not_found")


def test_dg03c_who_may_read_and_who_may_write_and_nothing_crosses_a_workspace(r):
    ready(r, "utility", "utility-example", DENVER)
    opened = incident(r, "utility-example", SEC, event="reportable_incident")
    # IT operates the estate and is not on the incident team: it reads no incident and no deadline.
    for path in ("/v1/incidents", f"/v1/incidents/{opened['id']}", "/v1/deadlines", "/v1/obligations", "/v1/profile",
                 "/v1/reports/previews"):
        assert status(r, path, OP) == (403, "forbidden"), path
    for who in (CCO, LEGAL, AUD, SEC):
        assert read(r, "/v1/deadlines", who)["clocks"] is not None
        assert read(r, f"/v1/incidents/{opened['id']}", who)["number"] == "INC-0001"
    # The auditor reads and changes nothing. Security records facts and reviews none. Counsel reviews and records none.
    body = {"expected_revision": 0, "reason": "x", "facts": [fact("determined", "2026-12-28T06:00:00-07:00")]}
    assert err(send(r, f"/v1/incidents/{opened['id']}/record", body, AUD)) == (403, "forbidden")
    assert err(send(r, f"/v1/incidents/{opened['id']}/record", body, LEGAL)) == (403, "forbidden")
    assert err(send(r, "/v1/incidents", {"pack": "utility-example", "title": "T"}, AUD)) == (403, "forbidden")
    assert err(send(r, "/v1/profile", {"expected_revision": 9, "entity": "utility", "zone": DENVER}, SEC)) == (403, "forbidden")
    # A stale revision is refused, and so is a pack that is not active here.
    assert err(send(r, f"/v1/incidents/{opened['id']}/record", {**body, "expected_revision": 5}, SEC)) == (409, "stale_revision")
    assert err(send(r, "/v1/incidents", {"pack": "clinic-example", "title": "T"}, SEC)) == (409, "pack_not_active")
    # Another workspace sees nothing of it and cannot name it.
    other = create(r, OP2, "Other firm")
    assert status(r, f"/v1/incidents/{opened['id']}", OP2, other) in ((403, "forbidden"), (404, "not_found"))
    accounts.grant(r.store, other, "auditor", "compliance", actor="fixture", now=r.clock())
    plan(r, other, "Professional")
    assert status(r, f"/v1/incidents/{opened['id']}", AUD, other) == (404, "not_found")
    assert read(r, "/v1/incidents", AUD, other)["incidents"] == []
    assert read(r, "/v1/obligations", AUD, other)["obligations"] == []


def test_dg03c_a_running_clock_and_its_alert_survive_a_downgrade_and_new_work_waits_for_the_plan(r):
    ready(r, "utility", "utility-example", DENVER)
    r.clock.set("2026-12-28T21:21:00Z")
    opened = incident(r, "utility-example", SEC, event="reportable_incident")
    ok(record(r, opened, "Determined", SEC, facts=[fact("determined", "2026-12-28T14:20:00-07:00")]))
    plan(r, r.ws, "Free")
    assert clock(deadlines(r, SEC), "reportable-incident")["legal_due_utc"] == "2026-12-28T22:20:00Z"
    assert only(i for i in attention(r, SEC) if i["event"] == "short_clock")
    assert read(r, f"/v1/incidents/{opened['id']}", SEC)["number"] == "INC-0001"
    assert obligations(r)["obligations"]
    assert err(send(r, "/v1/incidents", {"pack": "utility-example", "title": "T"}, SEC)) == (403, "plan_required")
    assert err(activate(r, "utility-example")) == (403, "plan_required")
    # What is already running can still be corrected and decided: a plan never strands a deadline.
    ok(record(r, opened, "The log gives 14:05", SEC, facts=[fact("determined", "2026-12-28T14:05:00-07:00")]))
    assert clock(deadlines(r, SEC), "reportable-incident")["legal_due_utc"] == "2026-12-28T22:05:00Z"


def test_dg03c_nothing_submits_to_a_regulator_and_no_assistant_decides_reviews_or_records_a_fact(r):
    names = {op.name for op in OPERATIONS}
    assert {"obligations_list", "deadlines_list", "report_preview", "incident_open", "incident_record",
            "calculation_review", "notice_decision", "clock_receipt", "pack_activate", "profile_save",
            "applicability_classify", "applicability_review"} <= names
    new = [op for op in OPERATIONS if any(part in op.path for part in (
        "/v1/profile", "/v1/obligations", "/v1/applicability", "/v1/incidents", "/v1/deadlines", "/v1/reports/"))]
    from deputyguard import ext                      # what a gap package adds is counted in its own tests
    assert len([op for op in new if op not in ext.OPERATIONS]) == 17
    for op in new:      # nothing in this slice files, submits, certifies or tells an authority anything
        assert not any(word in op.name for word in ("submit", "certify", "filing", "notify", "send")), op.name
    for op in OPERATIONS:
        assert "/submissions" not in op.path and "/filings" not in op.path, op.path
    new_tools = {"obligations_list", "deadlines_list", "report_preview"}
    assert new_tools <= set(MCP_TOOLS)
    assert not set(MCP_TOOLS) & {"incident_open", "incident_record", "calculation_review", "notice_decision",
                                 "clock_receipt", "pack_activate", "profile_save", "applicability_classify",
                                 "applicability_review", "incident_get", "incidents_list"}
    # A sample sign-in reads and writes nothing, here as everywhere.
    for who in (S_CCO, S_COUNSEL, S_AUDIT, S_IT):
        ctx = context_for_principal(r.store, who, client="rest")
        assert not [op.name for op in OPERATIONS if op.method == "POST" and op.allowed(ctx)], who
    listed, _ = mcp(r, S_CCO, [])
    assert {"obligations_list", "deadlines_list"} <= set(listed) and "report_preview" not in listed
    listed, _ = mcp(r, S_IT, [])
    assert not {"obligations_list", "deadlines_list", "report_preview"} & set(listed)


# --- reports: the insurer's annual evidence appendix -------------------------------------------------------------

def test_dg03c_the_appendix_is_a_preview_of_what_is_held_and_never_a_filing_or_a_certification(x):
    ready(x, "insurer", "insurer-example")
    made = ok(exam(x))
    ok(frozen(x, made["id"], method="judgment", size=None, seed=None, selected=[row[0] for row in rf.SAMPLED],
              rationale="The examiner's twelve"))
    reviewer = somebody(x, 2)
    body = {"kind": "ai_governance_appendix", "exam_id": made["id"], "reviewer_id": reviewer["id"]}
    assert err(send(x, "/v1/reports/previews", body, AUD)) == (403, "forbidden")
    assert err(send(x, "/v1/reports/previews", {**body, "reviewer_id": None}, CCO)) == (400, "invalid_request")
    assert err(send(x, "/v1/reports/previews", {**body, "kind": "annual_certification"}, CCO)) == (400, "invalid_request")
    first = ok(send(x, "/v1/reports/previews", body, CCO))
    assert first["number"] == "RP-0001" and first["snapshot"] == "RP-0001" and first["kind"] == "ai_governance_appendix"
    assert first["final"] is False and first["signed"] is False and first["released"] is False
    assert first["submitted"] is False and first["superseded_by"] is None and first["digest"].startswith("sha256:")
    assert first["reviewer"]["name"] == reviewer["display_name"] and first["prepared_by"] == CCO
    assert first["generated_at"] == "2026-12-28T14:00:00Z" and first["generated_local"] == "2026-12-28T09:00:00-05:00"
    assert first["zone"] == NY and first["redaction"] == "working" and first["scope"]["exam"] == "EX-21"
    for phrase in ("not a filing", "not a certification"):
        assert phrase in first["says"].lower()
    sections = {s["key"]: s for s in first["sections"]}
    assert list(sections) == ["inventory", "applicability", "decisions", "exceptions", "preservation", "testing",
                              "oversight", "deadlines"]
    assert sections["inventory"]["state"] == "partial"
    assert "17 systems" in " ".join(sections["inventory"]["lines"])
    assert "9 of 12" in " ".join(sections["decisions"]["lines"]) and "not a rate" in " ".join(sections["decisions"]["lines"])
    # What DeputyGuard does not hold is said, section by section. It holds no evidence of testing at all.
    assert sections["testing"]["state"] == "unsupported" and sections["testing"]["lines"]
    assert any("actuarial" in line for line in sections["testing"]["lines"])
    assert first["unresolved"] and first["omissions"] and first["sources"]
    # The signatures and the company-wide basis are other people's. The checklist is never ticked from here.
    assert len(first["signatories"]) >= 3 and all(item["state"] == "open" for item in first["signatories"])
    assert any("entity-wide" in item["what"] or "whole company" in item["what"] for item in first["signatories"])
    text = json.dumps(first).lower()
    for banned in ("fully compliant", "100%", "all traces", "certified by deputyguard", "% compliant"):
        assert banned not in text, banned
    # A later preview is a new snapshot. The earlier one is kept and says what replaced it.
    x.clock.set("2026-12-28T15:00:00Z")
    second = ok(send(x, "/v1/reports/previews", {**body, "redaction": "board"}, CCO))
    assert second["number"] == "RP-0002" and second["supersedes"] == "RP-0001" and second["redaction"] == "board"
    kept = read(x, f"/v1/reports/previews/{first['id']}", CCO)
    assert kept["superseded_by"] == "RP-0002" and kept["digest"] == first["digest"] and kept["sections"] == first["sections"]
    # The board's copy names no member of staff and no decision.
    board = json.dumps(second)
    for name in (p["display_name"] for p in read(x, "/v1/owners", OP)["owners"]):
        assert name not in board.replace(json.dumps(second["reviewer"]), ""), name
    assert "UWD-" not in board
    listed = read(x, "/v1/reports/previews", AUD)["reports"]
    assert [(p["number"], p["superseded_by"]) for p in listed] == [("RP-0002", None), ("RP-0001", "RP-0002")]
    assert status(x, "/v1/reports/previews", OP) == (403, "forbidden")
    assert status(x, "/v1/reports/previews/rpt_" + "0" * 20, CCO) == (404, "not_found")


def test_dg03c_the_deadline_record_keeps_the_facts_every_calculation_the_decision_and_the_receipt(x):
    ready(x, "insurer", "insurer-example")
    opened = incident(x, "insurer-example", event="cyber_incident", title="Vendor feed exposure (synthetic)")
    seen = ok(record(x, opened, "Facts", facts=[fact("determined", "2026-12-27T09:30:00-05:00")]))
    ok(record(x, opened, "Corrected", facts=[fact("determined", "2026-12-27T08:00:00-05:00")]))
    ok(confirm(x, opened))
    row = clock(seen, "incident-notice")
    ok(send(x, f"/v1/deadlines/{row['id']}/decision", {"decision": "notice", "reason_ref": "Memo LC-88"}, LEGAL))
    body = {"kind": "deadline_record", "incident_id": opened["id"], "reviewer_id": somebody(x, 0)["id"]}
    made = ok(send(x, "/v1/reports/previews", body, CCO))
    sections = {s["key"]: s for s in made["sections"]}
    assert list(sections) == ["facts", "calculations", "clocks", "decisions", "receipts"]
    assert len(sections["calculations"]["lines"]) == 2 and "Memo LC-88" in " ".join(sections["decisions"]["lines"])
    assert sections["receipts"]["state"] == "unsupported" and made["scope"]["incident"] == "INC-0001"
    assert made["final"] is False and made["submitted"] is False and "not a filing" in made["says"].lower()
    # Drafted over MCP, it is the same draft: a preview, for a person to review.
    listed, (result,) = mcp(x, CCO, [("report_preview", body)], x.ws)
    drafted = result.structuredContent
    assert drafted["number"] == "RP-0002" and drafted["supersedes"] == "RP-0001" and drafted["final"] is False
    assert drafted["sections"] == made["sections"]


# --- the regulated sample: what a first visitor reads ------------------------------------------------------------

def test_dg03c_the_sample_insurer_shows_its_clocks_its_obligations_and_its_appendix_read_only(w):  # noqa: F811
    listed = obligations(w, S_CCO)
    pack = only(p for p in listed["packs"] if p["state"] == "active")
    assert pack["id"] == "insurer-example" and pack["approver"]["name"] and listed["profile"]["entity"] == "insurer"
    states = {a["state"] for a in listed["applicability"]}
    assert {"not_assessed", "reviewed", "with_counsel"} <= states
    week = deadlines(w, S_CCO, before="2027-01-01")
    row = only(week["clocks"])
    assert row["incident"]["number"] == "INC-0001" and row["obligation"]["key"] == "incident-notice"
    assert row["legal_due_utc"] == "2026-12-30T14:30:00Z" and row["status"] == "running" and row["review"] == "confirmed"
    annual = sorted((c for c in deadlines(w, S_CCO)["clocks"] if c["obligation"]["key"] == "annual-certification"),
                    key=lambda c: c["covers_year"])
    assert [(c["covers_year"], c["status"]) for c in annual] == [(2025, "met"), (2026, "running")]
    reports = read(w, "/v1/reports/previews", S_CCO)["reports"]
    appendix = only(p for p in reports if p["kind"] == "ai_governance_appendix")
    whole = read(w, f"/v1/reports/previews/{appendix['id']}", S_AUDIT)
    lines = {s["key"]: " ".join(s["lines"]) for s in whole["sections"]}
    assert "17 systems" in lines["inventory"] and "14 in use" in lines["inventory"] and "2 retired" in lines["inventory"]
    assert "9 of 12" in lines["decisions"] and whole["final"] is False
    # The same answer over MCP, for the compliance officer's assistant. IT's assistant is not offered the question.
    _, (result,) = mcp(w, S_CCO, [("deadlines_list", {"before": "2027-01-01"})])
    assert result.structuredContent == week
    assert status(w, "/v1/deadlines", S_IT) == (403, "forbidden")
    assert [i for i in attention(w, S_COUNSEL) if i["event"] == "applicability_question"]


# --- the console -------------------------------------------------------------------------------------------------

def test_dg03c_console_a_profile_activates_nothing_and_counsel_activates_the_pack(browser):
    seen = browser["dg03c"]
    assert seen["before"] == {"requirements": 0, "compliance_activates": False,
                              "empty": "No rule set is switched on, so no requirement is in force here."}
    assert seen["after_profile"] == 0                        # an insurer in New York, and still nothing in force
    assert "Active" in seen["pack_states"] and seen["requirements"] == 7
    assert seen["soft"] and set(seen["soft"]) == {"No legal due time"}          # guidance and policy carry none
    assert seen["not_assessed"] is True                      # nothing is inferred from the profile
    assert (seen["decided"], seen["unknown"]) == ("Decided, waiting for a second check", "With counsel")
    assert "counsel" in seen["unknown_with"].lower() or "legal" in seen["unknown_with"].lower()
    assert seen["own_review"] == 0                           # nobody reviews a decision of their own
    assert seen["auditor_buttons"] == ["Agree", "Dispute"] and seen["reviewed"] == "Second check made"
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert set(seen["writes"]) <= set(seen["allowed_writes"])


def test_dg03c_console_a_clock_runs_from_a_fact_loosens_only_on_review_and_a_preview_is_never_final(browser):
    seen = browser["dg03c"]
    assert seen["yearly"] == ["Yearly filing covering 2026 | Running"]
    assert seen["opened"] == "Not started"                   # opening an incident starts no clock
    first = seen["first"]
    assert (first["state"], first["due"]) == ("Running", "Wed 30 Dec 2026, 09:30 ET")
    assert first["utc"] == "Wed 30 Dec 2026, 14:30 UTC" and first["awaiting"] is True and seen["method"] is True
    assert seen["compliance_confirms"] is False and seen["counsel_records"] is False
    # Two asks of one incident: naming the sender is this officer's, and the check is counsel's. The time is said once,
    # in the alerts strip.
    assert len(seen["attention"]) == 2 and all("Legal deadline, in the alert above" in row for row in seen["attention"])
    assert "Name sender" in seen["attention"][0] and "Counsel" in seen["attention"][1]
    assert "Wed 30 Dec 2026, 09:30 ET" in seen["attention_alert"]          # another zone than the page, so it is named
    assert seen["confirmed"]["awaiting"] is False
    # A later trigger would loosen the deadline. The earlier one governs until counsel has reviewed the change.
    assert seen["second"]["due"] == first["due"] and seen["first"]["proposed"] == ""
    assert seen["second"]["proposed"] == ("Change awaiting counsel's check Calculation 2 would move it to Wed 30 Dec "
                                          "2026, 11:30 ET. Until it is checked, this due time stands.")
    assert len(seen["pending"]) == 1 and seen["pending"][0].startswith("INC-0001")
    assert seen["third"]["due"] == "Wed 30 Dec 2026, 11:30 ET" and seen["third"]["awaiting"] is False
    assert seen["third"]["proposed"] == ""
    assert seen["kept"] == [True, False]                     # the first calculation is superseded and kept
    assert seen["met"]["state"] == "Met" and seen["receipt"] is True
    assert seen["subjects"] == ["Appendix · EX-21 Underwriting review, practice run", "Deadline record · INC-0001"]
    words = "Preview · not final, not signed, not submitted"
    assert seen["record"]["state"] == words and seen["record"]["sections"] and seen["record"]["omissions"] >= 1
    assert seen["appendix"]["state"] == words and seen["appendix"]["testing"] == "Not on record"
    assert seen["appendix"]["signatories"] and set(seen["appendix"]["signatories"]) == {"Open"}
    assert seen["appendix"]["unresolved"] >= 1 and seen["no_percentage"] is True
    assert seen["it_deadlines_link"] is False
    assert (seen["it_incident"], seen["it_deadlines"]) == ("Not available", "Not available")
