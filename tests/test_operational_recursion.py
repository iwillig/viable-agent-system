"""Operational VSM behavior at two nested levels (issue #85)."""

import json

import pytest
from sqlalchemy import text
from click.testing import CliRunner
from viable_agent_system import audit, db, events, lessons, pathology, recursion, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture
def engine(tmp_path):
    result = CliRunner(catch_exceptions=False).invoke(main, ["init", "--db", str(tmp_path / "nested.db")])
    assert result.exit_code == 0
    return db.make_engine(tmp_path / "nested.db")


def graph(engine):
    engineer = tasks.add_task(engine, "Engineer")
    team = tasks.add_task(engine, "Agent team", parent_id=engineer["id"])
    peer = tasks.add_task(engine, "Peer team", parent_id=engineer["id"])
    worker = tasks.add_task(engine, "Worker", parent_id=team["id"])
    return engineer, team, peer, worker


def present(row):
    assert row is not None
    return row


@pytest.mark.parametrize("level_index", [0, 1])
def test_s1_s2_s3_s4_operations_at_both_levels(engine, level_index):
    engineer, team, peer, worker = graph(engine)
    level = [engineer, team][level_index]
    expected_unit = (team if level_index == 0 else worker)
    # S1/S2: select a direct unit, atomically claim it, and observe the
    # lease. No other sibling is claimed in this test.
    first = recursion.run_level(engine, level["id"], owner="agent", claim=False)
    first = present(first)
    assert first["id"] == expected_unit["id"]
    claimed = recursion.run_level(engine, level["id"], owner="agent")
    claimed = present(claimed)
    assert claimed["id"] == expected_unit["id"]
    assert claimed["status"] == "in_progress"
    assert present(tasks.get_task(engine, expected_unit["id"]))["status"] == "in_progress"
    assert {row["id"] for row in recursion.vsm_view(engine, level["id"])["s3"]["ready"]} == \
        ({peer["id"]} if level_index == 0 else set())
    assert present(recursion.run_level(engine, level["id"], owner="agent", claim=False))["id"] == \
        (peer["id"] if level_index == 0 else "") if level_index == 0 else True
    with pytest.raises(RuntimeError):
        tasks.claim_task(engine, expected_unit["id"], owner="other")
    tasks.release_task(engine, expected_unit["id"], owner="agent")

    # S4: confidence-ordered, scoped to active subtree lessons only.
    other = lessons.add_lesson(engine, "Elsewhere", source_task_id=peer["id"])
    high = lessons.add_lesson(engine, "High", source_task_id=worker["id"])
    lessons.update_confidence(engine, high["id"], 0.9)
    low = lessons.add_lesson(engine, "Low", source_task_id=worker["id"])
    lessons.update_confidence(engine, low["id"], 0.2)
    global_lesson = lessons.add_lesson(engine, "Global")
    selected = lessons.list_lessons(engine, within_level=level["id"])
    assert {row["id"] for row in selected} == (
        {high["id"], low["id"], other["id"]} if level_index == 0 else {high["id"], low["id"]}
    )
    assert [row["confidence"] for row in selected] == sorted(
        [row["confidence"] for row in selected], reverse=True
    )
    assert (other["id"] in {row["id"] for row in selected}) == (level_index == 0)
    assert global_lesson["id"] not in {row["id"] for row in selected}
    lessons.reinforce_lesson(engine, low["id"], amount=0.1)
    assert present(lessons.get_lesson(engine, low["id"]))["confidence"] == pytest.approx(0.3)
    lessons.retire_lesson(engine, low["id"])
    assert low["id"] not in {row["id"] for row in lessons.list_lessons(engine, within_level=level["id"])}

    # S5: engineer-owned template/check policy, read-only at this level.
    template = tasks.add_task(engine, "Template", parent_id=level["id"])
    assert recursion.vsm_view(engine, level["id"])["s5"]["check_gates"] == []
    tasks.update_task(engine, template["id"], check_cmd="exit 0", writer="engineer")
    assert recursion.vsm_view(engine, level["id"])["s5"]["check_gates"] == ["exit 0"]

def test_nested_selection_never_reaches_arbitrary_descendants(engine):
    engineer, team, peer, worker = graph(engine)
    leaf = tasks.add_task(engine, "Grandchild", parent_id=worker["id"])
    assert present(recursion.run_level(engine, engineer["id"], owner="agent", claim=False))["id"] == team["id"]
    assert present(recursion.run_level(engine, team["id"], owner="agent"))["id"] == worker["id"]
    # The next nested level may still schedule its own direct child.
    assert present(recursion.run_level(engine, worker["id"], owner="agent"))["id"] == leaf["id"]
    assert recursion.run_level(engine, leaf["id"], owner="agent") is None
    assert present(tasks.get_task(engine, leaf["id"]))["status"] == "in_progress"


