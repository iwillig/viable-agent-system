---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Vision

This document is the coherent architectural vision for the Viable Agent
System (VAS). It states what the system is, the control loop it runs, how
that loop maps onto Stafford Beer's Viable System Model, the components
that carry it, and what is genuinely novel about this instantiation. It is
the spine the other documents elaborate: [Design](design.md) carries the
VSM theory, [Planning](planning.md) the task/trace/lesson model,
[Technical Architecture](technical-architecture.md) the interfaces, and
[Sync Design](sync-design.md) the storage mechanics. Where they go deeper,
this document stays at the level of the whole.

## What VAS is

VAS is a cybernetic layer over the engineer's existing task tracker. It
turns a single engineer and their coding agents into a viable organization
— not by replacing the tracker, but by adding the machinery the tracker
does not provide: coordination, control, audit, and learning.

The core reframe is that **VAS is an execution system**. Planning,
delegation, execution, and review are not separate features; they are the
stages of one control loop, and the Viable System Model is the framework
that tells us what machinery that loop needs in order to be viable. The
engineer is System 5 — policy and identity; the system proposes, the
engineer decides.

The promise: **extend any remote task management system with detailed LLM
planning, seamlessly.** The engineer's tracker stays the organization's
view; VAS adds the planning and execution layer underneath and keeps the
two in sync without losing information.

```{.plantuml caption="The execution loop: four stages, each a VSM function, closing through learning"}
!include diagrams/vision-loop.plantuml
```

## The execution loop

Four stages, each a VSM function. The loop is only viable when all four
close; a pipeline missing any one of them degenerates into a specific,
named pathology.

### 1. Plan and designate — S5 (policy) + S3 (control)

The top-level plan is reviewed and decomposed into tasks. Each task carries
a dependency edge and a machine-checkable completion condition (the
`check` field). This is where policy acts — what work is acceptable, what
"done" means — and where control acts — priorities, sequencing, `task
next`. The artifact is the task graph. Plans are artifacts, not vibes:
every stage of the loop writes its decisions down where they can be
inspected, and replans are recorded events, not silent rewrites.

### 2. Execute — S1 (the work units)

Sub-agents claim tasks via per-task leases and do the work, emitting typed
traces (thought / action / observation / reflection) as they go. Writes
serialize on leases; reads and review parallelize. Execution runs inside a
runtime or harness (container, VM, or sandbox) with checkpointing, so a
crashed agent's lease expires within its TTL and the task returns to the
pool. This is the execution system proper — the part the research calls the
scarce resource, because an agent that cannot be trusted to *finish* makes
every other stage moot.

### 3. Review and audit — S3 (control) + S3\* (audit) + algedonic

Execution is reviewed against two things: (a) the plan — did the task do
what it promised? — and (b) objective instruments: linters, complexity
scores, coverage, and craft metrics. The `check` field is
**harness-enforced, not agent-self-reported**; the research is unambiguous
that "agent declares done, work isn't done" is the single largest failure
family, and that separating the generator from an independent, clean-context
evaluator is the strongest single lever available. Failures are labeled
with a shared taxonomy (MAST) and escalated through the algedonic channel
to the engineer. S3\* audits the audit: it checks that the control and
verification machinery is not crushing the work units' autonomy.

### 4. Learn — S4 (intelligence)

Reflections and lessons are extracted, scored for confidence, and stored.
They feed back into stage 1 via lesson injection at claim time, so the next
task starts with the organization's accumulated experience rather than a
cold context. Without this stage the loop is just a pipeline; with it, the
system adapts. Lesson governance — validation, consolidation, forgetting,
rollback — is the hard part, and the research is clear that memory is a
governance problem, not a storage problem.

## The VSM mapping

| VSM system | Role in Beer's model | What carries it in VAS |
| --- | --- | --- |
| S1 | The work units | Sub-agents; leases serialize writes; runtime/harness; typed traces |
| S2 | Coordination | Task graph, dependencies, steering events; the local store as blackboard |
| S3 | Control and optimization | Priorities, `task next`, per-task budgets, replanning policy |
| S3\* | Audit | The review stage: `check` fields, quality instruments, MAST labels, clean-context reviewer |
| S4 | Intelligence and adaptation | Traces, lessons, facts, confidence scoring, consolidation, lesson injection |
| S5 | Policy and identity | Work templates, acceptance criteria, the engineer; the "Needs you" queue |
| Algedonic | Pain/pleasure line | Escalation: conflicts, budget exhaustion, failures → `needs_review` → engineer |

## Recursion

Beer's recursion theorem says every viable system is itself a viable system
with the same five-part structure, and that the levels must be homomorphic:
the same five systems identifiable at every level. VAS commits to two
levels — the engineer's organization and the engineer themself — and the
data model must hold a full VSM at each, not just describe the org level.

