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

`recursion.py` provides VSM-inspired projections of the task hierarchy:
S1 direct children; S2 dependencies originating in the subtree and its
active leases; S3 direct children ready to work, excluding unresolved
dependencies anywhere in the graph and active leases; S3\* recorded checks
and audit events in the subtree; S4 subtree traces and lessons; and S5
check gates and templates of direct children. `run_level` schedules an
eligible direct child through the shared task API; `vas recursion run
LEVEL --owner OWNER` optionally claims it (`--no-claim` only previews).
Lesson selection supports an explicit source-task subtree, and pathology
scans accept an explicit scope without changing the global default.
`vas recursion view` shows summary counts. `vas recursion verify` checks for missing parent links and
cycles. Neither the projections nor that structural check establish that
a level is viable or prove VSM homomorphism. Readiness is a snapshot, not
an atomic claim; use the task coordination API to claim work.

## UI

The primary UI for this application is a TUI based on Textual.
The layout below is a wireframe of the main dashboard screen:

```{.plantuml caption="TUI dashboard layout (Textual)"}
!include diagrams/tui-layout.plantuml
```

## MCP

Agents can access this tool via an MCP server over stdio.

The server (`mcp_server.py`) runs on `mcp.server.MCPServer` and exposes
fourteen tools: eight read tools over the task queue, event log,
pathology findings, recursion gauges, reflected schema, lessons, and the
run provenance manifest; six write tools over the task graph and traces.
Write tools stamp `writer = "mcp"` into the event log unless the caller
overrides it, so agent-authored changes stay attributable. Tool failures
(bad arguments, lease conflicts, failing checks) come back as MCP tool
errors; stdout carries only JSON-RPC. Sync is run from the CLI
(`vas sync run`), not exposed as an MCP tool.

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
- alembic
- filelock
- platformdirs

### Development

- pytest
- pytest-cov
- hypothesis
- ty