def test_cross_level_dependencies_block_independent_scheduling(engine):
    engineer, team, peer, worker = graph(engine)
    outside = tasks.add_task(engine, "Outside", parent_id=peer["id"])
    tasks.add_dependency(engine, worker["id"], outside["id"])
    assert present(recursion.run_level(engine, engineer["id"], owner="agent", claim=False))["id"] == team["id"]
    assert recursion.run_level(engine, team["id"], owner="agent") is None
    tasks.complete_task(engine, outside["id"])
    assert present(recursion.run_level(engine, team["id"], owner="agent"))["id"] == worker["id"]


def test_engineer_can_reparent_a_unit_and_its_work_follows(engine):
    engineer, team, peer, worker = graph(engine)
    tasks.update_task(engine, team["id"], parent_id=peer["id"], writer="engineer")
    # The moved unit is an S1 unit of its new parent; its worker belongs
    # to the nested unit level, not the engineer level.
    assert present(recursion.run_level(engine, engineer["id"], owner="agent", claim=False))["id"] == peer["id"]
    assert present(recursion.run_level(engine, peer["id"], owner="agent"))["id"] == team["id"]
    assert present(recursion.run_level(engine, team["id"], owner="agent"))["id"] == worker["id"]
    with pytest.raises(ValueError, match="cycle"):
        tasks.update_task(engine, engineer["id"], parent_id=team["id"], writer="engineer")
    with pytest.raises(ValueError, match="exists"):
        tasks.update_task(engine, team["id"], parent_id="missing")
    assert present(tasks.get_task(engine, team["id"]))["parent_id"] == peer["id"]


def test_empty_level_and_invalid_scope(engine):
    _, team, _, _ = graph(engine)
    with pytest.raises(ValueError, match="owner"):
        recursion.run_level(engine, team["id"], owner="")
    with pytest.raises(ValueError, match="lease_seconds"):
        recursion.run_level(engine, team["id"], owner="agent", lease_seconds=0)
    with pytest.raises(recursion.LevelNotFoundError):
        recursion.run_level(engine, "missing", owner="agent")


def test_s3_audit_failure_blocks_completion_and_s4_reflection_clears_it(engine):
    engineer, team, _, worker = graph(engine)
    body = "## Acceptance criteria\n- [ ] `exit 1`\n"
    failed = tasks.add_task(engine, "Failed", parent_id=team["id"], body=body)
    with pytest.raises(audit.AuditFailedError):
        tasks.complete_task(engine, failed["id"])
    assert present(tasks.get_task(engine, failed["id"]))["status"] != "done"
    with pytest.raises(audit.AuditFailedError):
        audit.complete_with_audit(engine, failed["id"])
    passing = tasks.add_task(engine, "Passing", parent_id=team["id"],
                             body="## Acceptance criteria\n- [ ] `exit 0`\n")
    assert tasks.complete_task(engine, passing["id"])["status"] == "done"
    before = pathology.scan(engine, level_id=engineer["id"])
    assert any(f.kind == "s4_starvation" for f in before)
    traces.add_trace(engine, passing["id"], "reflection", "Reviewed evidence")
    assert not pathology.scan(engine, level_id=engineer["id"])
    assert {f.kind for f in pathology.scan(engine)} == {f.kind for f in pathology.scan(engine, level_id=team["id"])}


def test_pathology_is_scoped_without_global_threshold_pollution(engine):
    engineer, team, peer, _ = graph(engine)
    for index in range(5):
        task = tasks.add_task(engine, f"Work {index}", parent_id=team["id"])
        tasks.claim_task(engine, task["id"], owner=f"agent-{index}")
    assert not pathology.scan(engine, level_id=peer["id"])
    # Scoped scans report the observed tasks without changing the global
    # overload policy.
    scoped = pathology.scan(engine, level_id=team["id"])
    assert {f.kind for f in scoped} == {"s2_overload"}
    assert len(pathology.overloaded_tasks(engine, level_id=team["id"])) == 5


def test_cli_level_run_and_membership_change_error(engine, tmp_path):
    engineer, team, _, worker = graph(engine)
    flags = ["--db", str(tmp_path / "nested.db")]
    result = CliRunner(catch_exceptions=False).invoke(main, ["recursion", "run", team["id"], "--owner", "agent", *flags])
    assert result.exit_code == 0
    assert "Worker" in result.output
    assert present(tasks.get_task(engine, worker["id"]))["status"] == "in_progress"
    assert present(tasks.get_task(engine, team["id"]))["status"] == "todo"
    # A direct parent reassignment after selection must not silently steal work.
    tasks.update_task(engine, team["id"], parent_id=engineer["id"])
    result = CliRunner(catch_exceptions=False).invoke(main, ["recursion", "run", team["id"], "--owner", "other", *flags])
    assert result.exit_code == 0
    assert result.output == "no eligible work\n"
    assert present(tasks.get_task(engine, worker["id"]))["status"] == "in_progress"
