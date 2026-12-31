"""The Today queue: five default rules, grouped and ordered, with source health always visible."""
from __future__ import annotations

import json

from deputyguard import smb_fixture as fx
from deputyguard import synthetic as syn

from conftest import only
from smbkit import (D1, D2, D3, T0, TECH, W, all_findings, apps_run, card, changes, declare, devices_run, found,
                    grants_run, mapped, platform_run, products, refresh, register, roster_run, runtime_run,
                    scheduler_run, smb_world, sw, today, wf)

CLAUDE = "Claude desktop app"


def first_inventory():
    world = smb_world()
    software = [sw(n, "Claude", "Anthropic") for n in range(1, 7)]
    software += [sw(n, "Ollama", "Ollama") for n in (7, 8)] + [sw(n, "ChatGPT", "OpenAI") for n in (1, 2, 3)]
    world.load(W, devices_run("dev-1", D1, software))
    return world, software


# --- rule: unreviewed AI ---------------------------------------------------------------------

def test_first_import_is_a_baseline_not_a_list_of_new_alerts():
    world, _ = first_inventory()
    page = today(world)

    assert page["needs_decision"] == []
    assert page["baseline_review"]["count"] == 3
    assert all(f["baseline"] is True and f["rule"] == "unreviewed_ai" for f in page["baseline_review"]["findings"])
    assert changes(world) == []
    assert "new" not in page["baseline_review"]["title"].lower()


def test_six_installations_make_one_grouped_review_with_six_records():
    world, _ = first_inventory()
    finding = only(found(today(world), "unreviewed_ai", CLAUDE))

    assert finding["supporting_records"] == 6
    assert len(finding["evidence"]) == 6
    records = [world.evidence(TECH, e) for e in finding["evidence"]]
    assert {r["kind"] for r in records} == {"installation_seen"}
    assert sorted(r["subject"]["native"]["id"] for r in records) == [f"dev-{n:03d}" for n in range(1, 7)]
    product = only(p for p in products(world) if p["name"] == CLAUDE)
    assert product["installations"]["count"] == 6
    assert product["finding_id"] == finding["id"]


def test_a_product_that_appears_after_the_baseline_is_one_decision():
    world = smb_world()
    base = [sw(n, "ChatGPT", "OpenAI") for n in (1, 2, 3)]
    new = base + [sw(n, "Perplexity", "Perplexity AI", team="Advisory") for n in range(10, 16)]
    world.load(W, devices_run("dev-1", D1, base), devices_run("dev-2", D2, new))

    finding = only(today(world)["needs_decision"])
    assert (finding["rule"], finding["baseline"], finding["supporting_records"]) == ("unreviewed_ai", False, 6)
    assert "6 devices" in finding["title"] and finding["next_step"] == "Triage product once"
    assert finding["first_seen"] == D2
    assert only(c for c in changes(world, since=D1) if c["type"] == "product_appeared")["subject"]["name"] == "Perplexity"

    before = today(world)
    world.load(W, devices_run("dev-2", D2, new))                 # the same file again
    assert today(world) == before
    world.load(W, devices_run("dev-3", D3, new))                 # next week, nothing changed
    again = only(today(world)["needs_decision"])
    assert (again["id"], again["first_seen"]) == (finding["id"], D2)


def test_a_reinstall_does_not_raise_the_same_review_again():
    world = smb_world()
    world.load(W, devices_run("dev-1", D1, [sw(1, "Claude", "Anthropic"), sw(2, "ChatGPT", "OpenAI")]))
    original = only(found(today(world), "unreviewed_ai", CLAUDE))

    world.load(W, devices_run("dev-2", D2, [sw(2, "ChatGPT", "OpenAI")]))
    missing_once = only(found(today(world), "unreviewed_ai", CLAUDE))
    world.load(W, devices_run("dev-3", D3, [sw(1, "Claude", "Anthropic"), sw(2, "ChatGPT", "OpenAI")]))
    back = only(found(today(world), "unreviewed_ai", CLAUDE))

    # One snapshot without it is not removal: the review stays open and says what is unconfirmed.
    assert missing_once["id"] == original["id"] and missing_once["unknowns"]
    assert (back["id"], back["baseline"]) == (original["id"], True)
    assert today(world)["needs_decision"] == []


