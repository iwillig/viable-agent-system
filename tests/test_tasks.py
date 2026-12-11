"""Task model + CRUD + lifecycle tests (issue #32).

The load-bearing acceptance criterion: a task cannot move to ``done``
without a recorded passing harness check — tests prove both the block and
the unblock.
"""

import time

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, tasks, ulid
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "tasks.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


# --- ULID (D1) ----------------------------------------------------------------


def test_ulid_shape_and_sortability():
    early = ulid.new_ulid(timestamp_ms=1_000_000)
    late = ulid.new_ulid(timestamp_ms=2_000_000)
    assert len(early) == 26
    assert set(early) <= set(ulid._B32)
    assert early < late  # lexicographic == chronological
    assert ulid.ulid_timestamp_ms(late) == 2_000_000
    assert len({ulid.new_ulid() for _ in range(1000)}) == 1000  # unique


# --- CRUD ------------------------------------------------------------------------


def test_add_task_defaults_and_event(engine):
    row = tasks.add_task(engine, "first task")
    assert len(row["id"]) == 26
    assert row["status"] == "todo"
    assert row["priority"] == 2
    assert row["version"] == 0
    created = events.read_events(engine, record_id=row["id"])
    assert [e["type"] for e in created] == ["task.created"]


def test_list_orders_by_priority_then_age(engine):
    low = tasks.add_task(engine, "low", priority=3)
    time.sleep(0.001)
    high = tasks.add_task(engine, "high", priority=1)
    time.sleep(0.001)
    mid = tasks.add_task(engine, "mid", priority=2)
    ids = [row["id"] for row in tasks.list_tasks(engine)]
    assert ids == [high["id"], mid["id"], low["id"]]


def test_update_bumps_version_and_rejects_bad_status(engine):
    row = tasks.add_task(engine, "x")
    updated = tasks.update_task(engine, row["id"], title="y", priority=1)
    assert updated["version"] == 1
    assert updated["title"] == "y"

    with pytest.raises(ValueError, match="invalid status"):
        tasks.update_task(engine, row["id"], status="bogus")
    with pytest.raises(ValueError, match="not updatable"):
        tasks.update_task(engine, row["id"], check_result="pass")  # harness-owned field


def test_dependency_records_and_events(engine):
    a = tasks.add_task(engine, "a")
    b = tasks.add_task(engine, "b")
    tasks.add_dependency(engine, b["id"], a["id"])
    deps = events.read_events(engine, record_id=b["id"])
    assert [e["type"] for e in deps] == ["task.created", "task.dependency_added"]


# --- leases (locks table, sync-design) ----------------------------------------------


def test_claim_sets_lock_and_status(engine):
    row = tasks.add_task(engine, "leased")
    claimed = tasks.claim_task(engine, row["id"], owner="agent-a", lease_seconds=60)
    assert claimed["status"] == "in_progress"
    with engine.connect() as conn:
        from sqlalchemy import text

        lock = conn.execute(
            text("SELECT owner FROM locks WHERE record_id = :id"), {"id": row["id"]}
        ).scalar()
    assert lock == "agent-a"
    assert [e["type"] for e in events.read_events(engine, record_id=row["id"])] == [
        "task.created",
        "lease.acquired",
    ]


def test_second_claim_by_other_owner_is_refused(engine):
    row = tasks.add_task(engine, "contended")
    tasks.claim_task(engine, row["id"], owner="agent-a")
    with pytest.raises(RuntimeError, match="agent-a"):
        tasks.claim_task(engine, row["id"], owner="agent-b")


def test_release_only_by_owner(engine):
    row = tasks.add_task(engine, "leased")
    tasks.claim_task(engine, row["id"], owner="agent-a")
    with pytest.raises(RuntimeError, match="agent-a"):
        tasks.release_task(engine, row["id"], owner="agent-b")
    assert tasks.release_task(engine, row["id"], owner="agent-a") is True
    assert tasks.release_task(engine, row["id"], owner="agent-a") is False  # already gone


def test_expired_lease_does_not_block_next(engine):
    # A crashed agent leaves a stale lock on a still-todo task; the expired
    # lease must not keep it out of the queue.
    row = tasks.add_task(engine, "stale lock")
    with engine.begin() as conn:
        from sqlalchemy import text

        conn.execute(
            text(
                "INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                "VALUES ('task', :id, 'dead-agent', :past, :past)"
            ),
            {"id": row["id"], "past": time.time() - 10},
        )
    nxt = tasks.task_next(engine, owner="agent-b")
    assert nxt is not None
    assert nxt["id"] == row["id"]


