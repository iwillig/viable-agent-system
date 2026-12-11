---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# CRDT Sync Research

How to sync task state between the local store and GitHub Issues in
both directions without losing information, when humans edit on GitHub
and agents edit locally, concurrently. This doc responds to the
maintainer's direction on [issue #2](https://github.com/iwillig/viable-agent-system/issues/2):
winner-takes-all policies are out; the requirement is "something like
Raft but for documents". Based on the pycrdt and loro-py documentation
plus the CRDT literature they sit on.

## Why not Raft, and what "Raft for documents" actually means

Raft solves *consensus*: a leader orders operations into a log that a
cooperating cluster agrees on. Our situation is different in two ways
that matter:

1. Our writers are **independent**, not cooperating replicas. A human
   editing an issue on the GitHub website and an agent editing locally
   are not following a leader; electing one would just rebuild the
   single-writer overwrite problem we are trying to remove.
2. Writers are **offline-tolerant**: an agent can edit for an hour
   with no connection to GitHub, and GitHub edits arrive late or out of
   order.

The family that solves convergence among independent, offline writers
without coordination is **CRDTs** (conflict-free replicated data
types). They give what Raft's log gives a cluster — a deterministic
merge result everyone converges on — but at the document level. Where
we need an ordering for audit (who changed what, when, from where),
CRDT libraries carry logical clocks / version vectors, which is the
"Raft-like" ordering guarantee in document shape.

## The two candidate libraries

Both are Rust cores with Python bindings, pip-installable:

- **pycrdt** — bindings to Yrs, the Rust port of Yjs. Shared types
  `Text`, `Array`, `Map` inside a `Doc`; changes are binary *updates*
  you can persist or send over a wire; `observe` callbacks fire per
  change; `TypedDoc`/`TypedMap` give static typing per record shape;
  transactions group changes atomically; an undo manager exists.
  Yjs's lineage is heavily battle-tested in collaborative editors.
- **loro-py** — bindings to Loro (core 1.19). Types include `Text`,
  `List`, `Map`, `Tree`, `Movable List`, `Counter`; `subscribe_root`
  for change events; `export_pending_updates` to persist received
  updates whose dependencies have not arrived yet; version-vector
  state (`state_vv`) for ordering. Younger than the Yjs ecosystem
  (31 stars on the bindings repo) but its type set is richer for
  structured data.

For our shapes — structured records, not rich text — either works.
**Recommendation: pycrdt**, for maturity and because `TypedDoc`/
`TypedMap` map cleanly onto typed task/lesson/fact records. Keep loro
as the fallback if we ever need a natively conflict-aware register or
movable types.

## The design: an event-sourced CRDT record store

The lossless property comes from never storing *state* as the primary
record. We store **events**, and state is a deterministic fold over
them:

- **Per-record CRDT document.** Each task, lesson, and fact is a
  `Doc` whose root `Map` holds its fields. Concurrent edits from two
  agents merge via CRDT updates; no lock server, no leader.
- **Append-only event log.** Every mutation (local or imported from
  GitHub) is an event appended to a per-record log, keyed by a global
  UUID, with `source` (local agent / github), writer, and a logical
  clock. Traces, reflections, and lesson score changes are events in
  this log, which makes them sync losslessly by union and dedup by id.
- **Fields fold, they do not overwrite.** The current value of a field
  is the fold of its events. When two writers change the same field
  concurrently, both values remain in the log as **siblings**: the
  field is marked conflicted and both candidates are visible, instead
  of one silently winning. Resolving a conflict is itself an event, so
  even the resolution is preserved.
- **Deletes are tombstones.** Removing a lesson deletes nothing; the
  tombstone event says so. Information is never destroyed.
- **SQLite is the index, not the source of truth.** It stores the CRDT
  doc blob per record plus the event table for querying and audit.
  Rebuilding the index from events is always possible.

## GitHub as projection and event source, not peer store

GitHub Issues cannot host a CRDT, so the sync boundary is **event
translation**, not update-message exchange:

- **Outbound**: the fold of each record is projected onto GitHub
  mutations (state ↔ issue status, priority ↔ label, dependencies ↔
  sub-issues or task-list comments, traces ↔ comments).
- **Inbound**: GitHub edits are polled (webhooks later) and each remote
  mutation becomes a local event with a stable id (GitHub's own event
  or comment id) for dedup, `source=github`.
- **Conflicts at the boundary**: a remote edit to a field that also has
  an unresolved local sibling produces another sibling, never an
  overwrite. The CLI and TUI surface conflicted fields (`task
  conflicts`); a human or agent resolves, and the resolution is an
  event.

Because every remote edit becomes a local event and every local change
is exported, neither side ever loses information. The worst case is a
visible sibling, which is exactly the property the maintainer asked
for.

## What this design does not give us

- **GitHub-side merge semantics.** GitHub has no CRDT; our sibling
  model approximates merge-with-audit on top of its flat mutation
  model. A human editing directly on GitHub in a way our projection
  does not model (e.g. editing a rendered table in the body) arrives
  as raw text and lands in the event log, not the field fold.
- **Instant sync.** Inbound direction is polling-cadence, not
  push, until webhooks are added.
- **Total ordering.** Logical clocks give a per-record causal order,
  not a global one; that is sufficient for audit and for the fold, but
  it is not Raft's single total order.

## Sources

- pycrdt usage documentation (Doc, shared types, transactions,
  updates, events, TypedDoc/TypedMap):
  <https://y-crdt.github.io/pycrdt/usage/>
- loro-py README (Loro core 1.19, types, subscribe_root,
  export_pending_updates, state_vv):
  <https://github.com/loro-dev/loro-py>
- Yjs documentation (CRDT convergence model): <https://docs.yjs.dev/>