def test_aggregate_export_never_becomes_device_assignments():
    world = smb_world()
    world.load(W, apps_run("apps-1", D1, ("Otter.ai", 6), ("ChatGPT", 17)))
    page = today(world)
    otter = only(p for p in products(world) if p["name"] == "Otter.ai")
    finding = only(found(page, "unreviewed_ai", "Otter.ai"))

    assert otter["installations"] == {"count": 0, "missing_unconfirmed": 0, "teams": {}, "devices": []}
    assert only(otter["reported"])["device_count"] == 6
    assert world.service.projection(W).nodes == {}            # no device was invented
    assert (page["summary"]["devices_managed"], page["summary"]["devices_reporting"]) == (None, None)
    assert finding["supporting_records"] == 1 and "6 devices" in finding["title"]
    assert any("count" in u and "device" in u for u in finding["unknowns"])

    # A device-level source adds its own records. The two grains are shown side by side, never summed.
    world.load(W, devices_run("dev-1", D1, [sw(n, "ChatGPT", "OpenAI") for n in range(1, 15)]))
    chatgpt = only(p for p in products(world) if p["name"] == "ChatGPT desktop app")
    assert chatgpt["installations"]["count"] == 14
    assert only(chatgpt["reported"])["device_count"] == 17


def test_unreviewed_is_not_a_violation_and_approval_can_be_for_one_team():
    world = smb_world()
    approve = syn.product_reviewed("approve:copilot", T0, "github-copilot", "approved", teams=["IT"])
    it_only = [sw(40, "GitHub Copilot", "GitHub", team="IT"), sw(41, "GitHub Copilot", "GitHub", team="IT")]
    world.load(W, register(approve), devices_run("dev-1", D1, it_only + [sw(1, "Claude", "Anthropic")]))

    page = today(world)
    assert found(page, "unreviewed_ai", "GitHub Copilot") == []
    assert "violation" not in json.dumps(page).lower()
    assert only(found(page, "unreviewed_ai", CLAUDE))["confidence"] == "confirmed"

    world.load(W, devices_run("dev-2", D2, it_only + [sw(1, "Claude", "Anthropic"),
                                                      sw(20, "GitHub Copilot", "GitHub", team="Tax")]))
    outside = only(found(today(world), "unreviewed_ai", "GitHub Copilot"))
    copilot = only(p for p in products(world) if p["name"] == "GitHub Copilot")

    assert (outside["variant"], outside["baseline"], outside["supporting_records"]) == (
        "outside_approved_scope", False, 1)
    assert "Tax" in outside["title"]
    assert copilot["approval"]["status"] == "approved" and copilot["approval"]["teams"] == ["IT"]
    assert copilot["installations"]["teams"] == {"IT": 2, "Tax": 1}


# --- rule: owner missing ------------------------------------------------------------------------

def owners_world():
    world = smb_world()
    world.load(
        W,
        register(
            declare("A-1", "Left", business_owner="Jordan Avery", business_owner_ref="p-1"),
            declare("A-2", "Nobody"),
            declare("A-3", "Name only", business_owner="Jordan Avery"),
            declare("A-4", "Fine", business_owner="Sam Whitaker", business_owner_ref="p-2"),
            declare("A-5", "Leaving", business_owner="Morgan Ellis", business_owner_ref="p-3"),
            *[mapped(f"A-{n}", wf(f"wf-{n}")) for n in range(1, 6)]),
        roster_run("roster-1", D3, ("p-1", "Jordan Avery", "departed", "2026-11-30"),
                   ("p-2", "Sam Whitaker", "active", ""), ("p-3", "Morgan Ellis", "active", "2027-01-01")))
    return world


def test_owner_missing_distinguishes_left_absent_and_name_only():
    page = today(owners_world())
    left = only(found(page, "owner_missing", "Left"))
    nobody = only(found(page, "owner_missing", "Nobody"))
    name_only = only(found(page, "owner_missing", "Name only"))
    leaving = only(f for f in found(page, "owner_missing") if f["variant"] == "owner_leaving")

    assert (left["variant"], left["confidence"], left["next_step"]) == ("owner_left", "confirmed", "Transfer or retire")
    assert (nobody["variant"], nobody["next_step"]) == ("no_owner", "Assign an owner")
    # A matching name suggests a person. It does not identify one.
    assert (name_only["variant"], name_only["confidence"]) == ("owner_name_match", "potential")
    assert found(page, "owner_missing", "Fine") == []
    assert (leaving["subject"]["type"], leaving["subject"]["name"], leaving["due"]) == (
        "person", "Morgan Ellis", "2027-01-01")
    assert leaving["next_step"] == "Start offboarding"


