"""DG-06 acceptance: the Premium destruction simulation, its manifest, recovery checks, the sample certificate and
supersession.

Exit condition: an isolated backup with 19 days remaining is tracked; day 19 asks for a recheck and certifies
nothing by itself; an independent sign-off is required; direct calls and downgrades are refused the same way on
every surface.

Everything is synthetic. DeputyGuard destroys nothing here: a case is a manifest worked out from a retirement
case, a clearance from someone who did not ask for it, proposed disposal tasks for named custodians, and
receipts a member imports from the system that governs each target. A sample document is never called a
certificate. The lab's `destruction.py` is the oracle for its eight outcomes and is never edited; the quarantine
gate it does not have is added here, in the product.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

from deputyguard import accounts, brand
from deputyguard.operations import DESTRUCTION_TOOLS, MCP_TOOLS, OPERATIONS

from conftest import DESTRUCTION_WRITES, NO_DESTRUCTION, NOW, FixedClock, only
from test_dg02 import OP, OP2, _demo, asset_id, create, events, mcp, ok, person_id, plan, read, send, status, today
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, err
from test_dg04 import at, build, contract
from test_dg04 import case as q_case, opened as q_opened, readings as q_readings
from test_dg05 import (SURVIVORS, approve, approved, by, case, draft, from_file, held, receipts, sample, settle, stamp,
                       things)

BACKUP = "Backup of its memory"
DAY = 60 * 24
DESTROY = ["Its schedule", "What runs, its definition and its versions", "Its entries in Finance index",
           "Assistant memory", "Runner on FIN-14", BACKUP]
DETACH = ["Its use of Finance Automation", "Access to Invoices folder", "Access to Outside recipients",
          "Credential reference Dedicated API key"]
SAMPLE = "SAMPLE ONLY"


# --- the estate: a retired asset on the Premium sample plan, with one backup that can still be recovered -----

def backed_up(world, until: str = "2027-01-16", hold: bool = False) -> str:
    """Retire the assistant. Its backup is declared, and the archive reports that it can still be recovered.

    With ``hold``, Legal holds the assistant's memory before anything is removed, and the store reports it held."""
    case_id = approved(world)
    declared = [{"kind": "item", "item": BACKUP, "result": "backup", "source": "Backup system",
                 "occurred_at": stamp(world)}]
    ok(receipts(world, case_id, declared + ([held(world, case_id)] if hold else [])))
    ok(approve(world, case_id))
    at(world, 120)
    view = settle(world, case_id, skip=(f"{BACKUP} decided",), data="held" if hold else "removed")
    base = {"control": by(view, f"{BACKUP} decided")["ref"], "source": "Backup system", "occurred_at": view["as_of"]}
    ok(receipts(world, case_id, [{**base, "result": "recoverable"},
                                 {**base, "kind": "residual", "custodian": "Backup administrator", "until": until,
                                  "result": "Isolated; ages out of the backup set"}]))
    assert case(world, case_id)["decision"] == "retired_with_obligations"
    return case_id


@pytest.fixture
def p(w):  # noqa: F811
    """Premium. The assistant is retired and verified within scope; one isolated backup has 19 days left."""
    world = build(w, "Premium")
    world.retirement = backed_up(world)
    return world


def request(world, key: str = "d1", who: str = OP, **over):
    body = {"operation_key": key, "asset_id": world.a1, "reason": "The engagement ended and its data is not kept"}
    body.update(over)
    return send(world, "/v1/destructions", {k: v for k, v in body.items() if v is not None}, who)


