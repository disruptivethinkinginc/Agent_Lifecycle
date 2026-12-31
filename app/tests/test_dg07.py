"""DG-07 acceptance: pilot preparation. Read-only connector adapters over fixtures, approved metadata
contracts, workload telemetry and recovery tests.

Exit condition: a scheduler and an independent access authority are proved as a pair, in fixtures. Each
reports its own check on a case, the system that made a change is never the one that confirms it, and no
named customer integration exists.

Everything is synthetic. A connector here reads a scripted source that lives on the server: a caller can ask
an enrolled connector to read, and can never say what it reads from or what it found. No connector changes
anything anywhere. Stories S01, S07, S08 and S10 were read before these tests were written.
"""
from __future__ import annotations

import json
import re

import pytest

from deputyguard import accounts, admin
from deputyguard import connectors as cx
from deputyguard import signals
from deputyguard import smb_fixture as fx
from deputyguard.operations import MCP_TOOLS, OPERATIONS

from conftest import APP, CONNECTOR_KEYS, CONNECTOR_WRITES, NOW, FixedClock, no_connector, only
from test_dg02 import OP, OP2, _demo, asset_id, create, events, mcp, ok, person_id, plan, read, send, status, today
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)
from test_dg03 import REV, err
from test_dg04 import at, build, case as q_case, check, contract, opened as q_opened, readings as q_readings, t
from test_dg05 import approve, case as r_case, draft as r_draft, from_file, receipts as r_receipts, sample

SAMPLES = APP / "samples"

KEYS = list(CONNECTOR_KEYS)
MARKER = "do-not-keep-this-sentence"


# --- helpers ------------------------------------------------------------------------------------------------------

def catalog(world, who: str = OP, **kw) -> dict:
    return read(world, "/v1/connectors", who, **kw)


def connector(world, key: str, who: str = OP) -> dict:
    return only(c for c in catalog(world, who)["connectors"] if c["key"] == key)


def enroll(world, key: str, who: str = OP, **body):
    return send(world, f"/v1/connectors/{key}/enrollment", body, who)


def collect(world, key: str, who: str = OP):
    return send(world, f"/v1/connectors/{key}/collections", {}, who)


def disconnect(world, key: str, who: str = OP):
    return send(world, f"/v1/connectors/{key}/disconnection", {}, who)


def script(world, key: str, *frames: dict, workspace: str | None = None, **more) -> None:
    """What the scripted source will answer, set on the server's side. No request can do this."""
    cx.load_source(world.store, workspace or world.ws, key,
                   {"spec": cx.SOURCE_SPEC, "connector": key, "frames": list(frames), **more}, at=world.clock())


def frame(pages: list[list[dict]], minutes: float = 0, **fault) -> dict:
    return {"from": t(minutes), "pages": pages, **fault}


def system(key: str, name: str, **more) -> dict:
    return {"kind": "system", "key": key, "name": name, "type": "agent", "lifecycle": "active", **more}


def kept(world) -> str:
    """Everything the workspace recorded, except the scripted source itself, which stands in for the outside."""
    return json.dumps([[ev.kind, ev.subject, ev.payload] for ev in events(world, world.ws)
                       if ev.kind != "fixture_source_set"])


def tasks(world, who: str = OP) -> list[dict]:
    return catalog(world, who)["tasks"]


def agents(world, who: str = OP) -> dict[str, dict]:
    return {a["key"]: a for a in read(world, "/v1/agents", who, limit=200)["agents"]}


REGISTRY = [[system("R-1", "Quote helper"), system("R-2", "Claims triage")], [system("R-3", "Renewal drafter")]]


@pytest.fixture
def e(w):  # noqa: F811
    """An operator's workspace on Essentials: the lowest plan that may connect a source."""
    w.ws = create(w)
    plan(w, w.ws, "Essentials")
    return w


@pytest.fixture
def p(w):  # noqa: F811
    """The estate of DG-04 on Professional, where a case weighs readings as evidence."""
    return build(w)


def paired(world, minutes: float = 120, schedule: str = "paused", access: str = "contained", **more) -> None:
    """Both adapters enrolled, and what each source will answer from that minute on."""
    for key in ("scheduler", "access_authority"):
        ok(enroll(world, key))
    script(world, "scheduler", frame([[{"kind": "schedule", "id": "SCH-2291", "asset": "A-1", "state": schedule,
                                        "observed_at": t(minutes)}]], minutes))
    script(world, "access_authority", frame([[{"kind": "access", "id": "AX-5512", "asset": "A-1",
                                               "principal": "Finance Automation", "state": access,
                                               "observed_at": t(minutes), "covers_through": t(minutes), **more}]],
                                            minutes))


def others(world, case_id: str, minutes: float = 120, issuer: bool = True) -> None:
    """A file for every check that neither adapter governs, and the issuer's own record of its change."""
    view = q_case(world, case_id)
    rows = []
    for c in view["checks"]:
        if c["authority"] in ("Scheduler", "Resource owner"):
            if c["residual_minutes"] and issuer:
                rows.append({"control": c["ref"], "source": c["change_source"], "kind": "change",
                             "result": "issuance stopped", "occurred_at": t(minutes - c["residual_minutes"] - 5)})
            continue
        rows.append({"control": c["ref"], "source": c["authority"], "result": c["desired"], "occurred_at": t(minutes)})
    assert ok(q_readings(world, case_id, rows))["rejected"] == []


def q_collect(world, case_id: str, who: str = OP):
    return send(world, f"/v1/quarantines/{case_id}/collection", {}, who)


# --- the catalog --------------------------------------------------------------------------------------------------

