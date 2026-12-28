"""Deterministic projection: replay, ordering, absence, staleness and coverage."""
from __future__ import annotations

import json
import random

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deputyguard import synthetic as syn

from conftest import (D27, D28, D28_NOON, World, agent_by_key, base_runs, bot, declare, mapping,
                      mini_tenant, only, registry, scope_coverage, seen, seeded_world, snapshot)

T1_RUNS = syn.demo_runs()["t1"]


def runtime_of(page: dict, native_id: str) -> dict:
    return only(d["runtime"] for a in page["agents"] for d in a["deployments"]
                if d["runtime"]["native"]["id"] == native_id)


# --- replay and ordering ----------------------------------------------------

def test_replay_twice_gives_the_same_projection():
    first, second = seeded_world(), seeded_world()
    # A different ingestion time must not change what the evidence means.
    third = World().add_tenant(syn.demo_tenants()[0])
    third.load("t1", *T1_RUNS, received_at="2027-02-01T00:00:00Z")

    assert first.digest("t1") == second.digest("t1") == third.digest("t1")
    assert first.digest("t2") == second.digest("t2")
    assert first.digest("t1") != first.digest("t2")

    before = first.agents("t1-operator")
    first.load("t1", *T1_RUNS)  # replay everything into the same store
    assert first.agents("t1-operator") == before == second.agents("t1-operator")


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(order=st.permutations(range(len(T1_RUNS))), seed=st.integers(0, 2**16))
def test_arrival_order_never_changes_the_projection(order, seed):
    expected = _canonical_digest()
    rng = random.Random(seed)
    world = World().add_tenant(syn.demo_tenants()[0])
    for index in order:
        envelope = json.loads(json.dumps(T1_RUNS[index]))
        rng.shuffle(envelope["observations"])
        world.load("t1", envelope)

    assert world.digest("t1") == expected


_CANONICAL: list[str] = []


def _canonical_digest() -> str:
    if not _CANONICAL:
        world = World().add_tenant(syn.demo_tenants()[0])
        world.load("t1", *T1_RUNS)
        _CANONICAL.append(world.digest("t1"))
    return _CANONICAL[0]


def test_later_event_wins_even_when_it_arrives_first(world):
    older = snapshot("inv-1", D27, seen("inv-1", D27, bot(1), display_name="Claims Assistant", state="draft"))
    newer = snapshot("inv-2", D28, seen("inv-2", D28, bot(1), display_name="Claims Assistant", state="published"))

    world.load("tx", newer, older)

    runtime = runtime_of(world.agents("tx-op"), "bot-1")
    assert runtime["state"] == "published"
    assert runtime["first_observed_at"] == D27
    assert runtime["last_observed_at"] == D28


# --- absence is bounded by the source contract ---------------------------------

def test_object_missing_from_a_partial_run_is_not_absent(world):
    world.load("tx", *base_runs())
    partial = snapshot("inv-2", D28_NOON, seen("inv-2", D28_NOON, bot(2)),
                       complete=False, reason_codes=["page_failure"])

    report = only(world.load("tx", partial))
    page = world.agents("tx-op")
    runtime = runtime_of(page, "bot-1")
    inventory = scope_coverage(page["coverage"], "inv")

    assert report.complete is False
    assert runtime["presence"] == "observed"          # last good state is preserved
    assert runtime["observed_state"] == "unknown"     # but nobody may rely on it as current
    assert runtime["stale"] is True
    assert runtime["last_observed_at"] == D28         # with its original date
    assert inventory["status"] == "degraded"
    assert {"declared_incomplete", "source:page_failure"} <= set(inventory["reason_codes"])
    assert inventory["last_success_at"] == D28
    assert page["coverage"]["complete"] is False
    assert agent_by_key(page, "CA-1")["deployment_counts"] == {
        "observed": 0, "not_observed": 0, "unknown": 1, "disputed": 0}


def test_object_missing_from_complete_snapshots_is_not_observed_never_deleted(world):
    world.load("tx",
               snapshot("inv-1", D27, seen("inv-1", D27, bot(1)), seen("inv-1", D27, bot(2))),
               snapshot("inv-2", D28, seen("inv-2", D28, bot(1))))

    once = runtime_of(world.agents("tx-op"), "bot-2")
    assert (once["presence"], once["snapshots_missing"], once["disappearance_confirmed"]) == (
        "not_observed", 1, False)
    assert once["missing_since"] == D28
    assert once["last_observed_at"] == D27

    world.load("tx", snapshot("inv-3", D28_NOON, seen("inv-3", D28_NOON, bot(1))))
    page = world.agents("tx-op")
    twice = runtime_of(page, "bot-2")

    assert (twice["presence"], twice["snapshots_missing"], twice["disappearance_confirmed"]) == (
        "not_observed", 2, True)
    assert twice["missing_since"] == D28
    assert twice["observed_state"] == "not_observed"
    # The logical asset survives its platform record, and nothing is ever called deleted.
    assert len(page["agents"]) == 2
    assert "deleted" not in json.dumps(page)


def test_a_missing_sentinel_degrades_the_snapshot():
    sentinel = syn.ref("dataverse.bot", "bot-1")
    world = World().add_tenant(mini_tenant("tx", inv_sentinels=[sentinel]))
    world.load("tx", snapshot("inv-1", D27, seen("inv-1", D27, bot(1)), seen("inv-1", D27, bot(2))))

    report = only(world.load("tx", snapshot("inv-2", D28, seen("inv-2", D28, bot(2)))))
    page = world.agents("tx-op")

    assert report.complete is False
    assert "sentinel_missing" in report.reason_codes
    assert runtime_of(page, "bot-1")["presence"] == "observed"
    assert scope_coverage(page["coverage"], "inv")["status"] == "degraded"