def test_owner_missing_stays_open_when_the_old_owner_drops_off_the_roster():
    world = owners_world()
    remaining = (("p-2", "Sam Whitaker", "active", ""), ("p-3", "Morgan Ellis", "active", "2027-01-01"))
    world.load(W, roster_run("roster-2", "2026-12-28T09:00:00Z", *remaining),
               roster_run("roster-3", "2026-12-28T10:00:00Z", *remaining))

    left = only(found(today(world), "owner_missing", "Left"))
    assert left["variant"] == "owner_not_on_roster" and left["status"] == "open"


# --- rule: material access change ------------------------------------------------------------------

def access_world():
    world = smb_world()
    agent, mail = fx.runtime("agent", "agent-1"), fx.TOOL_MAIL
    base = [syn.seen("p", D1, agent, display_name="Helper"), syn.seen("p", D1, mail, "tool", display_name="Mail connector"),
            syn.relation("p:reads", D1, agent, "READS", fx.FS_INVOICES)]
    grant = [syn.seen("g", D1, fx.EXTERNAL, "external_party", display_name="Recipients outside the company"),
             syn.seen("g", D1, fx.FS_INVOICES, "store", display_name="Invoices folder"),
             syn.relation("g:send", D1, mail, "SENDS_TO", fx.EXTERNAL, rights=["send"])]
    world.load(W, register(declare("H-1", "Helper", asset_type="agent", business_owner="Sam", business_owner_ref="p-2"),
                           mapped("H-1", agent)),
               roster_run("roster-1", D3, ("p-2", "Sam", "active", "")),
               platform_run("plat-1", D1, *base), grants_run("grants-1", D1, *grant))
    return world, agent, mail


def later(rows: list[dict], run_id: str, at: str) -> list[dict]:
    return [{**row, "event_id": f"{run_id}:{row['event_id']}", "occurred_at": at} for row in rows]


def test_a_new_path_to_external_send_is_one_change_and_potential_is_not_observed():
    world, agent, mail = access_world()
    assert found(today(world), "material_access_change") == []      # what was there at baseline is not a change

    base = [syn.seen("p", D2, agent, display_name="Helper"), syn.seen("p", D2, mail, "tool", display_name="Mail connector"),
            syn.relation("p:reads", D2, agent, "READS", fx.FS_INVOICES)]
    bound = base + [syn.relation("p:delegates", D2, agent, "DELEGATES_TO", mail)]
    world.load(W, platform_run("plat-2", D2, *later(bound, "plat-2", D2)))
    change = only(found(today(world), "material_access_change", "Helper"))

    assert "send outside the company" in change["title"]
    assert (change["confidence"], change["first_seen"], change["baseline"]) == ("potential", D2, False)
    assert "No sending has been observed" in change["detail"]
    assert change["next_step"] == "Decide on new access"

    # A partial page that omits the binding resolves nothing, and says it cannot recheck.
    world.load(W, platform_run("plat-3", D3, *later(base, "plat-3", D3), complete=False,
                               reason_codes=["page_failure"]))
    partial = only(found(today(world), "material_access_change", "Helper"))
    assert (partial["id"], partial["status"]) == (change["id"], "cannot_recheck")

    # Observed sending is a different, stronger fact.
    world.load(W, runtime_run("rt-1", D3, syn.activity("rt-1:send", D3, mail, "send", fx.EXTERNAL,
                                                       bridge=syn.bridge("run_id", agent))))
    sent = only(found(today(world), "material_access_change", "Helper"))
    assert sent["confidence"] == "confirmed" and "Sending was observed" in sent["detail"]


def test_a_change_resolves_only_on_confirmed_removal():
    world, agent, mail = access_world()
    base = [syn.seen("p", D2, agent, display_name="Helper"), syn.seen("p", D2, mail, "tool", display_name="Mail connector"),
            syn.relation("p:reads", D2, agent, "READS", fx.FS_INVOICES)]
    bound = base + [syn.relation("p:delegates", D2, agent, "DELEGATES_TO", mail)]
    world.load(W, platform_run("plat-2", D2, *later(bound, "plat-2", D2)),
               platform_run("plat-3", "2026-12-27T08:00:00Z", *later(base, "plat-3", "2026-12-27T08:00:00Z")))
    assert len(found(today(world), "material_access_change", "Helper")) == 1       # missing once: still open

    world.load(W, platform_run("plat-4", D3, *later(base, "plat-4", D3)))
    assert found(today(world), "material_access_change", "Helper") == []           # missing twice: removed


