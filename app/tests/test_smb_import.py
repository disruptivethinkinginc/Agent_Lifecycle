"""Explicit import to a test workspace, and the formula-safe inventory export."""
from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient

from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn
from deputyguard.rest import create_app

from conftest import dump_database, only, seeded_world
from smbkit import dump

WEEK_1, WEEK_2 = "2026-12-21T08:10:00Z", "2026-12-28T08:10:00Z"


def auth(principal: str) -> dict:
    return {"Authorization": f"Bearer {syn.fixture_token(principal)}"}


@pytest.fixture
def lab():
    world = seeded_world()
    world.client = TestClient(create_app(world.store, world.service, imports_enabled=True))
    return world


def body(rows: list[dict], collected_at: str = WEEK_1, source: str = "devices", format: str = "device_software",
         **extra) -> dict:
    return {"source": source, "format": format, "collected_at": collected_at, "rows": rows, **extra}


def post(world, payload: dict, principal: str = "lab-tech"):
    return world.client.post("/v1/imports", json=payload, headers=auth(principal))


def lab_today(world) -> dict:
    return world.client.get("/v1/findings", headers=auth("lab-tech")).json()


def test_import_needs_its_own_permission_and_a_workspace_that_accepts_it(lab):
    payload = body(fx.device_software(False))

    assert lab.client.post("/v1/imports", json=payload).status_code == 401
    assert post(lab, payload, "acct-tech").status_code == 403          # the demo workspace is read-only
    assert post(lab, payload, "t1-operator").status_code == 403
    accepted = post(lab, payload)
    assert accepted.status_code == 200
    assert accepted.json()["source"]["label"] == "Device software inventory"


def test_identical_replay_adds_nothing(lab):
    payload = body(fx.device_software(False))
    first = post(lab, payload).json()
    before, stored = lab_today(lab), len(lab.store.observations("lab"))

    second = post(lab, payload).json()

    assert (first["status"], first["baseline"], first["complete"], first["rejected"]) == ("imported", True, True, {})
    assert first["accepted"] == first["rows"] + len({r["device_id"] for r in fx.device_software(False)})
    assert (second["status"], second["accepted"], second["run_id"]) == ("replayed", 0, first["run_id"])
    assert len(lab.store.observations("lab")) == stored
    assert lab_today(lab) == before
    # Nothing is approved in the test workspace, so all five AI products wait in one baseline review.
    assert before["needs_decision"] == [] and before["baseline_review"]["count"] == 5


def test_an_older_file_cannot_overwrite_a_newer_baseline(lab):
    in_order, reversed_order = seeded_world(), seeded_world()
    for world, order in ((in_order, (False, True)), (reversed_order, (True, False))):
        world.client = TestClient(create_app(world.store, world.service, imports_enabled=True))
        for second in order:
            assert post(world, body(fx.device_software(second), WEEK_2 if second else WEEK_1)).status_code == 200

    assert lab_today(in_order) == lab_today(reversed_order)
    new = only(lab_today(reversed_order)["needs_decision"])
    assert (new["subject"]["name"], new["supporting_records"], new["first_seen"]) == ("Perplexity", 6, WEEK_2)


@pytest.mark.parametrize("change", [
    {"tenant_id": "acct"}, {"format": "raw_file"}, {"source": "roster"}, {"source": "nowhere"},
    {"collected_at": "2031-01-01T00:00:00Z"}, {"collected_at": "last week"}, {"rows": "device_id,product"},
    {"rows": [{}] * 5001}, {"complete": "yes"},
])
def test_malformed_import_requests_are_refused_whole(lab, change):
    response = post(lab, {**body(fx.device_software(False)), **change})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert lab.store.runs("lab") == []


def test_bad_rows_are_reported_by_field_name_and_make_the_snapshot_incomplete(lab):
    canary = "CANARY-41d0c2"
    rows = [
        {"device_id": "dev-001", "product": "Claude", "publisher": "Anthropic"},
        {"device_id": "dev-002", "product": "Claude", "password": canary},        # a field that must never arrive
        {"device_id": "", "product": "ChatGPT"},                                  # no device
        {"device_id": "dev-004", "product": "ChatGPT", "comment": canary},        # an unmapped column
        {"device_id": "dev-005", "product": "Bearer " + canary * 4},              # a value that looks like a credential
    ]
    result = post(lab, body(rows)).json()

    assert (result["rows"], result["complete"]) == (5, False)
    assert sum(result["rejected"].values()) == 4
    assert "rows_quarantined" in result["reason_codes"]
    assert [(e["row"], e["fields"]) for e in result["row_errors"]] == [
        (2, ["password"]), (3, ["device_id"]), (4, ["comment"])]
    assert canary not in dump_database(lab.store)
    assert canary not in result.__repr__()
    # An incomplete snapshot is kept, but nothing may be concluded from what it did not list.
    waiting = {w["boundary"]: w["status"] for w in lab_today(lab)["waiting_for_evidence"]}
    assert waiting["Device software inventory"] == "degraded"


