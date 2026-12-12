"""Tests for nested VSM-inspired views and hierarchy checks."""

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

    # Projection shape is consistent; this alone does not prove viability.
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


def test_verify_hierarchy_reports_valid_and_cycle(engine):
    from sqlalchemy import text

    org, unit, *_ = _two_level_graph(engine)
    assert recursion.verify_hierarchy(engine) == {"valid": True, "orphans": [], "cycles": []}
    with engine.begin() as conn:
        conn.execute(text("UPDATE tasks SET parent_id = :child WHERE id = :root"),
                     {"child": unit["id"], "root": org["id"]})
    report = recursion.verify_hierarchy(engine)
    assert report["valid"] is False
    assert report["cycles"] == [sorted([org["id"], unit["id"]])]
    # A corrupted cycle must not hang view traversal either.
    assert recursion.vsm_view(engine, org["id"])["root"]["id"] == org["id"]


def test_verify_empty_hierarchy(engine):
    assert recursion.verify_hierarchy(engine) == {"valid": True, "orphans": [], "cycles": []}


def test_verify_hierarchy_detects_missing_parent(engine):
    from sqlalchemy import text

    task = tasks.add_task(engine, "Orphan")
    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        conn.execute(text("UPDATE tasks SET parent_id = 'missing' WHERE id = :id"),
                     {"id": task["id"]})
        conn.commit()
        conn.execute(text("PRAGMA foreign_keys=ON"))
    assert recursion.verify_hierarchy(engine) == {
        "valid": False, "orphans": [task["id"]], "cycles": []
    }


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
    assert "task hierarchy valid (VSM viability not assessed)" in verify.output

    missing = runner.invoke(main, ["recursion", "view", "nope", *db_flag])
    assert missing.exit_code != 0


def test_ready_respects_dependencies_and_leases_at_both_levels(engine):
    from sqlalchemy import text
    import time

    org, unit, sibling, first, second = _two_level_graph(engine)
    external = tasks.add_task(engine, "External blocker")
    tasks.add_dependency(engine, unit["id"], external["id"])
    tasks.add_dependency(engine, second["id"], first["id"])
    incoming = tasks.add_task(engine, "Outside dependent")
    tasks.add_dependency(engine, incoming["id"], first["id"])
    scoped_deps = recursion.vsm_view(engine, unit["id"])["s2"]["dependencies"]
    assert {d["task_id"] for d in scoped_deps} == {unit["id"], second["id"]}
    assert incoming["id"] not in {d["task_id"] for d in scoped_deps}
    assert any(d["depends_on_id"] == external["id"]
               for d in recursion.vsm_view(engine, org["id"])["s2"]["dependencies"])
    with engine.begin() as conn:
        for task_id in (sibling["id"], first["id"]):
            conn.execute(text("INSERT INTO locks(record_type, record_id, owner, expires_at, heartbeat_at) "
                              "VALUES ('task', :id, 'agent', :expires, :now)"),
                         {"id": task_id, "expires": time.time() + 600, "now": time.time()})
    assert recursion.vsm_view(engine, org["id"])["s3"]["ready"] == []
    assert recursion.vsm_view(engine, unit["id"])["s3"]["ready"] == []
    tasks.complete_task(engine, external["id"])
    tasks.complete_task(engine, first["id"])
    with engine.begin() as conn:
        conn.execute(text("UPDATE locks SET expires_at = 0 WHERE record_id = :id"),
                     {"id": sibling["id"]})
    assert {t["id"] for t in recursion.vsm_view(engine, org["id"])["s3"]["ready"]} == {unit["id"], sibling["id"]}
    assert [t["id"] for t in recursion.vsm_view(engine, unit["id"])["s3"]["ready"]] == [second["id"]]


def test_cli_verify_fails_for_cycle(runner, tmp_path):
    from sqlalchemy import text

    path = tmp_path / "cycle.db"
    assert runner.invoke(main, ["init", "--db", str(path)]).exit_code == 0
    engine = db.make_engine(path)
    task = tasks.add_task(engine, "Cycle")
    with engine.begin() as conn:
        conn.execute(text("UPDATE tasks SET parent_id = id WHERE id = :id"), {"id": task["id"]})
    result = runner.invoke(main, ["recursion", "verify", "--db", str(path)])
    assert result.exit_code == 1
    assert "parent cycle" in result.output
