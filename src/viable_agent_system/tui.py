"""Textual operations room over the local graph (issue #109).

Laid out after Stafford Beer's Project Cybersyn operations room: an
algedonic strip for pain signals that bypass the hierarchy, VSM instrument
gauges, a live event feed, and a work board for the current recursion
level. The room exists for decision-making, not data entry: read-focused,
with mutations left to the CLI and library (#48). Every readout traces to
an existing module API — ``recursion.vsm_view`` for the instruments,
``pathology.scan`` for the algedonic channel, ``events.read_events`` for
the feed — so nothing on screen is invented.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Label, Static

from . import events as eventlog
from . import pathology, recursion, tasks, traces
from .models import Lock, Task, TemplatePlan, Trace

# Functional colour language (approved prototype, 2026-12-12): orange is
# alert/action, cyan is readout/live data, amber is secondary warning.
ORANGE = "#e8622c"
CYAN = "#39c5cf"
AMBER = "#e8b339"
DIM = "#8a8a8a"
PANEL = "#2a2e33"
BG = "#101214"
BAR_BG = "#1b1f23"

#: Work-board filter cycle for the ``f`` key.
_FILTERS: tuple[str | None, ...] = (None, "todo", "in_progress", "done")

#: Feed lines at or beyond this width would wrap the middle panel.
_FEED_LIMIT = 34


class OpsRoomLayout(Horizontal):
    """Panel row that degrades the room on narrow terminals (#109).

    App-level ``on_resize`` never fires here (#103), so the width check
    hangs off the layout container itself.
    """

    def on_resize(self, event: events.Resize) -> None:
        adapt = getattr(self.app, "_adapt_panels", None)
        if adapt is not None:
            adapt(event.size.width)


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


class DeviationLogScreen(ModalScreen[None]):
    """The algedonic channel: current pathology findings (#109).

    Findings are recomputed on every refresh, so this view shows what is
    deviating *now*; escalation state over time is not stored yet.
    """

    BINDINGS = [("escape", "dismiss", "Close")]
    CSS = """
    DeviationLogScreen { align: center middle; }
    #dev-panel {
        width: 90%;
        height: 80%;
        border: round """ + ORANGE + """;
        padding: 1 2;
        background: $surface;
    }
    #dev-hint { height: 1; color: $border; }
    """

    def __init__(self, findings: list[dict[str, Any]], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._findings = findings

    def compose(self) -> ComposeResult:
        with Vertical(id="dev-panel"):
            yield Label("Deviation log — algedonic channel", id="dev-title")
            yield VerticalScroll(Static(self._body(), id="dev-text"), id="dev-body")
            yield Label("escape closes", id="dev-hint")

    def _body(self) -> str:
        if not self._findings:
            return "all channels nominal"
        return "\n\n".join(
            f"{finding['severity'].upper()} {finding['kind']}: {finding['message']}"
            f"\n  tasks: {', '.join(finding['task_ids']) or '-'}"
            for finding in self._findings
        )


class DashboardApp(App[None]):
    """Read-only VAS operations room."""

    TITLE = "Viable Agent System"
    CSS = f"""
    Screen {{ background: {BG}; }}
    #status-bar {{ height: 1; background: {BAR_BG}; color: {DIM}; padding: 0 1; }}
    #algedonic {{ height: 3; border: round {ORANGE}; color: {ORANGE}; padding: 0 1; }}
    #algedonic.nominal {{ border: round {PANEL}; color: {DIM}; }}
    #panels {{ height: 1fr; }}
    #vsm {{ width: 27%; border: round {PANEL}; padding: 0 1; }}
    #feedcol {{ width: 33%; border: round {PANEL}; padding: 0 1; }}
    #boardcol {{ width: 40%; border: round {PANEL}; padding: 0 1; }}
    /* Below ~100 columns three panels cannot all stay legible: drop the
       feed and split the room in two so the work board keeps its columns. */
    #panels.narrow #feedcol {{ display: none; }}
    #panels.narrow #vsm {{ width: 50%; }}
    #panels.narrow #boardcol {{ width: 50%; }}
    #work-table {{ height: 1fr; }}
    #board-hint {{ height: 1; color: {DIM}; }}
    """
    BINDINGS = [
        ("d", "deviations", "Deviations"),
        ("f", "filter", "Filter"),
        ("l", "level", "Level"),
        ("r", "refresh", "Refresh"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, engine: Engine, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.engine = engine
        self._levels: list[str] = []
        self._level: str | None = None
        self._filter: str | None = None
        self._findings: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(id="status-bar")
        yield Static(id="algedonic")
        with OpsRoomLayout(id="panels"):
            with Vertical(id="vsm"):
                yield Static(id="vsm-body")
            with Vertical(id="feedcol"):
                yield Static(id="feed-body")
            with Vertical(id="boardcol"):
                yield Static(id="board-title")
                yield TaskTable(id="work-table", cursor_type="row")
                yield Static(id="board-hint")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#work-table", DataTable)
        # State/Priority get fixed widths; Title is sized to the leftover
        # space in _size_columns() so all three fit at 80 columns.
        table.add_column("Title")
        table.add_column("State", width=12)
        table.add_column("Pri", width=3)
        self.refresh_dashboard()

    def reflow_columns(self) -> None:
        """Re-size the table columns against the current terminal width.

        A full refresh, not just a width tweak: DataTable caches its virtual
        (scrollable) size and only recomputes it when rows change, so the
        rows must be re-added after the widths change (#103).
        """
        if not self.query("#work-table"):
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

    def _adapt_panels(self, width: int) -> None:
        panels = self.query_one("#panels")
        if width < 100:
            panels.add_class("narrow")
        else:
            panels.remove_class("narrow")

    def action_refresh(self) -> None:
        self.refresh_dashboard()
        self.notify("Opsroom refreshed")

    def action_level(self) -> None:
        """Cycle the recursion level the room is looking at."""
        if not self._levels:
            self.notify("No recursion levels — a level is a task with children")
            return
        index = self._levels.index(self._level) if self._level in self._levels else 0
        self._level = self._levels[(index + 1) % len(self._levels)]
        self.refresh_dashboard()

    def action_filter(self) -> None:
        """Cycle the work board's status filter."""
        index = _FILTERS.index(self._filter)
        self._filter = _FILTERS[(index + 1) % len(_FILTERS)]
        self.refresh_dashboard()

    def action_deviations(self) -> None:
        self.push_screen(DeviationLogScreen(self._findings))

    def _selectable_levels(self) -> list[str]:
        """The tasks that actually have children: the levels this room shows.

        ``recursion.levels`` also returns childless roots, but a root without
        children is not a level (``docs/design.md``); defaulting to one leaves
        an empty work board on a flat graph (#112).
        """
        with self.engine.connect() as conn:
            parents = {
                row[0]
                for row in conn.execute(
                    select(Task.parent_id).where(Task.parent_id.isnot(None))
                ).all()
            }
        return [tid for tid in recursion.levels(self.engine) if tid in parents]

    def refresh_dashboard(self) -> None:
        self._levels = self._selectable_levels()
        if self._level not in self._levels:
            self._level = self._levels[0] if self._levels else None
        self._findings = [
            finding.as_dict()
            for finding in pathology.scan(self.engine, level_id=self._level)
        ]
        view = recursion.vsm_view(self.engine, self._level) if self._level else None

        level_title = ""
        if self._level is not None:
            task = tasks.get_task(self.engine, self._level)
            level_title = _truncate(str(task["title"])) if task else self._level
        if self._level is not None:
            index = self._levels.index(self._level) + 1
            scope = f"level {index}/{len(self._levels)}: {level_title}"
        else:
            scope = "top level"
        self.query_one("#status-bar", Static).update(
            f"VAS OPSROOM  ·  {scope}"
            f"  ·  {len(self._findings)} algedonic  ·  filter {self._filter or 'all'}"
        )

        strip = self.query_one("#algedonic", Static)
        if self._findings:
            strip.update(
                "⚠ ALGEDONIC  "
                + "  ·  ".join(
                    _truncate(finding["message"], 48) for finding in self._findings
                )
            )
            strip.remove_class("nominal")
        else:
            strip.update("✓ all channels nominal")
            strip.add_class("nominal")

        self.query_one("#vsm-body", Static).update(self._gauge_markup(view))
        self.query_one("#feed-body", Static).update(self._feed_markup())
        self.query_one("#board-title", Static).update(
            f"[bold]WORK BOARD[/]  ·  {level_title or 'top level'}"
            f"  ·  filter {self._filter or 'all'}"
        )
        self.query_one("#board-hint", Static).update(
            "enter opens detail  ·  keys in footer"
        )

        table = self.query_one("#work-table", DataTable)
        table.clear()
        self._size_columns(table)
        for row in self._board_rows(view):
            table.add_row(
                _truncate(str(row["title"])),
                str(row["status"]),
                str(row["priority"]),
                key=row["id"],
            )

    def _board_rows(self, view: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Units at the current level, honouring the status filter."""
        if view is not None:
            units = view["s1"]["units"]
        else:
            with self.engine.connect() as conn:
                units = [
                    dict(row)
                    for row in conn.execute(
                        select(Task).where(Task.parent_id.is_(None))
                    ).mappings().all()
                ]
        if self._filter is not None:
            units = [u for u in units if u["status"] == self._filter]
        return units

    def _gauges(self, view: dict[str, Any] | None) -> dict[str, int]:
        """The numbers behind each instrument, scoped to the level or global."""
        if view is not None:
            units = view["s1"]["units"]
            checks = view["s3_audit"]["checks"]
            return {
                "units": len(units),
                "in_progress": sum(1 for u in units if u["status"] == "in_progress"),
                "leases": len(view["s2"]["leases"]),
                "ready": len(view["s3"]["ready"]),
                "queue": len(view["s3"]["queue"]),
                "checks": len(checks),
                "failed": sum(1 for c in checks if c["check_exit"] != 0),
                "traces": len(view["s4"]["traces"]),
                "templates": len(view["s5"]["templates"]),
            }
        with self.engine.connect() as conn:
            units = conn.execute(
                select(Task).where(Task.parent_id.is_(None))
            ).mappings().all()
            leases = conn.execute(
                select(func.count())
                .select_from(Lock)
                .where(Lock.record_type == "task", Lock.expires_at > time.time())
            ).scalar_one()
            checks = conn.execute(
                select(func.count())
                .select_from(Task)
                .where(Task.check_run_at.isnot(None), Task.check_exit != 0)
            ).scalar_one()
            traces_count = conn.execute(
                select(func.count()).select_from(Trace)
            ).scalar_one()
            templates_count = conn.execute(
                select(func.count()).select_from(TemplatePlan)
            ).scalar_one()
        return {
            "units": len(units),
            "in_progress": sum(1 for u in units if u["status"] == "in_progress"),
            "leases": int(leases),
            "ready": sum(1 for u in units if u["status"] == "todo"),
            "queue": len(units),
            "checks": int(checks),
            "failed": int(checks),
            "traces": int(traces_count),
            "templates": int(templates_count),
        }

    def _gauge_markup(self, view: dict[str, Any] | None) -> str:
        g = self._gauges(view)
        kinds = {finding["kind"] for finding in self._findings}
        lines = [f"[{DIM}]VSM INSTRUMENTS[/]"]
        lines.append(
            f"[{CYAN}]S1 units {_bar(g['in_progress'], g['units'])}"
            f" {g['in_progress']}/{g['units']}[/]"
        )
        s2 = ORANGE if "s2_overload" in kinds else CYAN
        lines.append(f"[{s2}]S2 coord {_bar(g['leases'], 6)} {g['leases']} leases[/]")
        lines.append(
            f"[{CYAN}]S3 ctrl  {_bar(g['ready'], g['queue'])}"
            f" {g['ready']} ready[/]"
        )
        s3a = ORANGE if g["failed"] else CYAN
        lines.append(
            f"[{s3a}]S3* audt  {_bar(g['failed'], g['checks'])}"
            f" {g['failed']} failed[/]"
        )
        s4 = AMBER if "s4_starvation" in kinds else CYAN
        lines.append(f"[{s4}]S4 intel {_bar(g['traces'], 6)} {g['traces']} traces[/]")
        lines.append(f"[{CYAN}]S5 policy {_bar(g['templates'], 6)} {g['templates']} tmpl[/]")
        return "\n".join(lines)

    def _feed_markup(self) -> str:
        events = eventlog.read_events(self.engine)[-10:]
        lines = [f"[{DIM}]DATA FEED (telex, live)[/]"]
        if not events:
            lines.append(f"[{DIM}](no events yet)[/]")
        for event in events:
            moment = datetime.fromtimestamp(float(event["created_at"])).strftime("%H:%M")
            kind = str(event["type"])
            record = str(event["record_id"] or "-")
            colour = ORANGE if ("fail" in kind or "pathology" in kind) else CYAN
            line = _truncate(f"{moment} {kind} {record}", _FEED_LIMIT)
            lines.append(f"[{colour}]{line}[/]")
        return "\n".join(lines)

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
            f"State: {task['status']}  Priority: {task['priority']}"
            f"  Version: {task['version']}\n"
            f"ID: {task['id']}\n"
            f"\nBody:\n{task['body'] or '(none)'}\n"
            f"\nTraces ({len(task_traces)}):\n{trace_lines or '(none)'}"
        )
        self.push_screen(TaskDetailModal(str(task["title"]), body))


def _bar(value: float, capacity: float) -> str:
    """A six-cell segmented gauge; capacity 0 renders empty."""
    filled = 0 if capacity <= 0 else max(0, min(6, round(6 * value / capacity)))
    return "[" + "█" * filled + "░" * (6 - filled) + "]"


def _truncate(text: str, limit: int = 30) -> str:
    """Cap displayed titles so a long row cannot eat the panel."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run(engine: Engine) -> None:
    """Run the operations room against an already-initialized engine."""
    DashboardApp(engine).run()