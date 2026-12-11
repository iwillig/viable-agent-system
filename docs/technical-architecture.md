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