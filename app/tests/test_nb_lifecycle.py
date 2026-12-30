"""Next build, package ``lifecycle``: propose, tier, accept, attach, approve, go live, review, and triage what is found.

Workflows W1, W2 and W4 are each followed from the first step to the last, with a separate sign-in for each role.
Everything is synthetic and local: a sign-in is a stand-in with no password, an approval grants no access, a go-live
starts nothing, and a person's word is entered and never becomes a verified receipt.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from deputyguard import accounts
from deputyguard import connectors as cx
from deputyguard.ext import lifecycle_scheme as scheme

from conftest import APP, CHROME, NODE, free_port, only
from test_dg02 import (CLAUDE, OP, W1, W2, W3, asset, asset_id, auth, create, events, imp, installs, ok, op_world,
                       person_id, read, register, roster, send, status)
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03c import activate, profile

OWNER, REVIEWER, RISK, COMP, COUNSEL, SEC, OP2 = "owner", "reviewer", "risk", "compliance", "counsel", "security", "operator-2"
LOW = {"affects_people": "no", "data_class": "public", "autonomy": "suggests", "sends_outside": "no", "undo": "yes"}
MEDIUM = {**LOW, "data_class": "confidential"}
HIGH = {**LOW, "affects_people": "decides"}
KEYS = [key for key, _ in scheme.STAGES]
CONFIRMS = [key for key, _ in scheme.CONFIRMS]
INTAKE = {"name": "Refund helper", "purpose": "Drafts a refund decision for a claims handler", "business_unit": "Claims",
          "vendor": "Harbor Labs", "model": "Harbor small 2", "version": "1.0", "data_touched": "Claim files",
          "decisions": "Informs whether a refund is paid", "go_live": "2027-01-15", "type": "agent"}
HOSTILE = "<img src=x onerror=alert(1)>"


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def life(world, system: str, who: str = OP, **kw) -> dict:
    return read(world, f"/v1/assets/{system}/lifecycle", who, **kw)


def act(world, system: str, step: str, who: str, **body):
    return send(world, f"/v1/assets/{system}/{step}", body, who)


def propose(world, who: str = OP, answers: dict = MEDIUM, **over):
    return send(world, "/v1/proposals", {**INTAKE, **answers, "owner_id": world.ana, **over}, who)


def rows(world, who: str = OP) -> list[dict]:
    return read(world, "/v1/inventory/systems", who)["rows"]


def row(world, name: str, who: str = OP) -> dict:
    return only(r for r in rows(world, who) if r["name"] == name)


def line(page: dict, key: str) -> dict:
    return only(s for s in page["line"] if s["key"] == key)


def waiting(world, who: str) -> list[dict]:
    return read(world, "/v1/me/workbench", who)["rows"]


@pytest.fixture
def c(w):  # noqa: F811
    """A workspace of its own with every role signed in, and Ana Ruiz's sign-in tied to Ana Ruiz."""
    w.ws = create(w)
    accounts.set_plan(w.store, w.ws, "Professional", now=w.clock())
    roster(w)
    for who, role in ((OWNER, "owner"), (REVIEWER, "reviewer"), (RISK, "risk"), (COMP, "compliance"), (COUNSEL, "legal"),
                      (SEC, "security")):
        accounts.grant(w.store, w.ws, who, role, actor=OP, now=w.clock())
    w.ana, w.cy = person_id(w, "P-1"), person_id(w, "P-3")
    w.store.append_event(w.ws, "owner_linked", subject="P-1", actor=OP, at=w.clock(), payload={"member": OWNER})
    return w


def attach(world, system: str, who: str = OWNER) -> None:
    for piece in life(world, system, who)["evidence"]["required"]:
        ok(act(world, system, "evidence", who, item=piece["item"], reference=f"Shared drive, {piece['label']}"))


def approve(world, system: str, who: str = REVIEWER, **over):
    page = life(world, system, who)
    return act(world, system, "decision", who, **{"decision": "approve", "seen": page["revision"], "version": "1.0",
                                                  "expires_on": "2027-12-20", "kept_in": "Board minutes, 28 December", **over})


def accept(world, system: str, who: str = OWNER, **over):
    return act(world, system, "owner/answer", who, role="owner", response="accept", **over)


@pytest.fixture
def ready(c):
    """Refund helper: proposed by IT, accepted by Ana Ruiz, with every piece of evidence attached."""
    c.a = ok(propose(c))["asset"]["id"]
    ok(accept(c, c.a))
    attach(c, c.a)
    return c


@pytest.fixture
def live(ready):
    ok(approve(ready, ready.a))
    ok(act(ready, ready.a, "go-live", OP, on="2026-12-28"))
    return ready


# -- LIF-1, LIF-2: the intake and its tier ---------------------------------------------------------------------------