def test_dg07_the_catalog_says_what_each_connector_reads_and_never_does_and_every_one_is_read_only(e):
    before = len(events(e, e.ws))
    page = catalog(e)
    assert [c["key"] for c in page["connectors"]] == KEYS
    for c in page["connectors"]:
        for field in ("title", "purpose", "where", "how_to_disconnect", "contract"):
            assert c[field], (c["key"], field)
        assert c["reads"] and c["never_collects"] and c["data_categories"], c["key"]
        assert c["refresh_hours"] > 0 and c["limits"]["pages"] > 0 and c["limits"]["items"] > 0
        caps = c["capabilities"]
        assert caps["read"] is True
        assert (caps["restrict"], caps["pause"], caps["release"], caps["dispose"]) == (False, False, False, False), c["key"]
        assert caps["verify"] is (c["key"] in ("scheduler", "access_authority"))
        assert c["state"] == "not_enrolled" and c["last_run"] is None and c["offers"] == ["enroll"]
        assert "simulated" in c["where"].lower()
    assert only(c for c in page["connectors"] if c["key"] == "scheduler")["authority"] == "Scheduler"
    assert only(c for c in page["connectors"] if c["key"] == "access_authority")["authority"] == "Resource owner"
    # No named customer integration exists, and the page says what one would need.
    assert page["named_integrations"] == [] and "separate permission" in page["permission_note"]
    assert "simulated" in page["simulation"].lower() and page["tasks"] == []
    assert len(events(e, e.ws)) == before                                  # reading the catalog records nothing
    # A sample sign-in reads the same catalog and is offered nothing.
    seen = catalog(e, "acct-tech")
    assert [c["key"] for c in seen["connectors"]] == KEYS and seen["can_manage"] is False
    assert all(c["offers"] == [] for c in seen["connectors"])


def test_dg07_enrolling_needs_essentials_and_a_technician_and_no_caller_names_a_server_a_url_or_a_path(w):  # noqa: F811
    w.ws = create(w)
    assert err(enroll(w, "registry_api")) == (403, "plan_required")            # Free keeps one manual source
    page = catalog(w)
    assert page["plan_note"] and all(c["offers"] == [] for c in page["connectors"])
    plan(w, w.ws, "Essentials")
    accounts.grant(w.store, w.ws, REV, "reviewer", actor="fixture", now=w.clock())
    assert err(enroll(w, "registry_api", REV)) == (403, "forbidden")
    assert err(enroll(w, "registry_api", "acct-tech")) == (403, "forbidden")   # a sample sign-in writes nothing
    assert err(enroll(w, "no_such_connector")) == (404, "not_found")
    for extra in ({"url": "https://example.invalid/api"}, {"server": "release-archive"}, {"path": "/etc/hosts"},
                  {"resource": "inventory://deployments"}, {"command": "run"}, {"token": "abc"}):
        assert err(enroll(w, "registry_api", **extra))[0] == 400, extra
    assert events(w, w.ws, "connector_enrolled") == []

    made = ok(enroll(w, "registry_api"))
    mine = only(c for c in made["connectors"] if c["key"] == "registry_api")
    assert (mine["state"], mine["enrolled_by"], mine["due"]) == ("enrolled", OP, "never_run")
    assert mine["offers"] == ["collect", "disconnect"]
    ok(enroll(w, "registry_api"))                                              # asked twice: one record
    assert len(events(w, w.ws, "connector_enrolled")) == 1
    # Collecting before anything is enrolled, or from a connector that is not, is refused.
    assert err(collect(w, "scheduler")) == (409, "not_enrolled")


# --- collection, contracts and completeness (S01) -----------------------------------------------------------------

def test_dg07_s01_pages_are_followed_to_the_end_and_a_missing_page_keeps_the_last_good_state(e):
    ok(enroll(e, "registry_api"))
    script(e, "registry_api", frame(REGISTRY), frame(REGISTRY, 60, missing=[2]), frame(REGISTRY, 120))
    first = ok(collect(e, "registry_api"))["run"]
    assert (first["complete"], first["pages_received"], first["pages_expected"], first["items_received"]) == (True, 2, 2, 3)
    assert set(agents(e)) == {"R-1", "R-2", "R-3"} and tasks(e) == []
    good = connector(e, "registry_api")
    assert good["due"] == "current" and good["last_complete_at"]

    at(e, 60)
    second = ok(collect(e, "registry_api"))["run"]
    assert (second["complete"], second["pages_received"], second["pages_expected"]) == (False, 1, 2)
    assert "page_missing" in second["reasons"]
    now = connector(e, "registry_api")
    assert now["last_complete_at"] == good["last_complete_at"] and now["last_run"]["complete"] is False
    assert set(agents(e)) == {"R-1", "R-2", "R-3"}                             # the page that did not arrive clears nothing
    task = only(tasks(e))
    assert (task["connector"], task["reason"]) == ("registry_api", "page_missing")
    assert "not" in task["detail"] and task["next_step"] and task["who"]
    # Asked again while the page is still missing: the same task, not a second one, and nothing new in the register.
    ok(collect(e, "registry_api"))
    assert len(tasks(e)) == 1 and set(agents(e)) == {"R-1", "R-2", "R-3"}
    # Today carries the task, so it is not something a person has to go looking for.
    assert [n["title"] for n in today(e)["source_tasks"]] == [task["title"]]

    # A later read starts again from the first page, and a complete one closes the task.
    at(e, 120)
    third = ok(collect(e, "registry_api"))["run"]
    assert (third["complete"], third["pages_received"]) == (True, 2) and third["started_from"] == "the first page"
    assert tasks(e) == [] and today(e)["source_tasks"] == []


def test_dg07_a_collection_keeps_only_what_the_contract_names_and_refuses_the_rest_whole(e):
    ok(enroll(e, "registry_api"))
    script(e, "registry_api", frame([[
        system("R-1", "Quote helper"),
        {**system("R-2", "Claims triage"), "instructions": MARKER},                 # a field the contract does not name
        {**system("R-3", "Renewal drafter"), "purpose": "password=" + MARKER},      # something that looks like a secret
        "not an object"]]))
    run = ok(collect(e, "registry_api"))["run"]
    assert (run["items_received"], run["items_rejected"], run["complete"]) == (4, 3, False)
    assert "item_rejected" in run["reasons"] and set(agents(e)) == {"R-1"}
    assert MARKER not in kept(e)                                               # a refused item's content is not kept
    assert MARKER not in json.dumps(catalog(e)) and MARKER not in json.dumps(read(e, "/v1/agents"))
    assert only(tasks(e))["reason"] == "item_rejected"


# --- source changes (S08) -----------------------------------------------------------------------------------------

