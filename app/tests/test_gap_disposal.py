"""Gap package ``disposal``: retirement and disposal cases, records, retention and copies held elsewhere.

One acceptance test or more for each gap the package builds (G-020, G-025, G-031, G-036, G-051, G-052, G-059,
G-065 to G-068, G-104, G-108, G-112 to G-114). Everything is synthetic. Nothing is disposed of, restored or sent:
a clearance is permission to begin, a typed statement is never proof, and a sample document is never a certificate.
"""
from __future__ import annotations

import json
import re

import pytest

import pins_disposal

from deputyguard import accounts
from deputyguard import smb_fixture as fx
from deputyguard.ext import disposal as pkg
from deputyguard.operations import MCP_TOOLS, OPERATIONS
from deputyguard.retirements import KINDS_NOT_ADDED, MORE_DATA_THINGS, MORE_THINGS, one_date

from conftest import only
from test_dg02 import OP, auth, ok, plan, read, send
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, err
from test_dg04 import at, build
from test_dg05 import approve, approved, by, case, draft, receipts, settle, stamp
from test_dg06 import (BACKUP, DAY, DESTROY, DETACH, backed_up, certified, clear, cleared, dcase, handed_off,
                       pending_backup, proof, request, row, sign, take, task)
from test_dg07 import paired

RECORDS = "records"
NAMES = {OP: "Dana Whitfield", REV: "Ravi Menon", RECORDS: "Mei Tanaka"}       # invented people


def named(world):
    """Each sign-in says who they are before anything is recorded, so that every record can name a person."""
    for key, name in NAMES.items():
        assert world.client.post("/v1/account/name", json={"name": name}, headers=auth(key)).status_code == 200
    return world


@pytest.fixture
def r(w):  # noqa: F811
    """The estate of DG-04 on Professional, worked by named people."""
    return build(named(w))


@pytest.fixture
def p(w):  # noqa: F811
    """Premium, worked by named people: the assistant is retired; one backup can still be recovered for 19 days."""
    world = build(named(w), "Premium")
    world.retirement = backed_up(world)
    return world


def clearance(world, case_id: str, decision: str = "approve", who: str = REV, **over):
    body = {"decision": decision, **over}
    if decision != "withdraw":
        body.setdefault("expected_digest", dcase(world, case_id, who)["manifest"]["digest"])
    return send(world, f"/v1/destructions/{case_id}/clearances", body, who)


def ref(view: dict, label: str) -> str:
    return row(view, label)["ref"]


def records_manager(world) -> str:
    accounts.grant(world.store, world.ws, RECORDS, "records", actor="fixture", now=world.clock())
    return RECORDS


def system(world, who: str = OP) -> dict:
    return read(world, f"/v1/retention/systems/{world.a1}", who)


def rule(world, name: str = "Client work files", who: str = OP, **over) -> str:
    body = {"name": name, "covers": "Documents made while working for a client", "period": "7 years",
            "counted_from": "after the engagement ends", "basis": "Firm policy FP-12", **over}
    page = ok(send(world, "/v1/retention/rules", body, who))
    return only(x["id"] for x in page["rules"] if x["name"] == name)


def record(world, who: str = OP, **over):
    body = {"what": "Client conversation transcripts", "kept_in": "Assistant memory", "holder": "Storage administrator",
            **over}
    return send(world, f"/v1/retention/systems/{world.a1}/records", {k: v for k, v in body.items() if v is not None},
                who)


# --- G-031: one recoverable-until date, with its source -----------------------------------------------------------

def test_g031_one_date_with_its_source_is_shown_on_the_disposal_case_and_on_the_retirement_case(p):
    case_id = pending_backup(p)
    view = dcase(p, case_id)
    left = only(view["recovery"])
    assert (left["until"], left["source"], left["disagree"], left["days_remaining"]) == (
        "2027-01-16", "Backup system", False, 19)
    # Both reports are kept, each with the case it was made on, and they agree.
    assert sorted((s["date"], s["where"]) for s in left["sources"]) == sorted(
        [("2027-01-16", view["retirement"]["number"]), ("2027-01-16", view["number"])])
    assert left["says"].startswith("Recoverable until 2027-01-16. Source: Backup system")
    assert row(view, BACKUP)["recoverable_until"]["date"] == "2027-01-16"
    # The retirement case says the same date from the same reports.
    kept = only(o for o in case(p, p.retirement)["obligations"] if o["kind"] == "recoverable")
    assert kept["recoverable_until"]["date"] == "2027-01-16" and not kept["recoverable_until"]["disagree"]
    assert any("still recoverable until 2027-01-16" in text for text in case(p, p.retirement)["destruction"]["reasons"])


def test_g031_two_reports_that_differ_are_a_disagreement_and_the_later_date_governs(w):  # noqa: F811
    world = build(w, "Premium")
    world.retirement = backed_up(world, until="2027-01-27")          # the retirement case was told 27 January
    case_id = pending_backup(world)                                  # its own system now reports 16 January
    # Nobody in this workspace has said who they are, so a record names the role and says no person is recorded.
    assert dcase(world, case_id)["approval"]["by_says"] == "the reviewer role, no person recorded"
    view = dcase(world, case_id)
    left = only(view["recovery"])
    assert (left["until"], left["disagree"], left["days_remaining"]) == ("2027-01-27", True, 30)
    assert {s["date"] for s in left["sources"]} == {"2027-01-16", "2027-01-27"}
    assert "disagree" in left["says"] and "The later date, 2027-01-27, governs" in left["says"]
    assert view["headline"] == "Disposal pending · 1 copy can still be recovered · recheck on 2027-01-27"
    assert "disagree" in row(view, BACKUP)["reason"]
    kept = only(o for o in case(world, world.retirement)["obligations"] if o["kind"] == "recoverable")
    assert kept["recoverable_until"]["date"] == "2027-01-27" and kept["recoverable_until"]["disagree"]
    # The earlier date passing asks for nothing: the copy is treated as recoverable until the later one.
    at(world, 20 * DAY)
    later = dcase(world, case_id)
    assert later["decision"] == "awaiting_recovery_window" and row(later, BACKUP)["state"] == "recoverable"


def test_g031_the_rule_and_the_sample_files_name_one_date():
    assert one_date([]) is None
    one = one_date([{"date": "2027-01-16", "source": "Backup system", "where": "DG-1043"}])
    assert (one["date"], one["source"], one["disagree"]) == ("2027-01-16", "Backup system", False)
    files = fx.operator_samples()
    backup = [line for name in ("workspace-11-quarantine-readings-2.csv", "workspace-14-retirement-receipts-2.csv",
                                "workspace-16-destruction-receipts-1.csv")
              for line in files[name].splitlines() if "Backup" in line and ("residual" in line or "isolated" in line)]
    assert len(backup) == 3 and all(",2027-01-16," in line for line in backup)


# --- G-025, G-068: a clearance in part, refused, withdrawn; who gave it and what they saw ---------------------------

