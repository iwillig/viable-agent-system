---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Concepts

VAS instantiates Stafford Beer's **Viable System Model** over a local task
graph. This page is a map, not a specification — the design documents in
`docs/` (`design.md`, `schema.md`, `sync-design.md`, `two-layer-storage.md`)
are authoritative.

## The task graph

Tasks are rows in a SQLite database with ULID ids. A task can have a
`parent_id`, forming levels: a top-level task is a *level root*, and its
sub-tasks are the units *under* that level. `vas recursion view` renders the
five VSM functions at any level; the same five functions must be visible
*inside one task* (plan → execute → track → audit → reflect) as *across the
graph* — recursion is homomorphic, not decorative.

## The five functions, mapped to the CLI

| VSM | In VAS |
| --- | --- |
| S1 — doing the work | `vas task add/show/update`, the work queue itself |
| S2 — coordination | leases, `task dep`, `task conflicts`, sub-task decomposition |
| S3 — control | priorities, `vas task next`, `vas pathology scan` |
| S3\* — audit | `vas task audit`, harness checks gating `task complete` |
| S4 — intelligence | `vas trace` (ReAct log), lessons with confidence scores |
| S5 — policy | work templates, acceptance criteria as policy |

## The event log

Every mutation appends an event to an append-only `events` table:

- events carry a monotonic `seq` clock and a `prev_hash` chaining them to
  their predecessor;
- the database *rejects* `UPDATE`/`DELETE` on events at the trigger level;
- `vas verify` walks the chain and proves nothing was tampered with.

The log is the system's memory of *what happened*; tables like `tasks` are
projections of it.

## Leases and optimistic concurrency

- `task claim` acquires a lease with a TTL; an expired lease can be stolen,
  and stealing a *live* lease records a visible `lease.stolen` event.
- Every `task update` bumps an optimistic-concurrency `version`; writers
  that race lose explicitly rather than silently overwriting.
- `vas task conflicts` lists lease collisions and records awaiting human
  review.

## Traces, lessons, facts (S4)

- **Traces** are the per-task ReAct log: `thought`, `action`,
  `observation`, `reflection`, `decision` entries.
- **Lessons** are durable, reusable takeaways with a confidence score
  (start 0.5; applying a lesson and seeing it work validates it, a failed
  application invalidates it) subject to memory-decay scheduling.
- **Facts** are plan-scoped knowledge; a fact that proves reusable gets
  promoted to a lesson.

## Run provenance

Coding-agent runs can be recorded as **technical evidence only** — what
an agent was running with, never a judgment about model quality:

- a **run** links a task attempt to a native agent session (Pi, Claude
  Code); session logs import as trace references with digests;
- **model identity** separates configured from runtime-reported values,
  and switches/fallbacks append instead of overwriting;
- **prompt snapshots** keep ordered, digested layers of the observable
  system prompt; configured templates never claim to be the exact
  effective prompt;
- **outcomes** link completed/failed/cancelled states and check results
  (command, exit code, evidence pointers) back to the same run;
- **skill activations** record observed loads — an advertised or
  installed skill is never counted as loaded.

Capture is opt-in and local-first: raw content requires explicit consent
and an owner-only database file. `vas provenance runs|manifest` and the
`vas_provenance_manifest` MCP tool read the evidence. Missing capture
stays visibly missing — gaps are reported, never guessed. The
authoritative contract is the provenance design doc, `docs/provenance.md`.

## Remote projection (sync)

`vas sync` projects the local graph to/from GitHub issues:

- ingestion is **etag-gated** (no redundant API traffic);
- pushes are version-checked; a conflicting remote record is frozen as
  `needs_review` for a human rather than overwritten — **no silent loss**;
- deletes propagate as tombstones.

`vas monitor` watches repositories and appends `repo.change` events when
watched repos move, feeding the S3/S4 view.

## Two-tier storage

Hot, queryable state lives in SQLite; bulky append-only artifacts (traces,
snapshots) live in a second tier described in `docs/two-layer-storage.md`.
You rarely need to know which tier something is in — the CLI abstracts it.