def test_a_missing_partition_blocks_any_absence_claim():
    edr = syn.scope("edr", "edr.export", "fleet", "prod", ["inventory"], expected_partitions=["device-1", "device-2"])
    world = World().add_tenant(mini_tenant("tx", extra_scopes=[edr]))
    task = syn.ref("endpoint.scheduled_task", "task-9", instance="fleet", environment="prod")
    world.load("tx", snapshot("edr-1", D27, seen("edr-1", D27, task, "endpoint", partition="device-2"),
                              scope="edr", observed_partitions=["device-1", "device-2"]))

    # The collector says complete, but the device partition never reported.
    report = only(world.load("tx", snapshot("edr-2", D28, scope="edr", observed_partitions=["device-1"])))
    coverage = world.agents("tx-op")["coverage"]

    assert report.complete is False
    assert "partition_missing" in report.reason_codes
    assert scope_coverage(coverage, "edr")["status"] == "degraded"
    assert scope_coverage(coverage, "edr")["observed_partitions"] == ["device-1"]
    node = only(n for n in world.service.projection("tx").nodes.values() if n.native.id == "task-9")
    assert node.presence == "observed"


# --- staleness and coverage ---------------------------------------------------

def test_stale_watermark_marks_evidence_stale_and_keeps_its_date(world):
    world.load("tx", *base_runs())
    fresh = world.agents("tx-op")
    assert runtime_of(fresh, "bot-1")["stale"] is False
    assert runtime_of(fresh, "bot-1")["observed_state"] == "observed"

    world.clock.set("2026-12-30T00:00:00Z")  # 42 hours after the last complete snapshot
    page = world.agents("tx-op")
    runtime = runtime_of(page, "bot-1")
    inventory = scope_coverage(page["coverage"], "inv")
    gap = only(g for g in page["coverage"]["gaps"] if g["scope_id"] == inventory["scope_id"])

    assert runtime["stale"] is True
    assert runtime["presence"] == "observed" and runtime["observed_state"] == "unknown"
    assert runtime["last_observed_at"] == D28
    assert (inventory["status"], inventory["reason_codes"]) == ("stale", ["watermark_lag"])
    assert (gap["status"], gap["last_success_at"]) == ("stale", D28)
    assert page["coverage"]["complete"] is False
    assert page["total"]["estate"] == "unknown"
    evidence = world.evidence("tx-op", runtime["evidence"][0])
    assert evidence["freshness"]["status"] == "stale"
    assert evidence["occurred_at"] == D28


def test_a_scope_that_never_collected_is_a_gap_not_a_zero():
    world = World().add_tenant(mini_tenant("tx", boundaries=[
        {"key": "unmanaged", "label": "Unmanaged devices", "owner": "endpoint-ops"}]))

    page = world.agents("tx-op")
    statuses = {g["boundary"]: g["status"] for g in page["coverage"]["gaps"]}

    assert page["agents"] == []
    assert page["total"] == {"returned": 0, "matching": 0, "estate": "unknown"}
    assert page["coverage"]["complete"] is False
    assert page["coverage"]["boundaries"] == {"expected": 6, "connected": 5, "fresh": 0}
    assert statuses["Unmanaged devices"] == "not_connected"
    assert sum(1 for s in statuses.values() if s == "never_collected") == 5


def test_complete_fresh_coverage_reports_a_total(world):
    world.load("tx", *base_runs(),
               snapshot("it-1", D28, scope="inv-test"), snapshot("dir-1", D28, scope="dir"),
               snapshot("aud-1", D28, scope="audit"))

    page = world.agents("tx-op")

    assert page["coverage"]["complete"] is True
    assert page["coverage"]["gaps"] == []
    assert page["coverage"]["boundaries"] == {"expected": 5, "connected": 5, "fresh": 5}
    assert page["total"] == {"returned": 1, "matching": 1, "estate": 1}


def test_as_of_answers_from_what_had_occurred_by_then(world):
    late_grant = syn.relation("dir-2:grant", D28, bot(1), "RUNS_AS",
                              syn.ref("entra.managed_identity", "mi-1", instance="directory", environment="global"))
    world.load("tx",
               registry(declare("CA-1", "Claims Assistant"), mapping("CA-1", bot(1))),
               snapshot("inv-1", D27, seen("inv-1", D27, bot(1))),
               snapshot("inv-2", D28, seen("inv-2", D28, bot(1))),
               snapshot("dir-1", D27, scope="dir"),
               snapshot("dir-2", D28, late_grant, scope="dir"))
    agent_id = agent_by_key(world.agents("tx-op"), "CA-1")["id"]

    now = world.deps("tx-op", agent_id)
    earlier = world.deps("tx-op", agent_id, as_of="2026-12-27T12:00:00Z")

    assert [e["predicate"] for d in now["deployments"] for e in d["dependencies"]] == ["RUNS_AS"]
    assert [e for d in earlier["deployments"] for e in d["dependencies"]] == []
    assert earlier["as_of"] == "2026-12-27T12:00:00Z"
    assert earlier["deployments"][0]["deployment"]["runtime"]["last_observed_at"] == D27
