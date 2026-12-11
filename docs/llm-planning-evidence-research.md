---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# LLM Planning Research: Evidence Deep-Read (Round 2)

Companion to [llm-planning-research.md](llm-planning-research.md) (round 1).
Round 1 surveyed ~60 sources but its own table admits most arXiv items were
abstract-only. This document reads the load-bearing papers in full text and
reports what they *actually* say — mechanisms, numbers, and weak spots — so
VAS decisions rest on evidence rather than abstracts. Every number below was
extracted from the paper's own text; where the text was ambiguous or a claim
could not be verified, I say so.

## Method

All 22 priority papers were downloaded from arXiv as PDFs and converted with
`pdftotext -layout`. "Read in full" below means: complete text extracted and
systematically read — abstract, introduction, mechanism sections, results
tables, and limitations — not necessarily every page of the longest surveys
word-by-word. Web sources were fetched directly.

| Source | Access | Notes |
| --- | --- | --- |
| MAST (2503.13657) | Read in full (v3, NeurIPS 2025 D&B) | Full text extracted |
| Topology-Conditioned Diagnosis (2610.10126) | Read in full | |
| Always-On Agents survey (2606.30306) | Read in full (6,860 lines; focused read of corpus coding, lifecycle, governance sections) | |
| From Storage to Experience (2605.06716) | Read in full | |
| Agent Memory in the Second Half (2602.06052) | Read in full (5,419 lines; focused read) | TMLR 07/2026, OpenReview-reviewed |
| Memory Security survey (2604.16548) | Read in full (v7) | |
| ToolMaze (2606.05806) | Read in full | |
| BRACE budgeted replanning (2608.01428) | Read in full | ICML 2026 |
| COS (2612.03504), SpaDAG (2612.09018), AuditCoder (2607.29529) | Read in full | |
| LLM-MR-CNP (2608.12371), framework survey (2508.10146) | Read in full | |
| Agent Identity Evals (2507.17257), OIDC-A (2509.25974), Agent Identity URI (2601.14567) | Read in full | |
| ExpeL (2308.10144), AWM (2409.07429), A-MEM (2502.12110), Mem0 (2504.19413), MemOS (2505.22101), MemGPT (2310.08560) | Read in full | |
| Anthropic multi-agent research system post | Fetched, read in full | Verified round 1's numbers verbatim |
| Chroma Context Rot report | Fetched, read in full | Verified methodology and numbers |
| Planning-as-Routing (2609.38108), Scaling Agent Systems (2512.08296), Single-Agent vs MAS (2604.02460) | **Abstract read only** (arXiv abstract pages) | Found via web search this round; not in round 1's list |
| Smith 1980 (Contract Net), IEEE | **Still paywalled; not read** | Unchanged from round 1 |
| Hearsay-II (1980), ACM DL | Not re-attempted this round | Unchanged from round 1 |

## 1. MAS failure taxonomy: MAST and topology-conditioned diagnosis

**Problem.** Multi-agent LLM systems (MAS) show minimal benchmark gains over
single agents and best-of-N sampling; nobody had a systematic account of why
they fail.

**Mechanism (MAST).** Grounded-theory construction from 150+ traces (each
~15,000 lines), refined through iterative inter-annotator agreement studies
until Cohen's κ=0.88 (3 annotators, 15 traces). Result: 14 failure modes in
3 clusters, applied to MAST-Data: **1,642 annotated traces across 7
frameworks** (MetaGPT, ChatDev, HyperAgent, AppWorld, AG2, Magentic-One,
OpenManus), 2 model families (GPT-4, Claude-3.7), tasks in coding/math/general
agent work. A scalable LLM-as-judge annotator (o1) reaches κ=0.77 vs human
labels, and κ=0.79 on two unseen MAS/benchmarks.

**Empirical results.**

- Failure rates (GPT-4o / Claude-3.7-Sonnet, per framework — *different
  benchmarks, not directly comparable*): MetaGPT/ProgramDev 60.0%,
  ChatDev/ProgramDev 66.7%, HyperAgent/SWE-Bench Lite 74.7%,
  AppWorld/Test-C 86.7%, AG2/OlympiadBench 41.0%, Magentic-One/GAIA 62.0%.
  Headline range: **41%–86.7% failure**.
- Cluster prevalence (multi-label, so sums exceed 100%): system design issues
  ~44.2% of traces (FM-1.1 disobey task spec 11.8%, FM-1.3 step repetition
  15.7%, FM-1.5 unaware of termination 12.4%), inter-agent misalignment
  ~32.3% (FM-2.6 reasoning-action mismatch 13.2% largest), task verification
  the rest — **FM-3.2 "no or incomplete verification" is the single most
  frequent mode at ~23.5%**, with incorrect verification ~9% and premature
  termination ~6–8% (figure text was slightly garbled in extraction; the
  ordering and the 23.5% figure are unambiguous).
- MetaGPT vs ChatDev on the same benchmark: MetaGPT has 60–68% *less* FC1/FC2
  failure but **1.56× more FC3 (verification) failure** — design choices move
  failure between clusters, they don't remove them.