@pytest.mark.parametrize("who", [OP, OWNER])
def test_lif1_it_or_a_business_owner_proposes_a_system_and_the_record_is_at_proposed(c, who):
    made = ok(propose(c, who))
    page = life(c, made["asset"]["id"], who)

    assert made["stage"] == "Proposed" and made["console"] == f"/#/asset/{made['asset']['id']}"
    assert page["stage"]["stage"] == "proposed" and page["stage"]["since"]
    assert [s["key"] for s in page["stage"]["stages"]] == KEYS
    assert [s["key"] for s in page["stage"]["stages"] if s["reached_at"]] == ["proposed"]
    assert {k: page["intake"][k] for k in ("purpose", "business_unit", "vendor", "model", "version", "data_touched",
                                           "decisions", "go_live")} == {k: INTAKE[k] for k in INTAKE if k not in ("name", "type")}
    assert page["owner"] == {"name": None, "accepted": False, "asked": "Ana Ruiz"}
    assert row(c, "Refund helper")["stage"]["says"] == page["stage"]["label"]


def test_lif1_every_field_is_asked_for_and_a_name_already_listed_is_refused(c):
    for field in ("name", "purpose", "business_unit", "vendor", "model", "data_touched", "decisions", "go_live"):
        assert propose(c, **{field: "  "}).status_code == 400, field
    assert propose(c, go_live="2020-01-01").status_code == 400
    assert propose(c, answers={**LOW, "undo": None}).status_code == 400
    assert propose(c, owner_id=person_id(c, "P-2")).status_code in (400, 409)              # has left
    assert events(c, c.ws, "asset_proposed") == []
    ok(propose(c))
    assert code(propose(c, name="refund HELPER"))[0] == 409


def test_lif1_only_the_two_roles_propose_and_never_in_a_sample_or_another_workspace(c):
    for who in (REVIEWER, COMP, COUNSEL, SEC, RISK):
        assert code(propose(c, who)) == (403, "forbidden"), who
        form = read(c, "/v1/proposals/form", who)
        assert form["can_propose"] is False and "does not propose" in form["why_not"] and form["people"] == []
    for sample in ("ins-it", "ins-cco", "acct-tech"):
        assert send(c, "/v1/proposals", {**INTAKE, **LOW, "owner_id": c.ana}, sample).status_code in (403, 404)
        form = read(c, "/v1/proposals/form", sample)
        assert form["can_propose"] is False and "read-only" in form["why_not"]
    accounts.grant(c.store, (other := create(c, OP2, "Another firm")), RISK, "risk", actor=OP2, now=c.clock())
    a = ok(propose(c))["asset"]["id"]
    for path in (f"/v1/assets/{a}/lifecycle",):
        assert status(c, path, OP2)[0] == 404
    assert act(c, a, "tier", OP2, **HIGH).status_code == 404
    assert c.client.post(f"/v1/assets/{a}/decision", json={"decision": "refuse", "seen": 1, "note": "No"},
                         headers=auth(RISK, other)).status_code == 404


def test_lif2_changing_an_answer_changes_the_tier_its_reason_the_evidence_and_who_approves(c):
    seen = {name: read(c, "/v1/proposals/tier", OWNER, **answers) for name, answers in
            (("low", LOW), ("medium", MEDIUM), ("high", HIGH))}
    assert [seen[k]["tier"] for k in ("low", "medium", "high")] == ["low", "medium", "high"]
    assert [len(seen[k]["evidence"]) for k in ("low", "medium", "high")] == [2, 3, 4]
    assert seen["high"]["reason"] == "High, because it makes a decision about a person."
    assert "risk owner" in seen["high"]["approver"] and "risk owner" not in seen["low"]["approver"]
    assert seen["low"]["basis"] == "DeputyGuard's example scheme"
    # Two answers that are medium apart are high together: acting alone on what cannot be taken back.
    assert read(c, "/v1/proposals/tier", OWNER, **{**LOW, "autonomy": "alone"})["tier"] == "medium"
    assert read(c, "/v1/proposals/tier", OWNER, **{**LOW, "autonomy": "alone", "undo": "no"})["tier"] == "high"
    unset = read(c, "/v1/proposals/tier", OWNER, affects_people="no")
    assert unset["tier"] is None and unset["label"] == "Not set" and "Still to answer" in unset["reason"]
    assert status(c, "/v1/proposals/tier", OWNER, **{**LOW, "undo": "perhaps"})[0] == 400

    a = ok(propose(c))["asset"]["id"]
    before = life(c, a)
    after = ok(act(c, a, "tier", OWNER, **HIGH)) if ok(accept(c, a)) else None
    assert before["tier"]["tier"] == "medium" and after["tier"]["tier"] == "high"
    assert len(after["evidence"]["required"]) == 4 and row(c, "Refund helper")["tier"]["says"] == "High"
    assert act(c, a, "tier", OWNER, **HIGH).status_code == 409
    assert act(c, a, "tier", REVIEWER, **LOW).status_code == 403


