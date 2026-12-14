"""Prompt snapshot contract tests for issue #143."""

import hashlib
import json
from typing import Any

import pytest

from viable_agent_system import db, provenance, prompt_snapshots, tasks


@pytest.fixture
def run(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "prompt subject")
    record = provenance.register_run(engine, task["id"], source_namespace="test", session_id="s",
                                     attempt_id="a", agent="pi", adapter_version="test", consent=True)
    yield engine, record["id"]
    engine.dispose()


def test_snapshot_order_content_and_replay(run):
    engine, run_id = run
    layers = [{"source": "system", "role": "system", "content": "first\n"},
              {"source": "project", "role": "developer", "content": "second"}]
    args: dict[str, Any] = dict(source_event_id="activation-1", observed_at=100.0, kind="observed",
                capture_status="partial", layers=layers, consent=True, allow_content=True)
    first = prompt_snapshots.record_snapshot(engine, run_id, **args)
    assert prompt_snapshots.record_snapshot(engine, run_id, **args) == first
    assert [layer["source"] for layer in first["layers"]] == ["system", "project"]
    assert first["layers"][0]["sha256"] == hashlib.sha256(b"first\n").hexdigest()
    assert "content" not in first["layers"][0]
    content = provenance.get_artifact(engine, first["layers"][0]["artifact_id"], include_content=True)
    assert content is not None and content["content"] == "first\n"


def test_configured_files_preserve_historical_bytes_and_private_gate(run, tmp_path):
    engine, run_id = run
    path = tmp_path / "instructions.md"
    path.write_bytes(b"old\r\n")
    args: dict[str, Any] = dict(source_event_id="file-1", observed_at=5.0,
                                files=[(path, "system")], consent=True, allow_content=True)
    first = prompt_snapshots.capture_configured_files(engine, run_id, **args)
    assert first["capture_status"] == "partial"
    assert first["layers"][0]["sha256"] == hashlib.sha256(b"old\r\n").hexdigest()
    path.write_bytes(b"new\n")
    args.update(source_event_id="file-2", observed_at=6.0)
    second = prompt_snapshots.capture_configured_files(engine, run_id, **args)
    assert first["layers"][0]["artifact_id"] != second["layers"][0]["artifact_id"]
    engine.dispose()
    reopened = db.make_engine(tmp_path / "private.db")
    snapshots = prompt_snapshots.list_snapshots(reopened, run_id)
    assert len(snapshots) == 2
    artifact = provenance.get_artifact(reopened, first["layers"][0]["artifact_id"], include_content=True)
    assert artifact is not None and artifact["content"] == "old\r\n"
    (tmp_path / "private.db").chmod(0o644)
    with pytest.raises(PermissionError):
        provenance.get_artifact(reopened, first["layers"][0]["artifact_id"], include_content=True)
    (tmp_path / "private.db").chmod(0o600)
    reopened.dispose()


def test_pi_system_import_is_partial_scoped_and_idempotent(run, tmp_path):
    engine, run_id = run
    path = tmp_path / "session.jsonl"
    records = [{"type": "session", "version": 3, "id": "s"},
               {"type": "message", "id": "m1", "timestamp": "2026-12-13T01:00:00Z",
                "message": {"role": "system", "content": "first prompt"}},
               {"type": "message", "id": "m2", "timestamp": "2026-12-13T01:01:00Z",
                "message": {"role": "system", "content": "second prompt"}}]
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    before = path.read_bytes()
    with pytest.raises(PermissionError):
        prompt_snapshots.import_pi_system_messages(engine, run_id, path)
    first = prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)
    assert len(first) == 2 and all(row["capture_status"] == "partial" for row in first)
    assert prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True) == first
    assert path.read_bytes() == before
    records[0]["id"] = "different"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    with pytest.raises(ValueError, match="session ID"):
        prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)


def test_pi_import_rolls_back_earlier_activation_on_later_conflict(run, tmp_path):
    from sqlalchemy import func, select
    from viable_agent_system.models import ProvenanceArtifact
    engine, run_id = run
    path = tmp_path / "session.jsonl"
    def message(identifier, content):
        return {"type": "message", "id": identifier, "timestamp": "2026-12-13T01:00:00Z",
                "message": {"role": "system", "content": content}}
    header = {"type": "session", "version": 3, "id": "s"}
    path.write_text("\n".join(json.dumps(r) for r in [header, message("m2", "old")]) + "\n")
    prior = prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)
    path.write_text("\n".join(json.dumps(r) for r in [header, message("m1", "new"), message("m2", "changed")]) + "\n")
    with pytest.raises(provenance.ProvenanceConflictError):
        prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)
    assert prompt_snapshots.list_snapshots(engine, run_id) == prior
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(ProvenanceArtifact)).scalar_one() == 1


