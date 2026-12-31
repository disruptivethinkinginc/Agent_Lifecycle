"""Where the gap packages meet: one package's record read by another package's page.

Each package has tests of its own. These cover the joins between them, which no single package could test alone.
Everything is synthetic, nothing here is a legal conclusion, and nothing is sent anywhere.
"""
from __future__ import annotations

from deputyguard import accounts

from conftest import only
from test_dg02 import OP, create, ok, plan, read, register, send
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg02c import LEGAL, hold, matter, staffed
from test_dg03 import REV, accept, decide, in_review
from test_dg03 import pro  # noqa: F401  (the fixture: a Professional workspace with a reviewer)
from test_dg04 import build
from test_dg05 import approve, case, draft

SEC = "security"


def verdict(world, asset_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/assets/{asset_id}/verdict", who)


def test_a_system_inside_a_part_left_out_by_choice_never_reads_as_nothing_open(w):  # noqa: F811
    """Industry states what a workspace covers; record makes the one verdict. The verdict says the limit first."""
    w.ws = create(w, name="Harbor Line Architecture")
    plan(w, w.ws, "Professional")
    accounts.grant(w.store, w.ws, SEC, "security", actor="fixture", now=w.clock())
    ok(register(w, [
        {"asset_key": "A-1", "name": "Plant log summarizer", "type": "agent", "purpose": "Summarises logs"},
        {"asset_key": "A-2", "name": "Meeting notes helper", "type": "agent", "purpose": "Writes up meetings"}]))
    by_key = {a["key"]: a["id"] for a in read(w, "/v1/agents", limit=200)["agents"]}
    inside, other = by_key["A-1"], by_key["A-2"]

    before = verdict(w, inside)
    assert before["not_assessed"] is None and "Not assessed" not in before["line"]

    body = {"kind": "zone", "label": "Control room", "state": "out_by_choice",
            "note": "Only approved exports leave the control room", "asset_ids": [inside]}
    ok(send(w, "/v1/boundary", body, SEC, workspace=w.ws))

    after = verdict(w, inside)
    assert after["not_assessed"] == 'Left out by choice: it is inside "Control room", which this workspace does not cover'
    assert after["line"].startswith(after["not_assessed"])
    assert after["remains"][0].startswith(after["not_assessed"]) and "not a finding that it is clear" in after["remains"][0]
    assert after["remains_says"] != "Nothing open"
    # The list of verdicts carries the same line, and a system outside that part is untouched.
    rows = {r["asset"]["id"]: r for r in read(w, "/v1/verdicts")["verdicts"]}
    assert rows[inside]["line"] == after["line"]
    assert verdict(w, other)["not_assessed"] is None and "Not assessed" not in rows[other]["line"]

    # Stated as in scope again, the limit is gone from the verdict: the next read says so.
    ok(send(w, "/v1/boundary", {**body, "state": "in_scope", "asset_ids": []}, SEC, workspace=w.ws))
    assert verdict(w, inside)["not_assessed"] is None


def test_a_consequence_level_carries_its_reason(w):  # noqa: F811
    """WD-16: "Medium consequence" alone told a new administrator nothing. Each level says why it is that level."""
    page = read(w, "/v1/findings", "acct-tech")
    found = page["needs_decision"] + (page["baseline_review"]["findings"] if page["baseline_review"] else [])
    assert found
    for f in found:
        says = f["consequence_says"]
        assert says.startswith(f"{f['consequence'].capitalize()}: ") and says.endswith("."), (f["rule"], f["variant"], says)
    by_rule = {(f["rule"], f["consequence"]): f["consequence_says"] for f in found}
    assert "ran again" in by_rule[("retired_activity_returned", "high")]
    assert any("nobody answers for it" in says for (rule, _), says in by_rule.items() if rule == "owner_missing")
    # The reason is a sentence about the rule that raised it, never a score and never a legal conclusion.
    assert not any(word in says.lower() for says in by_rule.values() for word in ("score", "compliant", "violation"))


def theirs_week(world) -> dict:
    return read(world, "/v1/me/desk", "auditor", workspace=world.ws)["week"]


def test_what_others_recorded_is_counted_in_plain_words_and_gives_away_no_restricted_record(w):  # noqa: F811
    """People counts what other members recorded since somebody last looked; Legal keeps a matter and its holds
    to counsel. The restriction applies before the count: a reviewer's count holds no entry about a matter, a
    hold or an incident, and nothing in it is named by the stored kind of entry."""
    w.ws = create(w, name="Harbor Line Architecture")
    plan(w, w.ws, "Professional")
    for key, role in (("reviewer", "reviewer"), ("counsel", "legal")):
        accounts.grant(w.store, w.ws, key, role, actor="fixture", now=w.clock())
    ok(register(w, [{"asset_key": "A-1", "name": "Plant log summarizer", "type": "agent", "purpose": "Summarises logs"}]))
    asset = only(read(w, "/v1/agents", limit=200)["agents"])["id"]
    week_before = read(w, "/v1/me/desk", "reviewer", workspace=w.ws)["week"]
    opened = ok(send(w, "/v1/matters", {"title": "Vendor dispute"}, "counsel", workspace=w.ws))
    held = only(ok(send(w, f"/v1/matters/{opened['id']}/holds",
                        {"asset_id": asset, "items": ["Assistant memory"],
                         "custodians": [{"source": "Storage", "custodian": "Records team"}]}, "counsel",
                        workspace=w.ws))["holds"])
    ok(send(w, f"/v1/matters/{opened['id']}/custodian-steps",
            {"hold_id": held["id"], "source": "Storage", "step": "told", "method": "email"}, "counsel", workspace=w.ws))
    ok(send(w, f"/v1/matters/{opened['id']}/acknowledgements",
            {"hold_id": held["id"], "source": "Storage", "by": "Records team", "note": "By phone"}, "counsel",
            workspace=w.ws))
    kinds = {e.kind for e in w.store.events(w.ws)}
    assert {"matter_opened", "hold_placed", "hold_acknowledged"} <= kinds
    # The week's three counts are taken the same way: a custodian's answer to counsel moves none of a reviewer's.
    assert {k: v for k, v in read(w, "/v1/me/desk", "reviewer", workspace=w.ws)["week"].items() if k != "says"} == {
        k: v for k, v in week_before.items() if k != "says"}

    seen = read(w, "/v1/me/desk", "reviewer", workspace=w.ws)["since"]
    said = " ".join(x["says"] for x in seen["entries"])
    assert seen["entries"] and seen["total"] == sum(x["count"] for x in seen["entries"])
    for word in ("matter", "hold", "incident", "_", "destruction", "quarantine", "import by", "membership granted"):
        assert word not in said.lower(), (word, said)
    assert not [x for x in seen["entries"] if x["kind"].startswith(("matter", "hold", "incident", "counsel"))]
    assert "about lists brought in" in said and "about who is in the workspace" in said
    # A second counsel, who may read a matter, is told that entries about matters and holds exist.
    accounts.grant(w.store, w.ws, "auditor", "legal", actor="fixture", now=w.clock())
    theirs = read(w, "/v1/me/desk", "auditor", workspace=w.ws)["since"]
    legal = only(x for x in theirs["entries"] if x["kind"] == "legal")
    assert legal["says"] == "about matters and holds" and legal["count"] >= 4      # the matter, the hold, two answers
    assert theirs_week(w)["verified"] > week_before["verified"]


# -- Found by the second round of simulated participants, in records a person would sign or send ------------------

def test_a_rejected_retirement_plan_is_never_recorded_as_approved_and_does_not_move_the_stage(w):  # noqa: F811
    """A records manager rejected a plan. The printable record named her as the person who approved it, and the
    system's stage moved to "being retired" as if the work had started."""
    world = build(w)
    made = ok(draft(world))
    before = read(world, f"/v1/assets/{world.a1}/verdict")["rail"][4]
    assert (before["key"], before["state"]) == ("retired", "none")                 # a draft starts nothing

    rejected = ok(approve(world, made["id"], decision="reject", note="No retention rule is named for the invoices"))
    assert rejected["plan"]["approval"]["state"] == "rejected"
    people = case(world, made["id"])["people"]
    assert people["approved"] is None and people["rejected"]
    assert people["plan_says"].startswith("Plan rejected by ") and "approved by" not in people["plan_says"]
    who = only(s for s in read(world, f"/v1/retirements/{made['id']}/document")["sections"] if s["heading"] == "Who")
    said = " ".join(who["lines"])
    assert "Plan rejected by" in said and "Plan approved by" not in said
    # A rejected plan has started nothing: the stage stays where a draft left it.
    after = read(world, f"/v1/assets/{world.a1}/verdict")["rail"][4]
    assert (after["key"], after["state"]) == ("retired", "none")

    # Approved by a reviewer, the record names the approver and the stage is under way.
    approved = ok(approve(world, made["id"]))
    assert approved["plan"]["approval"]["state"] == "current"
    people = case(world, made["id"])["people"]
    assert people["approved"] and people["rejected"] is None and people["plan_says"].startswith("Plan approved by ")
    assert read(world, f"/v1/assets/{world.a1}/verdict")["rail"][4]["state"] == "now"


def release(world, matter_id: str, hold_id: str, reason: str):
    revision = read(world, f"/v1/matters/{matter_id}", LEGAL)["revision"]
    return send(world, f"/v1/matters/{matter_id}/release",
                {"hold_id": hold_id, "expected_revision": revision, "reason": reason}, LEGAL)


def test_releasing_one_hold_never_tells_a_custodian_that_a_reference_still_in_force_is_released(w):  # noqa: F811
    """Counsel placed two holds on one system. Everyone is given one reference for a system, so both notices
    carried it. Releasing one produced a notice saying the reference was released and that usual retention rules
    applied again, while the other hold was still in force."""
    world = staffed(build(w))
    opened = matter(world)
    first = only(ok(hold(world, opened["id"], world.a1))["holds"])
    ok(hold(world, opened["id"], world.a1, items=["Invoice exports"],
            custodians=[{"source": "Finance share", "custodian": "Finance operations"}]))
    released = ok(release(world, opened["id"], first["id"], "The first request was narrowed"))
    gone = only(h for h in released["holds"] if h["id"] == first["id"])
    notice = gone["bindings"][0]["release_notice"]["text"]
    assert "still in force" in notice and "usual retention rules apply again" not in notice
    assert "approves no deletion" in notice
    # The block itself never lifted: the other hold still restricts disposal.
    assert read(world, f"/v1/assets/{world.a1}/constraints")["blocked"] is True

    # Released when no other hold covers the system, the notice says the usual rules apply again.
    other = only(h for h in released["holds"] if h["id"] != first["id"])
    done = ok(release(world, opened["id"], other["id"], "The dispute was settled"))
    last = only(h for h in done["holds"] if h["id"] == other["id"])["bindings"][0]["release_notice"]["text"]
    assert "usual retention rules apply again" in last and "still in force" not in last


def test_an_incident_with_no_rule_set_answers_the_risk_assessment_question_plainly(w):  # noqa: F811
    """Legal lets the security lead open a plain incident with no rule set; industry's page reads every incident.

    Found in the second round: the page asked for the assessment of such an incident and the service fell over.
    """
    w.ws = create(w, name="Harbor Line Architecture")
    plan(w, w.ws, "Professional")
    staffed(w)
    opened = ok(send(w, "/v1/incident-reports", {
        "title": "Invoice assistant sent files outside (synthetic)",
        "what_happened": "The assistant emailed three invoices to an outside address on Monday."}, SEC))
    assert opened["pack"] is None
    path = f"/v1/incidents/{opened['id']}/assessment"
    page = read(w, path, SEC)
    assert page["applies"] is False and page["factors"] == [] and page["can_record"] is False
    assert "no rule set" in page["says"]
    refused = send(w, path, {"expected_revision": 0, "factors": [], "reading": "not_concluded", "kept_in": "A file"}, SEC)
    assert refused.status_code in (400, 409), refused.text


def test_a_reason_that_is_too_long_is_refused_with_the_limit_in_words(pro):  # noqa: F811
    """Found in the second round: a 390-character reason was answered "note is not valid" and the limit was a guess."""
    request_id = in_review(pro)
    refused = decide(pro, request_id, "reject", note="x" * 390)
    assert refused.status_code == 400
    says = refused.json()["error"]["message"]
    assert "too long" in says and "390 characters" in says and "300 characters" in says and "x" * 20 not in says
    fits = decide(pro, request_id, "reject", note="x" * 300)
    assert fits.status_code == 200, fits.text


def test_every_list_names_whoever_accepted_a_system_and_never_a_leaver_as_answering_for_it(pro):  # noqa: F811
    """The list of systems is read by Today, Inventory, the map and the brief; an acceptance is recorded elsewhere.

    Found in the second round: after Cy Okoro accepted the invoice matcher, the one-page brief a person prints
    still named Bo Lind, who had left, as answering for it, and counted it as having an accountable owner.
    """
    def listed() -> dict:
        return {a["key"]: a for a in read(pro, "/v1/agents", limit=200)["agents"]}

    def brief() -> tuple[dict, dict]:
        page = read(pro, "/v1/brief")
        return {o["who"]: o for o in page["owners"]}, page

    before = listed()
    assert before["A-1"]["owners"]["business"] == "Bo Lind"            # what the list names is still said as it is
    assert before["A-1"]["answers"] == {"name": "Bo Lind", "state": "departed", "basis": "register"}
    assert before["A-2"]["answers"] == {"name": None, "state": "unassigned", "basis": "register"}
    who, page = brief()
    assert who["Bo Lind (has left)"]["systems"] == ["Invoice matcher"] and who["Bo Lind (has left)"]["named"] is False
    assert who["Nobody named"]["systems"] == ["Timesheet reminder"]
    assert page["coverage"]["systems"] == 2 and page["coverage"]["unowned"] == 2
    assert "2 with no accountable owner" in page["headline"]

    ok(accept(pro, pro.a1, pro.cy))
    after = listed()
    assert after["A-1"]["owners"]["business"] == "Bo Lind"
    assert after["A-1"]["answers"] == {"name": "Cy Okoro", "state": "active", "basis": "accepted"}
    who, page = brief()
    assert who["Cy Okoro"]["systems"] == ["Invoice matcher"] and who["Cy Okoro"]["named"] is True
    assert not any("Bo Lind" in name for name in who)
    assert page["coverage"]["unowned"] == 1 and "1 with no accountable owner" in page["headline"]
    # The copy without staff names says the same thing without the names.
    board = read(pro, "/v1/brief", copy="board")
    assert "Cy Okoro" not in str(board) and "Bo Lind" not in str(board)
    assert sorted(o["who"] for o in board["owners"]) == ["A named owner", "Nobody named"]
