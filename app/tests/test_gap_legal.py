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
