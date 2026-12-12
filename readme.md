# viable-agent-system

**Note** This application is vibe coded with the help of Qwen4
(`unsloth/qwen4-35b-a3b-ud-q4`) and is under active development.
Please use with care.

A developer-focused dashboard for developers using GitHub and GitHub
Issues. This tool is built using Textual and designed as a TUI and a
CLI.

> **Status: early skeleton.** The documentation in `docs/` is the main
> deliverable. The package installs, the CLI responds, `mcp` serves an
> MCP stdio server with a read/write tool surface over the local graph,
> and the TUI provides the operations-room dashboard; the planning
> features are still planned.

The full documentation lives in [docs/](docs/):

- [Design](docs/design.md) — the Viable System Model at the heart of the project.
- [Planning](docs/planning.md) — tasks, ReAct traces, and Reflexion lessons for coordinating coding agents.
- [Technical Architecture](docs/technical-architecture.md) — TUI, CLI, MCP server, storage, and libraries.
- [Configuration](docs/configuration.md) — the configuration file.
- [VSM Research](docs/vsm-research.md) — detailed research on Stafford Beer's Viable System Model, with papers in `docs/papers/`.
- [Keybinding Research](docs/keybinding-research.md) — Emacs/Vim mode research for the TUI.

## Install

### Development Install

Development requires [just](https://github.com/casey/just) for the docs
build:

```shell
just install          # pipenv: pandoc filters for the docs build
pip install -e .      # the tool itself, editable
```

### Pipx install

Not published to PyPI yet. Once it is:

```shell
pipx install viable-agent-system
```

## Usage

The CLI exists (`--help`, `--version`, `mcp`, `tui`). `mcp` serves an MCP
stdio server with a read/write tool surface over the local graph.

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

### Codebase analysis with symbolic-tools

This checkout also provides a project MCP configuration for the sibling
[`symbolic-tools`](https://github.com/iwillig/symbolic-tools) codebase
analysis server. Build/install symbolic-tools separately, then put its
`symbolic` executable on `PATH` and load this repository's `.mcp.json` in
your MCP client. Alternatively set `SYMBOLIC_BIN` to the release executable.
The project scan scope and Python-analysis caveats are documented in
[Configuration](docs/configuration.md#codebase-analysis-with-symbolic-tools).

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
