---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Academic Agent Research: Two-Layer Storage and Accountability

A survey of the scholarly literature on how LLM-agent researchers have
approached the problem cluster addressed by VAS's two-layer design
([Vision](vision.md), [Sync Design](sync-design.md), [Planning](planning.md)):
a rich **local** knowledge graph (tasks, traces, lessons, review state,
PR annotations, derived metrics) plus a **remote accountability
projection** (GitHub issues/PRs, Asana tasks/milestones/projects) that is
a coarsening of the local graph, with configurable projection granularity,
template plans, a local raw appendix, a primary/secondary synthetic-event
cascade, parallel multi-model review runs, and a VSM framing in which the
remote tracker is the algedonic / S3-audit interface.

## Method and evidence quality

Sources are primary: arXiv abstract pages (read via the arXiv export API),
Crossref-verified DOIs, and publisher pages. Every claim below carries an
arXiv ID, DOI, or URL. **No paper was read in full text**; all findings
rest on abstracts (marked implicitly — everything here is "abstract
level") except where a publisher page or Crossref record was consulted
directly. Two items (the MAO process-model paper, the MCP and A2A
specifications) could not be reduced to a verified DOI and are cited by
URL with that caveat. Where the literature is silent or contradictory,
that is stated rather than smoothed over. Searches ran December 2026;
2024–2026 work is preferred, with foundational earlier work included where
it originates an idea.

The VAS design being grounded is described in this repo's
[vision.md](vision.md) and [sync-design.md](sync-design.md); the design
targets named in the task brief (two-layer storage, accountability
projection, granularity control, template plans, raw appendix, event
cascade, parallel review, VSM algedonic framing) are referred to by those
names below.

---

## 1. Hierarchical / two-tier memory and knowledge architectures

**Academic approach.** The dominant pattern is OS-inspired tiering: a fast,
small, in-context tier and a slow, large, external tier with explicit data
movement between them. MemGPT (arXiv:2310.08560) formalizes this as
"virtual context management," moving data between memory tiers and using
interrupts for control flow — the direct ancestor of nearly all agent
memory systems. Surveys now organize the field around a
write–manage–read loop with taxonomies over temporal scope, substrate, and
control policy (arXiv:2603.07670; earlier: arXiv:2404.13501).

Consolidation is the second recurring mechanism. Generative Agents
(arXiv:2304.03442) synthesizes raw observation memories into
higher-level reflections over time — the origin of the "raw store +
distilled store" pattern. Reflexion (arXiv:2303.11366) keeps reflective
text in an episodic buffer that changes later behavior — the academic
ancestor of VAS's lessons. HiMem (arXiv:2601.06377) builds an explicit
two-level hierarchy (episode memory ↔ note memory) with conflict-aware
reconsolidation that revises stored knowledge from retrieval feedback.
MemoryBank (arXiv:2305.10250) adds Ebbinghaus-curve decay: memories fade
unless reinforced. A-Mem (arXiv:2502.12110, NeurIPS 2025) organizes
memories as a Zettelkasten-style interconnected note network where adding
a memory can trigger updates to older ones ("memory evolution"). Voyager
(arXiv:2305.16291) stores reusable *executable* skills in a growing skill
library with self-verification at skill-creation time.

**Mapping to VAS.** The local-rich / remote-coarse split is consistent
with the tiered-memory consensus (MemGPT; arXiv:2603.07670), but with an
important difference the literature does not cover: academic tiers exist
to serve *one agent's retrieval efficiency*, whereas VAS's remote layer
exists to serve *organizational accountability* — a different consumer
with different fidelity requirements. No surveyed paper designs a
second tier as a human/organizational projection; this is a genuine gap
VAS occupies (see §2, §4). Two concrete suggestions emerge:

- HiMem's conflict-aware reconsolidation (arXiv:2601.06377) and A-Mem's
  memory evolution (arXiv:2502.12110) suggest VAS's local graph should
  let new traces/lessons *revise* older derived state, not only append —
  the current design's append-only traces plus versioned tasks partially
  does this; the lesson-confidence mechanism is the decay analogue.
- MemoryBank's forgetting curve (arXiv:2305.10250) argues for an explicit
  decay/reinforcement policy on lessons; VAS's confidence scores
  (+0.1/−0.1 per AGENTS.md) are a hand-rolled version of this, but no
  decay-on-age exists. Worth considering.

## 2. Projection / summarization of agent state for external consumption

**Academic approach.** This cluster is younger than the memory cluster.
The closest structural analogue to VAS's projection is GraphRAG
(arXiv:2404.16130, "From Local to Global"): an LLM builds an entity
knowledge graph, then *pregenerates community summaries at multiple
granularity levels*, and answers global questions by map-reducing over
those summaries. That is precisely "a rich internal graph plus
precomputed coarsenings at configurable granularity" — the strongest
academic validation of VAS's projection-granularity knob, though its
purpose is query answering, not accountability.

For agent traces specifically: AgentTrace (arXiv:2602.10133, AAAI 2026
workshop) argues structured runtime logging across operational /
cognitive / contextual surfaces is a *foundational layer for
accountability*, not just debugging. Act*ONOMY (arXiv:2605.13625,
NeurIPS 2026) builds a grounded-theory taxonomy (10 actions / 46
subactions / 120 leaf categories) plus an analysis pipeline to make
unstructured agent trajectories interpretable at scale — i.e., it
standardizes the *vocabulary* a projection should use. A lifecycle
survey of agent log analysis (arXiv:2611.23281, 90 studies 2024–2026)
finds a cautionary result: "detailed logs do not necessarily provide
sufficient evidence" and "structural uniformity does not guarantee
semantic equivalence" — pushing more structured events to a tracker does
not by itself produce auditability.

**Mapping to VAS.** Validates: (a) coarsening via precomputed summaries
at multiple levels (GraphRAG, arXiv:2404.16130); (b) treating the local
trace store as the authoritative substrate and projections as derived
views (arXiv:2602.10133; arXiv:2606.04990, §4). Challenges: the
arXiv:2611.23281 finding means VAS's projection must carry *evidence
links* (pointers into the local store), not merely status fields, or the
remote tracker becomes a uniform-but-unverified surface. Act*ONOMY
suggests annotating projected events with a shared behavioral taxonomy so
the remote side is machine-interpretable, not just human-readable.

## 3. Task decomposition, delegation, and orchestration

**Academic approach.** The planning survey (arXiv:2402.02716) taxonomizes
the field into Task Decomposition, Plan Selection, External Module,
Reflection, and Memory. Planning-as-routing appears in HuggingGPT
(arXiv:2303.17580): an LLM controller decomposes a request, selects
specialist models by function description, executes subtasks, and
summarizes — delegation by capability description, the ancestor of
today's agent-routing. Tree of Thoughts (arXiv:2305.10601) establishes
explicit search over intermediate steps with lookahead/backtracking.
TaskWeaver (arXiv:2311.17541) is code-first: requests become executable
code over a plugin catalog with dynamic plugin selection. A workflow
survey (arXiv:2508.01186, IEEE ICAIBD 2025,
doi:10.1109/ICAIBD64986.2025.11082076) compares 20+ orchestration
systems and argues structured workflows are what make agents
"scalable, controllable, and secure." A graph-augmented-agents survey
(arXiv:2507.21407) categorizes graph use across planning, memory, and
tool use, including "plan as a graph" decomposition.

**Mapping to VAS.** VAS's *template plans* (recurring sub-step sets) sit
in the Plan Selection / workflow-reuse corner of the taxonomy
(arXiv:2402.02716) and match the workflow-survey's controllability
argument (arXiv:2508.01186). Voyager's skill library (arXiv:2305.16291)
is the closest precedent for templated, self-verified reusable procedure:
skills are stored *as executable, verified artifacts*, not prose — a
suggestion for VAS templates (each template instantiation could carry a
verification checklist drawn from the acceptance criteria, per AGENTS.md).
HuggingGPT-style routing (arXiv:2303.17580) validates routing sub-steps
to heterogeneous models — which VAS already does implicitly via
multi-model review (§9).

## 4. Accountability, audit, provenance, and traceability

**Academic approach.** This is the cluster that most directly addresses
VAS's design, and it converged on VAS's shape. The survey "From Agent
Traces to Trust" (arXiv:2606.04990, v6 Oct 2026) defines **execution
provenance as a typed graph of an agent run** and **evidence tracing as
its projection onto evidence-support relations** — i.e., the field's own
framing is *full graph internally, projection externally*, with a
six-dimensional taxonomy including "tracing granularity and timing." Its
identified gaps: no benchmark evaluates the complete provenance chain,
and tamper-evident/attested traces are rare.

Concrete systems: AgentTrace (arXiv:2602.10133) — runtime structured
logging as an accountability foundation. NovaFabric (arXiv:2609.12582) —
tamper-evident, replayable "Run Capsules" sealed with DSSE signatures,
RFC 3161 timestamps, Merkle logs, and redaction attestations, built from
OpenTelemetry + in-toto + W3C PROV; notably, its own evaluation found
only 2/10 tool-using workloads fully replayable and completeness of
0.652 on declared streams — audit-grade evidence is hard. Soei
(arXiv:2610.39468) — an acknowledgement-aware event schema, a
hash-chained local ledger (20% of raw size, ~126k events/s verification),
a W3C PROV-aligned graph, and a verification layer that "keeps a claim of
completion apart from proof." Its empirical study of 45 real coding-agent
sessions (102k records) found **23.4% of code-editing episodes end with
no independent check after the last edit, and 57.8% of agent-marked-done
todos had no proof between edit and completion**.

**Mapping to VAS.** Strongest validation in the survey: arXiv:2606.04990's
graph-plus-projection framing is essentially VAS's two-layer design
stated as a research framework, and its "tracing granularity" dimension
maps onto VAS's configurable projection granularity. Soei's
completion-vs-proof separation (arXiv:2610.39468) independently motivates
VAS's evidence-gated closure (acceptance-criteria audit before closing,
AGENTS.md) and suggests the projection should carry proof pointers, not
just statuses. The tamper-evidence gap (arXiv:2606.04990; arXiv:2609.12582)
is a challenge: VAS's local SQLite store is mutable by design and the
sync design explicitly rejects heavier machinery; a hash chain over the
append-only trace/lesson tables (Soei-style, arXiv:2610.39468) would be
cheap insurance and is worth a design note.