def test_lif2_a_risk_class_on_a_list_is_the_lists_word_and_no_answers_means_not_set(c):
    ok(register(c, [asset("A-1", "Invoice matcher", owner_id="P-1", owner="Ana Ruiz", risk="high"),
                    asset("A-2", "Timesheet reminder")]))
    page = life(c, asset_id(c, "A-1"))
    assert page["tier"] is None and page["source_tier"]["tier"] == "high" and "source's word" in page["source_tier"]["says"]
    assert row(c, "Invoice matcher")["tier"]["basis"] == "Risk class on the systems list"
    assert life(c, asset_id(c, "A-2"))["tier"] is None


# -- W1 --------------------------------------------------------------------------------------------------------------

def test_w1_from_a_proposal_to_an_approval_of_the_version_in_service_with_a_review_date(c):
    profile(c, "insurer", who=COMP)
    ok(activate(c, "insurer-example", who=COUNSEL))
    a = ok(propose(c))["asset"]["id"]

    # The named owner accepts from their own workbench, and names a deputy.
    asked = only(i for i in waiting(c, OWNER) if i["object"]["id"] == a and i["mine"])
    assert asked["href"].startswith(f"/asset/{a}") and asked["action"]["query"]["at"] == "lc-accept"
    assert only(read(c, "/v1/me/systems", OWNER)["asks"])["needs_review"] is False                   # the tier sets that date
    ok(accept(c, a))
    assert life(c, a)["owner"] == {"name": "Ana Ruiz", "accepted": True, "asked": None}
    named = ok(act(c, a, "deputy", OWNER, person_id=c.cy))
    assert "Cy Okoro" in named["message"]
    ok(act(c, a, "owner/response", OP, role="backup", response="accept", note="Said yes by phone"))
    assert life(c, a)["deputy"] == "Cy Okoro"

    # It cannot be approved while a rule set waits for its decision or evidence is missing.
    page = life(c, a, REVIEWER)
    assert page["stage"]["stage"] == "proposed" and line(page, "assessed")["reached_at"] is None
    assert {b["key"] for b in page["blocks"]} == {"rules", "evidence"} and page["can"]["approve"] is True
    assert code(approve(c, a)) == (409, "not_ready")
    ok(send(c, "/v1/applicability", {"asset_id": a, "pack": "insurer-example", "decision": "applies",
                                     "activity": first_activity(), "basis": "It informs refunds"}, COMP))
    assert life(c, a)["stage"]["stage"] == "assessed" and line(life(c, a), "assessed")["reached_at"]
    attach(c, a)

    ask = only(i for i in waiting(c, REVIEWER) if i["object"]["id"] == a)
    assert ask["mine"] and ask["action"]["query"]["at"] == "lc-approve"
    done = ok(approve(c, a, conditions="A handler reads every draft"))
    held = done["approval"]
    assert done["stage"]["stage"] == "approved" and held["state"] == "approved" and held["version"] == "1.0"
    assert held["approver"] and held["expiry"] == "2027-12-20" and held["kept_in"] == "Board minutes, 28 December"
    assert done["approval_detail"]["conditions"] == "A handler reads every draft"

    assert only(i for i in waiting(c, OP) if i["object"]["id"] == a and i["mine"])["action"]["query"]["at"] == "lc-golive"
    end = ok(act(c, a, "go-live", OP, on="2026-12-28"))
    assert end["stage"]["stage"] == "in_service" and end["stage"]["since"] == "2026-12-28"
    assert end["review"]["next"] == "2027-06-28" and end["review"]["last"] is None                 # medium: 182 days
    assert end["approval"]["state"] == "approved" and end["approval"]["version"] == end["version"]["version"]
    assert row(c, "Refund helper")["next_review"]["date"] == "2027-06-28"
    assert [s["key"] for s in end["stage"]["stages"] if s["reached_at"]] == KEYS[:4]
    assert not [i for who in (OP, OWNER, REVIEWER) for i in waiting(c, who) if i["object"]["id"] == a and i["mine"]]


def first_activity() -> str:
    from deputyguard.obligations import CATALOGUE
    return sorted(CATALOGUE["insurer-example"]["covers"])[0]