def test_dg07_s08_a_removed_entitlement_and_a_stale_or_repeated_cursor_raise_a_task_and_delete_nothing(e):
    ok(enroll(e, "registry_api"))
    script(e, "registry_api", frame(REGISTRY), frame(REGISTRY, 60, fault="denied"),
           frame(REGISTRY, 120, fault="stale_cursor"), frame(REGISTRY, 180, fault="repeat_cursor"))
    ok(collect(e, "registry_api"))

    def register() -> dict:
        """What the register says of each system, apart from which read last mentioned it."""
        return {k: (a["id"], a["display_name"], a["lifecycle"], a["declared_lifecycle"], a["deployment_counts"])
                for k, a in agents(e).items()}
    before, good = register(), connector(e, "registry_api")["last_complete_at"]

    # A repeated cursor hands the first page over twice before it is caught. It is still one page of the listing.
    for minutes, reason, received in ((60, "access_denied", 0), (120, "cursor_stale", 1), (180, "cursor_repeated", 2)):
        at(e, minutes)
        run = ok(collect(e, "registry_api"))["run"]
        assert run["complete"] is False and reason in run["reasons"], reason
        assert run["pages_received"] == received, reason
        task = only(tasks(e))
        assert task["reason"] == reason and task["since"]
        assert "deleted" in task["detail"] or "gone" in task["detail"]          # it says what it does not mean
        # Nothing the source listed before is called gone, and the last complete read keeps its own date.
        assert register() == before and len(before) == 3
        assert connector(e, "registry_api")["last_complete_at"] == good
        assert {a["declared_lifecycle"] for a in agents(e).values()} == {"active"}
    assert read(e, "/v1/sources/coverage")["complete"] is False
    assert [ev.kind for ev in events(e, e.ws) if "delet" in ev.kind or "removed" in ev.kind] == []


def test_dg07_s08_a_changed_mcp_listing_raises_a_task_until_it_is_approved_and_no_tool_is_called(e):
    ok(enroll(e, "mcp_inventory"))
    items = [system("M-1", "Release summarizer"), system("M-2", "Changelog drafter")]
    script(e, "mcp_inventory",
           frame([items], tools=["lookup_release", "list_releases"]),
           frame([items[:1]], 60, tools=["lookup_release", "list_releases", "delete_release"]))
    first = ok(collect(e, "mcp_inventory"))
    assert first["run"]["complete"] is True and set(agents(e)) == {"M-1", "M-2"}
    seen = connector(e, "mcp_inventory")["schema"]
    assert seen["approved"] == seen["seen"] and seen["approved"].startswith("sha256:")
    assert first["run"]["tools_called"] == 0 and first["run"]["resources_read"] == 1

    at(e, 60)
    second = ok(collect(e, "mcp_inventory"))
    assert second["run"]["complete"] is False and "schema_changed" in second["run"]["reasons"]
    assert second["run"]["tools_called"] == 0
    now = connector(e, "mcp_inventory")["schema"]
    assert now["approved"] == seen["approved"] and now["seen"] != now["approved"]
    task = only(tasks(e))
    assert task["reason"] == "schema_changed" and now["seen"] in task["next_step"]
    # The changed listing dropped M-2. An unapproved listing bounds nothing, so M-2 is not called missing.
    assert set(agents(e)) == {"M-1", "M-2"}
    assert agents(e)["M-2"]["deployment_counts"]["not_observed"] == 0

    # Approving somebody else's digest, or one that was never seen, is refused. Approving the one seen clears it.
    assert err(enroll(e, "mcp_inventory", approve_schema="sha256:" + "0" * 64)) == (409, "stale_revision")
    ok(enroll(e, "mcp_inventory", approve_schema=now["seen"]))
    third = ok(collect(e, "mcp_inventory"))
    assert third["run"]["complete"] is True and tasks(e) == []
    assert connector(e, "mcp_inventory")["schema"]["approved"] == now["seen"]


def test_dg07_a_complete_read_that_no_longer_lists_a_system_says_not_observed_and_never_deleted(e):
    ok(enroll(e, "registry_api"))
    listed = [[system("R-1", "Quote helper", deployment={"id": "D-1", "state": "running"}),
               system("R-2", "Claims triage", deployment={"id": "D-2", "state": "running"})]]
    script(e, "registry_api", frame(listed), frame([listed[0][:1]], 60))
    ok(collect(e, "registry_api"))
    at(e, 60)
    assert ok(collect(e, "registry_api"))["run"]["complete"] is True
    assert set(agents(e)) == {"R-1", "R-2"}                                    # still in the register
    gone = agents(e)["R-2"]
    assert gone["declared_lifecycle"] == "active" and gone["deployment_counts"]["not_observed"] == 1
    assert agents(e)["R-1"]["deployment_counts"] == {"observed": 1, "not_observed": 0, "unknown": 0, "disputed": 0}
    assert "deleted" not in json.dumps(gone).lower()
    assert tasks(e) == []                                                      # a complete read is not a fault


# --- the pair: a scheduler and an independent access authority ----------------------------------------------------

def test_dg07_a_scheduler_and_an_independent_access_authority_verify_a_quarantine_with_no_file_for_their_checks(p):
    case_id = q_opened(p, "q1", review_on=None)
    at(p, 120)
    paired(p)
    others(p, case_id)
    view = q_case(p, case_id)
    start, identity = check(view, "start"), check(view, "identity")
    assert (start["authority"], identity["authority"], identity["change_source"]) == (
        "Scheduler", "Resource owner", "Identity provider")
    assert start["state"] != "verified" and identity["state"] != "verified"
    assert "collect" in view["offers"]

    got = ok(q_collect(p, case_id))
    assert got["accepted"] == 2 and got["rejected"] == []
    assert [(f["connector"], f["rows"], f["run"]["complete"]) for f in got["from"]] == [
        ("scheduler", 1, True), ("access_authority", 1, True)]
    after = got["case"]
    assert check(after, "start")["state"] == "verified" and check(after, "identity")["state"] == "verified"
    assert after["assurance"] == "verified_in_scope"
    # Each reading says how it arrived, and a connector's reading is a state the source reported, never a change.
    mine = [r for r in after["readings"] if r.get("via")]
    assert sorted((r["via"], r["source"], r["kind"]) for r in mine) == [
        ("connector:access_authority", "Resource owner", "state"), ("connector:scheduler", "Scheduler", "state")]
    assert all(r.get("via") is None for r in after["readings"] if r not in mine)       # the rest came from a file
    # Asked again with nothing new at the source: nothing is added.
    again = ok(q_collect(p, case_id))
    assert again["status"] == "replayed" and len(again["case"]["readings"]) == len(after["readings"])