## 5. Event-driven / process-aware agents and event logs

**Academic approach.** Weakest and most fragmented cluster. On the agent
side: a lifecycle survey of agent log analysis (arXiv:2611.23281) covers
logging → structuring → mining and finds cross-stage dependencies and
evidence-alignment failures (see §2). On the LLM-plus-event-log side, a
survey covers LLM techniques (fine-tuning, RAG, in-context learning) for
*security* event logs (arXiv:2502.00677) — related machinery, different
domain. The closest architectural relative is the Semantic Consensus
Framework (arXiv:2604.16339): process-aware middleware for enterprise
multi-agent systems with a Process Context Layer, a Semantic Intent
Graph, conflict detection, a consensus-resolution protocol, and a
governance audit-trail layer; it reports that ~79% of enterprise MAS
failures originate in specification and coordination rather than model
capability, and that its process-aware middleware was the only approach
achieving 100% workflow completion across 600 runs (single-author
preprint; treat the numbers as indicative, not established). MAO
(IEEE Transactions on Services Computing 2025,
https://www.computer.org/csdl/journal/sc/2025/06/11172336 — URL only,
DOI not verified) uses multi-agent LLMs to generate process models from
event logs.

The foundational frame is process mining itself: van der Aalst's
event-log-as-shared-truth and conformance-checking tradition
(*Process Mining: Data Science in Action*, Springer,
doi:10.1007/978-3-662-49851-4) — checking observed behavior against a
prescribed model is exactly what VAS's S3* diff-against-acceptance-criteria
audit is, transposed from process reality to agent reality.