def test_imported_names_are_data_and_the_export_is_formula_safe(lab):
    hostile = list(csv.DictReader(io.StringIO(fx.sample_files()["untrusted-names.csv"])))
    rows = [{"device_id": r["Device ID"], "product": r["Application"], "publisher": r["Publisher"],
             "version": r["Version"], "team": r["Department"]} for r in hostile if r["Device ID"]]
    assert post(lab, body(rows)).json()["rejected"] == {}

    products = lab.client.get("/v1/products", headers=auth("lab-tech")).json()["products"]
    named = only(p for p in products if p["name"].startswith("=HYPERLINK"))
    export = lab.client.get("/v1/reports/inventory.csv", headers=auth("lab-tech"))
    cells = [cell for row in csv.reader(io.StringIO(export.text)) for cell in row]

    # The text changed nothing: no approval, no AI match, no new permission.
    assert (named["approval"]["status"], named["ai_capable"], named["match"]) == ("unreviewed", False, "unmatched")
    assert all(p["approval"]["status"] == "unreviewed" for p in products)
    assert export.status_code == 200 and export.headers["content-type"].startswith("text/csv")
    assert "attachment" in export.headers["content-disposition"]
    assert not [c for c in cells if c[:1] in ("=", "+", "-", "@", "\t", "\r")]
    assert any(c.startswith("'=HYPERLINK") for c in cells)
    assert any(c == "'+Tax" for c in cells) and any(c.startswith("'@SUM") for c in cells)


def test_the_export_states_the_same_facts_as_the_api(demo):
    client = TestClient(create_app(demo.store, demo.service, imports_enabled=True))
    export = list(csv.DictReader(io.StringIO(
        client.get("/v1/reports/inventory.csv", headers=auth("acct-tech")).text)))
    assets = {r["key"]: r for r in export if r["record_type"] == "asset"}
    products = {r["name"]: r for r in export if r["record_type"] == "product"}
    listed = demo.agents("acct-tech", limit=200)["agents"]
    api_products = dump(demo.service.workspace.products_list(demo.ctx("acct-tech")))["products"]

    assert sorted(assets) == sorted(a["key"] for a in listed)
    for agent in listed:
        row = assets[agent["key"]]
        assert (row["name"], row["approval"], row["lifecycle"], row["owner"]) == (
            agent["display_name"], agent["approval"], agent["declared_lifecycle"], agent["owners"]["business"] or "")
    assert {p["name"] for p in api_products} == set(products)
    for product in api_products:
        row = products[product["name"]]
        assert int(row["installations"]) == product["installations"]["count"]
        assert row["reported_devices"] == str(sum(r["device_count"] for r in product["reported"]) or "")
    assert assets["EXP-03"]["usage_evidence"] == "Unknown"
    assert products["Perplexity"]["approval"] == "unreviewed"
    assert client.get("/v1/reports/inventory.csv", headers=auth("t1-maker")).status_code == 200
    assert "Payroll" not in client.get("/v1/reports/inventory.csv", headers=auth("t2-operator")).text


def test_aggregate_and_roster_imports_use_the_same_door(lab):
    apps = post(lab, body(fx.application_summary(), source="apps", format="aggregate_apps")).json()
    roster = post(lab, body(fx.people(), source="roster", format="roster")).json()
    people = lab.client.get("/v1/owners", headers=auth("lab-tech")).json()["owners"]
    products = lab.client.get("/v1/products", headers=auth("lab-tech")).json()["products"]

    assert (apps["accepted"], roster["accepted"]) == (4, fx.STAFF)
    assert len(people) == fx.STAFF and lab.service.projection("lab").nodes == {}
    assert only(p for p in products if p["name"] == "Otter.ai")["installations"]["count"] == 0
    assert only(p for p in people if p["person_id"] == fx.LEAVER)["end_date"] == fx.LEAVING_ON


def test_an_import_never_touches_another_workspace(lab):
    before = {t: lab.digest(t) for t in ("acct", "t1", "t2")}
    post(lab, body(fx.device_software(True), WEEK_2))

    assert {t: lab.digest(t) for t in before} == before
    assert lab.digest("lab") != before["acct"]


def test_oversized_bodies_are_refused_before_parsing(lab):
    response = lab.client.post("/v1/imports", content=b"[" + b" " * (3 * 1024 * 1024), headers={
        **auth("lab-tech"), "Content-Type": "application/json"})

    assert response.status_code == 413
    assert lab.store.runs("lab") == []
