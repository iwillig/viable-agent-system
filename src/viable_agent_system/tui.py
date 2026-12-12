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
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Label, Static

from . import tasks, templates, traces
from .models import TemplatePlan


class TaskTable(DataTable):
    """DataTable that reflows its column widths when the terminal resizes.

    App-level ``on_resize`` never fires here, and at mount time the table's
    region is still zero-width; widgets do receive Resize on first layout,
    so the reflow hangs off the table itself (#103).
    """

    def on_resize(self, event: events.Resize) -> None:
        reflow = getattr(self.app, "reflow_columns", None)
        if reflow is not None:
            reflow()


class TaskDetailModal(ModalScreen[None]):
    """Popup with one task's full record and trace log (#107).

    Replaces the old inline detail pane: selection opens this modal,
    ``escape`` (or a click outside) closes it again.
    """

    BINDINGS = [("escape", "dismiss", "Close")]
    CSS = """
    TaskDetailModal { align: center middle; }
    #modal-panel {
        width: 90%;
        height: 85%;
        border: round $primary;
        padding: 1 2;
        background: $surface;
    }
    #modal-hint { height: 1; color: $border; }
    """

    def __init__(self, title: str, body: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._title = title
        self._body = body

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-panel"):
            yield Label(self._title, id="modal-title")
            # VerticalScroll so tall bodies scroll instead of clipping.
            yield VerticalScroll(Static(self._body, id="modal-text"), id="modal-body")
            # The modal covers the app footer, so repeat the way out here.
            yield Label("escape closes", id="modal-hint")



class DashboardApp(App[None]):
    """Read-only VAS dashboard."""

    TITLE = "Viable Agent System"
    CSS = """
    Screen { background: $surface; }
    #sidebar { width: 25%; border: round $primary; padding: 1; }
    #content { width: 75%; padding: 1; }
    #summary { height: auto; border: round $accent; padding: 1; }
    #task-table { height: 1fr; border: round $primary; }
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
                # Only the sections this dashboard actually renders. Nav
                # items for future views belong here once they have one.
                yield Label("Dashboard", id="nav-dashboard")
                yield Static("\nWork templates", id="template-list")
            with Vertical(id="content"):
                yield Static(id="summary")
                yield TaskTable(id="task-table", cursor_type="row")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#task-table", DataTable)
        # State/Priority/Check get fixed widths; Title is sized to the
        # leftover space in _size_columns() so all four fit at 80 columns.
        table.add_column("Title")
        table.add_column("State", width=11)
        table.add_column("Priority", width=8)
        table.add_column("Check", width=6)
        self.refresh_dashboard()

    def reflow_columns(self) -> None:
        """Re-size the table columns against the current terminal width.

        A full refresh, not just a width tweak: DataTable caches its virtual
        (scrollable) size and only recomputes it when rows change, so the
        rows must be re-added after the widths change (#103).
        """
        if not self.query("#task-table"):
            return
        self.refresh_dashboard()

    def _size_columns(self, table: DataTable) -> None:
        """Give Title the leftover width so no column hides off-screen (#103).

        A column added with ``width=None`` keeps ``auto_width`` set, and
        auto_width render width comes from ``content_width`` — so the fixed
        width only takes effect once auto_width is cleared. Render width per
        column is ``2 * cell_padding + width``; that padding is counted here.
        """
        cols = list(table.columns.values())
        # Borders take 2; reserve 2 more so a visible vertical scrollbar
        # (many rows) cannot push the table into horizontal overflow.
        avail = table.region.width - 4
        pad = 2 * table.cell_padding
        if avail < 20 or not cols:
            return
        fixed = sum(pad + (col.width or 0) for col in cols[1:])
        title_w = max(8, avail - fixed - pad)
        cols[0].auto_width = False
        cols[0].width = title_w
        table.refresh()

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
        self._size_columns(table)
        for row in rows:
            table.add_row(
                _truncate(str(row["title"])),
                str(row["status"]),
                str(row["priority"]),
                "yes" if row["check_cmd"] else "-",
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
        trace_lines = "\n".join(
            f"- [{entry['type']}] {entry['content']}" for entry in task_traces
        )
        body = (
            f"State: {task['status']}  Priority: {task['priority']}  Version: {task['version']}\n"
            f"ID: {task['id']}\n"
            f"\nBody:\n{task['body'] or '(none)'}\n"
            f"\nTraces ({len(task_traces)}):\n{trace_lines or '(none)'}"
        )
        self.push_screen(TaskDetailModal(str(task["title"]), body))


def _truncate(text: str, limit: int = 30) -> str:
    """Cap displayed titles so the Title column cannot eat the row."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run(engine: Engine) -> None:
    """Run the dashboard against an already-initialized engine."""
    DashboardApp(engine).run()