**Mapping to VAS.** VAS's primary/secondary synthetic-event cascade has
no direct academic analogue found; the nearest is AEMA's
"process-aware and auditable" evaluation framework (arXiv:2601.11903,
AAAI 2026 workshop). The conformance-checking analogy (doi:10.1007/978-3-662-49851-4)
is the best scholarly grounding for the cascade: the remote tracker is
the *conformance target*, and divergence between local graph and remote
projection is the "fitness" signal that should trigger algedonic
escalation. arXiv:2604.16339's intent-divergence finding supports
treating cross-tracker semantic drift (same task, different meaning in
GitHub vs Asana) as a first-class failure class, which VAS's sync design
partially handles via `needs_review` records.

## 6. Human oversight, escalation, and human-in-the-loop

**Academic approach.** A position paper accepted at NeurIPS 2026 argues
current agent designs actively *push humans out of the loop* and degrade
the cognitive skills oversight requires; it calls for designing
affordances and organizational protocols that support overseers' situated
goals and counteract skill atrophy (arXiv:2608.23642, Mitchell, Ghosh,
Passi et al.). An ACL 2026 Findings survey structures the field around
human feedback, interaction types, orchestration, and communication in
LLM human-agent systems (arXiv:2505.00753). The most actionable empirical
result: a 48-participant, 192-session study of oversight strategies for
computer-use agents (arXiv:2604.04918) found oversight strategy affected
exposure to problematic actions but *not* users' ability to intervene —
because control arrives "too early or too late" (timing mismatch), and
because **front-loading oversight into an approved plan constrained
unplanned actions but left unlisted safeguards unaddressed, while upfront
approval inhibited runtime scrutiny**. Foundational: Amershi et al.'s
design guidelines for human-AI interaction (CHI 2019,
doi:10.1145/3290605.3300297).

