"""Lesson decay/reinforcement tests (issue #43)."""

import json
import time

import pytest
from click.testing import CliRunner
from sqlalchemy import text

from viable_agent_system import db, events, lessons
from viable_agent_system.cli import main

DAY = 86400.0


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "decay.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


def test_decay_reduces_confidence_from_reinforcement_anchor(engine):
    lesson = lessons.add_lesson(engine, "remember this", confidence=1.0)
    # Put the deterministic anchor at t=0; this simulates an old lesson.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE lessons SET created_at = 0, reinforced_at = 0 WHERE id = :id"),
            {"id": lesson["id"]},
        )
    changed = lessons.apply_decay(engine, decay_rate=1.0, now=DAY)
    assert changed == 1
    current = lessons.get_lesson(engine, lesson["id"])
    assert current is not None
    assert current["confidence"] == pytest.approx(1 / 2.718281828, rel=1e-6)
    assert any(e["type"] == "lesson.decayed" for e in events.read_events(engine, record_id=lesson["id"]))


def test_decay_is_idempotent_for_same_clock(engine):
    lesson = lessons.add_lesson(engine, "stable anchor", confidence=0.8)
    with engine.begin() as conn:
        conn.execute(text("UPDATE lessons SET created_at = 0, reinforced_at = 0 WHERE id = :id"), {"id": lesson["id"]})
    assert lessons.apply_decay(engine, decay_rate=0.5, now=2 * DAY) == 1
    after_first = lessons.get_lesson(engine, lesson["id"])
    assert after_first is not None
    assert lessons.apply_decay(engine, decay_rate=0.5, now=2 * DAY) == 0
    after_second = lessons.get_lesson(engine, lesson["id"])
    assert after_second is not None
    assert after_second["confidence"] == after_first["confidence"]


def test_reinforcement_raises_and_resets_anchor(engine):
    lesson = lessons.add_lesson(engine, "reinforce me", confidence=0.4)
    reinforced = lessons.reinforce_lesson(engine, lesson["id"], amount=0.3, now=10 * DAY)
    assert reinforced["confidence"] == pytest.approx(0.7)
    assert reinforced["reinforced_at"] == 10 * DAY

    # Decay from the new anchor, not the original creation time.
    assert lessons.apply_decay(engine, decay_rate=1.0, now=11 * DAY) == 1
    current = lessons.get_lesson(engine, lesson["id"])
    assert current is not None
    assert current["confidence"] == pytest.approx(0.7 / 2.718281828, rel=1e-6)
    reinforced_events = [e for e in events.read_events(engine, record_id=lesson["id"]) if e["type"] == "lesson.reinforced"]
    assert len(reinforced_events) == 1
    assert json.loads(reinforced_events[0]["payload"])["confidence"] == pytest.approx(0.7)


def test_reinforcement_caps_at_one_and_validates(engine):
    lesson = lessons.add_lesson(engine, "cap me", confidence=0.95)
    result = lessons.reinforce_lesson(engine, lesson["id"], amount=0.5)
    assert result["confidence"] == 1.0
    with pytest.raises(ValueError, match="positive"):
        lessons.reinforce_lesson(engine, lesson["id"], amount=0)


def test_retired_lessons_do_not_decay(engine):
    lesson = lessons.add_lesson(engine, "retired", confidence=0.8)
    lessons.retire_lesson(engine, lesson["id"])
    assert lessons.apply_decay(engine, now=time.time() + 30 * DAY) == 0


def test_migration_adds_reinforcement_anchor(engine):
    with engine.connect() as conn:
        columns = {row[1] for row in conn.execute(text("PRAGMA table_info(lessons)"))}
    assert "reinforced_at" in columns