- Adding an explicit verifier role/prompt: +9.4% success on a ChatDev Wordle
  task, +15.6% on ProgramDev. Interventions on AG2 and ChatDev (improved
  prompts; topology redesign) reduced failures across modes; MAST's own
  analysis concluded **topology-based changes were more effective than
  prompt-based** for reducing failure modes, though task-success gains were
  model-dependent (AG2/GPT-4: p=0.4, not significant; AG2/GPT-4o: p=0.03;
  ChatDev ProgramDev-v0: 25.0 → 34.4 (prompt) → 40.6 (topology)).

**Critique.** Annotation was done on *framework outputs* where "failure" is
task-objective non-attainment; root-cause ground truth is acknowledged as
hard to verify. The IAA study is small (15 traces, 3 annotators) even though
κ is high. Per-framework rates mix benchmarks and cannot be compared
horizontally. Still, this is the strongest available failure vocabulary and
the κ=0.77 LLM judge makes org-scale self-labeling feasible.

**Topology-conditioned diagnosis (MAScope).** Two stages: a Trace Structural
Extractor recovers the communication topology from heterogeneous traces
(message evidence only); a Topology-Conditioned Judge classifies failures
using trace + predicted topology + an empirical failure prior + topology-
specific failure pattern descriptions.

- Association is real and huge: χ²=409.9, p=1.2×10⁻⁷⁰ between topology and
  failure type.
- But diagnosis accuracy stays low in absolute terms: on 851 MAST-clean
  traces, ground-truth topology raises gpt-mini Macro-F1 from **0.173 to
  0.350**; the predicted-topology pipeline reaches **0.346**, versus
  **0.372** for trace-only gpt-5.4. So topology context lets a small model
  roughly match a much larger one — it does not beat the best trace-only
  diagnosis, and 14-class Macro-F1 ~0.35 is far from production-grade
  auto-diagnosis.
- Cost story is the real win: reusing one extracted topology under fixed
  orchestration makes the pipeline ~**6% of repeated gpt-5.4 diagnosis cost**.

**Relevance to VAS.** (a) MAST's 3 clusters + 14 modes are a ready-made
label set for `needs_review`/`failed` events; the LLM-judge recipe (κ=0.77)
shows automated labeling is achievable. (b) Round 1's claim that topology
context "roughly doubles failure-diagnosis F1" is *accurate only for the
small model with ground-truth topology*; the honest version is "topology is
strongly diagnostic information (χ² enormous) and cheap to reuse, but
automatic diagnosis remains weak (~0.35 Macro-F1)". (c) Recording *which
coordination structure was active* at failure time is cheap and supported.

## 2. Governance of persistent state

**Always-On Agents survey (2606.30306).** Coded corpus of **435 works** along
category × lifecycle stage × state axis × subarea.

- **Six diagnostic axes** per state item: *authority* (what permits this
  state to influence an action), *scope* (who/what may use it), *mutability*
  (revisable/superseded/decayed/locked?), *provenance* (source, timestamp,
  transformations), *recoverability* (can derived state and affected
  decisions be rolled back?), *actionability* (is it evidence, preference,
  policy, skill, or instruction?).
- **Ten-stage lifecycle**: observe → write → validate → organize → retrieve →
  act ← update · forget · audit · rollback, plus **five invariants**:
  authority monotonicity, scope non-expansion, deletion propagation,
  provenance preservation, rollbackability.
- **The corpus shape is the finding**: retrieve (269/435) and write (200)
  dominate; mutability (160) and provenance (153) lead the axes; **authority
  is the rarest axis (72)**, and lifecycle-stage coverage collapses at the
  governance end: audit 88, forget 66, **rollback 27 — and none of the 435
  works reports recovery success or cost after corruption**. The skew
  persisted (worsened) under governance-targeted searches and pre-2024
  restrictions.
- Honest caveat, stated by the authors: counts are "scoping estimates, not a
  census"; inter-coder reliability 0.82 (stages) / 0.74 (axes) on a blind
  236-work sample. Proposes AOEP-v0, a pilot evaluation protocol for
  governance, not a validated benchmark.

**Memory-security survey (2604.16548).** Frames persistent writable memory as
a threat surface with three properties — persistence, statefulness,
propagation — organized into six lifecycle phases (Write, Store, Retrieve,
Execute, Share & Propagate, Forget & Rollback) and four objectives
(integrity, confidentiality, availability, governance).

- Key mechanism insight: a sufficiently salient **retrieved** memory can
  override explicit user instructions (memory-as-control-flow attack, citing
  Xu et al. 2026b) — poisoning is not just a data-integrity issue. Named
  attacks: AgentPoison (corpus-level), PoisonedRAG (retrieval), MINJA,
  self-replicating AI worms.
- Defenses are **fragmented, not settled**. The paper's contribution is a
  requirements framework, Verifiable Memory Governance (VMG), with five
  primitives, each with a predicate definition and evaluation metric:
  **Write Authorization, Provenance Visibility, Principal-Scoped Retrieval,
  Rollbackability, Verified Forgetting**. Existing rollback work it can name:
  MemOS snapshots, ChronoMem, RAGForensics. No evidence any defense is
  universally effective; the survey is analysis, not empirical defense
  evaluation.

