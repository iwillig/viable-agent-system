---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Agent Task Models and VSM Prior Art

Round-2 research for the viable-agent-system (VAS) project, following
[LLM Planning Research](llm-planning-research.md) (round 1, architectures and
theory). This round asks two questions:

- **Part A:** how do *shipped* agent products (2025–2026) actually model,
  ingest, plan, report, supervise, and recover work? VAS syncs with GitHub
  Issues and models work templates, so the coding-agent products are the
  closest comparators.
- **Part B:** is the Viable System Model (VSM) novel as a frame for agent
  organizations, or is there prior art VAS should know about?

Method: primary sources first — official docs, changelogs, and first-party
engineering blogs — plus the local `docs/papers/` collection. Everything was
accessed in December 2026; version/date notes appear inline where they matter.
Where a source was inaccessible I say so. Round 1's source table (61 entries,
with access notes) is not repeated here; this doc cites only what it adds.

## Part A: Production task models

### Comparison table

| System | Ingest format | Planning artifact | Status reporting | Supervision / intervention points | Failure & resumption |
| --- | --- | --- | --- | --- | --- |
| **GitHub Copilot coding agent** | GitHub issue (the issue *is* the prompt), or a direct task prompt; optional custom agents (Markdown agent profiles) | Session-internal plan; optional "research → plan → iterate on branch" phase before any PR | Session log (reasoning + tool calls); agents panel (progress, token usage, session length); commits authored by Copilot, human co-author, each commit message links to the session log; PR title/body kept current | Mid-session steering via follow-up prompts (applied after current tool call); `@copilot` on PR comments (write access only, batch via "Start a review"); stop session; custom instructions (`copilot-instructions.md`, `AGENTS.md`, path-scoped `*.instructions.md`); `copilot-setup-steps.yml` env pre-install | Sessions persist in GitHub-hosted infrastructure and resume across clients (app → mobile → web → CLI `/resume`); stopping preserves pushed commits; steering is the recovery path for a wrong direction; sessions queryable after the fact (`/chronicle`, natural-language session search) |
| **OpenAI Codex (cloud)** | Task prompt + selected repository + published **environment** (repos, install script, start skill, network policy, secrets, OIDC) | Task-scoped; environments are the reusable setup artifact ("start skill") | Per-task workspace; inspect changed files and check results; follow-up requests in the same thread; commit or open PR when satisfied | Environment review before publishing; follow-up messages; approval of PR/commit by human; permission modes and sandboxing (CLI) | Each task has its own workspace and keeps working while your machine sleeps; parallel tasks isolated; follow-up changes requested in-thread |
| **Devin (Cognition)** | Session prompt; **Playbooks** (reusable prompt library, attached by macro); Linear/Jira ticket assignment; Slack/Teams triggers; **Automations** (event/schedule/webhook) | Bot-level: a Bot "plans the work" and decomposes into child sessions; Dynamic Workflows: deterministic Python orchestration scripts with stages and structured results | Session log; video recordings of end-to-end tests as proof; stacked PRs for large changes; **All Bots** view (Canvas/List/Gallery with status filters); "Needs you" queue | **Needs you** items: decisions (Bot marks recommended option), review/merge PR, permission requests (new access, automation, network host), reports/FYI; approvals before a Bot takes new access; Devin Review + Autofix; security profiles | Child sessions monitored by the Bot; memory writes use OCC (stale write rejected and retried, conflicts resolved not overwritten); Dynamic Workflows "resume a run where it stopped"; Session Insights post-analyze completed sessions to improve future prompts |
| **OpenHands** | Conversation prompt; GitHub issue via **issue-to-PR automation** with a `ready-for-dev` label gate; Automations (schedule, webhook events incl. Linear/Jira); SDK task objects | Agent Canvas **Projects**: conversations grouped around one goal with a coordinator, workers, shared files, project memory; SDK goal strategies; **Software Factory** pattern: four automations (dev → review → test → merge) | Typed **event stream** per conversation (searchable/countable via API); conversation status; trajectory export (zip); OTel tracing | Confirmation policy + security analyzer (action-level approval); send-message-while-running; ask-agent side questions without interrupting; pause/resume conversations; critic model evaluates actions in real time | Pause and resume without losing state; **Stuck Detector** (timeout mechanisms); conversation **goals** with a judge-driven, self-continuing completion loop; iterative refinement until quality threshold; LLM fallback on transient errors; conversation fork |
| **Claude Code** | Prompt; plan mode; SPEC.md (interview-to-spec); issues via `gh` conventions | Plan mode artifacts; **task ledger** inside the harness (TaskCreate/TaskGet/TaskList/TaskUpdate, revamped Jan 2026); subagent definitions as Markdown with YAML frontmatter | Transcript; `/tasks` view (subagent rows show model + effort); task list UI; checkpoints | Permission modes and hooks (deterministic enforcement); subagent `tools`/`disallowedTools` restrictions; `maxTurns` caps; agent teams (experimental): lead spawns and supervises teammate sessions with a **shared task list** and inter-session messaging; background agents monitored from one place | Subagents marked *partial* at `maxTurns` and can be resumed; `--max-turns` / `--max-budget-usd` caps; `/clear` + rewrite after two failed corrections; session resume; `isolation: worktree` prevents cross-agent repo damage |
| **Cursor cloud agents** (docs rebranded to "Grok Build", docs.grok.com, Dec 2026; formerly Background Agents) | Prompt + repo; kickoff from web, desktop, iOS, Slack (`@Build`), GitHub/Bitbucket (`@cursor`), Linear, or API | Environment is the standing artifact: `.cursor/environment.json`, agent-led setup, saved snapshots, **Builds** prepare environments in background | Session conversation + **artifacts**: screenshots, videos, logs showing what changed and how it was verified; dashboard shows environment/version used; remote-desktop control to test the software yourself | Multiplayer steering: teammates follow up from Slack/Teams/Jira/Linear with their own MCP connections, approvals, and credit; **team follow-ups** permission controls spend limits; hooks (`.cursor/hooks.json`) run in cloud incl. Enterprise-managed hooks | Secrets injected at agent start (new agent needed after changes); spend limit set on first use; self-hosted machines option; PR-based handoff on a separate branch |
| **Google Jules** | GitHub repo + task description; API for programmatic task creation | Plan shown before execution (user can review/edit the plan); then executes | Asynchronous: works in a Google Cloud VM, reports back, opens a PR | Plan review; PR review as the approval gate; per-plan task quotas (e.g. free tier tasks/day) | Asynchronous by design — failure surfaces as a completed-or-stalled task + PR; API allows retry/automation |
| **Orchestration products** (Factory "Droids", Conductor, etc.) | Delegated task/ticket ("Droids as delegated engineers", CLI + browser control plane) | Varies; mostly per-task prompts | Per-droid sessions; control-plane dashboards | PR review gates; human assign/review | Thin primary documentation found in this round; see notes below |