def test_g025_a_clearance_can_cover_part_of_the_list_and_only_that_part_can_be_worked(p):
    made = ok(request(p))
    view = dcase(p, made["id"])
    part = [ref(view, "Its schedule"), ref(view, "Assistant memory")]
    out = ok(clearance(p, made["id"], items=part, only_if="Only after the month-end close"))
    approval = out["approval"]
    assert (approval["state"], approval["partial"]) == ("current", True)
    assert approval["cleared"] == part and ref(view, BACKUP) in approval["not_cleared"]
    assert approval["condition"] == "Only after the month-end close"
    assert out["headline"] == "Cleared in part · 2 of 10 items · nothing is disposed of yet"
    assert row(out, "Its schedule")["cleared"] is True and row(out, BACKUP)["cleared"] is False
    # Work can be handed off for what was cleared, and for nothing else.
    ok(task(p, made["id"], "Its schedule", "t1"))
    assert err(task(p, made["id"], BACKUP, "t2")) == (409, "not_cleared")
    # A report for an item that was not cleared shows what was there, not what the work did.
    at(p, 180)
    now = dcase(p, made["id"])
    rows = [x for x in proof(now, now["as_of"]) if x["item"] in (part[0], ref(now, "Runner on FIN-14"))]
    after = ok(take(p, made["id"], rows))["case"]
    assert row(after, "Its schedule")["state"] == "disposed"
    assert row(after, "Runner on FIN-14")["state"] != "disposed"
    assert any("not in the part of the list that was cleared" in (x["why"] or "") for x in after["receipts"])
    # Nothing is signed on part of a list, and the rest can be cleared later.
    assert err(sign(p, made["id"]))[0] == 409
    whole = ok(clearance(p, made["id"]))
    assert whole["approval"]["partial"] is False and whole["approval"]["not_cleared"] == []
    assert [c["decision"] for c in whole["clearances"]] == ["cleared_in_part", "cleared"]
    # Only items of the two lists of work can be named.
    assert err(clearance(p, made["id"], items=["M99"]))[0] == 400
    assert err(clearance(p, made["id"], items=["Payroll runner"]))[0] == 400


def test_g025_a_list_is_refused_with_a_reason_and_a_clearance_is_withdrawn_only_before_work_starts(p):
    made = ok(request(p))
    assert err(clearance(p, made["id"], "reject"))[0] == 400                        # a refusal needs its reason
    refused = ok(clearance(p, made["id"], "reject", note="The backup is still inside its contract term"))
    assert refused["approval"]["state"] == "rejected"
    assert only(refused["clearances"])["decision"] == "refused"
    assert only(refused["clearances"])["note"] == "The backup is still inside its contract term"
    assert err(clearance(p, made["id"], "withdraw", note="Nothing to withdraw")) == (409, "not_pending")
    # Cleared, then withdrawn before anything was handed off.
    assert "withdraw" in ok(clearance(p, made["id"]))["offers"]
    assert err(clearance(p, made["id"], "withdraw", who=OP, note="x"))[0] == 403    # never the person who asked
    assert err(clearance(p, made["id"], "withdraw"))[0] == 400                      # a withdrawal needs its reason
    gone = ok(clearance(p, made["id"], "withdraw", note="Counsel asked us to wait"))
    assert gone["approval"]["state"] == "withdrawn" and gone["decision"] == "blocked"
    assert gone["headline"] == "Blocked · the clearance was withdrawn before any work started"
    assert [c["decision"] for c in gone["clearances"]] == ["refused", "cleared", "withdrawn"]
    assert err(task(p, made["id"], "Its schedule", "t1")) == (409, "not_approved")
    assert "clear" in dcase(p, made["id"], REV)["offers"]
    # Once a task is with a custodian, the clearance is not withdrawn: the case is stopped instead.
    ok(clearance(p, made["id"]))
    ok(task(p, made["id"], "Its schedule", "t2"))
    assert err(clearance(p, made["id"], "withdraw", note="Too late")) == (409, "work_started")
    assert "withdraw" not in dcase(p, made["id"], REV)["offers"]


def test_g068_a_clearance_names_the_person_and_keeps_the_exact_list_they_saw(p):
    case_id = cleared(p)                                             # through the older route: the same record
    view = dcase(p, case_id)
    given = only(view["clearances"])
    assert given["by"] == REV and given["by_says"] == "Ravi Menon, Reviewer"
    assert given["fingerprint"] == view["manifest"]["digest"] and given["same_list_as_now"] is True
    assert [(x["ref"], x["label"]) for x in given["list"]] == [(m["ref"], m["label"]) for m in view["manifest"]["rows"]]
    assert given["at"] and given["recorded_at"]
    assert view["approval"]["by_says"] == given["by_says"] and view["approval"]["fingerprint"] == given["fingerprint"]
    assert view["people"]["asked"].endswith(", IT operator") and view["people"]["cleared"] == given["by_says"]
    # No assistant decides, and the route is a reviewer's.
    op = only(o for o in OPERATIONS if o.name == "destruction_clearance")
    assert op.permission == "destruction.review" and op.name not in MCP_TOOLS
    assert err(clearance(p, case_id, who=OP))[0] == 403


def test_g068_the_sample_document_names_who_asked_cleared_and_signed(p):
    case_id = certified(p)
    sample = read(p, f"/v1/destructions/{case_id}/certificate")["certificate"]
    assert sample["signed_by_says"].endswith(", Reviewer") and sample["requested_by_says"].endswith(", IT operator")
    assert all(a["by_says"].endswith(", Reviewer") for a in sample["approvals"])
    first = sample["text"].splitlines()[5]
    assert "Requested by" in first and ", IT operator" in first and ", Reviewer" in first


# --- G-020: one plan sentence ---------------------------------------------------------------------------------------

def test_g020_a_case_says_one_sentence_about_the_plan_and_no_risk_line_sells_one(p):
    case_id = pending_backup(p)
    premium = "This workspace is on the Premium plan. It includes checked retirement and disposal cases."
    assert dcase(p, case_id)["plan_sentence"].startswith(premium)
    assert case(p, p.retirement)["plan_sentence"] == dcase(p, case_id)["plan_sentence"]
    assert read(p, f"/v1/assets/{p.a1}/retirement-preview")["plan_sentence"].startswith(premium)
    assert read(p, f"/v1/assets/{p.a1}/destruction-preview")["plan_sentence"].startswith(premium)
    # After a downgrade the case says which plan changed: the subscription, not the retirement plan.
    plan(p, p.ws, "Professional")
    after = dcase(p, case_id)
    assert after["monitoring"]["active"] is False
    assert "subscription moved to the Professional plan" in after["monitoring"]["text"]
    assert "not the retirement plan" in after["monitoring"]["text"]
    sentence = ("This workspace is on the Professional plan. It includes checked retirement. Disposal cases start "
                "on the Premium plan. What remains, holds and warnings are shown on every plan.")
    assert after["plan_sentence"] == sentence
    view = case(p, p.retirement)
    assert view["plan_sentence"] == sentence
    # The plan is said once. No line about what stands in the way of disposal sells one.
    assert not [text for text in view["destruction"]["reasons"] if "Premium" in text or "capability" in text]
    assert not [b for b in view["blocked_by"] if "Premium" in b["reason"]]


# --- G-067: a disposal case says plainly what has happened ----------------------------------------------------------

def test_g067_a_disposal_case_gives_one_account_of_what_has_and_has_not_happened(p):
    made = ok(request(p))
    plain = dcase(p, made["id"])["plain"]
    assert plain["stage"] == "Not cleared yet. Nothing has been handed to anyone."
    assert "Nobody has cleared the list yet" in plain["account"][1]
    ok(clear(p, made["id"]))
    view = dcase(p, made["id"])
    assert view["plain"]["stage"] == "Cleared to begin. Nothing has been handed to anyone yet."
    assert "It is not proof that anything was disposed of" in " ".join(view["plain"]["account"])
    assert row(view, "Its schedule")["says"].startswith("Cleared. Nothing has been asked of")
    handed_off(p, made["id"])
    said = row(dcase(p, made["id"]), "Its schedule")["says"]
    assert "DeputyGuard sent nothing" in said and "No proof of disposal has come back yet" in said
    at(p, 180)
    view = dcase(p, made["id"])
    rows = proof(view, view["as_of"], **{BACKUP: {"result": "recoverable", "until": "2027-01-16"}})
    out = ok(take(p, made["id"], rows))["case"]
    account = " ".join(out["plain"]["account"])
    assert out["plain"]["stage"] == "Waiting: 9 of 10 items have proof, and 1 copy can still be recovered."
    assert "10 items have a task recorded" in account and "9 items have proof" in account
    assert f"{BACKUP} can still be recovered" in account and "until Backup system reports it gone" in account
    assert row(out, "Its schedule")["says"].startswith("Proof of disposal is on record: Scheduler RCP-")
    assert "It is not disposed of until Backup system reports it gone" in row(out, BACKUP)["says"]
    assert out["plain"]["nothing_done_here"].startswith("DeputyGuard disposed of nothing and sent nothing")
    assert out["plain"]["why_no_sample"] == out["withheld_because"]
    assert "NO SAMPLE DOCUMENT CAN BE MADE YET BECAUSE" in out["status_report"]
    assert "all traces erased" not in json.dumps(out).lower()