def test_dg07_the_issuers_own_word_is_not_the_access_authority_and_a_contrary_reading_counts_against(p):
    case_id = q_opened(p, "q1", review_on=None)
    at(p, 120)
    for key in ("scheduler", "access_authority"):
        ok(enroll(p, key))
    script(p, "scheduler", frame([[{"kind": "schedule", "id": "SCH-2291", "asset": "A-1", "state": "paused",
                                    "observed_at": t(120)}]], 120))
    script(p, "access_authority", frame([[]], 120))                            # the authority lists nothing for it yet
    others(p, case_id)                                                         # includes the issuer's change record
    first = ok(q_collect(p, case_id))
    assert [(f["connector"], f["rows"]) for f in first["from"]] == [("scheduler", 1), ("access_authority", 0)]
    held = first["case"]
    assert check(held, "start")["state"] == "verified"
    assert check(held, "identity")["state"] != "verified" and held["assurance"] != "verified_in_scope"

    # The authority now reports the access still present. That is a reading against, not a missing one.
    at(p, 130)
    script(p, "access_authority", frame([[{"kind": "access", "id": "AX-5512", "asset": "A-1",
                                           "principal": "Finance Automation", "state": "present",
                                           "observed_at": t(130), "covers_through": t(130)}]], 130))
    bad = ok(q_collect(p, case_id))["case"]
    still = check(bad, "identity")
    assert still["state"] == "open" and still["reason"] == "Resource owner reports present"
    assert bad["assurance"] != "verified_in_scope" and any("reports present" in b for b in bad["blockers"])

    # A read-only adapter never reports a change it did not make, and an item for another asset joins nothing.
    script(p, "access_authority", frame([[
        {"kind": "change", "id": "CH-1", "asset": "A-1", "principal": "Finance Automation",
         "state": "issuance stopped", "observed_at": t(131)},
        {"kind": "access", "id": "AX-9", "asset": "A-404", "principal": "Finance Automation", "state": "contained",
         "observed_at": t(131), "covers_through": t(131)}]], 131))
    at(p, 131)
    last = ok(q_collect(p, case_id))
    access = only(f for f in last["from"] if f["connector"] == "access_authority")
    assert access["rows"] == 0 and access["run"]["items_rejected"] == 1 and access["unmatched"] == 1
    assert check(last["case"], "identity")["state"] == check(bad, "identity")["state"]


def test_dg07_the_same_pair_reads_a_retirement_and_collection_needs_an_enrolled_connector(p):
    made = ok(r_draft(p))
    ok(approve(p, made["id"]))
    path = f"/v1/retirements/{made['id']}/collection"
    assert err(send(p, path, {})) == (409, "not_enrolled")
    at(p, 120)
    paired(p, schedule="removed", access="detached")
    view = r_case(p, made["id"])
    identity = only(c for c in view["checks"] if c["key"] == "identity")
    ok(r_receipts(p, made["id"], [{"control": identity["ref"], "source": identity["change_source"], "kind": "change",
                                   "result": "issuance stopped", "occurred_at": t(120 - identity["residual_minutes"] - 5)}]))
    got = ok(send(p, path, {}))
    assert got["accepted"] == 2 and [f["connector"] for f in got["from"]] == ["scheduler", "access_authority"]
    states = {c["key"]: c["state"] for c in got["case"]["checks"]}
    assert states["start"] == "verified" and states["identity"] == "verified"
    assert got["case"]["decision"] != "retired"                                # the other checks still need their own
    # Who may ask, and where.
    assert err(send(p, path, {}, REV)) == (403, "forbidden")
    assert err(send(p, path, {"rows": []}))[0] == 400                           # a caller supplies nothing to it
    # How a reading arrived is the service's to say. A file cannot claim it came from a connector.
    forged = {"control": identity["ref"], "source": "Resource owner", "result": "detached", "occurred_at": t(120)}
    assert err(r_receipts(p, made["id"], [{**forged, "via": "connector:access_authority"}]))[0] == 400
    assert err(send(p, f"/v1/retirements/{made['id']}/readings", {"collected_at": t(120), "rows": [forged],
                                                                 "via": "connector:access_authority"}))[0] == 400
    other = create(p, OP2, "Elsewhere")
    assert err(send(p, path, {}, OP2, workspace=other)) == (403, "plan_required")      # the plan is asked first
    plan(p, other, "Professional")
    assert err(send(p, path, {}, OP2, workspace=other)) == (404, "not_found")
    assert err(send(p, path, {}, "acct-tech")) == (403, "forbidden")


def test_dg07_disconnecting_stops_collection_marks_history_stale_keeps_every_record_and_lifts_nothing(p):
    case_id = q_opened(p, "q1", review_on=None)
    at(p, 120)
    paired(p)
    others(p, case_id)
    verified = ok(q_collect(p, case_id))["case"]
    assert verified["assurance"] == "verified_in_scope"
    kept = len(verified["readings"])

    page = ok(disconnect(p, "scheduler"))
    gone = only(c for c in page["connectors"] if c["key"] == "scheduler")
    assert (gone["state"], gone["due"], gone["offers"]) == ("disconnected", "stopped", ["enroll"])
    assert gone["last_run"] is not None and gone["disconnected_at"] and "stale" in gone["history"]
    assert err(collect(p, "scheduler")) == (409, "disconnected")
    # The case keeps its readings and its state. Nothing was released, and nothing is read as deleted.
    after = q_case(p, case_id)
    assert len(after["readings"]) == kept and after["state"] == verified["state"]
    assert after["operating_state"] == verified["operating_state"]
    assert events(p, p.ws, "quarantine_released") == [] and events(p, p.ws, "quarantine_closed") == []
    assert set(agents(p)) >= {"A-1", "A-2"}
    # A later collection for the case reads only what is still connected, and says so.
    at(p, 125)
    later = ok(q_collect(p, case_id))
    assert [f["connector"] for f in later["from"]] == ["access_authority"]
    assert only(later["not_connected"])["connector"] == "scheduler"
    ok(disconnect(p, "scheduler"))                                             # asked twice: one record
    assert len(events(p, p.ws, "connector_disconnected")) == 1