**Relevance to VAS.** The Always-On coding gives VAS's gaps exact numbers:
VAS has pruning but no rollback (27/435 works even have one — VAS would be
ahead, but the *literature* says rollback is where nothing exists, so
design it deliberately rather than bolting it on). VMG's five primitives are
a concrete checklist for the lesson store: who may write a lesson (write
authorization), where it came from (provenance — VAS's `source` field
partially covers this), who may retrieve it (principal scoping), can a bad
lesson's downstream applications be retracted (rollbackability), and can
forgetting be verified (verified forgetting). Round 1's "invalidate that
also retracts downstream applications" is exactly VMG's Rollbackability +
Verified Forgetting pair.

## 3. Memory evolution and lesson systems

**From Storage to Experience (2605.06716).** Survey proposing three evolution
stages: **Storage** (trajectory preservation, minimal transformation) →
**Reflection** (trajectory refinement) → **Experience** (trajectory
abstraction). Stages are cumulative, not substitutive. Two named obstacles:
paradigm fragmentation (OS-engineering vs cognitive-science camps) and
absence of synthesis. Frontier mechanisms at the Experience stage: **active
exploration** and **cross-trajectory abstraction**. No empirical numbers —
it is a framework paper; round 1's characterization is accurate.

**Agent Memory in the Second Half (2602.06052).** TMLR-published,
OpenReview-reviewed survey (40+ authors). Core framing verified: short-term
memory *gates* which experiences are perceived/selected/abstracted during
execution; long-term memory *consolidates* them into reusable knowledge and
skills. Two trends round 1 reported: memory management becoming a
**trainable** capability (RL-learned context curation) and a **portable,
shareable skill ecosystem**. Also documents a benchmark-vs-real-world
evaluation gap. No new mechanisms to extract; it corroborates round 1.