# --- G-036: histories that say who, which check and why --------------------------------------------------------------

def test_g036_a_history_says_who_brought_in_which_check_and_each_check_keeps_its_own_dated_history(r):
    case_id = approved(r)
    at(r, 120)
    view = settle(r, case_id)
    entries = [h for h in view["history"] if h["type"] == "retirement_readings"]
    assert all(h["by_says"].endswith(", IT operator") and h["recorded_at"] for h in entries)
    assert any("Its schedule removed: checked, and it was removed. Reported by Scheduler." in line
               for h in entries for line in h["rows"])
    assert any(line.startswith("Declared: Assistant memory (memory)") for h in entries for line in h["rows"])
    schedule = by(view, "Its schedule removed")
    seen = only(schedule["history"])
    assert (seen["source"], seen["result"], seen["accepted"]) == ("Scheduler", "removed", True)
    assert seen["observed_at"] and seen["taken_at"] and seen["recorded_at"]
    assert seen["brought_in_by"].endswith(", IT operator")
    # What was decided about something it leaves behind is a sentence, never the bare word confirmed.
    assert by(view, "Assistant memory decided")["decided"] == "Decided: removed. Storage reported it gone."
    assert by(view, "Its schedule removed")["decided"] is None
    # Who asked, who decides and who approved are named apart.
    people = view["people"]
    assert people["asked"].endswith(", IT operator") and people["approved"].endswith(", Reviewer")
    assert people["decides"] == view["decision_owner"]["name"]
    assert view["plan"]["approval"]["by_says"] == people["approved"]
    # One chronology in the order things happened, each with when it was stored.
    kinds = {c["kind"] for c in view["chronology"]}
    assert {"fact", "decision", "evidence"} <= kinds
    assert [c["at"] for c in view["chronology"]] == sorted(c["at"] for c in view["chronology"])
    assert all(c["source"] for c in view["chronology"] if c["kind"] == "evidence")


def test_g036_a_disposal_case_history_names_each_item_and_the_person(p):
    case_id = pending_backup(p)
    view = dcase(p, case_id)
    brought = only(h for h in view["history"] if h["type"] == "destruction_receipts")
    assert brought["by_says"].endswith(", IT operator") and len(brought["rows"]) == len(view["receipts"])
    assert any("Its schedule: checked, and it was disposed. Reported by Scheduler, reference RCP-" in line
               for line in brought["rows"])
    due = only(c for c in view["chronology"] if c["kind"] == "due")
    assert due["at"].startswith("2027-01-16") and "The date passing proves nothing" in due["text"]
    assert {"fact", "decision", "handoff", "evidence", "due"} <= {c["kind"] for c in view["chronology"]}


# --- G-065: records and retention -------------------------------------------------------------------------------------

def test_g065_records_a_system_leaves_block_disposal_until_their_date_and_say_by_which_rule(p):
    before = system(p)
    assert before["records"] == [] and "That is not the same as none" in before["says"]
    assert "Assistant memory" in before["kept_in_choices"] and "not legal advice" in before["note"]
    keeper = records_manager(p)
    rule_id = rule(p, who=keeper)
    out = ok(record(p, keeper, rule_id=rule_id, keep_until="2031-04-15", series="Client files"))
    kept = only(out["records"])
    assert kept["blocks"] is True and kept["rule"] == "Client work files"
    assert kept["says"].startswith("\"Client conversation transcripts\" is kept until 2031-04-15 under the rule "
                                   "\"Client work files\" (7 years). Storage administrator holds it. Entered by ")
    assert kept["says"].endswith(", Records manager, not verified.")
    # The disposal case is blocked for the item that holds them, and says by what.
    case_id = cleared(p)
    view = dcase(p, case_id)
    assert view["decision"] == "blocked"
    assert view["headline"] == "Blocked · Assistant memory holds records kept until 2031-04-15"
    assert any("blocked by retention" in b["reason"] and "Client work files" in b["reason"] for b in view["blocked_by"])
    assert row(view, "Assistant memory")["retention"] and not row(view, "Its schedule")["retention"]
    assert only(view["retention"])["item"] == ref(view, "Assistant memory")
    assert err(task(p, case_id, "Assistant memory", "t1")) == (409, "retention_not_passed")
    ok(task(p, case_id, "Its schedule", "t2"))                       # nothing else is held up by it
    # Whoever asked for the disposal cannot move the date that blocks it. Somebody else can.
    assert err(record(p, OP, keep_until="2026-01-01")) == (403, "self_approval")
    assert err(record(p, REV, keep_until="2026-01-01"))[0] == 403    # a reviewer keeps no records
    # A date nobody knows blocks too, and says so. Not known is never free to dispose of.
    unknown = only(ok(record(p, keeper, rule_id=rule_id, depends_on="Seven years after the engagement ends"))["records"])
    assert unknown["blocks"] is True and unknown["says"].startswith("Nobody has said until when")
    assert "nobody has said how long" in dcase(p, case_id)["headline"]
    # A date that has passed no longer blocks, and is not an instruction to dispose of anything.
    passed = only(ok(record(p, keeper, rule_id=rule_id, keep_until="2026-01-01"))["records"])
    assert passed["blocks"] is False and "That is not an instruction to dispose of it" in passed["says"]
    assert dcase(p, case_id)["decision"] != "blocked"
    ok(task(p, case_id, "Assistant memory", "t3"))


def test_g065_a_reason_is_not_a_rule_and_typed_input_is_checked(p):
    kept = only(o for o in case(p, p.retirement)["obligations"] if o["kind"] == "recoverable")
    assert kept["rule_says"] == "No rule is named for keeping it."
    view = case(p, p.retirement)
    base = {"control": by(view, f"{BACKUP} decided")["ref"], "source": "Backup system", "occurred_at": view["as_of"]}
    ok(receipts(p, p.retirement, [{**base, "kind": "residual", "custodian": "Backup administrator",
                                   "until": "2027-01-16", "basis": "Backup rotation", "result": "Ages out"}]))
    kept = only(o for o in case(p, p.retirement)["obligations"] if o["kind"] == "recoverable")
    assert kept["rule_says"].startswith("\"Backup rotation\" is the reason its holder gave. It is not a retention rule")
    rule(p, "Backup rotation", period="35 days", counted_from="after the backup is taken")
    kept = only(o for o in case(p, p.retirement)["obligations"] if o["kind"] == "recoverable")
    assert kept["rule_says"].startswith("Rule: Backup rotation: 35 days after the backup is taken. Entered by ")
    # Rules: examples are marked as examples, and nothing typed is taken as checked.
    page = read(p, "/v1/retention/rules")
    assert len(page["examples"]) == 3 and all("Synthetic example" in e["basis"] for e in page["examples"])
    assert "not legal advice" in page["note"] and page["can_manage"] is True
    assert err(send(p, "/v1/retention/rules", {"name": "x", "covers": "y", "period": "z"}, REV))[0] == 403
    assert err(record(p, keep_until="next year"))[0] == 400
    assert err(record(p, rule_id="rul_" + "0" * 20))[0] == 404
    assert err(record(p, what="password=hunter2hunter2"))[0] == 400
    assert err(send(p, "/v1/retention/systems/agt_" + "0" * 20 + "/records", {"what": "a", "kept_in": "b", "holder": "c"}))[0] == 404