def test_dg07_a_downgrade_freezes_new_collection_and_keeps_what_was_collected(e):
    ok(enroll(e, "registry_api"))
    script(e, "registry_api", frame(REGISTRY))
    ok(collect(e, "registry_api"))
    plan(e, e.ws, "Free")
    assert err(collect(e, "registry_api")) == (403, "plan_required")
    assert err(enroll(e, "scheduler")) == (403, "plan_required")
    mine = connector(e, "registry_api")
    assert mine["state"] == "enrolled" and mine["last_run"]["complete"] is True and mine["offers"] == ["disconnect"]
    assert set(agents(e)) == {"R-1", "R-2", "R-3"} and catalog(e)["plan_note"]
    assert ok(disconnect(e, "registry_api"))                                   # leaving is never behind a plan


# --- workload, kept apart ----------------------------------------------------------------------------------------

def test_dg07_connector_workload_is_metered_in_units_and_holds_no_price(e):
    for key in ("registry_api", "mcp_inventory"):
        ok(enroll(e, key))
    script(e, "registry_api", frame(REGISTRY), frame(REGISTRY, 60, missing=[2]))
    script(e, "mcp_inventory", frame([[system("M-1", "Release summarizer")]], tools=["lookup_release"]))
    ok(collect(e, "registry_api"))
    ok(collect(e, "mcp_inventory"))
    at(e, 60)
    ok(collect(e, "registry_api"))
    before = len(events(e, e.ws))
    page = read(e, "/v1/telemetry/workload")
    rows = {r["key"]: r for r in page["connectors"]}
    assert set(rows) == {"registry_api", "mcp_inventory"}
    api = rows["registry_api"]
    assert (api["runs"], api["complete_runs"], api["pages"], api["items_read"], api["items_kept"]) == (2, 1, 3, 5, 5)
    assert api["requests"] == 4 and api["bytes_read"] > 0                       # the page that failed was still asked for
    assert rows["mcp_inventory"]["runs"] == 1 and rows["mcp_inventory"]["items_read"] == 1
    assert page["totals"]["runs"] == 3 and page["totals"]["bytes_read"] == api["bytes_read"] + rows["mcp_inventory"]["bytes_read"]
    assert "internal" in page["says"] and page["events_stored"] >= before
    text = json.dumps(page).lower()
    assert not re.search(r"\$|usd|price|cost per|invoice|charge", text)
    assert len(events(e, e.ws)) == before                                      # reading it records nothing
    assert send(e, "/v1/telemetry/workload", {}).status_code in (404, 405)


# --- endpoint signals (S10, and the kit's contract fixtures) -----------------------------------------------------

def _event(kind: str, **extra) -> dict:
    return {"kind": kind, "trusted": True, "tenant": "demo", "scope": "synthetic", **extra}


def _response(**extra) -> dict:
    return _event("response", **{"final": True, "success": True, "tokens": 4, "logical_id": "x", **extra})


KIT_CASES = [
    ([_event("inventory"), _event("launch")], ["present", "running"], 0),
    ([_event("sdk_dependency"), _event("ci_callsite")], ["present", "potential"], 0),
    ([_event("config"), _event("discovery")], ["configured", "discovery"], 0),
    ([_event("tool_call"), _event("tool_success")], ["tool_attempt", "tool_completed"], 0),
    ([_event("provider_attempt"), _event("blocked")], ["attempt", "blocked"], 0),
    ([_event("explicit_prompt")], ["interaction"], 0),
    ([_response(final=False), _response(tokens=0), _response(success=False)], ["unresolved"], 0),
    ([_response(trusted=False)], ["unverified"], 0),
    ([_response(logical_id=None)], ["unresolved"], 0),
    ([_response(), _response(), _response(tenant="other")], ["generation"], 2),
    ([_response(scope="local"), _response(scope="cloud")], ["generation"], 2),
    ([_event("unknown_version")], ["unknown"], 0),
]


def test_dg07_signals_reduce_exactly_as_the_kits_twelve_contract_cases():
    assert len(KIT_CASES) == 12
    for given, labels, count in KIT_CASES:
        assert signals.reduce(given) == (labels, count), given
    # Things a count must never be built from.
    assert signals.reduce([_response(tokens=True)]) == (["unresolved"], 0)        # a boolean is not a count
    assert signals.reduce([_response(tokens=4.0)]) == (["unresolved"], 0)
    assert signals.reduce([_response(tenant=None)]) == (["unresolved"], 0)
    assert signals.reduce([]) == ([], 0)


def signal(event_id: str, kind: str, **more) -> dict:
    return {"kind": "signal", "id": event_id, "producer": "managed-edr-export", "signal": kind,
            "catalog": "ide-assistant", "bucket": t(-60), **more}


