---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Design

The design of this application is centered on Stafford Beer's Viable
System Model. His model defines 5 levels that every effective
organization models.

In this project, we are attempting to apply the same approach to a
single developer's coding agents. This is based on the observation
that each engineer is more like an organization with coding agents.

Since Beer's model was recursive, we consider one recursive level to be
the engineer and one to be the engineer's organization.

The VSM defines these 5 systems.

1. *System 1*: The core units that actually do the work.
2. *System 2*: Coordination — keeps System 1 working together.
3. *System 3*: Control and Optimization
4. *System 4*: Intelligence and Adaptation
5. *System 5*: Policy and Identity

This forms a core System of Systems.

The 5 systems are not nested inside each other. Each one is a
separate job arranged around System 1, connected by control and
feedback channels. Later writing about the VSM usually adds a
System 3\*, an audit job that checks System 3's control does not
crush System 1. Beer's own 1984 paper describes 5 systems. 3\*
comes from the literature that followed.

## Technical provenance

Runs capture technical evidence for later human or downstream assessment,
not automatic model ratings. The [run provenance contract](provenance.md)
separates a task, a task attempt, a native session, immutable artifacts, and
source observations. It records explicit capture gaps and consent; raw
prompt/session evidence stays local and outside remote task projection.
Runtime collectors and model/prompt/skill payloads build on this contract
rather than treating ReAct commentary as native-session evidence.

## Recursion

Beer's recursion theorem says every system is itself a viable system
with the same 5-part structure, and that the levels have to be
homomorphic: the same 5 systems have to be identifiable at every
level. In this project we consider 2 levels, the engineer's
organization and the engineer themself. The data model has to hold a
full VSM at each level, not just at the organization level.

```{.plantuml caption="The five VSM systems arranged around System 1"}
!include diagrams/vsm-systems.plantuml
```

### Operational recursion in the local implementation

A task with children denotes a level; its direct children are its S1
units. A unit that itself has children is also a level. `run_level`
selects and optionally claims an eligible direct unit through the shared
task API. The engineer level can claim an organizational unit as work;
the nested unit level schedules its own child. Dependencies may cross
levels and still block readiness. Leases are per task, not inherited by
descendants. `within_level` lesson selection covers the source-task
subtree; the global and single-task list APIs retain their existing
semantics. Pathology scans accept an optional explicit level scope while
the existing global scan remains available.

These operations demonstrate level-scoped behavior, not proof of VSM
viability or complete homomorphism. S3 remains an observational queue
projection; S3\* audits recorded evidence at completion; S4 selects and
reinforces recorded lessons; S5 exposes the engineer's templates and
check gates but does not delegate policy authority to an agent. Remote
policy execution and cross-engineer policy distribution are not implied.
No security boundary is created by a task-parent scope.

## System 3\*

Whether VAS needs an explicit audit function is an open question. The
candidates are code-quality checks on agent output and
lesson-confidence audits. The [VSM Research](vsm-research.md) doc
argues we should settle this one way or the other. We have not
settled it yet.

## Consequences

Requisite variety bounds the number of agents. How many parallel
agents VAS can coordinate is limited by how much variety VAS itself
can absorb, so the UI should filter and summarize aggressively rather
than show everything.

Pathology detection is a feature. VAS can diagnose the
engineer-agent organization: S2 overload (too many parallel agents),
S4 starvation (no lessons captured), S5 confusion (unclear work
templates). The Reflexion lesson machinery in [Planning](planning.md)
is an S4 implementation.

System 5 is the engineer, not the tool. Work templates and acceptance
criteria belong to the engineer. The system should propose and the
engineer should decide.

## Operations room

The TUI is laid out as an operations room in Beer's sense (Project
Cybersyn): an algedonic strip carries pain signals that bypass the
hierarchy, instrument gauges show the five systems at the selected
recursion level, a live feed shows the event log as telex, and the work
board lists the level's units. The layout must show the feedback loop
the room exists to close:

```{.plantuml caption="The feedback loop the operations-room layout shows"}
!include diagrams/opsroom-feedback-loop.plantuml
```

```{.plantuml caption="Operations-room wireframe (salt schematic)"}
!include diagrams/opsroom-layout.plantuml
```

Every readout traces to an existing module API (`recursion.vsm_view`,
`pathology.scan`, `events.read_events`); nothing on screen is invented,
and the room proposes rather than decides.

The research behind this design — Beer's own papers, the recursion
theorem, requisite variety, and VSM applications to software — is
detailed in [VSM Research](vsm-research.md).

The Viable Agent System (VAS) is defined in this project first; the
symbolic-systems project consumes this design.