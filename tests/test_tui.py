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


def test_sidebar_has_no_unimplemented_nav_labels(tmp_path):
    """Regression for #103: no clickable-looking labels without actions."""
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            for nav in ("nav-repos", "nav-issues", "nav-plans", "nav-agents", "nav-settings"):
                assert not app.query(f"#{nav}"), f"{nav} must not exist"
            assert app.query_one("#nav-dashboard")

    _run(exercise())


def test_table_columns_fit_at_80_columns(tmp_path):
    """Regression for #103: all columns visible at the default terminal size."""
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    tasks.add_task(
        engine,
        "A very long task title that would eat the row if the column fit to content",
    )

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            table = app.query_one("#task-table", DataTable)
            assert len(table.columns) == 4
            rendered = sum(2 * table.cell_padding + (col.width or 0) for col in table.columns.values())
            assert rendered <= table.region.width - 2
            assert not table.show_horizontal_scrollbar

    _run(exercise())


def test_detail_shows_version_traces_and_scrolls_when_tall(tmp_path):
    """Regression for #103: detail pane caps and scrolls instead of clipping."""
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    task = tasks.add_task(engine, "Tall detail", body="x" * 300)
    traces.add_trace(engine, task["id"], "thought", "ctx")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            detail = app.query_one("#detail")
            content = str(app.query_one("#detail-text", Static).content)
            assert "Version:" in content
            assert "Traces: 1" in content
            assert detail.region.height <= 12
            detail.scroll_end(animate=False)
            await pilot.pause()
            assert detail.scroll_offset.y > 0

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