Concretely, inside the agent organization the sub-agents are S1 and the
planner exercises S2/S3 over them; the planner is itself a viable system
running its own mini-VSM. One level up, the whole agent organization is S1
of the engineer, and the engineer is S5. This is the commitment that makes
VAS more than a task tracker, and it is the part no prior work has shipped
(see [What is novel](#what-is-novel)).

## Architecture

Three components, each with a clear job:

| Component | Role | VSM function it carries |
| --- | --- | --- |
| **MCP server** | The interface agents act through: `task-next`, `task-claim`, `trace-add`, `lesson-search`, `steer`, and so on | Exposes the S1–S4 operations to the LLMs |
| **Local SQLite** | The system of record — the blackboard: tasks, traces, lessons, facts, events, leases, sync state | S2 substrate, S3 control, and the audit log |
| **GitHub Issues** | The organization's view: a projected summary, the human review surface, where the engineer intervenes | Projection, not system of record |

The MCP server is how the loop is *reachable* by agents; the local store is
where the loop's state *lives*; the tracker is where the loop's results
*become visible to the organization*.

## Storage: the two-tier model

The planner's state is split across two tiers with different fidelities:

- **Local database — the system of record.** Full-fidelity: tasks, traces,
  lessons, facts, the append-only event log, leases. Everything the agents
  and the engineer reason over lives here.
- **Remote tracker — the projected summary.** A curated *part* of that
  state pushed outward so the organization sees it: not a peer copy, not
  the full record.

Sync between the tiers is **per-task leases plus optimistic concurrency**
with an append-only event log, so no edit — agent or human — is ever
silently overwritten; a push happens only when the remote provably has not
moved since the last read, and anything that cannot be proven safe is
rejected and marked `needs_review` for a human. The full mechanics,
including why CRDTs were considered and rejected, are in
[Sync Design](sync-design.md). A dedicated storage document (record schema,
the two-tier contract, projection rules) will follow; this section is the
component-level summary.

The point of the split: **the tracker is the organization's body, and VAS
is the cybernetic layer over it.** The engineer's existing tracker *is* the
organizational memory; VAS does not replace it, it makes it viable.

## Task management integrations

VAS is built to extend a remote task management system with detailed LLM
planning, seamlessly. Three systems are in scope:

| System | Status |
| --- | --- |
| **GitHub Issues** | Implemented focus — the current sync target |
| **Shortcut** | Planned — not implemented yet |
| **Asana** | Planned — not implemented yet |

GitHub Issues is the only integration described as built; Shortcut and
Asana are named here so the architecture stays honest about being
tracker-agnostic, but neither is implemented. The sync boundary (projection
outbound, event ingestion inbound) is defined against a generic tracker
interface, so adding Shortcut or Asana is a new adapter, not a redesign.

## What is novel

The *frame* is not novel. Applying the VSM to AI and agent systems is an
active 2025–2026 movement: ViableOS and viable-agents ship it as code,
Kellogg ships it as personal practice, CASE argues for it academically, and
Pérez Ríos connects it to organizational pathology in the age of AI. VAS
should cite this prior art and not claim priority for "VSM + agents."

The *instantiation* is where VAS is unoccupied. Three specific combinations
have no found counterpart:

1. **VSM-framed coordination over a general-purpose task tracker** (GitHub
   Issues, and later Shortcut/Asana) with per-task leases, optimistic
   concurrency across the human/agent boundary, and an append-only audit
   log. Prior art either owns the runtime (ViableOS, Devin) or the agent
   (Kellogg); nobody ships a VSM-shaped work-graph layer over the
   engineer's *existing* tracker.
2. **Homomorphic recursion with a data model that holds a full VSM at both
   levels** (engineer and organization) in one store. Prior art is
   single-level or single-being.
3. **Pathology detection as a live product feature over the work state** —
   S2 overload, S4 starvation, S5 confusion computed from the actual task
   graph, not diagnosed by a consultant. Pérez Ríos supplies the
   vocabulary; nobody ships the monitor.

Closest prior art, ranked: ViableOS (product thesis), Kellogg/Strix
(mechanisms: algedonic signals, git-as-S2), CASE (theoretical necessity),
holonic manufacturing (structural precedent for recursion), and Devin
Dreaming/Session Insights (shipped S4 without the VSM label).

## Roadmap

Ordered by dependency, not by VSM number:

- **Phase 0 — settle decisions.** Close the sync-policy decision (#2);
  decide the System 3\* question (#4).
- **Phase 1 — foundation.** Data model and schema; task CRUD over SQLite,
  exposed via CLI and MCP. The prerequisite for everything below.
- **Phase 2 — coordination.** Persistent agent identity and registry, then
  leases, `task next`, and sync (#16).
- **Phase 3 — intelligence.** Traces, lessons, facts, retrieval and
  injection, confidence lifecycle, consolidation.
- **Phase 4 — policy.** Work templates (S5) and pathology detection.
- **Phase 5 — presentation.** The TUI and repository monitoring.
- **Phase 6 — recursion.** The homomorphic two-level VSM; the
  symbolic-systems consumption contract.

## Research basis

This vision synthesizes four research documents (issue #18), each written
against primary sources:

- [LLM Planning and Task-Management Research](llm-planning-research.md) —
  the survey: architectures, memory, production systems, guidance,
  multi-agent management.
- [LLM Planning: Evidence](llm-planning-evidence-research.md) — the
  deep-read: full-text paper verdicts on the survey's proposals.
- [Agent Task Models](agent-task-models-research.md) — how shipped systems
  model work, and the VSM prior art.
- [Agent Execution](agent-execution-research.md) — the execution/runtime
  layer: runtimes, long-running state, parallelism, observability,
  verification-as-instrument.

The VSM grounding itself is in [VSM Research](vsm-research.md).