def test_g065_a_sample_workspace_reads_the_retention_page_and_writes_nothing(w):  # noqa: F811
    sample_asset = read(w, "/v1/agents", "acct-tech", limit=5)["agents"][0]["id"]
    page = read(w, f"/v1/retention/systems/{sample_asset}", "acct-tech")
    assert page["can_manage"] is False and "That is not the same as none" in page["says"]
    assert read(w, "/v1/retention/rules", "acct-tech")["can_manage"] is False
    assert send(w, "/v1/retention/rules", {"name": "x", "covers": "y", "period": "z"}, "acct-tech").status_code == 403


# --- G-066, G-114: copies held elsewhere, and what was made from what -------------------------------------------------

def copy(world, who: str = OP, **over):
    body = {"what": "Embeddings of the invoices", "relation": "derived_from", "source": "Invoices folder",
            "source_version": "2026-12", "run": "nightly-index-441", "destination": "Search index",
            "holder": "Vector Cloud Inc", "holder_kind": "vendor", "evidence": "contract_term",
            "until": "2027-06-30", "reference": "MSA clause 9.2", **over}
    return send(world, f"/v1/retention/systems/{world.a1}/copies", {k: v for k, v in body.items() if v is not None}, who)


def test_g066_a_copy_a_vendor_holds_is_outside_the_list_and_a_statement_is_never_proof(p):
    made = only(ok(copy(p))["copies"])
    assert (made["holder_says"], made["relation_says"], made["outside"]) == ("A vendor", "made from", True)
    assert made["state"] == "not_asked" and "on the evidence of a term of the contract" in made["says"]
    assert "Nobody has asked Vector Cloud Inc" in made["says"] and made["says"].endswith(", IT operator, not verified.")
    ok(copy(p, what="Prompt logs", relation="held_by", source=None, source_version=None, run=None, destination=None,
            holder="Model Provider Ltd", holder_kind="ai_provider", evidence="none", until=None, reference=None))
    case_id = cleared(p)
    view = dcase(p, case_id)
    assert [c["what"] for c in view["outside_copies"]] == ["Embeddings of the invoices", "Prompt logs"]
    assert "Until when it is kept is not known" in view["outside_copies"][1]["says"]
    assert not [m for m in view["manifest"]["rows"] if "Embeddings" in m["label"]]      # never on the list
    # What its holder says is kept as a statement. No answer is unresolved, and deleted is not proof.
    path = f"/v1/retention/copies/{made['id']}/statements"
    asked = ok(send(p, path, {"says": "no_answer", "said_on": "2026-12-20"}))
    assert only(c for c in asked["copies"] if c["id"] == made["id"])["state"] == "unresolved"
    assert "No answer is unresolved. It is not a deletion" in only(
        c for c in asked["copies"] if c["id"] == made["id"])["says"]
    told = ok(send(p, path, {"says": "deleted", "said_on": "2026-12-27", "reference": "VC-TICKET-88"}))
    said = only(c for c in told["copies"] if c["id"] == made["id"])
    assert said["state"] == "stated_deleted"
    assert "That is a statement, not proof of disposal" in said["says"] and "not verified" in said["says"]
    assert err(send(p, path, {"says": "deleted", "said_on": "2030-01-01"}))[0] == 400
    assert err(send(p, path, {"says": "verified", "said_on": "2026-12-27"}))[0] == 400
    assert err(send(p, "/v1/retention/copies/cpy_" + "0" * 20 + "/statements",
                    {"says": "deleted", "said_on": "2026-12-27"}))[0] == 404
    assert err(copy(p, holder_kind="partner"))[0] == 400 and err(copy(p, who=REV))[0] == 403
    # A signed sample names the copies it does not cover.
    handed_off(p, case_id)
    at(p, 180)
    view = dcase(p, case_id)
    ok(take(p, case_id, proof(view, view["as_of"])))
    assert ok(sign(p, case_id))["decision"] == "certified_sample"
    sample = read(p, f"/v1/destructions/{case_id}/certificate")["certificate"]
    assert any(e.startswith("Embeddings of the invoices, held by Vector Cloud Inc: outside this list.")
               for e in sample["exclusions"])


def test_g114_derived_and_replicated_copies_are_drawn_as_links_with_their_run_and_version(p):
    ok(copy(p))
    out = ok(copy(p, what="Offsite replica of the index", relation="replicated_to", source="Search index",
                  source_version=None, run=None, holder="Backup administrator", holder_kind="inside",
                  evidence="system_report", until=None))
    links = out["links"]
    labels = {n["id"]: n["label"] for n in links["nodes"]}
    assert labels["system"] == out["asset"]["name"]
    said = [(labels[e["from"]], e["label"], labels[e["to"]], e.get("detail")) for e in links["edges"]]
    assert ("Invoices folder", "made from", "Embeddings of the invoices", "version 2026-12 · run nightly-index-441") in said
    assert ("Embeddings of the invoices", "held by", "Vector Cloud Inc", "until 2027-06-30") in said
    assert ("Search index", "copied to", "Offsite replica of the index", "") in said
    assert ("Offsite replica of the index", "held by", "Backup administrator", "until: not known") in said
    assert [c["outside"] for c in out["copies"]] == [True, False]


# --- G-051, G-052, G-059: documents and exports -----------------------------------------------------------------------

def test_g051_the_retirement_evidence_record_is_a_stamped_document_that_states_its_limits(p):
    doc = read(p, f"/v1/retirements/{p.retirement}/document")
    assert (doc["kind"], doc["title"], doc["available"]) == ("retirement_evidence_record", "Retirement Evidence Record", True)
    assert doc["banner"] == "SYNTHETIC RECORD · made from fixtures · not a certificate"
    stamp_ = doc["stamp"]
    assert stamp_["fingerprint"].startswith("sha256:") and stamp_["prepared_for"].endswith(", IT operator")
    assert stamp_["as_of"] and stamp_["case"] and stamp_["system"]
    headings = [s["heading"] for s in doc["sections"]]
    assert headings[:4] == ["What this record says", "Who", "Checks", "What remains, who holds it and until when"]
    assert {"Records and retention", "Copies held elsewhere", "Recovery plan and restore drill", "Not covered"} <= set(headings)
    remains = only(s for s in doc["sections"] if s["heading"].startswith("What remains"))["table"]
    assert only(remains["rows"])[0] == BACKUP and only(remains["rows"])[3] == "2027-01-16"
    limits = " ".join(doc["limits"])
    assert "disposes of nothing" in limits and "not a certificate" in limits and "not erasure" in limits
    assert doc["text"].startswith(doc["banner"]) and doc["stamp"]["fingerprint"] in doc["text"]
    # The same content gives the same fingerprint, and another reader's page is stamped for them.
    again = read(p, f"/v1/retirements/{p.retirement}/document", REV)
    assert again["stamp"]["fingerprint"] == stamp_["fingerprint"] and again["stamp"]["prepared_for"].endswith(", Reviewer")
    ok(copy(p))
    assert read(p, f"/v1/retirements/{p.retirement}/document")["stamp"]["fingerprint"] != stamp_["fingerprint"]
    # A case with no record says why, and is not dressed up as one.
    made = ok(draft(p, "r2", asset_id=p.a2))
    none = read(p, f"/v1/retirements/{made['id']}/document")
    assert none["available"] is False and none["why_not"][0].startswith("No Retirement Evidence Record exists")
    assert "What this record says" not in [s["heading"] for s in none["sections"]]


