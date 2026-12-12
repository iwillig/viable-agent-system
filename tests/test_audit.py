"""S3* acceptance-criteria audit gate tests (issue #47)."""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import audit, db, events, tasks
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "audit.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_audit_blocks_unmet_criteria_and_records_failure(engine):
    body = "## Acceptance criteria\n- [ ] `exit 1`\n"
    task = tasks.add_task(engine, "unmet", body=body)

    result = audit.audit_task(engine, task["id"])

    assert result.passed is False
    assert result.criteria[0].exit_code == 1
    current = tasks.get_task(engine, task["id"])
    assert current is not None and current["status"] != "done"
    event = events.read_events(engine, record_id=task["id"])[-1]
    assert event["type"] == "audit.failed"
    assert json.loads(event["payload"])["criteria"][0]["passed"] is False
    with pytest.raises(audit.AuditFailedError):
        tasks.complete_task(engine, task["id"])


def test_audit_passes_and_completion_requires_it(engine):
    body = "## Acceptance criteria\n- [ ] `exit 0`\n- [ ] check: printf verified\n"
    task = tasks.add_task(engine, "met", body=body)

    completed = tasks.complete_task(engine, task["id"])

    assert completed["status"] == "done"
    audit_events = [event for event in events.read_events(engine, record_id=task["id"]) if event["type"] == "audit.passed"]
    assert len(audit_events) == 1


def test_plain_unexecutable_criterion_fails_closed(engine):
    task = tasks.add_task(engine, "claim only", body="## Acceptance criteria\n- [x] It works\n")
    result = audit.audit_task(engine, task["id"])
    assert result.passed is False
    assert result.criteria[0].output == "not executable"


def test_no_criteria_preserves_existing_check_gate(engine):
    task = tasks.add_task(engine, "normal", check_cmd="exit 0")
    result = audit.audit_task(engine, task["id"])
    assert result.skipped is True
    assert result.passed is True
    assert tasks.complete_task(engine, task["id"])["status"] == "done"


def test_cli_audit_and_complete_block(runner, tmp_path):
    db_flag = ["--db", str(tmp_path / "cli.db")]
    added = runner.invoke(
        main,
        ["task", "add", "--title", "cli audit", "--body", "## Acceptance criteria\n- [ ] `exit 1`", *db_flag],
    )
    assert added.exit_code == 0, added.output
    task_id = added.output.split()[1]

    audited = runner.invoke(main, ["task", "audit", task_id, *db_flag])
    assert audited.exit_code == 1
    assert "fail:" in audited.output

    completed = runner.invoke(main, ["task", "complete", task_id, *db_flag])
    assert completed.exit_code == 1
    assert "blocked" in completed.output
