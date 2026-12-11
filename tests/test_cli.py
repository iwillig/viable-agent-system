"""Contract tests for the viable-agent-system CLI.

See docs/click-testing-research.md for why these look the way they do:
exit codes and substrings, catch_exceptions=False, no isolated_filesystem.
"""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system.cli import main


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


def test_help(runner):
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "Usage:" in result.output


def test_version(runner):
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_unknown_option_is_a_usage_error(runner):
    result = runner.invoke(main, ["--bogus"])
    assert result.exit_code == 2
    assert "No such option" in result.output


def test_mcp_initialize_over_stdio(runner):
    """RED: the readme promises `viable-agent-system mcp` serves MCP
    over stdio. A JSON-RPC initialize request must get a JSON-RPC
    answer on stdout. Fails until the MCP server exists."""
    request = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        }
    )
    result = runner.invoke(main, ["mcp"], input=request + "\n")
    assert result.exit_code == 0
    assert "jsonrpc" in result.output
