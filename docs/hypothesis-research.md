---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Hypothesis and Property-Based Testing Research

How to use the hypothesis library, and how property-based testing
applies to a click CLI and an MCP stdio server. Based on the hypothesis
documentation (6.170.x) and the MCP specification's stdio transport
(2025-06-18). This doc supports `tests/test_properties.py`.

## What hypothesis is

hypothesis is the property-based testing library for Python. Instead of
enumerating example inputs, you describe the *range* of inputs a
property must hold for, and hypothesis generates random values from
strategies to try to break it:

```python
from hypothesis import given, strategies as st

@given(st.lists(st.integers()))
def test_sort_preserves_length(lst):
    assert len(sorted(lst)) == len(lst)
```

Key mechanics from the docs:

- **`@given(strategy, ...)`** is the entrypoint; multiple strategies
  map to multiple arguments, positionally or by keyword.
- **100 examples by default**; `@settings(max_examples=...)` tunes the
  count. `deadline` controls the per-example time budget.
- **Shrinking**: when an example fails, hypothesis reduces it to a
  minimal failing case and prints it. The failure report includes a
  seed, and failing examples are stored in `.hypothesis/examples`, so
  the failure replays deterministically on the next run until fixed.
  This is why the `.hypothesis/` directory is gitignored: it is a local
  cache, not source.
- **Filtering**: `.filter(...)` on a strategy or `assume(...)` inside
  the test discards unwanted cases. Prefer `.filter` at the strategy
  level; heavy filtering inside a test is a health-check warning.
- **`@composite`** builds dependent inputs (e.g. an ordered pair) from
  `draw` calls; `st.data()` interleaves generation and test code.
- **pytest integration**: `@given` composes with fixtures and
  `parametrize`. One gotcha: a *function-scoped* fixture inside a
  `@given` test trips the `function_scoped_fixture` health check. Use a
  session-scoped fixture, or construct the object inline.
- **Stateful tests**: `RuleBasedStateMachine` models a system whose
  valid inputs are *sequences* of operations, checking invariants after
  every step. This is the tool for protocol sessions (see MCP below).

## Properties for a click CLI

Click applications have a contract that is easy to state as properties
and easy for hypothesis to attack:

1. **No unhandled exceptions.** For any argv element, the CLI exits 0
   (success) or 2 (usage error) and never propagates a non-`SystemExit`
   exception. CliRunner with default `catch_exceptions=True` records
   whatever escaped into `result.exception`, which is exactly the
   assertion target.
2. **Usage errors are total.** Any text that is not a known option
   exits 2. Click's parser has many branches (short/long options,
   `--`, combined shorts); fuzzing argv text covers them cheaply.
3. **Known options always work.** `--help` and `--version` exit 0 for
   every input, trivially, but the property pins the surface.
4. **Determinism.** Invoking the same argv twice yields the same exit
   code and output. Catches state leaking between invocations — the
   same class of bug that makes CliRunner unsafe to parallelize.

Assert exit codes and substrings here too (see
[click-testing-research](click-testing-research.md)): click formats
its own help text and that drifts between versions.

## Properties for an MCP stdio server

The MCP spec (stdio transport, 2025-06-18) states the contract in
normative terms, which translates directly into properties:

- Messages are **newline-delimited JSON-RPC**; messages **must not
  contain embedded newlines**. Property: every non-empty stdout line
  parses as JSON.
- The server **must not write anything to stdout that is not a valid
  MCP message**; stderr is for logging. Property: stdout is pure MCP.
- The client launches the server as a subprocess and writes only valid
  messages to stdin. Property (fuzz side): arbitrary stdin never
  crashes the server — it responds with an error or exits cleanly.
- Lifecycle: `initialize` request, `InitializeResult` with
  `protocolVersion`/`capabilities`/`serverInfo`, then
  `notifications/initialized`, then normal requests. Property: a valid
  request gets a response whose `id` matches the request's `id` and
  whose `jsonrpc` field is `"2.0"`.

For sequences rather than single messages — initialize, then a request
before initialization must be rejected, then `tools/list`, then a
shutdown — the stateful `RuleBasedStateMachine` is the right shape: one
rule per operation type, invariants checked after each step (e.g. "no
successful non-initialize request before initialization"). It is
recorded here as the next step once a server exists; fuzzing a stub
that reads no stdin would only test the stub.

## What this repo adopts now

- `tests/test_properties.py` implements the four CLI properties (all
  green against the stub) and three MCP properties. Two of the MCP
  properties are **red by design** until the server speaks JSON-RPC:
  the stub prints prose to stdout, violating "stdout is pure MCP", and
  prints no response to a valid request. The third MCP property
  (fuzz stdin, never crashes) is green today and must stay green.
- hypothesis joins the Pipfile dev deps; `.hypothesis/` is gitignored.
- Property tests construct `CliRunner` inline (no function-scoped
  fixture) to stay clear of the health check.

## Sources

- Hypothesis documentation (6.170.x): quickstart, tutorial, stateful
  tests, replaying failures:
  <https://hypothesis.readthedocs.io/en/latest/>
- Model Context Protocol specification, Transports (stdio,
  2025-06-18): <https://modelcontextprotocol.io/specification/2025-06-18/basic/transports>
- Model Context Protocol specification, Lifecycle (initialization
  phase): <https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle>
