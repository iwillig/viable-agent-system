---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Sync Design: Leases and Optimistic Concurrency

How sync works between the local SQLite store and GitHub Issues in
both directions without losing information, when humans edit on GitHub
and agents edit locally, concurrently. This doc responds to the
maintainer's direction on [issue #2](https://github.com/iwillig/viable-agent-system/issues/2):
winner-takes-all policies are out; the requirement is "something like
Raft but for documents".

An earlier revision of this doc recommended an event-sourced CRDT
record store (pycrdt). That recommendation was **dropped**: the
conflict model routed every concurrent same-field edit to a human for
resolution anyway, so the CRDT runtime bought no automatic merging and
added a native dependency plus a second representation of history.
The "why not CRDTs" reasoning is kept below because it explains the
boundaries of the current design.

## Why not Raft

Raft solves *consensus*: a leader orders operations into a log that a
cooperating cluster agrees on. Our writers are **independent**, not
cooperating replicas, and they are **offline-tolerant**: an agent can
edit for an hour with no connection to GitHub, and GitHub edits arrive
late or out of order. Electing a leader would just rebuild the
single-writer overwrite problem we are trying to remove.

## Why not CRDTs

CRDTs (conflict-free replicated data types) give convergence among
independent, offline writers without coordination. They were the first
candidate, but the conflict model decided against them:

- Concurrent same-field edits are **never auto-merged**; they are
  surfaced for human/agent resolution and the resolution is recorded.
  A CRDT's core value — automatic convergence — was therefore unused.
- What the design actually needs is an append-only audit log, dedup by
  stable id, and causal ordering. That is implementable in plain
  SQLite without a CRDT runtime.
- Storing both a CRDT doc blob and an event table per record is dual
  bookkeeping with a divergence risk.

What we give up: two offline agents editing the same field produce a
`needs_review` record rather than both values surviving as visible
siblings inside the field. For a task tracker whose fields are small
enums and short strings, this is an acceptable ergonomic cost.

## The design: per-task leases plus optimistic concurrency

Two mechanisms, each covering the other's blind spot:

- **Leases** handle the case locks work for: multiple agents contending
  for the same task. A lease is a per-record lock with a deadline, held
  in the local SQLite store.
- **Version checks** handle the case locks cannot reach: humans editing
  on GitHub, and agents that were offline. Every record carries a
  version, bumped on every accepted write; a push to GitHub only
  happens when we can prove the remote has not moved since we last read
  it.

Nobody — agent or human — is ever silently overwritten. The worst case
is a rejected push and a record marked `needs_review`.

### Schema additions

Every contended record (`tasks`; appends like traces and lessons are
not locked, see below) gains a `version INTEGER NOT NULL DEFAULT 0`,
bumped on every accepted write.

```sql
-- one row per contended record
locks (
  record_type  TEXT NOT NULL,      -- 'task'
  record_id    TEXT NOT NULL,
  owner        TEXT NOT NULL,      -- agent identity (MCP session / CLI user)
  expires_at   REAL NOT NULL,      -- unix ts; lease deadline
  heartbeat_at REAL NOT NULL,
  PRIMARY KEY (record_type, record_id)
)

-- sync bookkeeping: what we last saw remotely per record
sync_state (
  record_type          TEXT NOT NULL,
  record_id            TEXT NOT NULL,
  remote_id            INTEGER,    -- GitHub issue number
  last_synced_version  INTEGER,    -- our version at last successful sync
  last_remote_etag     TEXT,       -- or issue updated_at, for inbound check
  PRIMARY KEY (record_type, record_id)
)
```

