"""Textual dashboard over the local graph (Phase 5.1, issue #48).

The first TUI is intentionally a read-focused dashboard: it renders the
local graph's task queue, counts, recent traces, template plans, and sync
state without inventing a second data model. Mutations remain CLI/library
operations until later UI phases.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import DataTable, Footer, Header, Label, Static

from . import tasks, templates, traces
from .models import TemplatePlan


class DashboardApp(App[None]):
    """Read-only VAS dashboard."""

    TITLE = "Viable Agent System"
    CSS = """
    Screen { background: $surface; }
    #sidebar { width: 25%; border: round $primary; padding: 1; }
    #content { width: 75%; padding: 1; }
    #summary { height: auto; border: round $accent; padding: 1; }
    #task-table { height: 1fr; border: round $primary; }
    #detail { height: 8; border: round $secondary; padding: 1; }
    """
    BINDINGS = [
        ("r", "refresh", "Refresh"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, engine: Engine, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.engine = engine
        self._task_rows: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Dashboard", id="nav-dashboard")
                yield Label("Repos", id="nav-repos")
                yield Label("Issues", id="nav-issues")
                yield Label("Plans", id="nav-plans")
                yield Label("Agents", id="nav-agents")
                yield Label("Settings", id="nav-settings")
                yield Static("\nWork templates", id="template-list")
            with Vertical(id="content"):
                yield Static(id="summary")
                yield DataTable(id="task-table", cursor_type="row")
                yield Static("Select a task to view details.", id="detail")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#task-table", DataTable)
        table.add_columns("Title", "State", "Priority", "Check", "Version")
        self.refresh_dashboard()

    def action_refresh(self) -> None:
        self.refresh_dashboard()
        self.notify("Dashboard refreshed")

    def refresh_dashboard(self) -> None:
        rows = tasks.list_tasks(self.engine)
        self._task_rows = rows
        counts: dict[str, int] = {}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        summary = self.query_one("#summary", Static)
        summary.update(
            "Dashboard\n"
            f"Tasks: {len(rows)}  "
            f"Todo: {counts.get('todo', 0)}  "
            f"In progress: {counts.get('in_progress', 0)}  "
            f"Needs review: {counts.get('needs_review', 0)}  "
            f"Done: {counts.get('done', 0)}"
        )

        table = self.query_one("#task-table", DataTable)
        table.clear()
        for row in rows:
            table.add_row(
                str(row["title"]),
                str(row["status"]),
                str(row["priority"]),
                "yes" if row["check_cmd"] else "-",
                str(row["version"]),
                key=row["id"],
            )

        plan_rows = self._template_names()
        self.query_one("#template-list", Static).update(
            "\nWork templates\n" + ("\n".join(f"• {name}" for name in plan_rows) or "(none)")
        )

    def _template_names(self) -> list[str]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(TemplatePlan.name)
                .order_by(TemplatePlan.name.asc())
                .limit(10)
            ).all()
        return [str(row[0]) for row in rows]

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        task_id = str(event.row_key.value)
        task = tasks.get_task(self.engine, task_id)
        if task is None:
            return
        task_traces = traces.list_traces(self.engine, task_id)
        detail = (
            f"{task['title']}\n"
            f"State: {task['status']}  Priority: {task['priority']}  ID: {task['id']}\n"
            f"Body: {task['body'] or '(none)'}\n"
            f"Traces: {len(task_traces)}"
        )
        self.query_one("#detail", Static).update(detail)


def run(engine: Engine) -> None:
    """Run the dashboard against an already-initialized engine."""
    DashboardApp(engine).run()
