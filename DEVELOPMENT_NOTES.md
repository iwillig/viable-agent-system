---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Development Notes

The high-level record of how we're approaching the Viable Agent System: a
summary of where the project stands, and a dated log of the ideas and
decisions that shape it. The maintainer explicitly asks for summaries of his
ideas to be captured here; agents also add an entry when a significant idea,
decision, or pivot lands, so the reasoning survives across sessions and a
fresh agent does not re-derive settled direction.

This is the repo's own S4 (institutional memory) and S5 (policy) surface: the
[Changelog](../CHANGELOG.md) is the audit trail of *what* changed; these notes
are the memory of *why* and *how we're approaching it*.

## Project summary

The Viable Agent System (VAS) is a cybernetic layer over the engineer's
existing task tracker. It treats a single engineer plus their coding agents as
a viable organization and supplies the machinery the tracker lacks:
coordination (S2), control (S3), audit (S3\*), and learning (S4), under the
engineer's policy (S5). The core reframe: VAS is an **execution system**, and
the Viable System Model is the framework that tells us what its control loop
needs in order to be viable.

Current state (2026-12-15): the Python CLI and MCP server expose the local
SQLite task graph and its audit/trace surfaces. The run-provenance series
(#139, sub-issues #140–#145) is complete: opt-in immutable runs/artifacts/
observations, native Pi and Claude Code session trace import, configured vs
reported model identity, ordered prompt snapshots, observed outcome links
with a schema-versioned evidence manifest, and observed skill activations.
Read surfaces are `vas provenance runs|manifest` and the
`vas_provenance_manifest` MCP tool; raw content stays local behind explicit
consent and owner-only database permissions. Nothing is collected
automatically and no model quality is judged; #106 (demo) and the lesson
issues remain open.

## Idea log

### 2026-12-15 — The provenance series shipped: one contract, five dimensions

Issues #140–#145 landed as six PRs (#146, #147, #148, #150, #151, #152).
The load-bearing decision was making one immutable contract — runs,
artifacts, observations — carry every evidence dimension (traces, models,
prompts, outcomes, skills) instead of per-feature tables: after #142 nothing
needed a schema migration again, and each dimension stayed a two-way door.
Two rules kept the feature honest: capture only what was observed (a skill
listing or a prompt mentioning a skill is not a load; a Pi session log has
no structured load event, so Pi records zero explicitly), and keep agent
claims distinct from harness-observed facts (checks carry caller-supplied
exit codes; the manifest reports facts and coverage gaps, never verdicts).
Adapter design was grounded in real session logs before coding — the
guessable parts of log formats were exactly the ones that must not be
captured. Cross-run deduplication was resolved as a contract boundary
(artifacts belong to their run) rather than built as a feature.

### 2026-12-13 — Capture provenance, not model judgments

The maintainer wants technical evidence that humans and downstream processes
can relate to observed outcomes, not generated model strengths/weaknesses.
Issue #140 separates task attempts from native sessions, and immutable source
observations from ReAct commentary. Unknown runtime facts stay unknown;
changing evidence gets a new source identity rather than overwriting history.
Raw evidence shares the Appendix's local-only policy but uses dedicated
constrained tables. Explicit consent and private snapshots are preferable to
silently copying every prompt/session into remotely projected data. Audit
rows contain opaque IDs; the provenance row and its event commit together.

### 2026-12-13 — Observed model identity, not model judgments

Issue #142 keeps configured identity (requested alias/ID) separate from
reported identity (what the runtime or provider actually exposed), scopes
each fact to an invocation or session, and treats switches/fallbacks as
appended observations over immutable history. Real Pi and Claude Code logs
expose model IDs and providers per message, so adapters populate these from
evidence rather than caller guesses; a switch without an identity is
recorded as unavailable, never inferred. Options carry only exposed
inference values with credential-like keys rejected. Still technical
evidence only: no quality scores or inferred strengths/weaknesses.

### 2026-12-13 — Serialize migration; refuse unsafe schema repair

Issue #131 puts migration coordination in the shared database layer, not
only in a particular entry point. Alembic's process-global proxies require
a thread lock even for different databases; a per-database file lock keeps
cooperating processes from entering upgrades together. Retrying DDL is not
a substitute for coordination: a successful return can hide duplicate
execution of a migration body.

A schema ahead of its revision stamp is refused with recovery guidance,
not automatically stamped to head. Table presence does not prove a complete
migration, so guessing risks data loss. Recovery copies use SQLite's backup
API to include committed WAL pages and never replace earlier snapshots.
The subprocess reproduction demonstrated overlapping upgrade bodies, not
permanent corruption; the earlier corruption evidence was in-process.

### 2026-12-11 — The execution loop, two-tier storage, and three trackers

The maintainer's framing that now anchors the design (captured in
[docs/vision.md](docs/vision.md)):

- **VAS is an execution system, not a dashboard.** Planning, delegation,
  execution, and review are one control loop: plan & designate (S5+S3) →
  execute (S1) → review & audit (S3+S3\*+algedonic) → learn (S4). The loop is
  only viable when all four close; a pipeline missing any one degenerates into
  a named pathology.
- **Recursion is load-bearing.** Inside the agent organization the sub-agents
  are S1 and the planner exercises S2/S3 over them; one level up, the whole
  agent organization is S1 of the engineer, who is S5. The data model must
  hold a full VSM at both levels (homomorphic recursion).
