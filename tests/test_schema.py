"""Schema tests for the local graph (issue #31).

Proof, not just declaration: every acceptance criterion in #31 is asserted
here — all 11 tables from docs/schema.md, the indexes, the D5 append-only
triggers (tests are the proof), CHECK/FK enforcement, idempotent `vas init`,
and a clean second-migration upgrade path.
"""

import time

import pytest
from click.testing import CliRunner
from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError

from viable_agent_system import db
from viable_agent_system.cli import main

def bundled_head():
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS_DIR))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


EXPECTED_TABLES = {
    "tasks",
    "task_deps",
    "traces",
    "lessons",
    "facts",
    "events",
    "locks",
    "sync_state",
    "annotations",
    "review_runs",
    "appendix",
}


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def init_db(runner, tmp_path):
    """Run `vas init --db <tmp>` and return (engine, db_path)."""
    db_path = tmp_path / "graph.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    assert f"schema {bundled_head()}" in result.output
    return db.make_engine(db_path), db_path


def _table_names(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'")
        ).all()
    return {row[0] for row in rows}


def _object_names(engine, obj_type):
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type=:t"), {"t": obj_type}
        ).all()
    return {row[0] for row in rows}


def _insert_event(engine, uuid: str = "u-1"):
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO events(uuid, type, source, writer, created_at, prev_hash) "
                "VALUES (:uuid, 'task.created', 'local', 'test', :ts, 'genesis')"
            ),
            {"uuid": uuid, "ts": time.time()},
        )


# --- acceptance: all tables, idempotent init --------------------------------


def test_init_creates_all_eleven_tables(init_db):
    engine, _ = init_db
    assert EXPECTED_TABLES <= _table_names(engine)


def test_init_is_idempotent(runner, init_db):
    _, db_path = init_db
    again = runner.invoke(main, ["init", "--db", str(db_path)])
    assert again.exit_code == 0, again.output
    assert f"schema {bundled_head()}" in again.output


def test_second_migration_version_applies_cleanly(init_db):
    """A database stamped at 0001 upgrades through all current revisions."""
    engine, db_path = init_db
    # Simulate a database left at the baseline by an older release.
    all_current_tables = (
        EXPECTED_TABLES | {"template_plans", "template_steps", "monitored_repos"}
    )
    with engine.begin() as conn:
        for table in sorted(all_current_tables):
            conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version(version_num) VALUES ('0001')"))
    version = db.ensure_migrated(engine)
    assert version == bundled_head()
    assert EXPECTED_TABLES <= _table_names(engine)


# --- acceptance: indexes ------------------------------------------------------


def test_indexes_present(init_db):
    engine, _ = init_db
    indexes = _object_names(engine, "index")
    for name in (
        "ix_tasks_status_priority",
        "ix_tasks_parent_id",
        "ix_traces_task_created",
        "ix_events_record",
        "ix_locks_expires_at",
        "ix_lessons_status_confidence",
    ):
        assert name in indexes


# --- acceptance: D5 append-only triggers (tests are the proof) ----------------


def test_events_triggers_exist(init_db):
    engine, _ = init_db
    triggers = _object_names(engine, "trigger")
    assert {"events_no_update", "events_no_delete"} <= triggers


def test_events_reject_update(init_db):
    engine, _ = init_db
    _insert_event(engine)
    # SQLite's RAISE(ABORT) surfaces through SQLAlchemy as IntegrityError.
    with pytest.raises(IntegrityError, match="events is append-only"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE events SET type='tampered' WHERE uuid='u-1'"))


def test_events_reject_delete(init_db):
    engine, _ = init_db
    _insert_event(engine)
    with pytest.raises(IntegrityError, match="events is append-only"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM events WHERE uuid='u-1'"))


def test_events_seq_is_monotonic_and_never_reused(init_db):
    engine, _ = init_db
    _insert_event(engine, "u-1")
    _insert_event(engine, "u-2")
    with engine.connect() as conn:
        seqs = [row[0] for row in conn.execute(text("SELECT seq FROM events ORDER BY seq"))]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == 2


# --- CHECK and FK enforcement ---------------------------------------------------


def test_task_status_check_constraint(init_db):
    engine, _ = init_db
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tasks(id, title, status, created_at, updated_at) "
                    "VALUES ('t-1', 'x', 'bogus', 0, 0)"
                )
            )


def test_trace_requires_existing_task(init_db):
    engine, _ = init_db
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO traces(id, task_id, type, content, writer, created_at) "
                    "VALUES ('tr-1', 'missing', 'thought', 'x', 'w', 0)"
                )
            )


def test_task_round_trip(init_db):
    engine, _ = init_db
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tasks(id, title, status, created_at, updated_at) "
                "VALUES ('t-1', 'first task', 'todo', :now, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO tasks(id, title, status, created_at, updated_at) "
                "VALUES ('t-2', 'second task', 'todo', :now, :now)"
            ),
            {"now": now},
        )
        conn.execute(text("INSERT INTO task_deps(task_id, depends_on_id) VALUES ('t-2', 't-1')"))
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, title, status, priority, version FROM tasks WHERE id='t-1'")
        ).one()
        deps = conn.execute(text("SELECT task_id, depends_on_id FROM task_deps")).all()
    assert row == ("t-1", "first task", "todo", 2, 0)
    assert deps == [("t-2", "t-1")]
