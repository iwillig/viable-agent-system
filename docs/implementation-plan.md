---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Implementation Plan

This is the master execution plan for VAS. It turns the settled design into an
ordered set of independently-verifiable steps so that agents can run the build
over a weekend (or any window) and verify they are doing the right thing at
each gate. Design rationale lives in the docs this plan references; this file
is the *sequence and acceptance criteria*, not the reasoning.

## How to run this plan

- **One branch per step.** Branch `issue-<n>-<slug>` from `main`, land via
  branch → PR → close. Never push to `main` directly (AGENTS.md).
- **Traces and reflection.** Post `[thought]` / `[action]` / `[observation]`
  comments while working; post `[reflection]` before closing each issue.
- **Variety limits.** At most three issues in progress (S2 overload); finish a
  recently-closed issue's reflection before starting new work (S4 starvation).
- **Run the checks the step touches** before merging: `just test`,
  `just typecheck` for code; `just html` for docs.
- **Stop at a gate.** Each phase ends with a verification gate. If a gate
  fails, fix before advancing; do not build on a failed gate.
- **Keep the plan in the issue, not the head.** Every step below is sized to be
  executed cold from its acceptance criteria.

## Design basis

- [Vision](vision.md) — the four-stage loop and VSM mapping; the north star.
- [Two-Layer Storage](two-layer-storage.md) — local graph as write model,
  remote as accountability projection; granularity contract; template plans;
  primary/secondary event cascade.
- [Sync Design](sync-design.md) — per-task leases, optimistic concurrency,
  append-only event log, "no silent overwrite"; CRDTs rejected.
- [Schema Design](schema.md) — the column-level local-graph schema and the
  six maintainer decisions (D1-D6) behind it.
- **Phase 1.0 below** — published-CLI foundations: platform-correct config/data
  directories (XDG/platformdirs), no hardcoded DB path, and the
  release–migration binding, with cited sources.
- [Academic Agent Research](academic-agent-research.md) — what scholarship
  validates/challenges; the seven evidence-backed changes folded into phases.
- [LLM Planning Research](llm-planning-research.md),
  [Agent Task Models](agent-task-models-research.md),
  [Agent Execution](agent-execution-research.md) — task representation,
  delegation, verification.

## Ground rules carried from the design

- The task `check` field is **harness-enforced**, not agent-self-reported.
  Completion claims must be gated on proof (research: agents claim completion
  without proof ~57.8%).
