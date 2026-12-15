"""Outcome links and evidence manifest tests (issue #144)."""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import cli, db, evidence, provenance, prompt_snapshots, session_traces, tasks
from viable_agent_system.provenance import ProvenanceConflictError


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "evidence subject")
    run = provenance.register_run(
        engine, task["id"], source_namespace="test:host:project", session_id="native-1",
        attempt_id="attempt-1", agent="pi", adapter_version="fixture-1", consent=True,
    )
    yield engine, path, task, run
    engine.dispose()


def test_outcome_records_state_and_checks(store):
    engine, _path, _task, run = store
    outcome = evidence.record_outcome(
        engine, run["id"], source_event_id="run-end", state="completed",
        observed_at=100.0, consent=True,
        checks=[{"command": "just test", "exit_code": 0, "expected_exit_code": 0,
                 "evidence": "file:///tmp/test.log"}],
    )
    assert outcome["kind"] == "outcome"
    assert outcome["payload"] == {"state": "completed", "checks": [
        {"command": "just test", "exit_code": 0, "expected_exit_code": 0,
         "evidence": "file:///tmp/test.log"}]}
    # Replay is idempotent; conflicting data is a conflict.
    assert evidence.record_outcome(
        engine, run["id"], source_event_id="run-end", state="completed",
        observed_at=100.0, consent=True,
        checks=[{"command": "just test", "exit_code": 0, "expected_exit_code": 0,
                 "evidence": "file:///tmp/test.log"}])["id"] == outcome["id"]
    with pytest.raises(ProvenanceConflictError):
        evidence.record_outcome(engine, run["id"], source_event_id="run-end",
                                state="failed", observed_at=100.0, consent=True)


def test_outcome_validation(store):
    engine, _path, _task, run = store
    with pytest.raises(PermissionError):
        evidence.record_outcome(engine, run["id"], source_event_id="x", state="completed",
                                observed_at=1.0)
    with pytest.raises(ValueError, match="state"):
        evidence.record_outcome(engine, run["id"], source_event_id="x", state="success",
                                observed_at=1.0, consent=True)
    with pytest.raises(ValueError, match="exit_code"):
        evidence.record_outcome(engine, run["id"], source_event_id="x", state="failed",
                                observed_at=1.0, consent=True,
                                checks=[{"command": "c", "exit_code": "0"}])
    with pytest.raises(ValueError, match="command and exit_code"):
        evidence.record_outcome(engine, run["id"], source_event_id="x", state="failed",
                                observed_at=1.0, consent=True, checks=[{"command": "c"}])
    assert evidence.list_outcomes(engine, run["id"]) == []


def test_failed_and_cancelled_runs_retained(store):
    engine, _path, _task, run = store
    evidence.record_outcome(engine, run["id"], source_event_id="first", state="failed",
                            observed_at=1.0, consent=True,
                            checks=[{"command": "just test", "exit_code": 1,
                                     "expected_exit_code": 0}])
    evidence.record_outcome(engine, run["id"], source_event_id="second", state="cancelled",
                            observed_at=2.0, consent=True)
    outcomes = evidence.list_outcomes(engine, run["id"])
    assert [row["payload"]["state"] for row in outcomes] == ["failed", "cancelled"]


