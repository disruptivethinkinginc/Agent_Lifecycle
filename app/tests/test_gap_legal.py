"""Gap package ``legal``: holds, matters, incidents, deadlines, notices and their routes, rule sets.

G-045, G-060, G-061, G-064, G-085, G-087 to G-090 and G-092 to G-098 of the review list. Everything is a
fixture. A notification route is a stand-in and sends nothing; the outbox is text a person copies and sends
themselves, with the states that person records afterwards. DeputyGuard preserves nothing in another system and
cannot stop deletion there. Only counsel sees a matter's title. No output here is a legal conclusion.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from deputyguard import accounts
from deputyguard.authz import permissions_for

from conftest import only
from test_dg02 import OP, OP2, auth, create, events, ok, plan, read, send, status
from test_dg02 import w  # noqa: F401  (the fixture the two below build on)
from test_dg02c import AUD, CCO, LEGAL, SEC, SLACK, TEAMS, TITLE, attention, everything_readable, hold, matter, notices
from test_dg02c import routes, sinks, trial
from test_dg02c import r, x  # noqa: F401  (fixtures: a staffed operator estate, and an insurer practice workspace)
from test_dg03 import REV, err
from test_dg04 import at, t

WEB = Path(__file__).resolve().parents[1] / "deputyguard" / "web"


def step(world, matter_id: str, hold_id: str, source: str, what: str, who: str = LEGAL, **over):
    body = {"hold_id": hold_id, "source": source, "step": what, "method": "email", **over}
    return send(world, f"/v1/matters/{matter_id}/custodian-steps", body, who)


def message(world, key: str, who: str = OP) -> dict:
    """One message of the outbox by its key, with the page it came on."""
    return ok(world.client.get("/v1/outbox", params={"key": key}, headers=auth(who)))


def binding(view: dict, source: str, index: int = 0) -> dict:
    return only(b for b in view["holds"][index]["bindings"] if b["source"] == source)


# --- G-090: the outbox. Text a person copies and sends; states a person records. Nothing is sent. ---------------

def test_g090_a_message_goes_prepared_sent_seen_done_by_a_persons_record_and_nothing_is_sent(r):
    empty = message(r, "handoff:demo-1")
    first = only(empty["messages"])
    assert (first["state"], first["steps"], first["sent_by_deputyguard"]) == ("not_recorded", [], False)
    assert empty["simulated"] is True and "sends nothing" in empty["says"] and first["next"] == ["prepared", "sent"]

    body = {"key": "handoff:demo-1", "to": "Cy Okafor", "about": "Invoice assistant: remove its schedule",
            "text": "Please remove the schedule of Invoice assistant and tell me when it is done."}
    # Seen or done before sent is refused: a state is never skipped into.
    assert err(send(r, "/v1/outbox", {**body, "step": "seen"})) == (409, "out_of_order")
    prepared = only(ok(send(r, "/v1/outbox", {**body, "step": "prepared"}))["messages"])
    assert prepared["state"] == "prepared" and "Not sent" in prepared["state_words"]
    # Sent needs a method. The time a person gives is kept beside the time this computer stored it.
    assert err(send(r, "/v1/outbox", {"key": body["key"], "step": "sent"})) == (400, "invalid_request")
    assert err(send(r, "/v1/outbox", {"key": body["key"], "step": "sent", "method": "pigeon"})) == (400, "invalid_request")
    sent = only(ok(send(r, "/v1/outbox", {"key": body["key"], "step": "sent", "method": "email", "at": t(-30)}))["messages"])
    last = sent["steps"][-1]
    assert sent["state"] == "sent" and last["stated_at"] == t(-30) and last["how"] == "by email"
    assert last["recorded"]["by"] == OP and last["recorded"]["at"] == t() and last["recorded"]["recorded_at"]
    assert last["verified"] is False and "not verified" in last["says"] and "by email" in sent["state_words"]
    assert err(send(r, "/v1/outbox", {"key": body["key"], "step": "sent", "method": "email"})) == (409, "out_of_order")
    seen = only(ok(send(r, "/v1/outbox", {"key": body["key"], "step": "seen", "note": "Replied by chat"}))["messages"])
    done = only(ok(send(r, "/v1/outbox", {"key": body["key"], "step": "done"}))["messages"])
    assert (seen["state"], done["state"], done["next"]) == ("seen", "done", [])
    assert [s["step"] for s in done["steps"]] == ["prepared", "sent", "seen", "done"]
    assert err(send(r, "/v1/outbox", {"key": body["key"], "step": "done"})) == (409, "out_of_order")

    # The text is not kept: only its fingerprint and length. Nothing was handed to any route's stand-in.
    stored = [e.payload for e in events(r, r.ws, "outbox_step")]
    assert all("text" not in p for p in stored) and body["text"] not in json.dumps(stored)
    assert stored[0]["text_length"] == len(body["text"]) and len(stored[0]["text_sha256"]) == 64
    assert all(not sink.received for sink in sinks(r).values())
    listed = read(r, "/v1/outbox", REV)["messages"]
    assert [m["key"] for m in listed] == ["handoff:demo-1"] and listed[0]["to"] == "Cy Okafor"


def test_g090_who_may_record_and_a_message_about_a_restricted_record_stays_with_its_readers(r):
    # A reader, an auditor and a board reader record nothing; nor does a sample sign-in, which holds no write.
    for role in ("viewer", "auditor", "board"):
        assert "outbox.record" not in permissions_for(role), role
    for role in ("technician", "legal", "compliance", "security", "reviewer", "records", "owner"):
        assert "outbox.record" in permissions_for(role), role
    body = {"key": "note:1", "step": "sent", "to": "A", "about": "B", "text": "C", "method": "phone"}
    assert err(send(r, "/v1/outbox", body, AUD)) == (403, "forbidden")
    sample = r.client.post("/v1/outbox", json=body, headers=auth("ins-counsel"))
    assert sample.status_code == 403
    # Counsel's message about a matter: IT cannot read it, write to it or learn that it exists.
    secret = {"key": "matter:letter-1", "step": "sent", "to": "Outside counsel", "about": "Instruction letter",
              "text": "Please act on the attached.", "method": "letter", "restricted_to": "matters.read"}
    assert err(send(r, "/v1/outbox", secret, OP)) == (403, "forbidden")
    ok(send(r, "/v1/outbox", secret, LEGAL))
    assert [m["key"] for m in read(r, "/v1/outbox", OP)["messages"]] == []
    assert only(message(r, "matter:letter-1")["messages"])["state"] == "not_recorded"
    assert err(send(r, "/v1/outbox", {"key": "matter:letter-1", "step": "seen"}, OP)) == (403, "forbidden")
    assert only(read(r, "/v1/outbox", LEGAL)["messages"])["restricted_to"] == "matters.read"
    assert "Instruction letter" not in everything_readable(r, OP)
    # An unknown name in the body, a bad key and a bad restriction are refused before anything is kept.
    assert err(send(r, "/v1/outbox", {**body, "sent": True})) == (400, "invalid_request")
    assert err(send(r, "/v1/outbox", {**body, "key": "no spaces"})) == (400, "invalid_request")
    assert err(send(r, "/v1/outbox", {**body, "restricted_to": "everything"})) == (400, "invalid_request")


# --- G-060: a hold starts at "Not yet sent"; told, acknowledged and confirmed are separate dated entries --------

def test_g060_a_new_hold_starts_at_not_yet_sent_and_each_step_says_who_how_and_when(r):
    opened = matter(r)
    placed = ok(hold(r, opened["id"], r.a1))
    held = only(placed["holds"])
    assert [b["state"] for b in held["bindings"]] == ["not_sent", "not_sent"]
    assert held["told"] == {"told": 0, "of": 2} and all(b["requested_at"] is None for b in held["bindings"])
    first = held["bindings"][0]
    assert first["says"].startswith("Not yet sent.") and "sends nothing" in first["says"]
    assert (first["told"], first["acknowledged"], first["confirmed"]) == (None, None, None)
    # The notice to copy: what to keep, where, the reference everyone is given. Never the matter's title.
    notice = first["notice"]["text"]
    assert "Assistant memory" in notice and "Records team" in notice and held["reference"] in notice
    assert TITLE not in notice and "2026-044" not in notice and first["release_notice"] is None

    # An answer before anyone is recorded as telling them is refused. So is a method outside the list.
    assert err(step(r, opened["id"], held["id"], "Storage", "acknowledged")) == (409, "not_told")
    assert err(step(r, opened["id"], held["id"], "Storage", "told", method="telepathy")) == (400, "invalid_request")
    assert err(step(r, opened["id"], held["id"], "Storage", "told", who=OP)) == (403, "forbidden")
    told = binding(ok(step(r, opened["id"], held["id"], "Storage", "told", at=t(-20), note="Sent to the records inbox")), "Storage")
    assert told["state"] == "requested" and told["requested_at"] == t(-20)
    entry = told["told"]
    assert (entry["method"], entry["how"], entry["stated_at"], entry["note"]) == ("email", "by email", t(-20), "Sent to the records inbox")
    assert entry["recorded"]["by"] == LEGAL and entry["recorded"]["at"] == t() and entry["verified"] is False
    assert entry["says"].startswith("Entered by ") and entry["says"].endswith("not verified.")
    # Their answer is a separate dated entry with who said it and how. It is a word, not a confirmation.
    said = binding(ok(step(r, opened["id"], held["id"], "Storage", "acknowledged", by="Mina Park, Records",
                           method="phone")), "Storage")
    assert (said["state"], said["acknowledged_by"], said["acknowledged"]["how"]) == ("acknowledged", "Mina Park, Records", "by phone")
    assert said["acknowledged"]["verified"] is False and said["confirmed"] is None and said["told"]["stated_at"] == t(-20)
    assert "not verified" in said["says"]
    # The other custodian has still not been told, and the hold says so in numbers.
    now = only(read(r, f"/v1/matters/{opened['id']}", LEGAL)["holds"])
    assert now["told"] == {"told": 1, "of": 2} and binding({"holds": [now]}, "Search index")["state"] == "not_sent"
    # Telling a custodian is mirrored among the messages sent by hand, for counsel only.
    mine = only(read(r, "/v1/outbox", LEGAL)["messages"])
    assert mine["state"] == "sent" and mine["restricted_to"] == "matters.read" and mine["key"] == first["notice"]["key"]
    assert read(r, "/v1/outbox", OP)["messages"] == []
    # Nothing was handed to a route for counsel's steps, and no title left the matter.
    assert TITLE not in json.dumps([e.payload for e in events(r, r.ws) if not e.kind.startswith("matter_")])


def test_g060_only_a_file_from_the_custodians_system_confirms_and_it_names_the_file_and_who_uploaded_it(r):
    opened = matter(r)
    held = only(ok(hold(r, opened["id"], r.a1))["holds"])
    ok(step(r, opened["id"], held["id"], "Storage", "told"))
    ok(step(r, opened["id"], held["id"], "Storage", "acknowledged"))
    typed = binding(read(r, f"/v1/matters/{opened['id']}", LEGAL), "Storage")
    assert typed["state"] == "acknowledged" and typed["confirmed"] is None      # a typed entry never confirms
    rows = [{"hold": held["id"], "source": "Storage", "result": "held", "occurred_at": t()}]
    assert err(send(r, f"/v1/matters/{opened['id']}/reports", {"collected_at": t(), "rows": rows}, LEGAL)) == (400, "invalid_request")
    done = ok(send(r, f"/v1/matters/{opened['id']}/reports",
                   {"collected_at": t(), "rows": rows, "file": "storage-holds.csv"}, LEGAL))
    now = binding(done["matter"], "Storage")
    assert now["state"] == "confirmed" and now["confirmed"]["file"] == "storage-holds.csv"
    assert now["confirmed"]["verified"] is True and now["confirmed"]["recorded"]["by"] == LEGAL
    assert now["confirmed"]["says"].startswith("Confirmed from an uploaded file, storage-holds.csv, uploaded by ")
    assert now["says"].startswith("Confirmed from an uploaded file")
    assert now["told"] and now["acknowledged"]                # the earlier entries are kept beside it

    # A release yields a release notice per custodian, and telling them is its own dated entry.
    assert err(step(r, opened["id"], held["id"], "Storage", "release_told")) == (409, "in_force")
    current = read(r, f"/v1/matters/{opened['id']}", LEGAL)
    released = ok(send(r, f"/v1/matters/{opened['id']}/release",
                       {"hold_id": held["id"], "expected_revision": current["revision"],
                        "reason": "The dispute is settled"}, LEGAL))
    after = only(released["holds"])
    assert after["state"] == "released" and "2 of 2 custodians have no record of being told" in after["says"]
    note = binding(released, "Storage")["release_notice"]["text"]
    assert "released" in note and held["reference"] in note and TITLE not in note and "approves no deletion" in note
    assert err(step(r, opened["id"], held["id"], "Storage", "told")) == (409, "released")
    told = binding(ok(step(r, opened["id"], held["id"], "Storage", "release_told", method="letter")), "Storage")
    assert told["release_told"]["how"] == "by letter" and told["release_told"]["verified"] is False


def test_g060_nobody_told_within_the_time_allowed_is_an_escalation_and_never_reads_as_preserved(r):
    opened = matter(r)
    held = only(ok(hold(r, opened["id"], r.a1))["holds"])
    at(r, 60 * 49)
    late = only(read(r, f"/v1/matters/{opened['id']}", LEGAL)["holds"])
    assert all((b["state"], b["escalated"]) == ("not_sent", True) for b in late["bindings"])
    assert all("not preserved" in b["says"] for b in late["bindings"]) and late["applied"]["confirmed"] == 0
    # The response window counts from when the custodian was told, not from when the hold was placed.
    ok(step(r, opened["id"], held["id"], "Storage", "told"))
    assert binding(read(r, f"/v1/matters/{opened['id']}", LEGAL), "Storage")["escalated"] is False
    at(r, 60 * 49 * 2)
    again = binding(read(r, f"/v1/matters/{opened['id']}", LEGAL), "Storage")
    assert (again["state"], again["escalated"]) == ("unknown", True)


# --- G-061: a hold over several systems and named things, with a period and a written instruction ---------------

def scoped(world, matter_id: str, **over):
    body = {"asset_ids": [world.a1, world.a2],
            "scope": [{"kind": "mailbox", "name": "finance-ops shared mailbox"}, {"kind": "person", "name": "Ana Ruiz"},
                      {"kind": "vendor_logs", "name": "Indexa query logs"}],
            "items": ["Invoices and their drafts", "Query logs"],
            "custodians": [{"source": "Storage", "custodian": "Records team", "contact": "records@company.test"},
                           {"source": "Indexa", "custodian": "Vendor: Indexa"}],
            "covers_from": "2026-06-01", "covers_to": "2026-11-30",
            "instruction": "Suspend the 90 day deletion job for these folders until told otherwise.",
            "basis": "Counsel's instruction", **over}
    return send(world, f"/v1/matters/{matter_id}/scoped-holds", body, LEGAL)


def test_g061_a_hold_covers_several_systems_people_mailboxes_and_a_vendors_logs_with_a_period_and_instruction(r):
    opened = matter(r)
    placed = ok(scoped(r, opened["id"]))
    held = only(placed["holds"])
    assert [a["id"] for a in held["assets"]] == [r.a1, r.a2] and len({a["reference"] for a in held["assets"]}) == 2
    assert [(s["kind"], s["kind_words"]) for s in held["scope"]] == [
        ("mailbox", "Mailbox"), ("person", "Person"), ("vendor_logs", "A vendor's logs")]
    assert (held["covers_from"], held["covers_to"]) == ("2026-06-01", "2026-11-30")
    assert held["instruction"].startswith("Suspend the 90 day deletion job")
    assert held["bindings"][0]["contact"] == "records@company.test" and held["bindings"][1]["contact"] is None
    text = held["bindings"][0]["notice"]["text"]
    for part in ("finance-ops shared mailbox", "Ana Ruiz", "Indexa query logs", "2026-06-01 to 2026-11-30",
                 "Suspend the 90 day deletion job", "Invoices and their drafts"):
        assert part in text, part
    assert TITLE not in text
    # Each system it covers is restricted, with the same neutral sentence and no count or title.
    for asset_id in (r.a1, r.a2):
        seen = read(r, f"/v1/assets/{asset_id}/constraints")
        reason = only(x for x in seen["reasons"] if x["code"] == "preservation_required")
        assert seen["blocked"] is True and reason["text"] == "Preservation required. Contact Legal."
        assert TITLE not in json.dumps(seen) and "mailbox" not in json.dumps(seen)
    # Releasing it lifts the restriction from every system at once.
    ok(send(r, f"/v1/matters/{opened['id']}/release",
            {"hold_id": held["id"], "expected_revision": placed["revision"], "reason": "Closed"}, LEGAL))
    assert not [x for x in read(r, f"/v1/assets/{r.a2}/constraints")["reasons"] if x["code"] == "preservation_required"]


def test_g061_a_hold_that_names_no_system_restricts_nothing_here_and_says_so(r):
    opened = matter(r)
    only_outside = only(ok(scoped(r, opened["id"], asset_ids=[]))["holds"])
    assert only_outside["assets"] == [] and only_outside["reference"] is None
    assert "restricts nothing in DeputyGuard" in only_outside["others_see"]
    assert read(r, f"/v1/assets/{r.a1}/constraints")["blocked"] in (True, False)       # readable; and not by this hold:
    assert not [x for x in read(r, f"/v1/assets/{r.a1}/constraints")["reasons"] if x["code"] == "preservation_required"]
    assert "HR-" in only_outside["bindings"][0]["notice"]["text"]
    # What is refused: nothing named at all, a kind outside the list, a period that runs backwards, a foreign system.
    assert err(scoped(r, opened["id"], asset_ids=[], scope=[])) == (400, "invalid_request")
    assert err(scoped(r, opened["id"], scope=[{"kind": "planet", "name": "Mars"}])) == (400, "invalid_request")
    assert err(scoped(r, opened["id"], covers_from="2026-12-01", covers_to="2026-06-01")) == (400, "invalid_request")
    assert err(scoped(r, opened["id"], asset_ids=["agt_" + "0" * 20])) == (404, "not_found")
    assert err(send(r, f"/v1/matters/{opened['id']}/scoped-holds", {"items": ["x"], "custodians": []}, OP)) == (403, "forbidden")


# --- G-064: a matter with a date and a description, linked to an incident, and a way back from a held system ----

def test_g064_counsel_records_when_they_learned_of_a_matter_links_an_incident_and_finds_it_from_the_system(r):
    from test_dg03c import incident, ready
    ready(r, "adviser", "adviser-example")
    opened = matter(r)
    detailed = ok(send(r, f"/v1/matters/{opened['id']}/details",
                       {"learned_on": "2026-12-20", "description": "A customer disputes a quote and may sue."}, LEGAL))
    assert (detailed["learned_on"], detailed["description"]) == ("2026-12-20", "A customer disputes a quote and may sue.")
    assert err(send(r, f"/v1/matters/{opened['id']}/details", {"learned_on": "2027-01-05"}, LEGAL)) == (400, "invalid_request")
    assert err(send(r, f"/v1/matters/{opened['id']}/details", {}, LEGAL)) == (400, "invalid_request")
    inc = incident(r, "adviser-example", event="unauthorized_access")
    linked = ok(send(r, f"/v1/matters/{opened['id']}/links", {"incident_id": inc["id"]}, LEGAL))
    assert linked["incidents"] == [{"id": inc["id"], "number": inc["number"]}]
    assert err(send(r, f"/v1/matters/{opened['id']}/links", {"incident_id": inc["id"]}, LEGAL)) == (409, "linked")
    assert err(send(r, f"/v1/matters/{opened['id']}/links", {"incident_id": "inc_" + "0" * 20}, LEGAL)) == (404, "not_found")
    # From the incident: counsel finds the matter. Everyone else is refused, link or no link, and the incident
    # itself says nothing of a matter to anybody.
    found = only(read(r, f"/v1/incidents/{inc['id']}/matters", LEGAL)["matters"])
    assert (found["id"], found["number"], found["title"]) == (opened["id"], opened["number"], TITLE)
    for who in (CCO, SEC, AUD):
        assert status(r, f"/v1/incidents/{inc['id']}/matters", who) == (403, "forbidden")
        page = json.dumps(read(r, f"/v1/incidents/{inc['id']}", who))
        assert TITLE not in page and opened["id"] not in page and "A customer disputes" not in page
    # From a held system: counsel finds the matter that holds it. IT sees the one neutral sentence.
    ok(hold(r, opened["id"], r.a1))
    back = only(read(r, f"/v1/assets/{r.a1}/matters", LEGAL)["matters"])
    assert back["id"] == opened["id"] and back["holds_in_force"] == 1 and "in force on this system" in back["why"]
    assert status(r, f"/v1/assets/{r.a1}/matters", OP) == (403, "forbidden")
    assert read(r, f"/v1/assets/{r.a2}/matters", LEGAL)["matters"] == []
    for who in (OP, CCO, SEC, AUD):
        seen = everything_readable(r, who, r.a1)
        for secret in (TITLE, "A customer disputes", opened["id"]):
            assert secret not in seen, (who, secret)
    # The matter's own chronology has every step, in order, each with who stored it.
    rows = read(r, f"/v1/matters/{opened['id']}", LEGAL)["chronology"]
    assert [row["kind"] for row in rows if row["kind"] == "decision"] == ["decision", "decision"]
    assert any("Linked to incident" in row["text"] and row["href"] == f"/incident/{inc['id']}" for row in rows)
    assert any(row["text"].startswith("The day counsel learned") and row["at"].startswith("2026-12-20") for row in rows)
    assert all(row["who"] for row in rows if row["kind"] == "decision")
    assert rows == sorted(rows, key=lambda row: row["at"])


# --- G-096, G-097: routes a person can read -----------------------------------------------------------------------

def test_g097_a_route_shows_client_team_and_channel_by_name_and_says_it_belongs_to_one_workspace(r):
    ok(routes(r, TEAMS, SLACK))
    page = read(r, "/v1/notifications/routes")
    assert "belong to Hale & Co only" in page["belongs_to"] and page["simulated"] is True
    assert page["primary"]["client"] == "Hale & Co" and page["primary"]["team_name"] is None
    assert page["primary"]["mark"] == "Not tested" and "looks nothing up" in page["primary"]["name_says"]
    named = ok(send(r, "/v1/notifications/route-names",
                    {"route": "primary", "team_name": "Hale Finance", "channel_name": "Finance ops"}))
    first = named["primary"]
    assert (first["team_name"], first["channel_name"]) == ("Hale Finance", "Finance ops")
    assert first["named"]["by"] == OP and "not verified" in first["name_says"] and "looked nothing up" in first["name_says"]
    assert err(send(r, "/v1/notifications/route-names", {"route": "primary", "team_name": "x", "channel_name": "y"}, REV)) == (403, "forbidden")
    assert err(send(r, "/v1/notifications/route-names", {"route": "third", "team_name": "x", "channel_name": "y"})) == (400, "invalid_request")
    assert "live lookup" in named["lookup_says"]


def test_g097_a_route_is_marked_when_its_last_delivery_failed_until_a_test_is_accepted_again(r):
    ok(routes(r, TEAMS, SLACK)) and ok(trial(r, "primary")) and ok(trial(r, "fallback"))
    assert read(r, "/v1/notifications/routes")["primary"]["mark"] == "Tested and accepted"
    sinks(r)["teams"].uninstall(TEAMS["conversation_ref"])
    ok(hold(r, matter(r)["id"], r.a1))                    # a notice for IT is handed to the routes
    page = read(r, "/v1/notifications/routes")
    assert page["primary"]["failing"] is True and page["primary"]["mark"] == "Last delivery failed"
    assert page["primary"]["last_delivery"]["state"] == "failed" and "last delivery failed" in page["primary"]["says"].lower()
    assert page["fallback"]["failing"] is False and page["fallback"]["mark"] == "Tested and accepted"
    assert page["fallback"]["last_delivery"]["state"] == "accepted"
    sinks(r)["teams"].removed.clear()
    again = ok(trial(r, "primary"))
    assert again["primary"]["failing"] is False and again["primary"]["mark"] == "Tested and accepted"


def test_g097_a_destination_used_by_two_workspaces_is_a_clash_and_the_other_is_named_only_to_its_members(r):
    ok(routes(r, SLACK, None))
    # A second operator's own workspace saves the same destination.
    other = create(r, OP2, name="Kestrel Dental")
    plan(r, other, "Professional")
    body = {"expected_revision": 0, **{f"primary_{k if k == 'service' else k}": v for k, v in SLACK.items()}}
    ok(send(r, "/v1/notifications/routes", body, OP2))
    theirs = read(r, "/v1/notifications/routes", OP2)["primary"]["clash"]
    assert theirs["with"] is None and "another workspace" in theirs["says"] and "Hale" not in json.dumps(theirs)
    mine = read(r, "/v1/notifications/routes", OP)["primary"]["clash"]
    assert mine["with"] is None and "Kestrel" not in json.dumps(mine)
    # Someone who administers both is told which, and sees every route in one list.
    accounts.grant(r.store, other, OP, "technician", actor="fixture", now=r.clock())
    both = read(r, "/v1/notifications/routes", OP, workspace=r.ws)["primary"]["clash"]
    assert both["with"] == "Kestrel Dental"
    listed = read(r, "/v1/notifications/routes/all", OP, workspace=r.ws)
    assert [(row["label"], row["here"]) for row in listed["workspaces"]] == [("Hale & Co", True), ("Kestrel Dental", False)]
    assert listed["clashes"] == 1 and listed["simulated"] is True
    assert all(row["routes"][0]["route"]["clash"] for row in listed["workspaces"])
    # The second operator administers one workspace and is shown one, with the clash counted and not named.
    alone = read(r, "/v1/notifications/routes/all", OP2)
    assert [row["label"] for row in alone["workspaces"]] == ["Kestrel Dental"] and alone["elsewhere"] == 1
    assert "Hale" not in json.dumps(alone)
    assert status(r, "/v1/notifications/routes/all", REV) == (403, "forbidden")


def test_g096_an_audience_can_have_a_route_of_its_own_and_counsel_never_has_one(r):
    ok(routes(r, TEAMS, None)) and ok(trial(r, "primary"))
    mail = {"audience": "technician", "service": "email", "workspace_ref": "mail", "conversation_ref": "it-duty@company.test"}
    saved = ok(send(r, "/v1/notifications/audience-routes", mail))
    own = only(a for a in saved["audience_routes"] if a["audience"] == "technician")
    assert own["route"]["conversation_ref"] == "it-duty@company.test" and own["route"]["mark"] == "Not tested"
    assert err(send(r, "/v1/notifications/audience-routes", {**mail, "audience": "legal"})) == (400, "invalid_request")
    counsel = only(a for a in saved["audience_routes"] if a["audience"] == "legal")
    assert counsel["route"] is None and "never handed to a route" in counsel["says"]
    # Untested, it is not used. Tested, IT's notice goes to IT's own route first and the workspace's is not tried.
    ok(hold(r, matter(r)["id"], r.a1))
    assert not sinks(r)["email"].received and len(sinks(r)["teams"].received) == 2      # the test, and the notice
    ok(send(r, "/v1/notifications/audience-routes/test", {"audience": "technician"}))
    ok(hold(r, matter(r, "Second matter (synthetic)")["id"], r.a2))
    alert = only(n for n in notices(r) if n["event"] == "preservation_restriction" and "Payroll" in n["text"])
    assert [(a["route"], a["service"], a["state"]) for a in alert["attempts"]] == [("audience", "email", "accepted")]
    assert len(sinks(r)["teams"].received) == 2 and len(sinks(r)["email"].received) == 2
    # Each audience says how many people hold its role here now.
    assert own["holders"] >= 1 and "hold" in own["holders_says"]
    removed = ok(send(r, "/v1/notifications/audience-routes", {"audience": "technician"}))
    assert only(a for a in removed["audience_routes"] if a["audience"] == "technician")["route"] is None


def test_g096_settings_quiet_hours_hold_what_is_not_urgent_and_a_stale_test_is_marked(r):
    ok(routes(r, SLACK, None)) and ok(trial(r, "primary"))
    assert err(send(r, "/v1/settings", {"notice_quiet_hours": "late"})) == (400, "invalid_request")
    assert err(send(r, "/v1/settings", {"notice_everyday": "hourly"})) == (400, "invalid_request")
    assert err(send(r, "/v1/settings", {"notice_backup_role": "legal"})) == (400, "invalid_request")
    # The clock is 14:00 UTC. Quiet hours that cover it hold a notice that is not urgent.
    ok(send(r, "/v1/settings", {"notice_quiet_hours": "13:00-15:00", "notice_retest_days": 7}))
    page = read(r, "/v1/notifications/routes")
    assert page["settings"]["notice_quiet_hours"] == "13:00-15:00" and page["settings"]["quiet_now"].startswith("15:00")
    ok(hold(r, matter(r)["id"], r.a1))
    held = only(n for n in notices(r) if n["event"] == "preservation_restriction")
    assert (held["state"], held["attempts"]) == ("held", []) and "quiet hours" in held["state_words"].lower()
    assert len(sinks(r)["slack"].received) == 1                       # the test message only
    mine = only(i for i in attention(r, OP) if i["event"] == "preservation_restriction")
    assert "quiet hours" in mine["channel_state"].lower()             # it is still in DeputyGuard, now
    at(r, 61)
    ok(send(r, "/v1/notifications/dispatch", {}))
    after = only(n for n in notices(r) if n["event"] == "preservation_restriction")
    assert after["state"] == "accepted" and len(sinks(r)["slack"].received) == 2
    # A test older than the workspace allows is marked. The route is still tried, and says so.
    at(r, 60 * 24 * 8)
    stale = read(r, "/v1/notifications/routes")["primary"]
    assert stale["needs_retest"] is True and "test it again" in stale["says"] and stale["verified"] is True


# --- the surface ---------------------------------------------------------------------------------------------------

def test_the_packages_routes_are_the_ones_it_pins_and_every_write_is_in_the_consoles_list():
    import re

    import pins_legal
    from deputyguard.ext import legal

    served: dict[str, set[str]] = {}
    for op in legal.OPERATIONS:
        served.setdefault(op.path, set()).add(op.method.lower())
    assert served == {path: set(methods) for path, methods in pins_legal.ROUTES.items()}
    source = (WEB / "ext-legal.js").read_text(encoding="utf-8")
    listed = re.search(r"export const WRITES = \[(.*?)\];", source, re.S).group(1)
    patterns = [re.compile(m.replace("\\/", "/")) for m in re.findall(r"/(\^.*?\$)/", listed)]
    for path, methods in pins_legal.ROUTES.items():
        if "post" in methods:
            sample = re.sub(r"\{(\w+)_id\}", lambda m: {"matter": "mtr", "incident": "inc", "asset": "agt"}[m.group(1)] + "_" + "0" * 20, path)
            assert any(p.fullmatch(sample) for p in patterns), path


# --- G-092, G-094: an incident that says what happened, opened by the security lead, from a case -----------------

def report(world, who: str = SEC, **over):
    body = {"title": "Invoice assistant sent files outside (synthetic)",
            "what_happened": "The assistant emailed three invoices to an outside address on Monday.", **over}
    return send(world, "/v1/incident-reports", body, who)


def test_g092_an_incident_says_what_happened_and_records_a_providers_incident_in_plain_terms(r):
    made = ok(report(r, provider="Indexa", provider_told_at=t(-90), asset_ids=[r.a1, r.a2],
                     client_information="not_known", sender_id=r.cy))
    account = made["account"]
    assert account["what_happened"].startswith("The assistant emailed three invoices")
    assert (account["provider"], account["provider_told_at"]) == ("Indexa", t(-90))
    assert [s["id"] for s in account["systems"]] == [r.a1, r.a2] and account["sender"]["id"] == r.cy
    assert (account["client_information"], account["client_information_words"]) == ("not_known", "Not known")
    assert account["recorded"]["by"] == SEC and "not verified" in account["says"]
    # With no rule set it is a plain record: no clocks, and it says so without claiming nothing is due.
    assert made["pack"] is None and made["clocks"] == [] and made["next"] is None
    assert "no rule set" in made["no_rule_set"] and "not a statement that nothing is due" in made["no_rule_set"]
    assert made["can"]["account"] is True and made["can"]["record"] is False
    assert err(send(r, f"/v1/incidents/{made['id']}/record",
                    {"expected_revision": made["revision"], "reason": "x", "event": "breach"}, SEC)) == (409, "no_rule_set")
    assert read(r, "/v1/deadlines", SEC)["clocks"] == []
    # A correction keeps what was not restated, and the earlier account stays in the chronology.
    fixed = ok(send(r, f"/v1/incidents/{made['id']}/account", {"client_information": "yes"}, SEC))
    assert fixed["account"]["client_information_words"] == "Yes" and fixed["account"]["provider"] == "Indexa"
    assert len([row for row in fixed["chronology"] if "account of what happened" in row["text"]]) == 2
    # Who may: the incident team. IT is not on it and reads none of it; a bad answer and a foreign system are refused.
    assert err(report(r, OP)) == (403, "forbidden")
    assert status(r, f"/v1/incidents/{made['id']}", OP) == (403, "forbidden")
    assert err(report(r, client_information="probably")) == (400, "invalid_request")
    assert err(report(r, asset_ids=["agt_" + "0" * 20])) == (404, "not_found")
    assert err(report(r, what_happened="")) == (400, "invalid_request")
    assert err(report(r, event="breach")) == (400, "invalid_request")
    assert err(report(r, pack="clinic-example")) == (409, "pack_not_active")


def test_g092_the_page_carries_the_next_date_its_owner_and_the_named_sender_once_a_rule_set_applies(r):
    from test_dg03c import clock, fact, ready, record
    made = ok(report(r, sender_id=r.cy))
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    under = ok(send(r, f"/v1/incidents/{made['id']}/account", {"pack": "adviser-example"}, SEC))
    assert under["pack"] == "adviser-example" and under["no_rule_set"] is None and under["can"]["record"] is True
    assert err(send(r, f"/v1/incidents/{made['id']}/account", {"pack": "adviser-example"}, SEC)) == (409, "has_rule_set")
    seen = ok(record(r, under, "From the provider's notice", SEC, event="unauthorized_access",
                     facts=[fact("provider_aware", "2026-12-28T09:00:00-05:00", source="Provider notice")]))
    first = clock(seen, "provider-notice")
    assert seen["next"]["due_utc"] == first["legal_due_utc"] == "2026-12-31T14:00:00Z"
    assert seen["next"]["sender"] == seen["account"]["sender"]["name"] and seen["next"]["owner"] == first["owner"]["name"]
    assert seen["next"]["overdue"] is False


def test_g094_the_security_lead_opens_an_incident_from_a_quarantine_case_and_it_remembers_where_it_came_from(r):
    from test_dg04 import opened as quarantined
    case_id = quarantined(r)
    made = ok(report(r, from_kind="quarantine", from_case_id=case_id, asset_ids=[r.a1]))
    assert made["origin"] == {"kind": "quarantine", "words": "an out of service (quarantine) case", "case_id": case_id,
                              "href": f"/quarantine/{case_id}", "asset_id": None}
    first = made["chronology"][0]
    assert first["kind"] == "decision" and "from an out of service (quarantine) case" in first["text"]
    assert first["href"] == f"/quarantine/{case_id}"
    # A case that is not there, or of another kind, opens nothing.
    assert err(report(r, from_kind="quarantine", from_case_id="qtn_" + "0" * 20)) == (404, "not_found")
    assert err(report(r, from_kind="retirement", from_case_id=case_id)) == (404, "not_found")
    assert err(report(r, from_kind="memo", from_case_id=case_id)) == (404, "not_found")
    assert [i["number"] for i in read(r, "/v1/incidents", SEC)["incidents"]] == ["INC-0001"]
    assert read(r, "/v1/incidents", SEC)["can"]["report"] is True and read(r, "/v1/incidents", AUD)["can"]["report"] is False


# --- G-093: what happened, in order --------------------------------------------------------------------------------

def test_g093_an_incidents_chronology_has_each_fact_record_decision_and_due_date_in_order_with_who_recorded_it(r):
    from test_dg03c import confirm, fact, incident, ready, record
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access")
    ok(record(r, opened, "From the provider's notice and our own ticket", facts=[
        fact("provider_aware", "2026-12-28T09:00:00-05:00", source="Provider notice"),
        fact("institution_aware", "2026-12-28T11:00:00-05:00", source="Service desk ticket", confirmed=False)]))
    seen = ok(confirm(r, opened))
    rows = seen["chronology"]
    assert rows == sorted(rows, key=lambda row: row["at"]) and seen["as_of"] == "2026-12-28T17:00:00Z"
    kinds = [(row["kind"], row["text"]) for row in rows]
    facts = [text for kind, text in kinds if kind == "fact"]
    assert any(text.startswith("The provider became aware") or "provider" in text.lower() for text in facts)
    assert any("(not confirmed)" in text for text in facts)
    assert any(kind == "evidence" and "calculation 1" in text.lower() for kind, text in kinds)
    assert any(kind == "decision" and "confirmed when it was checked" in text for kind, text in kinds)
    # Facts sit at the time they happened; the record of them carries who stored it and when.
    aware = only(row for row in rows if row["at"] == "2026-12-28T14:00:00Z")
    assert aware["source"] == "Provider notice" and aware["who"] and aware["recorded_at"]
    # What is still to come: the workspace's own target, marked as not a legal date, then the legal due time.
    later = [row for row in rows if row["at"] > seen["as_of"]]
    assert later and all(row["kind"] == "due" for row in later)
    assert any(row["text"].startswith("Internal target") and "Not a legal date" in row["text"] for row in later)
    assert any(row["text"].startswith("Legal due") for row in later)
    assert [row for row in rows if row["at"] <= seen["as_of"]][0]["text"].startswith(("The provider", "Incident", "The"))


# --- G-088: the next legal date, for every role, without its content --------------------------------------------

def test_g088_every_role_is_told_that_a_legal_date_exists_and_when_and_nothing_about_what_it_concerns(r):
    from test_dg03c import fact, incident, ready, record
    for who in (OP, REV, LEGAL, CCO, AUD, SEC):
        none = read(r, "/v1/legal-dates/next", who)
        assert none["exists"] is False and none["due_utc"] is None and "not a statement that nothing is due" in none["says"]
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access", title="Referral leak (synthetic)")
    ok(record(r, opened, "From the provider's notice", facts=[fact("provider_aware", "2026-12-28T09:00:00-05:00")]))
    answers = {who: read(r, "/v1/legal-dates/next", who) for who in (OP, REV, LEGAL, CCO, AUD, SEC)}
    first = answers[OP]
    assert all(a == first for a in answers.values())                  # identical for every role
    assert (first["exists"], first["due_utc"], first["overdue"]) == (True, "2026-12-31T14:00:00Z", False)
    assert first["due_local"].startswith("2026-12-31T09:00:00") and first["zone"] == "America/New_York"
    assert first["owner"] and first["running"] >= 1
    text = json.dumps(first)
    for secret in ("INC-", "Referral leak", opened["id"], "provider", "notice to", "unauthorized"):
        assert secret.lower() not in text.lower(), secret
    assert set(first) == {"workspace", "as_of", "exists", "due_utc", "due_local", "zone", "overdue", "owner", "running", "says"}
    # IT still cannot open the incident or the deadlines list: the line is all it is given.
    assert status(r, "/v1/deadlines", OP) == (403, "forbidden") and status(r, f"/v1/incidents/{opened['id']}", OP) == (403, "forbidden")
    # Once it has passed with nothing recorded, the line says so.
    r.clock.set("2026-12-31T15:00:00Z")
    late = read(r, "/v1/legal-dates/next", OP)
    assert late["overdue"] is True and late["says"].startswith("A legal date has passed")


# --- G-089, G-098: what a notice says ------------------------------------------------------------------------------

def test_g098_a_notice_says_in_plain_words_what_it_is_where_it_went_and_who_has_seen_it(r):
    ok(routes(r, TEAMS, SLACK)) and ok(trial(r, "primary")) and ok(trial(r, "fallback"))
    sinks(r)["teams"].uninstall(TEAMS["conversation_ref"])
    opened = matter(r)
    ok(hold(r, opened["id"], r.a1))
    mine = only(i for i in attention(r, OP) if i["event"] == "preservation_restriction")
    assert mine["kind_words"] == "Preservation required" and mine["priority_words"] == "High"
    assert mine["channel_state"] == "Notice delivered to Slack (backup; Teams failed). Simulated: nothing was sent."
    assert (mine["state_words"], mine["seen_by"], mine["seen_at"]) == ("Not yet marked as seen", None, None)
    seen = only(i for i in ok(send(r, f"/v1/me/attention/{mine['id']}/acknowledge", {}))["items"] if i["id"] == mine["id"])
    assert seen["state_words"].startswith("Seen by ") and seen["seen_by"] and seen["seen_at"] == t()
    assert "IT operator" in seen["state_words"]
    listed = only(n for n in notices(r) if n["id"] == mine["id"])
    assert listed["state_words"].startswith("Seen by ") and "Simulated: nothing was sent." in listed["state_words"]
    assert listed["kind_words"] == "Preservation required" and listed["audience_words"] == "IT"
    # Counsel's own task names the system and what is waiting. It is never handed to a route, and says so.
    task = only(i for i in attention(r, LEGAL) if i["event"] == "restricted_task")
    assert task["text"] == "Hold on Invoice assistant: 2 of 2 custodians have not been told yet. Open the matter."
    assert task["kind_words"] == "A hold needs you" and "never handed to a route" in task["channel_state"]
    assert TITLE not in json.dumps(task) and "restricted task" not in task["text"].lower() and "console" not in task["text"]
    assert not [m for sink in sinks(r).values() for m in sink.received if "Hold on" in m["text"]]
    assert "Marking a notice as seen" in read(r, "/v1/me/attention", OP)["says"]
    for item in attention(r, OP) + attention(r, LEGAL) + attention(r, SEC) + attention(r, CCO):
        assert item["kind_words"] and item["state_words"] and "accepted by" not in item["channel_state"]


def test_g089_a_notice_about_a_legal_deadline_is_never_tagged_normal(r):
    from test_dg03c import fact, incident, ready, record
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access")
    ok(record(r, opened, "Our own ticket", facts=[fact("institution_aware", "2026-12-28T11:00:00-05:00")]))
    mine = [i for i in attention(r, CCO) if i["event"] == "deadline"]
    assert mine and all(i["priority"] != "normal" and i["priority_words"] != "Normal" for i in mine)
    running = only(i for i in mine if i["priority"] == "legal_deadline")
    assert running["priority_words"] == "Legal deadline" and running["kind_words"] == "Legal deadline" and running["deadline"]
    # It is listed above an ordinary notice and below an urgent one.
    order = [i["priority"] for i in attention(r, CCO) if not i["acknowledged"]]
    rank = {"immediate": 0, "high": 1, "legal_deadline": 2, "normal": 3}
    assert order == sorted(order, key=rank.get)
    # The delivery list keeps the routing urgency, which is a different thing and says nothing to a reader.
    assert only(n for n in notices(r, CCO) if n["id"] == running["id"])["urgency"] == "normal"


# --- G-095: everyday notices, kept for a digest unless the workspace chooses otherwise ---------------------------

def test_g095_everyday_events_raise_a_notice_that_names_the_system_and_is_kept_for_a_digest(r):
    ok(routes(r, SLACK, None)) and ok(trial(r, "primary"))
    kinds = {e["event"]: e for e in read(r, "/v1/notifications/routes")["events"]}
    for kind in ("review_due", "quarantine_review", "source_stale", "access_changed", "request_waiting",
                 "handoff_waiting", "disposal_case"):
        assert kinds[kind]["everyday"] is True, kind
    # A source goes out of date: IT gets a notice that names it. It is kept in DeputyGuard for the daily digest.
    at(r, 60 * 24 * 20)
    ok(send(r, "/v1/notifications/dispatch", {}))
    stale = [i for i in attention(r, OP) if i["event"] == "source_stale"]
    assert stale and all(i["everyday"] and i["priority"] == "normal" for i in stale)
    assert all("daily digest" in i["channel_state"] and "no digest is sent" in i["channel_state"] for i in stale)
    assert all(i["kind_words"] == "Source out of date" for i in stale)
    listed = [n for n in notices(r) if n["event"] == "source_stale"]
    assert listed and all((n["state"], n["attempts"], n["sent"]) == ("digest", [], False) for n in listed)
    assert len(sinks(r)["slack"].received) == 1                       # the route's own test and nothing else
    # The workspace chooses to have each one handed to its routes. It is still a stand-in: nothing is sent.
    ok(send(r, "/v1/settings", {"notice_everyday": "each"}))
    ok(send(r, "/v1/notifications/dispatch", {}))
    after = [n for n in notices(r) if n["event"] == "source_stale"]
    assert all(n["state"] == "accepted" and n["sent"] is False for n in after)
    assert len(sinks(r)["slack"].received) == 1 + len(after)
    # Marking one as seen works as for any notice, and it stays everyday.
    seen = ok(send(r, f"/v1/me/attention/{stale[0]['id']}/acknowledge", {}))
    assert only(i for i in seen["items"] if i["id"] == stale[0]["id"])["acknowledged"] is True


# --- G-045: saving the profile changes what was changed and nothing else -----------------------------------------

def test_g045_a_field_left_out_of_a_profile_save_keeps_its_saved_value_and_clearing_is_said_out_loud(r):
    from test_dg03c import NY, CHICAGO, profile
    first = ok(profile(r, "insurer", NY, responsible_official_id=r.ana))
    assert first["responsible_official"]["id"] == r.ana and first["jurisdictions"] == ["US-NY"]
    assert first["saved"]["by"] == CCO and "keeps its saved value" in first["keeps"]
    # Only the zone is sent. The official and the jurisdictions stay as they were saved.
    body = {"expected_revision": first["revision"], "entity": "insurer", "zone": CHICAGO}
    second = ok(send(r, "/v1/profile", body, CCO))
    assert second["zone"] == CHICAGO and second["responsible_official"]["id"] == r.ana and second["jurisdictions"] == ["US-NY"]
    # Removing the official is its own statement; an empty list removes the jurisdictions.
    third = ok(send(r, "/v1/profile", {**body, "expected_revision": second["revision"],
                                       "responsible_official_id": "none", "jurisdictions": []}, CCO))
    assert third["responsible_official"] is None and third["jurisdictions"] == []
    assert err(send(r, "/v1/profile", {**body, "expected_revision": second["revision"]}, CCO)) == (409, "stale_revision")


# --- G-085: rule sets: who can switch one on, and what counsel records -------------------------------------------

def test_g085_after_the_kind_of_organisation_is_set_the_page_says_a_matching_rule_set_exists_and_who_can_switch_it_on(r):
    from test_dg03c import NY, activate, obligations, profile
    assert obligations(r)["next_step"] is None                       # no profile: nothing to match
    ok(profile(r, "insurer", NY))
    page = obligations(r)
    step = page["next_step"]
    assert [p["id"] for p in step["rule_sets"]] == ["insurer-example"] and step["who"] == "Counsel"
    assert "Only counsel can switch one on" in step["says"] and "counsel role is held here by 1 sign-in" in step["says"]
    assert (step["holders"], step["holders_unnamed"]) == ([], 1)      # the stand-in for counsel gave no name
    assert step["can_you"] is False and obligations(r, LEGAL)["next_step"]["can_you"] is True
    assert "not switched on" in step["message"]["text"] and "Hale & Co" in step["message"]["text"]
    assert all("rule set" in p["says"] and "pack" not in p["says"] and p["title"].startswith("Example rule set") for p in page["packs"])
    # Jurisdictions are compared and the comparison is shown. It decides nothing.
    insurer = only(p for p in page["packs"] if p["id"] == "insurer-example")
    assert insurer["places"] == ["US-NY"] and insurer["matches_profile"] is True
    assert "US-NY" in insurer["place_match"] and "decides nothing" in insurer["place_match"]
    assert all(row["state"] == "not_assessed" for row in page["applicability"]) or page["applicability"] == []
    # Nobody has recorded checking it: it says it is an example no lawyer has reviewed.
    assert insurer["validation"] is None and "no lawyer has checked" in insurer["validation_says"]
    assert err(send(r, "/v1/obligations/validations", {"pack": "insurer-example", "version": "2026.1", "checked_ref": "x"}, CCO)) == (403, "forbidden")
    checked = ok(send(r, "/v1/obligations/validations",
                      {"pack": "insurer-example", "version": "2026.2", "checked_ref": "Legal file LF-2026-118"}, LEGAL))
    now = only(p for p in checked["packs"] if p["id"] == "insurer-example")
    assert now["validation"]["checked_ref"] == "Legal file LF-2026-118" and now["validation"]["recorded"]["by"] == LEGAL
    assert "DeputyGuard checked nothing" in now["validation_says"] and "not legal advice" in now["validation_says"]
    # Switched on, the prompt goes away.
    ok(activate(r, "insurer-example", "2026.2"))
    assert obligations(r)["next_step"] is None


def test_g085_an_exemption_is_counsels_record_with_where_the_basis_is_kept_and_it_stops_no_clock(r):
    from test_dg03c import clock, fact, incident, obligations, ready, record
    ready(r, "adviser", "adviser-example")
    r.clock.set("2026-12-28T17:00:00Z")
    opened = incident(r, "adviser-example", event="unauthorized_access")
    ok(record(r, opened, "Our own ticket", facts=[fact("provider_aware", "2026-12-28T09:00:00-05:00")]))
    body = {"pack": "adviser-example", "key": "provider-notice", "basis_ref": "Legal file LF-2026-120", "review_by": "2027-03-31"}
    assert err(send(r, "/v1/obligations/exemptions", body, CCO)) == (403, "forbidden")
    assert err(send(r, "/v1/obligations/exemptions", {**body, "key": "no-such"}, LEGAL)) == (404, "not_found")
    assert err(send(r, "/v1/obligations/exemptions", {**body, "basis_ref": ""}, LEGAL)) == (400, "invalid_request")
    made = ok(send(r, "/v1/obligations/exemptions", body, LEGAL))
    row = only(o for o in made["obligations"] if o["key"] == "provider-notice")
    assert row["exemption"]["basis_ref"] == "Legal file LF-2026-120" and row["exemption"]["review_by"] == "2027-03-31"
    assert row["exemption"]["recorded"]["by"] == LEGAL and "not a legal conclusion" in row["exemption"]["says"]
    assert "stops no clock" in row["exemption"]["says"]
    assert err(send(r, "/v1/obligations/exemptions", body, LEGAL)) == (409, "already_recorded")
    # The clock that was running is still running: only counsel's decision on that clock ends it.
    assert clock(read(r, f"/v1/incidents/{opened['id']}", CCO), "provider-notice")["status"] == "running"
    assert all(o["exemption"] is None for o in obligations(r)["obligations"] if o["key"] != "provider-notice")
    gone = ok(send(r, "/v1/obligations/exemptions", {"pack": "adviser-example", "key": "provider-notice", "state": "withdrawn"}, LEGAL))
    assert only(o for o in gone["obligations"] if o["key"] == "provider-notice")["exemption"] is None
    assert err(send(r, "/v1/obligations/exemptions", {"pack": "adviser-example", "key": "provider-notice", "state": "withdrawn"}, LEGAL)) == (409, "no_exemption")


# --- in a browser ------------------------------------------------------------------------------------------------

BROWSER_PHASES = ("routes", "matter", "notices", "rules", "incident", "sample")


def _before_phase(world, phase: str) -> None:
    """What happens on the server's side between two phases, where no browser request reaches."""
    if phase == "routes":
        # A second operator's own workspace uses the destination the first is about to choose as its backup.
        other = create(world, OP2, name="Kestrel Dental")
        plan(world, other, "Professional")
        ok(send(world, "/v1/notifications/routes", {"expected_revision": 0, **{f"primary_{k}": v for k, v in SLACK.items()}}, OP2))
    if phase == "matter":
        # The chat app is removed from the primary conversation. Only the simulated destination knows.
        world.service.workspace.notify.sinks["teams"].uninstall("19:finance-ops@thread.v2")
    if phase == "notices":
        ok(send(world, "/v1/outbox", {"key": "handoff:demo-1", "to": "Cy Okoro", "about": "Payroll runner: remove its schedule",
                                      "text": "Please remove the schedule of Payroll runner and tell me when it is done.",
                                      "step": "sent", "method": "chat"}))


