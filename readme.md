# viable-agent-system

**Note** This application is vibe coded with the help of Qwen4
(`unsloth/qwen4-35b-a3b-ud-q4`) and is under active development.
Please use with care.

A developer-focused dashboard for developers using GitHub and GitHub
issues. This tool is built using Textual and designed as a TUI and a
CLI.

> **Status: design stage.** The documentation in `docs/` is the
> deliverable so far. The install and usage instructions below describe
> the planned tool, which does not exist as code yet.

The full documentation lives in [docs/](docs/):

- [Design](docs/design.md) — the Viable System Model at the heart of the project.
- [Planning](docs/planning.md) — tasks, ReAct traces, and Reflexion lessons for coordinating coding agents.
- [Technical Architecture](docs/technical-architecture.md) — TUI, CLI, MCP server, storage, and libraries.
- [Configuration](docs/configuration.md) — the configuration file.
- [VSM Research](docs/vsm-research.md) — detailed research on Stafford Beer's Viable System Model, with papers in `docs/papers/`.
- [Keybinding Research](docs/keybinding-research.md) — Emacs/Vim mode research for the TUI.

## Install (planned)

### Development Install

Development requires [just](https://github.com/casey/just).

```shell
just install
```

### Pipx install

```shell
pipx install viable-agent-system
```

## Usage (planned)

Launch the TUI:

```shell
viable-agent-system
```

Use the CLI (for humans and agents alike):

```shell
viable-agent-system --help
```

Expose the MCP server over stdio for LLM agents:

```shell
viable-agent-system mcp
```

For example, in an MCP client configuration:

```json
{
  "mcpServers": {
    "viable-agent-system": {
      "command": "viable-agent-system",
      "args": ["mcp"]
    }
  }
}
```

## Documentation build

The docs are built with pandoc, the same way as the
[symbolic-systems](../symbolic-systems/docs/) documentation:

```shell
just html      # build docs/build/index.html
just pdf       # build docs/build/index.pdf (requires XeLaTeX)
just serve     # serve docs/build at http://localhost:4000/
just lint      # check PlantUML sources
just papers    # fetch VSM research PDFs into docs/papers/ (not committed)
```

Add or reorder sections in `docs/metadata.yml`; each section is a
Markdown file under `docs/`.
