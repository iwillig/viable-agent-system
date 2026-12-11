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
- Parallel review runs aggregate by **recorded divergence**, not verdict count.

## Phase 0 — settle decisions (mostly done)

Settled: sync policy (leases+OCC+event log, #2); System 3* = process-level
audit (#4); two-layer granularity contract (#23); academic grounding (#25).
Remaining to settle *while* executing (do not block Phase 1 on these):

- Agent identity scheme (keyed local identity vs tracker account) — settle at
  Phase 2 gate.
- Raw appendix: table in the same SQLite DB vs sidecar — settle at Phase 1 gate.
- Whether local sub-issues ever mirror as remote sub-tasks — configurability
  default, settle at Phase 2 gate.

## Phase 1 — storage foundation + task CRUD

Goal: a durable local SQLite graph that can hold tasks, traces, lessons,
facts, events, and sync state, with harness-enforced verification.

- **1.1 Schema + migrations.** Tables: `tasks`, `traces`, `lessons`, `facts`,
  `events`, `sync_state`, `annotations`, `review_runs`; versioned migration
  runner; `vas init` creates/updates the DB. *Acceptance:* `vas init` on a
  fresh path creates all tables; re-running is idempotent; `just test` passes.
- **1.2 Task model + CRUD.** Fields include `id`, `title`, `body`, `status`,
  `priority`, `parent_id`, `check` (verification spec), lease columns,
  `remote_id` mapping, timestamps. CLI: `vas task add|show|list|update`.
  *Acceptance:* CRUD round-trip tests; a task cannot move to `done` without a
  passing `check`.
- **1.3 Append-only event log.** `events(seq, type, payload, source, link)`;
  append-only (no update/delete path); monotonic `seq`. *Acceptance:* append +
  ordered-read tests; a test proves no code path mutates/removes an event.
- **1.4 Hash chain.** Each event stores `prev_hash`; a verify command walks the
  chain. *Acceptance:* tampering with a row fails `vas verify`.
- **1.5 Trace recording.** ReAct/Reflexion entries (`thought`, `action`,
  `observation`, `reflection`) stored as events linked to a task.
  *Acceptance:* recording + per-task trace query tests.

**Gate 1:** `vas init` + task CRUD + event log + hash chain + traces all pass
`just test`/`just typecheck`; a demo script shows a task recorded with a
failing→passing `check` and its trace.

## Phase 2 — agent identity + leases/sync (#16)

Goal: multiple agents can coordinate on tasks without silent loss.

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

- **3.1 Lessons + facts store** with confidence scores; active injection into
  agent prompts with token caps and a divergence license.
- **3.2 Lesson decay/reinforcement** (Ebbinghaus-style) alongside confidence.
- **3.3 Replan policy** — when and how a plan is revised mid-task.

**Gate 3:** a lesson recorded in one session is injected (within caps) into a
later session and demonstrably changes behavior; decay updates scores.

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

## Risks / watch-items

- No prior art or benchmark exists for tracker-as-accountability-projection
  (academic survey): treat correctness as self-verified via the gates above.
- The primary/secondary event cascade is an engineering hypothesis, not a
  validated pattern — validate empirically at Gate 2.
- Keep variety within limits; the plan is the coordination state, not the head.