"""Observed model identity and runtime configuration (#142)."""

import json
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from viable_agent_system import db, events, provenance, session_traces, tasks
from viable_agent_system.provenance import ProvenanceConflictError


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "private.db"
    path.touch(mode=0o600)
    engine = db.make_engine(path)
    db.ensure_migrated(engine)
    task = tasks.add_task(engine, "model subject")
    run = provenance.register_run(
        engine, task["id"], source_namespace="test:host:project", session_id="native-1",
        attempt_id="attempt-1", agent="pi", adapter_version="fixture-1", consent=True,
    )
    yield engine, tmp_path, run
    engine.dispose()


def observe(engine, run, **overrides):
    kwargs: dict[str, Any] = {
        "role": "reported", "model_name": "Qwen/Qwen4-35B-A3B:featherless-ai",
        "model_capture_status": "exact", "observed_at": 100.0,
        "source_event_id": "obs-1", "source": "pi-adapter", "consent": True,
    }
    kwargs.update(overrides)
    return provenance.record_model_observation(engine, run["id"], **kwargs)


def test_configured_and_reported_stay_distinct(store):
    engine, _tmp, run = store
    configured = observe(engine, run, role="configured", model_name="qwen-alias",
                         source_event_id="cfg-1")
    reported = observe(engine, run, model_name="Qwen/Qwen4-35B-A3B:featherless-ai",
                       source_event_id="rep-1")
    assert configured["role"] == "configured" and configured["model_name"] == "qwen-alias"
    assert configured["model_provider"] is None and configured["model_revision"] is None
    assert reported["model_provider"] == "Qwen"
    assert reported["model_revision"] == "featherless-ai"
    with pytest.raises(ValueError):
        observe(engine, run, role="guessed", source_event_id="bad")


def test_switch_and_fallback_append_and_preserve_history(store):
    engine, _tmp, run = store
    first = observe(engine, run, model_name="model-a:rev1", observed_at=100.0,
                    source_event_id="switch-1")
    second = observe(engine, run, model_name="model-b:rev2", observed_at=101.0,
                     source_event_id="switch-2")
    fallback = observe(engine, run, model_capture_status="unavailable", model_name=None,
                       observed_at=102.0, source_event_id="switch-3")
    listed = provenance.list_model_observations(engine, run["id"])
    assert [row["id"] for row in listed] == [first["id"], second["id"], fallback["id"]]
    assert listed[2]["model_name"] is None and listed[2]["capture_status"] == "unavailable"
    assert provenance.get_run(engine, run["id"]) is not None  # run history untouched


def test_invocation_scope_and_effective_intervals(store):
    engine, _tmp, run = store
    session_level = observe(engine, run, source_event_id="sess-1")
    invocation = observe(engine, run, invocation_id="request-9", effective_at=99.0,
                         source_event_id="inv-1")
    assert session_level["invocation_id"] is None and session_level["effective_at"] is None
    assert invocation["invocation_id"] == "request-9" and invocation["effective_at"] == 99.0


def test_duplicate_import_idempotent_and_conflict_rejected(store):
    engine, _tmp, run = store
    first = observe(engine, run)
    assert observe(engine, run) == first
    with pytest.raises(ProvenanceConflictError):
        observe(engine, run, model_name="different-model:rev9")
    assert len(provenance.list_model_observations(engine, run["id"])) == 1


def test_missing_fields_stay_unknown_and_manual_attribution_required(store):
    engine, _tmp, run = store
    unknown = observe(engine, run, runtime_version=None, effective_at=None, options=None,
                      source_event_id="unknown-1")
    assert unknown["runtime_version"] is None and unknown["options"] is None
    with pytest.raises(ValueError, match="attribution"):
        observe(engine, run, source="manual", source_event_id="manual-1")
    manual = observe(engine, run, source="manual:reviewer", source_event_id="manual-2")
    assert manual["source"] == "manual:reviewer"


def test_options_reject_credentials_and_keep_scalars(store):
    engine, _tmp, run = store
    kept = observe(engine, run, options={"temperature": 0.2, "reasoning_effort": "medium",
                                         "context_limit": None}, source_event_id="opts-1")
    assert kept["options"] == {"temperature": 0.2, "reasoning_effort": "medium",
                               "context_limit": None}
    for bad in ({"api_key": "***"}, {"Authorization": "***"}, {"auth_token": "***"}):
        with pytest.raises(ValueError, match="credentials"):
            observe(engine, run, options=bad, source_event_id=f"bad-{list(bad)[0]}")
    with pytest.raises(ValueError):
        observe(engine, run, options={"nested": {"a": 1}}, source_event_id="nested-1")
    audit = events.read_events(engine, record_type="provenance_model_observation")
    assert len(audit) == 1 and "temperature" not in str(audit)