# --- rules: exit incomplete, retired activity returned ---------------------------------------------------

RETIRED_AT = "2026-12-10T16:00:00Z"


def retired_world(*, job_state: str = "enabled", scheduler: bool = True, now: str = "2026-12-28T14:00:00Z"):
    """An asset recorded as retired whose platform record is gone from two complete exports."""
    world = smb_world(now)
    bot = fx.runtime("agent", "agent-old")
    world.load(
        W,
        register(declare("OLD-1", "Old Bot", asset_type="agent", business_owner="Sam", business_owner_ref="p-2"),
                 mapped("OLD-1", bot)),
        register(declare("OLD-1", "Old Bot", asset_type="agent", business_owner="Sam", business_owner_ref="p-2",
                         lifecycle="retired", at=RETIRED_AT), run_id="reg-2", at=RETIRED_AT),
        roster_run("roster-1", D3, ("p-2", "Sam", "active", "")),
        platform_run("plat-1", D1, syn.seen("plat-1", D1, bot, display_name="Old Bot")),
        platform_run("plat-2", "2026-12-27T08:00:00Z"), platform_run("plat-3", D3),
        grants_run("grants-1", D3))
    if scheduler:
        world.load(W, scheduler_run("sched-1", D3, ("task-old", bot, job_state)))
    refresh(world, D3, "apps", "devices", "runtime")
    return world


def check(world, obligation: str) -> dict:
    return only(c for c in card(world, "OLD-1")["if_turned_off"]["exit_checks"] if c["obligation"] == obligation)


def test_removing_the_agent_record_while_its_job_is_enabled_blocks_closure():
    world = retired_world()
    finding = only(found(today(world), "exit_incomplete", "Old Bot"))

    assert "still has a scheduled job" in finding["title"]
    assert (finding["next_step"], finding["status"], finding["confidence"]) == ("Finish retiring it", "open", "confirmed")
    assert check(world, "runtime")["status"] == "met"          # the record is gone, confirmed by two exports
    assert check(world, "execution")["status"] == "open"       # and it can still be started
    assert card(world, "OLD-1")["if_turned_off"]["verification"] == "open"


def test_all_checks_met_from_current_sources_is_clear_in_scope_only():
    world = retired_world(job_state="disabled")
    turned_off = card(world, "OLD-1")["if_turned_off"]

    assert found(today(world), "exit_incomplete") == []
    assert {c["obligation"]: c["status"] for c in turned_off["exit_checks"]}["execution"] == "met"
    assert turned_off["verification"] == "clear_in_scope"
    assert turned_off["blocked_by"] == []


def test_an_absent_feed_blocks_verification():
    world = retired_world(scheduler=False)
    finding = only(found(today(world), "exit_incomplete", "Old Bot"))
    turned_off = card(world, "OLD-1")["if_turned_off"]

    assert (finding["status"], finding["confidence"]) == ("cannot_recheck", "unknown")
    assert check(world, "execution")["status"] == "unverified"
    assert turned_off["verification"] == "blocked"
    assert "Scheduler export" in turned_off["blocked_by"]
    waiting = {w["boundary"]: w["status"] for w in today(world)["waiting_for_evidence"]}
    assert waiting["Scheduler export"] == "never_collected"


def test_a_stale_source_blocks_the_check_and_keeps_the_last_good_state():
    world = retired_world(job_state="disabled")
    world.clock.set("2026-12-31T14:00:00Z")      # three days later, nothing refreshed
    finding = only(found(today(world), "exit_incomplete", "Old Bot"))
    execution = check(world, "execution")

    assert finding["status"] == "cannot_recheck"
    assert execution["status"] == "unverified"
    assert execution["resource"]["native"]["id"] == "task-old"    # last good state is still shown
    assert card(world, "OLD-1")["if_turned_off"]["verification"] == "blocked"


def test_activity_after_retirement_reopens_without_touching_the_original_record():
    world = retired_world(job_state="disabled")
    bot = fx.runtime("agent", "agent-old")
    retired_record = world.evidence_id(W, f"declare:OLD-1:{RETIRED_AT}")
    before = world.evidence(TECH, retired_record)
    world.load(W, runtime_run(
        "rt-1", D3,
        syn.activity("rt-1:early", "2026-12-09T02:00:00Z", fx.SVC_EXPENSE, "read", fx.FS_RECEIPTS,
                     bridge=syn.bridge("run_id", bot)),
        syn.activity("rt-1:late", "2026-12-21T02:00:00Z", fx.SVC_EXPENSE, "read", fx.FS_RECEIPTS,
                     bridge=syn.bridge("run_id", bot))))

    finding = only(found(today(world), "retired_activity_returned", "Old Bot"))

    assert finding["consequence"] == "high" and finding["next_step"] == "Reopen and investigate"
    assert finding["evidence"] == [world.evidence_id(W, "rt-1:late")]      # the earlier run is not a recurrence
    assert finding["last_confirmed"] == "2026-12-21T02:00:00Z"
    assert world.evidence(TECH, retired_record) == before
    assert before["details"]["lifecycle"] == "retired"