def test_w1_the_service_and_not_the_page_keeps_the_proposer_and_the_owner_from_deciding(c):
    # The business owner proposes, then holds a reviewer's role as well: neither role, nor sign-in, lets them decide.
    a = ok(propose(c, OWNER))["asset"]["id"]
    accounts.revoke(c.store, c.ws, OWNER, actor=OP, now=c.clock())
    accounts.grant(c.store, c.ws, OWNER, "reviewer", actor=OP, now=c.clock())
    refused = act(c, a, "decision", OWNER, decision="refuse", seen=life(c, a, OWNER)["revision"], note="No")
    assert code(refused) == (403, "self_approval") and "You proposed this system" in refused.json()["error"]["message"]
    page = life(c, a, OWNER)
    assert page["can"]["approve"] is False and "Somebody else decides" in page["why_not"]
    # A second sign-in tied to the same person is the same person.
    c.store.append_event(c.ws, "owner_linked", subject="P-1", actor=OP, at=c.clock(), payload={"member": REVIEWER})
    assert code(act(c, a, "decision", REVIEWER, decision="refuse", seen=page["revision"], note="No")) == (403, "self_approval")
    assert events(c, c.ws, "approval_decided") == []


def test_w1_the_role_the_tier_and_the_revision_a_decision_was_made_on_are_all_held_by_the_service(ready):
    a, seen = ready.a, life(ready, ready.a)["revision"]
    for who in (OP, OWNER, COMP, SEC):
        assert code(act(ready, a, "decision", who, decision="refuse", seen=seen, note="No")) == (403, "forbidden"), who
    assert code(approve(ready, a, seen=seen - 1)) == (409, "stale_revision")
    assert code(approve(ready, a, version="2.0")) == (409, "stale_revision")
    assert approve(ready, a, expires_on="2020-01-01").status_code == 400
    for missing in ("version", "expires_on", "kept_in"):
        assert approve(ready, a, **{missing: None}).status_code == 400, missing
    assert act(ready, a, "decision", REVIEWER, decision="refuse", seen=seen).status_code == 400      # no reason given
    assert code(act(ready, a, "go-live", OP, on="2026-12-28")) == (409, "approval_required")
    ok(act(ready, a, "tier", OP, **HIGH))
    assert code(approve(ready, a)) == (403, "forbidden")
    assert life(ready, a, REVIEWER)["can"]["approve"] is False
    ok(act(ready, a, "evidence", OWNER, item="outcome_testing", reference="Shared drive, outcomes"))
    assert ok(approve(ready, a, RISK))["approval"]["state"] == "approved"


def test_w1_an_approver_refuses_with_a_reason_or_asks_for_more_and_the_owner_sees_the_question(ready):
    a = ready.a
    ok(act(ready, a, "decision", REVIEWER, decision="more", seen=life(ready, a)["revision"], note="Who watches it at night?"))
    ask = only(i for i in waiting(ready, OWNER) if i["object"]["id"] == a and i["mine"] and "question" in i["ask"])
    assert "Who watches it at night?" in ask["why"] and ask["action"]["query"]["at"] == "lc-evidence"
    assert not [i for i in waiting(ready, REVIEWER) if i["object"]["id"] == a and i["mine"]]
    ok(act(ready, a, "evidence", OWNER, item="other", reference="Rota, page 2", note="The night desk watches it"))
    assert [i for i in waiting(ready, REVIEWER) if i["object"]["id"] == a and i["mine"]]
    done = ok(act(ready, a, "decision", REVIEWER, decision="refuse", seen=life(ready, a)["revision"], note="No budget"))
    assert done["approval"]["state"] == "none" and "No budget" in done["approval_detail"]["says"]
    assert line(done, "approved")["mark"] == "Refused" and line(done, "approved")["reached_at"] is None
    assert code(act(ready, a, "go-live", OP, on="2026-12-28")) == (409, "approval_required")


def test_w1_an_approval_grants_no_access_and_evidence_is_only_where_it_is_kept(live):
    page = life(live, live.a)
    assert page["no_access"] == "An approval here is a record. It grants no access to anything."
    held = page["evidence"]["required"][0]["held"]
    assert held["reference"].startswith("Shared drive") and held["by_says"]
    assert read(live, f"/v1/assets/{live.a}").get("capabilities", []) == []
    kept = json.dumps([e.payload for e in events(live, live.ws) if e.kind.startswith(("asset_", "approval_"))])
    assert "verified" not in kept and "token" not in kept


# -- LIF-4, LIF-6, W4: when a review comes and when an approval no longer holds -----------------------------------------

def versions(world, version: str) -> None:
    """The registry connector reports the version it sees running."""
    cx.load_source(world.store, world.ws, "registry_api", {"spec": cx.SOURCE_SPEC, "connector": "registry_api", "frames": [
        {"from": world.clock().isoformat().replace("+00:00", "Z"), "pages": [[
            {"kind": "system", "key": world.key, "name": "Refund helper", "type": "agent",
             "lifecycle": "active", "deployment": {"id": "refund-prod", "revision": version, "state": "active"}}]]}]},
        at=world.clock())
    if not getattr(world, "enrolled", False):
        ok(send(world, "/v1/connectors/registry_api/enrollment", {}))
        world.enrolled = True
    ok(send(world, "/v1/connectors/registry_api/collections", {}))


