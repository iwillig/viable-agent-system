"""Pathology views and event-triggered algedonic tests (#46)."""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, pathology, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "pathology.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_s2_overload_finding(engine):
    created = [tasks.add_task(engine, f"worker-{i}") for i in range(4)]
    for task in created:
        tasks.claim_task(engine, task["id"], owner=f"agent-{task['id']}")

    findings = pathology.scan(engine)

    overload = [finding for finding in findings if finding.kind == "s2_overload"]
    assert len(overload) == 1
    assert len(overload[0].task_ids) == 4
    assert "limit is 3" in overload[0].message


def test_s4_starvation_finding(engine):
    task = tasks.add_task(engine, "closed without reflection")
    tasks.complete_task(engine, task["id"])

    findings = pathology.scan(engine)

    starvation = [finding for finding in findings if finding.kind == "s4_starvation"]
    assert len(starvation) == 1
    assert starvation[0].task_ids == (task["id"],)

    traces.add_trace(engine, task["id"], "reflection", "what worked")
    assert not [f for f in pathology.scan(engine) if f.kind == "s4_starvation"]


def test_algedonic_is_event_triggered(engine):
    tasks_to_claim = [tasks.add_task(engine, f"worker-{i}") for i in range(4)]
    for task in tasks_to_claim:
        tasks.claim_task(engine, task["id"], owner="agent")

    before = len(events.read_events(engine))
    # Unrelated event does not scan or alert.
    assert pathology.scan_after_event(engine, "lesson.created") == []
    assert len(events.read_events(engine)) == before

    findings = pathology.scan_after_event(engine, "lease.acquired")
    assert any(f.kind == "s2_overload" for f in findings)
    alerts = [event for event in events.read_events(engine) if event["type"] == "algedonic.alert"]
    assert len(alerts) == 1
    payload = json.loads(alerts[0]["payload"])
    assert payload["trigger"] == "lease.acquired"
    assert payload["findings"][0]["kind"] == "s2_overload"


def test_cli_pathology_scan(runner, engine, tmp_path):
    task = tasks.add_task(engine, "unreflected")
    tasks.complete_task(engine, task["id"])
    db_flag = ["--db", str(tmp_path / "pathology.db")]

    result = runner.invoke(main, ["pathology", "scan", *db_flag])

    assert result.exit_code == 0, result.output
    assert "s4_starvation" in result.output
