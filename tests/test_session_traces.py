"""Native session trace import (#141): references, idempotence, honest gaps."""

import hashlib
import json
from typing import Any

import pytest

from viable_agent_system import db, provenance, session_traces, tasks
from viable_agent_system.provenance import ProvenanceConflictError


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "trace subject")
    run = provenance.register_run(
        engine, task["id"], source_namespace="test:host:project", session_id="native-1",
        attempt_id="attempt-1", agent="pi", adapter_version="fixture-1", consent=True,
    )
    yield engine, path, run
    engine.dispose()


def pi_log(tmp_path, name="pi.jsonl") -> Any:
    path = tmp_path / name
    path.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-pi-1",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        json.dumps({"type": "message", "id": "m1", "parentId": None,
                    "timestamp": "2026-12-13T01:00:01.000Z",
                    "message": {"role": "user", "content": "hello"}}),
        json.dumps({"type": "message", "id": "m2", "parentId": "m1",
                    "timestamp": "2026-12-13T01:00:02.000Z",
                    "message": {"role": "assistant", "content": "hi"}}),
    ]) + "\n", encoding="utf-8")
    return path


def claude_log(tmp_path, name="claude.jsonl") -> Any:
    path = tmp_path / name
    path.write_text("\n".join([
        json.dumps({"type": "mode", "mode": "default", "sessionId": "sess-claude-1"}),
        json.dumps({"type": "user", "sessionId": "sess-claude-1", "uuid": "u1",
                    "parentUuid": None, "timestamp": "2026-12-13T02:00:00.000Z",
                    "message": {"role": "user", "content": "hello"}}),
        json.dumps({"type": "assistant", "sessionId": "sess-claude-1", "uuid": "a1",
                    "parentUuid": "u1", "timestamp": "2026-12-13T02:00:01.000Z",
                    "message": {"role": "assistant", "content": "hi"}}),
    ]) + "\n", encoding="utf-8")
    return path


def test_pi_import_registers_reference_and_observations(store, tmp_path):
    engine, _tmp, run = store
    log = pi_log(tmp_path)
    before = hashlib.sha256(log.read_bytes()).hexdigest()
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["status"] == "imported" and report["runtime"] == "pi"
    assert report["session_id"] == "sess-pi-1"
    assert report["observations"] == 2 and report["snapshot"] is False
    assert report["artifact"]["capture_status"] == "partial"
    assert report["artifact"]["source_uri"] == log.as_uri()
    traces = session_traces.list_session_traces(engine, run["id"])
    assert len(traces) == 1 and traces[0]["observations"] == 3  # 2 events + summary
    assert hashlib.sha256(log.read_bytes()).hexdigest() == before


def test_claude_import_and_reimport_idempotent(store, tmp_path):
    engine, _tmp, run = store
    log = claude_log(tmp_path)
    first = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    second = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert first["artifact"] == second["artifact"]
    assert second["observations"] == 2
    assert len(session_traces.list_session_traces(engine, run["id"])) == 1


def test_changed_file_reports_conflict_not_silent_replacement(store, tmp_path):
    engine, _tmp, run = store
    log = pi_log(tmp_path)
    session_traces.import_session_trace(engine, run["id"], log, consent=True)
    log.write_text(log.read_text(encoding="utf-8") + "\n" + json.dumps(
        {"type": "message", "id": "m3", "timestamp": "2026-12-13T01:00:03.000Z",
         "message": {"role": "user", "content": "again"}}) + "\n", encoding="utf-8")
    with pytest.raises(ProvenanceConflictError):
        session_traces.import_session_trace(engine, run["id"], log, consent=True)


def test_malformed_truncated_and_timestampless_records(store, tmp_path):
    engine, _tmp, run = store
    path = tmp_path / "messy.jsonl"
    path.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-pi-2",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        "{ truncated json",
        json.dumps({"type": "message", "id": "m1"}),  # no timestamp
        "[1, 2, 3]",
        json.dumps({"type": "message", "id": "m2", "timestamp": "2026-12-13T01:00:02.000Z",
                    "message": {"role": "user", "content": "ok"}}),
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], path, consent=True)
    assert report["status"] == "imported"
    assert report["malformed_lines"] == 2
    assert report["events_without_timestamp"] == 1
    assert report["observations"] == 1


def test_missing_file_and_unsupported_format(store, tmp_path):
    engine, _tmp, run = store
    with pytest.raises(FileNotFoundError):
        session_traces.import_session_trace(engine, run["id"], tmp_path / "gone.jsonl", consent=True)
    unknown = tmp_path / "unknown.jsonl"
    unknown.write_text('{"hello": "world"}\n', encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], unknown, consent=True)
    assert report["status"] == "unsupported" and report["observations"] == 0
    assert report["artifact"]["capture_status"] == "unavailable"


def test_snapshot_requires_private_database(store, tmp_path):
    engine, db_path, run = store
    log = pi_log(tmp_path)
    db_path.chmod(0o644)
    with pytest.raises(PermissionError):
        session_traces.import_session_trace(engine, run["id"], log, consent=True, allow_content=True)
    db_path.chmod(0o600)
    report = session_traces.import_session_trace(
        engine, run["id"], log, consent=True, allow_content=True)
    assert report["snapshot"] is True and report["artifact"]["capture_status"] == "exact"
    fetched = provenance.get_artifact(engine, report["artifact"]["id"], include_content=True)
    assert fetched is not None and "sess-pi-1" in fetched["content"]


def test_manual_reference_for_unsupported_runtime(store):
    engine, _tmp, run = store
    result = session_traces.register_manual_reference(
        engine, run["id"], source_uri="file:///elsewhere/run.jsonl",
        source_event_id="manual-1", observed_at=1000.0, consent=True, note="other runtime",
    )
    assert result["artifact"]["capture_status"] == "partial"
    assert result["observation"]["payload"] == {"runtime": "manual-reference", "note": "other runtime"}
    with pytest.raises(PermissionError):
        session_traces.register_manual_reference(
            engine, run["id"], source_uri="file:///elsewhere/run.jsonl",
            source_event_id="manual-2", observed_at=1000.0)


def test_consent_required(store, tmp_path):
    engine, _tmp, run = store
    log = pi_log(tmp_path)
    with pytest.raises(PermissionError):
        session_traces.import_session_trace(engine, run["id"], log)
