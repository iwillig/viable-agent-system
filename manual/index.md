---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Viable Agent System — User Manual

**Viable Agent System (VAS)** coordinates your coding agents with the
[Viable System Model](https://en.wikipedia.org/wiki/Viable_system_model)
(Stafford Beer). It keeps a local, tamper-evident record of work — tasks,
traces, lessons, events — and enforces the coordination rules that let
multiple agents (and you) share that work without silent loss:

- **Harness-enforced verification.** A task carries a check (a shell command
  plus an expected exit code). VAS runs the check itself; a task cannot move
  to `done` without a recorded passing run.
- **An append-only, hash-chained event log.** Every mutation is an event;
  `vas verify` proves the chain has not been tampered with.
- **Leases and optimistic concurrency.** Agents claim tasks with expiring
  leases; writes are version-gated; conflicts are surfaced, never overwritten.
- **Intelligence that compounds.** Lessons with confidence scores (with
  Ebbinghaus-style decay), scoped facts, and ReAct traces per task.
- **A VSM view of the work.** Pathology detection (S2 overload, S4
  starvation), acceptance audits (S3\*), template plans (S5), and
  recursion views across levels of the task graph.
- **Remote projection.** Sync a local graph with GitHub issues without
  silent loss (etag-gated pushes, `needs_review` freeze, tombstone deletes).
- **Run provenance.** Opt-in, facts-only evidence of what coding agents
  ran with — session traces, model identity, prompt snapshots, outcomes,
  and observed skill loads — navigable via `vas provenance` and MCP.
- **An MCP server** so coding agents can drive all of this over stdio.

```{toctree}
---
maxdepth: 2
caption: Contents
---

installation
quickstart
cli
configuration
concepts
tui
mcp
troubleshooting
```

## Where to go next

- New here? Follow the {doc}`quickstart`.
- Looking for one command? The {doc}`cli` reference lists every command.
- Wondering *why* the rules are these? The design documents in `docs/`
  (notably `design.md`, `schema.md`, and `sync-design.md`) are authoritative
  and linked from {doc}`concepts`.