def test_lif4_a_source_that_reports_a_new_version_puts_the_approval_out_of_date(live):
    live.key = only(e.subject for e in events(live, live.ws, "asset_proposed"))
    versions(live, "1.0")
    assert life(live, live.a)["approval"]["state"] == "approved"
    live.clock.set("2026-12-29T09:00:00Z")
    versions(live, "2.0")
    page = life(live, live.a)
    assert page["approval"]["state"] == "out_of_date" and page["stage"]["stage"] == "under_review"
    assert "names version 1.0, and 2.0 is in place" in page["says"]
    assert row(live, "Refund helper")["approval"]["says"] == "Approval out of date"

    # The approval reopens for an approver, and only an approval of the new version closes it.
    assert "again" in only(i for i in waiting(live, REVIEWER) if i["object"]["id"] == live.a)["ask"]
    ok(act(live, live.a, "review", OWNER, confirms=CONFIRMS))
    assert life(live, live.a)["stage"]["stage"] == "under_review"
    assert code(approve(live, live.a, version="1.0")) == (409, "stale_revision")
    again = ok(approve(live, live.a, version="2.0"))
    assert again["approval"]["version"] == "2.0" and again["stage"]["stage"] == "in_service"


def test_lif4_access_gained_after_the_approval_puts_it_out_of_date_too(live):
    live.key = only(e.subject for e in events(live, live.ws, "asset_proposed"))
    live.clock.set("2026-12-29T09:00:00Z")
    ok(imp(live, [{"asset_key": live.key, "resource": "payments", "resource_name": "Payments", "operation": "write",
                   "classification": "restricted"}], "2026-12-29T08:00:00Z",
           "access", "access_grants"))
    page = life(live, live.a)
    assert page["approval"]["state"] == "out_of_date" and "gained access" in page["says"]
    assert page["stage"]["stage"] == "under_review"


def test_lif4_access_reported_while_the_approver_reads_the_page_is_never_covered_unseen(ready):
    """An approval covers the access the approver was shown. A source that reports more in between makes them read it again."""
    seen = life(ready, ready.a, REVIEWER)["revision"]
    ok(imp(ready, [{"asset_key": only(e.subject for e in events(ready, ready.ws, "asset_proposed")), "resource": "payments",
                    "resource_name": "Payments", "operation": "write", "classification": "restricted"}], W2,
           "access", "access_grants"))
    assert life(ready, ready.a, REVIEWER)["revision"] != seen
    assert code(approve(ready, ready.a, seen=seen)) == (409, "stale_revision")
    assert events(ready, ready.ws, "approval_decided") == []
    ok(approve(ready, ready.a))


def test_w4_an_overdue_review_shows_for_the_owner_who_attests_under_their_own_sign_in(live):
    live.clock.set("2027-07-05T09:00:00Z")
    page = life(live, live.a)
    assert page["stage"]["stage"] == "under_review" and page["review"]["overdue"] is True
    ask = only(i for i in waiting(live, OWNER) if i["object"]["id"] == live.a and i["mine"])
    assert ask["action"]["label"] == "Attest" and ask["action"]["query"]["at"] == "lc-review"
    assert "review_overdue" in row(live, "Refund helper")["conditions"]
    said = {c["key"]: c["label"] for c in life(live, live.a, OWNER)["confirms"]}
    assert said["deputy"] == "No deputy is named, and that is still right"                           # never "still right" of nobody
    assert not [i for i in waiting(live, OP) if i["object"]["id"] == live.a and i["mine"]]           # it waits on the owner

    assert act(live, live.a, "review", OWNER, confirms=CONFIRMS[:-1]).status_code == 400
    assert act(live, live.a, "review", OWNER, confirms=CONFIRMS, next_review="2028-07-05").status_code == 400
    assert act(live, live.a, "review", REVIEWER, confirms=CONFIRMS).status_code == 403
    done = ok(act(live, live.a, "review", OWNER, confirms=CONFIRMS))
    kept = events(live, live.ws, "asset_kept")[-1]
    assert kept.actor == OWNER and kept.payload["own"] is True
    assert done["review"]["last"]["says"] == "Attested by Ana Ruiz under their own sign-in"
    assert done["review"]["next"] == "2028-01-03" and done["stage"]["stage"] == "in_service"
    assert "review_overdue" not in row(live, "Refund helper")["conditions"]
    assert not [i for i in waiting(live, OWNER) if i["object"]["id"] == live.a and i["mine"]]