**The lesson-retrieval systems (what should change VAS's lesson search):**

- **ExpeL (2308.10144).** Three phases: gather experience pool → extract
  natural-language insights via ADD/UPDATE/... operations on an insight list
  → at inference retrieve *both* extracted insights and similar past cases.
  Numbers are modest and worth stating plainly: HotpotQA ~40% at 3 rounds vs
  Reflexion's 39%; ALFWorld 54% vs Reflexion 59% (without repeated attempts).
  Across four benchmarks: ReAct+Reflexion 40.3–54.4%, **ExpeL retrieve-only
  54.5–60.4%, ExpeL+Reflexion 59.0–64.2%** (best). Two lessons for VAS:
  retrieving *cases* (traces) alongside *rules* (lessons) is validated; and
  experience retrieval composes with per-task reflection rather than
  replacing it.
- **Agent Workflow Memory (2409.07429).** Induces reusable workflows from
  past trajectories, **selectively injects** them into context (the memory
  system pushes; the agent doesn't ask). +24.6% (Mind2Web) and +51.1%
  (WebArena) relative task success; online AWM (no training examples) still
  generalizes cross-website/cross-domain. **Critical caveat round 1 missed:
  injected workflows can mislead** — AWM's action F1 is *slightly lower* than
  the MindAct baseline because agents follow workflow steps that don't fit
  the current state ("learn to diverge from workflow guidelines" is a
  named analysis section). Injection must be capped, relevance-filtered, and
  paired with explicit license to diverge.
- **A-MEM (2502.12110).** Zettelkasten notes (context description, keywords,
  tags), automatic linking, and **memory evolution** — new memories trigger
  updates to the contextual representations of old ones. On LOCOMO: F1 3.45,
  **+35% over the LoCoMo baseline (2.55) and +192% over MemGPT (1.18)**, with
  **85–93% token-usage reduction** vs those baselines, across six foundation
  models. This is the empirical case for consolidation/linking passes in
  VAS's lesson store: they improve accuracy *and* cut injection cost.
- **Mem0 (2504.19413).** Extract/consolidate/retrieve pipeline (+ graph
  variant). On LOCOMO: **26% relative improvement over OpenAI's managed
  memory** (LLM-as-judge), graph memory adds ~2% more, with **91% lower p95
  latency and >90% token-cost savings** vs full-context. Supports
  small-injected-memory-set over bulk context.
- **MemOS (2505.22101).** MemCube abstraction; memory as first-class
  governed resource with lifecycle (its snapshot/rollback appears in the
  security survey's defense table). Architecture paper; the governance
  framing matters more than numbers.
- **MemGPT (2310.08560).** OS-style virtual context management: function-call
  paging between limited main context and external storage. The mechanism
  ancestor of "the context window is a curated slice of an external store" —
  VAS's event-log + `getEvents()`-style interrogation is the same idea at
  organization scale.

**Relevance to VAS.** Round 1's proposed change #3 (inject top-k lessons at
claim time, consolidate periodically, use validate/invalidate as injection
quality signal) is the best-supported proposal in the whole round: AWM
(injection works, but can mislead), ExpeL (rules + cases), A-MEM (links +
evolution pay off, with token savings), Mem0 (consolidation beats
full-context on both accuracy and cost). What the papers add: injection
needs a divergence license and a token cap, and retrieval should return both
lessons *and* representative traces.

## 4. Replanning under failure and budgeted replanning

**ToolMaze (2606.05806).** Benchmark for dynamic replanning under tool
failure in Tool-Integrated Reasoning agents. Design: DAG-based topological
complexity (C1–C4) × 2×2 perturbation taxonomy (explicit/implicit ×
transient/permanent). Metrics: TSR (task success), **PRR (Perturbation
Recovery Rate — conditional probability of recovery given perturbation)**,
RC (recovery cost). Evaluated on GLM-5.1, DeepSeek-V4/V4-Pro,
Claude-Sonnet-4-6, GPT-5.5, Gemini-3.1-Pro-Preview, Qwen3.5/3.6 family,
with and without hints.

- Perturbations degrade performance across nearly all models; **sharpest
  drops under implicit semantic failures** (structurally valid but corrupted
  outputs), where **PRR plummets ~37%** — driven by over-trust in corrupted
  outputs (agents accept a plausible wrong number and continue).
- Complex topologies trap agents in futile trial-and-error loops (endless
  retries of a dead tool instead of switching or aborting).
- **Agentic fault-tolerance improves with model scale 3.66× slower than basic
  task execution** — replanning is a distinct bottleneck that scaling does
  not fix.
- Hints (prompted recovery strategies) raise PRR materially on several models
  (e.g., Gemini-3.1-Pro 37.5→56.9 PRR in one column set; DeepSeek-V4-Pro
  31.1→40.8) — i.e., *explicit recovery policy in the prompt helps*, which
  supports VAS writing recovery strategy into the task/lease contract rather
  than hoping the agent invents one.

**BRACE (2608.01428, ICML 2026).** Embodied agents (Meta Habitat,
RoboFactory, AirSim). Problem: each replan call consumes accumulated context
that grows over time; heavy-tailed replan latency misses real-time deadlines
even when success stays high — invisible to mean-latency metrics.

- Mechanism: replanning as a **budgeted control loop** — per-call decisions
  (whether to replan), mode selection, explicit **token budget Bt** and
  **latency SLO**, plus cooldown/commit windows against oscillation and
  failure-aware overrides that temporarily relax budgets after repeated
  failures. E-RECAP: cost-aware progressive token pruning that predicts token
  utility across transformer layers while preserving head/tail tokens.
- Numbers: **62–92% replan-token reduction**; SLO violation rates cut from
  **85.5–100.0% to 4.7–50.0%** where success was already saturated. In a
  hard RoboFactory setting where open-loop, frozen-plan, and no-BRACE all
  fail, BRACE+E-RECAP reaches **80.0% success with 4.6% SLO violations**.
- Critique: embodied/robotics domain, not coding agents; the deadline
  semantics transfer only loosely to VAS (VAS cares about token/cost budgets
  and stall-prevention more than real-time SLO). The *mechanics* (per-call
  budget, cooldown, failure-aware relaxation, tail-aware reporting) transfer
  well.

**COS (2612.03504).** Code as Orchestration: coordination is an executable
script (agent invocation, control flow, information exchange) run by a
runtime. On failure: diagnose from execution traces (EvoReflector builds a
diagnostic bundle, retrieves evidence from a **FactStore** of reviewed
findings that persists across rounds), then **regenerate the script** with
changes limited to the orchestration strategy — every replan is explicit in
code and traceable to a diagnosed failure.

- Results (same base model as baselines ReAct, Frontier Agent, DeepSeek
  Harness): **BrowseComp 89.65% (+2.37pp** over strongest baseline),
  **FrontierScience-Research 53.33% (+21.67pp)**.
- Round-cap ablation (50-question BrowseComp): 1 round 2.60M tokens/task →
  3 rounds 4.51M / 53.16 min → 5 rounds 5.88M / 71.65 min; **marginal return
  per additional million tokens drops from 4.2pp to 1.5pp**. This is a
  concrete diminishing-returns curve for "how many replan/revise rounds to
  allow" — exactly the evidence VAS needs to justify capping replans.

**Relevance to VAS.** Together these three validate round 1's change #1
(replan policy) and #6 (budgets) with unusual specificity: triggers (failed
check, tool failure, budget exhaustion), minimal recorded changes (COS),
per-replan token/turn budgets with diminishing-returns justification (BRACE,
COS ablation), cooldown windows to prevent oscillation (BRACE), and explicit
recovery-strategy hints (ToolMaze's hint results).

## 5. Checkable task graphs: SpaDAG, AuditCoder

**SpaDAG (2612.09018).** Spatial-reasoning VLM agents. Instead of one long
plan-execute tool chain (intermediate results undeclared, errors propagate),
translate each question into a **checkable task graph**: nodes declare inputs
and output contracts, edges encode data flow; a free-form code agent executes
node by node; **at node boundaries, tool usage and outputs are checked,
triggering revision and re-run on failure**. The compact plan also lets the
planner be improved independently by learning from execution-verified plans.

- Results: average **72.3 vs 65.2** for the strongest baseline (SpatialClaw)
  across five spatial benchmarks, same backbone (Qwen3.6-27B) and tools.
- Critique: domain is 3D spatial reasoning with specialized perception
  tools — narrow. Round 1 generalized SpaDAG into a claim about task graphs
  generally; the evidence supports the *mechanism* (node-level checks expose
  hidden errors) but not a general-purpose recommendation beyond that.

**AuditCoder (2607.29529).** Process-auditable code generation. A
**contract-annotated task graph assigns stable IDs before implementation**
and preserves code ownership through generation and assembly: the same IDs
connect each planning commitment → its code → versioned check results →
repair history. Bounded repair declares an editable scope, records any
expansion, leaves code outside the final scope unchanged, and **abstains when
no boundary is supported**.

- Results: on a 200-task APPS sample and ClassEval, "remains
  **competitive** with CodeSim" across two models under a one-round feedback
  limit; competitive on 22 exploratory cross-domain tasks. This is a
  non-win: the contribution is the audit record, not accuracy.
- Relevance: the stable-ID responsibility record is directly borrowable for
  VAS — task/lease IDs that persist from plan through implementation to
  check evidence and repair history are exactly what an append-only event
  log with `source`/IDs would give. The abstention behavior (don't claim a
  boundary you can't support) matches VAS's `needs_review` philosophy.

## 6. Contract net and coordination protocols

**LLM-MR-CNP (2608.12371).** MAS-DecStream for stream-processing offloading
in mobile edge computing (Alibaba ASI Trace-derived experiments). Extends
classical CNP with: semantic CFP formulation, progressive context
disclosure, **multi-round proposal revision**, negotiation memory, and
**deterministic validation of hard resource/QoS constraints**.

- Results: latency violations reduced to **3%**, resource overcommitment
  eliminated, **conflict-resolution rate 0.91 at 20 agents**, utility up to
  **+22% over the multi-round rule-based baseline**. A separate 25-case
  study shows model- and prompt-dependent accuracy–cost trade-offs.
- **The paper's own headline finding: multi-round refinement is the principal
  protocol-level gain; LLM assistance adds value mainly for qualitative and
  uncertain runtime context, not for the hard constraints** (which stay
  deterministic). Round 1's reading ("deterministic validation is the part
  LLM-MR-CNP found most valuable") is slightly off: the paper found
  *multi-round negotiation* most valuable and deterministic validation
  valuable as a complement. The implication for VAS is unchanged — keep hard
  constraints deterministic (leases/OCC) and put LLM judgment in proposal
  refinement rounds — but the citation should be corrected.
- Critique: edge-computing scheduling domain; 20-agent scale; the 25-case
  model study is small.

**Framework survey (2508.10146).** Compares CrewAI, LangGraph, AutoGen,
Semantic Kernel, Agno, Google ADK, MetaGPT, and the CNP/A2A/ANP/Agora
protocols. Short, non-experimental; establishes a taxonomy and flags
scalability/robustness/interoperability as open. No numbers; useful only as
a map. Round 1's "space unsettled" characterization holds.

## 7. Agent identity

- **Agent Identity Evals (2507.17257).** Proposes five metrics —
  identifiability, continuity, consistency, persistence, recovery — with
  formal definitions and small experiments (Exp 1–4). Findings: identity is
  not monolithic (persona facets degrade at different rates under
  perturbation); a counter-intuitive memory-related result in Exp 4.
  **Evidence is thin**: small experiments, exploratory correlations between
  identity stability and planning performance, no large-scale validation.
  Useful as a *checklist* for what "stable agent identity" would mean, not
  as proof that any registry design works.
- **OIDC-A (2509.25974).** A specification, not an empirical paper: extends
  OAuth 2.0/OIDC with agent identity claims, **delegation-chain validation**
  (authority flowing from users through intermediate agents), cryptographic
  **attestation** of integrity/origin/operational characteristics, and
  capability-based authorization. This is the most implementable identity
  model of the three for VAS: a lease `owner` could carry an OIDC-A-style
  agent id + delegation chain, and tool scopes map to capability claims.
- **Agent Identity URI Scheme (2601.14567).** Single independent author.
  Proposes `agent://` URIs (trust root + hierarchical capability path +
  sortable id), DHT-based capability discovery, PASEO attestation tokens.
  Evaluation is simulation-based: 100% grammar coverage on 369 production
  tools from five frameworks, 10,000-registration lookup simulation, <7µs
  parsing. No deployed system. **Weakest evidence of the trio** — direction
  (topology-independent identity, audit trails) is sound, specifics are
  unvalidated.

**Relevance to VAS.** Round 1's change #5 (persistent agent registry, leases
keyed on agent id, budgets on agent id) is directionally supported by the
Always-On *authority* axis and OIDC-A's claim structure, but the identity
literature itself is early-stage. Recommendation: adopt a stable agent id +
role + scope record now (cheap, enables audit), model it loosely on OIDC-A
claims, and do **not** build DHT/URI-scheme infrastructure.

## 8. Planning strategies and multi-agent economics (web research)

**Anthropic's multi-agent post — round 1's numbers verified verbatim.**
Fetched the live post: multi-agent (Opus 4 lead + Sonnet 4 subagents)
outperformed single-agent Opus 4 by **90.2% on their internal research eval**
for breadth-first queries (internal eval, not public — cannot be
independently checked). On BrowseComp, three factors explain 95% of
performance variance and **token usage alone explains 80%**. Agents use
**~4× chat tokens; multi-agent ~15×**. Also verified: parallel tool calling
cut research time up to 90%; rewriting bad tool descriptions cut task
completion time 40%; rainbow deployments; end-state evaluation for
state-mutating agents; subagent outputs to filesystem to avoid telephone
game; synchronous subagent execution as an acknowledged bottleneck.

**Independent evidence for and against multi-agent gains (found this round,
abstract-read only):**

- *Towards a Science of Scaling Agent Systems* (2512.08296, Kim et al.,
  Dec 2025): 260 configurations, 6 benchmarks, 5 architectures (single +
  independent/centralized/decentralized/hybrid), 3 LLM families, tools/prompts/
  compute standardized. Predictive model R²=0.373 (0.413 with task-grounded
  capability metric). Findings: a **capability-saturation effect** —
  coordination yields diminishing returns once single-agent baselines are
  strong; **tool-heavy tasks incur multi-agent overhead**; architectures
  **without centralized verification propagate errors more**; relative
  performance vs single-agent ranges from **+80.8% (decomposable financial
  reasoning) to −70.0% (sequential planning)**. Best architecture identified
  for 87% of held-out configurations.
- *Single-Agent LLMs Outperform MAS on Multi-Hop Reasoning Under Equal
  Thinking Token Budgets* (2604.02460, Tran & Kiela, Apr 2026):
  information-theoretic argument (Data Processing Inequality) that single
  agents are more information-efficient at fixed reasoning-token budget;
  empirically, single-agent systems **consistently match or outperform MAS on
  multi-hop reasoning when tokens are held constant** (Qwen3,
  DeepSeek-R1-Distill-Llama, Gemini 2.5), and identifies **artifacts in
  API-based budget control (notably Gemini 2.5) that inflate apparent MAS
  gains**. Caveats: reasoning tasks, not tool-using agentic work; two
  authors; preprint.
- Net effect on round 1's synthesis point 6 ("multi-agent pays only for
  read-parallelism"): **strengthened**. Anthropic's own data (tokens explain
  80% of variance; 15× cost) plus two independent controlled studies saying
  architecture gains are mostly compute/context effects and that alignment
  with task structure decides everything. There is now no serious empirical
  support for multi-agent as a general upgrade.

**Planning-strategy ablations (Planning-as-Routing, 2609.38108; abstract
read).** Four benchmarks, three LLMs. LLM declares one of four planning
modes (Predefined/Sequential/Hierarchical/Search); a deterministic router
dispatches to a pattern-specific executor. Findings directly relevant to VAS:

- **Generic Plan+ReAct preserves the agent's own declared plan structure in
  only 22–45% of trajectories** — agents don't follow their own plans.
  This is the strongest available evidence for round 1's "plan-as-artifact
  outside the agent" position: the plan must be enforced by harness/queue
  structure (VAS's `task next` over a persisted plan), not by the agent's
  intentions.
- Pattern-specific executors raise task success **0.48→0.92 (ALFWorld)** and
  **0.36→0.44 (SWE-bench Verified)** over Plan+ReAct — faithful execution of
  a structured plan beats free-form interleaving, even on real coding
  benchmarks.
- No single best mode: Search wins ALFWorld, Hierarchical wins SWE-bench,
  and the winner varies by model within a benchmark; LLMs don't reliably
  select the best mode. Supports VAS keeping planning-mode choice as a
  human/issue-level decision rather than an agent-autonomous one.

**Chroma Context Rot — methodology verified.** Fetched the full report
(July 2025, Hong/Troynikov/Huber): **18 LLMs** (GPT-4.1, Claude 4, Gemini
2.5, Qwen3 families, thinking and non-thinking modes), four controlled
experiments holding task complexity constant while varying input length:
extended NIAH with (a) needle-question semantic similarity (cosine across 5
embedding models), (b) 0/1/4 distractors, (c) needle-haystack similarity,
(d) structured vs shuffled haystacks; plus LongMemEval (306 cleaned prompts,
~113k tokens full vs ~300 tokens focused) and a Repeated Words replication
task up to 10,000 words. Findings: performance degrades with length across
all models; **lower needle-question similarity degrades faster**; a single
distractor already hurts and four compound it, non-uniformly; **shuffled
haystacks outperform logically structured ones** (all 18 models); LongMemEval
shows a large focused-vs-full gap (retrieval-plus-reasoning in one call is
much harder than reasoning alone); Claude models abstain most under
ambiguity, GPT models hallucinate most confidently. Round 1's characterization
was accurate; the strongest VAS-relevant datum is the LongMemEval
focused/full gap: **injecting the relevant slice (~300 tokens) instead of the
full store (~113k) is the difference between a working and a degraded
system.**

## Evidence table (round 1's load-bearing claims)

| Round 1 claim | Source | What the paper actually says | Strength |
| --- | --- | --- | --- |
| MAST: 1,600+ traces, 7 frameworks, 14 modes/3 clusters, κ=0.88 | 2503.13657 | Verified: 1,642 traces, 7 frameworks, κ=0.88 (15-trace IAA study), LLM judge κ=0.77/0.79 OOD; failure rates 41–86.7% per framework | Strong (small IAA sample is the weak point) |
| Topology associated with failure type (χ²=409.9); diagnosis F1 "roughly doubles" | 2610.10126 | χ² verified. "Doubles" true only for gpt-mini + ground-truth topology (0.173→0.350); predicted-topology pipeline 0.346 ≈ trace-only gpt-5.4's 0.372; absolute F1 low; cost ~6% is the real win | Weakened as stated; mechanism confirmed |
| Always-On: 435 works, governance lags accumulation, 6 axes, 10-stage lifecycle | 2606.30306 | Verified + counts: retrieve 269/write 200 vs rollback 27; authority rarest axis (72); no work reports recovery success/cost; authors call counts "scoping estimates" | Strong direction, self-declared scoping caveat |
| Memory poisoning propagates; defenses exist | 2604.16548 | Verified: 6 phases, 4 objectives; retrieved memory can override instructions (control-flow attack); VMG = 5 primitives with metrics; defenses fragmented, none universally validated | Medium (analysis paper, no defense benchmarks) |
| Storage→Reflection→Experience pipeline | 2605.06716 | Verified verbatim; frontier = active exploration + cross-trajectory abstraction | Medium (framework paper, no numbers) |
| ToolMaze: PRR −37% under implicit failures; fault-tolerance scales 3.66× slower | 2606.05806 | Verified; ~10 models; hints improve PRR; complex topologies cause retry loops | Strong |
| Replanning context grows → heavy-tailed latency; budget it | 2608.01428 | Verified + numbers: 62–92% token cut, SLO violations 85.5–100%→4.7–50%, hard setting 80% success @4.6% violations | Strong mechanism, embodied-domain caveat |
| COS: diagnose→regenerate orchestration, fact store across rounds | 2612.03504 | Verified; BrowseComp 89.65% (+2.37pp), FrontierScience 53.33% (+21.67pp); round-cap marginal returns 4.2→1.5pp per M tokens | Strong |
| SpaDAG: checkable task graphs expose hidden errors | 2612.09018 | Verified mechanism (node contracts, boundary checks, revise/re-run); 72.3 vs 65.2 avg — but spatial-reasoning VLM domain only | Medium (narrow domain; round 1 over-generalized) |
| AuditCoder: responsibility-preserving task graphs | 2607.29529 | Verified mechanism (stable IDs, versioned checks, bounded repair, abstention); results "competitive with CodeSim", not better | Weak-medium (non-win; contribution is the record) |
| LLM-MR-CNP: deterministic validation most valuable | 2608.12371 | **Corrected**: paper's headline is multi-round refinement as principal gain (conflict resolution 0.91 @20 agents, +22% utility, 3% latency violations); deterministic validation is a complement; LLM adds value for qualitative context | Medium (edge-computing domain) |
| Anthropic: +90.2%, 4×/15× tokens, 80% variance | Anthropic post | Verified verbatim; internal eval for the 90.2%; now independently corroborated by 2512.08296 and 2604.02460 that gains are compute/alignment effects | Strong (with "internal eval" caveat) |
| Context rot: 18 models, degrades with length, distractors compound | Chroma | Verified with full methodology; strongest VAS datum = LongMemEval focused (~300 tok) vs full (~113k tok) gap | Strong |
| AWM: memory system should inject lessons (+24.6/+51.1%) | 2409.07429 | Verified, **plus hazard round 1 missed**: injected workflows can mislead (action F1 below baseline; agents must learn to diverge) | Strong with caveat |
| ExpeL: rules + cases retrieval improves with experience | 2308.10144 | Verified; modest numbers (HotpotQA ~40% R3; ExpeL+Reflexion best at 59.0–64.2%) | Medium |
| A-MEM: linking + evolution pay off | 2502.12110 | Verified: LOCOMO F1 3.45 (+35% vs LoCoMo baseline, +192% vs MemGPT), 85–93% token reduction | Medium-strong |
| Mem0: consolidation beats full context on accuracy and cost | 2504.19413 | Verified: 26% rel. over OpenAI memory, 91% p95 latency cut, >90% token savings (LOCOMO) | Medium-strong (single benchmark) |
| Confidence ±0.1 arithmetic | — | No paper validates or contradicts it; remains a local heuristic | Unchanged (heuristic) |

## Verdict on round 1's 8 proposed changes

1. **Replanning policy (replan trace type, 4 triggers, budgeted).**
   **Supported — strong.** ToolMaze (replanning is a distinct bottleneck,
   scaling doesn't fix it, hints help), BRACE (per-call token budget,
   cooldown, failure-aware relaxation), COS (diagnose→minimal recorded
   regeneration; marginal-return curve justifies a round cap). Add: explicit
   recovery strategies in the task contract (ToolMaze hint results) and a
   diminishing-returns-based cap (COS: returns fall 4.2→1.5pp per M tokens).
2. **Task granularity: `check` field, independently verifiable to be
   claimable.** **Supported — strong.** SpaDAG (node-level checks),
   AuditCoder (versioned check results per responsibility ID), Anthropic/
   CrewAI (round 1). New evidence: Planning-as-Routing shows agents preserve
   their own declared plan in only 22–45% of trajectories — the check must be
   harness-enforced, not agent-self-reported.
3. **Lesson retrieval: inject top-k at claim time, consolidate, executable
   checks.** **Supported — with two amendments.** AWM validates injection
   (+24.6/+51.1%) but documents that injected guidance can mislead — add a
   divergence license and token caps; ExpeL validates returning cases
   (traces) alongside rules; A-MEM/Mem0 validate consolidation passes with
   measured accuracy *and* token savings. Executable-checks idea (Voyager)
   was not re-verified this round — keep as design taste, not evidence.
4. **Acceptance/verification gate with evidence, clean-context reviewer,
   MAST labels.** **Supported — strong.** MAST: verification cluster is the
   largest failure family (FM-3.2 ~23.5% alone); Scaling-Agent-Systems:
   absence of centralized verification propagates errors; Anthropic:
   end-state evaluation. MAST's label set + LLM-judge recipe (κ=0.77) is
   directly reusable for labeling VAS failures.
5. **Persistent agent identity registry.** **Direction supported, evidence
   thin.** OIDC-A gives an implementable claim/delegation/attestation
   structure; Always-On's authority axis motivates it; but Agent Identity
   Evals is small-scale and the URI scheme is single-author simulation.
   Adopt stable id + role + scope now; skip DHT/URI infrastructure.
6. **Per-task budgets (turns/cost), exhaustion triggers replan or blocked.**
   **Supported — strong.** BRACE is the mechanism blueprint; Anthropic's
   effort-scaling rules and COS's round-cap ablation supply the calibration
   logic; ToolMaze says budget the replanning itself.
7. **Topology: keep single-pool write claiming; delegation briefs per child;
   optional read-only specialist roles.** **Supported.** MAST interventions
   (topology changes reduced failure modes more than prompts, though success
   gains were model-dependent); Scaling-Agent-Systems (+80.8% to −70% by
   task-architecture alignment; tool-heavy tasks incur multi-agent overhead);
   Tran & Kiela (gains vanish under matched token budgets — so delegation
   quality and task fit, not agent count, are the levers). Read-only
   reviewers/researchers remain consistent with all of it.
8. **Context-rot hygiene: capped lesson injection, summarized traces, event
   log as interrogation substrate.** **Supported — strong.** Chroma's
   LongMemEval focused-vs-full gap is the single most direct empirical
   justification for capped, relevance-filtered injection anywhere in VAS.

**Corrections to round 1 to carry forward:** (a) the topology-diagnosis
"doubles F1" claim needs the gpt-mini/ground-truth qualifier; (b)
LLM-MR-CNP's headline gain is multi-round refinement, not deterministic
validation per se; (c) SpaDAG's evidence is domain-narrow (spatial VLM
reasoning); (d) AuditCoder is a "competitive" result — cite it for the
responsibility-record mechanism, not for performance.

## Sources

Papers read in full this round (arXiv PDF → pdftotext): 2503.13657,
2610.10126, 2606.30306, 2605.06716, 2602.06052, 2604.16548, 2606.05806,
2608.01428, 2612.03504, 2612.09018, 2607.29529, 2608.12371, 2508.10146,
2507.17257, 2509.25974, 2601.14567, 2308.10144, 2409.07429, 2502.12110,
2504.19413, 2505.22101, 2310.08560.

Web sources fetched this round: Anthropic, "How we built our multi-agent
research system" (<https://www.anthropic.com/engineering/multi-agent-research-system>);
Chroma, "Context Rot" (<https://research.trychroma.com/context-rot>).

Abstract-only (found via web search, not read in full): Kim et al.,
"Towards a Science of Scaling Agent Systems" (<https://arxiv.org/abs/2512.08296>);
Tran & Kiela, "Single-Agent LLMs Outperform Multi-Agent Systems on Multi-Hop
Reasoning Under Equal Thinking Token Budgets"
(<https://arxiv.org/abs/2604.02460>); Oota et al., "Do LLM Agents Execute
the Plans They Declare?" (<https://arxiv.org/abs/2609.38108>).

Still inaccessible: Smith 1980 Contract Net (IEEE paywall); Hearsay-II 1980
(not re-attempted). No content is attributed to either beyond round 1's
corroborated descriptions.