- **Two-tier storage.** The local database is the full-fidelity system of
  record; the remote tracker is a projected summary, not a peer copy. Sync is
  per-task leases + optimistic concurrency + an append-only event log, so no
  edit — agent or human — is ever silently overwritten. A dedicated storage
  document will follow.
- **The promise:** extend any remote task management system with detailed LLM
  planning, seamlessly — the tracker stays the organization's view; VAS adds
  the planning/execution layer underneath.
- **Three trackers:** GitHub Issues (the implemented focus), Shortcut and
  Asana (planned, not implemented yet). The sync boundary is defined against a
  generic tracker interface so a new tracker is an adapter, not a redesign.
- **Verification is the scarce resource.** A task's `check` must be
  harness-enforced, not agent-self-reported; review runs execution against the
  plan and objective instruments (linters, complexity scores, coverage, craft
  metrics). "Agent declares done, work isn't done" is the largest single
  failure family in the literature.

### 2026-12-11 — Two-layer storage settled: configurable granularity, local raw appendix, primary/secondary events

Follow-up to the vision framing, captured in `docs/two-layer-storage.md`
(issue #23):

- **Projection granularity is configurable** per work-template; template plans
  (recurring sub-step sets like review → failing test → implement → pass →
  review) live local and need not be projected to Asana/GitHub.
- **The raw appendix is local** — in the user-controlled, queryable SQLite
  store, never on a remote tracker.
- **Multi-tracker coordination is a primary/secondary synthetic-event
  cascade:** one primary delivery event (e.g. PR merged) fans out to synthetic
  secondaries (close the GitHub issue, move the Asana task), all recorded in the
  event log. Not double-counting — one delivery, many projections.

### 2026-12-12 — Make Symbolic the codebase evidence gate for Pi

The Qwen prompt should use the available Symbolic MCP server before investigating
or changing repository code: parse and check scan health, make a targeted query,
then verify evidence in source files. Symbolic facts are navigational evidence,
not a substitute for reading code. Python's syntax-only call-site facts and the
schema catalog's intentional partiality must be explicit, so empty results or
an undocumented predicate are not mistaken for proof of absence.

### 2026-12-12 — Make code examples useful without making every answer a tutorial

The Qwen agent should return concrete, fenced code when asked for code, and a
small usage example when it helps explain a code change. Examples must match
the available API evidence; unverified samples must not be presented as tested.
Simple process and yes/no answers stay short. This borrows the answer-first,
evidence-grounded discipline from system-prompt-builder while deliberately
being more affirmative about examples when code is the user's goal.

### 2026-12-12 — Keep project-local Symbolic rules evidence-shaped

The sibling Symbolic rules library is not a portable lint bundle: much of it
requires TypeScript-only facts or encodes symbolic-tools-specific policy, and
its generic call-graph rules can overstate what Python's partial, unresolved
call facts establish. The VAS rules file should therefore expose small,
project-applicable views over observed facts, preserve source locations and
lexical identity, and never turn missing facts into dead-code or no-caller
verdicts.

### 2026-12-12 — Handle WAL mode contention across concurrent starters

The migration runner already retries concurrent schema upgrades, but each new
SQLite connection first executes `PRAGMA journal_mode=WAL`. Two processes can
race at that earlier step and receive `SQLITE_BUSY` before migration
coordination begins. Connection setup now retries only SQLite busy/locked
codes within a bounded five-second window, then restores the normal
`busy_timeout`; unrelated database errors still fail immediately.

### 2026-12-12 — User manual: Sphinx + MyST Markdown under `manual/`

The pandoc `docs/` tree is the design documentation; a user manual wants
different machinery — cross-references, search, per-page URLs. Rather than
convert `docs/`, we added a standalone Sphinx project at `manual/`
(MyST Markdown, matching the repo's Markdown convention), built with
`just manual`. The manual is the user-facing surface and links into
`docs/` for design depth instead of duplicating it. Its MCP page states
the current truth: the server is transport-only, with no tools registered
yet.

### 2026-12-12 — Operations-room TUI after Beer's Cybersyn

The dashboard was table-centric: a summary line and a task table. Research
into how Stafford Beer designed the Project Cybersyn operations room — pain
signals that bypass the hierarchy (algedonic displays), live instrument
readouts instead of retrospective charts, panel layout with functional
colour, a layout that shows the feedback loop — plus our own requisite-variety
conclusion ("aggressive variety reduction in the UI") said the room should
be organised around deviation and decision, not around rows. The maintainer
approved rendered prototypes (a throwaway Textual mock and PlantUML salt
wireframes) before any code changed; the mock, not the salt, carried the
visual prototype because PlantUML 1.2026.10 renders salt grids stacked.

Two design commitments came out of it: every readout must trace to an
existing module API (`recursion.vsm_view`, `pathology.scan`,
`events.read_events`) — no invented state, no acknowledge/escalation
storage until it exists — and the room must degrade on narrow terminals
(feed yields below ~100 columns) rather than wrap illegibly. The room
proposes; the engineer decides (S5).

### Backfill note

The idea log starts here. Earlier decisions live in the issue graph and the
design docs; backfill them as they surface so a fresh agent can read the
direction, not just re-derive it.