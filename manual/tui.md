---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# TUI dashboard

```console
$ vas tui
```

Opens a [Textual](https://textual.textualize.io/)-based terminal
**dashboard** over the task graph. The layout follows Stafford Beer's
Project Cybersyn operations room — pain signals at the top, instruments
instead of charts, a layout that shows the feedback loop — but the
language on screen is plain English. The VSM codes are kept as small
tags, and the glossary below maps every term back to the design docs.

## Terminal requirement

The TUI requires a real interactive terminal. When stdout is not a TTY
(for example, inside a pipe, a CI job, or an agent harness) `vas tui` exits
with a usage error instead of hanging:

```console
$ vas tui < /dev/null
Usage: vas tui [OPTIONS]
Try 'vas tui --help' for help.

Error: tui requires an interactive terminal
```

Exit code is `2`. This is deliberate: a dashboard that blocks forever on
unreadable stdin is a bug, not a feature (fixed in issue #98).

## Layout

Top to bottom:

- **Status bar** — the current level (`level 1/2: <title>`), the alert
  count, and the active work-board filter. A level is a task *with
  children*; a flat graph has none, and the bar then reads `top level`
  while the work board lists the top-level queue.
- **Alerts strip** — live pathology findings for the current level
  (too much work in progress; finished work without reflection). Orange
  when anything is wrong, dim "no active alerts" when clean. Problems are
  visible without navigating anywhere.
- **Panels**:
  - *System health* (left column, top) — one gauge per system at the
    selected level, from the VSM view: work in progress, coordination
    (leases), ready queue, failed checks, traces, templates. Colour is
    functional: cyan = readout, amber = secondary warning, orange = alert.
  - *Schema* (left column, below health) — every table in the database,
    reflected live at each refresh, with column and row counts; selecting
    a row shows that table's columns, types, pk / not-null / default
    flags, and foreign keys.
  - *Activity feed* — the event log, newest last: timestamp, event type,
    record id. Failure and pathology events are orange.
  - *Work board* — the current level's units (columns *Title, State,
    Pri*), sized to fit without horizontal scrolling; long titles are
    truncated in the row and shown in full in the detail popup.
- **Footer** — the key bindings.

Below roughly 100 columns the activity feed yields and the room splits in
two, so the work board keeps its columns.

Selecting a work-board row opens a **detail popup** (modal): title,
state, priority, version, id, body, and the full trace log. Tall content
scrolls inside the popup; `escape` closes it.

## Keys

| Key | Action |
| --- | --- |
| `d` | Open the alerts screen (current pathology findings) |
| `f` | Cycle the work-board filter (all → todo → in progress → done) |
| `l` | Cycle the levels (tasks with children) the room looks at |
| `r` | Refresh from the database |
| `q` | Quit |
| `escape` | Close the detail popup or the alerts screen |

The footer shows the available keys; the header shows a clock.

## Plain terms ↔ VSM systems

The design docs (`docs/design.md`, `docs/vsm-research.md`) describe the
system in Stafford Beer's Viable System Model vocabulary. The dashboard
uses plain language; this table maps the two.

| Dashboard term | VSM system | Meaning |
| --- | --- | --- |
| work in progress | System 1 (S1) — units | the work being done |
| coordination | System 2 (S2) — coordination | leases and dependencies in flight |
| ready queue | System 3 (S3) — control | what can be started next |
| failed checks | System 3* (S3*) — audit | checks run with a non-zero exit |
| traces | System 4 (S4) — intelligence | traces and lessons being captured |
| templates | System 5 (S5) — policy | work templates governing the units |
| alerts strip / alerts screen | algedonic channel | pain signals that bypass the hierarchy |
| activity feed | telex / event log | the append-only event stream |
| level | recursion level | a task with children; its units are its S1 |

## Notes

- The TUI reads the same resolved database as the CLI; use `--db`/`VAS_DB`
  considerations from {doc}`configuration` if you keep separate graphs.
- The dashboard is read-mostly: mutate work through the CLI (or an agent
  over MCP) so every change lands in the event log.
- Every readout traces to an existing module API — the VSM view for the
  gauges, `pathology.scan` for the alerts, `events.read_events` for the
  feed. Nothing on screen is invented, and escalation state over time is
  not stored yet: the alerts screen shows what is wrong *now*.
- The operations-room layout replaced the table-centric dashboard
  (issue #109); plain terms replaced the VSM jargon on screen (issue
  #114); the detail popup from #107 is unchanged. On a flat graph (no
  nested tasks) the room shows the top-level queue with globally
  aggregated gauges — a childless root is not a level (#112).
- Design sources: `docs/diagrams/opsroom-layout.plantuml`,
  `docs/diagrams/opsroom-deviation-log.plantuml`, and
  `docs/diagrams/opsroom-feedback-loop.plantuml`.