def test_g052_a_sample_proof_of_disposal_document_and_a_list_export_each_state_their_limits(p):
    case_id = pending_backup(p)
    waiting = read(p, f"/v1/destructions/{case_id}/document")
    assert waiting["available"] is False and waiting["why_not"][0] == "No sample document can be made yet."
    assert any(BACKUP in why for why in waiting["why_not"])
    assert waiting["banner"] == "SAMPLE ONLY · not an actual certificate · this prototype disposes of nothing"
    export = read(p, f"/v1/destructions/{case_id}/disposal-list")
    assert export["filename"].startswith("disposal-list-DG-") and export["csv"].splitlines()[0] == ",".join(export["columns"])
    assert len(export["rows"]) == len(dcase(p, case_id)["manifest"]["rows"])
    line = only(x for x in export["rows"] if x[3] == BACKUP)
    record_ = dict(zip(export["columns"], line))
    assert (record_["Standing"], record_["Recoverable until"], record_["Cleared"]) == ("recoverable", "2027-01-16", "yes")
    assert record_["Cleared by"].endswith(", Reviewer") and record_["List fingerprint"].startswith("sha256:")
    assert "disposes of nothing" in " ".join(export["limits"]) and export["stamp"]["fingerprint"].startswith("sha256:")
    # Text from a file never becomes a formula in a spreadsheet.
    assert pkg.to_csv(["a"], [["=SUM(A1)"], ["plain, with a comma"], [None]]) == "a\r\n'=SUM(A1)\r\n\"plain, with a comma\"\r\n\r\n"


def test_g052_a_signed_case_has_a_sample_document_that_is_never_called_a_certificate(p):
    case_id = certified(p)
    doc = read(p, f"/v1/destructions/{case_id}/document")
    assert doc["available"] is True and doc["title"] == "Sample proof-of-disposal document"
    headings = [s["heading"] for s in doc["sections"]]
    assert headings[:3] == ["What has happened", "Who", "Items and the proof for each"]
    items = only(s for s in doc["sections"] if s["heading"] == "Items and the proof for each")["table"]
    assert len(items["rows"]) == len(DESTROY) + len(DETACH) and all(x[4] for x in items["rows"])
    assert only(s for s in doc["sections"] if s["heading"].startswith("Copies that could be recovered"))
    text = json.dumps(doc).lower()
    assert "never an actual certificate" in text and "all traces erased" not in text and "fully compliant" not in text
    assert "its gates are simulated" in text
    who = " ".join(only(s for s in doc["sections"] if s["heading"] == "Who")["lines"])
    assert ", Reviewer" in who and ", IT operator" in who and "List fingerprint sha256:" in who


def test_g059_one_list_shows_what_is_kept_held_and_disposed_of_across_cases(p):
    empty_ws = read(p, "/v1/retention/ledger")
    assert [x["case_kind"] for x in empty_ws["rows"]] and all(x["case_kind"] == "retirement" for x in empty_ws["rows"])
    backup = only(x for x in empty_ws["rows"] if x["item"] == BACKUP)
    assert (backup["disposition"], backup["until"], backup["holder"]) == ("recoverable", "2027-01-16", "Backup administrator")
    case_id = pending_backup(p)
    keeper = records_manager(p)
    ok(record(p, keeper, kept_in="Somewhere else", keep_until="2031-04-15"))
    ok(copy(p))
    ledger = read(p, "/v1/retention/ledger")
    kinds = {x["case_kind"] for x in ledger["rows"]}
    assert kinds == {"disposal", "retention", "copy"}                # the disposal case stands for its retirement case
    assert ledger["counts"]["disposed"] == 9 and ledger["counts"]["recoverable"] == 1
    assert ledger["counts"]["kept"] == 1 and ledger["counts"]["outside"] == 1
    assert ledger["csv"].splitlines()[0] == "System,Case,Item,Disposition,Holder,Until,What is on record"
    assert len(ledger["csv"].splitlines()) == len(ledger["rows"]) + 1
    assert "A hold never counts as erasure" in " ".join(ledger["limits"])
    assert dcase(p, case_id)["number"] in ledger["csv"]


# --- G-104: collected reports for a disposal case ---------------------------------------------------------------------

def test_g104_connected_adapters_report_for_a_disposal_case_and_a_caller_supplies_nothing(p):
    case_id = cleared(p)
    path = f"/v1/destructions/{case_id}/collection"
    assert err(send(p, path, {})) == (409, "not_enrolled")
    assert "collect" not in dcase(p, case_id)["offers"]                 # nothing is connected, so nothing is offered
    at(p, 200)
    paired(p, 200, schedule="removed", access="detached")
    # The case offers it to whoever manages it once a connected system governs one of its items, and to nobody else.
    assert "collect" in dcase(p, case_id)["offers"] and "collect" not in dcase(p, case_id, REV)["offers"]
    got = ok(send(p, path, {}))
    assert got["status"] == "collected" and got["accepted"] == 2 and got["rejected"] == []
    assert [(f["connector"], f["rows"]) for f in got["from"]] == [("scheduler", 1), ("access_authority", 1)]
    view = got["case"]
    schedule, use = row(view, "Its schedule"), row(view, "Its use of Finance Automation")
    assert (schedule["state"], schedule["receipt"]["ref"]) == ("disposed", "SCH-2291")   # the source's own reference
    assert (use["state"], use["receipt"]["ref"]) == ("confirmed", "AX-5512")
    assert sorted(x["via"] for x in view["receipts"] if x["via"]) == ["connector:access_authority", "connector:scheduler"]
    assert any("collected through connector:scheduler" in h["text"] for h in view["history"])
    assert ok(send(p, path, {}))["status"] == "replayed"                # asked twice: nothing is counted twice
    # Who may ask, and what a caller may send.
    assert err(send(p, path, {}, REV))[0] == 403
    assert err(send(p, path, {"rows": []}))[0] == 400
    forged = {"item": schedule["ref"], "source": "Scheduler", "result": "disposed", "occurred_at": view["as_of"],
              "ref": "X-1", "via": "connector:scheduler"}
    assert err(take(p, case_id, [forged]))[0] == 400
    assert only(o for o in OPERATIONS if o.name == "destruction_collect").name not in MCP_TOOLS


# --- G-108: recipes, cohorts and what replaced a system ---------------------------------------------------------------

def test_g108_a_recipe_drafts_a_cohort_of_cases_that_each_need_their_own_approval(p):
    page = ok(send(p, "/v1/retention/recipes", {"name": "Retire a finance helper", "case_id": p.retirement}))
    recipe = only(page["recipes"])
    assert recipe["reason"] == "Replaced by the finance system's own matching" and recipe["saved_by"].endswith(", IT operator")
    assert {i["kind"] for i in recipe["items"]} == {"credential", "entries", "memory", "local_copy", "backup"}
    out = ok(send(p, "/v1/retention/cohorts", {"recipe_id": recipe["id"], "asset_ids": [p.a1, p.a2],
                                               "operation_key": "cohort-1", "decision_owner_id": p.ana}))
    refused, made = only(out["refused"]), only(out["drafted"])
    assert refused["asset_id"] == p.a1 and "already has a retirement case" in refused["reason"]
    assert made["asset_id"] == p.a2 and made["declared"] == 4 and "Finance index" in made["says"]
    view = case(p, made["id"])
    assert view["decision"] == "draft" and view["plan"]["approval"]["state"] == "none"   # nothing was approved
    assert {"Assistant memory decided", "Runner on FIN-14 removed"} <= {c["label"] for c in view["checks"]}
    assert "Nothing was approved, handed off or changed" in out["says"]
    # Asked again with the same key: nothing is drafted twice.
    again = ok(send(p, "/v1/retention/cohorts", {"recipe_id": recipe["id"], "asset_ids": [p.a1, p.a2],
                                                 "operation_key": "cohort-1", "decision_owner_id": p.ana}))
    assert only(again["drafted"])["id"] == made["id"] and only(again["drafted"])["declared"] == 0
    assert len(read(p, "/v1/retirements")["cases"]) == 2
    assert err(send(p, "/v1/retention/cohorts", {"recipe_id": recipe["id"], "asset_ids": [p.a2],
                                                 "operation_key": "c2"}, REV))[0] == 403
    assert err(send(p, "/v1/retention/cohorts", {"recipe_id": "rcp_" + "0" * 20, "asset_ids": [p.a2],
                                                 "operation_key": "c3"}))[0] == 404
    assert only(read(p, "/v1/retention/recipes")["cohorts"])["drafted"] == [made["case"]]