# --- task_next -------------------------------------------------------------------------


def test_task_next_skips_leased_and_blocked(engine):
    ready = tasks.add_task(engine, "ready", priority=2)
    leased = tasks.add_task(engine, "leased", priority=1)  # higher priority but leased
    blocked = tasks.add_task(engine, "blocked", priority=1)  # highest priority but blocked
    tasks.add_dependency(engine, blocked["id"], ready["id"])
    tasks.claim_task(engine, leased["id"], owner="agent-a")

    nxt = tasks.task_next(engine, owner="agent-b")
    assert nxt is not None
    assert nxt["id"] == ready["id"]
    # Completing the blocker unblocks the dependent.
    tasks.complete_task(engine, ready["id"])
    nxt = tasks.task_next(engine, owner="agent-b")
    assert nxt is not None
    assert nxt["id"] == blocked["id"]


def test_task_next_empty(engine):
    assert tasks.task_next(engine) is None


# --- the load-bearing gate: done requires a recorded passing check ----------------------


def test_complete_without_check_succeeds(engine):
    row = tasks.add_task(engine, "no check defined")
    done = tasks.complete_task(engine, row["id"])
    assert done["status"] == "done"
    types = [e["type"] for e in events.read_events(engine, record_id=row["id"])]
    assert types == ["task.created", "task.completed"]


def test_complete_blocked_by_failing_check(engine):
    row = tasks.add_task(engine, "broken", check_cmd="exit 3", check_exit=0)
    with pytest.raises(tasks.CheckFailedError, match="exit 3"):
        tasks.complete_task(engine, row["id"])
    current = tasks.get_task(engine, row["id"])
    assert current is not None
    assert current["status"] != "done"  # blocked
    assert current["check_result"] == "fail"
    check_events = [e for e in events.read_events(engine, record_id=row["id"]) if e["type"] == "check.run"]
    assert len(check_events) == 1  # the harness ran it exactly once


def test_complete_unblocked_by_passing_check(engine):
    row = tasks.add_task(engine, "fixed", check_cmd="exit 0")
    done = tasks.complete_task(engine, row["id"])
    assert done["status"] == "done"
    assert done["check_result"] == "pass"
    check_events = [e for e in events.read_events(engine, record_id=row["id"]) if e["type"] == "check.run"]
    assert len(check_events) == 1
    assert done["version"] >= 2  # check run + completion both bumped OCC


def test_run_check_records_event_and_result(engine):
    row = tasks.add_task(engine, "manual", check_cmd="echo hello")
    result = tasks.run_check(engine, row["id"])
    assert result["passed"] is True
    current = tasks.get_task(engine, row["id"])
    assert current is not None
    assert current["check_result"] == "pass"
    assert current["check_run_at"] is not None


def test_check_without_definition_is_noop(engine):
    row = tasks.add_task(engine, "unchecked")
    result = tasks.run_check(engine, row["id"])
    assert result["passed"] is None
    current = tasks.get_task(engine, row["id"])
    assert current is not None
    assert current["check_result"] is None


# --- CLI surface -------------------------------------------------------------------------


def test_cli_task_flow(runner, tmp_path):
    db_flag = ["--db", str(tmp_path / "cli.db")]
    added = runner.invoke(main, ["task", "add", "--title", "cli task", "--check", "exit 0", *db_flag])
    assert added.exit_code == 0, added.output
    task_id = added.output.split()[1]

    listed = runner.invoke(main, ["task", "list", *db_flag])
    assert "cli task" in listed.output

    nxt = runner.invoke(main, ["task", "next", *db_flag])
    assert nxt.output.strip() == task_id

    claimed = runner.invoke(main, ["task", "claim", task_id, "--owner", "ci", *db_flag])
    assert claimed.exit_code == 0, claimed.output
    assert "in_progress" in claimed.output

    completed = runner.invoke(main, ["task", "complete", task_id, *db_flag])
    assert completed.exit_code == 0, completed.output
    assert "done" in completed.output


def test_cli_complete_blocked_exits_nonzero(runner, tmp_path):
    db_flag = ["--db", str(tmp_path / "cli2.db")]
    added = runner.invoke(main, ["task", "add", "--title", "broken", "--check", "exit 1", *db_flag])
    task_id = added.output.split()[1]
    completed = runner.invoke(main, ["task", "complete", task_id, *db_flag])
    assert completed.exit_code == 1
    assert "blocked" in completed.output
