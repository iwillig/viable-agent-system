"""Template plan tests (issue #45)."""

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, tasks, templates
from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "templates.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_template_steps_and_projection_granularity(engine):
    template = templates.create_template(
        engine,
        "quality loop",
        description="review → test → implement → review",
        projection_granularity="coarse",
    )
    templates.add_step(engine, template["id"], "Review codebase", body="Inspect the repository")
    templates.add_step(engine, template["id"], "Write failing test", check_cmd="exit 1")
    templates.add_step(engine, template["id"], "Implement")

    local = templates.project_template(engine, template["id"], target="local")
    remote = templates.project_template(engine, template["id"], target="remote")
    assert local["projection"] == "fine"
    assert len(local["steps"]) == 3
    assert remote["projection"] == "coarse"
    assert remote["step_count"] == 3
    assert "steps" not in remote

    fine = templates.create_template(engine, "fine loop", projection_granularity="fine")
    templates.add_step(engine, fine["id"], "Make pass")
    fine_remote = templates.project_template(engine, fine["id"], target="remote")
    assert fine_remote["projection"] == "fine"
    assert len(fine_remote["steps"]) == 1


def test_instantiate_creates_local_parent_and_children(engine):
    template = templates.create_template(engine, "review loop", description="repeatable")
    templates.add_step(engine, template["id"], "Review codebase")
    templates.add_step(engine, template["id"], "Make pass", check_cmd="exit 0")

    result = templates.instantiate(engine, template["id"], title="PR 123 review")

    assert result["parent"]["title"] == "PR 123 review"
    assert len(result["children"]) == 2
    assert all(child["parent_id"] == result["parent"]["id"] for child in result["children"])
    assert all(child["template_id"] == template["id"] for child in result["children"])
    assert [child["title"] for child in result["children"]] == ["Review codebase", "Make pass"]
    assert events.read_events(engine, record_type="template_plan")[-1]["type"] == "template.instantiated"


def test_template_validation(engine):
    with pytest.raises(ValueError, match="name"):
        templates.create_template(engine, " ")
    with pytest.raises(ValueError, match="granularity"):
        templates.create_template(engine, "bad", projection_granularity="medium")
    with pytest.raises(KeyError, match="not found"):
        templates.add_step(engine, "missing", "step")
    template = templates.create_template(engine, "valid")
    with pytest.raises(ValueError, match="title"):
        templates.add_step(engine, template["id"], " ")
    with pytest.raises(ValueError, match="target"):
        templates.project_template(engine, template["id"], target="github")


def test_template_events_are_recorded(engine):
    template = templates.create_template(engine, "audited")
    templates.add_step(engine, template["id"], "step")
    types = [event["type"] for event in events.read_events(engine, record_type="template_plan")]
    assert types == ["template.created", "template.step_added"]
