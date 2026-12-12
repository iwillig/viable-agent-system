"""Textual operations room over the local graph (issue #109).

Laid out after Stafford Beer's Project Cybersyn operations room, but
speaking plain language (issue #114): an alerts strip for pain signals,
system-health gauges, a live activity feed, and a work board for the
current level. The room exists for decision-making, not data entry:
read-focused, with mutations left to the CLI and library (#48). Every
readout traces to an existing module API — ``recursion.vsm_view`` for the
gauges, ``pathology.scan`` for the alerts, ``events.read_events`` for the
feed — so nothing on screen is invented. ``manual/tui.md`` carries the
glossary mapping plain terms back to the VSM systems.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from sqlalchemy import MetaData, Table, func, inspect, select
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

#: Plain-language labels for pathology finding kinds (#114).
_ALERT_LABELS = {
    "s2_overload": "too much work in progress",
    "s4_starvation": "completed work without reflection",
}

#: Feed lines at or beyond this width would wrap the middle panel.
_FEED_LIMIT = 32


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


class AlertsScreen(ModalScreen[None]):
    """The alerts screen: current pathology findings (#109, #114).

    Findings are recomputed on every refresh, so this view shows what is
    deviating *now*; escalation state over time is not stored yet.
    """

    BINDINGS = [("escape", "dismiss", "Close")]
    CSS = """
    AlertsScreen { align: center middle; }
    #alerts-panel {
        width: 90%;
        height: 80%;
        border: round """ + ORANGE + """;
        padding: 1 2;
        background: $surface;
    }
    #alerts-hint { height: 1; color: $border; }
    """

    def __init__(self, findings: list[dict[str, Any]], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._findings = findings

    def compose(self) -> ComposeResult:
        with Vertical(id="alerts-panel"):
            yield Label("Alerts", id="alerts-title")
            yield VerticalScroll(Static(self._body(), id="alerts-text"), id="alerts-body")
            yield Label("escape closes", id="alerts-hint")

    def _body(self) -> str:
        if not self._findings:
            return "no active alerts"
        return "\n\n".join(
            f"{finding['severity'].upper()} · "
            f"{_ALERT_LABELS.get(finding['kind'], finding['kind'])}"
            f"\n  {finding['message']}"
            f"\n  tasks: {', '.join(finding['task_ids']) or '-'}"
            for finding in self._findings
        )


class DashboardApp(App[None]):
    """Read-only VAS operations room."""

    TITLE = "Viable Agent System"
    CSS = f"""
    Screen {{ background: {BG}; }}
    #status-bar {{ height: 1; background: {BAR_BG}; color: {DIM}; padding: 0 1; }}
    #alerts {{ height: 3; border: round {ORANGE}; color: {ORANGE}; padding: 0 1; }}
    #alerts.nominal {{ border: round {PANEL}; color: {DIM}; }}
    #panels {{ height: 1fr; }}
    #leftcol {{ width: 29%; }}
    #vsm {{ height: auto; border: round {PANEL}; padding: 0 1; }}
    #schema {{ height: 1fr; border: round {PANEL}; padding: 0 1; }}
    #schema-table {{ height: 1fr; }}
    #feedcol {{ width: 31%; border: round {PANEL}; padding: 0 1; }}
    #boardcol {{ width: 40%; border: round {PANEL}; padding: 0 1; }}
    /* Below ~100 columns three panels cannot all stay legible: drop the
       feed and split the room in two so the work board keeps its columns. */
    #panels.narrow #feedcol {{ display: none; }}
    #panels.narrow #leftcol {{ width: 50%; }}
    #panels.narrow #boardcol {{ width: 50%; }}
    #work-table {{ height: 1fr; }}
    #board-hint {{ height: 1; color: {DIM}; }}
    """
    BINDINGS = [
        ("d", "alerts", "Alerts"),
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
        self._schema_names: set[str] = set()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(id="status-bar")
        yield Static(id="alerts")
        with OpsRoomLayout(id="panels"):
            with Vertical(id="leftcol"):
                with Vertical(id="vsm"):
                    yield Static(id="vsm-body")
                # The data model underneath, reflected from the database
                # (#116): tables with column/row counts, drill into columns.
                with Vertical(id="schema"):
                    yield Static(id="schema-title")
                    yield TaskTable(id="schema-table", cursor_type="row")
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
        schema = self.query_one("#schema-table", DataTable)
        schema.add_column("Table", width=14)
        schema.add_column("Cols", width=4)
        schema.add_column("Rows", width=5)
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

    def action_alerts(self) -> None:
        self.push_screen(AlertsScreen(self._findings))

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
            f"VAS  ·  {scope}"
            f"  ·  {len(self._findings)} alerts  ·  filter {self._filter or 'all'}"
        )

        strip = self.query_one("#alerts", Static)
        if self._findings:
            strip.update(
                "⚠ ALERTS  "
                + "  ·  ".join(
                    _truncate(finding["message"], 48) for finding in self._findings
                )
            )
            strip.remove_class("nominal")
        else:
            strip.update("✓ no active alerts")
            strip.add_class("nominal")

        self.query_one("#vsm-body", Static).update(self._gauge_markup(view))
        self.query_one("#feed-body", Static).update(self._feed_markup())
        self._refresh_schema()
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
        lines = [f"[{DIM}]SYSTEM HEALTH[/]"]
        # Plain labels without VSM tags: the manual glossary maps each
        # row to its system (#114). Value before the bar; a wrapped gauge
        # line reads worse than a bar at the end.
        lines.append(
            f"[{CYAN}]work in progress {g['in_progress']}/{g['units']}"
            f" {_bar(g['in_progress'], g['units'])}[/]"
        )
        s2 = ORANGE if "s2_overload" in kinds else CYAN
        lines.append(f"[{s2}]coordination {g['leases']} {_bar(g['leases'], 6)}[/]")
        lines.append(
            f"[{CYAN}]ready queue {g['ready']}"
            f" {_bar(g['ready'], g['queue'])}[/]"
        )
        s3a = ORANGE if g["failed"] else CYAN
        lines.append(
            f"[{s3a}]failed checks {g['failed']}"
            f" {_bar(g['failed'], g['checks'])}[/]"
        )
        s4 = AMBER if "s4_starvation" in kinds else CYAN
        lines.append(f"[{s4}]traces {g['traces']} {_bar(g['traces'], 6)}[/]")
        lines.append(f"[{CYAN}]templates {g['templates']} {_bar(g['templates'], 6)}[/]")
        return "\n".join(lines)

    def _feed_markup(self) -> str:
        events = eventlog.read_events(self.engine)[-10:]
        lines = [f"[{DIM}]ACTIVITY FEED (live)[/]"]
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

    def _refresh_schema(self) -> None:
        """List every table in the database, reflected at refresh time (#116)."""
        insp = inspect(self.engine)
        names = sorted(insp.get_table_names())
        self._schema_names = set(names)
        metadata = MetaData()
        schema = self.query_one("#schema-table", DataTable)
        schema.clear()
        with self.engine.connect() as conn:
            for name in names:
                reflected = Table(name, metadata, autoload_with=self.engine)
                count = conn.execute(
                    select(func.count()).select_from(reflected)
                ).scalar_one()
                schema.add_row(
                    name, str(len(insp.get_columns(name))), str(count), key=name
                )
        self.query_one("#schema-title", Static).update(f"SCHEMA · {len(names)} tables")

    def _schema_body(self, name: str) -> str:
        """Columns, key flags, and foreign keys for one table."""
        insp = inspect(self.engine)
        pk = set(insp.get_pk_constraint(name).get("constrained_columns") or [])
        lines = []
        for col in insp.get_columns(name):
            flags = []
            if col["name"] in pk:
                flags.append("pk")
            if not col["nullable"]:
                flags.append("not null")
            if col.get("default") is not None:
                flags.append(f"default {col['default']}")
            line = f"  {col['name']}  {col['type']}"
            lines.append(line + ("  " + " ".join(flags) if flags else ""))
        for fk in insp.get_foreign_keys(name):
            lines.append(
                f"  fk {'+'.join(fk['constrained_columns'])}"
                f" -> {fk['referred_table']}({'+'.join(fk['referred_columns'])})"
            )
        return "\n".join(lines)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        key = str(event.row_key.value)
        if key in self._schema_names:
            self.push_screen(TaskDetailModal(key, self._schema_body(key)))
            return
        task = tasks.get_task(self.engine, key)
        if task is None:
            return
        task_traces = traces.list_traces(self.engine, key)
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
    """A four-cell segmented gauge; capacity 0 renders empty."""
    filled = 0 if capacity <= 0 else max(0, min(4, round(4 * value / capacity)))
    return "[" + "█" * filled + "░" * (4 - filled) + "]"


def _truncate(text: str, limit: int = 30) -> str:
    """Cap displayed titles so a long row cannot eat the panel."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def run(engine: Engine) -> None:
    """Run the operations room against an already-initialized engine."""
    DashboardApp(engine).run()