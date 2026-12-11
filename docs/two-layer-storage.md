---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-11
human_reviewed: false
---

# Two-Layer Storage: a local knowledge graph and a remote accountability projection

This document works through the maintainer's framing of VAS's storage as a
**personal knowledge base layered over one or more remote task-management
systems**, and settles the open design question: **what granularity to
represent in the remote system**, given that the remote system is an
**accountability surface** — the entry point by which a personal recursive
viable system is accounted for by a larger viable system — and a **boundary**
(a layer of data colleagues don't want to see stays local).

It extends the two-tier storage summary in [Vision](vision.md) and the sync
mechanics in [Sync Design](sync-design.md) with the graph, granularity, and
accountability dimensions, and names **Asana** (tasks, milestones, projects)
alongside **GitHub** (issues, PRs) as the remote targets.

## The problem in one paragraph

VAS keeps a rich, full-fidelity **local graph** (the personal knowledge base)
and exposes a coarser **remote graph** (GitHub issues/PRs, Asana
tasks/milestones/projects) to the organization. The two are not replicas of
each other: the local graph is where reasoning, review, and derived knowledge
live; the remote graph is where outcomes become *accountable* — visible to the
larger system that accounts for this one. The design crux is the **projection
contract between them**: at what granularity a local subgraph collapses into a
remote node, and what never crosses the boundary at all.

## The two graphs

### Local graph — the write model / knowledge base

The local SQLite store holds the full graph and everything transient or
derived that the work produces:

- **Nodes**: tasks, traces (thought/action/observation/reflection), lessons,
  facts, pull requests, review records, annotations.
- **Transient review state**: working memory for an in-flight review — what is
  being checked, by whom, against which criteria.
- **Persisted annotations**: detailed information attached to a pull request
  (or task) that is too fine for the remote tracker but must survive the
  session.
- **Derived information**: complexity scores, coverage, craft metrics, and
  anything else computed from the nodes above.
- **Review runs** (future): multiple parallel reviews of the same change by
  different models, stored and comparable.

In CQRS terms this is the **write model**: it accepts every command and holds
the complete state, including the messy middle of the work.

### Remote graph — the read model / accountability projection

The remote trackers hold a **projection** of the local graph at a chosen
granularity: "this ended up being an Asana task or a GitHub issue, and here is
the summary." Their native granularity ladders differ:

| System | Hierarchy (coarse → fine) |
| --- | --- |
| Asana | Organization → Teams → Projects → (Sections) → Tasks → Subtasks (+ comments) |
| GitHub | Repo → Issues / PRs → sub-issues, labels, milestones |
| Jira | Epic → Story → Task → Sub-task |

The remote graph is the **read model**: a simplified, purpose-built view for a
specific consumer — the organization — not a copy of the write model.

## The relationship: projection, not replication

The two graphs are related by a **projection**, the way a CQRS read model or a
materialized view is derived from a write model. Formally, the remote graph is
a **coarsening (quotient) of the local graph**: fine local nodes (sub-steps,
traces, review runs, annotations) are collapsed into outcome-level remote
nodes, and the edges that survive are the ones the organization needs
(dependency, status, ownership).

The projection is **not one-way**. Remote edits flow back into the local graph
as events, under the leases + optimistic-concurrency + append-only-event-log
rules of [Sync Design](sync-design.md), so a human editing on Asana or GitHub
is never silently overwritten. But the *richness* lives local; the remote is
always a derived view. The local↔remote node mapping is the
`sync_state.remote_id` edge between the two graphs.

## The granularity contract (the crux)

Because the remote system serves two masters — accountability (show enough to
be answerable) and privacy/signal (don't dump process on colleagues) — the
projection granularity must be a **written contract**, not an ad-hoc habit.
The recommended contract:

| Layer | Holds | Crosses to remote? |
| --- | --- | --- |
| Outcome node (task / issue / story) | What was done, status, summary, links | **Yes** — this is the accountable unit |
| Milestone / project grouping | Clusters of outcomes over time | **Yes** — the organization plans at this rung |
| Sub-steps, plan, replans | How the work was sequenced | No — local |
| Traces, review runs, model comparisons | How the work was reasoned and verified | No — local |
| Annotations, derived metrics | Fine-grained evidence | No — local (or raw appendix) |
| Raw unprojected information | Anything not worth a remote node | No — local raw store, explicitly *not* on GitHub issues |

So the default projection rung is **the outcome task** (one remote Asana task /
GitHub issue per local task that is an accountable unit), with **milestone /
project** groupings for planning, and **everything below that stays local**.
The remote node carries a summary plus a link back to the local graph, not the
local graph's contents.

This resolves the accountability/privacy tension cleanly: **outcomes visible,
process private.** The organization can always answer "what happened and is it
done"; it cannot (and should not) see the review matrix or the traces.

## Accountability framing (VSM)

The remote tracker is the **algedonic / S3-audit interface** between the
personal viable system and the larger one. Two consequences:

- The projection must be **truthful and complete at the outcome level** — no
  silent loss of accountability. If an outcome happened, a remote node (or a
  tombstone) reflects it. This is the same "no silent overwrite" principle as
  the sync design, applied to the projection.
- The projection may be **coarse below the outcome level** — the organization
  does not need the process, only the accountable result and enough context to
  intervene (the algedonic channel).

## Parallel review runs (future goal)

The local graph will run **multiple reviews of the same change in parallel, by
different models**, store the findings, and compare them. The research here is
sharper than expected: a controlled experiment on 116 hard/medium LCB tasks
found the useful reviewer/writer pairing is **asymmetric** — Claude reviewing
Codex drafts raised the pass rate from 71.6% to 89.7% (p_BH=.001), while Codex
reviewing Claude drafts *dropped* it from 91.4% to 82.8% (p_BH=.046), and
self-review was neutral-to-negative ([arXiv:2607.21656](https://arxiv.org/abs/2607.21656)).

Design implications for the local graph:

- **Record model identity per review run.** The asymmetry means "who reviewed
  whom" is load-bearing data, not metadata.
- **Store the full comparison matrix locally** (it is derived knowledge, and
  colleagues don't need it).
- **Project only the verdict** to the remote graph ("reviewed: passed /
  needs_review" + a one-line summary), never the matrix.

## Storage implications

- **Local**: SQLite holds the full graph, the append-only event log, transient
  review state, persisted annotations, derived metrics, and review runs.
- **Projection mapping**: a table (extending `sync_state`) linking local nodes
  to remote ids, plus the granularity policy that decides what projects.
- **Raw appendix**: a local store for unprojected raw information, explicitly
  not pushed to GitHub issues.
- **Remote adapters**: GitHub and Asana behind a generic tracker interface, so
  the projection contract is expressed once and applied per adapter.

## Open questions

- Does the outcome-node projection collapse a local task's *sub-issues* into
  the remote task, or mirror them as remote sub-issues / sub-tasks? (Depends on
  how much the org plans at sub-task granularity.)
- Where does the "raw appendix" live — same SQLite DB in a separate table, or a
  separate store?
- How does a multi-tracker world (GitHub *and* Asana) avoid double-counting one
  outcome across two remote systems? (Likely: one accountable remote node per
  outcome, the other tracker gets a cross-link.)

## Sources

- CQRS pattern (read/write model separation): <https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs>
- CQRS vs Event Sourcing (projections as read models): <https://www.alekseialeinikov.com/en/blog/topics/architecture/cqrs-pattern-and-event-sourcing>
- Asana five-level hierarchy (Org → Teams → Projects → Tasks → Subtasks): <https://emailanalytics.com/asana-guide/>
- Task-hierarchy granularity (Story/Epic/Milestone as the right rung): <https://sprintpilot.net/best-project-management-software-for-engineering-teams/>
- Cross-Model LLM Code Review (asymmetric reviewer/writer pairing, arXiv:2607.21656): <https://arxiv.org/abs/2607.21656>
- Multi-model AI code review (parallel findings + judge synthesis): <https://jointchiefs.ai/articles/multi-model-code-review-2026>