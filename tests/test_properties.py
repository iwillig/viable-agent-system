"""Property-based tests for the CLI and the MCP stdio contract.

CLI properties are green against the stub. The two MCP contract
properties are RED by design until `viable-agent-system mcp` speaks
JSON-RPC over stdio; the fuzz property is a guard that must stay
green. See docs/hypothesis-research.md for the property choices.
"""

import json

from click.testing import CliRunner
import pytest
from hypothesis import given, settings, strategies as st

from viable_agent_system.cli import main


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv("VAS_DB", str(tmp_path / "nested.db"))

KNOWN_OPTIONS = ("--help", "--version")

# A minimal, spec-shaped JSON-RPC initialize request.
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "property-test", "version": "0"},
    },
}
TOOLS_LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}


# --- CLI properties (green) ---


@given(st.text())
@settings(max_examples=50)
def test_cli_never_crashes_on_arbitrary_argv(arg):
    result = CliRunner().invoke(main, [arg])
    assert result.exit_code in (0, 2)
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_unknown_options_exit_2(tmp_path):
    result = CliRunner(env={"VAS_DB": str(tmp_path / "nested.db")}).invoke(main, ["not-a-command"])
    assert result.exit_code == 2

@given(st.sampled_from(KNOWN_OPTIONS))
def test_known_options_exit_0(option):
    result = CliRunner().invoke(main, [option])
    assert result.exit_code == 0


@given(st.text())
@settings(max_examples=25)
def test_invocation_is_deterministic(arg):
    first = CliRunner().invoke(main, [arg])
    second = CliRunner().invoke(main, [arg])
    assert first.exit_code == second.exit_code
    assert first.output == second.output


# --- MCP stdio contract properties (two red by design) ---


@given(st.sampled_from([INITIALIZE, TOOLS_LIST]))
@settings(deadline=None)
def test_mcp_answers_valid_requests_with_jsonrpc(request):
    runner = CliRunner()
    result = runner.invoke(main, ["mcp"], input=json.dumps(request) + "\n")
    assert result.exit_code == 0
    responses = [
        json.loads(line)
        for line in result.output.splitlines()
        if line.strip()
    ]
    assert responses, "server wrote no response to a valid request"
    assert any(
        msg.get("jsonrpc") == "2.0" and msg.get("id") == request["id"]
        for msg in responses
    )


@given(st.text())
@settings(max_examples=50)
def test_mcp_stdout_carries_only_mcp_messages(payload):
    runner = CliRunner()
    result = runner.invoke(main, ["mcp"], input=payload + "\n")
    for line in result.output.splitlines():
        if line.strip():
            json.loads(line)  # must parse: stdout holds MCP messages only


@given(st.text())
@settings(max_examples=50)
def test_mcp_never_crashes_on_fuzzed_stdin(payload):
    runner = CliRunner()
    result = runner.invoke(main, ["mcp"], input=payload + "\n")
    assert result.exception is None or isinstance(result.exception, SystemExit)
