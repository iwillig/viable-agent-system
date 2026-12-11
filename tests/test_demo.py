"""Gate 1 end-to-end test (issue #64).

The plan's Gate 1 concrete artifact: `vas demo` runs a scripted scenario —
add task → failing check → fix → passing check → print the task's trace —
asserted end-to-end here.
"""

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def db_flag(tmp_path):
    return ["--db", str(tmp_path / "demo.db")]


def test_demo_runs_end_to_end(runner, db_flag):
    result = runner.invoke(main, ["demo", *db_flag])
    assert result.exit_code == 0, result.output
    # The scenario's beats, in order.
    assert "added task" in result.output
    assert "complete refused" in result.output  # failing check blocked done
    assert "fixed the check" in result.output
    assert "status done, check pass" in result.output
    assert "event log chain intact" in result.output


def test_demo_prints_the_full_trace(runner, db_flag):
    result = runner.invoke(main, ["demo", *db_flag])
    assert result.exit_code == 0, result.output
    for beat in ("[thought]", "[action]", "[observation]", "[reflection]"):
        assert beat in result.output


def test_demo_leaves_consistent_state(runner, db_flag, tmp_path):
    result = runner.invoke(main, ["demo", *db_flag])
    assert result.exit_code == 0, result.output

    engine = db.make_engine(tmp_path / "demo.db")
    ready = tasks.list_tasks(engine, status="done")
    assert len(ready) == 1
    task = ready[0]
    assert task["check_result"] == "pass"
    assert task["version"] >= 3  # create + check run + fix + completion

    trace_types = [entry["type"] for entry in traces.list_traces(engine, task["id"])]
    assert trace_types == ["thought", "action", "observation", "reflection"]

    event_types = [event["type"] for event in events.read_events(engine)]
    assert "task.created" in event_types
    assert "check.run" in event_types
    assert "task.completed" in event_types
    assert event_types.count("trace.added") == 4

    assert events.verify_chain(engine) == []


def test_demo_is_repeatable(runner, db_flag):
    first = runner.invoke(main, ["demo", *db_flag])
    assert first.exit_code == 0, first.output
    second = runner.invoke(main, ["demo", *db_flag])
    assert second.exit_code == 0, second.output
    assert "event log chain intact" in second.output
