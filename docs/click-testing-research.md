---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# Click Testing Research

How to test click command-line applications correctly, based on click's
official testing documentation (8.6.x) cross-checked against the click
8.5.1 installed in this project. This doc supports the tests in
`tests/test_cli.py` and the CI workflow in
`.github/workflows/test.yml`.

## The basic contract

`click.testing.CliRunner` invokes a command or group in-process and
returns a `Result` with the exit code, captured output, and any
exception. The official pattern:

```python
from click.testing import CliRunner

def test_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output
```

Subcommands are named in the `args` list: `runner.invoke(cli,
["--debug", "sync"])`. Extra keyword arguments to `invoke()` go to the
initial `Context` (e.g. `terminal_width=60`), which is how you make
help-text wrapping deterministic.

## Exceptions and exit codes

`invoke()` catches every exception the command raises, stores it in
`result.exception`, and reports exit code 1 — without a traceback. Two
consequences:

- Create the runner with `catch_exceptions=False` so a real bug shows
  the full traceback under pytest (and opens `--pdb` on the raising
  line). click's own usage errors are reported as `SystemExit`, which
  the runner always catches, so usage-error tests still work.
- Usage errors exit with code 2, not 1. Verified on 8.5.1: an unknown
  option exits 2, and a bare group invocation (no args, help shown)
  also exits 2. The message appears in both `result.output` and
  `result.stderr`.

Assert exit codes and substrings, not whole-output equality: click
formats help text itself, and that formatting drifts between versions.

## Filesystem isolation

Give each test its own directory with pytest's `tmp_path` fixture and
pass absolute paths to the command. Do not use
`CliRunner.isolated_filesystem()`: it is deprecated since click 8.5
and removed in 9.0. The tmp_path approach is also the thread-safe one.

## Input streams and capture modes

`runner.invoke(cli, input="...")` feeds stdin and emulates prompts.
Output capture has two modes since click 8.4: the default `capture="sys"`
replaces `sys.stdout`/`sys.stderr` in Python (fast, enough for most
apps), while `capture="fd"` redirects OS file descriptors and catches
writes that bypass Python-level stdout — C extensions, subprocesses,
and logging frameworks that cache the original stream. `capture="fd"`
is not available on Windows. Our CLI is pure `click.echo`, so the
default is enough; reach for `"fd"` when a command spawns a subprocess
or the MCP server ships.

## Parallelism

CliRunner swaps process-global state (`sys.stdout`, `sys.stderr`,
`sys.stdin`) during an invocation, so two invocations in one
interpreter overwrite each other. Do not parallelize CLI tests with
threads; use process isolation such as pytest-xdist
(`pytest --numprocesses=auto`), which is what click's own test suite
does.

## Version drift

The API has moved across recent versions, so tests should pin
behavior, not API shape:

| Version | Change |
| --- | --- |
| 8.2 | `mix_stderr` removed; stderr is separate (`result.stderr`) |
| 8.4 | `capture` parameter added (`"sys"` / `"fd"`) |
| 8.5 | `CliRunner.isolated_filesystem()` deprecated, removed in 9.0 |

Verified empirically on the installed 8.5.1: `CliRunner.__init__`
takes `charset, env, echo_stdin, catch_exceptions, capture`; usage
errors exit 2 with the message in both `output` and `stderr`.

## What this repo adopts

- `tests/test_cli.py` uses a shared `CliRunner(catch_exceptions=False)`
  fixture, asserts exit codes and substrings, and touches no filesystem
  state (the stub has none yet).
- One deliberately failing test (`test_mcp_initialize_over_stdio`)
  encodes the readme's promised MCP-over-stdio behavior: a JSON-RPC
  `initialize` request on stdin must get a JSON-RPC answer on stdout.
  The current stub prints a notice and exits 0, so the test is red by
  design and turns green when the MCP server lands. CI should be red
  until then; that is the point of the test.
- Coverage via pytest-cov when the suite grows past the stub.
- hypothesis (already a planned dev dependency) is the right tool for
  property tests over argument parsing once there are parsers to test.

## Sources

- Click documentation, "Testing Click Applications" (8.6.x):
  <https://click.palletsprojects.com/en/stable/testing/>
- Empirical checks against click 8.5.1 in the project venv
  (CliRunner signature, usage-error exit codes, stderr separation).
