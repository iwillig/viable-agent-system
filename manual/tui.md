---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# TUI operations room

```console
$ vas tui
```

Opens a [Textual](https://textual.textualize.io/)-based terminal
**operations room** over the task graph, laid out after Stafford Beer's
Project Cybersyn: a place that receives, stores, and surfaces information
for speedy decision-making, with pain signals that bypass the hierarchy
and instruments instead of retrospective charts.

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

- **Status bar** — the recursion level on screen (`level 1/2: <title>`),
  the algedonic count, and the active work-board filter. A level is a task
  *with children*; a flat graph has none, and the bar then reads `top level`
  while the work board lists the top-level queue.
- **Algedonic strip** — live pathology findings for the current level
  (S2 overload, S4 starvation). Orange when anything deviates, dim
  "all channels nominal" when clean. Pain signals are visible without
  navigating anywhere.
- **Three panels**:
  - *VSM instruments* — one segmented gauge per system at the selected
    level, from `recursion.vsm_view`: S1 units, S2 leases, S3 ready
    queue, S3\* failed checks, S4 traces, S5 templates. Colour is
    functional: cyan = readout, amber = secondary warning, orange =
    alert.
  - *Data feed* — the event log as telex, newest last: timestamp, event
    type, record id. Failure and pathology events are orange.
  - *Work board* — the current level's units (columns *Title, State,
    Pri*), sized to fit without horizontal scrolling; long titles are
    truncated in the row and shown in full in the detail popup.
- **Footer** — the key bindings.

Below roughly 100 columns the feed panel yields and the room splits in
two, so the work board keeps its columns.

Selecting a work-board row opens a **detail popup** (modal): title,
state, priority, OCC version, id, body, and the full trace log. Tall
content scrolls inside the popup; `escape` closes it.

## Keys

| Key | Action |
| --- | --- |
| `d` | Open the deviation log (current algedonic findings) |
| `f` | Cycle the work-board filter (all → todo → in progress → done) |
| `l` | Cycle the recursion levels (tasks with children) the room looks at |
| `r` | Refresh from the database |
| `q` | Quit |
| `escape` | Close the detail popup or deviation log |

The footer shows the available keys; the header shows a clock.

## Notes

- The TUI reads the same resolved database as the CLI; use `--db`/`VAS_DB`
  considerations from {doc}`configuration` if you keep separate graphs.
- The room is read-mostly: mutate work through the CLI (or an agent
  over MCP) so every change lands in the event log.
- Every readout traces to an existing module API — `recursion.vsm_view`
  for the instruments, `pathology.scan` for the algedonic channel,
  `events.read_events` for the feed. Nothing on screen is invented, and
  escalation state over time is not stored yet: the deviation log shows
  what deviates *now*.
- The operations-room layout replaced the table-centric dashboard
  (issue #109); the detail popup from #107 is unchanged. On a flat graph
  (no nested tasks) the room shows the top-level queue with globally
  aggregated gauges — a childless root is not a level (#112).
- Design sources: `docs/diagrams/opsroom-layout.plantuml`,
  `docs/diagrams/opsroom-deviation-log.plantuml`, and
  `docs/diagrams/opsroom-feedback-loop.plantuml`; the reasoning lives in
  `docs/design.md` ("Operations room") and DEVELOPMENT_NOTES.md.