**Mapping to VAS.** Validates the human-as-S5 framing and the need for a
dedicated escalation channel (arXiv:2608.23642; arXiv:2505.00753).
Challenges any design that treats the remote tracker as a *place where
approvals happen*: arXiv:2604.04918 shows plan-level approval is
insufficient and can suppress runtime scrutiny. VAS's algedonic framing
is actually well-suited to the fix — the remote tracker should surface
*decision-critical moments* (blocked leases, needs_review records,
acceptance-criteria failures) as spike events with timing alignment, not
serve as a static status board the human polls. This is a concrete design
implication: projection granularity should be *event-triggered* at
algedonic thresholds, not only periodic.

## 7. Knowledge-graph-augmented LLM agents ("two layers of graphs")

**Academic approach.** GraphRAG (arXiv:2404.16130) builds an entity KG
plus community summaries for corpus-level sensemaking. Zep/Graphiti
(arXiv:2501.13956) is a *temporal* knowledge graph for agent memory that
fuses unstructured conversation with structured business data while
maintaining historical relationships — it reports beating MemGPT on DMR
(94.8% vs 93.4%) and up to +18.5% accuracy on LongMemEval with 90% lower
latency. HippoRAG (arXiv:2405.14831, NeurIPS 2024) uses an LLM-built KG
plus Personalized PageRank to emulate hippocampal indexing, outperforming
RAG on multi-hop QA by up to 20% at 10–30× lower cost than iterative
retrieval; HippoRAG 2 (arXiv:2502.14802, ICML 2025) extends this to
factual + sense-making + associative memory. Mem0 (arXiv:2504.19413)
shows a graph-memory variant giving ~2% further gain over flat memory at
91% lower p95 latency and >90% token savings vs full-context. A-Mem
(arXiv:2502.12110) and the GLA survey (arXiv:2507.21407) complete the
picture: graphs as the substrate for planning, memory, and tool use.

**Mapping to VAS.** Validates the local rich graph as the right
substrate: temporal KGs (arXiv:2501.13956) match VAS's need to keep
*historical* task/trace state (leases, versions, needs_review history),
and PPR-style retrieval over KGs (arXiv:2405.14831; arXiv:2502.14802)
is a proven retrieval mechanism for the local appendix. The "two layers
of graphs" reading — raw episode graph above, distilled/summary graph
below — is exactly GraphRAG's entity-graph/community-summary split
(arXiv:2404.16130) and HiMem's episode/note split (arXiv:2601.06377).
One caution from the same literature: graph construction costs real LLM
calls (Lightfoot, arXiv:2611.11010, reports indexing-cost comparisons
against HippoRAG 2); VAS's derived-metrics layer should budget for
graph-maintenance cost, not treat it as free.