def test_manifest_end_to_end_with_restart(store, tmp_path):
    engine, path, task, run = store
    run_id = run["id"]
    # Native trace import.
    log = tmp_path / "pi.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-1",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        json.dumps({"type": "message", "id": "m1", "parentId": None,
                    "timestamp": "2026-12-13T01:00:01.000Z",
                    "message": {"role": "user", "content": "hello"}}),
    ]) + "\n", encoding="utf-8")
    session_traces.import_session_trace(engine, run_id, log, consent=True)
    # Model observation.
    provenance.record_model_observation(engine, run_id, role="reported",
                                        model_capture_status="exact", observed_at=2.0,
                                        model_name="test/model-q4", source="fixture",
                                        consent=True)
    # Prompt snapshot with retained content.
    prompt_snapshots.record_snapshot(
        engine, run_id, source_event_id="activation", observed_at=3.0,
        kind="observed", capture_status="partial",
        layers=[{"source": "system", "role": "system", "content": "secret prompt text"}],
        consent=True, allow_content=True)
    # Observed skill activation.
    from viable_agent_system import skills
    skills.record_skill_activation(engine, run_id, source_event_id="load-1",
                                   skill_name="tdd", state="loaded", observed_at=3.5,
                                   consent=True, source="fixture-adapter")
    # Observed outcome with a check.
    evidence.record_outcome(engine, run_id, source_event_id="end", state="completed",
                            observed_at=4.0, consent=True,
                            checks=[{"command": "just test", "exit_code": 0,
                                     "expected_exit_code": 0}])
    manifest = evidence.export_manifest(engine, run_id)
    assert manifest["manifest_schema_version"] == 1
    assert manifest["run"]["id"] == run_id
    assert manifest["outcomes"][0]["payload"]["state"] == "completed"
    assert len(manifest["session_traces"]) == 1
    assert manifest["model_observations"][0]["model_name"] == "test/model-q4"
    assert len(manifest["prompt_snapshots"]) == 1
    assert len(manifest["skill_activations"]) == 1
    assert manifest["skills"]["captured"] is True
    assert all(not gap for gap in manifest["gaps"].values())
    # Default-safe: no raw content anywhere in the manifest.
    assert "secret prompt text" not in json.dumps(manifest)
    text = evidence.render_index(manifest)
    assert "outcome: completed" in text and "just test" in text
    assert "secret prompt text" not in text
    # Restart: reopen the database and the manifest is stable.
    engine.dispose()
    reopened = db.make_engine(path)
    assert evidence.export_manifest(reopened, run_id) == manifest
    reopened.dispose()


def test_manifest_reports_gaps_and_rejects_unknown_run(store):
    engine, _path, _task, run = store
    manifest = evidence.export_manifest(engine, run["id"])
    assert all(manifest["gaps"].values())
    assert manifest["outcomes"] == []
    with pytest.raises(KeyError):
        evidence.export_manifest(engine, "missing")


def test_manifest_navigation_links_back(store):
    engine, _path, _task, run = store
    run_id = run["id"]
    outcome = evidence.record_outcome(engine, run_id, source_event_id="end",
                                      state="completed", observed_at=1.0, consent=True)
    manifest = evidence.export_manifest(engine, run_id)
    # Every outcome in the manifest resolves through the run's observations.
    listed = provenance.list_observations(engine, run_id)
    assert {row["id"] for row in manifest["outcomes"]} <= {row["id"] for row in listed}
    assert outcome["id"] in {row["id"] for row in listed}
    # Artifact references in the manifest are metadata, resolvable by ID.
    for artifact in manifest["artifacts"]:
        assert "content" not in artifact


def test_cli_provenance_commands(store):
    engine, path, task, run = store
    evidence.record_outcome(engine, run["id"], source_event_id="end", state="completed",
                            observed_at=1.0, consent=True)
    runner = CliRunner()
    result = runner.invoke(cli.main, ["provenance", "runs", task["id"], "--db", str(path)])
    assert result.exit_code == 0 and run["id"] in result.output
    result = runner.invoke(cli.main, ["provenance", "manifest", run["id"], "--db", str(path)])
    assert result.exit_code == 0 and "outcome: completed" in result.output
    result = runner.invoke(cli.main, ["provenance", "manifest", run["id"], "--json",
                                      "--db", str(path)])
    assert result.exit_code == 0
    manifest = json.loads(result.output)
    assert manifest["manifest_schema_version"] == 1
    result = runner.invoke(cli.main, ["provenance", "manifest", "missing", "--db", str(path)])
    assert result.exit_code != 0