def test_w4_a_review_it_enters_is_told_apart_from_the_owners_own(live):
    live.clock.set("2027-07-05T09:00:00Z")
    assert act(live, live.a, "review", OP, confirms=CONFIRMS).status_code == 400                      # how they confirmed
    done = ok(act(live, live.a, "review", OP, confirms=CONFIRMS, note="Confirmed by phone"))
    assert done["review"]["last"]["own"] is False
    assert done["review"]["last"]["says"].endswith("for Ana Ruiz, not verified")


# -- LIF-5, W2: what a source found ------------------------------------------------------------------------------------

@pytest.fixture
def found(c):
    """Three found things on the lists: two desktop apps on devices and one that only the access export names."""
    ok(register(c, [asset("A-1", "Invoice matcher", owner_id="P-1", owner="Ana Ruiz")]))
    ok(imp(c, installs("Claude", range(1, 7)) + installs("ChatGPT", range(1, 3)) + installs("Cursor", range(1, 2)), W2))
    ok(imp(c, [{"asset_key": "ghost-bot", "resource": "mailbox", "resource_name": "Mailbox", "operation": "read"}], W2, "access", "access_grants"))
    return c


def item(world, name: str, who: str = OP) -> dict:
    return only(i for i in read(world, "/v1/triage", who)["items"] if i["name"] == name)


def test_w2_a_found_item_is_in_its_needs_you_with_its_source_and_count(found):
    ask = only(i for i in waiting(found, OP) if i["object"]["label"] == CLAUDE)
    assert ask["mine"] and ask["action"]["query"]["at"] == "lc-triage" and ask["action"]["label"] == "Triage it"
    assert f"{CLAUDE}, 6 devices" in ask["why"] and "Device software inventory" in ask["why"]
    page = read(found, "/v1/triage", OP)
    assert page["waiting"] == len(page["items"]) == 4 and item(found, CLAUDE)["says"] == f"{CLAUDE}, 6 devices"


def test_w2_each_of_the_four_outcomes_closes_the_item_with_who_chose_it(found):
    target = asset_id(found, "A-1")
    # Add: the intake is filled from what the source says, and the item is on the list at Proposed.
    form = read(found, "/v1/proposals/form", OP, from_id=item(found, CLAUDE)["id"])
    assert form["found"]["name"] == CLAUDE and form["found"]["source"] == "Device software inventory"
    added = ok(propose(found, name=CLAUDE, from_id=item(found, CLAUDE)["id"], is_ai="ai"))
    # Not AI, a duplicate of a named record, and not allowed.
    not_ai = ok(send(found, "/v1/triage", {"item_id": item(found, "Cursor")["id"], "outcome": "not_ai", "reason": "A text editor"}))
    ghost = only(i for i in read(found, "/v1/triage", OP)["items"] if i["type"] == "asset")
    twin = ok(send(found, "/v1/triage", {"item_id": ghost["id"], "outcome": "duplicate", "is_ai": "ai", "target_id": target,
                                         "reason": "The same job under its old key"}))
    chat = item(found, "ChatGPT desktop app")
    stop = ok(send(found, "/v1/triage", {"item_id": chat["id"], "outcome": "not_allowed", "is_ai": "ai", "reason": "No agreement with the vendor"}))

    page = read(found, "/v1/triage", OP)
    outcomes = {i["name"]: i["outcome"] for i in page["items"] if i["outcome"]}
    assert page["waiting"] == 0 and page["says"] == "Every found item has an outcome."
    assert all(o["by_says"] and o["at"] and o["ai"] in ("AI", "Not AI") for o in outcomes.values())
    assert outcomes["Cursor"]["says"] == "Not AI" and outcomes[ghost["name"]]["says"] == "Duplicate of Invoice matcher"
    assert life(found, added["asset"]["id"])["stage"]["stage"] == "proposed"
    assert "Nothing has been stopped" in stop["says"] and stop["console"] == f"/#/quarantine/new/{stop['asset']['id']}"
    assert not_ai["outcome"] == "not_ai" and "stay apart" in twin["says"]
    assert not [i for i in waiting(found, OP) if i["key"].startswith("triage")]
    # The security lead is asked to take it out of service, on today's case path.
    ask = only(i for i in waiting(found, SEC) if i["object"]["id"] == stop["asset"]["id"] and i["mine"])
    assert ask["href"].startswith(f"/quarantine/new/{stop['asset']['id']}")
    assert read(found, f"/v1/assets/{stop['asset']['id']}/quarantine-preview", SEC)

    # A second answer to the same item is refused, and nothing was merged or deleted.
    assert send(found, "/v1/triage", {"item_id": chat["id"], "outcome": "not_ai", "reason": "Again"}).status_code in (404, 409)