## 8. Multi-agent coordination and protocols

**Academic approach.** The failure-mode evidence is the strongest
result: MAST (arXiv:2503.13657, Cemri et al., incl. Stoica/Gonzalez/Zaharia)
annotates 1600+ traces across 7 MAS frameworks and derives a 14-mode
taxonomy (κ=0.88) in three clusters: system design issues,
**inter-agent misalignment**, and **task verification** — with the
finding that MAS performance gains on benchmarks are often minimal.
Semantic Consensus (arXiv:2604.16339) independently attributes ~79% of
enterprise failures to specification/coordination. On protocols, an
orchestration survey (arXiv:2601.13671) formalizes MCP (tool/context
access) and A2A (peer coordination, negotiation, delegation) as
complementary layers of an "interoperable communication substrate"
enabling "auditable and policy-compliant" coordination. The A2A protocol
itself has no canonical arXiv paper (spec: https://a2a-protocol.org,
Linux Foundation); its security has been systematically analyzed —
11 specification-level vulnerabilities found by A2ABreak
(arXiv:2609.10871), plus threat-modeling work (arXiv:2504.16902) and
data-protection critiques (arXiv:2505.12490). MCP likewise has no
canonical academic paper; security characterizations of MCP server
packages exist (arXiv:2612.16868). The foundational delegation pattern
remains the Contract Net Protocol (Smith 1980, IEEE Transactions on
Computers, doi:10.1109/TC.1980.1675516 — Crossref-verified): task
broadcast, bid, award — the ancestor of VAS's lease-based task claiming.

**Mapping to VAS.** MAST's three failure clusters map cleanly onto VAS
machinery: system design ↔ the orchestration layer itself;
inter-agent misalignment ↔ sync conflicts and `needs_review` records;
task verification ↔ the parallel review runs and S3* audit. The
literature says verification and misalignment are where MAS actually
die (arXiv:2503.13657), which validates investing in both rather than in
more agents. Contract-net lineage (doi:10.1109/TC.1980.1675516)
validates leases as the modern instantiation of bid/award. The A2A
security findings (arXiv:2609.10871; arXiv:2505.12490) are a caution for
the cascade: any synthetic-event delegation *across* tracker boundaries
inherits protocol-level trust problems (identity loss in delegation
chains, unattested capability claims) — VAS should keep its cascade
events internally attested (signed/hashed) rather than trusting remote
echoes.

## 9. Ensemble / parallel multi-model verification and review

**Academic approach.** Positive results: multiagent debate improves
factuality and reasoning (arXiv:2305.14325, Du et al.); Mixture-of-Agents
layers multiple LLMs and beat GPT-4o-mini-class baselines on AlpacaEval
2.0 (arXiv:2406.04692); ChatEval uses a multi-agent referee panel to
mimic human evaluation committees (arXiv:2308.07201); Agent-as-a-Judge
evaluates *processes*, not just outcomes, matching human-eval reliability
on the DevAI benchmark (arXiv:2410.10934) — the academic basis for
trace-level rather than artifact-level review.

Critical counter-evidence: a controlled study of homogeneous debate
teams (arXiv:2605.00914, ACM AI & Agentic Systems,
doi:10.1145/3786335.3813137) finds sycophantic conformity (modal
adoption up to 85.5%), contextual fragility (correct reasoning
destabilized up to 70% of the time), consensus collapse (voting discards
correct answers present in the pool, oracle gap up to 32.3 pp), and
2.1–3.4× token cost — with **isolated self-correction beating unguided
homogeneous debate** on cost-accuracy. AgentAuditor (arXiv:2602.09341)
shows that aggregating via majority vote is brittle under "confabulation
consensus" (correlated biases converging on the same wrong rationale),
and that organizing traces into a reasoning tree and adjudicating at
*branch-level divergence points* beats both majority vote and LLM-as-judge.