def test_dg07_s10_installed_running_attempted_and_completed_are_separate_facts_with_their_own_denominators(e):
    ok(enroll(e, "endpoint_signals"))
    script(e, "endpoint_signals", frame([[
        # An IDE with an assistant extension, opened on a covered device. No request was ever submitted.
        signal("EV-1", "inventory", device="dev-01"), signal("EV-2", "launch", device="dev-01"),
        signal("EV-3", "inventory", device="dev-02"),
        # A script that imports an SDK: present and possibly used. A scheduled job with approved telemetry: used.
        signal("EV-4", "sdk_dependency", catalog="invoice-script", workload="wl-invoices", team="Finance operations"),
        signal("EV-5", "response", catalog="nightly-summary", workload="wl-nightly", producer="runtime-telemetry",
               scope="cloud", logical_id="op-1", final=True, success=True, count=212),
        signal("EV-6", "response", catalog="nightly-summary", workload="wl-nightly", producer="runtime-telemetry",
               scope="cloud", logical_id="op-1", final=True, success=True, count=212),      # the same call, sent twice
        signal("EV-7", "response", catalog="nightly-summary", workload="wl-nightly", producer="runtime-telemetry",
               scope="cloud", logical_id="op-2", final=False, success=True, count=9),       # a chunk, not a result
        signal("EV-8", "discovery", catalog="release-tools", workload="wl-nightly"),
        # A producer nobody approved, and two items the contract refuses whole.
        signal("EV-9", "response", catalog="chat-app", device="dev-03", producer="unknown-agent", scope="local",
               logical_id="z", final=True, success=True, count=50),
        {**signal("EV-10", "launch", device="dev-04"), "prompt": MARKER},
        {**signal("EV-11", "launch", device="dev-04"), "trusted": True}]]))
    run = ok(collect(e, "endpoint_signals"))["run"]
    assert (run["items_received"], run["items_rejected"]) == (11, 2)

    page = read(e, "/v1/ai-use/signals")
    rows = {r["catalog"]: r for r in page["rows"]}
    ide = rows["ide-assistant"]
    assert ide["labels"] == ["present", "running"] and ide["completed_generations"] == 0 and ide["devices"] == 2
    assert rows["invoice-script"]["labels"] == ["present"] and rows["invoice-script"]["completed_generations"] == 0
    nightly = rows["nightly-summary"]
    assert nightly["labels"] == ["generation", "unresolved"] and nightly["completed_generations"] == 1
    assert rows["release-tools"]["labels"] == ["discovery"] and rows["release-tools"]["completed_generations"] == 0
    assert rows["chat-app"]["labels"] == ["unverified"] and rows["chat-app"]["completed_generations"] == 0
    for r in page["rows"]:
        assert r["last_observed"] and r["says"] and r["confirmed_agent"] is False
    # Potential use, observed use and a confirmed agent are three things. A signal is never the third.
    assert {c: r["standing"] for c, r in rows.items()} == {
        "ide-assistant": "potential_use", "invoice-script": "potential_use", "release-tools": "potential_use",
        "nightly-summary": "observed_use", "chat-app": "not_counted"}
    assert rows["invoice-script"]["accountable_team"] == "Finance operations" and ide["accountable_team"] is None
    assert "confirmed agent" in page["statement"]
    # Separate denominators, and no device is called clean because it did not report.
    cover = page["coverage"]
    assert (cover["devices_with_fresh_inventory"], cover["devices_with_fresh_launch_feed"],
            cover["workloads_with_response_telemetry"]) == (2, 1, 1)
    assert cover["managed_devices"] is None and "unknown" in page["statement"]
    assert (page["unverified"], page["rejected"]) == (1, 2)
    assert MARKER not in kept(e) and MARKER not in json.dumps(page)
    # Not one of these is an agent, and none is a violation.
    assert agents(e) == {} and today(e)["needs_decision"] == []


# --- an MSP's two clients (S07) ----------------------------------------------------------------------------------

def test_dg07_s07_two_memberships_choose_one_workspace_and_a_same_named_channel_elsewhere_receives_nothing(p):
    from test_dg02c import LEGAL, hold, matter, notices, routes, sinks, trial

    theirs = create(p, OP2, "Second client")
    plan(p, theirs, "Professional")
    accounts.grant(p.store, theirs, OP, "technician", actor="fixture", now=p.clock())
    accounts.grant(p.store, p.ws, LEGAL, "legal", actor="fixture", now=p.clock())
    # One technician, two clients: every call has to say which, and neither answer leaks into the other.
    assert status(p, "/v1/connectors", OP) == (400, "workspace_required")
    assert err(send(p, "/v1/notifications/dispatch", {}, OP)) == (400, "workspace_required")
    same = "C07ITALERTS"                                                       # the same channel name at both clients
    a = {"service": "slack", "workspace_ref": "T04CLIENTA", "conversation_ref": same}
    b = {"service": "slack", "workspace_ref": "T04CLIENTB", "conversation_ref": same}

    def save(route: dict, workspace: str):
        current = read(p, "/v1/notifications/routes", OP, workspace)
        body = {"expected_revision": current["revision"], **{f"primary_{k}": v for k, v in route.items()}}
        ok(send(p, "/v1/notifications/routes", body, OP, workspace=workspace))
        ok(send(p, "/v1/notifications/routes/test", {"route": "primary"}, OP, workspace=workspace))
    save(a, p.ws)
    save(b, theirs)
    received = sinks(p)["slack"].received
    start = len(received)

    opened = ok(send(p, "/v1/matters", {"title": "Supplier dispute 2026-044 (synthetic)"}, LEGAL))
    ok(send(p, f"/v1/matters/{opened['id']}/holds", {"asset_id": p.a1, "items": ["Assistant memory"], "custodians": [
        {"source": "Storage", "custodian": "Records team"}]}, LEGAL))
    ok(send(p, "/v1/notifications/dispatch", {}, OP, workspace=p.ws))
    ok(send(p, "/v1/notifications/dispatch", {}, OP, workspace=theirs))
    new = received[start:]
    assert new and {m["workspace_ref"] for m in new} == {"T04CLIENTA"}          # the other client's channel got nothing
    assert read(p, "/v1/notifications/deliveries", OP, theirs)["notices"] == []
    assert [n for n in read(p, "/v1/notifications/deliveries", OP, p.ws)["notices"]
            if n["event"] == "preservation_restriction"]
    # Connectors are a client's own too.
    ok(send(p, "/v1/connectors/scheduler/enrollment", {}, OP, workspace=p.ws))
    assert only(c for c in read(p, "/v1/connectors", OP, theirs)["connectors"] if c["key"] == "scheduler")["state"] == "not_enrolled"


# --- across the slice ---------------------------------------------------------------------------------------------

def test_dg07_no_mcp_tool_reaches_a_connector_and_the_new_writes_are_this_workspaces_own(p):
    names = {op.name for op in OPERATIONS}
    new = {"connectors_list", "connector_enroll", "connector_collect", "connector_disconnect", "quarantine_collect",
           "retirement_collect", "workload_telemetry", "ai_signals", "pilot_checklist"}
    assert new <= names and not (new & set(MCP_TOOLS))
    assert len(MCP_TOOLS) == 31 and not [n for n in MCP_TOOLS if "connector" in n or "collect" in n]
    assert sorted(op.path for op in OPERATIONS if op.method == "POST" and op.name in new) == sorted(CONNECTOR_WRITES)
    listed, results = mcp(p, OP, [("connector_enroll", {"key": "scheduler"}), ("connector_collect", {"key": "scheduler"})])
    assert not (new & set(listed)) and all(r.isError for r in results)
    assert events(p, p.ws, "connector_enrolled") == []
    # Another workspace sees its own catalog and none of this one's enrollments, runs or tasks.
    ok(enroll(p, "registry_api"))
    script(p, "registry_api", frame(REGISTRY, missing=[2]))
    ok(collect(p, "registry_api"))
    other = create(p, OP2, "Elsewhere")
    theirs = read(p, "/v1/connectors", OP2, other)
    assert all(c["state"] == "not_enrolled" and c["last_run"] is None for c in theirs["connectors"]) and theirs["tasks"] == []
    assert read(p, "/v1/telemetry/workload", OP2, other)["connectors"] == []
    # A script set for one workspace answers no other.
    plan(p, other, "Essentials")
    ok(send(p, "/v1/connectors/registry_api/enrollment", {}, OP2, workspace=other))
    run = ok(send(p, "/v1/connectors/registry_api/collections", {}, OP2, workspace=other))["run"]
    assert run["complete"] is False and "source_unreachable" in run["reasons"]
    assert read(p, "/v1/agents", OP2, other)["agents"] == []
    # Every sample sign-in is refused every one of the writes.
    for path in CONNECTOR_WRITES:
        sample = {"Authorization": "Bearer local-fixture-acct-tech"}
        assert p.client.post(no_connector(path), json={}, headers=sample).status_code == 403, path


