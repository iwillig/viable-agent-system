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

The research behind this design — Beer's own papers, the recursion
theorem, requisite variety, and VSM applications to software — is
detailed in [VSM Research](vsm-research.md).

```{.plantuml caption="The five VSM systems"}
!include diagrams/vsm-systems.plantuml
```

The Viable Agent System (VAS) is defined in this project first; the
symbolic-systems project consumes this design.