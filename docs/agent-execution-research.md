---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Agent Execution Research

Round-3 research for the viable-agent-system (VAS) project, following
[LLM Planning Research](llm-planning-research.md) (round 1) and [Agent Task
Models Research](agent-task-models-research.md) (round 2). Rounds 1–2 covered
*what work is* — representations, decomposition, ingest formats, status
reporting. This round covers *how work gets done*: the execution layer. The
maintainer's framing drives the scope: VAS is ultimately an execution system,
and the loop is (1) plan/designate tasks, (2) sub-agents execute, (3) review
execution against the plan plus objective quality instruments. This document
researches step (2) and the runtime machinery that steps (1) and (3) depend on:
runtimes and sandboxes, long-running state, parallel infrastructure,
observability, verification wired into the loop, and failure recovery.

## Method

Read for context (not re-researched): round-1 and round-2 docs, `AGENTS.md`,
`docs/design.md`, `docs/technical-architecture.md`.

Primary sources fetched in full in December 2026:

- e2b infrastructure architecture document (repo `e2b-dev/runtime`,
  `docs/ARCHITECTURE.md`, current as of Dec 2026) — the most detailed public
  writeup of an agent-sandbox control plane.
- OpenAI Codex sandboxing docs (`learn.chatgpt.com/docs/sandboxing`).
- Devin environment docs (`docs.devin.ai/onboard-devin/environment`).
- OpenHands Software Agent SDK paper, abstract only (arXiv 2511.03690,
  submitted Nov 2025, v2 Apr 2026, MLSys 2026); full PDF not read.
- Claude Agent SDK overview (`code.claude.com/docs/en/agent-sdk/overview`).
- Addy Osmani, "Agentic Code Quality" (Aug 2026; note: sponsored by Sonar).
- Developers Digest, "Durable AI Agent Frameworks Compared" (Oct 2026),
  including the author's own crash-test ledger against LangGraph 1.2.14.
- LangChain, "Context Management for Deep Agents" (Jan 2026).

Plus ~15 searches (SearXNG) over 2025–2026 sources for GitHub Agent HQ,
sandbox comparisons, worktree isolation, Copilot coding-agent runtime, and
agent observability. **Inaccessible or thin:** Conductor and factory.ai primary
docs remain thin (round 2 already noted this; no improvement found); AgentOps,
Modal, and Daytona were characterized only via comparison articles, not their
own docs; the OpenHands SDK paper body was not read (abstract only); no
first-party documentation was found for how Codex Cloud containers are
internally orchestrated (only "fresh container per task at repo HEAD" level
descriptions). Where a claim rests on a secondary comparison article rather
than vendor docs, it is marked as such.

## 1. Agent runtimes and harnesses

### The loop underneath

Every production harness converges on the same inner loop: the model emits a
tool call, the *runtime* (not the model) executes it in a constrained
environment, the result is appended to context, and the model decides the next
action. What differs is where the runtime runs, what it isolates, and how much
of the loop is deterministic code outside the model's influence.

