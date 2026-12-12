"""Homomorphic recursion tests (issue #50).

The acceptance scenario: a nested task graph where the engineer level
(the root task) has agent-org units as children, and one of those units
is itself a level with its own sub-units. Both levels must exhibit the
same five VSM functions.
"""

import pytest
from click.testing import CliRunner

from viable_agent_system import db, lessons, recursion, tasks, traces
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "recursion.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def _two_level_graph(engine):
    """Engineer level: root -> two agent-org units; unit A is itself a level."""
    org = tasks.add_task(engine, "Ship the release", priority=1)
    unit_a = tasks.add_task(engine, "Agent: backend", parent_id=org["id"], priority=1)
    unit_b = tasks.add_task(engine, "Agent: frontend", parent_id=org["id"], priority=2)
    sub_a1 = tasks.add_task(engine, "Migrate schema", parent_id=unit_a["id"], priority=1)
    sub_a2 = tasks.add_task(engine, "Write API tests", parent_id=unit_a["id"], priority=2)
    return org, unit_a, unit_b, sub_a1, sub_a2


def test_levels_discover_both_recursion_levels(engine):
    org, unit_a, _unit_b, _s1, _s2 = _two_level_graph(engine)

    level_ids = recursion.levels(engine)

    # Root and the nested unit are both viable systems (levels).
    assert org["id"] in level_ids
    assert unit_a["id"] in level_ids
    # Leaf tasks are not levels.
    assert _s1["id"] not in level_ids


def test_same_five_functions_at_both_levels(engine):
    org, unit_a, _unit_b, _s1, _s2 = _two_level_graph(engine)
    expected = set(recursion.VSM_FUNCTIONS)

    engineer_view = recursion.vsm_view(engine, org["id"])
    agent_view = recursion.vsm_view(engine, unit_a["id"])

    # Homomorphism: identical function key sets at both levels.
    assert set(engineer_view) & expected == expected
    assert set(agent_view) & expected == expected
    assert set(engineer_view) == set(agent_view)
    # The levels differ in content, not structure: org level has 2 units,
    # agent level has its own 2 sub-units.
    assert len(engineer_view["s1"]["unit_ids"]) == 2
    assert len(agent_view["s1"]["unit_ids"]) == 2


def test_each_function_is_populated_at_both_levels(engine):
    org, unit_a, unit_b, sub_a1, sub_a2 = _two_level_graph(engine)

    # S2: dependency between the agent level's sub-units.
    tasks.add_dependency(engine, sub_a2["id"], sub_a1["id"])
    # S2: an active lease on a sub-unit.
    tasks.claim_task(engine, sub_a1["id"], owner="agent-1")
    # S3*: a recorded check gate on the org level's unit.
    tasks.update_task(engine, unit_a["id"], check_cmd="exit 0")
    tasks.run_check(engine, unit_a["id"])
    # S4: a trace and a lesson scoped to the org level.
    traces.add_trace(engine, org["id"], "reflection", "release plan held")
    lessons.add_lesson(engine, "Batch migrations early", source_task_id=sub_a1["id"])
    # S5: policy via check gates (and a template would appear here too).

    for level_id in (org["id"], unit_a["id"]):
        view = recursion.vsm_view(engine, level_id)
        assert view["s1"]["units"], "S1 must identify work units"
        assert view["s2"]["dependencies"] or view["s2"]["leases"], "S2 must be observable"
        assert isinstance(view["s3"]["queue"], list), "S3 queue present"
        assert view["s3_audit"]["checks"], "S3* audit must see recorded checks"
        assert isinstance(view["s4"]["traces"], list), "S4 traces present"
        assert isinstance(view["s5"]["check_gates"], list), "S5 policy present"

    # Level-specific content proves scoping, not leakage.
    org_view = recursion.vsm_view(engine, org["id"])
    agent_view = recursion.vsm_view(engine, unit_a["id"])
    assert sub_a1["id"] in org_view["s2"]["dependencies"][0].values() or any(
        sub_a1["id"] in (d["task_id"], d["depends_on_id"]) for d in org_view["s2"]["dependencies"]
    )
    assert any(d["task_id"] == sub_a2["id"] for d in agent_view["s2"]["dependencies"])
    # The lesson is scoped to the agent level's subtree (sub_a1 is under unit_a).
    assert any(l["content"] == "Batch migrations early" for l in agent_view["s4"]["lessons"])
    # The org-level trace belongs to the org level, not the agent level.
    assert any(t["content"] == "release plan held" for t in org_view["s4"]["traces"])
    assert not any(t["content"] == "release plan held" for t in agent_view["s4"]["traces"])
    assert unit_b["id"] not in agent_view["s1"]["unit_ids"]


def test_verify_recursion_reports_homomorphism(engine):
    _two_level_graph(engine)

    report = recursion.verify_recursion(engine)

    assert report["homomorphic"] is True
    level_ids = {level["level"] for level in report["levels"]}
    assert len(level_ids) >= 2
    for level in report["levels"]:
        assert level["missing"] == []
        assert set(level["functions"]) == set(recursion.VSM_FUNCTIONS)


def test_verify_recursion_empty_graph_is_vacuously_homomorphic(engine):
    report = recursion.verify_recursion(engine)
    assert report["homomorphic"] is True
    assert report["levels"] == []


def test_cli_recursion_view_and_verify(runner, tmp_path):
    db_flag = ["--db", str(tmp_path / "cli-recursion.db")]
    assert runner.invoke(main, ["init", *db_flag]).exit_code == 0
    engine = db.make_engine(tmp_path / "cli-recursion.db")
    org, unit_a, _unit_b, _s1, _s2 = _two_level_graph(engine)

    view = runner.invoke(main, ["recursion", "view", org["id"], *db_flag])
    assert view.exit_code == 0, view.output
    assert "S1 units:        2" in view.output
    assert "S5 policy:" in view.output

    verify = runner.invoke(main, ["recursion", "verify", *db_flag])
    assert verify.exit_code == 0, verify.output
    assert "homomorphic" in verify.output

    missing = runner.invoke(main, ["recursion", "view", "nope", *db_flag])
    assert missing.exit_code != 0