**Mapping to VAS.** This cluster both validates and sharpens the
parallel multi-model review design. Validates: process-level review
(arXiv:2410.10934) and committee-style multi-model evaluation
(arXiv:2308.07201; arXiv:2406.04692). The **asymmetric cross-model**
choice is exactly what the counter-evidence demands: the failure modes
in arXiv:2605.00914 and the confabulation-consensus problem in
arXiv:2602.09341 arise from *homogeneous* reviewers; heterogeneous
models decorrelate biases. Challenges: (a) naive aggregation of parallel
review verdicts (majority/consensus) is not supported — VAS should
aggregate by comparing divergences at specific points (AgentAuditor's
localized verification, arXiv:2602.09341), i.e., the projection should
record *where reviewers disagreed and on what evidence*, not a score;
(b) review runs are expensive (arXiv:2605.00914) and need a budget
policy; (c) Soei's field data (arXiv:2610.39468: 23.4% of edit episodes
end unchecked) says the *existence* of a review channel is not enough —
review must be gated into the completion path.

---

## Synthesis: what the literature does to VAS's design

### Validated

1. **Two-layer graph + projection is the field's own emerging frame.**
   Execution provenance as "a typed graph of an agent run" with evidence
   tracing as "its projection" (arXiv:2606.04990) is VAS's architecture
   stated as research vocabulary; GraphRAG's entity-graph/community-summary
   split (arXiv:2404.16130) and HiMem's episode/note hierarchy
   (arXiv:2601.06377) are its memory-side precedents. Configurable
   projection granularity has direct precedent in GraphRAG's
   multi-level community summaries.
2. **Rich local store with consolidation is standard practice**
   (arXiv:2310.08560; arXiv:2304.03442; arXiv:2501.13956; arXiv:2502.12110),
   and lessons-style verbal reinforcement works (arXiv:2303.11366).
3. **Leases/delegation have a 45-year lineage** (contract net,
   doi:10.1109/TC.1980.1675516) and remain the right primitive.
4. **Process-level (not outcome-level) review is the right granularity**
   (arXiv:2410.10934; arXiv:2602.10133).
5. **Cross-model, asymmetric review is the supported ensemble form**;
   the literature actively warns against homogeneous panels
   (arXiv:2605.00914; arXiv:2602.09341).
6. **Verification and coordination are where agent systems actually
   fail** (arXiv:2503.13657; arXiv:2604.16339) — validating VAS's
   investment in audit, sync-conflict handling, and review over
   orchestration cleverness.

### Challenged

1. **Status-only projections are not accountability.** Structured,
   uniform event streams can still lack evidence (arXiv:2611.23281), and
   agents mark work complete without proof 57.8% of the time
   (arXiv:2610.39468). The remote projection must carry pointers to
   local evidence, and completion claims must be gated on proof.
2. **Plan-centric oversight is insufficient.** Approved plans inhibit
   runtime scrutiny and leave unlisted safeguards unaddressed; oversight
   succeeds or fails on *timing* (arXiv:2604.04918). The algedonic
   channel should be event-triggered at decision-critical moments, not a
   polling surface.
3. **Consensus aggregation of parallel reviews is not supported.**
   Majority/panel voting collapses under correlated bias
   (arXiv:2602.09341; arXiv:2605.00914). VAS's parallel review runs need
   divergence-point adjudication and recorded disagreement evidence.
4. **Tamper-evidence is a real gap.** The provenance survey finds almost
   no attested/tamper-evident tracing (arXiv:2606.04990); audit-grade
   evidence is hard but specified (arXiv:2609.12582; hash-chained ledger
   in arXiv:2610.39468). VAS's mutable SQLite store has no such
   protection today.
5. **Human oversight capacity degrades** without deliberate support
   (arXiv:2608.23642) — a reason the S5 human must be given spike
   events with enough context to judge, not a dashboard to maintain.

### Gaps where VAS is ahead (or ungrounded)

- **No surveyed work makes an external organizational tracker the
  accountability projection of an agent's internal state.** The closest
  are process-aware middleware (arXiv:2604.16339) and orchestration
  governance (arXiv:2601.13671), neither of which quotients a rich local
  graph into human tools. VAS's specific contribution — tracker-as-
  quotient, tracker-as-algedonic-interface — appears genuinely novel
  against this literature; it should be claimed as such, and it also
  means there is no benchmark or prior art to lean on for correctness.
