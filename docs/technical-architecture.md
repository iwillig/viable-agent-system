# Technical Architecture

This is an MCP server, a CLI, and a TUI, designed to be used by both
LLM agents and humans:

| Interface | Audience |
| --- | --- |
| TUI | Humans |
| CLI | Humans and agents |
| MCP (stdio) | LLM agents |

## Storage

Storage is designed to bridge between your organization's task
management system and the details required to manage a team of agents.

As a result, we store plans in a local sqlite3 database, but can
update and manage remote task management systems. You are allowed to
define how you want this system to store these.

## Recursion

The VSM recursion is a derived view, not new state (Phase 6.1, issue
#50): any task with children is itself a viable system whose S1 is its
child tasks, and the whole level is S1 of its parent. `recursion.py`
exposes the same five functions at every level — S1 units, S2
dependencies and leases, S3 ready queue, S3\* recorded checks and audit
events, S4 traces and lessons, S5 templates and check gates — and
`verify_recursion` asserts homomorphism (identical function set at
every level). `vas recursion view|verify` exposes it on the CLI.

## UI

The primary UI for this application is a TUI based on Textual.
The layout below is a wireframe of the main dashboard screen:

```{.plantuml caption="TUI dashboard layout (Textual)"}
!include diagrams/tui-layout.plantuml
```

## MCP

Agents can access this tool via an MCP server over stdio.

## Libraries

### Runtime

- textual
- click
- mcp
- pygithub
- pyyaml
- python-dotenv
- zope.component
- zope.interface
- sqlalchemy

### Development

- pytest
- pytest-cov
- ruff
- hypothesis
- ty