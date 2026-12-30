"""Iteration 3: where search, pins and saved views meet the samples and their practice copies.

A sample answers for its own pins and views, although its pages also show what a role could do. A practice copy keeps
both, to itself. Everything is synthetic and local.
"""
from __future__ import annotations

from test_dg02 import w  # noqa: F401

OFFICER = "ins-cco"


def head(key: str, **more: str) -> dict:
    return {"Authorization": f"Bearer local-fixture-{key}", **{k.replace("_", "-"): v for k, v in more.items()}}


def ok(answer) -> dict:
    assert answer.status_code == 200, (answer.status_code, answer.text)
    return answer.json()


def practice(w) -> tuple[str, dict]:  # noqa: F811
    made = ok(w.client.post("/v1/practice", json={}, headers=head(OFFICER)))
    seat = next(s["key"] for s in made["seats"] if s["role"] == "compliance")
    return made["id"], head(OFFICER, X_DeputyGuard_Workspace=made["id"], X_DeputyGuard_Playing=seat)


def test_a_sample_page_that_shows_actions_still_says_that_no_pin_or_view_is_kept_there(w):  # noqa: F811
    shown = head(OFFICER, X_DeputyGuard_Show="actions")
    pins, views = ok(w.client.get("/v1/pins", headers=shown)), ok(w.client.get("/v1/views", headers=shown))
    assert pins["can_pin"] is False and "read-only" in pins["why_not"] and "practice copy" in pins["why_not"]
    assert views["can_save"] is False and "read-only" in views["why_not"]
    assert w.client.post("/v1/pins", json={"href": "/cases"}, headers=shown).status_code == 403


def test_search_answers_a_sample_page_and_a_practice_copy_alike(w):  # noqa: F811
    _, copy = practice(w)
    asked = {"X-DeputyGuard-Search": "UWD-0981"}
    for who in (head(OFFICER), head(OFFICER, X_DeputyGuard_Show="actions"), copy):
        found = ok(w.client.get("/v1/search", headers={**who, **asked}))
        assert found["results"][0]["ref"] == "UWD-0981"
        # What somebody typed is refused in an address, whichever workspace answers.
        assert w.client.get("/v1/search?words=UWD-0981", headers=who).status_code == 400


def test_a_practice_copy_keeps_pins_and_views_and_the_sample_never_hears_of_them(w):  # noqa: F811
    sample = next(t for t in w.store.tenant_ids() if w.store.principal_by_key(OFFICER)[0].id == t)
    before = len(w.store.events(sample))
    ident, copy = practice(w)
    assert [p["href"] for p in ok(w.client.post("/v1/pins", json={"href": "/cases"}, headers=copy))["pins"]] == ["/cases"]
    ok(w.client.post("/v1/groups", json={"name": "Not assessed", "conditions": ["not_assessed"]}, headers=copy))
    assert [v["name"] for v in ok(w.client.get("/v1/views", headers=copy))["views"]] == ["Not assessed"]
    assert ok(w.client.get("/v1/pins", headers=head(OFFICER)))["pins"] == []
    assert ok(w.client.get("/v1/views", headers=head(OFFICER)))["views"] == []
    assert len(w.store.events(sample)) == before
    held = next(c for c in ok(w.client.get("/v1/practice", headers=head(OFFICER)))["practice"] if c["id"] == ident)
    assert held["entries"] == 2


def test_a_role_in_a_practice_copy_does_not_find_by_name_what_that_role_may_not_open(w):  # noqa: F811
    made = ok(w.client.post("/v1/practice", json={}, headers=head(OFFICER)))
    seats = {s["role"]: head(OFFICER, X_DeputyGuard_Workspace=made["id"], X_DeputyGuard_Playing=s["key"])
             for s in made["seats"]}
    matters = ok(w.client.get("/v1/matters", headers=seats["legal"]))["matters"]
    assert matters
    asked = {"X-DeputyGuard-Search": matters[0]["number"]}
    assert ok(w.client.get("/v1/search", headers={**seats["legal"], **asked}))["total"] >= 1
    assert ok(w.client.get("/v1/search", headers={**seats["technician"], **asked}))["total"] == 0