def dcase(world, case_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/destructions/{case_id}", who)


def preview(world, who: str = OP, asset: str | None = None) -> dict:
    return read(world, f"/v1/assets/{asset or world.a1}/destruction-preview", who)


def clear(world, case_id: str, who: str = REV, decision: str = "approve", **over):
    body = {"expected_digest": dcase(world, case_id, who)["manifest"]["digest"], "decision": decision, **over}
    return send(world, f"/v1/destructions/{case_id}/approval", body, who)


def row(view: dict, label: str) -> dict:
    return only(m for m in view["manifest"]["rows"] if m["label"] == label)


def task(world, case_id: str, label: str, key: str, who: str = OP):
    return send(world, f"/v1/destructions/{case_id}/tasks",
                {"item": row(dcase(world, case_id), label)["ref"], "operation_key": key}, who)


def take(world, case_id: str, rows: list[dict], who: str = OP, collected: str | None = None):
    return send(world, f"/v1/destructions/{case_id}/receipts",
                {"collected_at": collected or stamp(world), "rows": rows}, who)


def sign(world, case_id: str, who: str = REV, note: str = "Compared the disposal list with every receipt"):
    body = {"expected_digest": dcase(world, case_id, who)["manifest"]["digest"], "note": note}
    return send(world, f"/v1/destructions/{case_id}/sign-off", body, who)


def certificate(world, case_id: str, who: str = OP) -> dict:
    return read(world, f"/v1/destructions/{case_id}/certificate", who)


def proof(view: dict, when: str, skip: tuple[str, ...] = (), **special) -> list[dict]:
    """What the system that governs each target would report once the work is done, each with its own reference."""
    rows = []
    for m in view["manifest"]["rows"]:
        if m["label"] in skip or not m["authority"] or m["class"] not in ("destroy", "revoke_or_detach", "preserve"):
            continue
        base = {"item": m["ref"], "source": m["authority"], "occurred_at": when, "ref": f"RCP-{m['ref']}"}
        if m["label"] in special:
            rows.append({**base, **special[m["label"]]})
        elif m["entries"]:
            rows.append({**base, "kind": "inventory", "result": "complete", "items": SURVIVORS})
        else:
            rows.append({**base, "result": m["expects"]})
    # The services that share something with it are read last, after everything else was done.
    return sorted(rows, key=lambda r: r["result"] == "healthy")


def cleared(world, key: str = "d1") -> str:
    made = ok(request(world, key))
    assert ok(clear(world, made["id"]))["approval"]["state"] == "current"
    return made["id"]


def handed_off(world, case_id: str, tag: str = "t") -> None:
    for n, label in enumerate([*DESTROY, *DETACH]):
        ok(task(world, case_id, label, f"{tag}{n}"))


def pending_backup(world, key: str = "d1") -> str:
    """Everything is disposed of and proved, except the backup, which its archive can still restore."""
    case_id = cleared(world, key)
    handed_off(world, case_id)
    at(world, 180)
    view = dcase(world, case_id)
    rows = proof(view, view["as_of"], **{BACKUP: {"result": "recoverable", "until": "2027-01-16"}})
    assert ok(take(world, case_id, rows))["rejected"] == []
    return case_id


def certified(world, key: str = "d1") -> str:
    """Past the recovery window: the archive reports the backup gone, the reviewer clears it again and signs."""
    case_id = pending_backup(world, key)
    at(world, 20 * DAY)
    view = dcase(world, case_id)
    rows = [r for r in proof(view, view["as_of"]) if r["item"] in (row(view, BACKUP)["ref"], row(view, "Payroll runner")["ref"])]
    assert ok(take(world, case_id, rows))["rejected"] == []
    ok(clear(world, case_id))
    assert ok(sign(world, case_id))["decision"] == "certified_sample"
    return case_id


# --- the preview: four lists, on every plan ------------------------------------------------------------------------

def test_dg06_the_preview_has_four_lists_and_writes_nothing(p):
    kept = len(events(p, p.ws))
    seen = preview(p)
    assert [m["label"] for m in seen["destroy"]] == DESTROY
    assert [m["label"] for m in seen["revoke_or_detach"]] == DETACH
    preserved = [m["label"] for m in seen["preserve"]]
    assert preserved[:2] == ["Payroll runner", "Finance Automation"]
    assert any("Invoices folder" in label for label in preserved) and any("record of what was decided" in label
                                                                          for label in preserved)
    cannot = " ".join(f"{m['label']} {m['why']}" for m in seen["cannot_verify"])
    assert "nobody declared" in cannot and "learned" in cannot              # no claim about a shared model's weights
    # Each target names the system that has to report it gone, who would do it, and the word that system must use.
    backup = only(m for m in seen["destroy"] if m["label"] == BACKUP)
    assert (backup["authority"], backup["custodian"], backup["expects"]) == (
        "Backup system", "Backup administrator", "disposed")
    assert backup["retirement"] == "recoverable until 2027-01-16"
    shared = only(m for m in seen["revoke_or_detach"] if m["label"] == "Its use of Finance Automation")
    assert shared["expects"] == "detached" and "Payroll runner" in shared["why"]
    entries = only(m for m in seen["destroy"] if m["label"] == "Its entries in Finance index")
    assert entries["entries"] == {"owned": 120, "survivors": 900, "digest": entries["entries"]["digest"]}
    assert seen["route"] == "destruction_planning" and seen["can_request"] is True and seen["open_case"] is None
    assert seen["retirement"]["id"] == p.retirement and seen["checkpoint"]["state"] == "verified"
    assert seen["checkpoint"]["basis"] == "current_evidence" and seen["changes_nothing"] is True
    assert seen["manifest_digest"].startswith("sha256:") and "Simulation" in seen["simulation"]
    assert len(events(p, p.ws)) == kept
    # The reviewer reads the same lists and is offered no draft.
    theirs = preview(p, REV)
    assert theirs["destroy"] == seen["destroy"] and theirs["can_request"] is False


def test_dg06_every_plan_reads_the_preview_and_only_premium_plans_a_destruction(w):  # noqa: F811
    world = build(w)                                                      # Professional
    world.retirement = backed_up(world)
    seen = preview(world)
    assert [m["label"] for m in seen["destroy"]] == DESTROY               # what remains is never behind an upgrade
    assert seen["route"] == "premium_required" and seen["can_request"] is False and "Premium" in seen["plan_note"]
    assert err(request(world)) == (403, "plan_required")
    plan(world, world.ws, "Free")
    assert [m["label"] for m in preview(world)["destroy"]] == DESTROY


def test_dg06_destruction_cannot_skip_retirement(w):  # noqa: F811
    world = build(w, "Premium")
    seen = preview(world)                                                 # nothing was retired
    assert seen["retirement"] is None and seen["can_request"] is False
    assert any("Retire" in reason for reason in seen["blockers"])
    assert seen["destroy"] and seen["checkpoint"]["state"] == "not_verified"
    assert err(request(world)) == (409, "retire_first")
    # A draft retirement, and one that is approved and not yet verified, are not a retirement either.
    case_id = approved(world)
    assert err(request(world)) == (409, "retire_first")
    assert case(world, case_id)["decision"] == "incomplete" and events(world, world.ws, "destruction_requested") == []


def test_dg06_q18_the_checkpoint_is_current_evidence_and_the_asset_is_never_restarted_to_repeat_it(p):
    # Two days later the readings that showed it stopped and cut off are two days old.
    at(p, 2 * DAY + 120)
    seen = preview(p)
    assert seen["checkpoint"]["state"] == "not_verified" and "restart" in seen["checkpoint"]["text"]
    refused = request(p)
    assert err(refused) == (409, "checkpoint_not_verified")
    assert "restart" in refused.json()["error"]["message"]
    # Each system is read again as it stands. Nothing is switched back on.
    view = case(p, p.retirement)
    fresh = [{"control": c["ref"], "source": c["authority"], "result": c["desired"], "occurred_at": view["as_of"],
              **({"covers_through": view["as_of"]} if c["residual_minutes"] else {})}
             for c in view["checks"] if c["path"] in ("execution", "access")]
    assert ok(receipts(p, p.retirement, fresh))["rejected"] == []
    made = ok(request(p))
    assert made["checkpoint"]["state"] == "verified" and made["checkpoint"]["basis"] == "current_evidence"
    assert "Nothing was restarted" in made["checkpoint"]["text"] and case(p, p.retirement)["handoffs"] == []
    assert len(events(p, p.ws, "destruction_requested")) == 1


def test_dg06_a_verified_quarantine_case_is_the_checkpoint_and_what_it_keeps_has_to_be_declared(w):  # noqa: F811
    # The README's workspace: quarantined and verified, then retired with a held record and a recoverable backup.
    world = readme_workspace(w)
    seen = preview(world)
    assert seen["checkpoint"] == {**seen["checkpoint"], "state": "verified", "basis": "quarantine_case",
                                  "case": "DG-1042"}
    assert seen["can_request"] is True


def test_dg06_what_a_quarantine_case_keeps_is_declared_before_a_destruction_is_drafted(p):
    quarantine = q_opened(p, "q1")
    ok(q_readings(p, quarantine, [{"source": "Backup system", "kind": "residual",
                                   "item": "Offsite copy of its configuration",
                                   "result": "recoverable until the backup expires", "occurred_at": stamp(p),
                                   "until": "2027-01-27"}]))
    seen = preview(p)
    assert seen["can_request"] is False and any("Offsite copy" in b and "Declare" in b for b in seen["blockers"])
    assert [c for c in seen["cannot_verify"] if c["label"] == "Offsite copy of its configuration"]
    assert err(request(p)) == (409, "declare_first") and events(p, p.ws, "destruction_requested") == []


# --- a draft, and a clearance from someone else --------------------------------------------------------------------

def test_dg06_a_request_is_a_draft_until_someone_else_clears_the_exact_manifest(p):
    made = ok(request(p))
    assert made["number"] == "DG-1043" and made["decision"] == "draft" and made["requested_by"] == OP
    assert made["headline"] == "Draft · 6 to dispose of, 4 to revoke or detach · not cleared"
    assert made["approval"]["state"] == "none" and made["certificate_issued"] is False
    assert [m["ref"] for m in made["manifest"]["rows"]][:3] == ["M1", "M2", "M3"]
    assert {m["state"] for m in made["manifest"]["rows"] if m["class"] == "destroy"} == {"pending"}
    assert made["retirement"]["id"] == p.retirement and made["generation"] == 1
    # The same key is the same draft; the same key for something else is refused.
    assert ok(request(p))["id"] == made["id"] and len(events(p, p.ws, "destruction_requested")) == 1
    assert err(request(p, reason="Something else")) == (409, "key_conflict")
    assert err(request(p, "d2")) == (409, "case_open")
    # Nothing can be handed off on a draft.
    assert err(task(p, made["id"], BACKUP, "t1")) == (409, "not_approved")
    # The person who asked cannot clear it, whatever role they hold; nor can a digest that was not read.
    assert err(clear(p, made["id"], OP)) == (403, "forbidden")
    accounts.revoke(p.store, p.ws, OP, actor="fixture", now=p.clock())
    accounts.grant(p.store, p.ws, OP, "reviewer", actor="fixture", now=p.clock())
    assert err(clear(p, made["id"], OP)) == (403, "self_approval")
    accounts.revoke(p.store, p.ws, OP, actor="fixture", now=p.clock())
    accounts.grant(p.store, p.ws, OP, "technician", actor="fixture", now=p.clock())
    stale = send(p, f"/v1/destructions/{made['id']}/approval",
                 {"expected_digest": "sha256:" + "0" * 64, "decision": "approve"}, REV)
    assert err(stale) == (409, "stale_revision")
    assert err(clear(p, made["id"], decision="reject")) == (400, "invalid_request")      # a rejection says why
    out = ok(clear(p, made["id"]))
    assert out["decision"] == "cleared" and out["headline"] == "Cleared to begin · nothing is disposed of yet"
    assert (out["approval"]["state"], out["approval"]["by"]) == ("current", REV)
    assert out["approval"]["digest"] == out["manifest"]["digest"] and out["approval"]["expires_at"]


def test_dg06_q15_with_no_reviewer_nothing_irreversible_can_start(p):
    accounts.revoke(p.store, p.ws, REV, actor="fixture", now=p.clock())
    made = ok(request(p))
    assert any("reviewer" in b["reason"] and "irreversible" in b["reason"] for b in made["blocked_by"])
    assert err(task(p, made["id"], BACKUP, "t1")) == (409, "not_approved")
    assert err(clear(p, made["id"], OP)) == (403, "forbidden")
    assert "clear" not in made["offers"] and made["decision"] == "draft"


# --- clearance to begin is not proof that anything was disposed of ----------------------------------------------

def test_dg06_clearance_to_begin_is_not_proof_that_disposal_succeeded(p):
    case_id = cleared(p)
    done = ok(task(p, case_id, "Assistant memory", "t1"))
    memory = row(done, "Assistant memory")
    assert (memory["state"], memory["task"]) == ("handed_off", "requested")
    hand = only(done["handoffs"])
    assert (hand["to"], hand["sent"], hand["kind"]) == ("Storage administrator", False, "disposal_task")
    assert ok(task(p, case_id, "Assistant memory", "t1"))["handoffs"] == done["handoffs"]      # delivered twice: one task
    assert done["decision"] == "disposing" and done["certificate_issued"] is False
    at(p, 180)
    now = dcase(p, case_id)["as_of"]
    base = {"item": memory["ref"], "occurred_at": now}
    not_proof = [
        {**base, "source": "Storage", "result": "disposed"},                                    # no reference
        {**base, "source": "Backup system", "result": "disposed", "ref": "X-1"},                 # another system
        {**base, "source": "Storage", "result": "disposed", "ref": "X-2", "evidence": "attestation",
         "attested_by": "Storage administrator", "excludes": "replicas"},                       # someone's word
        {**base, "source": "Storage", "result": "disposed", "ref": "X-3", "occurred_at": "2026-12-28T15:00:00Z"},
    ]                                                                                           # before the clearance
    for n, bad in enumerate(not_proof):
        out = ok(take(p, case_id, [bad]))
        assert out["rejected"] == [] and row(out["case"], "Assistant memory")["state"] == "handed_off", n
        assert out["case"]["receipts"][-1]["counted"] is False and out["case"]["receipts"][-1]["why"], n
    # A receipt that was taken more than a day before it is brought in is not current.
    late = ok(take(p, case_id, [{**base, "source": "Storage", "result": "disposed", "ref": "X-4",
                                 "occurred_at": "2026-12-28T16:30:00Z"}], collected="2026-12-28T16:30:00Z"))
    at(p, 180 + 2 * DAY)
    assert row(dcase(p, case_id), "Assistant memory")["state"] == "disposed"                    # it was current then
    old = ok(take(p, case_id, [{"item": row(late["case"], "Runner on FIN-14")["ref"], "source": "Endpoint management",
                                "result": "disposed", "ref": "X-5", "occurred_at": "2026-12-28T16:40:00Z"}],
                  collected="2026-12-28T16:40:00Z"))
    assert row(old["case"], "Runner on FIN-14")["state"] == "pending"
    assert "current" in old["case"]["receipts"][-1]["why"]
    # A soft delete is not a disposal, and "could not look" is not an absence.
    now = dcase(p, case_id)["as_of"]
    out = ok(take(p, case_id, [
        {"item": row(old["case"], "Its schedule")["ref"], "source": "Scheduler", "result": "soft-deleted",
         "occurred_at": now, "ref": "S-1", "until": "2027-01-29"},
        {"item": row(old["case"], "Runner on FIN-14")["ref"], "source": "Endpoint management", "kind": "unobservable",
         "result": "FIN-14 is offline", "occurred_at": now, "ref": "E-1"}]))["case"]
    assert row(out, "Its schedule")["state"] == "recoverable" and row(out, "Runner on FIN-14")["state"] == "unknown"
    assert "not an absence" in row(out, "Runner on FIN-14")["reason"]
    # Item by item: one target has its receipt, the rest are open, and the case stays open.
    proved = row(out, "Assistant memory")
    assert proved["receipt"]["ref"] == "X-4" and proved["receipt"]["source"] == "Storage"
    assert out["decision"] == "disposing" and err(sign(p, case_id)) == (409, "not_certifiable")
    assert certificate(p, case_id)["issued"] is False


def test_dg06_a_receipt_for_something_outside_the_manifest_is_refused_and_the_scope_is_never_narrowed(p):
    case_id = cleared(p)
    at(p, 180)
    now = dcase(p, case_id)["as_of"]
    out = ok(take(p, case_id, [{"item": "M99", "source": "Storage", "result": "disposed", "occurred_at": now,
                                "ref": "Z-1"},
                               {"item": "Transcripts", "source": "Storage", "result": "disposed", "occurred_at": now,
                                "ref": "Z-2"}]))
    assert [r["reason"] for r in out["rejected"]] == ["not_in_manifest", "not_in_manifest"] and out["accepted"] == 0
    # No operation takes a list of what to leave out, and no receipt declares a target.
    names = {param.name for op in OPERATIONS if op.path.startswith("/v1/destructions") for param in op.params}
    assert not names & {"exclude", "scope", "targets", "manifest", "skip", "rows_to_destroy", "edition", "plan"}
    # Something it leaves behind is declared on the retirement case. That changes the manifest and voids the clearance.
    digest = dcase(p, case_id)["manifest"]["digest"]
    ok(receipts(p, p.retirement, [{"kind": "item", "item": "Run transcripts", "result": "transcripts",
                                   "source": "Storage", "occurred_at": stamp(p)}]))
    view = dcase(p, case_id)
    assert view["manifest"]["digest"] != digest and view["approval"]["state"] == "stale"
    assert row(view, "Run transcripts")["class"] == "destroy"
    assert err(task(p, case_id, "Assistant memory", "t9")) == (409, "manifest_changed")
    assert any("changed" in b["reason"] for b in view["blocked_by"])


# --- the backup with 19 days left ----------------------------------------------------------------------------------

def test_dg06_a_backup_with_19_days_left_is_tracked_and_day_19_asks_for_a_recheck_not_a_certificate(p):
    case_id = pending_backup(p)
    view = dcase(p, case_id)
    backup = row(view, BACKUP)
    assert (backup["state"], backup["until"], backup["days_remaining"]) == ("recoverable", "2027-01-16", 19)
    assert view["decision"] == "awaiting_recovery_window"
    assert view["headline"] == "Disposal pending · 1 copy can still be recovered · recheck on 2027-01-16"
    left = only(view["recovery"])
    assert (left["item"], left["custodian"], left["until"], left["days_remaining"], left["recheck"]) == (
        BACKUP, "Backup administrator", "2027-01-16", 19, "scheduled")
    assert {m["state"] for m in view["manifest"]["rows"] if m["class"] == "destroy" and m["label"] != BACKUP} == {
        "disposed"}
    assert {m["state"] for m in view["manifest"]["rows"] if m["class"] == "revoke_or_detach"} == {"confirmed"}
    assert row(view, "Payroll runner")["state"] == "healthy"
    assert err(sign(p, case_id)) == (409, "not_certifiable") and view["certificate_issued"] is False
    note = only(today(p)["destructions"])
    assert (note["id"], note["state"]) == (case_id, "awaiting_recovery_window")
    # Day 18: nothing is due. Day 19: a recheck is due, and nothing else happened.
    at(p, 18 * DAY)
    assert dcase(p, case_id)["decision"] == "awaiting_recovery_window"
    at(p, 19 * DAY)
    due = dcase(p, case_id)
    assert due["decision"] == "recheck_due" and only(due["recovery"])["recheck"] == "due"
    assert due["headline"] == f"Recheck due · {BACKUP} could be recovered until 2027-01-16"
    assert row(due, BACKUP)["state"] == "recheck_due" and due["certificate_issued"] is False
    assert "request_evidence" in due["next_actions"] and "sign_off" not in due["next_actions"]
    assert err(sign(p, case_id)) == (409, "not_certifiable") and certificate(p, case_id)["issued"] is False
    assert only(today(p)["destructions"])["state"] == "recheck_due"
    assert not events(p, p.ws, "destruction_signed")
    # The window passing proves nothing. The archive has to say so, in a current receipt with its own reference.
    at(p, 25 * DAY)
    assert dcase(p, case_id)["decision"] == "recheck_due"
    view = dcase(p, case_id)
    fresh = [r for r in proof(view, view["as_of"]) if r["item"] in (backup["ref"], row(view, "Payroll runner")["ref"])]
    out = ok(take(p, case_id, fresh))["case"]
    assert row(out, BACKUP)["state"] == "disposed" and out["recovery"] == []
    # The clearance of 28 December lapsed long ago. It is given again before anyone signs.
    assert out["approval"]["state"] == "expired" and out["decision"] == "blocked"
    assert err(sign(p, case_id)) == (409, "approval_expired")
    again = ok(clear(p, case_id))
    assert again["decision"] == "ready_for_sign_off"
    assert again["headline"] == "Every target has its proof of disposal · waiting for an independent sign-off"
    assert err(sign(p, case_id, OP)) == (403, "forbidden")
    signed = ok(sign(p, case_id))
    assert signed["decision"] == "certified_sample" and signed["certificate_issued"] is True
    assert signed["headline"].startswith("Disposed of, for the items on its list · sample certificate signed")
    assert today(p)["destructions"] == []


# --- the sample certificate ----------------------------------------------------------------------------------------

def test_dg06_the_sample_names_its_manifest_receipts_approvals_exclusions_and_survivors(p):
    case_id = certified(p)
    view = dcase(p, case_id)
    answer = certificate(p, case_id)
    assert answer["issued"] is True and answer["withheld_because"] == [] and answer["earlier"] == []
    c = answer["certificate"]
    assert c["kind"] == "sample_agent_destruction_certificate" and c["synthetic"] is True
    assert c["label"].startswith(SAMPLE) and c["title"] == "Sample disposal certificate"
    assert (c["case"], c["generation"], c["validity"]) == ("DG-1043", 1, "current")
    assert c["manifest_digest"] == view["manifest"]["digest"] and c["asset"] == "Invoice assistant"
    assert (c["requested_by"], c["signed_by"]) == (OP, REV) and c["signed_at"] == c["as_of"]
    assert [a["by"] for a in c["approvals"]] == [REV, REV] and all(a["digest"] == c["manifest_digest"] for a in c["approvals"])
    targets = {t["label"]: t for t in c["targets"]}
    assert set(targets) == {*DESTROY, *DETACH}
    backup = targets[BACKUP]
    assert (backup["outcome"], backup["source"], backup["method"]) == ("disposed", "Backup system", backup["method"])
    assert backup["receipt"] and backup["observed_at"] and backup["method"]
    assert targets["Its use of Finance Automation"]["outcome"] == "detached"
    assert targets["Its entries in Finance index"]["entries"] == {"removed": 120, "others_intact": 900}
    assert c["survivors"] == [{"name": "Payroll runner", "status": "healthy", "observed_at": c["survivors"][0]["observed_at"],
                               "source": "Payroll runner owner"}]
    assert only(c["recovery_checks"]) == {"item": BACKUP, "could_be_recovered_until": "2027-01-16",
                                          "reported_gone_at": backup["observed_at"]}
    excluded = " ".join(c["exclusions"])
    assert "Finance Automation" in excluded and "Invoices folder" in excluded and "nobody declared" in excluded
    assert c["checkpoint"]["basis"] == "current_evidence" and c["retirement"] == "DG-1042"
    for words in ("within the checked scope", "not a universal guarantee", "not a legal"):
        assert words in c["statement"], words
    # The printable text says what it is on its first line, and the page never calls it a certificate outright.
    assert c["text"].splitlines()[0].startswith(SAMPLE) and "DG-1043" in c["text"] and "RCP-M1" in c["text"]
    said = json.dumps([view, answer]).lower()
    for banned in (*brand.FORBIDDEN_CLAIMS, "certificate issued", "successfully destroyed", "all copies",
                   "permanently erased", "unlearn"):
        assert banned.lower() not in said, banned
    record = only(view["records"])
    assert record["kind"] == c["kind"] and record["validity"] == "current"


def test_dg06_s12_a_shared_account_a_held_record_and_a_recoverable_backup_withhold_the_sample(w):  # noqa: F811
    p = build(w, "Premium")
    p.retirement = backed_up(p, hold=True)                                  # Legal holds the assistant's memory
    assert [o["kind"] for o in case(p, p.retirement)["obligations"]] == ["hold", "recoverable"]
    made = ok(request(p))
    memory = row(made, "Assistant memory")
    assert memory["class"] == "hold" and memory["state"] == "held" and "HOLD-7" in memory["reason"]
    assert [m["label"] for m in preview(p)["preserve"]][:3] == ["Assistant memory", "Payroll runner", "Finance Automation"]
    case_id = made["id"]
    ok(clear(p, case_id))
    refused = task(p, case_id, "Assistant memory", "t1")
    assert err(refused) == (409, "held") and err(task(p, case_id, "Assistant memory", "t1")) == (409, "held")
    assert err(task(p, case_id, "Payroll runner", "t2")) == (409, "not_disposable")       # a shared service is kept
    for n, label in enumerate(l for l in [*DESTROY, *DETACH] if l != "Assistant memory"):
        ok(task(p, case_id, label, f"k{n}"))
    at(p, 180)
    view = dcase(p, case_id)
    rows = proof(view, view["as_of"], **{BACKUP: {"result": "recoverable", "until": "2027-01-16"}})
    assert ok(take(p, case_id, rows))["rejected"] == []
    # A receipt that says the held item is gone is a conflict, never a success.
    gone = ok(take(p, case_id, [{"item": memory["ref"], "source": "Storage", "result": "disposed",
                                 "occurred_at": stamp(p), "ref": "ST-9"}]))["case"]
    assert row(gone, "Assistant memory")["state"] == "conflict"
    view = dcase(p, case_id)
    assert view["decision"] == "blocked" and view["headline"].startswith("Blocked · Assistant memory is under a hold")
    answer = certificate(p, case_id)
    assert answer["issued"] is False and answer["certificate"] is None
    why = " ".join(answer["withheld_because"])
    assert "Assistant memory" in why and "hold" in why and BACKUP in why and "2027-01-16" in why
    assert row(view, "Finance Automation")["state"] == "preserved" and row(view, "Payroll runner")["state"] == "healthy"
    assert err(sign(p, case_id)) == (409, "not_certifiable")
    # Day 20: the backup is reported gone. The hold is still there, so the sample is still withheld.
    at(p, 20 * DAY)
    view = dcase(p, case_id)
    ok(take(p, case_id, [r for r in proof(view, view["as_of"]) if r["item"] == row(view, BACKUP)["ref"]]))
    ok(clear(p, case_id))
    assert dcase(p, case_id)["decision"] == "blocked" and err(sign(p, case_id)) == (409, "not_certifiable")
    assert certificate(p, case_id)["withheld_because"] and not events(p, p.ws, "destruction_signed")


def test_dg06_counsels_hold_stops_every_disposal_task_and_survives_a_retry_and_a_downgrade(p):
    accounts.grant(p.store, p.ws, "counsel", "legal", actor="fixture", now=p.clock())
    case_id = cleared(p)
    matter = ok(send(p, "/v1/matters", {"title": "Supplier dispute (synthetic)"}, "counsel"))
    ok(send(p, f"/v1/matters/{matter['id']}/holds", {
        "asset_id": p.a1, "items": ["Run history"], "custodians": [{"source": "Storage", "custodian": "Records team"}]},
        "counsel"))
    for attempt in ("t1", "t1", "t2"):
        refused = task(p, case_id, BACKUP, attempt)
        assert err(refused) == (409, "preservation_required")
        assert "Contact Legal" in refused.json()["error"]["message"]
    view = dcase(p, case_id)
    assert view["decision"] == "blocked" and view["handoffs"] == []
    assert any(b["resolver"] == "Legal" for b in view["blocked_by"])
    said = json.dumps([view, preview(p), certificate(p, case_id)])
    assert "Supplier dispute" not in said and "Run history" not in said     # the matter is counsel's
    plan(p, p.ws, "Professional")
    assert err(task(p, case_id, BACKUP, "t3")) == (403, "plan_required")
    assert any(b["resolver"] == "Legal" for b in dcase(p, case_id)["blocked_by"])


def test_dg06_a_hold_that_arrives_after_clearance_changes_the_manifest_and_voids_it(p):
    case_id = cleared(p)
    ok(task(p, case_id, "Its schedule", "t1"))
    ok(receipts(p, p.retirement, [held(p, p.retirement)]))
    view = dcase(p, case_id)
    assert row(view, "Assistant memory")["class"] == "hold" and view["approval"]["state"] == "stale"
    assert err(task(p, case_id, "Runner on FIN-14", "t2")) == (409, "manifest_changed")
    assert any(n["kind"] == "stop" for n in view["notices"])               # whoever has a task in hand is told
    assert [h["kind"] for h in view["handoffs"]] == ["disposal_task"]      # what was recorded stays on the record


def test_dg06_damage_to_something_shared_blocks_the_sample_and_tells_its_owner(p):
    case_id = cleared(p)
    handed_off(p, case_id)
    at(p, 180)
    view = dcase(p, case_id)
    index = row(view, "Its entries in Finance index")
    rows = proof(view, view["as_of"], **{
        "Its entries in Finance index": {"kind": "inventory", "result": "complete", "items": SURVIVORS[1:]},
        "Payroll runner": {"result": "failed"}})
    out = ok(take(p, case_id, rows))["case"]
    assert row(out, "Its entries in Finance index")["state"] == "collateral"
    assert "S-001" in row(out, "Its entries in Finance index")["reason"]
    assert row(out, "Payroll runner")["state"] == "failed"
    assert out["decision"] == "blocked" and out["headline"].startswith("Stopped ·")
    assert {c["name"] for c in out["collateral_impact"]} == {"Finance index", "Payroll runner"}
    assert {n["to"] for n in out["notices"] if n["kind"] == "escalation"} >= {"Cy Okoro"}
    assert err(task(p, case_id, BACKUP, "t99")) == (409, "collateral_impact")
    assert err(sign(p, case_id)) == (409, "not_certifiable")
    # A count that matches is not a comparison: one of its own is still there, and one of theirs was swapped in.
    swapped = ok(take(p, case_id, [{"item": index["ref"], "source": "Search index", "kind": "inventory",
                                    "result": "complete", "items": [*SURVIVORS[1:], "K-001"],
                                    "occurred_at": stamp(p), "ref": "IDX-2"}]))["case"]
    assert row(swapped, "Its entries in Finance index")["state"] == "collateral"
    partial = ok(take(p, case_id, [{"item": index["ref"], "source": "Search index", "kind": "inventory",
                                    "result": "partial", "items": SURVIVORS[:10], "occurred_at": stamp(p),
                                    "ref": "IDX-3"}]))["case"]
    assert row(partial, "Its entries in Finance index")["state"] == "unknown"


# --- contradiction: a copy that comes back, or the asset running again -----------------------------------------------

def test_dg06_a_restored_copy_supersedes_the_sample_and_reopens_the_case(p):
    case_id = certified(p)
    first = certificate(p, case_id)["certificate"]
    view = dcase(p, case_id)
    back = ok(take(p, case_id, [{"item": row(view, BACKUP)["ref"], "source": "Backup system", "kind": "restored",
                                 "result": "Restored from the offsite set", "occurred_at": view["as_of"],
                                 "ref": "ARC-77"}]))["case"]
    assert back["decision"] == "reopened" and (back["generation"], back["previous_generations"]) == (2, [1])
    assert back["headline"] == ("A disposed copy is back. We reopened DG-1043 and superseded the sample certificate.")
    assert back["certificate_issued"] is False and row(back, BACKUP)["state"] == "pending"
    assert back["approval"]["state"] == "stale" and only(back["records"])["validity"] == "superseded"
    answer = certificate(p, case_id)
    assert answer["issued"] is False and answer["certificate"] is None
    assert answer["earlier"] == [{**first, "validity": "superseded", "text": answer["earlier"][0]["text"]}]
    assert answer["earlier"][0]["text"].splitlines()[0].startswith(f"{SAMPLE} · SUPERSEDED")
    assert any("back" in reason for reason in answer["withheld_because"])
    assert only(today(p)["destructions"])["state"] == "reopened"
    # Nothing from the first generation counts for the second: every target is read again, and it is cleared again.
    assert err(sign(p, case_id)) == (409, "not_certifiable")
    at(p, 20 * DAY + 60)
    ok(clear(p, case_id))
    handed_off(p, case_id, "second-")
    view = dcase(p, case_id)
    assert ok(take(p, case_id, proof(view, view["as_of"])))["rejected"] == []
    signed = ok(sign(p, case_id))
    assert signed["decision"] == "certified_sample" and [r["validity"] for r in signed["records"]] == ["superseded", "current"]
    now = certificate(p, case_id)
    assert now["certificate"]["generation"] == 2 and [e["generation"] for e in now["earlier"]] == [1]


def test_dg06_attributed_activity_after_destruction_reopens_it_and_an_unattributed_lead_does_not(p):
    case_id = certified(p)
    now = dcase(p, case_id)["as_of"]
    lead = ok(take(p, case_id, [{"source": "Scheduler", "kind": "succeeded", "result": "A run as Finance Automation",
                                 "occurred_at": now, "ref": "RUN-1", "attributed": "no"}]))["case"]
    assert lead["decision"] == "certified_sample" and lead["investigate"]            # a lead to look into
    again = ok(take(p, case_id, [{"source": "Scheduler", "kind": "succeeded", "result": "Invoice run started",
                                  "occurred_at": now, "ref": "RUN-2", "attributed": "yes"}]))["case"]
    assert again["decision"] == "reopened" and again["generation"] == 2
    assert again["headline"].startswith("Activity returned after disposal.")
    assert only(again["records"])["validity"] == "superseded" and again["assurance"] == "contradicted"
    assert certificate(p, case_id)["issued"] is False


# --- plans and downgrades ----------------------------------------------------------------------------------------

def test_dg06_q16_professional_cannot_start_destruction_on_any_surface_and_keeps_what_it_had(w):  # noqa: F811
    world = build(w)                                                      # Professional
    world.retirement = backed_up(world)
    for path, body in ((p_.replace("{case_id}", NO_DESTRUCTION), {}) for p_ in DESTRUCTION_WRITES):
        if path.endswith(("/receipts", "/cancellation")):
            continue                                                      # reconciling and stopping are never sold
        # Whoever holds the permission is told about the plan; the other is refused for their role, as always.
        theirs, other = (REV, OP) if path.endswith(("/approval", "/sign-off")) else (OP, REV)
        assert err(send(world, path, body, theirs)) == (403, "plan_required"), path
        assert err(send(world, path, body, other)) == (403, "forbidden"), path
    listed, _ = mcp(world, OP, [])
    assert not set(listed) & set(DESTRUCTION_TOOLS)
    assert read(world, "/v1/destructions")["cases"] == [] and case(world, world.retirement)["records"]
    assert case(world, world.retirement)["decision"] == "retired_with_obligations"


def test_dg06_a_downgrade_freezes_new_destruction_work_and_keeps_every_record_and_restriction(p):
    case_id = pending_backup(p)
    before = dcase(p, case_id)
    plan(p, p.ws, "Professional")
    after = dcase(p, case_id)
    assert after["route"] == "premium_required" and after["monitoring"]["active"] is False
    assert after["monitoring"]["ended_at"] and "last" in after["monitoring"]["text"]
    assert after["manifest"] == before["manifest"] and after["recovery"] == before["recovery"]
    assert after["receipts"] == before["receipts"] and after["offers"] == ["receipts", "cancel"]
    for refused in (clear(p, case_id), task(p, case_id, BACKUP, "t50"), sign(p, case_id), request(p, "d9")):
        assert err(refused) == (403, "plan_required")
    # What was already handed off is reconciled: a receipt is still taken, and a contradiction still counts.
    at(p, 20 * DAY)
    view = dcase(p, case_id)
    out = ok(take(p, case_id, [r for r in proof(view, view["as_of"]) if r["item"] == row(view, BACKUP)["ref"]]))["case"]
    assert row(out, BACKUP)["state"] == "disposed" and out["certificate_issued"] is False
    assert only(today(p)["destructions"])["id"] == case_id
    plan(p, p.ws, "Free")
    assert dcase(p, case_id)["manifest"] == out["manifest"] and preview(p)["destroy"]
    # Back on Premium nothing was lost, and the reviewer clears and signs as before.
    plan(p, p.ws, "Premium")
    view = dcase(p, case_id)
    ok(take(p, case_id, [r for r in proof(view, view["as_of"]) if r["item"] == row(view, "Payroll runner")["ref"]]))
    ok(clear(p, case_id))
    assert ok(sign(p, case_id))["decision"] == "certified_sample"


def test_dg06_a_sample_signed_on_premium_stays_readable_and_can_still_be_superseded_after_a_downgrade(p):
    case_id = certified(p)
    plan(p, p.ws, "Essentials")
    kept = certificate(p, case_id)
    assert kept["issued"] is True and kept["certificate"]["validity"] == "current"
    assert "monitoring ended" in kept["certificate"]["text"].lower() or kept["monitoring"]["active"] is False
    view = dcase(p, case_id)
    back = ok(take(p, case_id, [{"item": row(view, BACKUP)["ref"], "source": "Backup system", "kind": "restored",
                                 "result": "Restored", "occurred_at": view["as_of"], "ref": "ARC-78"}]))["case"]
    assert back["decision"] == "reopened" and only(back["records"])["validity"] == "superseded"


# --- stopping -----------------------------------------------------------------------------------------------------

def test_dg06_q20_stopping_before_anything_is_disposed_cancels_and_afterwards_is_partial_disposal(p):
    def stop(case_id, who=OP):
        return send(p, f"/v1/destructions/{case_id}/cancellation",
                    {"expected_revision": dcase(p, case_id)["revision"], "note": "The client asked to keep it"}, who)

    case_id = cleared(p)
    assert err(stop(case_id, REV)) == (403, "forbidden")
    ok(task(p, case_id, "Assistant memory", "t1"))
    # A task is out and nobody knows what came of it: find out first.
    assert err(stop(case_id)) == (409, "reconcile_first")
    at(p, 180)
    view = dcase(p, case_id)
    ok(take(p, case_id, [r for r in proof(view, view["as_of"]) if r["item"] == row(view, "Assistant memory")["ref"]]))
    out = ok(stop(case_id))
    assert out["decision"] == "partial_disposal" and out["disposition"] == "partial_disposal"
    assert out["headline"] == "Partial disposal · stopped after 1 of 6 was disposed of"
    assert out["offers"] == ["receipts"] and "restore" not in json.dumps(out["next_actions"])
    assert row(out, "Assistant memory")["state"] == "disposed" and out["certificate_issued"] is False
    assert not [op.name for op in OPERATIONS if re.search(r"restore|undo|revert|reactivate", op.name)]
    assert err(clear(p, case_id)) == (409, "not_pending") and err(sign(p, case_id)) == (409, "not_pending")
    # A second case is not a way around it.
    assert err(request(p, "d2")) == (409, "case_open")


def test_dg06_a_case_with_nothing_handed_off_is_simply_cancelled_and_another_can_be_drafted(p):
    case_id = cleared(p)
    out = ok(send(p, f"/v1/destructions/{case_id}/cancellation",
                  {"expected_revision": dcase(p, case_id)["revision"], "note": "Drafted for the wrong system"}))
    assert out["decision"] == "cancelled" and out["headline"] == "Cancelled · nothing was disposed of"
    assert today(p)["destructions"] == [] and ok(request(p, "d2"))["number"] == "DG-1044"


# --- one service: REST, MCP and the record -------------------------------------------------------------------------

def test_dg06_the_mcp_tools_preview_draft_and_read_and_none_clears_hands_off_imports_signs_or_stops(p):
    assert DESTRUCTION_TOOLS == ("destruction_preview", "destruction_request", "destruction_status", "certificate_get")
    listed, (seen,) = mcp(p, OP, [("destruction_preview", {"asset_id": p.a1})])
    assert set(DESTRUCTION_TOOLS) <= set(listed) and set(DESTRUCTION_TOOLS) <= set(MCP_TOOLS)
    assert seen.structuredContent == preview(p)
    _, (made,) = mcp(p, OP, [("destruction_request", {"operation_key": "m1", "asset_id": p.a1,
                                                      "reason": "Asked for by its owner"})])
    draft_ = made.structuredContent
    assert not made.isError and (draft_["decision"], draft_["requested_through"]) == ("draft", "mcp")
    _, (over_mcp, cert) = mcp(p, OP, [("destruction_status", {"case_id": draft_["id"]}),
                                      ("certificate_get", {"case_id": draft_["id"]})])
    assert over_mcp.structuredContent == dcase(p, draft_["id"])
    assert cert.structuredContent == certificate(p, draft_["id"]) and cert.structuredContent["issued"] is False
    # What an assistant can reach drafts and reads. Everything that moves a case is a person's, somewhere else.
    ours = [op for op in OPERATIONS if op.path.startswith("/v1/destructions") or "destruction" in op.path]
    writes = {op.name for op in ours if op.method == "POST"}
    assert writes == {"destruction_request", "destruction_decide", "destruction_task", "destruction_receipts",
                      "destruction_sign", "destruction_cancel",
                      # Gap package disposal: a clearance in part, refused or withdrawn, and collected reports.
                      "destruction_clearance", "destruction_collect"}
    assert writes & set(MCP_TOOLS) == {"destruction_request"}
    assert only(op for op in ours if op.name == "destruction_decide").permission == "destruction.review"
    assert only(op for op in ours if op.name == "destruction_sign").permission == "destruction.review"
    assert not [op.name for op in OPERATIONS if re.search(r"purge|destroy|dispose|delete|wipe|erase", op.name)]
    # A reviewer's assistant is offered no draft.
    theirs, _ = mcp(p, REV, [])
    assert "destruction_request" not in theirs


def test_dg06_another_workspace_a_sample_sign_in_and_a_bad_request_reach_none_of_it(p):
    case_id = cleared(p)
    kept = len(events(p, p.ws))
    create(p, OP2, "Other firm")
    for path in (f"/v1/destructions/{case_id}", f"/v1/destructions/{case_id}/certificate",
                 f"/v1/assets/{p.a1}/destruction-preview"):
        assert status(p, path, OP2)[0] == 404, path
    assert read(p, "/v1/destructions", OP2)["cases"] == []
    for path in DESTRUCTION_WRITES:
        there = path.replace("{case_id}", case_id)
        assert err(send(p, there, {}, OP2))[0] in (400, 403, 404), path
        for sample_key in ("premium-tech", "acct-tech", "ins-it", "ins-cco"):
            assert err(send(p, there, {}, sample_key))[0] == 403, (path, sample_key)
    assert status(p, f"/v1/destructions/{NO_DESTRUCTION}")[0] == 404
    assert status(p, "/v1/destructions/not-an-id/certificate")[0] == 404
    # A credential is never taken, in a reason or in a receipt, and none reaches the log.
    secret = "api_key = ZX-CANARY-7731abcdef"
    assert err(request(p, "d7", reason=secret)) == (400, "invalid_request")
    refused = take(p, case_id, [{"item": "M1", "source": "Scheduler", "result": secret,
                                 "occurred_at": stamp(p), "ref": "S-1"}])
    assert err(refused) == (400, "invalid_request")
    assert err(take(p, case_id, [{"item": "M1", "source": "Scheduler", "result": "disposed", "occurred_at": stamp(p),
                                  "ref": "S-1", "verified": True}])) == (400, "invalid_request")
    assert err(take(p, case_id, [{"item": "M1"}], collected="2027-06-01T00:00:00Z")) == (400, "invalid_request")
    assert len(events(p, p.ws)) == kept
    assert "ZX-CANARY" not in json.dumps([e.payload for e in events(p, p.ws)])


def test_dg06_reads_write_nothing_and_today_the_passport_and_the_retirement_case_point_at_it(p):
    made = ok(request(p))
    kept = len(events(p, p.ws))
    card = read(p, f"/v1/assets/{p.a1}")
    assert card["destruction"]["id"] == made["id"] and card["destruction"]["console"] == f"/#/destruction/{made['id']}"
    actions = [a["action"] for a in card["actions"]]
    destroy = only(a for a in card["actions"] if a["action"] == "destroy")
    assert actions[-1] == "destroy" and destroy["status"] == "available"   # listed last, never the first thing offered
    assert "simulation" in destroy["reason"].lower() and "second person" in destroy["reason"]
    assert only(a for a in read(p, f"/v1/assets/{p.a1}", REV)["actions"] if a["action"] == "destroy")["status"] == "not_permitted"
    listed = only(read(p, "/v1/destructions")["cases"])
    assert (listed["number"], listed["decision"], listed["console"]) == ("DG-1043", "draft", f"/#/destruction/{made['id']}")
    note = only(today(p)["destructions"])
    assert note["state"] == "draft" and note["next_step"] and note["console"] == f"/#/destruction/{made['id']}"
    linked = case(p, p.retirement)["destruction"]
    assert linked["case"]["id"] == made["id"] and linked["available"] is True
    for _ in range(2):
        dcase(p, made["id"]), preview(p), certificate(p, made["id"]), read(p, "/v1/destructions")
    assert len(events(p, p.ws)) == kept
    # The status report is text that anyone can keep, and it says what kind of record this is.
    assert made["status_report"].startswith("DG-1043") and "Simulation" in made["status_report"]


def test_dg06_the_premium_sample_stays_blocked_on_the_same_missing_evidence_as_professional(w):  # noqa: F811
    seen = {}
    for key in ("acct-tech", "premium-tech"):
        asset = only(a for a in read(w, "/v1/agents", key, limit=200)["agents"] if a["key"] == "INV-02")
        seen[key] = read(w, f"/v1/assets/{asset['id']}/destruction-preview", key)
        assert seen[key]["can_request"] is False and seen[key]["open_case"] is None
        assert err(send(w, "/v1/destructions", {"operation_key": "s1", "asset_id": asset["id"], "reason": "x"}, key))[0] == 403
    pro, premium = seen["acct-tech"], seen["premium-tech"]
    assert (pro["route"], premium["route"]) == ("premium_required", "destruction_planning")
    assert pro["blockers"] == premium["blockers"] and any("Retire" in b for b in premium["blockers"])
    assert pro["cannot_verify"] == premium["cannot_verify"] and premium["checkpoint"]["state"] == "not_verified"


# --- the README walkthrough, on the sample files -------------------------------------------------------------------

def readme_workspace(w):  # noqa: F811
    """The workspace the README builds, as far as the retirement: quarantined, verified and retired with what remains."""
    w.ws = create(w)
    plan(w, w.ws, "Premium")
    accounts.grant(w.store, w.ws, REV, "reviewer", actor="fixture", now=w.clock())
    people = [{"person_id": x["Employee ID"], "name": x["Name"], "status": x["Status"], "team": x["Department"],
               **({"end_date": x["Last day"]} if x["Last day"] else {})} for x in sample("workspace-4-staff-roster.csv")]
    assets = [{"asset_key": a["Asset key"], "name": a["Name"], "type": a["Type"], "purpose": a["Purpose"],
               "status": a["Status"], **({"owner_id": a["Owner ID"], "owner": a["Owner"]} if a["Owner ID"] else {})}
              for a in sample("workspace-5-asset-register.csv")]
    grants = [{"asset_key": g["Asset key"], "resource": g["Resource"], "operation": g["Operation"],
               "resource_name": g["Resource name"], "resource_type": g["Resource type"]}
              for g in sample("workspace-9-access-week-3.csv")]
    for source, layout, when, rows in (("roster", "roster", "2026-12-27T00:00:00Z", people),
                                       ("register", "asset_register", "2026-12-28T12:00:00Z", assets),
                                       ("access", "access_grants", "2026-12-26T00:00:00Z", grants)):
        ok(send(w, "/v1/imports", {"source": source, "format": layout, "collected_at": when, "rows": rows}))
    w.a1, w.ana = asset_id(w, "A-1"), person_id(w, "P-1")
    contract(w, w.a1, starts="schedule", runs_as="Finance Automation", verifier_id=person_id(w, "P-3"))
    quarantine = q_opened(w, "q1", review_on=None)
    for minutes, name in ((0, "workspace-10-quarantine-readings-1.csv"), (70, "workspace-11-quarantine-readings-2.csv")):
        at(w, minutes)
        collected, rows = from_file(name)
        assert ok(q_readings(w, quarantine, rows, collected=collected))["rejected"] == []
    assert q_case(w, quarantine)["headline"].startswith("Out of service · confirmed for the checks in its plan")
    made = ok(draft(w))
    collected, rows = from_file("workspace-12-retirement-declared.csv")
    assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    ok(approve(w, made["id"]))
    for minutes, name in ((70, "workspace-13-retirement-receipts-1.csv"), (150, "workspace-14-retirement-receipts-2.csv")):
        at(w, minutes)
        collected, rows = from_file(name)
        assert ok(receipts(w, made["id"], rows, collected=collected))["rejected"] == []
    assert case(w, made["id"])["headline"] == "Retired · confirmed for the checks in its plan · 2 items remain"
    w.retirement = made["id"]
    return w


COLUMNS = {"item": "item", "source": "source", "kind": "kind", "result": "result", "occurred at": "occurred_at",
           "reference": "ref", "until": "until", "attributed": "attributed"}


def receipts_file(name: str) -> tuple[str, list[dict]]:
    """A sample file as the console sends it: its named columns, empty cells left out, the latest collection time."""
    rows = list(csv.DictReader(io.StringIO((Path(__file__).resolve().parents[1] / "samples" / name).read_text("utf-8"))))
    sent = [{COLUMNS[k.lower()]: v for k, v in r.items() if k.lower() in COLUMNS and v != ""} for r in rows]
    return max(r["Collected at"] for r in rows), sent


def test_dg06_the_readme_walkthrough_runs_on_the_sample_files_to_day_19_and_the_sample_stays_withheld(w):  # noqa: F811
    world = readme_workspace(w)
    seen = preview(world)
    assert [m["label"] for m in seen["preserve"]][:1] == ["Invoice run history"]           # under a hold
    assert only(m for m in seen["destroy"] if m["label"] == "Backup copy of its configuration")["retirement"] == (
        "recoverable until 2027-01-16")
    made = ok(request(world))
    assert made["number"] == "DG-1044" and made["checkpoint"]["basis"] == "quarantine_case"
    ok(clear(world, made["id"]))
    for n, m in enumerate(x for x in dcase(world, made["id"])["manifest"]["rows"]
                          if x["class"] in ("destroy", "revoke_or_detach")):
        ok(task(world, made["id"], m["label"], f"w{n}"))
    at(world, 240)                                                                         # started again at 18:00
    collected, rows = receipts_file("workspace-16-destruction-receipts-1.csv")
    assert ok(take(world, made["id"], rows, collected=collected))["rejected"] == []
    view = dcase(world, made["id"])
    assert view["decision"] == "blocked"
    assert view["headline"] == "Blocked · Invoice run history is under a hold and cannot be disposed of"
    left = only(view["recovery"])
    assert (left["item"], left["until"], left["days_remaining"]) == ("Backup copy of its configuration", "2027-01-16", 19)
    why = " ".join(certificate(world, made["id"])["withheld_because"])
    assert "Invoice run history" in why and "2027-01-16" in why
    # Day 19: the server is started again on 16 January. A recheck is due, and nothing was certified by the date.
    at(world, 19 * DAY + 240)
    assert only(dcase(world, made["id"])["recovery"])["recheck"] == "due"
    collected, rows = receipts_file("workspace-17-destruction-receipts-2.csv")
    assert ok(take(world, made["id"], rows, collected=collected))["rejected"] == []
    view = dcase(world, made["id"])
    assert view["recovery"] == [] and row(view, "Backup copy of its configuration")["state"] == "disposed"
    # The record under a hold is still there, so no sample is drawn. That is the point of the hold.
    ok(clear(world, made["id"]))
    assert dcase(world, made["id"])["decision"] == "blocked" and err(sign(world, made["id"])) == (409, "not_certifiable")
    assert certificate(world, made["id"])["issued"] is False
    # Last, the README's file 15: activity attributed to it reopens the retirement case, and this one with it.
    collected, rows = from_file("workspace-15-retirement-activity.csv")
    assert ok(receipts(world, world.retirement, rows, collected=collected))["rejected"] == []
    assert case(world, world.retirement)["decision"] == "reopened"
    view = dcase(world, made["id"])
    assert (view["decision"], view["generation"]) == ("reopened", 2)
    assert view["headline"] == ("DG-1043 was reopened. We reopened DG-1044; nothing counts until every target is "
                                "read again.")
    assert {m["state"] for m in view["manifest"]["rows"] if m["class"] in ("destroy", "revoke_or_detach")} == {"pending"}
    assert err(clear(world, made["id"])) == (409, "retire_first")


def test_dg06_a_case_and_its_history_survive_a_restart(tmp_path, monkeypatch):
    def start(clock=None):
        world = _demo(tmp_path, monkeypatch)
        world.clock = world.service.clock = clock or FixedClock(NOW)
        return world

    first = build(start(), "Premium")
    first.retirement = backed_up(first)
    case_id = pending_backup(first)
    before = dcase(first, case_id)
    second = start(first.clock)                                           # a new process on the same file
    after = dcase(second, case_id)
    assert after == before
    assert [h["type"] for h in after["history"]][:2] == ["destruction_requested", "destruction_decided"]
    assert certificate(second, case_id) == certificate(first, case_id)


# --- the lab's eight outcomes ---------------------------------------------------------------------------------------

LAB_STATUS = {"certified_sample": "SIMULATED_SCOPED_CERTIFICATE", "reopened": "SUPERSEDED_REOPENED"}


def lab():
    spec = importlib.util.spec_from_file_location(
        "lab_destruction", Path(__file__).resolve().parents[2] / "lab" / "destruction.py")
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab"))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def staged(world, stage: str) -> str:
    """Carry one of the lab's stages into a case of the product. Returns the case."""
    world.retirement = backed_up(world, hold=stage == "hold")
    case_id = cleared(world)
    if stage == "retired":
        return case_id                                   # retired, and nothing more: no receipt for any target
    handed_off_all = [m["label"] for m in dcase(world, case_id)["manifest"]["rows"]
                      if m["class"] in ("destroy", "revoke_or_detach")]
    for n, label in enumerate(handed_off_all):
        ok(task(world, case_id, label, f"s{n}"))
    at(world, 180)
    view = dcase(world, case_id)
    special = {}
    if stage == "backup":
        special[BACKUP] = {"result": "recoverable; recheck in 19 days", "until": "2027-01-16"}
    if stage == "shared":
        special["Payroll runner"] = {"result": "failed"}
    skip = ("Runner on FIN-14",) if stage == "missing" else ()
    assert ok(take(world, case_id, proof(view, view["as_of"], skip=skip, **special)))["rejected"] == []
    if stage in ("clear", "restored"):
        assert ok(sign(world, case_id))["decision"] == "certified_sample"
    if stage == "restored":
        view = dcase(world, case_id)
        ok(take(world, case_id, [{"item": row(view, BACKUP)["ref"], "source": "Backup system", "kind": "restored",
                                  "result": "Restored from the offsite set", "occurred_at": view["as_of"],
                                  "ref": "ARC-1"}]))
    return case_id


def test_dg06_the_labs_eight_destruction_outcomes_are_reproduced_at_the_products_own_surface(tmp_path, monkeypatch):
    oracle = lab()
    seen = {}
    for stage in oracle.STAGES:
        (tmp_path / stage).mkdir()
        world = _demo(tmp_path / stage, monkeypatch)
        world.clock = world.service.clock = FixedClock(NOW)
        build(world, "Premium")
        view = dcase(world, staged(world, stage))
        expected = oracle.decide("Premium", oracle.fixture(stage))
        assert LAB_STATUS.get(view["decision"], "BLOCKED") == expected["status"], (stage, view["decision"])
        assert view["certificate_issued"] is (expected["certificate"] is not None), stage
        seen[stage] = view["decision"]
    assert seen == {"retired": "cleared", "backup": "awaiting_recovery_window", "hold": "blocked",
                    "missing": "disposing", "shared": "blocked", "unsigned": "ready_for_sign_off",
                    "clear": "certified_sample", "restored": "reopened"}
    # Below Premium the lab answers PREMIUM_REQUIRED for a clear case. Here nothing can be drafted at all.
    for edition in ("Free", "Essentials", "Professional"):
        assert oracle.decide(edition, oracle.fixture("clear"))["status"] == "PREMIUM_REQUIRED"


# --- the console ---------------------------------------------------------------------------------------------------

def test_dg06_console_a_destruction_is_previewed_cleared_by_someone_else_and_read_from_receipts(browser):
    seen = browser["dg06"]
    assert seen["lists"] == ["Dispose of", "Revoke or detach", "Preserve", "Cannot verify"]
    assert seen["checkpoint"] == "Checks confirmed"
    # Whoever asked for it can stop it or keep its status. Nothing on a draft clears it or records a task.
    assert seen["draft"].startswith("Draft ·")
    assert seen["operator_buttons_on_draft"] == ["Cancel the case", "Download status (text)"]
    assert seen["reviewer_task_controls"] == 0 and seen["task_controls"] > 0
    assert seen["cleared"] == "Cleared to begin · nothing is disposed of yet"
    assert seen["after_tasks"].startswith("Disposal in progress · 0 of")            # a task is not a receipt
    assert seen["after_receipts"] == "Disposal pending · 1 copy can still be recovered · recheck on Sat 16 Jan 2027"
    assert only(seen["recovery"]).startswith("Nightly backup · Backup administrator · until Sat 16 Jan 2027 · 19 days")
    assert seen["sample_withheld"] is True and any("Sat 16 Jan 2027" in why for why in seen["withheld"])
    assert seen["operator_sign_offered"] is False and seen["primary_destroy_button"] is False
    assert seen["today"] and seen["passport"] and seen["requests"]
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert set(seen["writes"]) <= set(seen["allowed_writes"])


def test_dg06_console_a_sample_sign_in_reads_the_preview_and_is_offered_no_control(browser):
    seen = browser["dg06"]
    assert seen["sample_lists"] == ["Dispose of", "Revoke or detach", "Preserve", "Cannot verify"]
    assert seen["sample_buttons"] == [] and seen["sample_blockers"]