### 1. GitHub Copilot coding agent

The most relevant comparator for VAS, because it is the one product that makes
**the issue tracker the work interface**.

**Ingest.** You assign a GitHub issue to Copilot, or start a task from a
prompt. GitHub's own guidance is blunt: *"think of the issue you assign to
Copilot as a prompt"* — an ideal task has a clear problem description, complete
acceptance criteria, and directions about which files to change
(<https://docs.github.com/en/copilot/tutorials/cloud-agent/get-the-best-results>,
accessed Dec 2026). The docs also publish an explicit *anti-ingest* list:
broadly-scoped refactors, sensitive/critical tasks, ambiguous tasks, and
"learning tasks" the developer wants to do themselves. That is a policy
boundary (S5-shaped) shipped as documentation.

**Planning.** Two modes. Default: the agent plans internally and goes
straight to a draft PR (GitHub's launch blog describes the flow as assign →
*"Copilot plans the code"* → draft PR
(<https://github.blog/ai-and-ml/github-copilot/assigning-and-completing-issues-with-coding-agent-in-github-copilot/>,
Jun 2025)). Explicit mode: a **research → plan → iterate** workflow where
Copilot explores the repo, produces an implementation plan, and makes
iterative changes on a branch *without* opening a PR, so the human can agree
on the approach before code exists
(<https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/research-plan-iterate>).

**Reporting.** The session log is the status artifact: it shows Copilot's
internal reasoning and the tools it used, and because the agent runs in its
own ephemeral environment it can run tests and linters before pushing.
Commits are authored by Copilot with the requester as co-author, are signed
("Verified"), and **each commit message includes a link back to the session
logs** — traceability from code review or audit to the reasoning that produced
the change. The agents panel shows progress, token usage, and session length
per session
(<https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/manage-and-track-agents>).
On a PR, Copilot keeps title and body updated as it works.

**Supervision.** Mid-task steering: type a follow-up in the session prompt
box; Copilot implements it *after finishing its current tool call* (each
steering message consumes credits; not available for third-party agents). On
the PR: mention `@copilot` in comments — only from users with write access —
and it pushes commits to the branch; batching comments via "Start a review"
avoids one-run-per-comment. Environment shaping is upstream supervision:
`copilot-instructions.md`, path-scoped `*.instructions.md`, `AGENTS.md`,
organization-wide instructions, custom agents (Markdown agent profiles with
restricted tool sets, e.g. a testing specialist limited to read/search/edit),
and `copilot-setup-steps.yml` to pre-install dependencies so the agent's
self-validation is deterministic rather than trial-and-error.

