"""Agent prompt assembly tests (issue #41).

The harness is the target seam for Phase 3 injection: task brief plus
active lessons/facts and trace context, bounded by an explicit token cap.
"""

import time

import pytest
from click.testing import CliRunner
from sqlalchemy import text

from viable_agent_system import db, harness, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "harness.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


def _seed_context(engine, task_id: str) -> tuple[list[str], list[str]]:
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO lessons(id, content, confidence, status, source_task_id, created_at, updated_at) "
                "VALUES ('lesson-high', 'Run the focused test first', 0.9, 'active', :task, :now, :now)"
            ),
            {"task": task_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO lessons(id, content, confidence, status, source_task_id, created_at, updated_at) "
                "VALUES ('lesson-retired', 'Never inject this', 1.0, 'retired', :task, :now, :now)"
            ),
            {"task": task_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO facts(id, scope, content, task_id, writer, created_at) "
                "VALUES ('fact-plan', 'plan', 'The repository uses pytest', :task, 'test', :now)"
            ),
            {"task": task_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO facts(id, scope, content, task_id, writer, created_at) "
                "VALUES ('fact-global', 'global', 'Checks are harness-enforced', NULL, 'test', :now)"
            ),
            {"now": now},
        )
    return ["lesson-high"], ["fact-plan", "fact-global"]


def test_assembles_task_lessons_facts_and_traces(engine):
    task = tasks.add_task(engine, "Implement the harness", body="Build the prompt seam.")
    lesson_ids, fact_ids = _seed_context(engine, task["id"])
    trace = traces.add_trace(engine, task["id"], "observation", "The schema is ready")

    result = harness.assemble_prompt(engine, task["id"])

    assert "## Current task" in result.text
    assert "Implement the harness" in result.text
    assert "Build the prompt seam." in result.text
    assert "Run the focused test first" in result.text
    assert "The repository uses pytest" in result.text
    assert "Checks are harness-enforced" in result.text
    assert "The schema is ready" in result.text
    assert "Never inject this" not in result.text
    assert result.lesson_ids == tuple(lesson_ids)
    assert result.fact_ids == tuple(fact_ids)
    assert result.trace_ids == (trace["id"],)
    assert result.truncated is False


def test_task_scoped_context_isolated(engine):
    first = tasks.add_task(engine, "first")
    second = tasks.add_task(engine, "second")
    _seed_context(engine, first["id"])

    result = harness.assemble_prompt(engine, second["id"])

    assert "first" not in result.text
    assert "Run the focused test first" not in result.text
    assert "The repository uses pytest" not in result.text
    assert "Checks are harness-enforced" in result.text  # global fact


def test_high_confidence_lessons_are_preferred_under_cap(engine):
    task = tasks.add_task(engine, "small budget")
    now = time.time()
    with engine.begin() as conn:
        for index, confidence in enumerate((0.2, 0.9, 0.5)):
            conn.execute(
                text(
                    "INSERT INTO lessons(id, content, confidence, status, created_at, updated_at) "
                    "VALUES (:id, :content, :confidence, 'active', :now, :now)"
                ),
                {
                    "id": f"lesson-{index}",
                    "content": f"lesson-{index}-content",
                    "confidence": confidence,
                    "now": now + index,
                },
            )

    result = harness.assemble_prompt(engine, task["id"], max_tokens=50)

    assert result.estimated_tokens <= 50
    assert "lesson-1-content" in result.text
    assert result.truncated is True


def test_prompt_never_exceeds_token_cap(engine):
    task = tasks.add_task(engine, "bounded", body="X" * 5000)
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO facts(id, scope, content, writer, created_at) "
                "VALUES ('huge-fact', 'global', :content, 'test', :now)"
            ),
            {"content": "Y" * 5000, "now": now},
        )

    result = harness.assemble_prompt(engine, task["id"], max_tokens=40)

    assert result.estimated_tokens <= 40
    assert len(result.text) <= 40 * harness.CHARS_PER_TOKEN
    assert result.truncated is True
    assert "id: " + task["id"] in result.text


def test_invalid_limits_and_missing_task(engine):
    with pytest.raises(ValueError, match="max_tokens"):
        harness.assemble_prompt(engine, "missing", max_tokens=0)
    with pytest.raises(harness.TaskNotFoundError):
        harness.assemble_prompt(engine, "missing")
    task = tasks.add_task(engine, "limits")
    with pytest.raises(ValueError, match="trace_limit"):
        harness.assemble_prompt(engine, task["id"], trace_limit=-1)
