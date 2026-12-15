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
import threading
import time
from collections.abc import Callable
from typing import Any

from click.testing import CliRunner

from viable_agent_system import db, events, mcp_server, tasks, traces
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
    "vas_provenance_manifest",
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


def test_provenance_manifest_tool_returns_facts(tmp_path):
    from viable_agent_system import evidence, provenance

    path, task = _seed(tmp_path)
    engine = db.make_engine(path)
    run = provenance.register_run(
        engine, task["id"], source_namespace="test", session_id="s",
        attempt_id="a", agent="pi", adapter_version="1", consent=True)
    evidence.record_outcome(engine, run["id"], source_event_id="end", state="completed",
                            observed_at=1.0, consent=True)
    engine.dispose()
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "vas_provenance_manifest",
                            "arguments": {"run_id": run["id"]}}}
            ),
        ],
    )
    called = next(r for r in responses if r.get("id") == 2)
    payload = _payload(called)
    assert payload["manifest_schema_version"] == 1
    assert payload["outcomes"][0]["payload"]["state"] == "completed"
    assert payload["skills"]["captured"] is False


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

MUTATION_TOOLS = {
    "vas_task_add",
    "vas_task_update",
    "vas_task_claim",
    "vas_task_release",
    "vas_task_complete",
    "vas_trace_add",
}


def test_tools_list_advertises_mutation_surface(tmp_path):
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
    assert MUTATION_TOOLS <= names


def test_task_add_records_mcp_writer(monkeypatch, tmp_path):
    path, _task = _seed(tmp_path)
    monkeypatch.setenv("VAS_DB", str(path))
    task = mcp_server.vas_task_add("MCP-created", priority=1)["task"]
    assert task["status"] == "todo"
    rows = events.read_events(db.make_engine(path), record_id=task["id"])
    created = [row for row in rows if row["type"] == "task.created"]
    assert created, "no task.created event"
    assert created[0]["writer"] == "mcp"


def test_claim_release_complete_cycle(monkeypatch, tmp_path):
    path, _task = _seed(tmp_path)
    monkeypatch.setenv("VAS_DB", str(path))
    task = mcp_server.vas_task_add("cycle")["task"]
    claimed = mcp_server.vas_task_claim(task["id"], owner="agent")
    assert claimed["task"]["status"] == "in_progress"
    assert mcp_server.vas_task_release(task["id"], owner="agent") == {"released": True}
    done = mcp_server.vas_task_complete(task["id"])
    assert done["task"]["status"] == "done"
    try:
        mcp_server.vas_task_release(task["id"], owner="agent")
    except ValueError:
        pass
    else:
        raise AssertionError("releasing a finished task should raise")


def test_trace_add_and_validation(monkeypatch, tmp_path):
    path, _task = _seed(tmp_path)
    monkeypatch.setenv("VAS_DB", str(path))
    task = mcp_server.vas_task_add("traced")["task"]
    mcp_server.vas_trace_add(task["id"], "thought", "checking in")
    assert len(traces.list_traces(db.make_engine(path), task["id"])) == 1
    for bad in (
        lambda: mcp_server.vas_task_add("   "),
        lambda: mcp_server.vas_task_update(task["id"]),
    ):
        try:
            bad()
        except ValueError:
            continue
        raise AssertionError("invalid mutation accepted")


def test_task_add_over_the_wire(tmp_path):
    path, _task = _seed(tmp_path)
    responses = _stdio_session(
        path,
        [
            json.dumps(INITIALIZE),
            json.dumps(INITIALIZED),
            json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "vas_task_add", "arguments": {"title": "wire-created"}}}
            ),
        ],
    )
    called = next(r for r in responses if r.get("id") == 2)
    assert called["result"].get("isError") is not True
    rows = tasks.list_tasks(db.make_engine(path))
    assert any(row["title"] == "wire-created" for row in rows)


def test_tools_bootstrap_unmigrated_database(monkeypatch, tmp_path):
    """Regression (issue #129): _engine() must migrate on first access.

    Every other test seeds via `vas init` first, so the unmigrated path was
    never exercised: against a fresh database every tool call failed with
    `no such table: tasks`.
    """
    path = tmp_path / "fresh.db"
    monkeypatch.setenv("VAS_DB", str(path))
    assert not path.exists()
    task = mcp_server.vas_task_add("fresh-db task", priority=1)["task"]
    assert task["status"] == "todo"
    listed = mcp_server.vas_task_list()
    assert any(row["title"] == "fresh-db task" for row in listed["tasks"])


def test_task_list_over_the_wire_on_fresh_database(tmp_path):
    """Same regression over the wire: the first tools/call bootstraps."""
    path = tmp_path / "fresh-wire.db"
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
    assert called["result"].get("isError") is not True
    assert _payload(called)["tasks"] == []


def test_concurrent_first_calls_on_fresh_database(monkeypatch, tmp_path):
    """Regression (issue #129): concurrent tool calls on a fresh database.

    The MCP server serves tool calls concurrently; without serialisation,
    two first calls race inside ensure_migrated. The loser can leave the
    database with a stale alembic stamp while the schema is ahead, and
    every later call then fails on already-created tables — bricking the
    database.
    """
    path = tmp_path / "fresh-race.db"
    monkeypatch.setenv("VAS_DB", str(path))
    errors: list[BaseException] = []

    def add(i: int) -> None:
        try:
            mcp_server.vas_task_add(f"race-{i}")
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=add, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors, f"concurrent first calls failed: {errors}"
    # The database must end usable: every write committed, no bricking.
    listed = mcp_server.vas_task_list()
    assert {row["title"] for row in listed["tasks"]} == {
        f"race-{i}" for i in range(4)
    }
