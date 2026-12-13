"""Run provenance contract (#140): offline, opt-in, immutable and auditable."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from viable_agent_system import db, events, provenance, tasks, traces


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    path.chmod(0o600)
    task = tasks.add_task(engine, "provenance subject")
    yield engine, path, task
    engine.dispose()


def register(engine, task, **overrides):
    args: dict[str, Any] = dict(source_namespace="pi:host:project", session_id="session-1", attempt_id="attempt-1",
                agent="pi", adapter_version="fixture-1", consent=True)
    args.update(overrides)
    return provenance.register_run(engine, task["id"], **args)


def test_registration_replay_restart_and_attempts(store):
    engine, path, task = store
    run = register(engine, task)
    assert run["contract_version"] == 1
    assert run["agent_version"] is None and run["started_at"] is None
    assert register(engine, task) == run
    engine.dispose()
    reopened = db.make_engine(path)
    assert provenance.get_run(reopened, run["id"]) == run
    assert register(reopened, task) == run
    child = register(reopened, task, attempt_id="attempt-2", parent_run_id=run["id"], relationship="continuation")
    other_agent = register(reopened, task, source_namespace="claude:host:project", agent="claude")
    assert len({run["id"], child["id"], other_agent["id"]}) == 3
    assert len(provenance.list_runs(reopened, task["id"])) == 3
    with pytest.raises(provenance.ProvenanceConflictError):
        register(reopened, task, agent_version="changed")
    assert len(events.read_events(reopened, record_type="provenance_run")) == 3
    reopened.dispose()


def record_model(engine, run, **overrides):
    kwargs: dict[str, Any] = {
        "model_name": "Qwen/Qwen4-35B-A3B:featherless-ai", "model_capture_status": "exact",
        "observed_at": 1.0, "consent": True,
    }
    kwargs.update(overrides)
    return provenance.record_model(engine, run["id"], **kwargs)


def test_explicit_model_name_and_parsed_details(store):
    engine, _path, task = store
    run = register(engine, task)
    model = record_model(engine, run)
    assert model["model_name"] == "Qwen/Qwen4-35B-A3B:featherless-ai"
    assert model["model_provider"] == "Qwen"
    assert model["model_revision"] == "featherless-ai"
    assert model["model_details"] == {"parameter_count": "35B", "active_parameters": "3B"}
    quant = record_model(engine, run, model_name="Qwen/Qwen4-35B-A3B-ud-Q4_K_M:featherless-ai")
    assert quant["model_details"]["quantization"] == "Q4_K_M"
    assert record_model(engine, run) == model
    explicit = record_model(engine, run, model_name="explicit-model-1", source_event_id="same-source-event")
    assert explicit["model_name"] == "explicit-model-1"
    with pytest.raises(provenance.ProvenanceConflictError):
        record_model(engine, run, model_name="explicit-model-2", source_event_id="same-source-event")
    with pytest.raises(ValueError):
        record_model(engine, run, model_name=None, source_event_id="missing-name")
    with pytest.raises(ValueError):
        record_model(engine, run, model_name=" ", model_capture_status="partial")
    unknown = record_model(engine, run, model_name="local-test-model", model_capture_status="partial")
    assert unknown["model_provider"] is None and unknown["model_revision"] is None
    assert unknown["model_details"] == {}
    audit = events.read_events(engine, record_type="provenance_model")
    assert len(audit) == 4 and "Qwen/Qwen4-35B-A3B:featherless-ai" not in str(audit)


def test_opt_in_and_validation(store):
    engine, _path, task = store
    with pytest.raises(PermissionError):
        register(engine, task, consent=False)
    with pytest.raises(ValueError):
        register(engine, task, source_namespace=" ")
    with pytest.raises(ValueError):
        register(engine, task, relationship="subagent")
    with pytest.raises(KeyError):
        register(engine, {"id": "missing"})
    assert provenance.list_runs(engine, task["id"]) == []


def test_artifact_snapshot_permissions_and_no_raw_audit_payload(store):
    engine, path, task = store
    run = register(engine, task)
    kwargs: dict[str, Any] = dict(capture_status="exact", content="private prompt", consent=True)
    with pytest.raises(PermissionError):
        provenance.add_artifact(engine, run["id"], "prompt-v1", **kwargs)
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        provenance.add_artifact(engine, run["id"], "prompt-v1", allow_content=True, **kwargs)
    path.chmod(0o600)
    artifact = provenance.add_artifact(engine, run["id"], "prompt-v1", allow_content=True, **kwargs)
    assert "content" not in artifact
    assert artifact["sha256"] == hashlib.sha256(b"private prompt").hexdigest()
    snapshot = provenance.get_artifact(engine, artifact["id"], include_content=True)
    assert snapshot is not None and snapshot["content"] == "private prompt"
    assert provenance.add_artifact(engine, run["id"], "prompt-v1", allow_content=True, **kwargs) == artifact
    with pytest.raises(provenance.ProvenanceConflictError):
        provenance.add_artifact(engine, run["id"], "prompt-v1", capture_status="exact",
                                content="changed", consent=True, allow_content=True)
    audit = events.read_events(engine, record_type="provenance_artifact")
    assert len(audit) == 1
    assert "private prompt" not in str(audit)
    assert "prompt-v1" not in str(audit)


def test_reference_is_partial_not_an_exact_snapshot(store):
    engine, _path, task = store
    run = register(engine, task)
    with pytest.raises(ValueError):
        provenance.add_artifact(engine, run["id"], "ref", capture_status="exact", source_uri="file:///missing", consent=True)
    ref = provenance.add_artifact(engine, run["id"], "ref", capture_status="partial", source_uri="file:///missing", consent=True)
    assert ref["sha256"] is None
    unavailable = provenance.add_artifact(engine, run["id"], "unknown", capture_status="unavailable", consent=True)
    assert unavailable["source_uri"] is None
    assert unavailable["sha256"] is None


def test_observations_preserve_times_scope_unknowns_and_replay(store):
    engine, _path, task = store
    run = register(engine, task)
    ref = provenance.add_artifact(engine, run["id"], "native", capture_status="partial", source_uri="file:///trace", consent=True)
    kwargs: dict[str, Any] = dict(capture_status="partial", observed_at=10.0, artifact_id=ref["id"],
                  payload={"configured_model": "alias", "reported_model": None}, consent=True)
    observation = provenance.add_observation(engine, run["id"], "event-1", "model", **kwargs)
    assert observation["effective_at"] is None
    assert observation["payload"]["reported_model"] is None
    assert provenance.add_observation(engine, run["id"], "event-1", "model", **kwargs) == observation
    with pytest.raises(provenance.ProvenanceConflictError):
        provenance.add_observation(engine, run["id"], "event-1", "prompt", **kwargs)
    second = provenance.add_observation(engine, run["id"], "event-2", "lifecycle", capture_status="exact",
                                        observed_at=20, effective_at=5, invocation_id="request-2",
                                        payload={"state": "failed"}, consent=True)
    assert second["effective_at"] == 5
    assert provenance.list_observations(engine, run["id"]) == [observation, second]
    other = register(engine, task, attempt_id="other")
    with pytest.raises(ValueError, match="same run"):
        provenance.add_observation(engine, other["id"], "wrong", "trace", **kwargs)
    with pytest.raises(PermissionError):
        provenance.add_observation(engine, run["id"], "no-consent", "trace", capture_status="partial", observed_at=20)
    assert events.verify_chain(engine) == []


def test_audit_and_registration_rollback_together(store, monkeypatch):
    engine, _path, task = store
    def fail(*args, **kwargs):
        raise RuntimeError("audit unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(events, "append_event", fail)
        with pytest.raises(RuntimeError, match="audit unavailable"):
            register(engine, task)
    assert provenance.list_runs(engine, task["id"]) == []
    assert register(engine, task)


def test_concurrent_registration_is_idempotent_and_chain_is_valid(store):
    engine, _path, task = store
    with ThreadPoolExecutor(max_workers=4) as pool:
        runs = list(pool.map(lambda _: register(engine, task), range(4)))
    assert len({r["id"] for r in runs}) == 1
    assert len(events.read_events(engine, record_type="provenance_run")) == 1
    assert events.verify_chain(engine) == []


@pytest.mark.parametrize("table", ["provenance_runs", "provenance_artifacts", "provenance_observations"])
@pytest.mark.parametrize("operation", ["UPDATE {table} SET id=id", "DELETE FROM {table}"])
def test_sql_mutations_are_rejected(store, table, operation):
    engine, _path, task = store
    run = register(engine, task)
    provenance.add_artifact(engine, run["id"], "ref", capture_status="unavailable", consent=True)
    provenance.add_observation(engine, run["id"], "e", "trace", capture_status="unavailable", observed_at=1, consent=True)
    with pytest.raises(IntegrityError, match="immutable"):
        with engine.begin() as conn:
            conn.execute(text(operation.format(table=table)))


def test_upgrade_preserves_existing_task_trace_and_sync_projection(tmp_path):
    from alembic import command
    from viable_agent_system import sync
    path = tmp_path / "old.db"
    cfg = db._alembic_config(f"sqlite:///{path}", db.MIGRATIONS_DIR)
    command.upgrade(cfg, "0005")
    engine = db.make_engine(path)
    task = tasks.add_task(engine, "old task")
    trace = traces.add_trace(engine, task["id"], "observation", "old trace")
    assert db.ensure_migrated(engine) == "0007"
    assert tasks.get_task(engine, task["id"]) == task
    assert traces.get_trace(engine, trace["id"]) == trace
    assert path.with_name(path.name + ".bak").exists()
    run = register(engine, task)
    assert sync._project_fields(task) == {"status": "todo", "title": "old task", "priority": 2}
    assert "source_namespace" not in sync._project_fields(task)
    assert provenance.get_run(engine, run["id"])
    engine.dispose()


def test_redacted_snapshot_and_private_backup(store):
    engine, path, task = store
    run = register(engine, task)
    redacted = provenance.add_artifact(engine, run["id"], "redacted-v1", capture_status="redacted",
                                      content="token=<REDACTED>", allow_content=True, consent=True)
    assert redacted["sha256"] == hashlib.sha256(b"token=<REDACTED>").hexdigest()
    db._backup_database(path)
    assert path.with_name(path.name + ".bak").stat().st_mode & 0o077 == 0
    with pytest.raises(ValueError):
        provenance.add_artifact(engine, run["id"], "invalid", capture_status="unavailable", content="not unavailable", consent=True)


def test_invalid_observation_and_missing_reference_rejected(store):
    engine, _path, task = store
    run = register(engine, task)
    for overrides in ({"kind": "guess"}, {"capture_status": "unknown"}, {"observed_at": float("nan")},
                      {"effective_at": float("inf")}, {"payload": {"value": float("nan")}},
                      {"artifact_id": "missing"}):
        args: dict[str, Any] = dict(kind="model", capture_status="partial", observed_at=1, consent=True)
        args.update(overrides)
        with pytest.raises(ValueError):
            provenance.add_observation(engine, run["id"], "invalid", **args)
    assert provenance.list_observations(engine, run["id"]) == []
    with pytest.raises(PermissionError):
        provenance.add_artifact(engine, run["id"], "no-consent", capture_status="unavailable")


def test_documented_reference_example(store):
    from pathlib import Path
    engine, _path, task = store
    document = (Path(__file__).parents[1] / "docs" / "provenance.md").read_text()
    example = document.split("```python\n", 1)[1].split("```", 1)[0]
    scope = {"engine": engine, "task_id": task["id"]}
    exec(compile(example, "docs/provenance.md", "exec"), scope)
    assert scope["artifact"]["capture_status"] == "partial"
    assert scope["run"]["agent_version"] is None
