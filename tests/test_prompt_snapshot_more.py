"""Additional immutable prompt snapshot tests."""

from typing import Any

import pytest
from sqlalchemy import func, select

from viable_agent_system.models import ProvenanceArtifact

from viable_agent_system import db, events, prompt_snapshots, provenance, tasks


def test_changes_redaction_conflict_and_audit(tmp_path):
    path = tmp_path / "db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "test")
    run = provenance.register_run(engine, task["id"], source_namespace="x", session_id="s", attempt_id="a", agent="pi", adapter_version="1", consent=True)
    args: dict[str, Any] = dict(observed_at=1.0, kind="configured", capture_status="redacted", consent=True, allow_content=True)
    original = [{"source": "file", "role": "system", "content": "secret=[redacted]"}]
    first = prompt_snapshots.record_snapshot(engine, run["id"], source_event_id="one", layers=original, **args)
    second = prompt_snapshots.record_snapshot(engine, run["id"], source_event_id="two", layers=original, **args)
    assert first["layers"][0]["artifact_id"] == second["layers"][0]["artifact_id"]
    with pytest.raises(provenance.ProvenanceConflictError):
        prompt_snapshots.record_snapshot(engine, run["id"], source_event_id="one", layers=[{"source": "file", "role": "system", "content": "different"}], **args)
    assert len(prompt_snapshots.list_snapshots(engine, run["id"])) == 2
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(ProvenanceArtifact)).scalar_one() == 1
    assert "secret=[redacted]" not in str(events.read_events(engine))
    engine.dispose()
