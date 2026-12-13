---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Schema Design: the Local Graph

The column-level schema for the local SQLite store (Phase 1, issue #31).
Design basis: [Two-Layer Storage](two-layer-storage.md) (local graph as write
model), [Sync Design](sync-design.md) (leases, OCC, event log), and the
maintainer's decisions on the six open schema questions (2026-12-11, issue
#31 review):

| # | Decision | Resolution |
| --- | --- | --- |
| D1 | Record ids | **ULID** (TEXT, 26-char Crockford base32, sortable) |
| D2 | Task dependencies | **`task_deps` junction table** (not a JSON column) |
| D3 | Traces | **Dedicated `traces` table**; `events` logs mutations |
| D4 | Logical clock | **`events.seq`** is the clock (single-writer SQLite makes it safe) |
| D5 | Append-only enforcement | **SQLite triggers** on `events` (`RAISE(ABORT)` on UPDATE/DELETE) |
| D6 | Migrations | **Alembic** (added to the Pipfile with sqlalchemy in #31) |

Fixed by earlier decisions and not revisited here: `locks` and `sync_state`
shapes (sync-design.md), `version` on contended records, event-log essentials
(UUID, source, writer, clock — #16), traces/lessons/facts are append-only and
never lease-locked, priority semantics (planning.md).

## Tables

### `tasks`

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID (D1) |
| `title` | TEXT NOT NULL | |
| `body` | TEXT | markdown; carries the implementation plan |
| `status` | TEXT NOT NULL | CHECK: `todo \| in_progress \| blocked \| needs_review \| done` |
| `priority` | INTEGER NOT NULL DEFAULT 2 | lower = higher priority (planning.md) |
| `parent_id` | TEXT NULL → `tasks(id)` | sub-issues |
| `check_cmd` | TEXT NULL | harness-enforced check: shell command (#30 semantics) |
| `check_exit` | INTEGER NOT NULL DEFAULT 0 | expected exit code |
| `check_result` | TEXT NULL | `pass \| fail`; `done` gated on `pass` |
| `check_run_at` | REAL NULL | last recorded run (unix ts) |
| `template_id` | TEXT NULL | reserved for Phase 4 template plans |
| `version` | INTEGER NOT NULL DEFAULT 0 | OCC (sync-design) |
| `created_at` | REAL NOT NULL | |
| `updated_at` | REAL NOT NULL | |

Lease state lives in `locks`, remote mapping in `sync_state` — neither is
duplicated on `tasks` (sync-design).

### `task_deps` (D2)

| column | type | notes |
| --- | --- | --- |
| `task_id` | TEXT NOT NULL → `tasks(id)` | |
| `depends_on_id` | TEXT NOT NULL → `tasks(id)` | |
| | PK (`task_id`, `depends_on_id`) | |

Makes the core queue query — "highest-priority task with no unresolved
blockers" — a join rather than JSON parsing. `blocked` status stays explicit
(set by agents/sync); readiness is derived from `task_deps`.

### `traces` (D3)

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `task_id` | TEXT NOT NULL → `tasks(id)` | |
| `type` | TEXT NOT NULL | CHECK: `thought \| action \| observation \| reflection \| decision` |
| `content` | TEXT NOT NULL | |
| `writer` | TEXT NOT NULL | agent identity |
| `created_at` | REAL NOT NULL | |

Index on (`task_id`, `created_at`). Traces are *content* and get their own
queryable table; `events` records *mutations* (status changes, check runs,
lease ops, sync). Append-only by convention + test (not trigger-enforced;
D5 covers `events`).

### `lessons`

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `content` | TEXT NOT NULL | |
| `confidence` | REAL NOT NULL DEFAULT 0.5 | AGENTS.md convention |
| `status` | TEXT NOT NULL DEFAULT 'active' | CHECK: `active \| retired` — `retired` supports lesson rollback |
| `source_task_id` | TEXT NULL → `tasks(id)` | |
| `tags` | TEXT | JSON array; used for injection search |
| `created_at` | REAL NOT NULL | |
| `updated_at` | REAL NOT NULL | |
| `reinforced_at` | REAL NULL | last confidence reinforcement anchor; added by migration 0003 |

### `facts`

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `scope` | TEXT NOT NULL | CHECK: `plan \| global` |
| `content` | TEXT NOT NULL | |
| `task_id` | TEXT NULL → `tasks(id)` | set when `scope = 'plan'` |
| `writer` | TEXT NOT NULL | |
| `created_at` | REAL NOT NULL | |

Promotion of a fact to a lesson is an agent/manual action, not a schema event.

### `events` (the audit spine)

| column | type | notes |
| --- | --- | --- |
| `uuid` | TEXT NOT NULL UNIQUE | global UUID (#16) |
| `seq` | INTEGER PRIMARY KEY AUTOINCREMENT | monotonic logical clock (D4) |

> **Implementation clarification (2026-12-11, #31):** SQLite only permits
> `AUTOINCREMENT` on an `INTEGER PRIMARY KEY`, so `seq` — the clock that must
> be monotonic and never reused — is the integer primary key, and `uuid`
> carries `NOT NULL UNIQUE`. Functionally identical to the original prose;
> `seq` remains the logical clock.
| `type` | TEXT NOT NULL | e.g. `task.created`, `task.status_changed`, `check.run`, `lease.acquired`, `lease.expired`, `sync.pushed`, `sync.rejected`, `sync.imported` |
| `record_type` | TEXT | e.g. `task` |
| `record_id` | TEXT | |
| `payload` | TEXT | JSON |
| `source` | TEXT NOT NULL | CHECK: `local \| github \| system` (#16) |
| `writer` | TEXT NOT NULL | agent identity (#16) |
| `created_at` | REAL NOT NULL | |
| `prev_hash` | TEXT NOT NULL | hash chain (issue #34) |

**Append-only enforcement (D5):** SQLite triggers abort any UPDATE or DELETE
on `events`:

```sql
CREATE TRIGGER events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
CREATE TRIGGER events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
```

A test still verifies the behavior end-to-end (triggers are the mechanism,
tests are the proof).

### `locks` (verbatim from sync-design.md)

```sql
locks (
  record_type  TEXT NOT NULL,      -- 'task'
  record_id    TEXT NOT NULL,
  owner        TEXT NOT NULL,      -- agent identity (MCP session / CLI user)
  expires_at   REAL NOT NULL,      -- unix ts; lease deadline
  heartbeat_at REAL NOT NULL,
  PRIMARY KEY (record_type, record_id)
)
```

### `sync_state` (verbatim from sync-design.md)

```sql
sync_state (
  record_type          TEXT NOT NULL,
  record_id            TEXT NOT NULL,
  remote_id            INTEGER,    -- GitHub issue number
  last_synced_version  INTEGER,    -- our version at last successful sync
  last_remote_etag     TEXT,       -- or issue updated_at, for inbound check
  PRIMARY KEY (record_type, record_id)
)
```

### `annotations`

Durable PR annotations (two-layer-storage: these stay local, never projected).

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `target_type` | TEXT NOT NULL | e.g. `pr`, `task` |
| `target_id` | TEXT NOT NULL | |
| `remote_ref` | TEXT | GitHub PR/comment identifier |
| `body` | TEXT NOT NULL | |
| `writer` | TEXT NOT NULL | |
| `created_at` | REAL NOT NULL | |

### `review_runs` (reserved for Phase 4+; created empty in Phase 1)

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `target_type` | TEXT NOT NULL | e.g. `change`, `pr` |
| `target_id` | TEXT NOT NULL | |
| `model` | TEXT NOT NULL | whose code is reviewed |
| `reviewer_model` | TEXT NOT NULL | who reviewed (asymmetry is load-bearing — arXiv:2607.21656) |
| `verdict` | TEXT | CHECK: `pass \| fail \| needs_review`; NULL while running |
| `findings` | TEXT | JSON |
| `divergence_points` | TEXT | JSON — aggregation basis (not verdict counts) |
| `status` | TEXT NOT NULL | CHECK: `running \| complete`; holds transient review state |
| `created_at` | REAL NOT NULL | |

### `template_plans` and `template_steps`

Local-only recurring work plans (Phase 4.1, issue #45). `template_plans`
holds the reusable plan and its `projection_granularity` (`coarse` or
`fine`); `template_steps` holds ordered child-task recipes. Instantiation
creates ordinary `tasks` linked by `parent_id` and `template_id`. Local views
are always fine-grained; remote views follow the configured granularity.

### `monitored_repos`

Repositories watched by Phase 5.2 monitoring (issue #49). One row per
watched `owner/name`; polling appends `repo.change` events to `events`
(keyed `record_type='repo'`, `record_id=<repo>`) and dedupes against the
log itself — no second state store.

| column | type | notes |
| --- | --- | --- |
| `repo` | TEXT PK | `owner/name` |
| `added_at` | REAL NOT NULL | |

### `appendix`

Raw unprojected information (two-layer-storage; resolved as a same-DB table,
issue #30). Local, user-controlled, queryable; never projected.

| column | type | notes |
| --- | --- | --- |
| `id` | TEXT PK | ULID |
| `kind` | TEXT NOT NULL | e.g. `raw_note`, `log` |
| `content` | TEXT NOT NULL | |
| `task_id` | TEXT NULL → `tasks(id)` | |
| `created_at` | REAL NOT NULL | |

### Provenance (contract v1)

Migration `0006` adds three local-only, immutable tables. The complete
identity, capture, API, privacy, and retention rules live in the
[run provenance contract](provenance.md); these are not remote task fields.
All primary IDs are TEXT ULIDs. SQL triggers reject UPDATE/DELETE.

| Table | Columns and constraints |
| --- | --- |
| `provenance_runs` | `id` PK; `task_id` FK; `source_namespace`, `session_id`, `attempt_id` (unique tuple); `agent`; nullable `agent_version`; `adapter_version`; INTEGER `contract_version`; nullable `parent_run_id` self-FK plus nullable `relationship` (both present or absent, continuation/subagent); nullable REAL `started_at`; REAL `created_at`. |
| `provenance_artifacts` | `id` PK; `run_id` FK; `source_artifact_id` (unique within run); `capture_status`; nullable `source_uri`; `media_type`; nullable `content` and `sha256`; REAL `created_at`. Exact artifacts require retained content; unavailable artifacts forbid content. |
| `provenance_observations` | `id` PK; `run_id` FK; `source_event_id` (unique within run); `kind`; `capture_status`; REAL `observed_at`; nullable REAL `effective_at`; nullable `invocation_id`; nullable `artifact_id` FK; nullable JSON TEXT `payload`. The interface requires same-run artifact links. |
| `provenance_models` | `id` PK; `run_id` FK; `source_event_id` (unique within run); nullable `model_name`, `model_provider`, `model_revision`; JSON TEXT `model_details`; `capture_status`; REAL `observed_at`, `created_at`. Unavailable model identity forbids a name. Parsed details never replace the exact supplied name. |
| `provenance_model_observations` | `id` PK; `run_id` FK; `source_event_id` (unique within run); `role` (configured/reported); nullable `model_name`, `model_provider`, `model_revision`, `invocation_id`, `effective_at`, `runtime_version`, JSON TEXT `options`; `capture_status`; `source` (adapter or manual attribution); REAL `observed_at`, `created_at`. Unavailable observations forbid a name; options reject credential-like keys at the API. |

Coverage values are exact/partial/redacted/unavailable. Kinds are
trace/model/prompt/skill/outcome/lifecycle. Unless marked nullable above,
columns are NOT NULL. Indexes cover runs by `(task_id, created_at)` and
observations, explicit model records, and model observations by
`(run_id, observed_at)`. Source uniqueness constraints also
index replay identities. Artifact reads omit content by default. Audit
records reference opaque VAS IDs, not raw evidence.

## Migrations (D6)

Alembic, configured against the sqlalchemy engine used by `vas init`:

- `vas init` runs `alembic upgrade head` against the database path.
- Migration `0002` creates all tables above plus the `events` triggers.
- Migration `0003` adds `lessons.reinforced_at`, the anchor used by the
  Phase 3.3 confidence decay/reinforcement scheduler.
- Migration `0004` adds local-only `template_plans` and ordered
  `template_steps` for Phase 4.1.
- Migration `0005` adds `monitored_repos` for Phase 5.2 repository
  monitoring.
- Migration `0006` adds local run provenance and immutability triggers.
- Migration `0007` adds `provenance_model_observations` (observed model
  identity and runtime configuration) with immutability triggers.
- Re-running `vas init` is idempotent (upgrade head is a no-op when current).
- `sqlalchemy` and `alembic` are added to the Pipfile in issue #31 (neither
  is present today). Alembic is pure Python and follows SQLAlchemy's
  support window (Python 3.15 in this repo); if it ever fails to install,
  fall back to a lightweight `schema_version` + ordered-SQL runner and
  record the fallback as a lesson.

## Indexes

- `tasks(status, priority)` — the queue query.
- `tasks(parent_id)` — sub-issue listing.
- `traces(task_id, created_at)` — per-task trace.
- `events(seq)` — UNIQUE already; `events(record_type, record_id)` — audit reads.
- `locks(expires_at)` — expiry sweeps.
- `lessons(status, confidence)` — injection search.

## Not in this schema (deliberately)

- Remote tracker state beyond `sync_state` (the remote graph is a projection,
  not a replica — two-layer-storage).
- Algedonic escalation records (Phase 4).
- Recursion/nesting beyond `parent_id` (Phase 6).