Claude Code's loop is documented as gather context → act → verify results →
repeat, with the same loop shipped as a library in the Agent SDK
(<https://code.claude.com/docs/en/agent-sdk/overview>). The SDK's distinguishing
feature is **hooks**: user code that runs at lifecycle points (PreToolUse,
PostToolUse, UserPromptSubmit, Stop, SubagentStop, SessionStart, PreCompact)
and can *block* an action before it executes or mutate what the model sees
afterwards (<https://code.claude.com/docs/en/hooks-guide>). The enforcement is
deterministic and lives outside the model: a hook fires "even before any commit
exists, and no flag the agent adds to a command, e.g. `--no-verify`, turns it
off" (<https://specstory.com/learning/ci-cd/agent-hooks>, Nov 2026). Claude
Code also ships **sessions** (resume or fork later), **subagents** with
restricted tool sets and isolated context windows, and — per round 2 — an
experimental `isolation: worktree` setting that gives each agent its own git
worktree.

OpenAI Codex splits local and cloud execution. Locally, "the sandbox applies to
spawned commands, not just to built-in file operations": `git`, package
managers, and test runners all inherit the boundary
(<https://learn.chatgpt.com/docs/sandboxing>). Enforcement is platform-native:
Seatbelt on macOS, `bubblewrap` (with Landlock/seccomp per secondary sources)
on Linux/WSL2, the native Windows sandbox on Windows. Three sandbox modes —
`read-only`, `workspace-write` (default: writes confined to the workspace),
`danger-full-access` — are crossed by an approval policy (`on-request` /
`never`). Notably, Codex now offers `approvals_reviewer = auto_review`:
eligible approval prompts are routed to a *reviewer agent* instead of a human
(<https://learn.chatgpt.com/docs/sandboxing/auto-review>). In the cloud, each
task gets its own containerized workspace seeded with the repository at current
HEAD, with network policy declared in the published environment (round 2); a
"fresh cloud container per task" description appears in secondary writeups
(<https://boringbot.substack.com/p/ai-agent-harnesses-explained-architecture>,
May 2026) but no first-party architecture doc was found.

OpenHands is the most explicit about the runtime as an architecture. The SDK
paper describes a "stateless Agent that emits Actions, a Conversation that runs
the loop and stores an append-only EventLog, a Workspace" — with local-to-remote
execution portability, REST/WebSocket services, native sandboxed execution,
lifecycle control, and built-in security analysis
(<https://arxiv.org/abs/2511.03690>; deep-dive characterization via
<https://dev.to/truongpx396/openhands-deep-dive-build-your-own-guide-1al0>,
Apr 2026). Each session runs in an isolated Docker sandbox; the paper reports
that the V1 redesign "substantially reduces system-attributable failures over V0
with negligible event-sourcing overhead."

Devin's runtime is a **Linux VM per environment**, and its key mechanism is the
**snapshot**: "a frozen, bootable image of the environment… Every session boots
a fresh copy of the snapshot. Every session starts from the same clean state.
Session changes don't persist back to the snapshot"
(<https://docs.devin.ai/onboard-devin/environment>). Configuration (repos,
tools, dependencies, secrets as env vars) is declarative YAML ("blueprints"),
version-controlled and auto-rebuilt into a new snapshot when it changes. This
is environment-as-artifact: the same idea as Codex's published environments and
Cursor's saved snapshots (round 2), but the boot-from-frozen-image framing makes
the state model explicit.

GitHub's Copilot coding agent runs each session in "its own ephemeral
development environment, either in a cloud sandbox or on GitHub Actions"
(<https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/troubleshoot-cloud-agent>),
with organization-controlled firewall/allowlist configuration for the runner
(<https://docs.github.com/copilot/how-tos/use-copilot-agents/coding-agent/customize-the-agent-environment>).
So the execution substrate is literally the CI substrate — one reason session
logs, checks, and commits all live in GitHub's audit surface.

### Sandboxing substrates: what each isolates, and at what cost

| Substrate | Isolates | Mechanism | Startup / latency (reported) | Notes |
| --- | --- | --- | --- | --- |
| Docker (runc) | process/filesystem/network via namespaces + cgroups | shared host kernel | ~100ms class (containers) | what OpenHands and most self-hosted setups use; kernel escape = host escape |
| gVisor | syscalls | user-space kernel intercepting syscall interface | ~2–3s reported for some platforms (Beam) | "broad compatibility without hardware virtualization" (<https://controlplane.com/blog/post/self-hosted-ai-agent-sandboxes>, Nov 2026); I/O overhead vs raw containers |
| Firecracker microVM | whole guest kernel | KVM-based VMM, minimal device model | ~125ms-class cold boot is the AWS lore; snapshot-resume changes the math (below) | what e2b, AWS Lambda use; separate kernel per sandbox |
| e2b (Firecracker + snapshots) | whole guest | **resumes pre-booted VM snapshots** instead of cold booting | "< 200 ms same region" (<https://www.qovery.com/blog/best-ephemeral-code-execution-environments-ai-agents>, Sep 2026) | memory pages lazy-loaded on page-fault (userfaultfd); rootfs is a copy-on-write overlay so "only touched data is ever fetched" (<https://github.com/e2b-dev/runtime/blob/main/docs/ARCHITECTURE.md>) |
| Daytona | container (Kata optional) | — | ~90ms (<https://grigio.org/ai-agent-sandbox-technologies-a-complete-2026-comparison/>, Jul 2026) | numbers from comparison article, not measured here |
| Cloudflare (containers/microVM) | — | — | 2–3s (same comparison) | |

The e2b architecture doc is the standout primary source for how a sandbox
*platform* is built, and its design choices map directly onto VAS concerns:

- **"A sandbox is a resumed snapshot."** Templates are pre-booted VM snapshots
  (memory + disk + VM state) in object storage; creating a sandbox means
  restoring one. Pause/checkpoint/resume are first-class operations, and
  sandboxes can be forked (a fork "inherits [workload identity] from the
  original's snapshot as a resume does, but runs under its own sandbox ID and a
  fresh execution ID").
- **Control plane / data plane split.** The API decides *where* a sandbox runs
  and tracks *that* it runs (Postgres for durable entities, Redis for running
  state); a per-node orchestrator owns *how* it runs. "Sandbox traffic never
  passes through the API."
- **Placement is a queue with backpressure.** Best-of-K node selection scored
  on CPU and hugepage-pool load; refused creates get full-jitter exponential
  backoff; memory-refusal flags make a node refuse admission *before* starting
  work when it cannot back the guest memory.
- **Update callbacks are serialized per sandbox** in the orchestrator, and
  teardown waits for admitted callbacks — a concrete per-resource write
  serialization mechanism (relevant to §3).

Cost/latency summary from the comparison literature: container isolation is
cheapest and fastest but shares the kernel; gVisor buys syscall-level isolation
at seconds-of-startup or I-OH overhead; Firecracker buys kernel isolation at
sub-second startup, and snapshot-resume (e2b) pushes *effective* startup below
container start while adding object-storage dependency. For VAS's use case —
executing tasks designated from an issue tracker, not hosting arbitrary
user code — the substrate choice is mostly made for you by whichever harness
you delegate execution to; the substrate matters chiefly when VAS itself must
run checks or when self-hosting.

## 2. Long-running execution and state

### Checkpoint/resume and crash recovery

Three distinct mechanisms show up, and production systems pick per their
tolerance for re-execution (source: Developers Digest crash-test, Oct 2026,
with the author's own ledger runs):

1. **Checkpoint and re-execute** (LangGraph, Mastra workflows). State is saved
   at step boundaries; on resume the in-flight step re-runs *from its first
   line*. The author's test on LangGraph 1.2.14 with a SQLite checkpointer
   shows a crashed non-idempotent node executing twice (`charge_calls: 1 → 2`)
   while completed nodes were skipped, and code above an `interrupt()` re-running
   when a two-day-old approval arrives. LangGraph's docs are explicit that on
   resume "the runtime restarts the entire node from the beginning" and side
   effects "should (ideally) be idempotent." Durability modes matter: only
   `durability="sync"` (write checkpoint before next step) is crash-honest;
   `"exit"` "cannot recover from system failures… mid-execution."
2. **Journal and replay** (Temporal, DBOS, via Pydantic AI / OpenAI Agents SDK
   integrations). Completed activities are replayed from event history without
   re-calling; only the unfinished activity re-executes. The OpenAI Agents SDK
   Temporal integration reached GA for Python on March 23, 2026. Caveats from
   the same sources: Temporal's default retry policy (`maximum_attempts=0`)
   means *unbounded* re-execution, so provider-client retries should be turned
   off; every payload lands in event history (2MB default cap); and "every
   workflow finishes on the code version it started" (DBOS) — activity/tool
   names must not change after deploy, or in-flight runs break.
3. **Serialization at interruption points only** (OpenAI `RunState`, Mastra
   `suspend()` snapshots). A run that stops for human approval serializes its
   state to JSON/DB and resumes days later across deploys. Mastra reports a
   suspended snapshot serializing to ~1KB. But `RunState` "exists at
   interruptions, not between every tool call, so a crash mid-tool-call loses
   the turn."

Two operational findings deserve emphasis for VAS:

- **Deploys, not crashes, are the first failure practitioners hit.** A team
  running ~28 production agents on self-hosted Mastra filed issue #19056
  (Jul 7, 2026) because "every deploy silently killed in-flight runs"; the fix
  (auto re-drive of orphaned runs on boot) landed five days later — and its
  docs warn the re-drive "can reissue LLM calls (with real cost) and re-execute
  tool calls." Mastra's durable-agent recovery explicitly has **no distributed
  lease**: multiple replicas "will race to recover the same runs." This is
  precisely VAS's lease-expiry pathology, shipped as a known gap in a
  mainstream framework.
- **Durability ≠ exactly-once side effects.** DBOS's own author, on HN
  (Jan 2025): durability "guarantees the compensating steps run, not that
  external calls happen once." The universal fix is an idempotency key derived
  from something stable across retries (thread/run ID + step), passed through
  to the effect (e.g. Stripe's idempotency keys).

Product runtimes handle the same problem with heavier machinery: Copilot
sessions "persist in GitHub-hosted infrastructure and resume across clients"
(app → mobile → web → CLI `/resume`; round 2); OpenHands conversations can be
paused/resumed without losing state and have a Stuck Detector for timeouts
(round 2); Devin's Dynamic Workflows "resume a run where it stopped" (round 2);
e2b's platform-level answer is the pause/resume/checkpoint API plus a
`expire_paused_sandboxes` sweeper that re-checks claims before acting — "it
never kills: it takes the sandbox's kill claim only while no run of it is in the
store or resuming" — an almost exact template for lease expiry with fencing
(§Implications).

### Context management during long runs

The runtime-level answer is to treat context as a budgeted resource and push
detail to durable storage:

- **Anthropic's harness** (round 1) hands off between sessions through files —
  `claude-progress.txt`, `feature_list.json`, git history — and its compaction
  "distills the contents of a context window into a high-fidelity summary"
  (<https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools>,
  Mar 2026). Claude Code exposes compaction as a lifecycle event (PreCompact
  hook), so user code can run before the history is compressed.
- **Deep Agents** (LangChain, Jan 2026) implements a three-tier scheme with
  concrete thresholds: tool responses over **20,000 tokens** are offloaded to
  the filesystem and replaced with a path + 10-line preview; when context
  crosses **85% of the window**, older write/edit tool inputs are replaced with
  pointers to disk; only when offloading stops helping does **summarization**
  run, producing a structured summary (session intent, artifacts created, next
  steps) *while writing the complete original conversation to the filesystem
  as canonical record*
  (<https://www.langchain.com/blog/context-management-for-deepagents>). Their
  evals are the interesting part for VAS: needle-in-the-haystack tests that a
  fact summarized away can be recovered by filesystem search, and **goal-drift
  monitoring** because "the most insidious failure mode is an agent that loses
  track of the user's intent after summarization… or mistakenly declare the
  task complete."
- **Sub-agent isolation** is the structural answer: each subagent gets a fresh
  context window and returns only a synthesis (Anthropic's multi-agent research
  system, round 1; Claude Code subagents; Codex subagents). Context isolation
  converts one long fragile run into many short checkable ones.

The synthesis across sources: **the conversation is not the state; the event
log and the filesystem are the state.** Compaction is lossy by design and only
safe when the lossy summary is backed by a recoverable canonical record.

## 3. Parallel execution infrastructure

### How many agents, on what

- **GitHub as the multi-agent control plane.** Agent HQ / "mission control"
  (announced Oct 28, 2025) aggregates coding agents from Anthropic, OpenAI,
  Google, Cognition, and others behind one dashboard, with the agents panel and
  issue assignment as the dispatch surface
  (<https://blog.github.com/news-insights/company-news/welcome-home-agents/>).
  Copilot sessions themselves execute as **GitHub Actions jobs** on ephemeral
  runners — meaning GitHub's existing concurrency limits, runner pools, and
  audit logs become the parallel-execution infrastructure. Third-party runner
  vendors (Blacksmith: drop-in Actions runners on bare-metal CPUs with
  co-located caches, per-minute billing, <https://faun.dev/toolbox/blacksmith/>;
  WarpBuild BYOC runners) compete on exactly this layer, which is evidence that
  "agent runner capacity" is now a distinct market.
- **Per-task isolation is the universal pattern.** Codex: one container per
  task at repo HEAD. Copilot: one ephemeral environment per session. Devin: one
  VM booted from snapshot per session. e2b: one microVM per sandbox with
  best-of-K placement and admission control. Nobody runs two agents in one
  writable workspace.
- **Git worktrees are the dominant local isolation primitive.** "Without
  worktrees, two agents overwrite each other's files and fight over
  `.git/index.lock`. With worktrees, those races disappear"
  (<https://flaviocopes.com/parallel-agent-conflicts/>, Dec 2026); worktrees
  "have emerged as the dominant isolation primitive"
  (<https://zylos.ai/research/2026-02-22-git-worktree-parallel-ai-development/>,
  Feb 2026). Claude Code ships `isolation: worktree`; Codex documents git
  worktrees as an environment mode. The known residual problem is *semantic*
  conflict: worktrees prevent `index.lock` races and file clobbering, but three
  branches that each pass checks independently can still conflict or duplicate
  each other at merge time — the merge/PR step is where serialization
  re-enters.

### Enforcing "writes serialize, reads parallelize"

Round 1 found this as an economic fact of agent work on a shared repo. The
execution infrastructure enforces it at four levels:

| Level | Mechanism | Who does it |
| --- | --- | --- |
| Filesystem | git worktree / branch per agent; `index.lock` contention eliminated | Claude Code, Codex, Conductor-style local orchestrators |
| Process | one sandbox/VM/container per agent; per-resource callback serialization | e2b orchestrator ("update callbacks are serialized per sandbox"), Devin, Copilot |
| Queue | admission control with backoff and capacity refusal; runner concurrency limits | e2b placement (best-of-K, jittered backoff, ResourceExhausted retry), GitHub Actions concurrency groups |
| Merge | PR + required checks + merge queue; last-writer-wins resolved by CI on the *merged* result | every PR-based product (Copilot, Codex cloud, Devin, OpenHands issue-to-PR) |

The consistent design: **parallelize aggressively at execution time, serialize
at integration time, and make the serialization point a machine-checked gate**
(CI on the merged result), not a human. No production system found implements
optimistic locking *inside* the writable workspace; they all avoid the problem
by giving each writer its own copy and converging through review.

## 4. Execution observability

What gets recorded, where, and how a human debugs a failed run:

- **OpenHands** is the clearest model: a typed, **append-only event stream** per
  conversation — every action and observation is an event, searchable and
  countable via API, exportable as a trajectory (zip), with OpenTelemetry
  tracing on top (round 2; SDK paper). The event log is simultaneously the
  observability surface, the resume mechanism (event sourcing — the paper
  measures "negligible event-sourcing overhead"), and the audit record.
- **Copilot coding agent** links observability into the code itself: "each
  commit message includes a link back to the session logs," so from `git blame`
  or PR review you can reach the reasoning that produced the change; the agents
  panel shows per-session progress, token usage, and session length; and
  sessions are queryable after the fact in natural language ("show me sessions
  where the agent struggled or I had to correct it multiple times") — an
  organizational memory query over execution logs (round 2).
- **Anthropic managed agents** expose `getEvents()` on hosted sessions (round
  1), i.e. the same event-stream idea as a managed-API surface.
- **Devin** adds *video recordings of end-to-end tests as proof* of execution
  (round 2) — observability as evidence for the human reviewer, not just for
  debugging.
- **The tooling layer** has standardized roughly around OpenTelemetry's GenAI
  semantic conventions (spans for LLM calls, tool calls, agent runs), with
  LangSmith, Langfuse, Arize Phoenix, Braintrust, Opik, W&B Weave, Datadog, and
  AgentOps as the platforms
  (<https://montecarlo.ai/blog-agent-observability-tools>, Jul 2026;
  <https://www.cognee.ai/ai-observability-tools>, Sep 2026). Two critical
  findings from the research literature: (a) a fault-detection benchmark paper
  reports that "LLM-based autonomous agents fail in ways that existing
  observability infrastructure cannot detect. OpenTelemetry's GenAI semantic
  conventions cover LLM [calls]…" but not agent-level failure modes
  (<https://dl.acm.org/doi/abs/10.1145/3805760.3814931>); (b) AgentDebugX
  (EMNLP 2026 demo) observes that "the step where an error surfaces is
  often [far from] the step where the error [originated]" — so debugging needs
  the full trace, not the last span. Practitioner framing: "agent failures
  often hide behind HTTP 200. Application performance monitoring sees
  successful calls, while agent observability traces tool [calls and
  decisions]" (<https://www.splunk.com/en_us/blog/learn/best-agent-observability-platforms.html>,
  Sep 2026).

The debug workflow that emerges from all of this: failed run → open event
stream/trace → locate the decision point (not the error point) → replay or fork
the session from a checkpoint → re-run with steering. Every system that offers
session resume (Copilot `/resume`, OpenHands fork, Claude Code session fork,
e2b snapshot fork) is really offering *observability-driven recovery*.

## 5. Verification as an execution instrument

The strongest single statement of the 2026 position: "Software quality now
depends on the constraints you set around your agents… more and more of our
quality checks have to happen in the harness, environment, and operating system
around the agent" (Addy Osmani, Aug 2026 — note the piece is Sonar-sponsored,
but its mechanism descriptions are tool-agnostic). The load-bearing ideas:

- **Back-pressure belongs throughout the loop, not at the end.** "Ideally it
  exists throughout the loop, not as a single review at the very end of all the
  work… We don't want to wait until the end of the pipeline when our CI system
  will simply tell us that we're not allowed to deploy." When agent output
  volume exceeds verification capacity you get a queue that "moves at human
  speed"; the choices are scale verification, reduce generation rate, or lower
  the bar — a variety-limit statement (S2/S3) in disguise.
- **LLM review is not a gate.** Osmani's example: an agent-built app reviewed
  by an agent twice, "the reviews disagreed, and a re-run gave a third answer.
  You can't gate a merge on a coin flip." Deterministic instruments — unit /
  property / acceptance tests, **mutation testing**, cyclomatic complexity and
  lint metrics, architecture rules enforced by linters, security scanning —
  each with "a distinct responsibility," hold "every human and agent to one
  bar."
- **Constraints come in three temporal flavors**: before work begins (task
  contracts, sandbox boundaries, writable roots), during work (hooks, critic
  models, in-loop checks), and at the boundary (CI, merge gates, deploy
  policies).

Concrete wiring patterns found in production systems:

| Pattern | Mechanism | System |
| --- | --- | --- |
| Block-before-execute | PreToolUse hook rejects the tool call; cannot be bypassed by agent-added flags | Claude Code hooks |
| Completion gate | Stop/SubagentStop hook runs checks before the agent may declare done | Claude Code hooks |
| Self-validation in-env | agent runs tests/linters in its own environment before pushing; check results surfaced in product | Copilot coding agent, Codex cloud ("inspect changed files and check results") |
| Machine-readable progress flags | feature list JSON with `passes: false` per feature; "It is unacceptable to remove or edit tests" | Anthropic long-running harness (round 1) |
| Real-time critique | critic model evaluates actions during the run; confirmation policy + security analyzer gate actions | OpenHands (round 2) |
| Approval review by agent | sandbox-escalation prompts routed to a reviewer agent | Codex `auto_review` |
| Evidence for humans | video recordings of e2e tests; session-log links in commits | Devin; Copilot |
| Deterministic approval gates in CI | an agent cut production change reviews "from 24 hours to 12 seconds" using deterministic signoff verification | Salesforce engineering blog, Nov 2026 (<https://engineering.salesforce.com/how-an-ai-agent-cut-production-change-reviews-from-24-hours-to-12-seconds/>) |
| Quality-gate platforms | SonarQube-style gates (complexity, coverage, duplication) applied per commit to humans and agents equally | Sonar (via Osmani); <https://www.augmentcode.com/guides/quality-gates-software-development> (Aug 2026) argues gates belong "at every station of an agent-run production line, not only at the merge point" |

For making a task's `check` field machine-evaluable, the evidence supports a
narrow recipe: the check is a **command or gate definition stored with the
task** (not prose), it is **executed by the runtime outside the agent's
influence** (hook, CI job, or harness pre-condition), its result is **recorded
as an event** on the task/session, and the agent **cannot mark done without a
passing result** — the completion declaration is intercepted (Stop hook,
`passes` flag flip only by the checker, judge model with the check as evidence).
Round 1's CrewAI `expected_output` and OpenHands' goal-judge loop are the same
idea at the task-model layer; this round shows the enforcement layer that makes
them stick.

## 6. Failure recovery at execution level

- **Idempotency is the load-bearing wall.** As §2 showed, every resume
  mechanism re-executes the in-flight step; the fix is stable keys
  (run/thread-ID + step-ID) passed to side effects. For coding agents the
  analogue is: git operations keyed by branch/commit SHA, check runs keyed by
  (task, commit), PR updates idempotent per branch.
- **Retry discipline.** Unbounded retries are a real hazard: Temporal's default
  `maximum_attempts=0` re-executes model requests forever unless configured,
  and stacking framework retries on top of provider-client retries multiplies
  cost (<https://pydantic.dev/docs/ai/capabilities/durable_execution/temporal/>).
  E2B's outbox jobs show the healthy pattern: bounded attempts (100), backoff
  30s→15min cap, guard conditions re-checked on every attempt ("a team that
  exists and is not blocked fails the attempt, rather than kill a live team's
  sandboxes"), and every attempt "safe to run again."
- **Rollback of a half-applied change** is almost entirely delegated to git in
  coding-agent systems: work happens on a branch/worktree, so a half-applied
  change simply never lands on the integration branch; the PR is the unit of
  all-or-nothing. Copilot's "stop preserves pushed commits" is the same
  philosophy — partial progress is kept *off* main, recoverable, and visible.
  Where side effects leave the repo (deploys, payments), the durable-execution
  literature's answer is sagas/compensation (DBOS's author being explicit that
  durability guarantees compensating steps run, not that effects happen once).
- **"Agent declares done but isn't"** — detection mechanisms found:
  (a) *external completion criteria* — the `passes` flag in the feature list is
  flipped by check results, not by the agent's say-so (Anthropic harness);
  (b) *judge/critic models* — OpenHands' goal judge runs a "judge-driven,
  self-continuing completion loop… iterative refinement until quality
  threshold" (round 2); (c) *goal-drift evals* — Deep Agents force
  summarization mid-task and check the agent doesn't "mistakenly declare the
  task complete" (Jan 2026); (d) *evidence requirements* — Devin's test videos,
  Copilot's check results in the PR; (e) *CI as final arbiter* — the agent's
  declaration is only a PR, and required checks decide merge. The consistent
  lesson: **never let the completion declaration be the verification.** The
  declaration is a request; the instrument decides.
- **Stuck/orphan detection.** OpenHands' Stuck Detector (timeouts), e2b's
  expired-sandbox sweeper with claim re-checks, and Mastra's orphaned-run
  re-drive (post-#19056) are the three production shapes of "the agent died
  mid-task and nobody noticed." All involve a *separate* reaper process that
  reconciles claimed-but-dead work against live state — which is exactly the
  shape VAS's lease expiry needs.

## The execution loop

Synthesizing the above into one end-to-end picture, with which production
system does what:

1. **Designate.** A task exists as a durable artifact with acceptance
   criteria: a GitHub issue assigned to Copilot ("the issue *is* the
   prompt"), an OpenHands `ready-for-dev`-labeled issue, a Codex cloud task
   with a published environment, a VAS task row. The designation carries
   policy: what the agent may touch, network policy, spend limits.
2. **Lease / claim.** The task is acquired by a runtime with expiry and
   reclamation: GitHub's session model (session lives in GitHub infra, stoppable,
   resumable), e2b's sandbox record in Redis with sweeper reconciliation,
   Mastra's (missing) distributed lease as the cautionary case. The lease binds
   task → workspace → runner, and something must reap expired leases (§6).
3. **Provision workspace.** Snapshot-boot or container-create an isolated
   environment: Devin boots a fresh VM from the org snapshot; Codex seeds a
   container at repo HEAD; Copilot spins an ephemeral Actions environment with
   org firewall rules; local harnesses create a git worktree. Environment =
   artifact (blueprint / published environment / `copilot-setup-steps.yml`).
4. **Execute.** The agent runs its loop (context → tool call → observation →
   repeat) inside the sandbox, with deterministic instruments wired in: hooks
   blocking bad actions (Claude Code), a critic model (OpenHands), a reviewer
   agent for escalations (Codex auto-review), context management per §2
   (offload → evict → compact, with canonical record on disk), and an append-only
   event log recording every action/observation (OpenHands EventLog; Anthropic
   `getEvents()`; Copilot session log).
5. **Checkpoint.** State persists at step boundaries or on events: LangGraph
   super-step snapshots, Mastra workflow snapshots, e2b pause/checkpoint
   (snapshot-resume), session resume/fork everywhere. The checkpoint is what
   makes crash recovery, two-day approvals, and observability-driven replay
   possible.
6. **Verify.** In-loop: tests/linters the agent runs itself in-env (Copilot,
   Codex), gate hooks on Stop (Claude Code), goal judge (OpenHands). At the
   boundary: CI on the branch/PR with required checks; quality-gate platform
   (Sonar-style) holding agent and human output to one bar. The `check`
   contract is machine-evaluable and executed outside the agent.
7. **Complete or fail.** Success = PR opened/updated with check results and
   session-log links; the task's completion flag flips from the *checker's*
   result, not the agent's declaration. Failure paths: stuck detector fires →
   human "Needs you" queue (Devin) or steering message (Copilot mid-session
   steering, applied after the current tool call); lease expires → sweeper
   reclaims, work resumes from last checkpoint with idempotency keys;
   verification fails → loop back to step 4 with the failure as evidence
   (replan-minimally, per round 1), or escalate to a human with the trace.

## Implications for VAS

VAS is a coordination layer over other people's execution substrates (it will
not boot VMs), but the execution research changes several concrete design
expectations:

- **Leases need the reaper pattern, with fencing.** The production consensus
  (§2, §6) is: leases expire, a *separate* sweeper reconciles expired leases
  against live state, and reclamation re-checks claims before acting (e2b's
  "takes the kill claim only while no run of it is in the store or resuming").
  Mastra's missing distributed lease — replicas racing to recover the same runs
  — is the failure mode VAS must not ship. Concretely: lease = (task, holder,
  expiry, monotonic fencing token); reclaim only if the token still matches;
  re-driving a dead task's work must be idempotent because the dead worker may
  have half-finished a side effect. VAS's SQLite store is well-suited: the
  sweeper is a periodic job re-reading live state, exactly e2b's
  `expire_paused_sandboxes` shape.
- **The event log is the execution system's spine.** OpenHands proves one
  append-only typed event stream can serve observability, resume (event
  sourcing with "negligible overhead"), and audit simultaneously. VAS's issue
  comments / event log should be typed and append-only per this pattern
  (round 1 already pointed this way for context; the execution evidence says
  it is also the *recovery* mechanism). The Copilot commit→session-log link is
  the template for traceability: every artifact an agent produces should carry
  a pointer back to the events that produced it.
- **Handoff artifacts must outlive context.** Compaction is lossy by design and
  goal drift after summarization is a named failure mode (§2). VAS handoff
  artifacts (plan, progress notes, check results) must be files/rows that a
  fresh session re-reads at start — the Anthropic harness pattern — and the
  event log must retain the canonical record even when the working context is
  summarized.
- **The `check` field should be a command, enforced outside the agent.** §5's
  recipe: store the check as a machine-evaluable gate with the task; execute it
  in the runtime/CI, not by agent self-report; record the result as an event;
  make completion conditional on the result. This is VAS's cheapest large
  lever: it converts step (3) review from reading code into reading gate
  outcomes, which is the only way review scales to parallel agents (Osmani's
  back-pressure argument; the Salesforce 24h→12s deterministic-gate result).
- **Parallelism policy: isolate writes, serialize at merge.** VAS's S2
  coordination should follow §3: one workspace (branch/worktree/sandbox) per
  in-flight task, admission control with explicit capacity limits (this is
  requisite variety made operational — the concurrency cap *is* the S2
  overload pathology check), and the PR/merge point as the serialization gate
  where CI on the merged result decides. Round 1's "writes serialize, reads
  parallelize" is enforced structurally, not by locking inside a workspace.
- **VSM mapping.** The execution layer is S1 proper: the doing happens in
  isolated workspaces under deterministic constraints, and S5 policy reaches
  S1 as environment configuration (blueprints, sandbox modes, network policy,
  spend limits) rather than as instructions the agent may argue with. S3's
  control is the admission/verification machinery (leases, capacity, quality
  gates); S3* audit is the event log plus gate outcomes plus the Copilot-style
  traceability links — auditability falls out of the execution design rather
  than being a separate inspection step. The review/audit step (maintainer's
  step 3) should consume *instrument results and traces*, with human attention
  reserved for exceptions — "downstream humans should only be pulled in when
  the automated guardrails for constraints break" (Osmani).
- **What VAS should not build.** Sandboxes, VM orchestration, snapshot
  infrastructure, and durable-execution engines all exist as commodity layers
  (e2b, Actions runners, Temporal/DBOS, harness-native sessions). VAS's
  differentiators are the task/lease/event-log/verification-contract layer —
  the coordination membrane between S1 workers and the rest of the VSM.

## Sources

All accessed December 2026 unless noted. "Fetched" = full page read;
"search" = characterized from search results/snippets only.

| Source | Date | Access | Used for |
| --- | --- | --- | --- |
| <https://github.com/e2b-dev/runtime/blob/main/docs/ARCHITECTURE.md> | current Dec 2026 | fetched | sandbox platform architecture: snapshot-resume, control/data plane, placement backpressure, per-sandbox serialization, outbox idempotency, expiry sweeper |
| <https://learn.chatgpt.com/docs/sandboxing> (+ `/sandboxing/auto-review`) | 2026 | fetched | Codex local sandboxing (Seatbelt/bubblewrap/Windows), sandbox modes, approval policies, auto_review |
| <https://docs.devin.ai/onboard-devin/environment> | 2026 | fetched | Devin VM + snapshot session model, blueprints, secrets |
| <https://arxiv.org/abs/2511.03690> (OpenHands SDK) | Nov 2025 / v2 Apr 2026 | fetched (abstract) | event-sourced runtime, sandboxed execution portability, V1 failure reduction |
| <https://code.claude.com/docs/en/agent-sdk/overview> (+ `/hooks-guide`) | 2026 | fetched | Claude Code loop as library; hooks; sessions; subagents; managed agents (hosted/self-hosted sandboxes) |
| <https://addyo.substack.com/p/agentic-code-quality> (Osmani) | Aug 2026 | fetched | constraints-as-quality-gates; back-pressure; LLM-review-instability; scaling verification (note: Sonar-sponsored) |
| <https://www.developersdigest.tech/blog/durable-ai-agent-frameworks-compared-2026> | Oct 2026 | fetched | checkpoint-vs-replay mechanisms; LangGraph crash ledger; Mastra #19056; Temporal/DBOS/Vercel details; idempotency-key practice |
| <https://www.langchain.com/blog/context-management-for-deepagents> | Jan 2026 | fetched | offload/evict/summarize thresholds; canonical record on filesystem; goal-drift evals |
| <https://platform.claude.com/cookbook/tool-use-context-engineering-context-engineering-tools> | Mar 2026 | search | compaction definition |
| <https://blog.github.com/news-insights/company-news/welcome-home-agents/> (Agent HQ) | Oct 28 2025 | search | multi-vendor agent mission control |
| <https://docs.github.com/copilot/how-tos/use-copilot-agents/cloud-agent/troubleshoot-cloud-agent> and `.../customize-the-agent-environment` | 2026 | search | Copilot ephemeral env on Actions/cloud sandbox; network controls |
| <https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/manage-and-track-agents> | 2026 | search (round 2) | agents panel; session logs |
| <https://flaviocopes.com/parallel-agent-conflicts/> | Dec 2026 | search | worktree isolation mechanics; `.git/index.lock` contention |
| <https://zylos.ai/research/2026-02-22-git-worktree-parallel-ai-development/> | Feb 2026 | search | worktrees as dominant isolation primitive |
| <https://faun.dev/toolbox/blacksmith/> | 2026 | search | Blacksmith runner model |
| <https://controlplane.com/blog/post/self-hosted-ai-agent-sandboxes> | Nov 2026 | search | gVisor vs microVM selection guidance |
| <https://grigio.org/ai-agent-sandbox-technologies-a-complete-2026-comparison/> | Jul 2026 | search | startup-latency comparison numbers (Daytona ~90ms, Cloudflare 2–3s, Vercel sub-second, Beam 2–3s) |
| <https://www.qovery.com/blog/best-ephemeral-code-execution-environments-ai-agents> | Sep 2026 | search | e2b <200ms same-region figure |
| <https://boringbot.substack.com/p/ai-agent-harnesses-explained-architecture> | May 2026 | search | Codex cloud "fresh container per task at HEAD" (secondary) |
| <https://dl.acm.org/doi/abs/10.1145/3805760.3814931> | 2026 | search | OTel GenAI conventions insufficient for agent-failure detection |
| <https://aclanthology.org/2026.emnlp-demos.52.pdf> (AgentDebugX) | Oct 2026 | search | error-surface-vs-error-origin debugging problem |
| <https://www.splunk.com/en_us/blog/learn/best-agent-observability-platforms.html> | Sep 2026 | search | "failures hide behind HTTP 200" |
| <https://montecarlo.ai/blog-agent-observability-tools>, <https://www.cognee.ai/ai-observability-tools> | Jul / Sep 2026 | search | observability platform landscape; OTel convergence |
| <https://engineering.salesforce.com/how-an-ai-agent-cut-production-change-reviews-from-24-hours-to-12-seconds/> | Nov 2026 | search | deterministic approval gates in CI |
| <https://www.augmentcode.com/guides/quality-gates-software-development> | Aug 2026 | search | station-level quality gates on agent production line |
| <https://specstory.com/learning/ci-cd/agent-hooks> | Nov 2026 | search | hooks cannot be bypassed by agent-added flags |
| <https://pydantic.dev/docs/ai/capabilities/durable_execution/temporal/> | 2026 | via fetched comparison | Temporal retry-multiplication and activity-name constraints |
| Round-1 / round-2 docs (`llm-planning-research.md`, `agent-task-models-research.md`) | Dec 2026 | local | Anthropic harness details, OpenHands/Copilot/Devin product facts, CrewAI expected_output |
