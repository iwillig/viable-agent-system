"""Hash-chain verification tests (issue #34).

Acceptance: `vas verify` passes on an intact chain; tampering with any row
(simulated via direct SQL in a test — a DB-level attacker who can drop the
D5 triggers) fails it.
"""

import pytest
from click.testing import CliRunner
from sqlalchemy import text

from viable_agent_system import db, events
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "verify.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


def _append_chain(engine, n: int = 3):
    for i in range(n):
        events.append_event(engine, f"task.event.{i}", record_type="task", record_id=f"t-{i}")


def test_empty_database_verifies(engine):
    assert events.verify_chain(engine) == []


def test_intact_chain_verifies(engine):
    _append_chain(engine)
    assert events.verify_chain(engine) == []


def test_tampered_row_fails_verification(engine):
    """Simulate a DB-level attacker: drop triggers, UPDATE, restore triggers."""
    _append_chain(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER events_no_update"))
        conn.execute(text("UPDATE events SET type='tampered' WHERE seq = 1"))
        conn.execute(
            text(
                "CREATE TRIGGER events_no_update BEFORE UPDATE ON events "
                "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;"
            )
        )
    problems = events.verify_chain(engine)
    assert len(problems) == 1
    assert "seq 2" in problems[0]  # the link *after* the tampered row breaks
    assert "prev_hash mismatch" in problems[0]


def test_deleted_row_fails_verification(engine):
    _append_chain(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER events_no_delete"))
        conn.execute(text("DELETE FROM events WHERE seq = 1"))
        conn.execute(
            text(
                "CREATE TRIGGER events_no_delete BEFORE DELETE ON events "
                "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;"
            )
        )
    problems = events.verify_chain(engine)
    assert len(problems) == 1
    assert "seq 2" in problems[0]  # first survivor's genesis link breaks


def test_tampering_first_row_only_breaks_second_link(engine):
    """A long chain localizes the damage: exactly one mismatch reported."""
    _append_chain(engine, n=5)
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER events_no_update"))
        conn.execute(text("UPDATE events SET writer='mallory' WHERE seq = 3"))
        conn.execute(
            text(
                "CREATE TRIGGER events_no_update BEFORE UPDATE ON events "
                "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;"
            )
        )
    problems = events.verify_chain(engine)
    assert len(problems) == 1
    assert "seq 4" in problems[0]


def test_cli_verify_exit_codes(runner, tmp_path):
    db_flag = ["--db", str(tmp_path / "cli-verify.db")]
    init = runner.invoke(main, ["init", *db_flag])
    assert init.exit_code == 0

    ok = runner.invoke(main, ["verify", *db_flag])
    assert ok.exit_code == 0
    assert "intact" in ok.output

    # Tamper behind the CLI's back, then verify must fail. Two events:
    # tampering row 1 breaks the link stored in row 2.
    engine = db.make_engine(tmp_path / "cli-verify.db")
    events.append_event(engine, "task.created")
    events.append_event(engine, "task.status_changed")
    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER events_no_update"))
        conn.execute(text("UPDATE events SET payload='{\"evil\": true}' WHERE seq = 1"))
        conn.execute(
            text(
                "CREATE TRIGGER events_no_update BEFORE UPDATE ON events "
                "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;"
            )
        )
    bad = runner.invoke(main, ["verify", *db_flag])
    assert bad.exit_code == 1
    assert "mismatch" in bad.output
