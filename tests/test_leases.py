"""Lease lifecycle tests (issue #66, Phase 2a of #16).

Covers the sync-design.md lease lifecycle on top of #32's basics:
atomic claim-on-next, heartbeat/renew on mutation, 10-minute TTL,
release on complete, and --steal for live leases.
"""

import time

import pytest
from click.testing import CliRunner
from sqlalchemy import text

from viable_agent_system import db, events, tasks
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def db_path(runner, tmp_path):
    path = tmp_path / "leases.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


@pytest.fixture()
def engine(db_path):
    return db.make_engine(db_path)


@pytest.fixture()
def second_engine(db_path):
    """A second connection to the same file: simulates another process."""
    return db.make_engine(db_path)


def _locks(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT record_id, owner, expires_at, heartbeat_at FROM locks ORDER BY record_id")
        ).mappings().all()
    return [dict(row) for row in rows]


def test_default_ttl_is_ten_minutes():
    assert tasks.DEFAULT_LEASE_SECONDS == 600.0


# --- atomic claim-on-next ------------------------------------------------------


def test_task_next_claims_atomically(engine, second_engine):
    first = tasks.add_task(engine, "first", priority=1)
    second = tasks.add_task(engine, "second", priority=2)

    got_a = tasks.task_next(second_engine, owner="agent-a")
    assert got_a is not None and got_a["id"] == first["id"]
    # The claim is visible to the other "process" and moved status.
    claimed = tasks.get_task(second_engine, first["id"])
    assert claimed is not None
    assert claimed["status"] == "in_progress"
    locks = _locks(second_engine)
    assert [(lock["record_id"], lock["owner"]) for lock in locks] == [(first["id"], "agent-a")]

    # Agent-b cannot take the leased task; it gets the next one.
    got_b = tasks.task_next(engine, owner="agent-b")
    assert got_b is not None and got_b["id"] == second["id"]

    # And nothing is left for a third agent.
    assert tasks.task_next(second_engine, owner="agent-c") is None


def test_task_next_claim_emits_acquired_event(engine):
    task = tasks.add_task(engine, "claimed via next")
    tasks.task_next(engine, owner="agent-a")
    types = [e["type"] for e in events.read_events(engine, record_id=task["id"])]
    assert "lease.acquired" in types


def test_task_next_renews_own_lease(engine):
    """Re-claiming your own live lease renews it (lease.renewed, not acquired)."""
    task = tasks.add_task(engine, "mine")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                "VALUES ('task', :id, 'agent-a', :future, :past)"
            ),
            {"id": task["id"], "future": time.time() + 60, "past": time.time() - 30},
        )
    result = tasks.task_next(engine, owner="agent-a")
    assert result is not None
    types = [e["type"] for e in events.read_events(engine, record_id=task["id"])]
    assert "lease.renewed" in types
    assert "lease.acquired" not in types


def test_expired_lease_self_heals_into_the_pool(engine):
    """A crashed agent's lease expires within TTL and the task returns."""
    task = tasks.add_task(engine, "orphaned")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                "VALUES ('task', :id, 'dead-agent', :past, :past)"
            ),
            {"id": task["id"], "past": time.time() - 1},
        )
    result = tasks.task_next(engine, owner="agent-b")
    assert result is not None and result["id"] == task["id"]
    locks = _locks(engine)
    assert locks[0]["owner"] == "agent-b"
    assert locks[0]["expires_at"] > time.time()


def test_no_claim_peeks(engine):
    task = tasks.add_task(engine, "peek")
    result = tasks.task_next(engine, owner="agent-a", claim=False)
    assert result is not None and result["id"] == task["id"]
    assert _locks(engine) == []


# --- heartbeat / renew on mutation ------------------------------------------------


def test_mutation_renews_writer_lease(engine):
    task = tasks.add_task(engine, "worked on")
    tasks.claim_task(engine, task["id"], owner="agent-a", lease_seconds=60)
    before = _locks(engine)[0]["heartbeat_at"]
    time.sleep(0.01)
    tasks.update_task(engine, task["id"], writer="agent-a", body="progress note")
    after = _locks(engine)[0]["heartbeat_at"]
    assert after > before


