"""Event log tests (issue #33).

Acceptance: append + ordered-read tests, and a test proving no code path
mutates or removes an event (the D5 triggers are the mechanism; these are
the proof at the access-layer level).
"""

import json
import time

import pytest
from click.testing import CliRunner
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from viable_agent_system import db, events
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "events.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


def test_append_and_ordered_read(engine):
    first = events.append_event(engine, "task.created", record_type="task", record_id="t-1")
    second = events.append_event(
        engine,
        "task.status_changed",
        record_type="task",
        record_id="t-1",
        payload={"from": "todo", "to": "in_progress"},
    )
    third = events.append_event(engine, "lease.acquired", record_type="task", record_id="t-2")

    assert [first["seq"], second["seq"], third["seq"]] == sorted(
        [first["seq"], second["seq"], third["seq"]]
    )

    all_events = events.read_events(engine)
    assert [e["seq"] for e in all_events] == [first["seq"], second["seq"], third["seq"]]
    assert all(e["type"] for e in all_events)


def test_append_fills_uuid_seq_chain_and_timestamp(engine):
    row = events.append_event(engine, "task.created")
    assert row["uuid"]
    assert row["seq"] >= 1
    assert row["prev_hash"] == events.GENESIS_HASH  # first event
    assert row["created_at"] > 0
    assert row["source"] == "local"
    assert row["writer"] == "cli"


def test_payload_round_trips_as_json(engine):
    payload = {"b": 2, "a": [1, 2, 3], "nested": {"x": None}}
    row = events.append_event(engine, "check.run", payload=payload)
    stored = json.loads(row["payload"])
    assert stored == payload


def test_chain_links_each_event_to_its_predecessor(engine):
    first = events.append_event(engine, "task.created")
    second = events.append_event(engine, "task.status_changed")
    third = events.append_event(engine, "check.run")

    assert second["prev_hash"] == events.canonical_hash(first)
    assert third["prev_hash"] == events.canonical_hash(second)


def test_read_filters_and_since_seq(engine):
    events.append_event(engine, "task.created", record_type="task", record_id="t-1")
    events.append_event(engine, "lease.acquired", record_type="task", record_id="t-2")
    events.append_event(engine, "sync.pushed", record_type="issue", record_id="45")

    task_events = events.read_events(engine, record_type="task")
    assert [e["record_id"] for e in task_events] == ["t-1", "t-2"]

    one = events.read_events(engine, record_id="t-2")
    assert [e["type"] for e in one] == ["lease.acquired"]

    latest = events.read_events(engine)[-1]["seq"]
    tail = events.read_events(engine, since_seq=latest)
    assert tail == []  # strictly after the newest seq


def test_no_code_path_mutates_or_removes(engine):
    """The access layer exposes append + read only; mutations abort (D5)."""
    events.append_event(engine, "task.created", record_type="task", record_id="t-1")

    # The module's own public API is append + read only (imports excluded):
    public_api = {
        name
        for name, obj in vars(events).items()
        if not name.startswith("_")
        and callable(obj)
        and getattr(obj, "__module__", None) == events.__name__
    }
    assert public_api == {
        "append_event",
        "read_events",
        "head_hash",
        "canonical_hash",
        "verify_chain",  # read-only walk (issue #34)
    }

    # And the database refuses any mutation attempt:
    with pytest.raises(IntegrityError, match="events is append-only"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM events"))


def test_append_is_atomic_under_failure(engine):
    """A failed insert leaves no partial chain: seq stays contiguous."""
    events.append_event(engine, "task.created")
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO events(uuid, type, source, writer, created_at, prev_hash) "
                    "VALUES ('dup-uuid', 'x', 'local', 'w', 0, 'genesis')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO events(uuid, type, source, writer, created_at, prev_hash) "
                    "VALUES ('dup-uuid', 'x', 'local', 'w', 0, 'genesis')"
                )
            )
    seqs = [e["seq"] for e in events.read_events(engine)]
    assert seqs == [1]
