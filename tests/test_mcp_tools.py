"""Wire and unit tests for the MCP read surface (issue #120).

The wire harness keeps the child's stdin open and reads responses as they
arrive: closing stdin immediately lets the server's shutdown race drop
in-flight tool-call replies, which no real MCP client does.
"""

import json
import os
import select
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from click.testing import CliRunner

from viable_agent_system import db, mcp_server, tasks
from viable_agent_system.cli import main

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
# MCPServer gates every request until the client confirms initialization;
# without this notification, tools/list and tools/call are unanswered.
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
READ_TOOLS = {
    "vas_task_list",
    "vas_task_get",
    "vas_events_tail",
    "vas_alerts",
    "vas_health",
    "vas_schema",
    "vas_lessons",
}


def _seed(tmp_path):
    path = tmp_path / "mcp.db"
    init = CliRunner().invoke(main, ["init", "--db", str(path)])
    assert init.exit_code == 0, init.output
    engine = db.make_engine(path)
    task = tasks.add_task(engine, "MCP subject")
    return path, task


def _stdio_session(path, requests, timeout=15):
    """Spawn `vas mcp`, feed requests, collect replies while stdin stays open."""
    proc = subprocess.Popen(
        # argv must name the subcommand: an empty argv makes click print help.
        [sys.executable, "-c", "import sys; sys.argv = ['vas', 'mcp']; from viable_agent_system.cli import main; main()"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
        env={**os.environ, "VAS_DB": str(path)},
    )
    assert proc.stdin is not None and proc.stdout is not None
    for line in requests:
        proc.stdin.write(line + "\n")
        proc.stdin.flush()
    responses = []
    expected = sum(1 for r in requests if "id" in json.loads(r))
    deadline = time.monotonic() + timeout
    try:
        while len(responses) < expected:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            ready, _, _ = select.select([proc.stdout], [], [], remaining)
            if not ready:
                break
            line = proc.stdout.readline()
            if not line:
                break
            responses.append(json.loads(line))
    finally:
        proc.stdin.close()
        proc.wait(timeout=timeout)
    return responses


def _payload(response):
    result = response["result"]
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    return json.loads(result["content"][0]["text"])


def test_tools_list_advertises_read_surface(tmp_path):
    path, _task = _seed(tmp_path)
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        ],
    )
    listing = next(r for r in responses if r.get("id") == 2)
    names = {tool["name"] for tool in listing["result"]["tools"]}
    assert READ_TOOLS <= names


def test_task_list_call_returns_seeded_task(tmp_path):
    path, _task = _seed(tmp_path)
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "vas_task_list", "arguments": {}}}
            ),
        ],
    )
    called = next(r for r in responses if r.get("id") == 2)
    payload = _payload(called)
    assert any(row["title"] == "MCP subject" for row in payload["tasks"])


def test_schema_tool_reports_reflected_tables(tmp_path):
    path, _task = _seed(tmp_path)
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "vas_schema", "arguments": {}}}
            ),
        ],
    )
    called = next(r for r in responses if r.get("id") == 2)
    assert _payload(called)["tables"]["tasks"]["rows"] == 1


def test_tool_errors_are_errors_not_crashes(tmp_path):
    path, _task = _seed(tmp_path)
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "vas_task_get", "arguments": {"task_id": "nope"}}}
            ),
            json.dumps(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "vas_task_list", "arguments": {"status": "bogus"}}}
            ),
            json.dumps(
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "vas_events_tail", "arguments": {"limit": -1}}}
            ),
        ],
    )
    for offset in (2, 3, 4):
        called = next(r for r in responses if r.get("id") == offset)
        assert called["result"].get("isError") is True, f"call {offset} not an error"


def test_tools_reject_invalid_arguments(monkeypatch, tmp_path):
    """Unit level: bad arguments raise ValueError, never crash the process."""
    path, _task = _seed(tmp_path)
    monkeypatch.setenv("VAS_DB", str(path))
    cases: list[tuple[Callable[..., Any], dict[str, Any]]] = [
        (mcp_server.vas_task_list, {"status": "bogus"}),
        (mcp_server.vas_events_tail, {"limit": -1}),
        (mcp_server.vas_health, {"level_id": "missing"}),
        (mcp_server.vas_task_get, {"task_id": "missing"}),
    ]
    for fn, args in cases:
        try:
            fn(**args)
        except ValueError:
            continue
        raise AssertionError(f"{getattr(fn, '__name__', fn)} accepted {args}")