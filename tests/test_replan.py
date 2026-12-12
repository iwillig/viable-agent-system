"""Replan policy tests (issue #44)."""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, replan, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "replan.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_failed_check_produces_revised_plan_and_event(engine):
    task = tasks.add_task(engine, "fix bug", body="Implement the fix", check_cmd="exit 3")
    result = tasks.run_check(engine, task["id"])
    assert result["passed"] is False

    proposal = replan.propose_replan(engine, task["id"], writer="policy")

    assert proposal.previous_body == "Implement the fix"
    assert "Implement the fix" in proposal.revised_body
    assert "exit 3" in proposal.revised_body
    assert proposal.suggested_check_cmd == "exit 3"
    types = [event["type"] for event in events.read_events(engine, record_id=task["id"])]
    assert "replan.requested" in types
    assert any(trace["type"] == "observation" and "replan requested" in trace["content"] for trace in traces.list_traces(engine, task["id"]))


def test_accept_replan_applies_revision_explicitly(engine):
    task = tasks.add_task(engine, "fix bug", body="old plan", check_cmd="exit 1")
    tasks.run_check(engine, task["id"])
    proposal = replan.propose_replan(engine, task["id"])

    updated = replan.accept_replan(engine, proposal, check_cmd="exit 0")

    assert updated["body"] == proposal.revised_body
    assert updated["check_cmd"] == "exit 0"
    assert updated["status"] == "in_progress"
    current = tasks.get_task(engine, task["id"])
    assert current is not None and current["body"] == proposal.revised_body
    replanned = [event for event in events.read_events(engine, record_id=task["id"]) if event["type"] == "task.replanned"]
    assert len(replanned) == 1
    payload = json.loads(replanned[0]["payload"])
    assert payload["previous_body"] == "old plan"


def test_failed_check_then_accept_can_complete(engine):
    task = tasks.add_task(engine, "repair", body="initial", check_cmd="exit 1")
    tasks.run_check(engine, task["id"])
    proposal = replan.propose_replan(engine, task["id"])
    replan.accept_replan(engine, proposal, check_cmd="exit 0")

    completed = tasks.complete_task(engine, task["id"])
    assert completed["status"] == "done"
    assert completed["check_result"] == "pass"


def test_replan_requires_recorded_failed_check(engine):
    task = tasks.add_task(engine, "not failing", check_cmd="exit 0")
    with pytest.raises(replan.ReplanNotNeededError, match="recorded failing check"):
        replan.propose_replan(engine, task["id"])


def test_accept_replan_rejects_stale_proposal(engine):
    task = tasks.add_task(engine, "race", body="old", check_cmd="exit 1")
    tasks.run_check(engine, task["id"])
    proposal = replan.propose_replan(engine, task["id"])
    tasks.update_task(engine, task["id"], body="changed elsewhere")
    with pytest.raises(RuntimeError, match="changed since"):
        replan.accept_replan(engine, proposal)