def test_g108_a_replacement_is_a_suggestion_with_its_reason_and_what_a_person_recorded(p):
    before = read(p, f"/v1/retention/replacements/{p.a1}")
    assert before["recorded"] is None and "a person decides" in before["says"]
    assert all(s["because"].startswith("Suggested because ") for s in before["suggestions"])
    assert p.a1 not in [s["id"] for s in before["suggestions"]]
    out = ok(send(p, f"/v1/retirements/{p.retirement}/replacement",
                  {"name": "The finance system's own matching", "note": "Switched on 1 December"}))
    assert out["recorded"]["says"].startswith("Replaced by The finance system's own matching. Entered by ")
    assert out["recorded"]["says"].endswith(", IT operator, not verified.")
    assert err(send(p, f"/v1/retirements/{p.retirement}/replacement", {"name": "x"}, REV))[0] == 403
    assert err(send(p, f"/v1/retirements/{p.retirement}/replacement",
                    {"name": "x", "asset_id": "agt_" + "0" * 20}))[0] == 404


# --- G-112: more kinds of resource, each with its own check -----------------------------------------------------------

ADDED = sorted([*MORE_THINGS, *MORE_DATA_THINGS])


def test_g112_the_kinds_page_says_exactly_which_kinds_were_added_and_which_were_not(r):
    page = read(r, "/v1/retention/kinds")
    assert page["added"] == ADDED and len(ADDED) == 23
    assert sorted(k["kind"] for k in page["kinds"] if k["added"]) == ADDED
    assert [n["what"] for n in page["not_added"]] == [what for what, _ in KINDS_NOT_ADDED] and len(page["not_added"]) == 5
    assert all(k["check"] and k["asks"] and k["evidence"] and k["name"] for k in page["kinds"])
    lines = page["sample_csv"].splitlines()
    assert lines[0] == "kind,item,result,source,occurred_at" and len(lines) == len(ADDED) + 1
    assert "Nothing is discovered" in page["says"]


@pytest.mark.parametrize("kind", ADDED)
def test_g112_each_added_kind_becomes_a_check_that_only_its_own_system_can_settle(r, kind):
    made = ok(draft(r))
    name = f"Example {kind.replace('_', ' ')}"
    out = ok(receipts(r, made["id"], [{"kind": "item", "item": name, "result": kind, "source": "Example system",
                                       "occurred_at": stamp(r)}]))
    assert out["rejected"] == []
    check = only(c for c in out["case"]["checks"] if c["target"] == name)
    assert check["kind"] == kind and check["authority"] == "Example system" and name in check["label"]
    data = kind in MORE_DATA_THINGS
    assert check["path"] == ("data" if data else MORE_THINGS[kind][0])
    assert name in check["native_action"] or data
    ok(approve(r, made["id"]))
    at(r, 120)
    base = {"control": check["ref"], "occurred_at": stamp(r)}
    word = "removed" if data else check["desired"]
    # Another system's word settles nothing, and neither does paused, disabled or hidden.
    wrong = ok(receipts(r, made["id"], [{**base, "source": "Some other system", "result": word}]))["case"]
    assert only(c for c in wrong["checks"] if c["ref"] == check["ref"])["state"] != "verified"
    if not data and check["desired"] == "removed":
        soft = ok(receipts(r, made["id"], [{**base, "source": "Example system", "result": "disabled"}]))["case"]
        assert only(c for c in soft["checks"] if c["ref"] == check["ref"])["state"] != "verified"
    at(r, 121)
    right = ok(receipts(r, made["id"], [{"control": check["ref"], "occurred_at": stamp(r), "source": "Example system",
                                         "result": word}]))["case"]
    settled = only(c for c in right["checks"] if c["ref"] == check["ref"])
    assert settled["state"] == "verified" and settled["history"][-1]["result"] == word
    # On a disposal list a declared way in is revoked or detached, and never called destroyed.
    seen = read(r, f"/v1/assets/{r.a1}/destruction-preview")
    lists = {m["label"]: "destroy" for m in seen["destroy"]} | {m["label"]: "revoke" for m in seen["revoke_or_detach"]}
    mine = only(v for label, v in lists.items() if name in label)
    assert mine == ("revoke" if not data and MORE_THINGS[kind][0] == "access" else "destroy")


# --- G-113: a reviewed recovery plan and a restore drill --------------------------------------------------------------

def test_g113_a_recovery_plan_is_reviewed_by_someone_else_and_a_drill_is_kept_as_entered(p):
    path = f"/v1/retirements/{p.retirement}"
    start = read(p, f"{path}/recovery")
    assert start["needed"] is True and BACKUP in start["why"] and "in isolation" in start["why"]
    assert start["standing"].startswith("No recovery plan is recorded. One is needed")
    assert "restores nothing" in start["simulation"]
    assert err(send(p, f"{path}/recovery-plan/review", {"decision": "approve"}, REV)) == (409, "not_pending")
    plan_ = {"summary": "Restore the nightly backup only to answer a records request",
             "isolation": "A network with no route to the finance system",
             "reapply": "Remove the assistant's 120 index entries again and compare by identifier"}
    drafted = ok(send(p, f"{path}/recovery-plan", plan_))
    assert drafted["plan"]["review"] is None and "Nobody else has reviewed it, so it is a draft" in drafted["standing"]
    assert drafted["plan"]["written_by"].endswith(", IT operator")
    assert err(send(p, f"{path}/recovery-plan", plan_, REV))[0] == 403
    assert err(send(p, f"{path}/recovery-plan/review", {"decision": "reject"}, REV))[0] == 400
    accounts.grant(p.store, p.ws, RECORDS, "records", actor="fixture", now=p.clock())     # reviews, and wrote nothing
    back = ok(send(p, f"{path}/recovery-plan/review", {"decision": "reject", "note": "Name who releases it"}, RECORDS))
    assert "sent back: Name who releases it" in back["standing"]
    accepted = ok(send(p, f"{path}/recovery-plan/review", {"decision": "approve"}, REV))
    assert accepted["plan"]["review"]["by_says"].endswith(", Reviewer")
    assert "reviewed and accepted by" in accepted["standing"] and "No restore drill is recorded" in accepted["standing"]
    # A drill is what a person reports about work done elsewhere. A typed yes is not evidence.
    drill = {"held_on": "2026-12-20", "in_isolation": "yes", "dispositions_reapplied": "no",
             "result": "Restored to the lab; the entries were not removed again", "reference": "CHG-5521"}
    weak = ok(send(p, f"{path}/recovery-drills", drill))
    assert only(weak["drills"])["meets_the_rule"] is False
    assert "No restore drill that met the rule is recorded" in weak["standing"]
    good = ok(send(p, f"{path}/recovery-drills", {**drill, "held_on": "2026-12-27", "dispositions_reapplied": "yes",
                                                  "result": "Restored to the lab and released nothing"}))
    assert good["drills"][-1]["meets_the_rule"] is True and good["drills"][-1]["says"].endswith("not verified.")
    assert "Last drill that met the rule: 2026-12-27, as entered and not verified" in good["standing"]
    assert err(send(p, f"{path}/recovery-drills", {**drill, "held_on": "2031-01-01"}))[0] == 400
    assert err(send(p, f"{path}/recovery-drills", {**drill, "in_isolation": "true"}))[0] == 400
    # The author of a plan never reviews it, whatever role they hold by then.
    ok(send(p, f"{path}/recovery-plan", {**plan_, "summary": "A second version"}, OP))
    accounts.revoke(p.store, p.ws, OP, actor="fixture", now=p.clock())
    accounts.grant(p.store, p.ws, OP, "reviewer", actor="fixture", now=p.clock())
    assert err(send(p, f"{path}/recovery-plan/review", {"decision": "approve"}, OP)) == (403, "self_approval")
    # Nothing here is an operation that restores anything.
    assert not [o.name for o in OPERATIONS if "restore" in o.name]