**Failure and resumption.** Sessions live in GitHub-hosted infrastructure,
not on a device: the same session can be started in the Copilot app, steered
from mobile, reviewed on github.com, and finished in the CLI with full history
intact. Stop ends the Actions run but **preserves pushed commits**. Cloud
sessions are shared by default (view-only for repo collaborators) and
archivable but not deletable; local sessions are private by default and
queryable in natural language ("Show me sessions where the agent struggled or
I had to correct it multiple times") — an organizational memory query over
session logs.

### 2. OpenAI Codex (cloud)

Codex's unit of work is a **task** with its own workspace, runnable from web,
mobile, desktop, or CLI, continuing while your computer sleeps. The
distinguishing concept is the **published environment**: a reusable bundle of
repositories, install script, *start skill*, network policy (package-manager
domains or an allowlist), HTTP secrets, environment variables, and OIDC
connections, which teams publish so "several tasks need the same setup" while
"each task's working state" stays separate
(<https://learn.chatgpt.com/docs/cloud>, accessed Dec 2026; the Codex docs
moved from developers.openai.com to this host during 2026). Review is
in-product: inspect changed files and check results, request follow-up changes
in the same thread, then commit or open a PR.

The agent-configuration docs define the standing-instruction layer:
`AGENTS.md` (<https://learn.chatgpt.com/docs/codex/agent-configuration/agents-md>),
**subagents**, and **rules** files, alongside permission modes, sandboxing,
auto-review of sandbox escapes, and scheduled **automations**
(<https://learn.chatgpt.com/docs/codex/automations>) and long-running-work
guidance. Integrations with GitHub, GitLab (beta), Slack, and Linear mean the
task can be *ingested from a tracker* the same way Copilot does. Notably,
Codex ships a GitHub Action and non-interactive mode, i.e. the task model is
designed for headless invocation — the shape VAS's MCP/CLI interfaces need.

### 3. Devin (Cognition)

Devin's 2026 documentation (docs.devin.ai, accessed Dec 2026) describes a
full task *organization*, not just a session tool:

- **Ingest:** session prompts; **Playbooks** — "a library of reusable,
  detailed prompts" attached to sessions by macro and *refined as Devin runs*
  (<https://docs.devin.ai/product-guides/using-playbooks>); Linear/Jira ticket
  assignment; Slack/Teams tagging; **Automations** that start sessions from
  events (Slack, GitHub, Linear, schedules, webhooks)
  (<https://docs.devin.ai/product-guides/automations>). Environment **blueprints**
  (declarative, reviewable, snapshotted) are the standing setup artifact.
- **Planning:** **Devin Bots** invert the task model: you give a Bot "an
  outcome to own, not a task to finish" ("own checkout" rather than "fix the
  checkout button"); the Bot plans the work, starts a child Devin session per
  piece, monitors them, and reports back in one chat
  (<https://docs.devin.ai/work-with-devin/bots>). **Dynamic Workflows**
  orchestrate many sessions with a *deterministic Python script*: fan out
  work, pipe structured results between stages, resume where it stopped
  (<https://docs.devin.ai/work-with-devin/dynamic-workflows>) — plan-as-code,
  the production form of round 1's COS finding.
- **Reporting:** session logs; **video recordings of end-to-end tests as
  proof** the work works
  (<https://docs.devin.ai/work-with-devin/testing-and-recordings>); stacked
  PRs for large changes; an **All Bots** operations view with status filters;
  and **Session Insights**, which analyzes completed sessions and produces
  improved prompts for future ones — a shipped Reflexion loop
  (<https://docs.devin.ai/product-guides/session-insights>).
- **Supervision:** the **"Needs you" queue** is the cleanest human-intervention
  model found in this research: decisions (with the Bot's recommended option
  marked), review/merge PR, permission requests (new access, automations,
  network hosts, usage-limit increases), and FYI reports, each replyable,
  snoozable, or dismissible. A session can even *propose a new Bot*, created
  only on human approval.
- **Memory and learning:** Devin **Memory** is a Git repository of Markdown
  notes (`MEMORY.md` entry point, one-line entries tagged
  `[source: <session-id>; added: <date>]`), loaded per session, written when
  the user corrects or the agent learns something reusable; parallel sessions
  writing to the same drive use **optimistic concurrency — "a stale write is
  rejected and retried, and conflicting edits are resolved rather than
  overwritten"** — exactly VAS's no-silent-overwrite policy, shipped.
  **Dreaming** is a daily background session that consolidates overlapping
  notes, removes stale ones, adds uncaptured lessons, and reorganizes for
  retrieval (<https://docs.devin.ai/product-guides/memory>). Memory is built
  on the open **Agent Memory Repo** spec. Memory (what the agent learns) is
  explicitly separated from Skills (procedures humans write deliberately).
- **Failure/economics:** ACU metering with enterprise budgets, per-user
  limits, and usage-request workflows; Devin Coach flags inefficient prompts
  before send. Devin Review with Autofix loops a review agent with the coding
  agent until checks pass (round 1, source 9).

### 4. OpenHands

OpenHands (docs.openhands.dev, Agent Canvas v1.52.0, accessed Dec 2026)
separates **Agent Server** (conversations, typed events, tools, workspaces via
REST/WebSocket) from **Agent Canvas** (the human surface) and **Automations**
(schedule/event-triggered runs). Task-model highlights:

- **Issue ingestion with a gate:** the "Issue Triage and the ready-for-dev
  Gate" doc describes how issues are labeled and marked ready before agents
  pick them up, plus a PR-description check that enforces completeness
  (<https://docs.openhands.dev/overview/issue-lifecycle>). The prebuilt
  **issue-to-PR automation** implements this end to end, and the **Software
  Factory** use case chains four independent automations — development,
  review, testing, merge — over GitHub issues
  (<https://docs.openhands.dev/openhands/usage/use-cases/software-factory>).
  This is the closest shipped analogue to VAS's issue-graph workflow.
- **Projects:** Agent Canvas groups conversations "around one goal with a
  coordinator, workers, shared files, and project memory"
  (<https://docs.openhands.dev/openhands/usage/agent-canvas/projects>) —
  an orchestrator-workers pattern with a durable shared workspace.
- **Status/recovery:** every conversation is a typed **event stream**
  (searchable, countable, exportable as a trajectory zip); conversations can
  be **paused and resumed without losing state**; the SDK ships a **Stuck
  Detector** (timeout-based), a **Critic** (real-time LLM evaluation of
  actions with iterative refinement until a quality threshold), and
  **Conversation Goals** — "a resumable goal strategy… a judge-driven,
  self-continuing completion loop"
  (<https://docs.openhands.dev/sdk/guides/convo-goal>). Human intervention:
  confirmation policies and a security analyzer gate actions; messages can be
  sent while the agent runs; the agent can be asked side questions without
  interrupting the main flow.

### 5. Claude Code

Claude Code's 2026 documentation (code.claude.com/docs, v2.1.x line, accessed
Dec 2026) now describes a four-level concurrency model, which matters because
it is the harness many VAS-adjacent agents run inside:

- **Subagents** (<https://code.claude.com/docs/en/sub-agents>): Markdown
  definitions with YAML frontmatter (`tools`, `disallowedTools`, `model`,
  `permissionMode`, `maxTurns`, `memory: user|project|local`, `isolation:
  worktree`, `background`, `effort`, `skills`, `mcpServers`, scoped `hooks`).
  A subagent that hits `maxTurns` returns output **marked partial and can be
  resumed**. `isolation: worktree` gives an isolated repo copy with enforced
  containment (commands that would write to the main checkout fail).
- **Agent teams** (experimental; unlocked by env flag per community
  documentation, Feb 2026): "a coordinated team of sessions Claude spawns and
  supervises". Teammates keep the **task tools** — `TaskCreate`, `TaskGet`,
  `TaskList`, `TaskUpdate` — plus cron tools (`CronCreate`, `CronDelete`,
  `CronList`), i.e. a **shared task ledger inside the harness**, and can
  message each other (cross-session messaging, `SendMessage`). Subagent
  definitions can be reused as teammate definitions.
- **Background agents** (`/docs/en/agent-view`): "run many independent
  sessions in parallel and monitor them from one place" — dispatched sessions
  default to the `claude` subagent type with a start permission mode.
- **Tasks system** revamped January 2026 (per practitioner write-ups of the
  same docs; the task ledger is the coordination substrate for teams).
- Standing conventions: CLAUDE.md/AGENTS.md, path-scoped rules, skills,
  hooks as deterministic enforcement, plan mode, SPEC.md interview-to-spec,
  `--max-turns`/`--max-budget-usd`, checkpoints/rewind, session resume.

The through-line vs round 1: Claude Code has moved from "one agent, one
context" to a harness with *durable in-harness task state* (task tools),
*supervised multi-session teams*, and *cross-session messaging* — the
organizational functions VAS implements at the tracker level, now appearing
inside the agent harness itself.

### 6. Cursor cloud agents / rules; Google Jules

**Cursor** (docs rebranded to "Grok Build" at docs.grok.com by Dec 2026;
"Cloud Agents were formerly called Background Agents", page last updated
Dec 9 2026) contributes three ideas worth stealing:

- **Environment as first-class artifact:** `.cursor/environment.json`,
  agent-led setup, saved snapshots, and background **Builds** that prepare
  environments so agents start ready. Their docs make the VAS-relevant claim
  explicit: "An agent that can write code but can't run tests… cannot close
  the loop on its work. Not setting up a development environment… is like not
  giving your engineers a computer"
  (<https://cursor.com/docs/background-agent> → docs.grok.com equivalent,
  accessed Dec 2026).
- **Artifacts as evidence:** agents produce screenshots, videos, and logs
  "so you can see exactly what changed and how the agent verified its work",
  plus remote-desktop control so a human can test the software themselves.
- **Multiplayer supervision:** teammates steer the same agent from
  Slack/Teams/Jira/Linear/GitHub; agents from those surfaces run under a
  team-owned service account; each person's follow-ups use *their own* MCP
  connections, approvals, and credit; "team follow-ups" settings control who
  may steer; spend limits are set at first use. Hooks (`.cursor/hooks.json`)
  run in the cloud, including Enterprise-managed policy hooks.

**Google Jules** is the simplest documented model and worth naming for
contrast: an asynchronous agent that clones the repo into a secure Google
Cloud VM, **produces a plan the user can review before execution**, then
works autonomously and opens a PR; an API allows programmatic task creation
and quota-bounded usage
(<https://blog.google/innovation-and-ai/models-and-research/google-labs/jules/>,
2025; <https://developers.google.com/jules/api>, accessed Dec 2026). Plan-review-
before-execution is the lightest-weight version of the supervision gate.

### 7. Orchestration products

Primary documentation here was thinner than for the platforms above. What the
December 2026 landscape surveys show: **Factory** positions "Droids" as
"delegated engineers" with a CLI and browser control plane; **Conductor** runs
parallel local Claude Code agents on macOS; various "software factory"
write-ups describe risk-classed autonomy ("every pull request needs a reviewer
until its risk class earns autonomy"). None of these documents a task *model*
comparable to the platforms' issue/automation/playbook layers in primary
sources, so this round does not characterize them beyond naming. The
documented in-product orchestration is instead: Devin Bots + Dynamic
Workflows, OpenHands Automations + Software Factory, Claude Code agent teams,
and Codex automations + subagents.

### Cross-cutting observations (Part A)

1. **The issue is becoming the prompt, and the prompt is being structured.**
   GitHub says treat the issue as a prompt with acceptance criteria;
   OpenHands gates issues with `ready-for-dev`; Devin attaches Playbooks to
   tickets. VAS's work templates + acceptance-criteria-in-the-issue-body model
   is aligned with where the market went, not ahead of it in a lonely way.
2. **The session log is the status artifact, and it is being made
   citable.** Copilot links every commit to its session log; Cursor/Devin
   produce video/log evidence; OpenHands exposes the event stream as an API.
   Status reporting is converging on *append-only log + linked evidence +
   derived summary*, never the summary alone.
3. **Human supervision is consolidating into queues.** Devin's "Needs you"
   (decisions / reviews / permissions / FYI), Copilot's steering box +
   write-access-gated PR comments, Cursor's team-follow-ups. The human
   decision points are the same four round 1 found: spec/plan approval,
   pre-irreversible-action gates, completion sign-off, conflict resolution.
4. **Plan-before-code is a shipped, opt-in phase** (Copilot research-plan-
   iterate; Jules plan review; Claude plan mode; Codex start skills). No
   major system forces it, but every system offers it.
5. **Failure handling is resumption, not restart.** Pause/resume (OpenHands),
   partial-and-resume subagents (Claude Code), stale-write-retry (Devin
   memory), stop-preserves-commits (Copilot), resume-where-it-stopped
   (Devin Dynamic Workflows). Nobody restarts from zero; the durable artifact
   survives the failure.
6. **Learning loops are shipping.** Devin Dreaming + Session Insights,
   OpenHands skill monitoring ("monitor skill performance in production…
   automated feedback aggregation"), Devin playbooks "refined as Devin runs".
   Round 1's S4 conclusion is now a product category.

## Part B: VSM prior art for agent organizations

### The local paper: Pérez Ríos (MDPI, *Systems* 13(9):749, 2025)

`docs/papers/mdpi-vsm-taxonomy-organizational-2025.pdf` (open access; read
via extracted text). José Pérez Ríos combines the VSM with his **Taxonomy of
Organizational Pathologies (TOP)** to analyze AI adoption risks at societal
scale — individuals, communities, regions, countries, transnational
organizations. What applies to VAS:

- **Recursion is treated as the design tool.** The paper emphasizes that
  viable systems contain viable systems and that each level "must always, to
  be viable, contain the five systems" — the same homomorphic-recursion claim
  `design.md` makes for engineer/organization levels.
- **Pathologies as a diagnostic vocabulary.** TOP names recurrent failure
  modes per system (e.g. **PII1: "Lack or insufficient development of System
  3\*"**, which "allows undesirable behavior and/or activities to continue in
  System 1"). The paper argues S3\* is "vital in detecting and preventing
  inappropriate" activity, and that for AI deployment "a good design and
  functioning of this system [is] vital". VAS's pathology detection (S2
  overload, S4 starvation, S5 confusion) is the engineering-scale instance of
  this argument; TOP supplies a richer naming scheme if VAS ever wants
  literature-grounded pathology labels.
- **Second-order cybernetics.** The paper notes the observer is part of the
  observed system — relevant to VAS because the engineer *is* S5 and the
  system observes the engineer's own organization.
- **Its limit for VAS:** the paper is governance/society-level (AI risks to
  democracy, ethics, corruption detection). It contains no agent-architecture
  or task-model content. It validates VAS's *diagnostic* stance; it does not
  anticipate VAS's *engineering* stance.

Also relevant from `docs/papers/`: the SAFe-agile VSM analysis (Cadena &
Kenley 2024) remains the closest *software-team* VSM application, and Beer's
1984 provenance/pathology paper is the source of the pathology vocabulary.
One correction to [vsm-research.md](vsm-research.md): the 2023 chapter
"The Viable System Model: An Introduction to Theory and Practice"
(Espinosa, Walker & Martinez-Loza) was listed there as login-walled, but a
free PDF is available at
<https://jost.science/articles/the-viable-system-model/the-viable-system-model.pdf>
(accessed Dec 2026). It is the standard open-access statement of VSM theory:
recursion, requisite variety, fractal structures, and the necessary-and-
sufficient conditions for viability.

### VSM + AI agents on the web (2025–2026)

The search space is now populated. The prior art clusters into four kinds:

**1. VSM-shaped agent organization builders (closest product prior art).**

- **ViableOS** (<https://github.com/philipp-lm/ViableOS>, MIT, ~15 stars,
  model-support table dated Mar 2026; README read Dec 2026) — "applies the
  Viable System Model to multi-agent AI systems… design a self-governing
  organization… then generate a deployable OpenClaw package." Features that
  matter: per-VSM-system behavioral specifications (autonomy matrix,
  escalation chains with per-step timeouts, a **Vollzug protocol** —
  acknowledge → execute → report with timeout escalation — conflict detection
  and transduction at S2, a **triple index** (actuality/capability/
  potentiality) at S3, an **algedonic channel** letting any agent signal
  existential issues directly to S5/human); an **S3\* auditor forced onto a
  different model provider** "to prevent correlated hallucinations"; budget
  allocation per unit; a "Viability Checker" running six VSM completeness
  checks. It targets *business-organization templates* (SaaS startup, law
  firm, etc.) and generates prompt/memory files for the OpenClaw runtime; it
  is a **configuration generator, not a work-tracking system** — no task
  queue, no tracker sync, no leases, no human/agent concurrency control.
- **viable-agents** (<https://github.com/smalik-25/viable-agents>) — "a
  multi-agent LLM orchestrator structured as Stafford Beer's Viable System
  Model, with an algedonic escalation bypass and a POSIWID auditor built
  in." Same thesis as VAS at orchestrator scale; README-level evidence only
  this round.

**2. VSM as a design frame for single persistent agents (closest in scale).**

- **Tim Kellogg's Strix/Lumen posts**
  (<https://timkellogg.me/blog/2026/01/09/viable-systems>, Jan 2026; read in
  full) map VSM onto one autonomous agent: S1 = reliable tool calling;
  S2 = Git-versioned memory + a mutex around the agent loop + a self-fed work
  queue ("the queue prevents work from entangling"); S3 = cost control
  (subscription-block metering), `today.md` priorities, cron wakeups; S4 =
  scheduled environment scanning; S5 = identity/values memory blocks, with
  the claim that "S5 is what really makes agents come alive" — the agent
  became useful only after a values system existed. Concrete mechanisms worth
  noting: **algedonic signals** implemented as observability data plus
  "synthetic dopamine" (an append-only `wins.jsonl` whose last 7 days are
  injected as a computed memory block, an S1→S5 bypass); **attractor basins**
  (identity as basin selection over base-model defaults); **POSIWID** applied
  to logs ("the memory blocks may say that the agent is honest, but the logs
  say if it's actually honest") over an `events.jsonl` the agent queries with
  `jq`. This is the strongest prior art for *one engineer + persistent
  agents*, but it is self-organization of a single being — there is no task
  graph, no tracker, no multi-agent lease economy, no S3\* audit separate
  from the agent's own logging.

**3. Governance theory importing cybernetics (closest in argument).**

- **The CASE Framework** (Telukunta, Lilis & Baron, arXiv:2608.10153, Aug
  2026; abstract read) argues agentic-AI governance is four problems with
  four governing sciences: control theory for the individual agent, complex
  adaptive systems theory for collectives, **supervisory cybernetics (VSM +
  Law of Requisite Variety) for human-agent teams** — "unaided human oversight
  fails structurally" — and engineering operations for fleets. Its empirical
  findings are directly usable by VAS: 82% of documented production agent
  failures are multi-layer; **none of 22 ecosystem tools offers full
  emergence-layer coverage**; all 35 scored public deployments sit in the
  lowest maturity band (the "Emergence Gap"). CASE is governance-level and
  does not propose a task model, but it is the strongest academic claim that
  requisite-variety-based supervision is *needed* — VAS's core premise.
- Practitioner essays applying VSM to enterprise agentic systems exist
  (e.g. Magorelkin, Medium, Nov 2025; Fearney, Medium, Jun 2025 — "the
  autonomous AI organisation"; Kemper, Substack, Dec 2025; an Algedonic.AI
  whitepaper using VSM algedonic signals for agent governance). These were
  located but not read in full; they indicate a practitioner wave, not
  engineered systems.

**4. Holonic and manufacturing VSM (the classical engineering precedent).**

- The holonic-manufacturing literature applied VSM to design
  self-organizing production systems — e.g. "Viable System Model Approach for
  Holonic Product Driven Manufacturing Systems"
  (<https://link.springer.com/chapter/10.1007/978-3-642-27449-7_13>; abstract
  and PDF link located, not read in full this round). The holon — an
  autonomous unit that is simultaneously a whole and a part, i.e. a
  self-similar VSM-shaped unit — is the manufacturing ancestor of Beer's
  recursion applied to *systems engineering*. A coding-agent organization in
  which every task/agent unit carries the same five-function structure is the
  software instance of this idea; VAS should be able to cite holonic
  manufacturing as the precedent for homomorphic structure in engineered
  (not social) systems.
- **Classical MAS coordination** (contract net, Smith 1980; blackboard,
  Hearsay-II) was flagged in round 1 as needing re-verification against the
  originals; both remain paywalled/secondary this round (round 1 sources 60–
  61 and the LLM-MR-CNP revival, arXiv:2608.12371). Round 1's characterization
  stands: VAS's lease-claiming is contract-net-shaped with deterministic
  validation, and its SQLite+GitHub store is a blackboard with OCC. Nothing
  found in Part B changes that assessment.

### Is "VSM for a single engineer's coding-agent organization" novel?

Honest answer: **the frame is not novel; the instantiation is.**

- *Not novel:* applying VSM to AI/agent systems is an active 2025–2026
  movement — ViableOS and viable-agents ship it as code, Kellogg ships it as
  personal practice, CASE argues for it academically, and a practitioner
  essay wave uses it rhetorically. The algedonic channel, S3\*-as-independent-
  auditor, and recursion-as-design-tool ideas are all already circulating.
  VAS should not claim priority for "VSM + agents" and should cite this
  prior art.
- *Novel (or under-served):* three specific combinations have no found
  counterpart:
  1. **VSM-framed coordination over a general-purpose task tracker** (GitHub
     Issues) with per-task leases, OCC across the human/agent boundary, and
     an append-only audit log. ViableOS generates prompts for a runtime it
     owns; Devin Bots and Claude Code teams coordinate inside proprietary
     harnesses; nobody ships a VSM-shaped *work-graph* layer over the
     engineer's existing tracker. CASE's "none of 22 tools offers full
     emergence-layer coverage" is evidence the space is open.
  2. **Homomorphic recursion with a data model that holds a full VSM at both
     levels** (engineer and organization) in one store — design.md's stated
     commitment. Prior art is single-level (ViableOS: one org) or
     single-being (Kellogg: one agent's internals).
  3. **Pathology detection as a product feature over live work state** — S2
     overload, S4 starvation, S5 confusion computed from the actual task
     graph, not diagnosed by a consultant. Pérez Ríos supplies the
     vocabulary; the SAFe analysis the method; nobody ships the monitor.
- *Closest prior art, ranked:* ViableOS (product thesis), Kellogg/Strix
  (scale and mechanisms: algedonic signals, POSIWID-over-logs, git-as-S2),
  CASE (theoretical necessity), holonic manufacturing (structural precedent),
  Devin Dreaming/Session Insights (shipped S4 without the VSM label).

## Implications for VAS

### What shipped systems suggest for VAS's task model

1. **The issue-as-prompt with acceptance criteria is the market standard.**
   VAS work templates should continue to require: problem description,
   acceptance criteria, and (optionally) file hints — and should adopt
   GitHub's *anti-ingest* guidance as template-level policy hints (broad
   refactors, sensitive tasks, and ambiguous tasks flagged as
   human-first). OpenHands' `ready-for-dev` gate is a concrete mechanism VAS
   can mirror as a label/field on tasks before they are claimable.
2. **Outcome-ownership is the next granularity level above tasks.** Devin
   Bots ("own checkout") and OpenHands Projects (coordinator + workers +
   shared files + project memory) show the market moving from task queues to
   *owned outcomes with decomposition*. VAS's sub-issue decomposition already
   provides the structure; the missing piece is a durable **project/ownership
   record** that ties a set of sub-issues to one accountable agent session —
   round 1's delegation brief, now with product precedent.
3. **Plans are artifacts, not vibes.** Every system with a planning phase
   writes it down somewhere inspectable (Copilot's plan-before-PR mode,
   Jules' editable plan, Devin Playbooks, OpenHands goals). This reinforces
   round 1's proposal: VAS tasks need a recorded plan/check, and replans
   should be recorded events.
4. **Environments are part of the task model.** Codex published environments,
   Cursor Builds, Devin blueprints, Copilot setup-steps: the standing setup
   (deps, secrets, network policy, start commands) is versioned and reviewed
   separately from the task. VAS's configuration.md should eventually carry
   per-repo *environment specs* (build/test commands at minimum) so tasks can
   carry check evidence reproducibly.
5. **Memory-as-git with provenance tags is validated.** Devin's memory drive
   (one-line entries with `[source: session-id; added: date]`, OCC on
   parallel writes, consolidation by a scheduled "dreaming" pass) is
   independently converged with VAS's lesson store — and supplies two things
   VAS lacks: provenance tags on every lesson entry and a *scheduled
   consolidation job* as the S4 implementation pattern.

### What shipped systems suggest for status reporting

6. **Report = append-only log + citable evidence + derived summary.**
   Copilot's commit→session-log links, Cursor/Devin's video/log artifacts,
   OpenHands' event-stream API, and Kellogg's POSIWID-over-`events.jsonl` all
   say the same thing: humans and auditors consume the *summary*, but the
   summary must link back to the log, and completion claims must carry
   evidence (check output, test video). VAS's GitHub projection should link
   each task's comments to trace records, and `completed` should require
   check evidence as round 1 proposed — Devin's video recordings and Cursor's
   artifacts are the product-grade version of that rule.
7. **Ship an operations view.** Devin's "All Bots" (status filters, Canvas/
   List/Gallery) and Copilot's agents panel (progress, token usage, session
   length) show that once there is more than one agent, a *fleet view* is a
   core product surface. This is where VAS's pathology detection (S2 overload,
   S4 starvation) naturally lives: the fleet view is where board-state
   pathologies become visible.

### What shipped systems suggest for supervision points

8. **Adopt the "Needs you" queue shape.** Devin's four item types (decision /
   review / permission / FYI, with a recommended option marked) is the most
   complete shipped taxonomy of human intervention. VAS's `needs_review`
   status can grow into exactly this: a per-engineer queue of decision,
   review, permission, and report items derived from task state and conflicts.
9. **Keep plan-approval as an opt-in gate, not a default.** Copilot, Jules,
   and Claude Code all offer plan-before-code without forcing it. VAS should
   let work templates mark a task as plan-gated (human approves the plan
   trace before the lease is claimable) rather than making all work
   plan-gated.
10. **Steering must be cheap and mid-flight.** Copilot applies follow-ups
    after the current tool call; OpenHands lets messages interrupt; both keep
    the session alive. VAS's lease model should support appending steering
    instructions to an in-progress task (a `steer` event) without breaking the
    lease — consistent with the event-log substrate.

### What the VSM angle adds that prior art does not

- **A completeness criterion.** ViableOS's "Viability Checker" (six
  completeness checks) and CASE's maturity model both point at the same need:
  a way to ask *is any VSM function missing?* VAS's pathology detection is
  the live version — computed from the work graph, not a one-time
  assessment. That is the genuine contribution.
- **Recursion as a data-model requirement.** No prior art holds a full VSM
  at two levels in one store. If VAS executes this, it is new; design.md's
  homomorphism commitment is the differentiator to protect.
- **The tracker as the organization's body.** Prior art either owns the
  runtime (ViableOS/OpenClaw, Devin) or the agent (Kellogg). VAS's bet — that
  the engineer's existing tracker *is* the organizational memory, and VAS is
  the cybernetic layer over it — is unoccupied as far as this research found.
  It also keeps VAS honest about scope: it is S2/S3/S3\*/S4 machinery over an
  S5 that stays human.
- **Citations to use, and not to overuse.** Cite Pérez Ríos for pathology
  vocabulary, Espinosa et al. for VSM theory (now openly accessible), CASE
  for the requisite-variety necessity argument, holonic manufacturing for
  structural precedent, and ViableOS/Kellogg/Devin-Dreaming as convergent
  validation. Do **not** claim novelty for "VSM + AI agents" — the field got
  there first in 2025–2026; claim novelty for the tracker-native,
  two-level-recursive, pathology-monitoring instantiation.

## Sources

All accessed December 2026 unless noted. Round 1's sources table
(llm-planning-research.md) is not repeated.

| # | Source | URL | Access / notes |
| --- | --- | --- | --- |
| 1 | GitHub Docs, "Best practices for using GitHub Copilot to work on tasks" | <https://docs.github.com/en/copilot/tutorials/cloud-agent/get-the-best-results> | Read in full |
| 2 | GitHub Docs, "Managing agent sessions" | <https://docs.github.com/en/copilot/how-tos/copilot-on-github/use-copilot-agents/manage-and-track-agents> | Read in full |
| 3 | GitHub Blog, "Assigning and completing issues with coding agent in GitHub Copilot" (Jun 2025) | <https://github.blog/ai-and-ml/github-copilot/assigning-and-completing-issues-with-coding-agent-in-github-copilot/> | Located via search; flow characterized from its indexed description + docs 1–2 |
| 4 | OpenAI/ChatGPT Learn, "Codex Cloud" | <https://learn.chatgpt.com/docs/cloud> | Read in full (docs moved from developers.openai.com) |
| 5 | Cognition, Devin docs: Bots, Memory & Dreaming, docs index | <https://docs.devin.ai/work-with-devin/bots>; <https://docs.devin.ai/product-guides/memory>; <https://docs.devin.ai/llms.txt> | Bots and Memory read in full; index used for page discovery |
| 6 | OpenHands docs index (Agent Canvas, SDK, automations, issue lifecycle, software factory) | <https://docs.openhands.dev/llms.txt> | Index read in full; individual pages characterized from index descriptions |
| 7 | Claude Code docs, "Create custom subagents" (incl. agent teams, task tools, background agents) | <https://code.claude.com/docs/en/sub-agents> | Read in full (truncated at frontmatter reference; teams/tasks details from this page + search results below) |
| 8 | Claude Code agent-teams community coverage (Feb 2026) | oikon48.dev/en/blog/claude-agent-teams; scottspence.com/posts/enable-team-mode-in-claude-code | Secondary; used only for the experimental-flag and Jan-2026 task-system-revamp details |
| 9 | Cursor cloud agents docs (rebranded "Grok Build", updated Dec 9 2026) | <https://cursor.com/docs/background-agent> | Read in full |
| 10 | Google, "Build with Jules" (2025); Jules API docs | <https://blog.google/innovation-and-ai/models-and-research/google-labs/jules/>; <https://developers.google.com/jules/api> | Blog indexed via search; API page located |
| 11 | Factory / Conductor / software-factory landscape coverage | agenticindex.io/rankings/coding-agents; awesome-ade (GitHub); logicstar.ai/software-factory | Secondary landscape sources; thin — see Part A §7 caveat |
| 12 | Pérez Ríos, "The Viable System Model and the Taxonomy of Organizational Pathologies in the Age of AI", *Systems* 13(9):749 (MDPI, Aug 2025) | local: `docs/papers/mdpi-vsm-taxonomy-organizational-2025.pdf` | PDF in repo; extracted text read (recursion, TOP, S3\* pathology PII1, second-order cybernetics sections) |
| 13 | Espinosa, Walker & Martinez-Loza, "The Viable System Model: An Introduction to Theory and Practice" (jost.science, 2023) | <https://jost.science/articles/the-viable-system-model/the-viable-system-model.pdf> | Free PDF fetched and first pages read; corrects vsm-research.md's "login-walled" note |
| 14 | ViableOS (philipp-lm/ViableOS) | <https://github.com/philipp-lm/ViableOS> | README read in full (Dec 2026 state; model table dated Mar 2026) |
| 15 | viable-agents (smalik-25) | <https://github.com/smalik-25/viable-agents> | README-level via search result only |
| 16 | Tim Kellogg, "Viable Systems: How To Build a Fully Autonomous Agent" (Jan 9 2026) | <https://timkellogg.me/blog/2026/01/09/viable-systems> | Read in full |
| 17 | Telukunta, Lilis & Baron, "The CASE Framework", arXiv:2608.10153 (Aug 2026) | <https://arxiv.org/abs/2608.10153> | Abstract + metadata read |
| 18 | "Viable System Model Approach for Holonic Product Driven Manufacturing Systems" (Springer) | <https://link.springer.com/chapter/10.1007/978-3-642-27449-7_13> | Located via search; abstract-level only — not read in full |
| 19 | VSM+agentic practitioner essays (Magorelkin Medium Nov 2025; Fearney Medium Jun 2025; Kemper Substack Dec 2025; Algedonic.AI whitepaper) | see Part B §3 | Located via search; not read in full — cited as evidence of a practitioner wave only |

Note on rigor: items marked "located/secondary" are characterized no beyond
what their indexed descriptions support. The Cursor docs rebrand
(cursor.com → docs.grok.com / "Grok Build") was observed live in December
2026 and is reported as observed, not explained. Contract-net and blackboard
classics remain un-reverified against originals (round 1 caveat stands).