def test_mutation_does_not_renew_other_owners_lease(engine):
    task = tasks.add_task(engine, "worked on")
    tasks.claim_task(engine, task["id"], owner="agent-a", lease_seconds=60)
    before = _locks(engine)[0]["expires_at"]
    time.sleep(0.01)
    tasks.update_task(engine, task["id"], writer="agent-b", body="note")
    after = _locks(engine)[0]["expires_at"]
    assert after == before  # agent-b's mutation does not touch agent-a's lease


def test_renew_lease_helper(engine):
    task = tasks.add_task(engine, "heartbeat target")
    tasks.claim_task(engine, task["id"], owner="agent-a", lease_seconds=60)
    assert tasks.renew_lease(engine, task["id"], owner="agent-a") is True
    assert tasks.renew_lease(engine, task["id"], owner="agent-b") is False


# --- release on complete -----------------------------------------------------------


def test_complete_releases_live_lease(engine):
    task = tasks.add_task(engine, "finishing up")
    tasks.claim_task(engine, task["id"], owner="agent-a")
    tasks.complete_task(engine, task["id"], writer="agent-a")
    assert _locks(engine) == []
    types = [e["type"] for e in events.read_events(engine, record_id=task["id"])]
    assert "lease.released" in types
    assert types.index("lease.released") < types.index("task.completed")


def test_complete_without_lease_has_no_release_event(engine):
    task = tasks.add_task(engine, "no lease")
    tasks.complete_task(engine, task["id"])
    types = [e["type"] for e in events.read_events(engine, record_id=task["id"])]
    assert "lease.released" not in types


# --- stealing -------------------------------------------------------------------------


def test_steal_live_lease_requires_reason(engine):
    task = tasks.add_task(engine, "contended")
    tasks.claim_task(engine, task["id"], owner="agent-a")
    with pytest.raises(RuntimeError, match="steal_reason"):
        tasks.claim_task(engine, task["id"], owner="agent-b")
    # With a reason: the steal succeeds and is recorded.
    tasks.claim_task(engine, task["id"], owner="agent-b", steal_reason="oncall emergency")
    locks = _locks(engine)
    assert locks[0]["owner"] == "agent-b"
    stolen = [
        e
        for e in events.read_events(engine, record_id=task["id"])
        if e["type"] == "lease.stolen"
    ]
    assert len(stolen) == 1
    import json

    payload = json.loads(stolen[0]["payload"])
    assert payload["previous_owner"] == "agent-a"
    assert payload["reason"] == "oncall emergency"


def test_stealing_expired_lease_needs_no_reason(engine):
    task = tasks.add_task(engine, "stale")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                "VALUES ('task', :id, 'dead-agent', :past, :past)"
            ),
            {"id": task["id"], "past": time.time() - 1},
        )
    tasks.claim_task(engine, task["id"], owner="agent-b")  # no reason needed
    types = [e["type"] for e in events.read_events(engine, record_id=task["id"])]
    assert "lease.acquired" in types
    assert "lease.stolen" not in types


# --- CLI -------------------------------------------------------------------------------


def test_cli_claim_steal_and_next_claim(runner, db_path):
    db_flag = ["--db", str(db_path)]
    added = runner.invoke(main, ["task", "add", "--title", "cli lease", *db_flag])
    task_id = added.output.split()[1]

    claimed = runner.invoke(
        main, ["task", "claim", task_id, "--owner", "agent-a", "--lease", "60", *db_flag]
    )
    assert claimed.exit_code == 0, claimed.output

    refused = runner.invoke(
        main, ["task", "claim", task_id, "--owner", "agent-b", *db_flag]
    )
    assert refused.exit_code == 2
    assert "steal_reason" in refused.output or "leased by" in refused.output

    stolen = runner.invoke(
        main,
        ["task", "claim", task_id, "--owner", "agent-b", "--steal", "emergency", *db_flag],
    )
    assert stolen.exit_code == 0, stolen.output

    added2 = runner.invoke(main, ["task", "add", "--title", "second", *db_flag])
    second_id = added2.output.split()[1]
    nxt = runner.invoke(main, ["task", "next", "--owner", "agent-c", *db_flag])
    assert nxt.output.strip() == second_id
    # The peek flag does not claim.
    peek = runner.invoke(main, ["task", "next", "--owner", "agent-d", "--no-claim", *db_flag])
    assert peek.output.strip() == "(nothing ready)" or peek.output.strip() == second_id
