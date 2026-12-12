# Configuration

Each viable-agent-system installation has a configuration file. This
is your view into your development world.

```yaml
work_tracker: github-issues   # which task system to sync with

sos: vms_default              # System of Systems design preset

repos:                        # repositories to monitor
  - name: iwillig/symbolic-systems
  - name: iwillig/system-prompt-builder

work_templates:               # reusable templates for kinds of work
  - name: research

keymap: emacs                 # emacs | vim — TUI keyboard scheme
                              # (motivated by keybinding-research.md)
```

## Codebase analysis with symbolic-tools

This repository can be indexed by the sibling
[`symbolic-tools`](https://github.com/iwillig/symbolic-tools) project. The
checked-in [`.symbolic/config.json`](../.symbolic/config.json) scans
`src/`, `tests/`, and `docs/`, and writes its generated fact database under
`.symbolic/`; the database and incremental cache are gitignored.

Build/install symbolic-tools separately and make its `symbolic` release
executable available on `PATH`. If it is elsewhere, set `SYMBOLIC_BIN` to
its executable path. The checked-in [`.mcp.json`](../.mcp.json) registers
its MCP server through `bin/symbolic-mcp`, which changes to this checkout
before starting `symbolic serve`.

The Qwen prompt renders for Pi and is linked at `.pi/SYSTEM.md`, which points
to `.spb/build/pi_agent/qwen-coder.md`. Run `spb render` on checkout and after
prompt edits to create or refresh the target; the link is recorded in `.spb/config.yaml`.

Run `symbolic parse` from this repository once before querying. The MCP
server can also parse and answer questions against its in-memory snapshot;
run one server per project, and parse again after changes to refresh it.
The tool supports Python extraction, but it is syntax-only: Python call
sites are not generally resolved to callees, and `calls/5` coverage is
intentionally partial. Do not treat missing call facts as proof that no call
exists or use its generic dead-code checks as reliable Python analysis. See
symbolic-tools' [Python extractor notes](https://github.com/iwillig/symbolic-tools/blob/main/docs/tree-sitter-python.md)
for supported facts and limits.
```
