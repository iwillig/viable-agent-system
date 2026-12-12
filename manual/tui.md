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
dashboard over the task graph.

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

- **Sidebar** (left): the *Dashboard* heading plus a *Work templates* list.
  (Sections for future views will appear here once they exist; there are no
  inert labels.)
- **Content** (right):
  - a **summary** panel,
  - the **task table** with columns *Title, State, Priority, Check* — sized
    to fit an 80-column terminal without horizontal scrolling; long titles
    are truncated in the row and shown in full in the detail popup.

Selecting a row opens a **detail popup** (modal): title, state, priority,
OCC version, id, body, and the full trace log. Tall content scrolls inside
the popup; `escape` closes it.

## Keys

| Key | Action |
| --- | --- |
| `r` | Refresh from the database |
| `q` | Quit |
| `escape` | Close the detail popup (while it is open) |

Selecting a row in the task table shows that task — with its trace — in the
detail pane. The footer shows the available keys; the header shows a clock.

## Notes

- The TUI reads the same resolved database as the CLI; use `--db`/`VAS_DB`
  considerations from {doc}`configuration` if you keep separate graphs.
- The dashboard is read-mostly: mutate work through the CLI (or an agent
  over MCP) so every change lands in the event log.
- The detail popup replaces the old inline detail pane (issue #107); the
  main layout is just the summary and the task table.