- **The primary/secondary synthetic-event cascade** has no academic
  analogue found; its scholarly grounding is analogical
  (conformance checking, doi:10.1007/978-3-662-49851-4; contract net,
  doi:10.1109/TC.1980.1675516). Treat it as an engineering hypothesis
  to be validated empirically, not a validated pattern.

### Suggested changes (small, evidence-backed)

1. Add **evidence pointers** to projected records: every remote
   "done"/"blocked"/"needs_review" carries a link (id) into the local
   trace/appendix (arXiv:2610.39468; arXiv:2611.23281).
2. Add a **hash chain** over the append-only local tables (traces,
   lessons, events) for tamper-evidence — cheap, Soei/NovaFabric-style
   (arXiv:2610.39468; arXiv:2609.12582).
3. Make algedonic projection **event-triggered at thresholds**
   (needs_review, lease expiry, acceptance-criteria failure) rather than
   periodic-only (arXiv:2604.04918).
4. Aggregate parallel review runs by **recorded divergence points**, not
   verdict counts (arXiv:2602.09341); budget review tokens explicitly
   (arXiv:2605.00914).
5. Consider **decay/reinforcement** on lessons (Ebbinghaus-style,
   arXiv:2305.10250) alongside the existing confidence score.
6. Annotate projected events with a **shared behavioral vocabulary**
   (Act*ONOMY-style, arXiv:2605.13625) so the remote side is
   machine-checkable, not just readable.
7. Track **inter-agent misalignment** as a named failure class in
   `[reflection]` comments, per MAST (arXiv:2503.13657).

---

## Sources

All arXiv entries were read at abstract level via the arXiv export API
(export.arxiv.org) in December 2026; DOIs marked ✓ were verified via
Crossref (api.crossref.org).

