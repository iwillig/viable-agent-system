---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Changelog

Notable changes to the Viable Agent System, newest date first. Track changes
by the date they landed using ISO 8601 `YYYY-MM-DD` headings. Entries remain
unreleased until a version cuts; the release date is recorded separately on
the version heading. Groupings follow [Keep a Changelog](https://keepachangelog.com/):
Added, Changed, Deprecated, Removed, Fixed, Security.

Add an entry whenever a change lands that a user or a future agent would want
to know about — a new feature, a decision that changes direction, or a removed
or renamed concept. The reasoning behind a change belongs in
[DEVELOPMENT_NOTES.md](DEVELOPMENT_NOTES.md) and the issue graph; this file is
the audit trail of *what* changed.

## [Unreleased]

### 2026-12-15

#### Added

- GitHub Pages deployment for the Sphinx user manual: the `pages`
  workflow rebuilds `manual/build/html` on every push to `main` and
  deploys it via the official Pages actions (issue #154).
- Skill activation capture (`skills`): append-only observations with an
  explicit available/requested/loaded/unloaded vocabulary, source
  attribution, and optional caller-supplied content digests. The Claude
  Code session importer records `Skill` tool calls as observed loads;
  Pi logs expose no structured load event and record none explicitly.
  The evidence manifest now carries `skill_activations` and reports
  capture status honestly (issue #145).
- Run provenance outcome links and evidence manifest (`evidence`):
  immutable completed/failed/cancelled outcomes with caller-supplied check
  results (command, exit code, evidence pointer), a schema-versioned
  default-safe JSON manifest joining outcomes with session-trace,
  model-observation, prompt-snapshot, and artifact references, and a
  human-readable evidence index. Skills are reported as explicitly
  not-captured. New read surfaces: `vas provenance runs`/`manifest` and
  the `vas_provenance_manifest` MCP tool (issue #144).

### 2026-12-13

#### Added

- Opt-in local run provenance contract and Python storage interface:
  immutable runs, evidence artifacts, and source observations with
  idempotent registration, same-transaction audit events, explicit capture
  gaps, consent gates, and restricted raw snapshots (issue #140).
  Explicit model-name records retain the supplied identifier and parse
  recognized size, active-count, and quantization details without inferring
  missing metadata. Runtime collectors and evidence exports remain follow-up work.
- Native session trace import (`session_traces`): Pi and Claude Code JSONL
  session logs register as provenance artifacts and trace observations with
  stable source event IDs, idempotent re-import, change-detecting summaries,
  and honest reporting of missing/unsupported/malformed sources (issue #141).
- Observed model identity capture (`provenance_model_observations`,
  migration 0007): configured vs reported model identity, invocation and
  effective-time scope, exposed-only inference options with credential
  rejection, adapter attribution, and append-only switches/fallbacks;
  Pi and Claude Code adapters populate them during session import
  (issue #142).
- Opt-in prompt snapshot API preserves ordered layers, content digests and
  activation metadata; configured local UTF-8 files can be captured as
  partial evidence (issue #143).

#### Fixed

- GitHub task ingestion excludes pull requests from issue listings;
  dedicated PR monitoring is unchanged. Existing PR-derived tasks and
  mappings are retained, not automatically removed (issue #137).

### 2026-12-12

#### Added

- MCP tool surface on `vas mcp`: thirteen tools over stdio — task queue
  and task reads, event tail, pathology alerts, VSM health, reflected
  schema, lessons, plus task add/update/claim/release/complete and trace
  add, with `writer = "mcp"` attribution in the event log (issues #120,
  #121).
- TUI schema panel: every table reflected from the live database (SQLAlchemy
  inspector) with column and row counts; selecting a table opens its columns,
  types, key flags, and foreign keys (issue #116).
- Operations-room TUI (`vas tui`): algedonic strip with live pathology
  findings, VSM instrument gauges (S1–S5 + S3*) for the selected recursion
  level, live event feed, work board with level selector and status filter,
  and a deviation-log screen on `d`. Laid out after Stafford Beer's Project
  Cybersyn operations room; every readout traces to an existing module API
  (issue #109).
- Sphinx user manual under `manual/` (MyST Markdown), built with
  `just manual` into `manual/build/html/`: installation, quickstart, full
  CLI reference, configuration, concepts, TUI, MCP server status, and
  troubleshooting (issue #101).
- `viable_agent_system.models`: SQLAlchemy 2.0 declarative models for all 15 migrated tables, now the single source of truth alembic compares against (`target_metadata` wired into `migrations/env.py`), plus a drift-gate test that fails when models and migrations disagree (issue #93).

#### Changed

- TUI and manual speak plain language: alerts strip and alerts screen
  (`d`) instead of "algedonic"/"deviation log", activity feed instead of
  "telex", system-health gauges with (S1)–(S5) tags instead of bare VSM
  codes; a glossary maps plain terms back to the VSM systems (issue #114).
- The `vas tui` dashboard replaces the table-centric layout (sidebar +
  summary + task table) with the operations-room layout; the detail popup
  from #107 is unchanged (issue #109).
- TUI: selecting a task opens its details in a modal popup (title, state,
  priority, version, id, body, full trace log; `escape` closes); the inline
  detail pane is removed from the main layout (issue #107).
- Data access migrated from raw `text()` SQL strings to typed SQLAlchemy 2.0
  query constructs (`select`/`insert`/`update`/`delete`, SQLite-dialect
  `on_conflict_*`) against the declarative models; no f-string-interpolated
  SQL remains outside the migration-runner infrastructure in `db.py`
  (issue #94). One deliberate behavior change: `tasks.update_task` with no
  field arguments now touches `version`/`updated_at` instead of raising a
  misleading `KeyError` (no test depended on the old path).

#### Fixed

- Sync preserves the remote issue's status on first ingest instead of
  filing closed issues as `todo`, and one failing record no longer
  aborts the whole pass: it is counted and logged as a
  `sync.record_failed` event (issue #123).
- TUI dashboard polish (issue #103): the detail pane caps and scrolls instead
  of clipping its last line (and now shows the OCC version); table columns
  are sized to fit 80-column terminals (titles truncate in the row, full
  text in the detail pane); inert sidebar nav labels removed.
- `vas tui` over a non-TTY (pipe, cron, CI) now refuses fast with a usage
  error (exit 2) instead of hanging forever on Textual's stdin driver; the
  CLI fuzz property can no longer trip this in CI (issue #98).
- SQLite startup now retries transient busy/locked errors while enabling WAL, with a five-second bound (issue #91).

### 2026-12-11

#### Added

- Project-local Symbolic derived queries for observed call-site facts and Python lexical call-site grouping, with explicit partial-coverage semantics (issue #89).
- Project-local `symbolic-tools` MCP setup and scan configuration, with documented Python extraction coverage caveats (issue #86).
- Pi Qwen prompt now lists the available Symbolic MCP tools, requires a complete Symbolic-first lookup for repository code tasks, and is linked at `.pi/SYSTEM.md`.
- Qwen responses now include requested code and useful usage examples, with prompt-evaluation cases for code examples and concise non-code answers.

#### Fixed

- Database migration now serializes across threads and processes, including
  concurrent first startup. Partial schemas fail with recovery guidance
  instead of retrying conflicting DDL. Pre-migration backups include
  committed WAL data and preserve earlier snapshots (issue #131).
- The MCP server migrates the database on first access, so its tools work
  against a fresh database without running `vas init` first; previously
  every tool call failed with `no such table: tasks`. The migration is
  serialised across the server's concurrent tool calls, which otherwise
  raced and could leave a fresh database unusable (issue #129).
- Sync repairs untouched version-0 imports that remain `todo` despite a
  closed remote record and an unchanged remote timestamp. The repair folds
  only status, records an import event, and preserves normal local-edit
  and conflict handling without writing remotely (issue #136).

### 2026-12-10

#### Added

- Vision document (`docs/vision.md`) and a committed PDF (`docs/vision.pdf`)
  formalizing the execution loop, the VSM mapping, the three-component
  architecture, the two-tier storage model, and the tracker integrations
  (issue #19, PR #20).
- `CHANGELOG.md` and `DEVELOPMENT_NOTES.md`, plus an AGENTS.md section
  describing how to maintain them (issue #21).

### Notes

- The four research documents from issue #18 (LLM planning survey, evidence
  deep-read, agent task models, agent execution) are written and reviewed but
  not yet landed; they will get entries here when they merge.
