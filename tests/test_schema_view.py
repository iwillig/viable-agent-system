"""schema_view tests (issue #119): one reflection source for TUI and MCP."""

from click.testing import CliRunner

from viable_agent_system import db, schema_view, tasks
from viable_agent_system.cli import main


def _engine(tmp_path):
    path = tmp_path / "schema.db"
    result = CliRunner().invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_table_stats_counts_reflected_rows(tmp_path):
    engine = _engine(tmp_path)
    tasks.add_task(engine, "Counted")
    tasks.add_task(engine, "Also counted")
    stats = schema_view.table_stats(engine)
    assert stats["tasks"]["rows"] == 2
    assert stats["tasks"]["columns"] > 5
    assert "events" in stats


def test_describe_marks_pk_and_foreign_keys(tmp_path):
    engine = _engine(tmp_path)
    parent = tasks.add_task(engine, "Parent")
    tasks.add_task(engine, "Child", parent_id=parent["id"])
    tasks_text = schema_view.describe_text(engine, "tasks")
    assert "pk" in tasks_text
    assert "parent_id" in tasks_text
    deps_text = schema_view.describe_text(engine, "task_deps")
    assert "fk" in deps_text
    assert "-> tasks(" in deps_text