def test_lif5_no_system_says_no_answer_recorded_after_triage(found):
    for i in read(found, "/v1/triage", OP)["items"]:
        ok(send(found, "/v1/triage", {"item_id": i["id"], "outcome": "not_allowed" if i["type"] == "asset" else "duplicate",
                                      "is_ai": "ai", "target_id": asset_id(found, "A-1"), "reason": "Settled"}))
    says = {r["name"]: r["ai"]["says"] for r in rows(found) if r["row"] == "system"}
    assert says and not [n for n, s in says.items() if "No answer recorded" in s], says


def test_w2_only_it_gives_an_outcome_and_only_to_an_item_a_source_found(found):
    chat = item(found, "ChatGPT desktop app")
    body = {"item_id": chat["id"], "outcome": "not_ai", "reason": "No"}
    for who in (OWNER, REVIEWER, COMP, SEC):
        assert code(send(found, "/v1/triage", body, who)) == (403, "forbidden"), who
    create(found, OP2, "Another firm")
    assert send(found, "/v1/triage", body, OP2).status_code == 404
    assert send(found, "/v1/triage", body, "ins-it").status_code in (403, 404)
    assert send(found, "/v1/triage", {**body, "item_id": asset_id(found, "A-1")}).status_code == 404
    assert send(found, "/v1/triage", {**body, "outcome": "duplicate", "is_ai": "ai"}).status_code in (400, 404)
    assert send(found, "/v1/triage", {**body, "outcome": "add"}).status_code == 400
    assert send(found, "/v1/triage", {**body, "reason": ""}).status_code == 400
    assert events(found, found.ws, "asset_triaged") == []


# -- LIF-8: a typed record says so -----------------------------------------------------------------------------------

def test_lif8_a_typed_record_says_entered_by_a_person_and_never_listed_by_a_source(ready):
    said = json.dumps([read(ready, "/v1/inventory/systems"), read(ready, f"/v1/assets/{ready.a}"), life(ready, ready.a),
                       read(ready, "/v1/findings"), read(ready, "/v1/me/workbench")])
    assert "Entered by a person" in said
    assert "Listed by a source" not in said and "From an uploaded file" not in said and "Reported by a source" not in said


# -- samples and older records -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("who", ["ins-cco", "ins-it", "acct-tech"])
def test_agt6_a_sample_invents_no_intake_and_no_approval_and_offers_no_control(w, who):  # noqa: F811
    for system in read(w, "/v1/lifecycle", who)["systems"]:
        page = life(w, system["id"], who)
        if system["name"] == "Claims Triage Draft":
            # DEMO-2: one system of the insurer sample is midway through approval, as fixture data. Its intake and tier
            # are the fixture's; nobody is shown as having approved it, and nothing is offered on it here either.
            assert page["approval"]["state"] == "none" and page["stage"]["stage"] == "assessed"
            assert not any(page["can"].values()) and page["steps"] == []
            assert {s["key"] for s in page["line"] if s["reached_at"]} == {"proposed", "assessed"}
            continue
        assert page["intake"] is None and page["approval"]["state"] in ("none", "claimed") and page["tier"] is None
        assert not any(page["can"].values()) and page["steps"] == []
        assert all(s["reached_at"] is None or s["basis"] for s in page["line"])
        if page["stage"]["stage"] == "in_service":
            assert [s["mark"] for s in page["line"][:2]] == ["Not recorded", "Not recorded"]
            assert line(page, "in_service")["mark"] in ("Reported by a source", "Entered by a person")


def test_agt6_a_proposed_and_an_in_service_system_differ_in_the_bar(live):
    b = ok(propose(live, name="Second helper"))["asset"]["id"]
    one, two = life(live, live.a), life(live, b)
    assert [s["state"] for s in one["line"]] != [s["state"] for s in two["line"]]
    assert all(s["reached_at"] for s in one["line"] if s["state"] == "done")
    held = {s["id"]: s for s in read(live, "/v1/lifecycle")["systems"]}
    assert held[b]["stage"] == two["stage"] and held[live.a]["approval"] == one["approval"]


def test_a_workspace_from_before_this_package_still_loads(c):
    ok(register(c, [asset("A-1", "Invoice matcher", owner_id="P-1", owner="Ana Ruiz", status="active")]))
    a = asset_id(c, "A-1")
    ok(send(c, f"/v1/assets/{a}/approval", {"approver": "Cy Okoro", "approved_on": "2026-12-01", "version": "v1", "kept_in": "Ticket 12"}))
    page = life(c, a)
    assert page["approval"]["state"] == "approved" and "Entered by a person, not verified" in page["approval_detail"]["says"]
    assert page["stage"]["stage"] == "in_service" and line(page, "proposed")["mark"] == "Not recorded"


def test_a_hostile_name_is_kept_and_returned_as_text(c):
    a = ok(propose(c, name=HOSTILE))["asset"]["id"]
    assert life(c, a)["asset"]["name"] == HOSTILE


