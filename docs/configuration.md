# Configuration

Each viable-agent-system installation has a configuration file: TOML at
the platform *config* directory (`~/.config/vas/config.toml` on Linux).
Both sections are optional; an absent or unreadable file is treated as
empty.

```toml
[vas]
db = "/home/you/.local/share/vas/vas.db"   # optional; overrides the platform default

[github]
repo = "owner/name"                        # default repo for `vas sync run`
```

The database path resolves from four sources, highest precedence first:
the `--db` flag, the `VAS_DB` environment variable, the `db` key above,
and the platform default (`vas config paths` prints the resolution and
which source won). Tokens: `GITHUB_TOKEN` or `VAS_GITHUB_TOKEN`
(the latter wins); without one the GitHub adapter is unauthenticated.
Repository monitoring is not a config key — use `vas monitor add`.
The user manual (`manual/configuration.md`) documents the same rules
for end users.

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

The auto-loaded [`.symbolic/rules.pl`](../.symbolic/rules.pl) contains a
small set of project-applicable derived queries rather than the sibling
project's full lint catalog. The review selected only views whose semantics
can be stated against the facts this repository actually has:

| Upstream rule area | Decision | Reason |
| --- | --- | --- |
| Caller/callee and fan-in/fan-out helpers | Adapted as `observed_*` queries | Keep recorded call sites and locations; Python `calls/5` is partial and unresolved. |
| Python `py_definition/9` and `py_call_site/11` | Adapted as `python_function_call_sites/8` | Join by exact lexical definition ID; preserve source spans and do not resolve callees. |
| Reachability, dead-code, no-local-caller, and recursion checks | Excluded | The Python call graph is incomplete; `py_*` facts do not feed those rules. |
| TypeScript/JavaScript expression, scope, and statement checks | Excluded | Those fact families are not produced for this project. |
| Duplicate-name and fixed-threshold lint rules | Excluded | Python definitions are scoped but legacy names are unqualified; the thresholds are not VAS policy. |
| Documentation-example and project-policy rules | Excluded | Their language/policy assumptions are not established by this index. |

- `observed_calls(Function, Arity, Sites)` groups recorded `calls/5` entries
  for a caller spelling and declared arity. Each result is
  `site(File, CallSpec, Line)`. Bind `Function` and `Arity`; Python call facts
  are partial and `CallSpec` is source syntax, not a resolved callee.
- `observed_local_call_sites(Function, Arity, Sites)` lists recorded local
  call sites as `caller(Caller, CallerArity, File, Line)`. These are observed
  facts, not a complete Python caller list.
- `python_function_call_sites(Id, Name, Qualified, Kind, Arity, File,
  DefLine, Sites)` groups `py_call_site/11` entries under their exact lexical
  `py_definition/9`. Each site is
  `site(CallId, Callee, Form, Positional, Keywords, Unpacks, Line, StartByte,
  EndByte)`; `Callee` preserves source spelling and is not resolved.

Example queries:

```prolog
observed_calls(task_next, 4, Sites).
observed_local_call_sites(text, 1, CallSites).
python_function_call_sites(Id, Name, Qualified, Kind, Arity, File, DefLine, Sites).
```

An empty result from either call-site rule is not evidence that a Python
function has no callers or calls; use the scoped Python facts and verify
important findings against source.
```