def test_dg07_the_pilot_checklist_states_fixture_facts_and_enables_no_named_integration(p):
    before = read(p, "/v1/pilot-checklist")
    items = {i["key"]: i for i in before["items"]}
    assert {"connectors_enrolled", "complete_reads", "no_open_source_task", "scheduler_and_access_authority",
            "independent_reviewer", "named_integration"} <= set(items)
    assert items["connectors_enrolled"]["met"] is False and items["scheduler_and_access_authority"]["met"] is False
    assert items["independent_reviewer"]["met"] is True                        # the reviewer of DG-03
    assert items["named_integration"]["met"] is False and "separate permission" in items["named_integration"]["detail"]
    assert "not a readiness decision" in before["statement"] and before["named_integrations"] == []

    case_id = q_opened(p, "q1", review_on=None)
    at(p, 120)
    paired(p)
    others(p, case_id)
    ok(q_collect(p, case_id))
    after = {i["key"]: i for i in read(p, "/v1/pilot-checklist")["items"]}
    assert after["connectors_enrolled"]["met"] and after["complete_reads"]["met"]
    assert after["scheduler_and_access_authority"]["met"] and after["no_open_source_task"]["met"]
    assert after["named_integration"]["met"] is False                          # nothing in this build can change that
    assert not re.search(r"ready for (a )?pilot|pilot[- ]ready|production[- ]ready", json.dumps(after).lower())


def test_dg07_enrollment_the_approved_listing_runs_and_tasks_survive_a_restart(tmp_path, monkeypatch):
    def start(clock=None):
        world = _demo(tmp_path, monkeypatch)
        world.clock = world.service.clock = clock or FixedClock(NOW)
        return world

    first = start()
    first.ws = create(first)
    plan(first, first.ws, "Essentials")
    for key in ("registry_api", "mcp_inventory"):
        ok(enroll(first, key))
    script(first, "registry_api", frame(REGISTRY, missing=[2]))
    script(first, "mcp_inventory", frame([[system("M-1", "Release summarizer")]], tools=["lookup_release"]))
    ok(collect(first, "registry_api"))
    ok(collect(first, "mcp_inventory"))
    before = catalog(first)

    second = start(first.clock)                                                # a new process on the same file
    second.ws = first.ws
    after = catalog(second)
    assert after == before and only(after["tasks"])["reason"] == "page_missing"
    assert only(c for c in after["connectors"] if c["key"] == "mcp_inventory")["schema"]["approved"].startswith("sha256:")
    assert read(second, "/v1/telemetry/workload") == read(first, "/v1/telemetry/workload")
    # The scripted source is part of the workspace's own file too, so the next read answers the same way.
    assert ok(collect(second, "registry_api"))["run"]["reasons"] == ["page_missing"]


# --- the README walkthrough, on the sample files ------------------------------------------------------------------

def test_dg07_the_scripted_sources_on_disk_are_the_generated_ones():
    generated = fx.source_scripts()
    assert {path.name for path in SAMPLES.glob("source-*.json")} == set(generated)
    for name, body in generated.items():
        assert json.loads((SAMPLES / name).read_text(encoding="utf-8")) == body, name
        assert body["spec"] == cx.SOURCE_SPEC and body["connector"] in KEYS


def test_dg07_the_readme_walkthrough_reads_a_quarantine_from_the_pair_and_the_local_command_loads_a_source(
        tmp_path, monkeypatch):
    world = _demo(tmp_path, monkeypatch)
    world.clock = world.service.clock = FixedClock(NOW)
    world.ws = create(world)
    plan(world, world.ws, "Professional")
    accounts.grant(world.store, world.ws, REV, "reviewer", actor="fixture", now=world.clock())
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
        ok(send(world, "/v1/imports", {"source": source, "format": layout, "collected_at": when, "rows": rows}))
    world.a1, world.ana = asset_id(world, "A-1"), person_id(world, "P-1")
    contract(world, world.a1, starts="schedule", runs_as="Finance Automation", verifier_id=person_id(world, "P-3"))
    case_id = q_opened(world, "q1", review_on=None)

    # The local command is the only way a scripted source is set. It connects nothing and reads nothing.
    for key, name in (("scheduler", "source-scheduler.json"), ("access_authority", "source-access-authority.json")):
        assert admin.main(["source", world.ws, key, str(SAMPLES / name)]) == 0
    assert admin.main(["source", world.ws, "scheduler", str(SAMPLES / "workspace-4-staff-roster.csv")]) == 1
    assert admin.main(["source", world.ws, "no_such", str(SAMPLES / "source-scheduler.json")]) == 1
    assert admin.main(["source", world.ws, "scheduler", str(SAMPLES / "source-registry.json")]) == 1  # another's script
    assert events(world, world.ws, "connector_enrolled") == [] and events(world, world.ws, "connector_run") == []
    for key in ("scheduler", "access_authority"):
        ok(enroll(world, key))

    # 14:00. The scheduler reports the schedule paused. The resource owner's system still lists the access.
    first = ok(q_collect(world, case_id))["case"]
    assert first["headline"] == "Partly out of service · 1 of 7 confirmed"
    assert check(first, "identity")["reason"] == "Resource owner reports present"
    collected, rows = from_file("workspace-10-quarantine-readings-1.csv")
    assert ok(q_readings(world, case_id, rows, collected=collected))["rejected"] == []
    assert q_case(world, case_id)["headline"] == "Partly out of service · 5 of 7 confirmed"

    # 15:10, after a restart. Nothing was confirmed by the time passing. The authority now reports past the bound.
    at(world, 70)
    assert q_case(world, case_id)["headline"] == "Partly out of service · 5 of 7 confirmed"
    second = ok(q_collect(world, case_id))
    assert check(second["case"], "identity")["state"] == "verified"
    assert second["case"]["headline"] == "Partly out of service · 6 of 7 confirmed"
    collected, rows = from_file("workspace-11-quarantine-readings-2.csv")
    assert ok(q_readings(world, case_id, rows, collected=collected))["rejected"] == []
    done = q_case(world, case_id)
    assert done["headline"].startswith("Out of service · confirmed for the checks in its plan")
    assert {r["via"] for r in done["readings"] if r["via"]} == {"connector:scheduler", "connector:access_authority"}
    items = {i["key"]: i["met"] for i in read(world, "/v1/pilot-checklist")["items"]}
    assert items["scheduler_and_access_authority"] and not items["named_integration"]


