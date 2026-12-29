"""Where the gap packages meet: one package's record read by another package's page.

Each package has tests of its own. These cover the joins between them, which no single package could test alone.
Everything is synthetic, nothing here is a legal conclusion, and nothing is sent anywhere.
"""
from __future__ import annotations

from deputyguard import accounts

from conftest import only
from test_dg02 import OP, create, ok, plan, read, register, send
from test_dg02 import w  # noqa: F401  (the fixture: seeded samples plus the local sign-ins)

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
    assert after["not_assessed"] == 'Not assessed, by choice: it is inside "Control room"'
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