# --- the package's surface --------------------------------------------------------------------------------------------

def test_the_package_adds_no_tool_for_an_assistant_and_every_write_needs_a_permission():
    mine = [o for o in pkg.OPERATIONS]
    assert len(mine) == 22 and not {o.name for o in mine} & set(MCP_TOOLS)
    assert all(o.permission for o in mine if o.method == "POST")
    assert pkg.GRANTS == {"technician": frozenset({"records.manage"})}


# --- the console, in a real browser -------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shown():
    """The screens of this package, driven in headless Chrome against this process on loopback.

    The estate is set up here, on the server's side: nothing a browser sends says what a system holds, chooses a
    plan or adds a person. The browser then clears part of a list, withdraws, records a drill and lists records."""
    import subprocess
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    from conftest import APP, CHROME, NODE, free_port
    from test_dg02 import op_world

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world = build(named(op_world()), "Premium")
    world.retirement = backed_up(world)
    keeper = records_manager(world)
    assert world.client.post("/v1/account/name", json={"name": NAMES[RECORDS]}, headers=auth(RECORDS)).status_code == 200
    ok(record(world, keeper, rule_id=rule(world, who=keeper), keep_until="2031-04-15", series="Client files"))
    ok(copy(world))
    ok(copy(world, what="Prompt logs", relation="held_by", source=None, source_version=None, run=None, destination=None,
            holder="Model Provider Ltd", holder_kind="ai_provider", evidence="none", until=None, reference=None))
    ok(request(world))
    ok(send(world, f"/v1/retirements/{world.retirement}/recovery-plan", {
        "summary": "Restore the nightly backup only to answer a records request",
        "isolation": "A network with no route to the finance system",
        "reapply": "Remove the assistant's index entries again and compare by identifier"}))
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    script = [NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME]
    seen = {}
    try:
        for phase in ("cases", "records", "sample"):
            run = subprocess.run([*script, f"disposal:{phase}"], capture_output=True, text=True, timeout=300)
            seen[phase] = (json.loads(run.stdout) if run.returncode == 0
                           else _Unfinished(run.stderr[-3000:] or run.stdout[-3000:]))
        seen["world"] = world
        yield seen
    finally:
        server.should_exit = True
        thread.join(timeout=10)


class _Unfinished(dict):
    """Stands in for a phase that did not finish, so that the tests which read it fail with the reason."""

    def __init__(self, why: str) -> None:
        super().__init__()
        self.why = why

    def __getitem__(self, key):
        raise AssertionError(f"this part of the browser run did not finish: {self.why}")


def test_console_a_retirement_case_names_people_says_one_plan_sentence_and_dates_each_check(shown):
    seen = shown["cases"]["retirement"]
    # G-020: one sentence about the plan, and no risk line sells one.
    assert len(seen["plan_notes"]) == 1 and seen["plan_notes"][0].startswith("This workspace is on the Premium plan.")
    assert seen["sells_a_plan"] is False
    # G-068, G-036: people by name and title, and a dated history for each check that was read.
    assert "Asked for by Dana Whitfield, IT operator." in seen["people"]
    assert "Plan approved by Ravi Menon, " in seen["people"] and "approved by Ravi Menon, " in seen["approved_by"]
    assert seen["check_histories"] >= 5 and " reported " in seen["a_history"] and "brought in by Dana Whitfield" in seen["a_history"]
    assert any(text.startswith("Decided: ") for text in seen["decided"])
    assert not [text for text in seen["decided"] if text.strip().lower() in ("confirmed", "decided: confirmed")]
    assert any("Dana Whitfield, IT operator" in line for line in seen["history"]) and seen["chronology"] >= 4
    # G-031: one recoverable-until date, with its source beside it.
    assert only(seen["dates"]).startswith("Recoverable until Sat 16 Jan 2027. Source: Backup system")
    assert seen["rules"] and all(text for text in seen["rules"])


def test_console_the_retirement_evidence_record_is_a_stamped_page_that_prints(shown):
    seen = shown["cases"]["record"]
    assert seen["title"] == "Retirement Evidence Record"
    assert seen["banner"].startswith("SYNTHETIC RECORD") and "not a certificate" in seen["banner"]
    stamp = " ".join(seen["stamp"])
    assert "As of" in stamp and "Prepared for Dana Whitfield, IT operator" in stamp and "Fingerprint of this page" in stamp
    assert seen["fingerprint"].startswith("sha256:") and len(seen["fingerprint"]) > 40
    for heading in ("Who", "Checks", "What remains, who holds it and until when", "Records and retention",
                    "Copies held elsewhere", "Recovery plan and restore drill", "Not covered"):
        assert heading in seen["headings"], heading
    limits = " ".join(seen["limits"])
    assert "disposes of nothing" in limits and "gates are simulated" in limits and "not a certificate" in limits
    assert "all traces" not in limits.lower()
    assert seen["buttons"] == ["Print or save as PDF", "Download this page (text)"]


def test_console_a_recovery_plan_is_reviewed_by_someone_else_and_a_drill_is_kept_as_entered(shown):
    seen = shown["cases"]["recovery"]
    assert "restores nothing" in seen["simulation"] and BACKUP in seen["why"]
    assert "A recovery plan is needed" in seen["before"] and "Nobody else has reviewed it, so it is a draft" in seen["before"]
    assert seen["operator_reviews"] is False and seen["reviewer_writes"] is False
    drill = only(seen["drills"])
    assert drill.startswith("Met the rule, as entered") and "not verified" in drill
    assert "reviewed and accepted by Ravi Menon, " in seen["after"]
    assert "Last drill that met the rule" in seen["after"] and "as entered and not verified" in seen["after"]


