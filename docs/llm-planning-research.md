---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# LLM Planning and Task-Management Research

Research into how to structure planning and tasks for LLM agents, and how
to guide and manage them. The purpose is decision support for
[Planning](planning.md) and [Sync Design](sync-design.md): what the
literature and production practice validate, challenge, and leave missing.
Method: primary sources first — arXiv papers, first-party engineering
blogs and docs, framework documentation — with 2025–2026 work weighted
alongside the 2022–2024 classics. Every major claim carries its source
inline; the [Sources](#sources) table lists everything with access notes.
Where a source was inaccessible I say so and do not characterize its
contents beyond what a verifiable abstract or secondary reference supports.

## 1. Task representation and decomposition

### What representations exist in practice

The literature and production systems use four task structures, and they
are not competitors so much as different layers:

- **Queue / ready-list.** A flat set of tasks with priorities and
  blocked-by edges; a scheduler picks the highest-priority unblocked item.
  This is what Anthropic's long-running coding harness ships: the
  initializer agent writes a JSON feature list (200+ entries for a
  claude.ai clone, each with `passes: false`), and every session picks
  "the highest-priority feature that's not yet done"
  (<https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents>).
  Claude Code's `/batch` command splits one large mechanical change into
  5–30 units, each getting its own worktree and PR
  (<https://code.claude.com/docs/en/best-practices>). VAS's
  `task next` over priorities with `blocked_by` is the same shape.
- **DAG.** Tasks as vertices with dependency edges, enabling
  dependency-aware parallel dispatch. LLM Compiler's planner emits a task
  fetching unit + DAG that an executor runs in parallel, giving up to
  3.7× latency speedup and 6.7× cost savings over sequential ReAct
  (<https://arxiv.org/abs/2312.04511>). CrewAI models dependencies as
  `context` edges between tasks (<https://docs.crewai.com/concepts/tasks>).
  SpaDAG (Dec 2026) argues explicitly for *checkable* task graphs: agents
  that interleave planning and execution in one long tool-call chain leave
  intermediate results undeclared and unverifiable, so it externalizes a
  typed task graph whose nodes carry checkable preconditions
  (<https://arxiv.org/abs/2612.09018>).
- **Tree / orchestrator-workers.** A lead agent dynamically spawns
  subagents per subtask. Anthropic's Research system uses exactly this:
  the lead agent decomposes, spawns 3–5 parallel subagents with explicit
  objectives, output formats, tool guidance, and task boundaries, then
  synthesizes (<https://www.anthropic.com/engineering/multi-agent-research-system>).
  OpenAI's guide calls the same thing the *manager pattern*, modeled as a
  graph whose edges are tool calls
  (<https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf>).
- **Blackboard.** Agents coordinate through one shared, structured
  workspace rather than by messaging. The classic is Hearsay-II (Erman,
  Hayes-Roth, Lesser & Reddy, *CACM* 12(2), 1980, free access at
  <https://dl.acm.org/doi/10.1145/356810.356816>): specialized knowledge
  sources read and write a shared data structure, and control is decided
  by what the board suggests next. Modern analogues: Anthropic's harness
  hands off between sessions through files (`claude-progress.txt`,
  `feature_list.json`, git history), and the generator/evaluator harness
  communicates "via files: one agent would write a file, another agent
  would read it and respond"
  (<https://www.anthropic.com/engineering/harness-design-long-running-apps>).
  VAS's SQLite store + GitHub projection is a blackboard with optimistic
  concurrency control.

### Granularity

The production evidence is consistent and unusually specific. A task is
the right size when it fits **one context window / one session** and has
**an independent, checkable completion condition**:

- Anthropic's harness found agents fail by "one-shotting" the app and
  declaring victory early; the fix was one-feature-at-a-time sprints over
  a structured feature list, with strongly-worded protection of the list
  ("It is unacceptable to remove or edit tests") and JSON chosen over
  Markdown because "the model is less likely to inappropriately change or
  overwrite JSON files"
  (<https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents>).
- Cognition: "Large-scale challenges should be broken into smaller,
  isolated tasks across separate sessions"
  (<https://cognition.ai/blog/how-cognition-uses-devin-to-build-devin>).
- CrewAI makes the completion condition part of the task object itself:
  every task carries `description` **and** `expected_output`, plus
  optional guardrails with bounded retries
  (<https://docs.crewai.com/concepts/tasks>).
- The academic planning survey (Huang et al.) organizes the field into
  Task Decomposition, Plan Selection, External Module, Reflection and
  Memory — decomposition is the first-class concern, not an afterthought
  (<https://arxiv.org/abs/2402.02716>).

### Plan-and-execute vs interleaved (ReAct)

ReAct (Yao et al. 2022) interleaves reasoning traces and actions so the
agent can "induce, track, and update action plans as well as handle
exceptions" from environmental feedback
(<https://arxiv.org/abs/2210.03629>). Plan-and-Solve (Wang et al. 2023)
shows the opposite extreme — decompose into subtasks first, then execute —
beats zero-shot CoT by fixing missing-step errors
(<https://arxiv.org/abs/2305.04091>). Production has converged on a hybrid
that the papers don't quite capture: **plan once, externally, then
interleave**. Anthropic's harness has an initializer produce the feature
list (plan-as-artifact), then each session runs a ReAct-style loop against
it, re-reading state at session start and writing artifacts at session end.
The planner in the generator/evaluator harness is deliberately kept at
"product context and high level technical design rather than detailed
technical implementation" because "if the planner tried to specify granular
technical details upfront and got something wrong, the errors in the spec
would cascade"
(<https://www.anthropic.com/engineering/harness-design-long-running-apps>).

### Replanning

2025–2026 work treats replanning as a distinct, under-served capability:

- ToolMaze (Jun 2026) benchmarks dynamic replanning under tool failures
  (2×2 taxonomy: explicit/implicit × transient/permanent perturbations on
  DAG-structured tasks). Perturbations cut performance sharply — the
  Perturbation Recovery Rate drops ~37% under implicit semantic failures —
  and "agentic fault-tolerance improves with model scale 3.66× slower than
  basic task execution", i.e. replanning is a bottleneck that bigger models
  do not fix (<https://arxiv.org/abs/2606.05806>).
- Budgeted replanning (Aug 2026) shows each LLM replanning call consumes
  accumulated context that grows over time, producing heavy-tailed
  latency; replanning must be budgeted, not free
  (<https://arxiv.org/abs/2608.01428>).
- COS "Code as Orchestration" (Dec 2026) makes the *orchestration itself*
  the replannable artifact: coordination is an executable script; on
  failure the system diagnoses from execution traces and regenerates the
  script, keeping changes "limited to the orchestration strategy" while a
  fact store carries reviewed findings across rounds
  (<https://arxiv.org/abs/2612.03504>).

The common thread: replan on *evidence* (failed check, tool failure,
budget exhaustion), replan *minimally* (patch the plan/artifact, don't
restart), and record why.

### How much to externalize

The strongest cross-source conclusion: **externalize state, not
procedure**. Context degrades with length — Chroma's context-rot study
shows performance degrading non-uniformly across 18 models as input length
grows, with distractors and semantic ambiguity compounding the effect
(<https://research.trychroma.com/context-rot>) — so stuffing the whole
plan, all lessons, and full history into context is counterproductive.
Anthropic's managed-agents post makes the session log an explicit context
object *outside* the context window, interrogated by slices
(`getEvents()`), precisely because "irreversible decisions to selectively
retain or discard context can lead to failures"
(<https://www.anthropic.com/engineering/managed-agents>). Cognition's
Principle 1 pushes the other way for *decisions*: share full agent traces,
not just messages, because actions carry implicit decisions that conflict
when context is fragmented
(<https://cognition.ai/blog/dont-build-multi-agents>). The synthesis:
durable state (tasks, traces, artifacts) lives outside the context and is
retrieved just-in-time; the *reasoning* that produced decisions should be
visible to whoever acts next.

## 2. Planning and reasoning architectures

What each named architecture actually contributes to *task structure*,
not just reasoning quality:

| Architecture | Source | Contribution to task structure |
| --- | --- | --- |
| ReAct | <https://arxiv.org/abs/2210.03629> | Externalized thought/action/observation traces; grounding each step in environment feedback; interpretable, debuggable trajectories. Reduced hallucination/error propagation vs CoT on HotpotQA/Fever; +34%/+10% absolute on ALFWorld/WebShop. |
| Reflexion | <https://arxiv.org/abs/2303.11366> | Verbal self-reflection stored in an episodic memory buffer across *trials of the same task*; 91% pass@1 on HumanEval vs 80% for GPT-4 baseline. Note: its memory is per-task retry memory, not organizational memory — VAS's lessons extend it correctly but should not claim pedigree from it. |
| Plan-and-Solve | <https://arxiv.org/abs/2305.04091> | Explicit subtask decomposition as a prompting artifact; fixes missing-step errors. |
| Tree of Thoughts | <https://arxiv.org/abs/2305.10601> | Search over multiple reasoning paths with self-evaluation and backtracking (Game of 24: 4%→74% vs CoT). Inference-time structure; rarely survives contact with production task management. |
| Graph of Thoughts | <https://arxiv.org/abs/2308.09687> | Thoughts as an arbitrary graph with dependency edges, enabling aggregation and feedback loops (+62% sorting quality over ToT at >31% lower cost). The clearest academic statement that *dependency structure among units of work* is the right representation. |
| LLM Compiler | <https://arxiv.org/abs/2312.04511> | Dependency-aware parallel execution: planner → task fetching unit → executor. Task structure as a schedulable DAG. |
| ADAS | <https://arxiv.org/abs/2408.08435> | Meta-agent search over agent *designs* themselves, kept in an ever-growing archive of discoveries; invented agents transfer across domains and models. Conceptually an S4/S5 loop: the organization redesigns its own work templates from an archive of experience. |
| Rise and Potential of LLM-Based Agents | <https://arxiv.org/abs/2309.07864> | Survey; brain–perception–action framework; covers single-agent, multi-agent, and human-agent cooperation plus agent societies. Useful as a map, not a mechanism. |
| Planning survey (Huang et al.) | <https://arxiv.org/abs/2402.02716> | Taxonomy: Task Decomposition, Plan Selection, External Module, Reflection and Memory. The five axes are a decent checklist for any task system, VAS included. |
| Agent Workflow survey | <https://arxiv.org/abs/2508.01186> | Compares 20+ systems along functional capabilities (planning, collaboration, APIs) and architectural features (roles, orchestration flows, *specification languages*). Flags standardization as an open problem. |

Critical reading: the inference-time structures (ToT, GoT) solved
reasoning puzzles, but no production coding system ships them as task
management. What production ships is the ReAct loop + an externalized,
checkable task artifact + verification. The academic line that *does*
connect to practice is the DAG/checkable-graph line (LLM Compiler →
SpaDAG → AuditCoder-style responsibility-preserving task graphs,
<https://arxiv.org/abs/2607.29529>): task structure matters when it makes
work schedulable and intermediate results checkable.

## 3. Memory and learning-from-experience

### The architectures

- **CoALA** (Sumers et al.) frames language agents as modular memory —
  working, episodic, semantic, procedural — plus a structured action space
  (internal memory actions vs external environment actions) and a
  generalized decision loop
  (<https://arxiv.org/abs/2309.02427>). This is the cleanest vocabulary
  for VAS's stores: traces ≈ episodic, facts ≈ semantic, lessons ≈
  procedural/semantic hybrid, task queue ≈ working state.
- **Generative Agents** (Park et al.) contribute the memory-stream
  pattern: a complete natural-language record of experience, retrieval
  scored by recency, importance, and relevance, and *reflection* —
  periodic synthesis of memories into higher-level insights that then
  inform planning. Ablations show observation, planning, and reflection
  each independently contribute
  (<https://arxiv.org/abs/2304.03442>). This is the direct ancestor of
  VAS's reflection→lesson pipeline, and its retrieval scoring is the part
  VAS lacks.
- **Voyager** (Wang et al.) stores skills as *executable code* in an
  ever-growing library with embedding-based retrieval and self-verification
  before adding; skills are compositional and resist catastrophic
  forgetting (3.3× unique items, 15.3× faster tech-tree milestones)
  (<https://arxiv.org/abs/2305.16291>). Lesson for VAS: the most durable
  lessons are the ones that can be *run* (a test, a script, a check), not
  just read.
- **ExpeL** (Zhao et al.) autonomously gathers experience pools, extracts
  natural-language insights/rules, and at inference recalls both
  extracted insights and similar past cases; performance improves as
  experience accumulates, with transfer
  (<https://arxiv.org/abs/2308.10144>). Validates the two-part retrieval
  VAS should support: rules (lessons) *and* cases (traces).
- **Agent Workflow Memory** (Wang et al.) induces reusable *workflows*
  from past trajectories and selectively injects them; +24.6%/+51.1%
  relative success on Mind2Web/WebArena with fewer steps
  (<https://arxiv.org/abs/2409.07429>). This is lesson-retrieval-as-
  injection: the memory system decides what enters context, and the agent
  didn't have to ask.
- **Memory systems engineering**: MemGPT's OS-style virtual context
  management (<https://arxiv.org/abs/2310.08560>); A-MEM's Zettelkasten
  organization — structured notes (context, keywords, tags), automatic
  linking, and *memory evolution* where new memories update old ones
  (<https://arxiv.org/abs/2502.12110>); Mem0's extract/consolidate/retrieve
  pipeline with graph variant, 26% relative improvement over OpenAI's
  managed memory at 91% lower p95 latency and >90% token savings
  (<https://arxiv.org/abs/2504.19413>); MemOS elevating memory to a
  first-class governed resource with lifecycle management (MemCube)
  (<https://arxiv.org/abs/2505.22101>).
- **Surveys**: the 2024 memory-mechanism survey organizes the scattered
  literature into design-and-evaluation patterns
  (<https://arxiv.org/abs/2404.13501>); "From Storage to Experience"
  (May 2026) formalizes an evolution **Storage (trajectory preservation)
  → Reflection (trajectory refinement) → Experience (trajectory
  abstraction)**, with proactive exploration and cross-trajectory
  abstraction as frontier mechanisms
  (<https://arxiv.org/abs/2605.06716>); "Agent Memory in the Second Half"
  (Jan 2026) frames memory as the substrate of self-evolution — short-term
  memory gates what gets abstracted during execution, long-term memory
  consolidates it into reusable knowledge and skills — and notes memory
  management is becoming a *trainable* capability spanning RL-learned
  context curation and a portable, shareable skill ecosystem
  (<https://arxiv.org/abs/2602.06052>); the adaptation survey (Dec 2025)
  covers agent-supervised memory/skill training as a paradigm
  (<https://arxiv.org/abs/2512.16301>).

### The governance turn (2026)

The most VAS-relevant recent result: **"Always-On Agents"** (Jun 2026)
surveys 435 works on persistent-state agents and finds the literature
"concentrates more heavily on accumulating and retrieving state than on
governing, recovering, or relinquishing it." It proposes six diagnostic
axes per state item — **authority, scope, mutability, provenance,
recoverability, actionability** — and a lifecycle: written, validated,
organized, retrieved, acted upon, updated, **forgotten**, audited, rolled
back (<https://arxiv.org/abs/2606.30306>). A companion survey maps
memory-lifecycle security (persistence, statefulness, propagation of
stale or poisoned memories) (<https://arxiv.org/abs/2604.16548>).

### Assessment of VAS's lessons/facts design

**Validated.** The traces→lessons→facts pipeline matches the
Storage→Reflection→Experience evolution exactly; separating plan-scoped
facts from cross-plan lessons matches the semantic/procedural split;
trigger-conditioned retrieval matches ExpeL/AWM practice; pruning against
lesson hoarding matches the governance critique; confidence scoring is a
reasonable local invention (no paper validates ±0.1 arithmetic, so treat
it as a heuristic, not evidence).

**Challenged.** (1) Retrieval is underspecified: `trigger` conditions are
prose, with no similarity retrieval, no consolidation (A-MEM's linking and
evolution), and no injection mechanism (AWM shows the memory system should
push lessons into context at task start, not wait to be asked). (2) There
is no *forgetting* policy beyond confidence pruning — the Always-On
lifecycle treats forgetting and rollback as first-class. (3) Lessons are
prose; Voyager suggests the highest-value lessons are executable checks.
(4) Reflexion's own memory is per-task retry memory; VAS's organizational
lesson store is a genuine extension and should be described as such
(planning.md already half-admits this — good).

## 4. How production coding-agent systems structure work

### Claude Code (Anthropic)

The 2026 best-practices doc is essentially a catalog of failure modes and
the structures shipped against them
(<https://code.claude.com/docs/en/best-practices>):

- **Deterministic vs non-deterministic instructions** is the central
  distinction: prompts/CLAUDE.md/skills are guidance the model may weigh;
  hooks, deny rules, and managed settings are enforced by the harness.
  "If you keep adding emphasis to a CLAUDE.md line and Claude still misses
  it, that's a sign the line belongs in a hook."
- **Give the agent a check to run**: tests, exit codes, `/goal` conditions
  checked by a separate model each turn, or a `Stop` hook that sends the
  agent back to work (exit code 2; block cap prevents infinite loops).
  Demand *evidence* (command + output), not claims.
- **Spec workflow**: interview Claude until it can write SPEC.md, start a
  fresh session to build from it, then review the diff against the spec
  with `skip style` to avoid reviewer noise.
- **Subagents** (<https://code.claude.com/docs/en/sub-agents>): separate
  context windows, restricted tool sets (`tools: Read, Grep, Glob` for a
  reviewer that *cannot* edit), model choice per agent (Haiku for simple
  jobs), `isolation: worktree` for repo isolation, persistent `memory`
  scopes, `maxTurns` caps, and a 15k-token budget warning on aggregate
  subagent descriptions. Claude Code now also ships **agent teams**,
  **cross-session messaging**, and **task tools** (TaskCreate/TaskGet/
  TaskList/TaskUpdate) — a task ledger inside the harness.
- **Budgets and stop conditions**: `--max-turns`, `--max-budget-usd`,
  spend limits; unattended-run checklist (what does done look like, can it
  check its work, what may it touch, what stops it, who signs off).
- **Steering**: watch the first minute; after two failed corrections,
  `/clear` and rewrite the prompt instead of a third correction;
  checkpoints/rewind.

The long-running-agent harness work adds the cross-session structure:
initializer agent → feature list + progress file + git; coding agent works
one feature, commits, updates progress; every session starts by reading
git log + progress file + feature list and running a smoke test
(<https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents>).
The March 2026 follow-up adds planner/generator/evaluator personas,
negotiated **sprint contracts** (generator and evaluator agree what "done"
means before code is written; one sprint had 27 testable criteria), and
the meta-lesson that **harness components encode assumptions that go
stale**: context resets were essential for Sonnet 4.5 ("context anxiety" —
wrapping up prematurely near the context limit) and became dead weight on
Opus 4.5; sprints were removed entirely when the newer model could sustain
coherence natively
(<https://www.anthropic.com/engineering/harness-design-long-running-apps>).
The managed-agents post generalizes this into interface design: session
(append-only event log), harness (stateless, resumable via
`wake(sessionId)`/`emitEvent`/`getEvents`), sandbox (cattle, provisioned
on demand), with credentials held outside the sandbox so prompt injection
can't reach them
(<https://www.anthropic.com/engineering/managed-agents>).

### Devin / Cognition

Devin's own team dogfoods it at scale: 659 Devin-authored PRs merged in one
week (Feb 2026), up from 154 in their best 2025 week
(<https://cognition.ai/blog/how-cognition-uses-devin-to-build-devin>).
Structures that shipped: **Playbooks** (a reusable task spec: outcome,
steps, postcondition specs, advice correcting priors, *forbidden actions*,
required inputs — triggered by labels/events), **Knowledge** (codebase
conventions), **Session Insights** (post-hoc analysis of completed sessions
producing improved prompts for the next run — a production Reflexion loop),
**Devin Review** with Autofix (review agent loops with the coding agent
until checks pass), automated bug triage (investigation done before a
human arrives), and **manager Devins** that break large tasks into pieces
and spawn child Devins coordinated through an internal MCP. The manager
postmortem is candid: managers "default to being overly prescriptive",
"agents assume they share state with their children when they don't", and
cross-agent communication "doesn't happen by default, because models
haven't been trained in environments where it needed to"
(<https://cognition.ai/blog/multi-agents-working>).

Cognition's two principle posts frame everything: *Don't Build
Multi-Agents* (2025) — share full context/traces; actions carry implicit
decisions; parallel writers conflict; prefer a single-threaded linear agent
plus a compression model for very long tasks
(<https://cognition.ai/blog/dont-build-multi-agents>) — and *Multi-Agents:
What's Actually Working* (2026), which narrows the claim: multi-agent
works when **writes stay single-threaded and additional agents contribute
intelligence, not actions**. Evidence: a clean-context review agent (no
shared context with the coder — it reasons backward from the diff, avoiding
context rot) catches ~2 bugs/PR on Devin's own PRs, ~58% severe; a
"smart friend" frontier-model consultation pattern; map-reduce-and-manage
as "the practical shape", with unstructured swarms "mostly a distraction"
(<https://cognition.ai/blog/multi-agents-working>).

### OpenHands, SWE-agent, frameworks

- **SWE-agent** (Yang et al.) is the empirical foundation for agent-computer
  interface (ACI) design: a purpose-built interface (search, scoped edit
  commands) beat a raw shell, achieving then-SOTA 12.5% SWE-bench pass@1
  and 87.7% HumanEvalFix
  (<https://arxiv.org/abs/2405.15793>). Interface design is task structure.
- **OpenHands** (Wang et al.) ships a platform: agent abstraction, sandboxed
  execution, multi-agent coordination, and benchmark integration
  (<https://arxiv.org/abs/2407.16741>). The 2026 product line separates
  **Agent Server** (agent execution, conversations, tools, workspaces via
  REST/WebSocket) from **Automation Server** (schedule/event-triggered
  runs), with skills/plugins as portable knowledge and budgets in the
  enterprise tier (<https://docs.openhands.dev/>).
- **LangGraph** ships persistence as a first-class split: **checkpointers**
  (thread-scoped graph state: conversation continuity, human-in-the-loop,
  time travel, fault tolerance) vs **stores** (cross-thread long-term
  memory), plus documented failure modes (unbounded checkpoint growth,
  subgraph namespace isolation)
  (<https://docs.langchain.com/oss/python/langgraph/persistence>).
- **AutoGen** (Wu et al.) models everything as conversable agents in
  conversation patterns, with LLMs, humans, and tools as participants
  (<https://arxiv.org/abs/2308.08155>).
- **CrewAI** ships the most explicit *task object* of the frameworks:
  description + expected_output + context edges + guardrails (function- or
  LLM-based) with bounded retries that feed failure feedback back to the
  agent, plus sequential vs hierarchical (manager-assigns) processes
  (<https://docs.crewai.com/concepts/tasks>).
- **MetaGPT** encodes Standardized Operating Procedures into prompt
  sequences with an assembly-line of role agents and intermediate artifacts
  used to verify results — an explicit answer to "cascading hallucinations
  caused by naively chaining LLMs" (<https://arxiv.org/abs/2308.00352>).
- **TaskWeaver** converts requests into *executable code plans* with
  plugins and secure execution — plan-as-code, the ancestor of COS
  (<https://arxiv.org/abs/2311.17541>).

### What the postmortems say failed

Cross-cutting, from the sources above: (1) agents declare done without
verifying — every serious system added an external check or evaluator;
(2) long contexts rot and induce premature wrap-up; (3) parallel writers
conflict; (4) coordination itself burns tokens (Anthropic: agents use ~4×
chat tokens, multi-agent ~15×; synchronous subagent execution bottlenecks
the lead agent); (5) harness scaffolding decays as models improve;
(6) review became the bottleneck as writing got cheap (Devin).

## 5. Guidance and steering

### Specifying work

The first-party guidance converges on a spec ladder:

1. **Outcome-level specs, not implementation-level.** Anthropic's planner
   is prompted to stay at product context/high-level design because spec
   errors cascade; deliverables are constrained, paths are not
   (<https://www.anthropic.com/engineering/harness-design-long-running-apps>).
   OpenAI's guide similarly recommends a single flexible base prompt with
   policy variables over many bespoke prompts
   (<https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf>).
2. **Negotiated definition-of-done.** The sprint contract (generator
   proposes what it will build and how success is verified; evaluator
   reviews until agreement) operationalizes acceptance criteria *between*
   agents, not just human→agent.
3. **Structured completion conditions.** CrewAI's `expected_output` +
   guardrails; Anthropic's `passes` field; OpenAI's structured outputs for
   code-driven orchestration; JSON over Markdown for state files the agent
   must not freely rewrite.
4. **Interview-to-spec.** Claude Code's recommended pattern when the human
   doesn't yet know what they want: have the agent interview the human
   until it can write SPEC.md, then build from a clean context
   (<https://code.claude.com/docs/en/best-practices>).

### Prompts, context, and the "right altitude"

Anthropic's context-engineering post is the canonical statement: system
prompts should sit at the "right altitude" — not brittle if-else logic, not
vague guidance that assumes shared context; the goal is "the smallest
possible set of high-signal tokens" against a finite attention budget
(<https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents>).
CLAUDE.md should contain only what the model can't derive from the repo;
procedures go in skills (lazy-loaded); path-scoped rules keep context tight.
Subagent descriptions are a context budget too (15k-token warning).

### Guardrails and human-in-the-loop

- **Layered defense**: OpenAI's guide combines LLM-based, rules-based
  (regex), and moderation-API guardrails, explicitly noting guardrails must
  be "coupled with robust authentication and authorization protocols,
  strict access controls, and standard software security"
  (<https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf>).
- **Deterministic enforcement**: Claude Code's hooks/deny-rules/permission
  modes, including an auto-mode classifier that blocks `curl | bash`,
  production deploys, force-pushes over others' work, and "actions that
  look driven by content Claude read rather than by you" — i.e. it detects
  prompt-injection-driven behavior
  (<https://code.claude.com/docs/en/best-practices>).
- **Structural security**: Managed Agents keeps credentials unreachable
  from the sandbox (git tokens wired into remotes at init; OAuth via
  vault-backed MCP proxy) so a compromised agent can't exfiltrate its own
  authority (<https://www.anthropic.com/engineering/managed-agents>).
- **HITL design points**: OpenAI Agents SDK has built-in human-in-the-loop
  and interruptions (<https://openai.github.io/openai-agents-python/>);
  LangGraph checkpointers exist for approval workflows and time travel;
  CrewAI tasks carry `human_input`; Anthropic's agents "pause for human
  feedback at checkpoints or when encountering blockers" with stopping
  conditions
  (<https://www.anthropic.com/engineering/building-effective-agents>).
  The consistent human decision points: *before* irreversible actions,
  *at* completion (sign-off), and *on conflict* (VAS's `needs_review`).

### The workflows-vs-agents distinction

Anthropic's building-effective-agents post remains the clearest framing:
**workflows** orchestrate LLMs through predefined code paths; **agents**
let the LLM dynamically direct its own process. Use the simplest thing
that works; agents earn their cost on open-ended problems where steps
can't be predicted, and need "ground truth from the environment at each
step" plus stopping conditions
(<https://www.anthropic.com/engineering/building-effective-agents>).
OpenAI's guide gives the same advice from the customer side: build agents
only when deterministic rules are unwieldy or unstructured data dominates;
otherwise a deterministic solution suffices.

## 6. Managing multi-agent organizations

### Topologies

Classical MAS contributes two patterns that map cleanly onto current LLM
practice:

- **Contract net / auction** (Smith 1980, *IEEE Trans. Computers* C-29(12);
  original paper is behind IEEE's paywall — not read directly): a manager
  broadcasts a call-for-proposal, bidders bid, manager awards. The modern
  LLM revival is LLM-MR-CNP (Jul 2026): semantic CFP formulation,
  progressive context disclosure, multi-round proposal revision,
  negotiation memory, and *deterministic* validation of hard constraints;
  the principal gain came from multi-round refinement (conflict-resolution
  rate 0.91 at 20 agents)
  (<https://arxiv.org/abs/2608.12371>). VAS's lease-claiming (`task next`
  atomically claims; contest via expiry or `--steal --reason`) is a
  contract-net-shaped protocol with deterministic validation — the design
  is ahead of most LLM-MAS practice here.
- **Blackboard** (Hearsay-II, above): shared structured workspace; control
  emerges from board state. VAS's SQLite+GitHub store is this, with OCC
  instead of Hearsay's agenda.

LLM-native topologies in production: **orchestrator-workers** (Anthropic
Research; OpenAI manager pattern; Devin's manager Devins), **peer
handoffs** (OpenAI decentralized pattern: "edges represent handoffs that
transfer execution between agents"), **generator/evaluator pairs**
(Anthropic harness; Cognition's review loop), and **map-reduce-and-manage**
(Cognition's characterization of what works). The framework survey
(Derouiche et al.) compares CNP, A2A, ANP, and Agora as coordination
protocols and finds the space unsettled
(<https://arxiv.org/abs/2508.10146>).

### What orchestrator-workers actually require

Anthropic's production post is the best available engineering account
(<https://www.anthropic.com/engineering/multi-agent-research-system>):

- Multi-agent beat single-agent by 90.2% on their internal research eval
  for breadth-first queries; token usage alone explained 80% of variance
  on BrowseComp — multi-agent is partly a *token-spending* strategy.
- Cost reality: ~4× chat tokens for agents, ~15× for multi-agent; only
  high-value, parallelizable tasks justify it. "Most coding tasks involve
  fewer truly parallelizable tasks than research."
- **Delegation is a prompt-engineering problem**: subagents need an
  objective, output format, tool guidance, and clear boundaries; vague
  instructions caused duplicated work and gaps. Effort must be scaled by
  explicit rules (simple fact-find: 1 agent/3–10 calls; complex: 10+
  subagents with divided responsibilities).
- Early failure modes: spawning 50 subagents for simple queries, agents
  distracting each other with excessive updates.
- Synchronous execution bottlenecks the lead agent; async is the acknowledged
  next step with coordination costs.
- Mitigations that generalize: subagent outputs to a filesystem (avoid
  telephone-game through the coordinator), end-state evaluation instead of
  turn-by-turn, rainbow deployments for stateful agents, full production
  tracing plus high-level decision-pattern monitoring.

Cognition's 2026 update supplies the constraint that bounds all of this:
**writes stay single-threaded**; extra agents contribute intelligence
(read-only search, clean-context review, smart-friend consultation), and
managers must be taught that children don't share their state
(<https://cognition.ai/blog/multi-agents-working>).

### Failure modes, documented

- **MAST** (Cemri et al., Mar 2025): 1,600+ annotated traces across 7 MAS
  frameworks; 14 failure modes in 3 clusters — *system design issues*
  (spec/role violations), *inter-agent misalignment* (ignored input,
  duplicated or conflicting work, withholding information), *task
  verification* (premature termination, no or incorrect verification);
  inter-annotator κ=0.88; performance gains on benchmarks "often minimal"
  (<https://arxiv.org/abs/2503.13657>).
- **Topology-conditioned diagnosis** (Oct 2026): communication topology is
  statistically associated with failure type (χ²=409.9, p=1.2×10⁻⁷⁰ on
  MAST traces); recovering topology from traces and feeding it to a judge
  roughly doubles failure-diagnosis F1 — i.e. *how agents are connected*
  is diagnostic information, not just implementation detail
  (<https://arxiv.org/abs/2610.10126>).
- **Context rot** (Chroma, Jul 2025): degradation with input length across
  18 models; distractors compound it; even trivial replication tasks fail
  at length (<https://research.trychroma.com/context-rot>). This is the
  mechanism behind derailment in long multi-agent runs.
- **Coordination overhead**: token multipliers (Anthropic), synchronous
  bottlenecks, manager over-prescription and false state-sharing assumptions
  (Cognition), review becoming the bottleneck (Devin).
- **Governance of persistent state**: the Always-On survey's finding that
  accumulation outruns governance — plus memory-lifecycle security
  (<https://arxiv.org/abs/2604.16548>) — is the organizational-level
  version of lesson hoarding.

### Budgets, observability, identity

- **Budgets**: per-run caps are standard (`--max-turns`,
  `--max-budget-usd`, spend limits in Claude Code; effort-scaling rules in
  Anthropic's orchestrator prompts; budgets in OpenHands Enterprise).
  ToolMaze and the budgeted-replanning paper add that *replanning itself*
  needs a budget.
- **Observability/audit**: full tracing plus high-level decision-pattern
  monitoring without reading conversations (Anthropic); Session Insights
  (Devin); append-only session logs as the recovery substrate (Managed
  Agents); MAST-Data-style trace annotation for failure classification.
  VAS's append-only event log with `source`/writer/logical clock fits the
  Always-On axes (provenance, actionability) well.
- **Agent identity**: emerging standards work — OIDC-A extends OAuth for
  agent identity/authorization (<https://arxiv.org/abs/2509.25974>),
  agent-identity evals measure whether an agent maintains stable identity
  over time (<https://arxiv.org/abs/2507.17257>), and topology-independent
  `agent://` naming proposals target migration-safe identity and audit
  trails (<https://arxiv.org/abs/2601.14567>). VAS's lease `owner` field
  ("MCP session / CLI user") is session-scoped, not identity-scoped — see
  Implications.

## Synthesis

Cross-cutting conclusions, ranked by confidence:

1. **The production consensus is: one writer, ReAct loop, externalized
   checkable artifacts, independent verification.** Anthropic's harnesses,
   Claude Code, Devin, and Cognition's 2026 reassessment all converge on
   it. Complexity is added only at the edge of what the current model does
   reliably, and every scaffold is re-audited when models change.
2. **Task structure = dependency graph for coordination, queue for
   execution.** DAGs express what *can* run in parallel (LLM Compiler,
   GoT, CrewAI context, SpaDAG); ready-lists with leases/claims express
   what *will* run (Claude Code feature list, VAS `task next`, contract
   net). Blackboard-style shared state with optimistic concurrency is the
   substrate that lets both coexist.
3. **Granularity is set by verifiability, not size.** A task is right-sized
   when it fits a session and has a machine-checkable completion condition
   (feature-list `passes`, sprint contracts, `expected_output`+guardrails).
   Plans should specify deliverables and verification, not implementation
   steps — spec errors cascade.
4. **Externalize state; retrieve just-in-time; keep decisions visible.**
   Context rot is measured and universal; the session log / event log /
   progress file is the durable context object, and the context window is
   a curated slice of it. Cognition's Principle 1 (share full traces of
   *decisions*) and Anthropic's attention-budget guidance are compatible:
   persist everything, inject minimally.
5. **Memory is a governance problem, not a storage problem.** The field
   moved from Storage→Reflection→Experience (2023–2026) and is now stuck
   on governance: validation, consolidation, forgetting, rollback,
   provenance. VAS's confidence scoring and pruning are early answers;
   the literature says retrieval quality and forgetting policy are where
   the value is.
6. **Multi-agent pays only for read-parallelism.** Orchestrator-workers
   with explicit task descriptions and effort budgets works for
   breadth-first, parallelizable work; parallel writers fail; unstructured
   swarms are a distraction. Writes serialize (leases); intelligence
   parallelizes (reviewers, researchers, smart friends).
7. **Verification is the scarce resource.** Self-evaluation is reliably
   lenient; separating generator from evaluator (clean context, calibrated
   criteria, hard thresholds) is the strongest single lever found across
   all sources. End-state evaluation beats process evaluation for
   state-mutating agents.
8. **Scaffolding decays.** Harness components encode assumptions about
   model weakness; those assumptions go stale (context anxiety, sprints).
   Design stable interfaces (session log, leases, event log, task schema)
   and treat current-model workarounds as replaceable.

## Implications for VAS

Mapping onto [planning.md](planning.md) (tasks/traces/lessons/facts) and
[sync-design.md](sync-design.md) (leases/OCC).

### What the research validates

- **Traces as typed ReAct entries.** ReAct's core claim — externalized
  thought/action/observation improves interpretability and error recovery —
  is exactly what VAS encodes, and Anthropic's production tracing practice
  validates trace-based debugging at scale. The `reflection` trace type as
  a fourth entry is a defensible VAS extension (Reflexion's buffer is
  per-task; VAS makes reflection a first-class, queryable record).
- **Lessons/facts split.** Matches CoALA's semantic/procedural distinction
  and the Storage→Reflection→Experience survey's pipeline. The fact→lesson
  promotion rule (prove reusable, then promote) mirrors ExpeL's
  experience-pool→insight extraction and AWM's workflow induction.
- **Confidence scoring + pruning.** A reasonable local answer to the
  governance critique (Always-On survey); no literature contradicts it, but
  none validates the ±0.1 arithmetic either — keep it, label it a heuristic.
- **Queue with priorities + `blocked_by`.** Validated as the execution
  layer; the DAG lives in the dependency edges, the queue in `task next`.
  Anthropic's feature-list harness is the same design with a check field.
- **Leases + OCC + event log.** This is contract-net-style claiming with
  deterministic validation (the part LLM-MR-CNP found most valuable) on a
  blackboard substrate with an audit trail. It satisfies most of the
  Always-On axes (provenance, actionability, recoverability via the event
) and is ahead of framework practice (LangGraph checkpointers are
  thread-scoped; CrewAI has no concurrency control at all). The
  `needs_review`-on-conflict policy matches the "no silent overwrite"
  principle in Anthropic's rainbow-deployment and session-log reasoning.
- **S4 starvation detection.** The Always-On finding (accumulation
  outruns governance) validates making "reflections not written" a
  monitored pathology rather than a hope.

### What the research challenges — proposed changes

1. **No replanning policy.** planning.md defines statuses but no rule for
   *when* a task's plan is re-derived, by whom, or with what budget.
   ToolMaze and the budgeted-replanning paper show replanning is a distinct
   failure surface; COS shows the healthy pattern (diagnose from traces →
   minimal, recorded plan change). **Propose**: an explicit `replan` trace
   type or event, triggered by (a) failed acceptance check, (b) tool/lease
   failure, (c) budget exhaustion, (d) dependency invalidation; each replan
   records old plan, evidence, new plan. Replans count against a per-task
   budget.
2. **Task granularity is unguided.** Nothing in planning.md says how big a
   task should be. The evidence says: one session/context window, one
   checkable completion condition. **Propose**: a `check` field on tasks
   (a command or criterion that returns pass/fail — Anthropic's `passes`
   pattern, CrewAI's `expected_output`+guardrail), and guidance that a task
   must be independently verifiable to be claimable; `/batch`-style
   5–30-unit decomposition as the ceiling for auto-splitting.
3. **Lesson retrieval is passive and unstructured.** "Query relevant
   lessons before starting work" relies on the agent remembering to ask,
   and `trigger` prose is weak retrieval. AWM shows the memory system
   should *inject*; ExpeL shows both rules and cases should be retrievable;
   A-MEM shows links and evolution pay off. **Propose**: `task-next` (or
   lease acquisition) returns the top-k lessons by trigger match +
   similarity, with usage feedback (the existing validate/invalidate becomes
   the injection-quality signal); add a periodic consolidation pass
   (merge duplicates, refresh links, retire stale lessons) as an S4/S3*
   function; consider executable checks (Voyager) as the highest-value
   lesson format.
4. **No acceptance/verification gate.** The single most replicated failure
   in every source is "agent declares done, work isn't done"; every
   production system answered it with an external check or evaluator, and
   Cognition/Anthropic both show clean-context separation beats
   self-review. planning.md's S3* audit is a diff-vs-criteria check but has
   no *evidence* requirement. **Propose**: completion requires check
   evidence (command + output) recorded as a trace; an optional
   clean-context reviewer pass (a subagent or second agent that never saw
   the implementation context) before `completed`; MAST-style failure
   labels on `failed`/`needs_review` records so the org can classify its
   own failures.
5. **Agent identity is session-scoped.** Lease `owner` = "MCP session /
   CLI user" cannot support cross-session audit, per-agent budgets, or
   capability scoping. The identity literature (OIDC-A, agent-identity
   evals, `agent://`) and Always-On's authority/provenance axes point the
   same way. **Propose**: a persistent agent registry (stable id, role,
   tool/permission scope); leases key on agent id, event log records
   agent id + session id; budgets attach to agent id.
6. **No budgets.** Nothing bounds a task's turns/tokens/cost. Claude Code,
   OpenHands Enterprise, and Anthropic's effort-scaling rules all ship
   caps; ToolMaze says budget the replanning too. **Propose**: per-task
   `max_turns`/`max_cost` with lease heartbeat checking them; exhaustion
   triggers the replan policy (item 1) or `blocked`, never silent stall.
7. **Multi-agent topology is implicitly "one pool, claim anything".**
   The research supports keeping that for *writes* (Cognition: writes
   single-threaded; VAS leases already serialize), but says delegation
   quality dominates: subtask descriptions need objective, output format,
   tool guidance, boundaries, and effort scaling (Anthropic's lessons).
   **Propose**: when a task is split into sub-issues, the parent must carry
   a delegation brief per child (the four fields + effort budget); VAS can
   optionally add read-only specialist roles (reviewer, researcher) that
   claim *no* write lease — intelligence without action, per Cognition 2026.
8. **Context-rot hygiene for the org's own artifacts.** Injecting the full
   lesson store or full trace history into an agent's context is
   counterproductive (Chroma; Anthropic's attention budget). **Propose**:
   lesson injection is top-k with token caps; traces are summarized for
   cross-task consumption (the reflection trace is exactly this); the
   GitHub projection stays a summary view, with the event log as the
   interrogation substrate (Managed Agents' `getEvents()` pattern).

### What is missing entirely (candidates for new design)

- **Session-handoff artifact spec.** Anthropic's harness shows the
  highest-leverage structure for cross-session work: progress file +
  feature list + git state read at session start, written at session end.
  VAS's Markdown export/import is close; formalize a *handoff record*
  (state summary, open checks, next action, decisions made) as a first-class
  export so a fresh agent session can resume cold — this is the "new
  engineer arriving with no memory of the last shift" problem, solved.
- **Human decision points beyond conflicts.** The literature places humans
  at: spec approval (interview→SPEC.md), pre-irreversible-action gates,
  completion sign-off, and conflict resolution. VAS has the last; add
  explicit approval gates for task *creation/promotion* (S5 policy: what
  kinds of work are acceptable — already the engineer's job per design.md,
  but not modeled) and for lesson promotion to org memory.
- **Failure taxonomy.** MAST's three clusters (design, misalignment,
  verification) give VAS a ready-made vocabulary for labeling `needs_review`
  and `failed` events and for the S3* audit; topology-conditioned diagnosis
  suggests recording *which* coordination structure was active when a
  failure occurred.
- **Forgetting/rollback.** The Always-On lifecycle includes forgetting and
  rollback; VAS has pruning but no rollback of a lesson that poisoned
  later work (the memory-security survey's propagation concern). An
  `invalidate` that also retracts downstream applications would close the
  loop.
- **Blackboard control.** Hearsay-II's lesson: control can be *suggested by
  the board* (what's ready, what's stale, what's contended) rather than
  fully pre-planned. VAS's `task ready`/`task next` already does a weak
  version; the TUI could surface board-state pathologies (S2 overload, S4
  starvation) as first-class views — consistent with design.md's
  pathology-detection stance.

### Where VAS is ahead of the literature

Worth saying plainly, because the parent agent should not "fix" these:
deterministic claiming with deterministic validation (contract-net shape),
OCC across a human/agent boundary with no-silent-overwrite, an append-only
audit log as the recovery substrate, and pathology detection as a product
feature. The 2026 governance literature (Always-On, memory security)
arrived at these as *open problems*; VAS can cite the literature as
convergent validation rather than changing course.

## Sources

| # | Source | URL | Access / notes |
| --- | --- | --- | --- |
| 1 | Anthropic, "Building effective agents" (Dec 2024, updated) | <https://www.anthropic.com/engineering/building-effective-agents> | Read in full |
| 2 | Anthropic, "How we built our multi-agent research system" (Jun 2025) | <https://www.anthropic.com/engineering/multi-agent-research-system> | Read in full |
| 3 | Anthropic, "Effective context engineering for AI agents" (Sep 2025) | <https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents> | Read in full |
| 4 | Anthropic, "Effective harnesses for long-running agents" (Nov 2025) | <https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents> | Read in full |
| 5 | Anthropic, "Harness design for long-running application development" (Mar 2026) | <https://www.anthropic.com/engineering/harness-design-long-running-apps> | Read in full |
| 6 | Anthropic, "Scaling Managed Agents with stable interfaces" (Apr 2026) | <https://www.anthropic.com/engineering/managed-agents> | Read in full |
| 7 | Cognition, "Don't Build Multi-Agents" (Walden Yan, Jun 2025) | <https://cognition.ai/blog/dont-build-multi-agents> | Read in full |
| 8 | Cognition, "Multi-Agents: What's Actually Working" (Walden Yan, Apr 2026) | <https://cognition.ai/blog/multi-agents-working> | Read in full |
| 9 | Cognition, "How Cognition Uses Devin to Build Devin" (Feb 2026) | <https://cognition.ai/blog/how-cognition-uses-devin-to-build-devin> | Read in full |
| 10 | OpenAI, "A practical guide to building agents" | <https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf> | PDF read (extracted text) |
| 11 | OpenAI Agents SDK docs (orchestration, handoffs, guardrails, sessions) | <https://openai.github.io/openai-agents-python/> ; <https://openai.github.io/openai-agents-python/multi_agent/> | Read in full |
| 12 | Claude Code best practices docs | <https://code.claude.com/docs/en/best-practices> | Read in full |
| 13 | Claude Code subagents docs | <https://code.claude.com/docs/en/sub-agents> | Read in full |
| 14 | LangGraph persistence docs | <https://docs.langchain.com/oss/python/langgraph/persistence> | Read in full |
| 15 | CrewAI tasks docs | <https://docs.crewai.com/concepts/tasks> | Read in full |
| 16 | OpenHands docs (product overview) | <https://docs.openhands.dev/> | Read in full |
| 17 | Chroma, "Context Rot" technical report (Jul 2025) | <https://research.trychroma.com/context-rot> | Read in full |
| 18 | Yao et al., ReAct | <https://arxiv.org/abs/2210.03629> | Abstract read |
| 19 | Shinn et al., Reflexion | <https://arxiv.org/abs/2303.11366> | Abstract read |
| 20 | Wang et al., Plan-and-Solve | <https://arxiv.org/abs/2305.04091> | Abstract read |
| 21 | Yao et al., Tree of Thoughts | <https://arxiv.org/abs/2305.10601> | Abstract read |
| 22 | Besta et al., Graph of Thoughts | <https://arxiv.org/abs/2308.09687> | Abstract read |
| 23 | Kim et al., LLM Compiler | <https://arxiv.org/abs/2312.04511> | Abstract read |
| 24 | Hu, Lu & Clune, ADAS | <https://arxiv.org/abs/2408.08435> | Abstract read |
| 25 | Xi et al., Rise and Potential of LLM-Based Agents | <https://arxiv.org/abs/2309.07864> | Abstract read |
| 26 | Huang et al., Understanding the planning of LLM agents | <https://arxiv.org/abs/2402.02716> | Abstract read |
| 27 | Yu et al., A Survey on Agent Workflow | <https://arxiv.org/abs/2508.01186> | Abstract read |
| 28 | Sumers et al., CoALA | <https://arxiv.org/abs/2309.02427> | Abstract read; memory taxonomy is the paper's stated framework |
| 29 | Park et al., Generative Agents | <https://arxiv.org/abs/2304.03442> | Abstract read |
| 30 | Wang et al., Voyager | <https://arxiv.org/abs/2305.16291> | Abstract read |
| 31 | Zhao et al., ExpeL | <https://arxiv.org/abs/2308.10144> | Abstract read |
| 32 | Wang et al., Agent Workflow Memory | <https://arxiv.org/abs/2409.07429> | Abstract read |
| 33 | Packer et al., MemGPT | <https://arxiv.org/abs/2310.08560> | Abstract read |
| 34 | Xu et al., A-MEM | <https://arxiv.org/abs/2502.12110> | Abstract read |
| 35 | Chhikara et al., Mem0 | <https://arxiv.org/abs/2504.19413> | Abstract read |
| 36 | Li et al., MemOS | <https://arxiv.org/abs/2505.22101> | Abstract read |
| 37 | Zhang et al., Survey on Memory Mechanism of LLM Agents | <https://arxiv.org/abs/2404.13501> | Abstract read |
| 38 | Luo et al., From Storage to Experience | <https://arxiv.org/abs/2605.06716> | Abstract read |
| 39 | Huang et al., Agent Memory in the Second Half | <https://arxiv.org/abs/2602.06052> | Abstract read |
| 40 | Jiang et al., Adaptation of Agentic AI | <https://arxiv.org/abs/2512.16301> | Abstract read |
| 41 | Ding et al., Always-On Agents: Persistent Memory, State, and Governance | <https://arxiv.org/abs/2606.30306> | Abstract read |
| 42 | Survey on Long-Term Memory Security in LLM Agents | <https://arxiv.org/abs/2604.16548> | Abstract read |
| 43 | Yang et al., SWE-agent | <https://arxiv.org/abs/2405.15793> | Abstract read |
| 44 | Wang et al., OpenHands | <https://arxiv.org/abs/2407.16741> | Abstract read |
| 45 | Wu et al., AutoGen | <https://arxiv.org/abs/2308.08155> | Abstract read |
| 46 | Hong et al., MetaGPT | <https://arxiv.org/abs/2308.00352> | Abstract read |
| 47 | Qiao et al., TaskWeaver | <https://arxiv.org/abs/2311.17541> | Abstract read |
| 48 | Cemri et al., Why Do Multi-Agent LLM Systems Fail? (MAST) | <https://arxiv.org/abs/2503.13657> | Abstract read |
| 49 | Liu et al., Topology-Conditioned Diagnosis of MAS Failures | <https://arxiv.org/abs/2610.10126> | Abstract read |
| 50 | Zhu et al., ToolMaze (replanning under tool failure) | <https://arxiv.org/abs/2606.05806> | Abstract read |
| 51 | Budgeted Replanning for Embodied Agents | <https://arxiv.org/abs/2608.01428> | Abstract read |
| 52 | Hu et al., Code as Orchestration (COS) | <https://arxiv.org/abs/2612.03504> | Abstract read |
| 53 | SpaDAG: Checkable Task Graphs | <https://arxiv.org/abs/2612.09018> | Abstract read |
| 54 | AuditCoder: Responsibility-Preserving Task Graphs | <https://arxiv.org/abs/2607.29529> | Abstract read |
| 55 | Lajili et al., LLM-Assisted Contract Net Negotiation | <https://arxiv.org/abs/2608.12371> | Abstract read |
| 56 | Derouiche et al., Agentic AI Frameworks (CNP/A2A/ANP/Agora) | <https://arxiv.org/abs/2508.10146> | Abstract read |
| 57 | Perrier et al., Agent Identity Evals | <https://arxiv.org/abs/2507.17257> | Abstract read |
| 58 | OIDC-A: OpenID Connect for Agents | <https://arxiv.org/abs/2509.25974> | Abstract read |
| 59 | Agent Identity URI Scheme | <https://arxiv.org/abs/2601.14567> | Abstract read |
| 60 | Erman, Hayes-Roth, Lesser & Reddy, Hearsay-II (blackboard), *CACM* 12(2) 1980 | <https://dl.acm.org/doi/10.1145/356810.356816> | Free access on ACM DL; not read in full — blackboard description relies on the abstract and the paper's well-established model |
| 61 | Smith, "A Contract Net Protocol for Distributed Problem Solving", *IEEE Trans. Computers* C-29(12), 1980 | <https://ieeexplore.ieee.org/document/4309215> | **Paywalled; not read.** Cited for the classical definition only; modern LLM treatment via source 55 |

Note on rigor: for arXiv items marked "abstract read", claims in this doc
are limited to what the abstract states plus the paper's own framing; no
content has been attributed to any paper from memory of secondary sources.
Sources 60–61 are classical and were not directly readable; the blackboard
and contract-net descriptions above are corroborated by accessible modern
sources (55, 56) and should be re-verified against the originals if they
become load-bearing.
