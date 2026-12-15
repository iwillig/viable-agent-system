"""Skill activation capture tests (issue #145)."""

import json

import pytest

from viable_agent_system import db, evidence, provenance, session_traces, skills, tasks
from viable_agent_system.provenance import ProvenanceConflictError


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "skill subject")
    run = provenance.register_run(
        engine, task["id"], source_namespace="test:host:project", session_id="native-1",
        attempt_id="attempt-1", agent="pi", adapter_version="fixture-1", consent=True,
    )
    yield engine, path, task, run
    engine.dispose()


def test_loaded_requires_observation_not_advertisement(store):
    engine, _path, _task, run = store
    # An available/advertising state is distinct from a load.
    available = skills.record_skill_activation(
        engine, run["id"], source_event_id="listing", skill_name="tdd",
        state="available", observed_at=1.0, consent=True, source="fixture-adapter")
    loaded = skills.record_skill_activation(
        engine, run["id"], source_event_id="load-1", skill_name="tdd",
        state="loaded", observed_at=2.0, consent=True, source="fixture-adapter")
    assert available["payload"]["state"] == "available"
    assert loaded["payload"]["state"] == "loaded"
    assert loaded["payload"]["source"] == "fixture-adapter"
    activations = skills.list_skill_activations(engine, run["id"])
    assert [row["payload"]["state"] for row in activations] == ["available", "loaded"]


def test_validation_and_attribution(store):
    engine, _path, _task, run = store
    with pytest.raises(PermissionError):
        skills.record_skill_activation(engine, run["id"], source_event_id="x",
                                       skill_name="tdd", state="loaded", observed_at=1.0)
    with pytest.raises(ValueError, match="state"):
        skills.record_skill_activation(engine, run["id"], source_event_id="x",
                                       skill_name="tdd", state="installed",
                                       observed_at=1.0, consent=True, source="adapter")
    with pytest.raises(ValueError, match="attribution"):
        skills.record_skill_activation(engine, run["id"], source_event_id="x",
                                       skill_name="tdd", state="loaded",
                                       observed_at=1.0, consent=True)
    with pytest.raises(ValueError, match="SHA-256"):
        skills.record_skill_activation(engine, run["id"], source_event_id="x",
                                       skill_name="tdd", state="loaded",
                                       observed_at=1.0, consent=True, source="adapter",
                                       digest="not-a-digest")
    assert skills.list_skill_activations(engine, run["id"]) == []


def test_repeated_loads_multiple_versions_and_unload_append(store):
    engine, _path, _task, run = store
    digest_a = "a" * 64
    digest_b = "b" * 64
    skills.record_skill_activation(engine, run["id"], source_event_id="load-v1",
                                   skill_name="tdd", state="loaded", observed_at=1.0,
                                   consent=True, source="adapter", digest=digest_a)
    skills.record_skill_activation(engine, run["id"], source_event_id="load-v2",
                                   skill_name="tdd", state="loaded", observed_at=2.0,
                                   consent=True, source="adapter", digest=digest_b)
    skills.record_skill_activation(engine, run["id"], source_event_id="unload",
                                   skill_name="tdd", state="unloaded", observed_at=3.0,
                                   consent=True, source="adapter")
    activations = skills.list_skill_activations(engine, run["id"])
    assert [row["payload"]["state"] for row in activations] == ["loaded", "loaded", "unloaded"]
    assert activations[0]["payload"]["digest"] == digest_a
    assert activations[1]["payload"]["digest"] == digest_b
    # Replay is idempotent; conflicting data conflicts.
    with pytest.raises(ProvenanceConflictError):
        skills.record_skill_activation(engine, run["id"], source_event_id="load-v1",
                                       skill_name="tdd", state="loaded", observed_at=1.0,
                                       consent=True, source="adapter", digest=digest_b)


def test_claude_skill_tool_calls_are_observed_loads(store, tmp_path):
    engine, _path, _task, run = store
    log = tmp_path / "claude.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "mode", "mode": "default", "sessionId": "sess-claude-1"}),
        json.dumps({"type": "assistant", "sessionId": "sess-claude-1", "uuid": "a1",
                    "parentUuid": None, "timestamp": "2026-12-13T02:00:01.000Z",
                    "message": {"role": "assistant", "model": "test/model", "content": [
                        {"type": "tool_use", "id": "toolu_1", "name": "Skill",
                         "input": {"skill": "devtools:branch-and-pr"}}]}}),
        json.dumps({"type": "assistant", "sessionId": "sess-claude-1", "uuid": "a2",
                    "parentUuid": "a1", "timestamp": "2026-12-13T02:00:02.000Z",
                    "message": {"role": "assistant", "model": "test/model", "content": [
                        {"type": "tool_use", "id": "toolu_2", "name": "Bash",
                         "input": {"command": "ls"}}]}}),
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["status"] == "imported" and report["skill_observations"] == 1
    activations = skills.list_skill_activations(engine, run["id"])
    assert len(activations) == 1
    assert activations[0]["payload"]["skill"] == "devtools:branch-and-pr"
    assert activations[0]["payload"]["state"] == "loaded"
    assert activations[0]["payload"]["source"] == "claude-adapter"
    assert activations[0]["invocation_id"] == "a1"
    # Re-import is idempotent.
    again = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert again["skill_observations"] == 1
    assert len(skills.list_skill_activations(engine, run["id"])) == 1


def test_pi_logs_expose_no_structured_skill_loads(store, tmp_path):
    engine, _path, _task, run = store
    log = tmp_path / "pi.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-pi-1",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        json.dumps({"type": "message", "id": "m1", "parentId": None,
                    "timestamp": "2026-12-13T01:00:01.000Z",
                    "message": {"role": "user", "content": "use the tdd skill"}}),
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["status"] == "imported" and report["skill_observations"] == 0
    # A prompt mentioning a skill is not a load; the manifest says so honestly.
    assert skills.list_skill_activations(engine, run["id"]) == []
    manifest = evidence.export_manifest(engine, run["id"])
    assert manifest["skills"]["captured"] is False
    assert manifest["gaps"]["skill_activations"] is True
    assert "no observed activations" in evidence.render_index(manifest)
