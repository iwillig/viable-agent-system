"""Lessons/facts store tests (issue #42).

The durable store is tested separately from the harness so confidence,
scope validation, retirement, and audit events remain explicit.
"""

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, facts, lessons, tasks
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "memory.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_lesson_round_trip_and_event(engine):
    task = tasks.add_task(engine, "source")
    lesson = lessons.add_lesson(
        engine,
        "Prefer focused tests",
        confidence=0.8,
        source_task_id=task["id"],
        tags=["testing"],
        writer="agent-a",
    )
    assert lesson["content"] == "Prefer focused tests"
    assert lesson["confidence"] == 0.8
    fetched = lessons.get_lesson(engine, lesson["id"])
    assert fetched is not None
    assert fetched["id"] == lesson["id"]
    assert events.read_events(engine, record_id=lesson["id"])[-1]["type"] == "lesson.created"


def test_lesson_confidence_bounds_and_retirement(engine):
    lesson = lessons.add_lesson(engine, "bounded")
    with pytest.raises(ValueError, match="between 0 and 1"):
        lessons.update_confidence(engine, lesson["id"], 1.1)
    updated = lessons.update_confidence(engine, lesson["id"], 0.9)
    assert updated["confidence"] == 0.9
    lessons.retire_lesson(engine, lesson["id"])
    retired = lessons.get_lesson(engine, lesson["id"])
    assert retired is not None and retired["status"] == "retired"
    assert lessons.list_lessons(engine) == []


def test_lesson_scope_and_empty_content_validation(engine):
    with pytest.raises(ValueError, match="must not be empty"):
        lessons.add_lesson(engine, "   ")
    with pytest.raises(ValueError, match="between 0 and 1"):
        lessons.add_lesson(engine, "bad confidence", confidence=-0.1)
    with pytest.raises(KeyError, match="not found"):
        lessons.add_lesson(engine, "orphan", source_task_id="missing")


def test_fact_scopes_round_trip_and_validation(engine):
    task = tasks.add_task(engine, "plan")
    global_fact = facts.add_fact(engine, "uses pytest", writer="agent-a")
    plan_fact = facts.add_fact(engine, "run the unit suite", scope="plan", task_id=task["id"])

    assert [fact["id"] for fact in facts.list_facts(engine, task_id=task["id"])] == [
        plan_fact["id"],
        global_fact["id"],
    ]
    assert facts.list_facts(engine) == [global_fact]
    assert events.read_events(engine, record_id=plan_fact["id"])[-1]["type"] == "fact.created"

    with pytest.raises(ValueError, match="plan facts require"):
        facts.add_fact(engine, "missing scope task", scope="plan")
    with pytest.raises(ValueError, match="global facts cannot"):
        facts.add_fact(engine, "wrong scope", task_id=task["id"])
    with pytest.raises(ValueError, match="one of"):
        facts.add_fact(engine, "bad", scope="repo")
    with pytest.raises(KeyError, match="not found"):
        facts.add_fact(engine, "orphan", scope="plan", task_id="missing")


def test_harness_caps_and_divergence_license(engine):
    task = tasks.add_task(engine, "injection")
    lessons.add_lesson(engine, "keep this lesson", source_task_id=task["id"])
    facts.add_fact(engine, "keep this fact")

    from viable_agent_system import harness

    capped = harness.assemble_prompt(engine, task["id"], max_lessons=0, max_facts=0)
    assert "keep this lesson" not in capped.text
    assert "keep this fact" not in capped.text
    assert "Divergence license" in capped.text

    no_license = harness.assemble_prompt(engine, task["id"], divergence_license=False)
    assert "Divergence license" not in no_license.text
    assert "keep this lesson" in no_license.text
    assert "keep this fact" in no_license.text
