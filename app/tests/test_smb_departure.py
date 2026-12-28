"""Owner-departure preview: what the leaver is tied to, what must not be broken, what stays unknown."""
from __future__ import annotations

import json

import pytest

from deputyguard import smb_fixture as fx
from deputyguard.errors import NotFound

from conftest import only
from smbkit import D3, W, declare, impact, mapped, people, person_id, register, roster_run, smb_world, wf


@pytest.fixture(scope="module")
def leaver(demo) -> dict:
    return impact(demo, fx.LEAVER, "acct-tech")


def owned(preview: dict, key: str) -> dict:
    return only(a for a in preview["assets"] if a["asset"]["key"] == key)


def test_the_leaver_is_matched_by_stable_id_and_the_namesake_is_shown(leaver):
    assert leaver["preview"] is True
    assert (leaver["person"]["display_name"], leaver["person"]["end_date"], leaver["person"]["status"]) == (
        "Morgan Ellis", "2027-01-01", "active")
    assert [(p["person_id"], p["team"]) for p in leaver["same_name"]] == [(fx.NAMESAKE, "Audit")]
    assert leaver["possible_matches"] == []
    assert leaver["person"]["worker_type"] == "contractor"
    assert leaver["context"]["console"] == f"/#/owners/{leaver['person']['id']}"


def test_ownership_authorship_and_use_are_separate(leaver):
    roles = {a["asset"]["key"]: (a["roles"], a["recommended"]) for a in leaver["assets"]}

    assert roles == {
        "PAY-01": (["business"], "transfer"),
        "INV-02": (["business"], "retire"),
        "REC-04": (["technical"], "confirm"),
    }
    assert leaver["totals"] == {"transfer": 1, "retire": 1, "confirm": 1}
    script = owned(leaver, "REC-04")
    assert script["unknowns"] and any("accountable" in u for u in script["unknowns"])
    assert any(s["kind"] == "confirm_with_author" for s in script["steps"])


def test_payroll_transfers_without_disabling_the_shared_identity(leaver):
    payroll = owned(leaver, "PAY-01")
    shared = only(leaver["shared_identities"])
    kinds = [s["kind"] for s in payroll["steps"]]

    assert [(c["name"], c["role"], c["roster_status"]) for c in payroll["successor_candidates"]] == [
        ("Sam Whitaker", "backup", "active"), ("Priyanka Rao", "technical", "active")]
    assert kinds[0] == "choose_successor" and "keep_shared_identity" in kinds and "recheck" in kinds
    assert shared["identity"]["native"]["id"] == "svc-finance-automation"
    assert sorted(c["agent_key"] for c in shared["consumers"]) == ["INV-02", "PAY-01"]
    assert shared["rule"] == "do_not_disable"
    # Nothing in the whole preview proposes disabling or removing that identity.
    every_step = [s for a in leaver["assets"] for s in a["steps"]]
    assert not [s for s in every_step if s["kind"] in ("disable_identity", "remove_identity")]
    assert all(s["kind"] != "remove_access" or "Finance Automation" not in s["text"] for s in every_step)


def test_retiring_the_assistant_is_a_checklist_from_evidence(leaver):
    assistant = owned(leaver, "INV-02")
    kinds = [s["kind"] for s in assistant["steps"]]

    assert kinds == ["disable_trigger", "disable_trigger", "detach_binding", "remove_tool_binding", "remove_access",
                     "remove_access", "decide_data", "retire_runtime", "recheck"]
    detach = only(s for s in assistant["steps"] if s["kind"] == "detach_binding")
    assert "Finance Automation" in detach["text"] and detach["verified_by"] == "Automation platform export"
    triggers = {s["verified_by"]: s["blocked"] for s in assistant["steps"] if s["kind"] == "disable_trigger"}
    # The schedule can be checked today. The runner on FIN-14 cannot, until FIN-14 reports again.
    assert triggers == {"Scheduler export": False, "Endpoint task inventory": True}
    mailbox = only(s for s in assistant["steps"] if "Accounts payable mailbox" in s["text"])
    assert (mailbox["responsible"], mailbox["blocked"]) == ("Directory administrator", True)
    recheck = only(s for s in assistant["steps"] if s["kind"] == "recheck")
    assert recheck["blocked"] is True
    assert "Delegated access export" in recheck["text"] and "Endpoint task inventory" in recheck["text"]
    assert all(s["responsible"] for s in assistant["steps"])


def test_unattributed_activity_is_not_assigned_to_any_asset(leaver):
    activity = only(leaver["unattributed_activity"])

    assert sorted(c["key"] for c in activity["candidates"]) == ["INV-02", "PAY-01"]
    assert "hr-timesheets" in json.dumps(activity)
    assert "hr-timesheets" not in json.dumps(leaver["assets"])


def test_a_matching_name_is_a_possibility_not_ownership():
    world = smb_world()
    world.load(W,
               register(declare("N-1", "Named only", business_owner="Morgan Ellis"), mapped("N-1", wf("wf-n")),
                        declare("N-2", "By reference", business_owner="Morgan Ellis", business_owner_ref="p-2"),
                        mapped("N-2", wf("wf-m"))),
               roster_run("roster-1", D3, ("p-1", "Morgan Ellis", "active", "2027-01-01"),
                          ("p-2", "Morgan Ellis", "active", "")))
    first, second = impact(world, "p-1"), impact(world, "p-2")

    assert first["assets"] == []
    assert [(m["asset"]["key"], m["role"], m["reason"]) for m in first["possible_matches"]] == [
        ("N-1", "business", "name_only")]
    assert [p["person_id"] for p in first["same_name"]] == ["p-2"]
    assert [a["asset"]["key"] for a in second["assets"]] == ["N-2"]
    assert [m["asset"]["key"] for m in second["possible_matches"]] == ["N-1"]


def test_people_list_and_lookups_are_tenant_scoped(demo):
    roster = people(demo, "acct-tech")
    by_id = {p["person_id"]: p for p in roster}

    assert len(roster) == fx.STAFF
    assert (by_id[fx.LEAVER]["owned_assets"], by_id[fx.LEAVER]["departing"]) == (3, True)
    assert (by_id[fx.DEPARTED]["status"], by_id[fx.DEPARTED]["owned_assets"]) == ("departed", 2)
    assert by_id[fx.NAMESAKE]["owned_assets"] == 0

    leaver_id = person_id(demo, fx.LEAVER, "acct-tech")
    for principal, target in (("t1-operator", leaver_id), ("acct-tech", "per_" + "0" * 20), ("acct-tech", "p-0007")):
        with pytest.raises(NotFound):
            demo.service.workspace.owner_impact(demo.ctx(principal), target)
    assert demo.service.workspace.owners_list(demo.ctx("t2-operator")).model_dump()["owners"] == []