- Projected (remote) records carry **evidence pointers** into the local graph.
- The append-only local log gets a **hash chain** for tamper-evidence.
- Algedonic escalation is **event-triggered at thresholds**, not polled.
  *(Deferred: implemented in Phase 4's pathology views, not before.)*
- Parallel review runs aggregate by **recorded divergence**, not verdict
  count. *(Deferred: the `review_runs` table is reserved in Phase 1.1 but the
  parallel-review machinery itself is a Phase 4+ goal.)*

## Phase 0 — settle decisions (mostly done)

Settled: sync policy (leases+OCC+event log, #2); System 3* = process-level
audit (#4); two-layer granularity contract (#23); academic grounding (#25).
Remaining to settle *while* executing (do not block Phase 1 on these):

- Agent identity scheme (keyed local identity vs tracker account) — settle at
  Phase 2 gate.
- ~~Raw appendix: table vs sidecar~~ **Resolved (issue #30): a dedicated
  `appendix` table in the same SQLite DB** — local, user-controlled, queryable,
  per the maintainer's decision; a sidecar can be added later without churn.
- Whether local sub-issues ever mirror as remote sub-tasks — configurability
  default, settle at Phase 2 gate.

**Issue tracking:** the plan is expressed as a GitHub issue graph — one
epic per phase, one issue per step, linked with GitHub sub-issues and
`blocked` labels + comments naming blockers. Mapping:

| Phase | Epic | Step issues |
| --- | --- | --- |
| 1.0 | #39 (single-issue phase) | — |
| 1 | #52 | #31, #32, #33, #34, #35 |
| 2 | #16 (canonical spec: body + `docs/sync-design.md`) | — |
| 3 | #53 | #41, #42, #43, #44 |
| 4 | #54 | #45, #46, #47 |
| 5 | #55 | #48, #49 |
| 6 | #56 | #50, #51 |

Dependency order: **#39 → #31 → (#32 ∥ #33) → #34/#35**; #16 after Phase 1;
Phases 3–6 follow their epic's gate. This plan defers to #16 +
`docs/sync-design.md` on any conflict in Phase 2.

## Phase 1.0 — published-CLI foundations (before schema)

> Added 2026-12-11 on maintainer direction: VAS ships as an **installable
> command-line tool**, not a dev-folder application. The SQLAlchemy/migration
> system is set up **first**; schema work (#31 onward) is blocked on this
> phase.

**Goal:** a published `vas` CLI that finds its database through
platform-correct paths, never hardcodes a location, and upgrades its schema
automatically when a new release is installed.

### Design decisions (research-backed)

- **Platform directories via `platformdirs` — never hardcoded paths.**
  Config: `user_config_dir("vas")` — Linux `~/.config/vas` per the XDG Base
  Directory Specification (v0.8: `$XDG_CONFIG_HOME` / `$XDG_DATA_HOME`,
  absolute paths, private dirs); macOS `~/Library/Application Support/vas`.
  Database default: `user_data_dir("vas")/vas.db`. Sources:
  <https://specifications.freedesktop.org/basedir-spec/basedir-spec-latest.html>,
  <https://platformdirs.readthedocs.io/en/stable/api.html>.
- **Resolution order:** `--db` flag > `VAS_DB` env var > config file
  (`user_config_dir("vas")/config.toml`, read with stdlib `tomllib`) >
  platform default. `vas config paths` prints the resolution for debugging.
- **Engine bootstrap:** one SQLAlchemy engine factory; on connect set
  `journal_mode=WAL`, `busy_timeout=5000`, `foreign_keys=ON` — concurrent
  reader/writer correctness when CLI, TUI, and agent processes share the DB.
- **Release–migration binding ("migrations ride with the release"):** the
  alembic migration set ships inside the installed wheel; on first DB access
  the CLI compares the database's alembic version against the bundled head and
  runs `alembic.command.upgrade(cfg, "head")` programmatically when behind —
  the lazy-migrate-on-first-access pattern atuin-desktop uses. A second
  startup with no drift is a no-op (idempotent).
- **Downgrade guard (fail closed):** if the database's schema version is
  *newer* than the installed release's head (the user downgraded the package),
  refuse to open with a clear "upgrade vas" error instead of risking
  corruption. Every release that migrates also records its `app_version` in a
  meta table — the release↔schema link used for diagnostics and for future
  min/max supported-schema compatibility gates.
- **Migration safety:** migrate under SQLite locking (`BEGIN IMMEDIATE` +
  `busy_timeout`; concurrent starters serialize, then re-check the version);
  back up the database file before destructive migrations; run `PRAGMA
  integrity_check` and `foreign_key_check` after migrating; and test upgrade
  paths (old-schema fixture → migrate), not only fresh installs. Sources:
  <https://oneuptime.com/blog/post/2026-09-13-sqlite-schema-versioning-migrations/view>,
  <https://github.com/atuinsh/atuin-desktop/blob/main/DATABASE_MIGRATIONS.md>.
- **`vas init`** stays explicit but idempotent: create platform dirs, run
  migrations to head, write a default config. Lazy auto-migration covers first
  use even without init.

### Steps

- **1.0.1 Packaging:** add `alembic` and `platformdirs` to `pyproject.toml`
  dependencies and the Pipfile; add a `vas` console-script alias (keeping
  `viable-agent-system`); ensure the `migrations/` package ships in the wheel
  (package data).
- **1.0.2 Paths + config:** `vas/paths.py` implementing the resolution order
  above; `vas config paths` command; a test proving no path is hardcoded
  (resolution asserted against mocked Linux/macOS/Windows shapes).
- **1.0.3 Engine + init:** `vas/db.py` engine factory with the PRAGMAs above;
  `vas init` command.
- **1.0.4 Migration runner:** alembic `env.py` wired programmatically; lazy
  auto-upgrade on first DB access; fail-closed downgrade guard; `app_version`
  meta recording; backup-before-destructive and post-migration integrity
  checks.
- **1.0.5 Tests:** fresh install migrates; second startup is a no-op;
  upgrade-from-fixture path; downgrade refuses; two concurrent processes both
  succeed (one migrates, one waits and re-checks).

**Gate 1.0:** on a clean machine `vas init` and `vas config paths` work; all
migration tests above pass; `just test` is green.

## Phase 1 — storage foundation + task CRUD

> Phase 1 steps depend on Phase 1.0 (#39): the CLI must resolve paths and run
> migrations before schema work lands.

Goal: a durable local SQLite graph that can hold tasks, traces, lessons,
facts, events, and sync state, with harness-enforced verification.

- **1.1 Schema + migrations (#31).** Column-level schema approved by the
  maintainer and specified in [Schema Design](schema.md) (ULIDs, `task_deps`
  junction, dedicated `traces` table, `seq` clock, trigger-enforced
  append-only events, alembic). Tables: `tasks`, `traces`, `lessons`,
  `facts`, `events`, `locks` (leases, per sync-design), `sync_state`
  (remote_id mapping + last_remote_etag), `annotations`, `review_runs`
  (reserved for Phase 4+), `appendix` (raw unprojected info). The migration
  runner and `vas init` come from Phase 1.0; 1.1 adds the initial alembic
  revision that creates the tables. *Acceptance:* `vas init` on a fresh path
  creates all tables; re-running is idempotent; a second migration version
  applies cleanly; `just test` passes.
- **1.2 Task model + CRUD (#32).** Fields include `id`, `title`, `body`,
  `status`, `priority`, `parent_id`, `check`, `version` (OCC, per #16), lease
  columns, `remote_id` mapping, timestamps. CLI: `vas task add|show|list|update`
  plus the sync-design lifecycle commands `task-next` (skips leased/blocked
  records), `task claim`, `task complete`, `task release`, `task conflicts`.
  **`check` semantics (resolved in #30):** a check is a shell command plus an
  expected exit code (default 0); the harness runs it, records the outcome as
  an event, and a task cannot move to `done` without a recorded passing check
  run. *Acceptance:* CRUD round-trip tests; a task cannot move to `done`
  without a passing `check` (test proves both block and unblock).
- **1.3 Append-only event log (#33).** `events` per #16: UUID, `seq`
  (monotonic logical clock), `type`, `payload`, `source` (local|github|system),
  `writer` (agent identity; Phase 2 fills fully), `link` to task; append-only
  (no update/delete path). *Acceptance:* append + ordered-read tests; a test
  proves no code path mutates/removes an event.
- **1.4 Hash chain (#34).** Each event stores `prev_hash` (hash of the
  previous event's canonical serialization; genesis value for the first);
  `vas verify` walks the chain. *Acceptance:* `vas verify` passes on an intact
  chain; tampering with any row (simulated via direct SQL in a test) fails it.
- **1.5 Trace recording (#35).** ReAct/Reflexion entries (`thought`, `action`,
  `observation`, `reflection`, plus `decision` for settled choices) stored as
  events linked to a task; CLI `vas trace add`; `vas task show` includes the
  trace. *Acceptance:* recording + per-task trace query tests.

**Gate 1 (concrete artifact):** a `vas demo` command that runs a scripted
scenario — add task → failing `check` → fix → passing `check` → print the
task's trace — asserted end-to-end in `tests/test_demo.py`. Gate 1 passes
when `vas init` + task CRUD + event log + hash chain + traces all pass
`just test`/`just typecheck` and `tests/test_demo.py` is green.

## Phase 2 — agent identity + leases/sync (#16)

Goal: multiple agents can coordinate on tasks without silent loss.
**Canonical spec:** issue #16's body plus `docs/sync-design.md` (lease
lifecycle, 10-minute default TTL, `task claim --force` stealing only expired
leases with a recorded reason, etag-gated pushes, `needs_review` on rejected
pushes, tombstone deletes). This plan is a summary; on conflict, #16 and
sync-design win. Libraries: sqlalchemy (local), pygithub (remote).

- **2.1 Agent identity.** Persistent per-agent identity (id + key) used in
  events and leases. *Acceptance:* identity created/verified; every event and
  lease carries it.
- **2.2 Leases.** Per-task lease acquire/renew/release with expiry; only the
  holder may write. *Acceptance:* contention tests; expiry releases the lease.
- **2.3 Optimistic concurrency.** `version` column; compare-and-swap on write.
  *Acceptance:* concurrent-update conflict is detected and surfaced, never
  silently overwritten.
- **2.4 Remote projection (GitHub).** Outcome-node projection carrying a
  summary + evidence pointer; merging a PR emits a primary event and secondary
  events (close issue). *Acceptance:* a merge produces the expected secondary
  events; projection is truthful at outcome level.
- **2.5 Remote → local ingestion.** Remote edits flow back as events under
  lease/OCC rules. *Acceptance:* a remote edit is ingested without silent loss.

**Gate 2:** two simulated agents contend on a task; exactly one wins the lease,
the other gets a surfaced conflict; a merged PR fans out to secondary events;
`vas verify` passes.

## Phase 3 — intelligence (lessons, facts, injection)

- **3.1 Agent harness (prompt assembly).** The minimal runtime layer that
  builds an agent's system prompt from the local graph (task brief, active
  lessons/facts, trace context). Without this step there is nothing for
  injection to target and Gate 3 cannot pass — this was the structural hole
  review fix #30 closed.
- **3.2 Lessons + facts store** with confidence scores; active injection via
  the harness with token caps and a divergence license.
- **3.3 Lesson decay/reinforcement** (Ebbinghaus-style) alongside confidence.
- **3.4 Replan policy** — when and how a plan is revised mid-task.

**Gate 3:** a lesson recorded in one session is injected (within caps) into a
later session via the harness and demonstrably changes the assembled prompt;
decay updates scores.

## Phase 4 — policy (work templates, pathology detection)

- **4.1 Template plans** as first-class local nodes (recurring sub-step sets),
  configurable projection granularity.
- **4.2 Pathology views** — S2 overload (>3 in progress), S4 starvation
  (closed issue without reflection).
- **4.3 Acceptance-criteria audit gate** (S3*) — diff-vs-criteria check before
  close, harness-enforced.

**Gate 4:** a template plan projects coarsely to remote and finely locally;
pathology views flag a planted overload/starvation; the audit gate blocks a
close whose criteria are unmet.

## Phase 5 — TUI + repository monitoring

- **5.1 TUI** over the local graph (dashboard, repos, issues) per
  `docs/diagrams/tui-layout.plantuml`.
- **5.2 Repository monitoring** — watch repos/PRs and feed the event log.

**Gate 5:** the TUI renders the graph; monitoring emits events for a watched
repo change.

## Phase 6 — recursion + symbolic-systems contract

- **6.1 Homomorphic recursion** — the same five VSM functions at the agent
  level and at the engineer level, in one store.
- **6.2 symbolic-systems interface contract** — the boundary VAS exposes.

**Gate 6:** a nested task graph exercises both recursion levels; the
symbolic-systems contract is documented and tested.

## Definition of done (for the weekend run)

Phases 1–2 complete means: the system can record work with harness-enforced
verification, coordinate multiple agents via leases/OCC with an append-only
tamper-evident log, and project truthfully to a remote tracker without silent
loss. That is the minimum viable spine; Phases 3–6 build intelligence, policy,
interface, and recursion on top.

## Parallelization (for multi-agent weekend runs)

Respect the variety limit (≤3 issues in progress, S2 overload). Within that:

- **#39 (Phase 1.0) lands first** — it is sequential foundations and blocks
  #31.
- **After #31 lands**, #32 (task CRUD) and #33 (event log) are independent and
  can run in parallel.
- **#34** (hash chain) follows #33; **#35** (traces) follows #32+#33.
- **Phase 2 (#16)** depends on Phase 1 landing but its sub-steps (identity,
  leases, OCC, projection, ingestion) are ordered within the issue.
- **Phase 3's store work** (3.2/3.3) is independent of Phase 2's sync work
  and may interleave, but 3.1 (harness) should land before injection is
  tested.
- Do not start a blocked issue (#32–#35 carry the `blocked` label) until its
  blockers are merged.

## Risks / watch-items

- No prior art or benchmark exists for tracker-as-accountability-projection
  (academic survey): treat correctness as self-verified via the gates above.
- The primary/secondary event cascade is an engineering hypothesis, not a
  validated pattern — validate empirically at Gate 2.
- Keep variety within limits; the plan is the coordination state, not the head.