# --- source health and the seeded workspace ------------------------------------------------------------

def test_source_health_is_always_shown_and_never_a_zero():
    world = smb_world()
    page = today(world)

    assert {w["status"] for w in page["waiting_for_evidence"]} == {"never_collected"}
    assert len(page["waiting_for_evidence"]) == 8
    assert page["context"]["coverage_complete"] is False
    assert page["summary"]["last_import_at"] is None
    assert page["needs_decision"] == [] and page["baseline_review"] is None


def test_seeded_accounting_firm_queue(demo):
    page = today(demo, "acct-tech")
    queue = {(f["rule"], f["variant"], f["subject"]["name"]) for f in page["needs_decision"]}
    rank = {"high": 0, "medium": 1, "low": 2}

    assert queue == {
        ("owner_missing", "owner_left", "Payroll helper"),
        ("owner_missing", "owner_leaving", "Morgan Ellis"),
        ("owner_missing", "no_owner", "Month-end reconciliation script"),
        ("material_access_change", "external_send", "Invoice Assistant"),
        # The register entry was removed on 22 December. The schedule is still enabled and it ran twice since.
        ("exit_incomplete", "execution", "Invoice Assistant"),
        ("retired_activity_returned", "after_removal", "Invoice Assistant"),
        ("exit_incomplete", "execution", "Expense Bot"),
        ("retired_activity_returned", None, "Expense Bot"),
        ("unreviewed_ai", "new_product", "Perplexity"),
    }
    assert [rank[f["consequence"]] for f in page["needs_decision"]] == sorted(
        rank[f["consequence"]] for f in page["needs_decision"])
    assert page["baseline_review"]["count"] == 4
    assert sorted(f["subject"]["name"] for f in page["baseline_review"]["findings"]) == [
        "Claude desktop app", "Microsoft 365 Copilot", "Ollama", "Otter.ai"]
    assert {w["boundary"]: (w["status"], w["owner"]) for w in page["waiting_for_evidence"]} == {
        "Endpoint task inventory": ("degraded", "IT"),
        "Delegated access export": ("stale", "Directory administrator"),
        "Personal and unmanaged devices": ("not_connected", "IT")}
    assert "9 days ago" in only(w for w in page["waiting_for_evidence"] if w["status"] == "stale")["detail"]
    assert only(w for w in page["waiting_for_evidence"] if w["status"] == "degraded")["detail"].startswith(
        "FIN-14 did not report.")
    assert page["summary"] == {
        "ai_tools": 8, "automations": 3, "agents": 2, "candidates": 0, "devices_managed": 94,
        "devices_reporting": 81, "sources_overdue": 2, "last_import_at": "2026-12-28T08:10:00Z",
        "coverage_note": "81 of 94 managed devices reported. We don’t know what ran on the other 13."}
    perplexity = only(f for f in page["needs_decision"] if f["subject"]["name"] == "Perplexity")
    assert perplexity["supporting_records"] == 6 and "6 devices" in perplexity["title"]


def test_every_finding_says_what_it_rests_on_and_what_to_do_next(demo):
    page = today(demo, "acct-tech")

    assert page["context"]["workspace"] == {
        "id": "acct", "label": "Alder & Finch Accounting (sample workspace)", "synthetic": True,
        "edition": "Professional"}
    assert page["context"]["console"] == "/#/today"
    assert {s["label"] for s in page["context"]["sources"]} >= {"Staff roster", "Scheduler export"}
    for finding in all_findings(page):
        assert finding["id"].startswith("fnd_") and finding["title"] and finding["next_step"]
        assert finding["next_actions"] and all(a["console"].startswith("/#/") for a in finding["next_actions"])
        assert finding["evidence"], finding["title"]
        for evidence_id in finding["evidence"]:
            assert demo.evidence("acct-tech", evidence_id)["id"] == evidence_id
    ids = [f["id"] for f in all_findings(page)]
    assert len(ids) == len(set(ids))