def test_console_a_reviewer_clears_part_of_a_list_with_a_condition_and_withdraws_before_work_starts(shown):
    seen = shown["cases"]["disposal"]
    # G-067: one account of where the case stands, in order.
    assert seen["stage"] and len(seen["steps"]) >= 3 and seen["asked"] is True
    assert len(seen["plan_notes"]) == 1 and seen["plan_notes"][0].startswith("This workspace is on the Premium plan.")
    # G-065, G-066: what blocks the list by retention, and the copies nothing here can reach.
    assert seen["headline"].startswith("Draft · ") and seen["stage"].startswith("Not cleared yet.")
    assert any(step.startswith("Assistant memory is blocked by retention.") for step in seen["steps"])
    assert any("kept until Tue 15 Apr 2031 under the rule \"Client work files\"" in line for line in seen["retention"])
    assert any(line.startswith("Blocked by retention.") for line in seen["row_blocks"])
    assert [line.split(" · ")[0] for line in seen["outside"]] == ["Embeddings of the invoices", "Prompt logs"]
    # G-025, G-068: part of the list, with a condition, by a named person, with the fingerprint of the list they saw.
    part = seen["part"]
    assert seen["items"] == 10 and "cleared in part by Ravi Menon, " in part["by"]
    assert part["says"].startswith("Cleared: M1 and M2. Not cleared: M3, ") and "Only after the month-end close" in part["condition"]
    record_ = only(part["records"])
    assert "by Ravi Menon, " in record_ and "sha256:" in record_ and "The list they saw · " in record_
    assert part["still_offered"] and part["withdraw_offered"] and not part["sign_offered"]
    assert part["headline"] == "Blocked · Assistant memory holds records kept until Tue 15 Apr 2031"
    gone = seen["withdrawn"]
    assert "withdrawn by Ravi Menon, " in gone["by"] and gone["records"] == 2 and gone["chronology"] >= 3
    assert any("Ravi Menon" in line and "month-end close moved" in line for line in gone["history"])
    posts = [w for w in shown["cases"]["writes"] if "/destructions/" in w]
    assert posts == ["POST /v1/destructions/{id}/clearances"] * 2
    assert shown["cases"]["loud_dispose"] == [] and shown["cases"]["dead_controls"] == []
    assert shown["cases"]["console_errors"] == [] and shown["cases"]["requests_elsewhere"] == []
    # Nothing was handed off or disposed of by any of it.
    world = shown["world"]
    view = dcase(world, only(read(world, "/v1/destructions")["cases"])["id"])
    assert view["handoffs"] == [] and all(m["state"] not in ("disposed", "confirmed") for m in view["manifest"]["rows"]
                                          if m["class"] in ("destroy", "revoke_or_detach"))


def test_console_the_sample_proof_of_disposal_page_says_why_none_can_be_made_and_exports_the_list(shown):
    seen = shown["cases"]["proof"]
    assert seen["title"] == "Sample proof-of-disposal document"
    assert seen["banner"].startswith("SAMPLE ONLY") and "not an actual certificate" in seen["banner"]
    assert seen["why_not"][0] == "No sample document can be made yet." and len(seen["why_not"]) > 1
    assert "The list as it stands" in seen["headings"] and "Copies held by vendors and AI providers" in seen["headings"]
    limits = " ".join(seen["limits"] + seen["list_limits"])
    assert "disposes of nothing" in limits and "never an actual certificate" in limits and "all traces" not in limits.lower()
    assert seen["buttons"] == ["Print or save as PDF", "Download this page (text)", "Download the disposal list (CSV)"]
    assert "16 lines for a disposition log" in seen["list"] and seen["fingerprint"].startswith("sha256:")


def test_console_records_copies_and_their_links_are_listed_drawn_and_added_to(shown):
    seen = shown["records"]
    # G-065: the record of a system says what records it leaves, and the screen behind it lists them.
    assert "still kept" in seen["passport"]["says"] and "1 of 1" in seen["passport"]["says"]
    assert only(seen["passport"]["lines"]).startswith("\"Client conversation transcripts\" is kept until Tue 15 Apr 2031")
    assert seen["passport"]["outside"].startswith("2 copies held by a vendor or an AI provider")
    system_ = seen["system"]
    assert "Blocks disposal" in only(system_["records"]) and "Client work files (7 years)" in only(system_["records"])
    assert system_["operator_forms"] is True                       # the technician keeps records here too
    # G-066, G-114: each copy with its holder, and the links as a picture beside a table of the same facts.
    assert len(system_["copies"]) == 2 and "Vector Cloud Inc" in system_["copies"][0] and "A vendor" in system_["copies"][0]
    assert "version 2026-12" in system_["copies"][0] and "run nightly-index-441" in system_["copies"][0]
    assert system_["picture"] is True and "table below shows the same facts" in system_["picture_label"]
    assert any("made from" in line and "Embeddings of the invoices" in line for line in system_["links"])
    # The records manager adds a set with no date, which blocks too, and a holder's word is never proof.
    added = next(line for line in system_["after_record"] if line.startswith("Invoice images"))
    assert "Not known" in added and "Blocks disposal" in added and "Mei Tanaka, Records manager, not verified" in added
    said = system_["after_statement"][0]
    assert "Said deleted, not proved" in said and "a statement, not proof of disposal" in said
    assert "not legal advice" in seen["rules"]["note"] and len(seen["rules"]["before"]) == 1
    assert any(line.startswith("Payroll records") and "6 years after the tax year ends" in line and "Mei Tanaka" in line
               for line in seen["rules"]["after"])
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert seen["loud_dispose"] == []


def test_console_the_disposition_log_the_kinds_and_a_recipe_are_each_a_screen(shown):
    seen = shown["records"]
    # G-059: one list across cases, records and copies, stamped, with its limits and a file.
    ledger = seen["ledger"]
    assert ledger["rows"] >= 10 and {"Kept under retention", "Copy held outside", "Still recoverable"} <= set(ledger["dispositions"])
    assert ledger["fingerprint"].startswith("sha256:") and any("hold never counts as erasure" in line for line in ledger["limits"])
    assert ledger["buttons"] == ["Print or save as PDF", "Download the disposition log (CSV)"]
    # G-112: exactly which kinds were added and which were not.
    kinds = seen["kinds"]
    assert kinds["added"] == len(MORE_THINGS) + len(MORE_DATA_THINGS) == 23 and kinds["rows"] > kinds["added"]
    assert len(kinds["not_added"]) == len(KINDS_NOT_ADDED) and "This workspace is on the Premium plan." in kinds["lede"]
    assert kinds["buttons"] == ["Download a sample file (CSV)"]
    # G-108: a recipe saved from a case, a draft for another system, and what replaced the first.
    recipes = seen["recipes"]
    assert "No recipe is saved" in recipes["empty"] and recipes["form_before"] is False
    assert only(recipes["saved"]).startswith("Retire a finance helper")
    assert len(recipes["systems"]) == 2 and recipes["result"].startswith("1 drafted and 1 refused.")
    assert "Payroll runner" in only(recipes["drafted"]) and "still needs approval from someone else" in only(recipes["drafted"])
    assert only(recipes["refused"]).startswith("Invoice assistant: ")
    assert "Nothing is recorded as having replaced it" in seen["replaced_before"]
    assert seen["replaced"].startswith("Replaced by Month-end close helper. Entered by Dana Whitfield, IT operator, not verified")
    # Reports holds the output, the disposition log. The rule set is reached from Obligations, the rest from Cases.
    assert seen["reports"] == ["Disposition log"] and seen["obligations"] == ["Retention rule set"]
    assert seen["requests"] == ["Recipes", "Kinds of thing a case can hold"]
    allowed = {f"POST {path}" for path, methods in pins_disposal.ROUTES.items() if "post" in methods}
    sent = {w.replace("{id}", "*") for w in seen["writes"]}
    assert sent <= {re.sub(r"{[a-z_]+}", "*", w) for w in allowed}, sent


def test_console_a_sample_sign_in_reads_every_one_of_these_screens_and_is_offered_nothing_that_writes(shown):
    seen = shown["sample"]
    assert seen["writes"] == [] and seen["dead_controls"] == [] and seen["console_errors"] == []
    assert seen["requests_elsewhere"] == [] and seen["loud_dispose"] == []
    assert seen["rule_form"] is False and seen["cohort_form"] is False and seen["system_forms"] is False
    assert "not legal advice" in seen["rules_note"] and "That is not the same as none" in seen["system"]
    # No sample workspace holds a retirement or disposal case, so the two document pages are read above, as a member.
    assert seen["has_cases"] == {"retirement": False, "disposal": False}
    # Every button on these screens prints or saves what is already on the page.
    assert set(seen["buttons"]) == pins_disposal.BUTTONS