def test_dg07_the_readme_walkthrough_reads_three_sources_and_a_day_later_two_tasks_open_and_nothing_is_gone(
        tmp_path, monkeypatch):
    world = _demo(tmp_path, monkeypatch)
    world.clock = world.service.clock = FixedClock(NOW)
    world.ws = create(world)
    plan(world, world.ws, "Essentials")
    for key, name in (("registry_api", "source-registry.json"), ("mcp_inventory", "source-mcp-inventory.json"),
                      ("endpoint_signals", "source-endpoint-signals.json")):
        assert admin.main(["source", world.ws, key, str(SAMPLES / name)]) == 0
        ok(enroll(world, key))
        assert ok(collect(world, key))["run"]["complete"] is True, key
    # Five systems: three from the registry, each with a deployment it lists, and two from the approved inventory.
    first = agents(world)
    assert sorted(first) == ["ARC-01", "ARC-02", "REG-01", "REG-02", "REG-03"]
    assert [first[k]["deployment_counts"]["observed"] for k in ("REG-01", "REG-02", "REG-03")] == [1, 1, 1]
    rows = {r["catalog"]: r for r in read(world, "/v1/ai-use/signals")["rows"]}
    assert {c: r["standing"] for c, r in rows.items()} == {
        "chat-app": "not_counted", "ide-assistant": "potential_use", "invoice-script": "potential_use",
        "nightly-summary": "observed_use", "release-tools": "potential_use"}
    assert rows["nightly-summary"]["completed_generations"] == 1          # reported twice, counted once
    work = {r["key"]: r for r in read(world, "/v1/telemetry/workload")["connectors"]}
    assert [work[k]["items_read"] for k in ("registry_api", "mcp_inventory", "endpoint_signals")] == [3, 2, 8]
    assert tasks(world) == [] and today(world)["source_tasks"] == []

    # A day later the registry's second page does not arrive, and the inventory's server lists a third tool.
    at(world, 24 * 60 + 10)
    assert ok(collect(world, "registry_api"))["run"]["reasons"] == ["page_missing"]
    changed = ok(collect(world, "mcp_inventory"))["run"]
    assert changed["reasons"] == ["schema_changed"] and changed["tools_called"] == 0
    assert [t["reason"] for t in tasks(world)] == ["page_missing", "schema_changed"]
    assert [t["reason"] for t in today(world)["source_tasks"]] == ["page_missing", "schema_changed"]
    later = agents(world)
    assert sorted(later) == sorted(first) and {a["declared_lifecycle"] for a in later.values()} == {"active"}
    # What the registry listed yesterday is unknown today. It is not gone, and it is not counted as observed.
    for key in ("REG-01", "REG-02", "REG-03"):
        assert later[key]["deployment_counts"] == {"observed": 0, "not_observed": 0, "unknown": 1, "disputed": 0}
    assert connector(world, "registry_api")["last_complete_at"] == t(0)
    # A person approves the new listing by its digest. The registry's task stays until a read reaches the end.
    seen = connector(world, "mcp_inventory")["schema"]["seen"]
    ok(enroll(world, "mcp_inventory", approve_schema=seen))
    assert ok(collect(world, "mcp_inventory"))["run"]["complete"] is True
    assert [t["reason"] for t in tasks(world)] == ["page_missing"]
    items = {i["key"]: i["met"] for i in read(world, "/v1/pilot-checklist")["items"]}
    assert items == {"connectors_enrolled": True, "complete_reads": True, "no_open_source_task": False,
                     "scheduler_and_access_authority": False, "independent_reviewer": False,
                     "named_integration": False}


# --- the console ---------------------------------------------------------------------------------------------------

def test_dg07_console_a_source_is_connected_read_and_its_task_shown_and_a_case_collects_its_readings(browser):
    seen = browser["dg07"]
    assert seen["cards"] == ["Model registry (API)", "Approved MCP inventory", "Job scheduler", "Access authority",
                             "Endpoint signal export"]
    assert seen["read_only_tags"] == 5 and seen["before"] == "Not connected"
    assert seen["after_connect"] == "Connected · never read"
    assert seen["after_read"].startswith("Incomplete · a page did not arrive")
    assert seen["task_on_sources"] and seen["task_on_today"]
    assert seen["signals_rows"] >= 2 and seen["workload_rows"] >= 2
    assert seen["case_collected"].startswith("Collected") and seen["case_verified_checks"] >= 1
    # Each reading says how it reached the case, and the service says it, not the row.
    assert sorted(seen["case_arrivals"]) == ["Read by the connector: Access authority",
                                             "Read by the connector: Job scheduler"]
    assert "Could be in use, not seen" in seen["signal_tags"] and "Observed use" in seen["signal_tags"]
    assert seen["checklist_items"] >= 6
    assert seen["dead_controls"] == [] and seen["console_errors"] == [] and seen["requests_elsewhere"] == []
    assert set(seen["writes"]) <= set(seen["allowed_writes"])
    # A sample sign-in reads the catalog and is offered nothing to press on it.
    assert seen["sample_cards"] == 5 and seen["sample_buttons"] == []
