"""Producer contract exercised across the CLI process boundary."""

import json
import os
import subprocess
import sys

from viable_agent_system import db, tasks


def test_snapshot_contract_over_cli(tmp_path):
    path = tmp_path / "graph.db"
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    root = tasks.add_task(engine, "Root", body="private body", check_cmd="secret-command")
    child = tasks.add_task(engine, "Child", parent_id=root["id"])
    engine.dispose()
    result = subprocess.run(
        [sys.executable, "-c", "from viable_agent_system.cli import main; main()",
         "contract", "snapshot", "--db", str(path)],
        capture_output=True, text=True, check=True, env=os.environ.copy(),
    )
    snapshot = json.loads(result.stdout)
    assert snapshot["contract_version"] == 1
    rows = snapshot["tasks"]
    assert [row["id"] for row in rows] == sorted([root["id"], child["id"]])
    assert all(set(row) == {"id", "parent_id", "title", "status", "priority", "version"} for row in rows)
    by_id = {row["id"]: row for row in rows}
    assert by_id[root["id"]]["parent_id"] is None
    assert by_id[child["id"]]["parent_id"] == root["id"]
    assert all(isinstance(row["priority"], int) and isinstance(row["version"], int) for row in rows)
    assert "private body" not in result.stdout and "secret-command" not in result.stdout


def test_empty_snapshot(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", "from viable_agent_system.cli import main; main()",
         "contract", "snapshot", "--db", str(tmp_path / "empty.db")],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(result.stdout) == {"contract_version": 1, "tasks": []}