| Cluster | Source | Identifier |
| --- | --- | --- |
| 1 | MemGPT: Towards LLMs as Operating Systems (Packer et al., 2023) | arXiv:2310.08560 |
| 1 | Memory for Autonomous LLM Agents (Du, 2026) | arXiv:2603.07670 |
| 1 | A Survey on the Memory Mechanism of LLM-based Agents (Zhang et al., 2024) | arXiv:2404.13501 |
| 1 | Generative Agents (Park et al., 2023) | arXiv:2304.03442 |
| 1 | Reflexion (Shinn et al., 2023) | arXiv:2303.11366 |
| 1 | HiMem: Hierarchical Long-Term Memory (Zhang et al., 2026) | arXiv:2601.06377 |
| 1 | MemoryBank (Zhong et al., 2023) | arXiv:2305.10250 |
| 1 | A-MEM: Agentic Memory for LLM Agents (Xu et al., 2025) | arXiv:2502.12110 |
| 1 | Voyager (Wang et al., 2023) | arXiv:2305.16291 |
| 2 | AgentTrace: Structured Logging for Agent Observability (AlSayyad et al., 2026) | arXiv:2602.10133 |
| 2 | How to Interpret Agent Behavior (Act*ONOMY) (Gao et al., 2026) | arXiv:2605.13625 |
| 2 | Log Analysis for LLM-Based Agents: A Lifecycle-Oriented Survey (Wang et al., 2026) | arXiv:2611.23281 |
| 2 | From Local to Global: GraphRAG (Edge et al., 2024) | arXiv:2404.16130 |
| 3 | Understanding the Planning of LLM Agents: A Survey (Huang et al., 2024) | arXiv:2402.02716 |
| 3 | HuggingGPT (Shen et al., 2023) | arXiv:2303.17580 |
| 3 | Tree of Thoughts (Yao et al., 2023) | arXiv:2305.10601 |
| 3 | TaskWeaver: A Code-First Agent Framework (Qiao et al., 2023) | arXiv:2311.17541 |
| 3 | A Survey on Agent Workflow (Yu et al., 2025) | arXiv:2508.01186; doi:10.1109/ICAIBD64986.2025.11082076 ✓ |
| 3 | Graph-Augmented LLM Agents (Liu et al., 2025) | arXiv:2507.21407 |
| 4 | From Agent Traces to Trust (Wang et al., 2026) | arXiv:2606.04990 |
| 4 | NovaFabric: Tamper-Evident Evidence for Agent Runs (Ardebili, 2026) | arXiv:2609.12582 |
| 4 | Soei: Structured Observability of Evidence and Intent (Khan & Kumar, 2026) | arXiv:2610.39468 |
| 5 | LLM-based Event Log Analysis Techniques: A Survey (Akhtar et al., 2025) | arXiv:2502.00677 |
| 5 | Semantic Consensus: Process-Aware Conflict Detection (Acharya, 2026) | arXiv:2604.16339 |
| 5 | AEMA: Verifiable Evaluation Framework (Lee et al., 2026) | arXiv:2601.11903 |
| 5 | MAO: Process Model Generation with Multi-Agent LLMs (IEEE TSC 2025) | https://www.computer.org/csdl/journal/sc/2025/06/11172336 (URL only) |
| 5 | Process Mining: Data Science in Action (van der Aalst) | doi:10.1007/978-3-662-49851-4 |
| 6 | AI Agents Push Humans Out of the Loop (Mitchell et al., 2026) | arXiv:2608.23642 |
| 6 | LLM-Based Human-Agent Collaboration and Interaction Systems (Zou et al., 2025) | arXiv:2505.00753 |
| 6 | Comparing Human Oversight Strategies for Computer-Use Agents (Chen et al., 2026) | arXiv:2604.04918 |
| 6 | Guidelines for Human-AI Interaction (Amershi et al., CHI 2019) | doi:10.1145/3290605.3300297 |
| 7 | Zep: Temporal Knowledge Graph Architecture for Agent Memory (Rasmussen et al., 2025) | arXiv:2501.13956 |
| 7 | HippoRAG (Gutiérrez et al., 2024) | arXiv:2405.14831 |
| 7 | HippoRAG 2: From RAG to Memory (Gutiérrez et al., 2025) | arXiv:2502.14802 |
| 7 | Mem0 (Chhikara et al., 2025) | arXiv:2504.19413 |
| 7 | Lightfoot: GraphRAG with Exact Deletion (Allu, 2026) | arXiv:2611.11010 |
| 8 | Why Do Multi-Agent LLM Systems Fail? (Cemri et al., 2025) | arXiv:2503.13657 |
| 8 | The Orchestration of Multi-Agent Systems (Adimulam et al., 2026) | arXiv:2601.13671 |
| 8 | A Contract Net Protocol (Smith, IEEE Trans. Computers 1980) | doi:10.1109/TC.1980.1675516 ✓ |
| 8 | A2ABreak: Security Analysis of the A2A Protocol (Lotfi et al., 2026) | arXiv:2609.10871 |
| 8 | Building a Secure Agentic AI Application Leveraging A2A (Habler et al., 2025) | arXiv:2504.16902 |
| 8 | Improving Google A2A Protocol (Louck et al., 2025) | arXiv:2505.12490 |
| 8 | Characterizing Malicious MCP Server Packages (Anh-Do Thi et al., 2026) | arXiv:2612.16868 |
| 8 | A2A specification (Linux Foundation) | https://a2a-protocol.org (no canonical arXiv paper) |
| 9 | Improving Factuality and Reasoning through Multiagent Debate (Du et al., 2023) | arXiv:2305.14325 |
| 9 | Mixture-of-Agents (Wang et al., 2024) | arXiv:2406.04692 |
| 9 | ChatEval (Chan et al., 2023) | arXiv:2308.07201 |
| 9 | Agent-as-a-Judge (Zhuge et al., 2024) | arXiv:2410.10934 |
| 9 | The Cost of Consensus (Bertalanič & Fortuna, 2026) | arXiv:2605.00914; doi:10.1145/3786335.3813137 ✓ |
| 9 | Auditing Multi-Agent LLM Reasoning Trees (Yang et al., 2026) | arXiv:2602.09341 |
