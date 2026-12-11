---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Planning

The planning feature gives the Viable Agent System persistent task
state, reasoning traces, and learning from experience. It is the
mechanism by which the engineer's organization coordinates its coding
agents across sessions.

## Research basis

Two published patterns ground this design, plus one tool-level
extension from the [plan](https://github.com/iwillig/plan) project:

- **ReAct** (Yao et al., 2022, [arXiv:2210.03629](https://arxiv.org/abs/2210.03629)):
  interleave reasoning traces with actions — *thought*, *action*,
  *observation* — so agent behavior is externalized, debuggable, and
  improvable.
- **Reflexion** (Shinn et al., 2023, [arXiv:2303.11366](https://arxiv.org/abs/2303.11366)):
  agents analyze outcomes of attempts and store verbal reflections as
  episodic memory that informs future tasks.
- **Plan extensions** (our design, not from the papers): a fourth trace
  type (`reflection`) recorded during work, and *confidence scoring* on
  lessons (start 0.5, `validate` +0.1, `invalidate` −0.1). The papers
  contain neither; they are how VAS decides which lessons to trust.

The plan project's docs were reviewed before adopting these patterns;
two of its mistakes are deliberately not repeated here: MCP operation
names use dashes (`task-next`, never `task/next`), and export/import
commands are never documented with ambiguous paths.

## Mapping to the VSM

The planning feature spans the System of Systems:

| VSM system | Planning role |
| --- | --- |
| S1 — doing the work | Coding agents execute tasks |
| S2 — coordination | Task assignment, dependencies, blocked states |
| S3 — control and optimization | Priorities, progress tracking, ready-task selection |
| S4 — intelligence and adaptation | Reflexion lessons inform future work |
| S5 — policy and identity | Work templates define acceptable kinds of work |

## Core concepts

### Tasks

Tasks are the unit of coordinated work. Status lifecycle:

```
pending → in_progress → completed | failed | skipped
                │
                ▼
             blocked ──(unblock)──▶ pending
```

- **Priority**: lower number = higher priority; `task next` returns the
  highest-priority unblocked task.
- **Dependencies**: a task with unresolved `blocked_by` entries does not
  appear in `task ready` or `task next`.

### Traces (ReAct)

Reasoning is recorded per task as typed entries:

| Type | When |
| --- | --- |
| `thought` | Before significant action; hypothesis formation |
| `action` | Running commands, making changes |
| `observation` | Results, errors, output seen |
| `reflection` | Meta-analysis (Plan extension) |

Traces make decisions auditable and feed the reflection step.

### Lessons (Reflexion)

Lessons persist across plans and carry a confidence score:

| Type | Captures |
| --- | --- |
| `success_pattern` | Something that worked |
| `failure_pattern` | Something that failed, and why |
| `constraint` | A discovered limitation |
| `technique` | A reusable approach |

Lessons carry a `trigger` condition to aid retrieval. Before starting
work, query relevant lessons; after applying one, `validate` or
`invalidate` it so confidence tracks real reliability. Prune
low-confidence lessons periodically — lesson hoarding degrades
retrieval.

### Facts

Plan-scoped knowledge (environment details, decisions, constraints)
kept separately from cross-plan lessons. A fact that proves repeatedly
useful can be promoted to a lesson.

## Session continuity

Plans export to and import from Markdown with YAML front matter
(`format_version: 3`). Export preserves statuses, dependencies, facts,
and traces; import supports preview (`--preview`) before applying. This
is how state crosses session and agent boundaries.

## Storage

Planning state lives in the local SQLite database described in
[Technical Architecture](technical-architecture.md), bridging to the
remote task tracker (GitHub Issues) configured in
[Configuration](configuration.md). The local database is authoritative
for agent-managed state; the remote tracker is the organization's view.

Sync between the two is bidirectional and lossless: no policy may
silently overwrite a concurrent edit. The model is **per-task leases
plus optimistic concurrency** — agents serialize on per-task lease
locks (deadline-bounded, heartbeat-renewed) in the local store, and
every record carries a version so a push to GitHub happens only when
the remote provably has not moved since we last read it. Concurrent
edits that cannot be proven safe are rejected and marked
`needs_review` for human resolution. An append-only event log records
every mutation (local or imported from GitHub) for audit. Full design,
including why CRDTs were considered and rejected, in
[Sync Design](sync-design.md).

## Interfaces

The planning feature is exposed through all three interfaces
(TUI, CLI, MCP). MCP operation names use dash form, grouped by
domain: `task-next`, `task-add-dependency`, `trace-add`,
`lesson-search`, `lesson-validate`, `fact-create`, and so on. Clients
discover the full operation list via `get_capabilities`.

## Anti-patterns

From the plan project's experience:

| Anti-pattern | Correction |
| --- | --- |
| No lessons from failures | Always record a `failure_pattern` after a failed task |
| Overly specific lessons | Extract the principle, not just the instance |
| Never validating lessons | Validate/invalidate as lessons are applied |
| Lesson hoarding | Prune low-confidence, outdated lessons |
| Ignoring lessons | Query lessons before starting similar work |