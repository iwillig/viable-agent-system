"""Trace recording tests (issue #35).

Acceptance: recording + per-task trace query tests; `vas task show`
includes the task's trace.
"""

import pytest
from click.testing import CliRunner

from viable_agent_system import cli, db, events, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "traces.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


@pytest.fixture()
def task(engine):
    return tasks.add_task(engine, "traced task")


# --- library ------------------------------------------------------------------


def test_add_trace_records_and_emits_event(engine, task):
    trace = traces.add_trace(engine, task["id"], "thought", "planning the approach")
    assert trace["type"] == "thought"
    assert trace["task_id"] == task["id"]
    assert trace["writer"] == "cli"

    added = events.read_events(engine, record_id=trace["id"])
    assert [e["type"] for e in added] == ["trace.added"]
    assert added[0]["record_type"] == "trace"


def test_all_five_trace_types_accepted(engine, task):
    for trace_type in traces.TRACE_TYPES:
        trace = traces.add_trace(engine, task["id"], trace_type, f"content for {trace_type}")
        assert trace["type"] == trace_type


def test_invalid_trace_type_rejected(engine, task):
    with pytest.raises(traces.UnknownTraceTypeError, match="unknown trace type"):
        traces.add_trace(engine, task["id"], "feeling", "not in the D3 vocabulary")


def test_trace_on_missing_task_rejected(engine):
    with pytest.raises(KeyError, match="not found"):
        traces.add_trace(engine, "no-such-task", "thought", "x")


def test_list_traces_chronological(engine, task):
    first = traces.add_trace(engine, task["id"], "thought", "one")
    second = traces.add_trace(engine, task["id"], "action", "two")
    third = traces.add_trace(engine, task["id"], "observation", "three")
    listed = traces.list_traces(engine, task["id"])
    assert [t["id"] for t in listed] == [first["id"], second["id"], third["id"]]


def test_list_traces_is_per_task(engine):
    other = tasks.add_task(engine, "other task")
    traces.add_trace(engine, other["id"], "thought", "not mine")
    assert traces.list_traces(engine, "missing-task") == []


# --- CLI -------------------------------------------------------------------------


def test_cli_trace_add_and_list(runner, engine, task, tmp_path):
    db_flag = ["--db", str(tmp_path / "traces.db")]
    added = runner.invoke(
        main,
        ["trace", "add", task["id"], "--type", "reflection", "--content", "what worked", *db_flag],
    )
    assert added.exit_code == 0, added.output
    assert "reflection" in added.output

    listed = runner.invoke(main, ["trace", "list", task["id"], *db_flag])
    assert "[reflection] what worked" in listed.output

    empty = runner.invoke(main, ["trace", "list", "no-such-task", *db_flag])
    assert "(no traces)" in empty.output


def test_task_show_includes_trace(runner, engine, task, tmp_path):
    db_flag = ["--db", str(tmp_path / "traces.db")]
    traces.add_trace(engine, task["id"], "thought", "show me in the output")
    shown = runner.invoke(main, ["task", "show", task["id"], *db_flag])
    assert shown.exit_code == 0, shown.output
    assert "trace:" in shown.output
    assert "[thought] show me in the output" in shown.output


def test_task_show_without_trace_has_no_trace_section(runner, engine, task, tmp_path):
    db_flag = ["--db", str(tmp_path / "traces.db")]
    shown = runner.invoke(main, ["task", "show", task["id"], *db_flag])
    assert "trace:" not in shown.output


def test_cli_trace_choices_match_vocabulary():
    """The CLI's --type choices must stay in sync with traces.TRACE_TYPES."""
    add_cmd = next(
        cmd for cmd in cli.trace.commands.values() if cmd.name == "add"
    )
    type_param = next(
        param for param in add_cmd.params if param.name == "trace_type"
    )
    # click's stubs type ParamType loosely; the attribute is present at runtime.
    choices = getattr(type_param.type, "choices", None)
    assert choices is not None
    assert list(choices) == list(traces.TRACE_TYPES)
