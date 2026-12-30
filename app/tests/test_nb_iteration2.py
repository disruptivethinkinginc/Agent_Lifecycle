"""Iteration 2 as one product: what the lifecycle, agent and casework packages say to each other.

Each package has its own tests. These hold the joins, which no package could see alone: an exception case with no
examination on a system's record, a proposed system that waits on the compliance officer, a review that has one form.
The end-to-end walk of W1 across all three, by screen and by role, is ``lifecycle:intake``. Everything is synthetic.
"""
from __future__ import annotations

from test_nb_casework import assign, desk, gaps, owed, ruled  # noqa: F401  (fixtures and helpers)
from test_nb_lifecycle import (COMP, COUNSEL, MEDIUM, OWNER, REVIEWER, accept, act, approve, attach, c, life, propose,  # noqa: F401
                               waiting)
from test_dg02 import OP, ok, read, send, w  # noqa: F401
from test_dg03c import activate, profile


def group(page: dict, key: str) -> dict | None:
    return next((g for g in page["groups"] if g["key"] == key), None)


def test_an_exception_case_about_testing_evidence_is_linked_from_its_system_and_from_no_other(gaps):  # noqa: F811
    d = gaps
    item = next(o for o in owed(d, "not_on_record") if o["asset"])
    gap = {"kind": item["kind"], "asset_id": item["asset"]["id"]}
    assign(d, [item], "Imani Castellanos")
    d.post("/v1/evidence-owed/answers", {**gap, "response": "cannot_supply", "reason": "Not kept"}, "compliance")
    case = d.post("/v1/evidence-owed/exceptions", {**gap, "owner_id": d.person("Dana Okafor"),
                                                   "interim_protection": "Read by hand", "due": "2027-02-12"}, "compliance")
    for who in ("compliance", "counsel", "auditor", "risk"):
        found = group(d.get(f"/v1/assets/{gap['asset_id']}/linked", who), "exceptions")
        assert [i["href"] for i in found["items"]] == [f"/exception/{case['id']}"] and case["number"] in found["items"][0]["label"], who
    other = next(o["asset"]["id"] for o in owed(d) if o["asset"] and o["asset"]["id"] != gap["asset_id"])
    assert group(d.get(f"/v1/assets/{other}/linked", "compliance"), "exceptions")["items"] == []
    # A role that may not open an exception case is not told that there is a list of them.
    assert group(d.get(f"/v1/assets/{gap['asset_id']}/linked", "operator"), "exceptions") is None


def test_a_proposed_system_waits_on_the_compliance_officer_until_every_rule_set_is_decided(c):  # noqa: F811
    profile(c, "insurer", who=COMP)
    ok(activate(c, "insurer-example", who=COUNSEL))
    a = ok(propose(c))["asset"]["id"]
    mine = [r for r in waiting(c, COMP) if r["ask"] == "Decide which rule sets reach Refund helper"]
    assert len(mine) == 1 and mine[0]["tab"] == "needs"
    assert mine[0]["action"]["href"] == "/obligations" and mine[0]["action"]["query"] == {"show": "not_assessed", "at": "assess-form"}
    assert read(c, "/v1/me/workbench", COMP)["needs_you"] == sum(r["tab"] == "needs" for r in waiting(c, COMP))
    # Sent to counsel, the question is counsel's. The compliance officer is not asked for it as well.
    row = next(r for r in read(c, "/v1/obligations", COMP)["applicability"] if r["asset"]["id"] == a)
    ok(send(c, "/v1/applicability", {"asset_id": a, "pack": row["pack"], "decision": "unknown", "basis": "Counsel to say"}, COMP))
    assert not [r for r in waiting(c, COMP) if r["ask"].startswith("Decide which rule sets") and r["tab"] == "needs"]
    assert [r for r in waiting(c, COUNSEL) if r["ask"] == "Answer whether a rule set reaches Refund helper" and r["tab"] == "needs"]


def test_a_tiered_system_in_service_has_one_place_to_record_a_review(c):  # noqa: F811
    a = ok(propose(c))["asset"]["id"]
    ok(accept(c, a))
    attach(c, a)
    ok(approve(c, a))
    ok(act(c, a, "go-live", OP, on="2026-12-28"))
    c.clock.set("2027-08-05T09:00:00Z")
    step = read(c, f"/v1/assets/{a}/header", OP)["next_step"]
    assert step["at"] != "keep-review" and "keep-review" not in (step["href"] or "")
    assert life(c, a, OWNER)["can"]["review"] is True


def test_no_open_item_is_not_said_beside_evidence_that_is_missing(desk):  # noqa: F811
    d = desk
    pricing = next(a for a in d.get("/v1/agents", "ins-cco", limit=200)["agents"] if a["key"] == "UW-07")["id"]
    items = d.get(f"/v1/assets/{pricing}/header", "ins-cco")["facts"]["open_items"]
    assert items["count"] == 0 and items["gaps"] == 2 and items["says"] == "2 decisions lack evidence"
    # Whoever may not read examinations is told nothing of them.
    told = d.get(f"/v1/assets/{pricing}/header", "ins-it")["facts"]["open_items"]
    assert told["gaps"] is None and told["says"] == "None"