The **event log** stays: an append-only table of every mutation
(keyed by a global UUID, with `source` — local agent or github —
writer, and a logical clock). It is the audit trail ("who changed what,
when, from where") and gives the version checks their provenance. It
is not a merge mechanism.

### Lease lifecycle

Scope: **per task only.** Traces and lesson/fact appends are
append-only and never contend on a field; locking them would serialize
agents for no benefit.

1. **Acquire** — `task next` atomically claims the lease
   (`INSERT ... ON CONFLICT DO UPDATE ... WHERE expires_at < now OR
   owner = me`). SQLite's single-writer semantics make this race-free
   locally. The MCP operation returns the lease deadline to the agent.
2. **Heartbeat** — long-running work renews
   (`expires_at = now + lease_ttl`). Default TTL: **10 minutes**,
   renewed on any mutation of the record. If an agent dies, the lease
   self-heals within the TTL; no wedge, no manual `unlock --force` as
   the common path.
3. **Release** — explicit `task release` / `task complete` deletes the
   row.
4. **Contest** — `task next` for a leased record simply skips it (like
   `blocked`). `task claim --force` steals only *expired* leases by
   default; stealing a live one requires `--steal <reason>` and is
   recorded as an event.

### Sync algorithm

Per record, on each sync pass:

```
local_v = record.version
remote  = fetch(issue)                    # etag / updated_at

if remote.updated == last_remote_etag:    # nothing happened remotely
    push if local_v > last_synced_version # our changes since last sync
else:                                     # remote moved
    if local_v > last_synced_version:     # BOTH sides changed: conflict
        reject push; do NOT overwrite
        record inbound edits as events, bump local version,
        mark record needs_review (surfaced via `task conflicts`)
    else:                                 # only remote changed
        fold remote edits into local record, version++
```

The key property: **a push only happens when we can prove the remote
has not moved since we last read it.** That optimistic concurrency
check is what replaces a CRDT's "no silent loss" guarantee. A human
edit on GitHub is never clobbered; worst case our local edit is
rejected and a human resolves it.

### GitHub as projection and event source

GitHub Issues cannot host locks or versions, so the sync boundary is
event translation:

- **Outbound**: the record state is projected onto GitHub mutations
  (state ↔ issue status, priority ↔ label, dependencies ↔ sub-issues
  or task-list comments, traces ↔ comments), gated by the version
  check above.
- **Inbound**: GitHub edits are polled (webhooks later) and each remote
  mutation becomes a local event with a stable id (GitHub's event or
  comment id) for dedup, `source=github`. New issues created directly
  on GitHub become new local records via the same identity mapping
  (`sync_state.remote_id`).

### Deletes

Deleting a local task closes the GitHub issue (a tombstone event is
recorded locally); nothing is destroyed on either side. Reopening is a
new event.

## Failure modes

| Failure | Behavior |
| --- | --- |
| Agent crashes mid-task | Lease expires within the TTL; task returns to the pool |
| Clock skew | Leases are local-SQLite only; remote comparison is equality (etag), not ordering |
| Two offline agents edit the same record | Both pushes rejected on version mismatch; record marked `needs_review` |
| Human edits GitHub while an agent holds a lease | Leases do not bind humans; the version check catches it at sync |
| GitHub-side raw body edits | Land as events; a per-field "human-edited" flag stops the projection re-clobbering them |
| Long agent pause beyond the TTL | Lease lapses mid-work; mitigated by heartbeat from the agent loop — `task next` holders should renew |
| Polling cadence | Inbound is polling-cadence, not push, until webhooks are added; cadence and rate-limit backoff are implementation concerns |

## What this design does not give us

- **Automatic merging, ever.** Concurrent offline edits to the same
  field end in `needs_review` and a human resolution, recorded as an
  event. This is the accepted trade for dropping the CRDT runtime.
- **Remote locks.** Leases bind agents in the local store only; the
  optimistic check does all the cross-boundary work. The design should
  not be described as a plain "lock system" — it is local leases plus
  remote optimistic concurrency.
- **Instant sync.** Inbound direction is polling-cadence until webhooks
  are added.
- **GitHub-side merge semantics.** A human editing directly on GitHub
  in a way our projection does not model (e.g. editing a rendered table
  in the body) arrives as raw text and lands in the event log, not the
  field fold.

## Sources

- pycrdt usage documentation (considered, not adopted):
  <https://y-crdt.github.io/pycrdt/usage/>
- loro-py README (considered, not adopted):
  <https://github.com/loro-dev/loro-py>
- Yjs documentation (CRDT convergence model): <https://docs.yjs.dev/>