def test_immutability_triggers(store):
    engine, _tmp, run = store
    observe(engine, run)
    with pytest.raises(IntegrityError, match="immutable"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE provenance_model_observations SET role='configured'"))
    with pytest.raises(IntegrityError, match="immutable"):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM provenance_model_observations"))


def test_pi_adapter_captures_switches_and_invocations(store, tmp_path):
    engine, _tmp, run = store
    log = tmp_path / "pi.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-pi-m",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        json.dumps({"type": "model_change", "id": "mc1", "timestamp": "2026-12-13T01:00:01.000Z",
                    "provider": "hf-router", "modelId": "Qwen/Qwen4-35B-A3B:featherless-ai"}),
        json.dumps({"type": "message", "id": "m1", "timestamp": "2026-12-13T01:00:02.000Z",
                    "message": {"role": "assistant", "content": "hi",
                                "model": "Qwen/Qwen4-35B-A3B:featherless-ai",
                                "provider": "hf-router"}}),
        json.dumps({"type": "model_change", "id": "mc2", "timestamp": "2026-12-13T01:00:03.000Z",
                    "provider": "macbook", "modelId": "qwen4-35b-a3b-ud-q4"}),
        json.dumps({"type": "message", "id": "m2", "timestamp": "2026-12-13T01:00:04.000Z",
                    "message": {"role": "assistant", "content": "hi",
                                "model": "qwen4-35b-a3b-ud-q4", "provider": "macbook"}}),
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["model_observations"] == 4
    listed = provenance.list_model_observations(engine, run["id"])
    assert len(listed) == 4
    assert all(row["role"] == "reported" and row["source"] == "pi-adapter" for row in listed)
    session_level = [row for row in listed if row["invocation_id"] is None]
    invocation_level = [row for row in listed if row["invocation_id"] is not None]
    assert len(session_level) == 2 and len(invocation_level) == 2
    assert {row["model_name"] for row in listed} == {
        "Qwen/Qwen4-35B-A3B:featherless-ai", "qwen4-35b-a3b-ud-q4"}
    aliases = [row for row in listed if row["model_provider"] in ("hf-router", "macbook")]
    assert len(aliases) == 4  # provider aliases preserved as exposed, not resolved
    again = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert again["model_observations"] == 4
    assert len(provenance.list_model_observations(engine, run["id"])) == 4


def test_claude_adapter_captures_model_and_effort(store, tmp_path):
    engine, _tmp, run = store
    log = tmp_path / "claude.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "mode", "mode": "default", "sessionId": "sess-claude-m"}),
        json.dumps({"type": "assistant", "sessionId": "sess-claude-m", "uuid": "a1",
                    "timestamp": "2026-12-13T02:00:00.000Z", "effort": "high",
                    "message": {"role": "assistant", "content": "hi",
                                "model": "claude-opus-5-5"}}),
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["model_observations"] == 1
    row = provenance.list_model_observations(engine, run["id"])[0]
    assert row["model_name"] == "claude-opus-5-5" and row["invocation_id"] == "a1"
    assert row["options"] == {"reasoning_effort": "high"}
    assert row["source"] == "claude-adapter"


def test_pi_switch_without_identity_records_gap_not_guess(store, tmp_path):
    engine, _tmp, run = store
    log = tmp_path / "pi.jsonl"
    log.write_text("\n".join([
        json.dumps({"type": "session", "version": 3, "id": "sess-pi-gap",
                    "timestamp": "2026-12-13T01:00:00.000Z", "cwd": "/tmp/x"}),
        json.dumps({"type": "model_change", "id": "mc1", "timestamp": "2026-12-13T01:00:01.000Z",
                    "provider": "hf-router"}),  # no modelId: identity unknown
    ]) + "\n", encoding="utf-8")
    report = session_traces.import_session_trace(engine, run["id"], log, consent=True)
    assert report["model_observations"] == 1
    row = provenance.list_model_observations(engine, run["id"])[0]
    assert row["capture_status"] == "unavailable" and row["model_name"] is None
