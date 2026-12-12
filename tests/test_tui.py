"""Textual dashboard tests (issue #48)."""

import asyncio

from click.testing import CliRunner
from textual.widgets import DataTable, Static

from viable_agent_system import db, tasks, templates, traces
from viable_agent_system.cli import main
from viable_agent_system.tui import DashboardApp


def _run(coro):
    return asyncio.run(coro)


def _engine(runner, tmp_path):
    path = tmp_path / "tui.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def test_dashboard_renders_graph_and_regions(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    task = tasks.add_task(engine, "Render the dashboard", body="TUI acceptance")
    traces.add_trace(engine, task["id"], "thought", "dashboard context")
    plan = templates.create_template(engine, "review loop")
    templates.add_step(engine, plan["id"], "Review")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            summary = app.query_one("#summary", Static)
            table = app.query_one("#task-table", DataTable)
            template_list = app.query_one("#template-list", Static)
            assert "Tasks: 1" in str(summary.content)
            assert len(table.rows) == 1
            assert "review loop" in str(template_list.content)
            assert app.query_one("#sidebar")
            assert app.query_one("#detail")

    _run(exercise())


def test_dashboard_refreshes(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    first = tasks.add_task(engine, "First")
    second = tasks.add_task(engine, "Second")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            table = app.query_one("#task-table", DataTable)
            assert len(table.rows) == 2
            await pilot.press("r")
            await pilot.pause()
            summary = app.query_one("#summary", Static)
            assert "Tasks: 2" in str(summary.content)
            assert first["id"] != second["id"]

    _run(exercise())


def test_tui_help_is_exposed():
    result = CliRunner(catch_exceptions=False).invoke(main, ["tui", "--help"])
    assert result.exit_code == 0
    assert "Open the Textual dashboard" in result.output


def test_tui_without_a_terminal_refuses_fast(tmp_path):
    """Regression for #98: `vas tui` over a pipe must not hang.

    CliRunner gives the command non-TTY pipes; without the isatty guard the
    Textual app blocks on stdin forever (this is also what the CLI fuzz
    property trips when hypothesis draws "tui").
    """
    result = CliRunner().invoke(main, ["tui", "--db", str(tmp_path / "tui.db")])
    assert result.exit_code == 2
    assert "interactive terminal" in result.output