def test_snapshot_audit_failure_rolls_back(run, monkeypatch):
    from sqlalchemy import func, select
    from viable_agent_system import events
    from viable_agent_system.models import ProvenanceArtifact
    engine, run_id = run
    def fail(*args, **kwargs):
        raise RuntimeError("audit failure")
    monkeypatch.setattr(events, "append_event", fail)
    with pytest.raises(RuntimeError, match="audit failure"):
        prompt_snapshots.record_snapshot(engine, run_id, source_event_id="failure", observed_at=1,
            kind="observed", capture_status="partial", layers=[{"source": "x", "role": "system", "content": "private"}],
            consent=True, allow_content=True)
    assert prompt_snapshots.list_snapshots(engine, run_id) == []
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(ProvenanceArtifact)).scalar_one() == 0


def test_pi_import_rejects_unsupported_or_incomplete_records(run, tmp_path):
    engine, run_id = run
    path = tmp_path / "session.jsonl"
    header = {"type": "session", "version": 99, "id": "s"}
    path.write_text(json.dumps(header) + "\n")
    with pytest.raises(ValueError, match="unsupported"):
        prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)
    header["version"] = 3
    bad = {"type": "message", "id": "m1", "message": {"role": "system", "content": "secret"}}
    path.write_text(json.dumps(header) + "\n" + json.dumps(bad) + "\n")
    with pytest.raises(ValueError, match="timestamp"):
        prompt_snapshots.import_pi_system_messages(engine, run_id, path, consent=True, allow_content=True)
    assert prompt_snapshots.list_snapshots(engine, run_id) == []


def test_file_capture_rejects_before_reading_without_consent(run, tmp_path, monkeypatch):
    from pathlib import Path
    engine, run_id = run
    path = tmp_path / "private.md"
    path.write_text("sensitive")
    def forbidden(*args, **kwargs):
        raise AssertionError("file was read without authorization")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    with pytest.raises(PermissionError):
        prompt_snapshots.capture_configured_files(engine, run_id, source_event_id="e", observed_at=1,
                                                  files=[(path, "system")], allow_content=True)
    with pytest.raises(PermissionError):
        prompt_snapshots.capture_configured_files(engine, run_id, source_event_id="e", observed_at=1,
                                                  files=[(path, "system")], consent=True)
    with pytest.raises(KeyError):
        prompt_snapshots.capture_configured_files(engine, "missing", source_event_id="e", observed_at=1,
                                                  files=[(path, "system")], consent=True, allow_content=True)
    with pytest.raises(ValueError):
        prompt_snapshots.capture_configured_files(engine, run_id, source_event_id="", observed_at=1,
                                                  files=[(path, "system")], consent=True, allow_content=True)
    assert prompt_snapshots.list_snapshots(engine, run_id) == []


def test_source_reference_and_snapshot_content_do_not_enter_audit(run):
    from viable_agent_system import events
    engine, run_id = run
    snapshot = prompt_snapshots.record_snapshot(engine, run_id, source_event_id="safe", observed_at=1,
        kind="observed", capture_status="partial", layers=[{"source": "private-source", "role": "system", "content": "secret-prompt"}],
        consent=True, allow_content=True)
    assert "secret-prompt" not in str(snapshot)
    audit = str(events.read_events(engine))
    assert "secret-prompt" not in audit and "private-source" not in audit


def test_snapshot_consent_and_unknown_layers(run):
    engine, run_id = run
    with pytest.raises(PermissionError):
        prompt_snapshots.record_snapshot(engine, run_id, source_event_id="e", observed_at=1,
                                         kind="configured", capture_status="partial", layers=[])
    result = prompt_snapshots.record_snapshot(engine, run_id, source_event_id="e", observed_at=1,
                                              kind="observed", capture_status="unavailable", layers=[], consent=True)
    assert result["layers"] == []
