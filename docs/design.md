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

The systems are *not* nested inside one another: each is a distinct
function arranged around System 1, connected by control and feedback
channels. Later literature commonly adds **System 3\***, an audit
subsystem that checks System 3's control decisions respect System 1's
identity — Beer's own 1984 paper presents five systems; 3\* comes from
the follow-on literature.

## Recursion is homomorphic, not decorative

Beer's recursion theorem says every system is itself a viable system
with the same five-part structure, and that the levels must be
*homomorphic*: the same five systems must be identifiable at every
recursion level. VAS therefore treats two levels — the engineer's
organization and the engineer themself — and the data model must be
able to instantiate a full VSM at **each** level, not just describe the
organization level.

```{.plantuml caption="The five VSM systems, arranged around System 1"}
!include diagrams/vsm-systems.plantuml
```

## Open design question: System 3\* (audit)

Should VAS include an explicit audit function — something that checks
the coordination (S2) and optimization (S3) machinery is not degrading
the work units (S1), e.g. code-quality checks on agent output or
lesson-confidence audits? The [VSM Research](vsm-research.md) doc
argues for treating it as a first-class design question; the answer is
not yet decided.

## Consequences for the design

- **Requisite variety bounds agent count.** The number of parallel
  agents/tasks VAS can coordinate is limited by VAS's own absorbing
  capacity, so the UI must reduce variety aggressively (filters,
  summaries) rather than show everything.
- **Pathology detection is a feature.** VAS can diagnose the
  engineer–agent organization: S2 overload (too many parallel agents),
  S4 starvation (no lessons captured), S5 confusion (unclear work
  templates). The Reflexion lesson machinery in
  [Planning](planning.md) is an S4 implementation.
- **System Five is the engineer, not the tool.** Work templates and
  acceptance criteria belong to the engineer; the system proposes, it
  does not decide.

The research behind this design — Beer's own papers, the recursion
theorem, requisite variety, and VSM applications to software — is
detailed in [VSM Research](vsm-research.md).

The Viable Agent System (VAS) is defined in this project first; the
symbolic-systems project consumes this design.