# -- the console -------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def console():
    """The package's screens in headless Chrome on loopback at 1100 by 700, with a clock the walk can move."""
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world, port = op_world(), free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)

    def phase(name: str) -> dict:
        run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                              f"lifecycle:{name}"], capture_output=True, text=True, timeout=400)
        assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
        return json.loads(run.stdout)

    try:
        world.ws = create(world, OP, "Harbor Mutual")
        accounts.set_plan(world.store, world.ws, "Professional", now=world.clock())
        roster(world)
        for who, role in ((OWNER, "owner"), (REVIEWER, "reviewer"), (COMP, "compliance"), (COUNSEL, "legal"), (SEC, "security")):
            accounts.grant(world.store, world.ws, who, role, actor=OP, now=world.clock())
        world.store.append_event(world.ws, "owner_linked", subject="P-1", actor=OP, at=world.clock(), payload={"member": OWNER})
        profile(world, "insurer", who=COMP)
        ok(activate(world, "insurer-example", who=COUNSEL))
        ok(imp(world, installs("Claude", range(1, 7)) + installs("ChatGPT", range(1, 3))
               + installs("Cursor", range(1, 2)) + installs("GitHub Copilot", range(1, 2)), W2))
        ok(register(world, [asset("A-9", HOSTILE, owner_id="P-1", owner="Ana Ruiz")]))
        seen = {"sample": phase("sample"), "intake": phase("intake"), "triage": phase("triage")}
        world.key = only(e.subject for e in events(world, world.ws, "asset_proposed") if e.payload["name"] == "Refund helper")
        world.clock.set("2027-07-05T09:00:00Z")
        versions(world, "2.0")
        seen["review"] = phase("review")
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def clean(seen: dict) -> bool:
    return seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []


def test_the_console_module_is_registered():
    web = APP / "deputyguard" / "web"
    assert 'from "./ext-lifecycle.js"' in (web / "app.js").read_text(encoding="utf-8")
    assert 'href="/ui/ext-lifecycle.css"' in (web / "index.html").read_text(encoding="utf-8")


def test_console_w1_is_followed_from_the_first_step_to_the_last_with_a_sign_in_for_each_role(console):
    s = console["intake"]
    assert clean(s), (s["dead_controls"], s["console_errors"], s["requests_elsewhere"])
    assert s["window"] == [1100, 700]
    assert s["opened_from"] == {"workbench": True, "inventory": True}
    assert s["tiers"]["low"]["tier"] == "Low" and s["tiers"]["high"]["tier"] == "High"
    assert len(s["tiers"]["high"]["evidence"]) > len(s["tiers"]["low"]["evidence"])
    assert s["tiers"]["low"]["reason"] != s["tiers"]["high"]["reason"] and s["tiers"]["low"]["approver"] != s["tiers"]["high"]["approver"]
    assert s["stages"] == ["Proposed", "Assessed", "Approved", "In service"]
    assert s["accepted_from_workbench"] is True and s["deputy"] is True
    assert s["attached"]["missing_after"] == 0 and s["attached"]["asked"] == 3
    assert s["proposer_may_approve"] is False
    assert s["rule_row_lands"] is True and s["ticked"] is True and s["rule_said"]     # by screen, from their own row
    assert "grants no access" in s["approval_text"] and s["approval_text"].count("grants no access") == 1
    assert s["next_review"]


def test_console_w2_each_outcome_is_given_in_one_step(console):
    s = console["triage"]
    assert clean(s), (s["dead_controls"], s["console_errors"], s["requests_elsewhere"])
    assert s["asked"]["count"] == "6 devices" and s["filled_name"] == CLAUDE
    assert s["outcomes"] == ["Added", "Not AI", "Duplicate", "Not allowed"]
    assert s["left"] == 0 and s["security_lands_on"].startswith("#/quarantine/new/")


def test_console_w4_an_overdue_review_and_a_new_version(console):
    s = console["review"]
    assert clean(s), (s["dead_controls"], s["console_errors"], s["requests_elsewhere"])
    assert s["before"]["stage"] == "Under review" and s["overdue_view"] == ["Refund helper"]
    assert "their own sign-in" in s["attested"] and "Attest" in s["owner_actions"]
    assert s["reopened"] is True and s["after"]["stage"] == "In service"


def test_console_a_hostile_name_is_text_and_a_sample_has_no_control_of_this_package(console):
    s = console["sample"]
    assert clean(s), (s["dead_controls"], s["console_errors"], s["requests_elsewhere"])
    assert s["hostile"] == {"as_text": True, "elements": 0}
    # DEMO-1: the forms are drawn in a sample, and none of them holds a control that is on.
    assert s["controls"] == [] and "read-only" in s["propose_says"]
    assert s["bar"]["stages"] == [label for _, label in scheme.STAGES] and s["bar"]["overflow"] is False
