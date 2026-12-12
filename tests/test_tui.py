"""Textual operations-room tests (issue #109)."""

import asyncio

from click.testing import CliRunner
from textual.containers import VerticalScroll
from textual.widgets import DataTable, Static

from viable_agent_system import db, tasks, traces
from viable_agent_system.cli import main
from viable_agent_system.tui import AlertsScreen, DashboardApp, TaskDetailModal


def _run(coro):
    return asyncio.run(coro)


def _engine(runner, tmp_path):
    path = tmp_path / "tui.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def _overloaded(runner, tmp_path, count=4):
    """A level with `count` in-progress units: trips the S2 overload scan."""
    engine = _engine(runner, tmp_path)
    level = tasks.add_task(engine, "Level")
    for index in range(count):
        child = tasks.add_task(engine, f"Unit {index}", parent_id=level["id"])
        tasks.update_task(engine, child["id"], status="in_progress")
    return engine, level


def test_opsroom_renders_regions(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    task = tasks.add_task(engine, "Render the opsroom", body="TUI acceptance")
    traces.add_trace(engine, task["id"], "thought", "opsroom context")

    async def exercise():
        app = DashboardApp(engine)
        # Wide enough for all three panels (narrow terminals drop the feed).
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            assert app.query_one("#status-bar")
            assert app.query_one("#alerts")
            gauges = app.query_one("#vsm-body", Static)
            assert "work in progress" in str(gauges.content)
            assert "templates" in str(gauges.content)
            assert "ACTIVITY FEED" in str(app.query_one("#feed-body", Static).content)
            assert "WORK BOARD" in str(app.query_one("#board-title", Static).content)
            # A clean graph: the alerts strip is nominal, not orange.
            strip = app.query_one("#alerts", Static)
            assert "no active alerts" in str(strip.content)
            assert "nominal" in strip.classes

    _run(exercise())


def test_alerts_strip_reports_overload(tmp_path):
    """Pain signals bypass the hierarchy: findings surface without navigation."""
    runner = CliRunner(catch_exceptions=False)
    engine, level = _overloaded(runner, tmp_path)

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            strip = app.query_one("#alerts", Static)
            assert "4 tasks are in progress" in str(strip.content)
            assert "nominal" not in strip.classes

    _run(exercise())


def test_alerts_screen_lists_findings(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine, _level = _overloaded(runner, tmp_path)

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.press("d")
            await pilot.pause()
            screen = app.screen
            assert isinstance(screen, AlertsScreen)
            body = str(screen.query_one("#alerts-text", Static).content)
            assert "too much work in progress" in body
            assert "4 tasks are in progress" in body
            assert "tasks: " in body
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, AlertsScreen)

    _run(exercise())


def test_alerts_screen_is_clear_when_clean(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.press("d")
            await pilot.pause()
            body = str(app.screen.query_one("#alerts-text", Static).content)
            assert "no active alerts" in body

    _run(exercise())


def test_level_and_filter_cycle(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    # A level is a task with children (#112): two nested levels, plus a
    # childless root that must not become selectable.
    first = tasks.add_task(engine, "First level")
    tasks.add_task(engine, "First unit", parent_id=first["id"])
    second = tasks.add_task(engine, "Second level")
    tasks.add_task(engine, "Second unit", parent_id=second["id"])
    tasks.add_task(engine, "Standalone root")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            status = app.query_one("#status-bar", Static)
            table = app.query_one("#work-table", DataTable)
            assert "level 1/2" in str(status.content)
            assert len(table.rows) == 1  # the first level's unit
            await pilot.press("l")
            await pilot.pause()
            assert "level 2/2" in str(status.content)
            assert len(table.rows) == 1  # the second level's unit
            await pilot.press("l")
            await pilot.pause()
            assert "level 1/2" in str(status.content)
            await pilot.press("f")
            await pilot.pause()
            assert "filter todo" in str(status.content)
            assert len(table.rows) == 1
            await pilot.press("f")
            await pilot.pause()
            assert "filter in_progress" in str(status.content)
            assert len(table.rows) == 0

    _run(exercise())


def test_flat_graph_shows_top_level_queue(tmp_path):
    """Regression for #112: a childless root is not a level.

    On a flat graph the room must show the top-level queue with global
    gauges instead of defaulting to an empty childless 'level'.
    """
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    for title in ("One", "Two", "Three"):
        tasks.add_task(engine, title)

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test() as pilot:
            await pilot.pause()
            status = app.query_one("#status-bar", Static)
            table = app.query_one("#work-table", DataTable)
            gauges = app.query_one("#vsm-body", Static)
            assert "top level" in str(status.content)
            assert len(table.rows) == 3
            assert "0/3" in str(gauges.content)
            await pilot.press("l")  # nothing to cycle; must not crash
            await pilot.pause()
            assert len(table.rows) == 3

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
            table = app.query_one("#work-table", DataTable)
            assert len(table.columns) == 3
            rendered = sum(2 * table.cell_padding + (col.width or 0) for col in table.columns.values())
            assert rendered <= table.region.width - 2
            assert not table.show_horizontal_scrollbar
            # Narrow degradation: the feed yields so the board keeps columns.
            assert app.query_one("#feedcol").styles.display == "none"

    _run(exercise())


def test_selection_opens_detail_modal_and_escape_closes(tmp_path):
    """#107: details live in a modal popup; the opsroom stays ambient."""
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    # Tall enough to overflow the modal at 80x24 so scrolling is exercised.
    # The work board lists a level's children, so the task needs a parent.
    level = tasks.add_task(engine, "Level")
    task = tasks.add_task(engine, "Tall detail", parent_id=level["id"], body="x" * 3000)
    traces.add_trace(engine, task["id"], "thought", "ctx")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            # The schema panel precedes the work board in DOM order and
            # would take default focus; aim the selection at the board.
            app.query_one("#work-table").focus()
            await pilot.press("enter")
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, TaskDetailModal)
            content = str(modal.query_one("#modal-text", Static).content)
            assert "Version:" in content
            assert "Traces (1):" in content
            assert "[thought] ctx" in content
            body = modal.query_one("#modal-body", VerticalScroll)
            body.scroll_end(animate=False)
            await pilot.pause()
            assert body.scroll_offset.y > 0
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, TaskDetailModal)

    _run(exercise())


def test_schema_panel_lists_reflected_tables(tmp_path):
    """#116: the schema panel reflects the live database, not a description."""
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    tasks.add_task(engine, "Schema subject")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test(size=(120, 34)) as pilot:
            await pilot.pause()
            schema = app.query_one("#schema-table", DataTable)
            keys = [str(row.value) for row in schema.rows]
            assert "tasks" in keys
            assert "alembic_version" in keys
            assert schema.get_row("tasks")[2] == "1"  # the one seeded task
            title = app.query_one("#schema-title", Static)
            assert "SCHEMA" in str(title.content)

    _run(exercise())


def test_schema_selection_opens_column_modal(tmp_path):
    runner = CliRunner(catch_exceptions=False)
    engine = _engine(runner, tmp_path)
    tasks.add_task(engine, "Schema subject")

    async def exercise():
        app = DashboardApp(engine)
        async with app.run_test(size=(120, 34)) as pilot:
            await pilot.pause()
            schema = app.query_one("#schema-table", DataTable)
            schema.focus()
            keys = [str(row.value) for row in schema.rows]
            schema.move_cursor(row=keys.index("tasks"), animate=False)
            await pilot.press("enter")
            await pilot.pause()
            modal = app.screen
            assert isinstance(modal, TaskDetailModal)
            content = str(modal.query_one("#modal-text", Static).content)
            assert "pk" in content
            assert "title" in content
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, TaskDetailModal)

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