@pytest.fixture(scope="module")
def seen():
    """The changed screens, driven in headless Chrome on loopback, one phase after another over one store.

    The workspace is set up here, on the server's side: nothing a browser can send adds a person, chooses a plan
    or starts a collection. A phase that does not finish fails only the tests that read it.
    """
    import subprocess
    import threading
    import time

    import uvicorn

    from deputyguard.rest import create_app

    from conftest import APP, CHROME, NODE, _Failed, free_port
    from test_dg02 import op_world
    from test_dg02c import staffed
    from test_dg04 import build

    if not (NODE and CHROME):
        pytest.skip("needs Node 20+ and a local Chrome or Chromium (set DEPUTYGUARD_CHROME to its path)")
    world, port = staffed(build(op_world())), free_port()
    workspace, client = world.ws, world.client
    accounts.name_person(world.store, LEGAL, "Priya Raman")
    server = uvicorn.Server(uvicorn.Config(create_app(world.store, world.service), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    found = {"world": world, "workspace": workspace, "client": client}
    try:
        for phase in BROWSER_PHASES:
            _before_phase(world, phase)
            run = subprocess.run([NODE, str(APP / "web-tests" / "browser-check.mjs"), f"http://127.0.0.1:{port}", CHROME,
                                  f"legal:{phase}"], capture_output=True, text=True, timeout=300)
            found[phase] = json.loads(run.stdout) if run.returncode == 0 else _Failed(run.stderr[-3000:] or run.stdout[-3000:])
        yield found
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def clean(phase: dict) -> bool:
    """No dead control, no console error and no request to anywhere but this server."""
    return phase["dead_controls"] == [] and phase["console_errors"] == [] and phase["requests_elsewhere"] == []


def test_browser_counsel_places_a_wider_hold_copies_the_notice_and_records_by_hand_that_a_custodian_was_told(seen):
    m = seen["matter"]
    assert clean(m), (m["dead_controls"], m["console_errors"], m["requests_elsewhere"])
    # G-061: every field of the form has a label, in three named parts.
    assert m["form_parts"] == ["What it covers", "Custodians: who holds it", "What they are told"]
    for label in ("System of this workspace", "Kind 1", "Name 1", "What must be kept, separated by commas",
                  "Period covered: from", "to", "System 1", "Custodian 1", "Written instruction, in a line (optional)"):
        assert label in m["form_labels"], label
    # Found in the second round: a custodian typed with no place named was dropped and the hold placed without them.
    assert m["custodian_without_place"]["holds"] == 0
    assert "Custodian 1" in m["custodian_without_place"]["says"] and "where" in m["custodian_without_place"]["says"]
    assert m["system_options"][0] == "No system of this workspace"
    assert any(o.startswith("Payroll runner (A-2)") for o in m["system_options"])
    assert "Mailbox: ap@hale.example" in m["scope"] and "Indexa search logs" in m["scope"]
    assert "restricts nothing about them" in m["scope"]
    assert any(f.startswith("Period covered") and "Thu 1 Jan 2026 to Tue 30 Jun 2026" in f for f in m["facts"])
    assert any(f.startswith("Written instruction") for f in m["facts"])
    # G-060: every custodian starts at "Not yet sent"; the notice is there to copy; told is a person's record.
    assert m["hold_state"] == "In force" and m["bindings"] == ["Not yet sent", "Not yet sent"]
    assert m["copy_buttons"] == ["Copy notice", "Copy notice"]
    assert "Payroll runner" in m["notice"] and "2026-044" not in m["notice"] and "Supplier dispute" not in m["notice"]
    assert "DeputyGuard sends nothing" in m["notices_say"]
    assert sorted(m["bindings_after"]) == ["Not yet sent", "Told, no answer yet"]
    assert any("Told: Priya Raman, Counsel, by email" in line and "not verified" in line and "Sent from my own mailbox" in line
               for line in m["record_after"])
    assert m["custody"][:3] == ["Done", "Not yet", "Not yet"]
    # G-064 and G-093: the matter's own details and its chronology, for counsel only.
    assert m["learned_on"] == "Sun 20 Dec 2026"
    assert "hold" in m["chronology_text"].lower() and "Priya Raman" in m["chronology_text"]
    # G-090: the outbox slot draws text to copy and a state a person records. Nothing is sent.
    assert "2026-044" not in m["outbox_text"] and m["outbox_copy"] == "Copy message"
    assert m["outbox_before"].startswith("Not sent") and "Sent by Priya Raman" in m["outbox_after"]
    assert "sends nothing" in m["outbox_says"]
    assert "POST /v1/outbox" in m["writes"] and "POST /v1/matters/{id}/custodian-steps" in m["writes"]
    assert "POST /v1/matters/{id}/scoped-holds" in m["writes"]
    # Only counsel sees the title; IT sees the neutral block.
    assert m["counsel_sees_title"] is True and m["it_sees_title"] is False
    assert m["it_restriction"] and "Supplier" not in m["it_restriction"]
    assert m["it_matter_page"] != TITLE


def test_browser_a_route_is_named_belongs_to_one_workspace_and_a_shared_destination_is_reported(seen):
    v = seen["routes"]
    assert clean(v), (v["dead_controls"], v["console_errors"], v["requests_elsewhere"])
    assert v["belongs"].startswith("These routes belong to Hale & Co only.") and v["says_nothing_sent"] is True
    assert v["saved"] == ["Not tested", "Not tested"] and "team and channel not named" in v["unnamed"]
    # G-097: client, team and channel by name, with the identifiers beneath and who typed the names.
    assert v["named"] == "Hale & Co · Teams · Finance · finance-ops"
    assert "19:finance-ops@thread.v2" in v["ids"] and "not verified" in v["names_say"]
    # The destination another workspace also uses is reported, and that workspace is not named.
    assert v["clash"].startswith("Used by two workspaces.") and "Kestrel" not in v["clash"]
    assert "not named" in v["all_routes"] and "Kestrel" not in v["all_routes"]
    # G-096: a role's own route, tried first; the picture and the table beneath say the same.
    assert v["own_before"] == "Not tested"
    own = only(row for row in v["audience_rows"] if row.startswith("Security"))
    assert "security-duty@company.test" in own and "Tested and accepted" in own
    assert any(row.startswith("Compliance") and "None. The workspace's routes are used." in row for row in v["audience_rows"])
    assert any(row.startswith("Counsel") and "Never handed to a route." in row for row in v["audience_rows"])
    for word in ("Security on call's own", "Primary route", "Backup route", "Workbench, in DeputyGuard", "Counsel", "never handed to a route"):
        assert word in v["picture"], word
    assert v["picture"].count("Counsel") == 1
    assert "The table shows the same" in v["picture_label"]
    assert [row[:7] for row in v["route_table"]] == ["Primary", "BackupH", "Securit"]
    assert any("No quiet hours are set." in line for line in v["settings_before"])
    assert any("Quiet hours 22:00-07:00" in line for line in v["settings_after"])
    assert any("weekly" in line and "no digest is sent" in line for line in v["settings_after"])
    assert {"POST /v1/notifications/route-names", "POST /v1/notifications/audience-routes",
            "POST /v1/notifications/audience-routes/test", "POST /v1/settings"} <= set(v["writes"])


def test_browser_a_failed_route_is_marked_and_a_notice_says_where_it_went_and_who_has_seen_it(seen):
    n = seen["notices"]
    assert clean(n), (n["dead_controls"], n["console_errors"], n["requests_elsewhere"])
    # G-097: the route whose last delivery failed no longer reads "Tested and accepted".
    assert n["primary_mark"] == "Last delivery failed" and n["primary_failing"].startswith("Last delivery failed.")
    assert n["fallback_mark"] == "Tested and accepted"
    # G-098: what happened, in a sentence that says nothing was sent.
    assert n["attempts"] == ["Teams · failed: app not installed", "Slack · accepted"]
    assert n["notice_state"] == "Notice delivered to Slack (backup; Teams failed). Simulated: nothing was sent."
    assert "What happened" in n["columns"] and "Seen" in n["columns"]
    assert n["notice_cells"][-1] == "Not yet marked as seen"
    # G-090: a message a person sent by hand is listed with its state. Counsel's own message is not shown to IT.
    assert len(n["by_hand"]) == 1 and "Payroll runner: remove its schedule" in n["by_hand"][0]
    assert "Sent by" in n["by_hand"][0] and "not verified" in n["by_hand"][0] and "incident" not in n["by_hand"][0]
    assert n["attention_before"] == "Not yet marked as seen" and n["attention_button"] == "Mark as seen"
    assert n["attention_after"].startswith("Seen by ")
    # G-089: nothing on Today is tagged "Normal".
    assert "Normal" not in n["priorities"]


def test_browser_the_profile_form_says_what_will_change_and_the_page_says_who_can_switch_a_rule_set_on(seen):
    v = seen["rules"]
    assert clean(v), (v["dead_controls"], v["console_errors"], v["requests_elsewhere"])
    # G-045: what saving would change is listed before it is saved, one line per field that differs.
    assert v["changes_none"] == ["Kind of entity: Not recorded becomes Insurer."]      # the form's first choice, said
    assert v["changes_first"] == ["Kind of entity: Not recorded becomes Investment adviser.",
                                  "Time zone: Not recorded becomes America/New_York.",
                                  "Jurisdictions: none becomes US-NY.",
                                  "Responsible official: Nobody named becomes Ana Ruiz."]
    assert v["official_shown"] == "Ana Ruiz" and v["changes_one"] == ["Time zone: America/New_York becomes America/Chicago."]
    assert "Responsible officialAna Ruiz" in v["profile_after"] and v["keeps"] is True
    assert v["changes_clear"] == ["Responsible official: Ana Ruiz becomes nobody: the named official is removed."]
    # G-085: a matching rule set exists and is not on; who can switch it on; a message to send them by hand.
    assert "exists and is not switched on" in v["next_step"] and "Only counsel can switch one on" in v["next_step"]
    assert "Counsel here: Priya Raman" in v["next_step"]
    assert "Only counsel can switch it on" in v["next_message"] and v["next_buttons"] == ["Copy message", "Record this"]
    assert "You hold the counsel role here." in v["counsel_next"] and v["next_gone"] is True
    assert all("That decides nothing" in line for line in v["place_match"]) and "Written around: US-NY." in v["place_match"][0]
    assert "Example rule sets" in v["headings"] and "Which systems a rule set reaches" in v["headings"]
    assert v["says_pack"] is False                                   # the page no longer says "pack"
    assert "Checked" in v["checked"] and "by Priya Raman, Counsel" in v["checked"] and "object" not in v["checked"]
    assert "DeputyGuard checked nothing" in v["checked"] and "not legal advice" in v["checked"]
    assert v["exemption"].startswith("Treated as exempt by counsel") and "not a legal conclusion" in v["exemption"]
    assert "stops no clock" in v["exemption"] and "LF-2026-120" in v["exemption"]
    assert {"POST /v1/obligations/validations", "POST /v1/obligations/exemptions"} <= set(v["writes"])


def test_browser_an_incident_has_an_account_a_countdown_a_chronology_and_every_date_sits_on_one_axis(seen):
    v = seen["incident"]
    assert clean(v), (v["dead_controls"], v["console_errors"], v["requests_elsewhere"])
    # G-092, G-094: the security lead records a provider's incident in plain terms, with no rule set and no clock.
    assert v["plain_next"].startswith("This incident has no rule set, so it has no clocks.")
    assert "not a statement that nothing is due" in v["plain_next"] and v["plain_clocks"] == "No rule set, so no clock."
    assert v["plain_account"][1] == "Whose incidentA provider's: Paywell (synthetic vendor)"
    assert v["plain_account"][2] == "Systems affectedPayroll runner" and v["plain_account"][3] == "Client information involvedYes"
    assert "not verified" in v["account_says"] and "no finding of fact" in v["account_says"]
    assert len(v["plain_chronology"]) == 2 and "Incident INC-0001 opened." in v["plain_chronology"][0]
    # Under a rule set, with a fact: the next date, how long is left, its owner and who would send.
    assert v["systems_kept"] == "Systems affectedPayroll runner"     # a field left as it was kept its value
    assert v["next"].startswith("Next legal date: in 71 h.") and "under Clocks" in v["next"]
    assert "Owner: Cy Okoro." in v["next"] and "sent by Ana Ruiz" in v["next"] and "DeputyGuard sends nothing." in v["next"]
    # G-093: the fact sits where it happened, before the record of opening; what is due follows the line for now.
    assert "The provider's awareness." in v["chronology"][0] and "Incident INC-0001 opened." in v["chronology"][1]
    assert v["chronology"][-1].startswith("13:00Due. Legal due:") and "Not a legal date." in v["chronology"][-2]
    assert v["chronology_now"] == ["Now: Mon 28 Dec 2026, 14:00"]
    # G-087: the axis, with the internal target hollow, and the same dates in a table beneath. The old strip stays.
    assert "table beneath lists the same dates" in v["axis_label"] and v["strip"] is True
    assert [flag.split(":")[0] for flag in v["axis_flags"]] == ["Internal target", "Legal date"]
    assert v["axis_hollow"] == [v["axis_flags"][0]]
    assert "Internal target" in v["axis_rows"][0] and "Legal date" in v["axis_rows"][1] and "Cy Okoro" in v["axis_rows"][1]
    # G-064: only counsel is shown that the incident is linked to a matter.
    assert "M-0001" in v["counsel_matters"] and "Only counsel sees this." in v["counsel_matters"]
    assert v["security_sees_matters"] is False and v["compliance_sees_matters"] is False
    # G-088, as the owner's review changed it: the workbench tells IT and the reviewer nothing of a legal date, and
    # IT still cannot open the incident. The neutral read itself stays, and is tested over REST above. The role that
    # works the date reads it once, in the alerts strip.
    assert v["it_line"] is None and v["reviewer_line"] is None
    assert v["it_legal_words"] is False and v["reviewer_legal_words"] is False
    assert v["compliance_alert"].startswith("Legal deadline") and "Thu 31 Dec 2026, 07:00" in v["compliance_alert"]
    assert v["it_incident_page"] == "Not available"
    assert "POST /v1/incident-reports" in v["writes"] and "POST /v1/incidents/{id}/account" in v["writes"]


def test_browser_the_read_only_sample_shows_every_kind_of_date_and_notices_to_copy_and_records_nothing(seen):
    v = seen["sample"]
    assert clean(v), (v["dead_controls"], v["console_errors"], v["requests_elsewhere"])
    # G-087: legal dates, internal targets, documents asked for and an exception, each named for what it is.
    assert {"Legal date", "Internal target", "Document asked for", "Exception due"} <= set(v["kinds"])
    assert any(flag.startswith("Document asked for: EX-17") for flag in v["axis_flags"])
    assert any(flag.startswith("Exception due: EXC-0001") for flag in v["axis_flags"])
    assert v["cco_buttons"] == ["Show"]                              # nothing to record in a sample
    # G-088, as the owner's review changed it: the sample's IT sign-in is told nothing of a legal date.
    assert v["it_line"] is None and v["it_legal_words"] is False
    # G-060: custodians in three different states, and the notice is there to copy. A sample records nothing.
    assert v["matter_columns"][3:5] == ["Custodians told", "Confirmed from a file"]
    assert "Not yet sent" in v["bindings"] and "Confirmed from a file" in v["bindings"]
    # "Go to the notices" only scrolls to them: the next step is drawn in a sample now (DEMO-1), and what records is shut.
    assert v["counsel_buttons"] == ["Go to the notices", "Copy message", "Copy notice", "Print or save as PDF"] and v["preserves"] is True
    assert v["writes"] == []
