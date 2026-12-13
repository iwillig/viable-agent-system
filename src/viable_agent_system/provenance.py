"""Opt-in local provenance storage; no runtime collection or remote projection.

Contract v1 is documented in docs/provenance.md. All registrations are
immutable. Reusing a source identity with different evidence is a conflict,
not an update. Content is UTF-8 text and never fetched from a source URI.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine

from . import events
from .models import (ProvenanceArtifact, ProvenanceModel, ProvenanceModelObservation,
                     ProvenanceObservation, ProvenanceRun)
from .ulid import new_ulid

CONTRACT_VERSION = 1
CAPTURE_STATUSES = ("exact", "partial", "redacted", "unavailable")
OBSERVATION_KINDS = ("trace", "model", "prompt", "skill", "outcome", "lifecycle")


class ProvenanceConflictError(ValueError):
    """A previously registered source identity has different immutable data."""


def _consent(consent: bool) -> None:
    if consent is not True:
        raise PermissionError("Provenance capture requires explicit consent=True for each write")


def _text(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonempty text")


def _timestamp(value: float | None, name: str) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
        raise ValueError(f"{name} must be a finite Unix timestamp or None")


def _status(value: str) -> None:
    if value not in CAPTURE_STATUSES:
        raise ValueError(f"capture_status must be one of {CAPTURE_STATUSES}")


def _private_database(engine: Engine) -> None:
    # POSIX permissions cannot establish Windows ACLs. Fail closed there for
    # raw content until a platform-specific authorization check is provided.
    database = engine.url.database
    if os.name != "posix" or not database or database == ":memory:":
        raise PermissionError("Raw snapshots require a private POSIX database file; use references instead")
    path = Path(database)
    for candidate in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        if candidate.exists():
            stat = candidate.stat()
            if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
                raise PermissionError("Raw snapshots require owner-only database/WAL/SHM permissions (0600)")


def _store(engine: Engine, model, key: dict[str, Any], values: dict[str, Any], record_type: str) -> dict[str, Any]:
    """Serialize replay checks and commit the row plus audit event together."""
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        stmt = select(model).filter_by(**key)
        existing = conn.execute(stmt).mappings().first()
        if existing is not None:
            if any(existing[name] != value for name, value in values.items()):
                raise ProvenanceConflictError("Source identity already has different immutable provenance")
            return dict(existing)
        record_id = new_ulid()
        stored = {**values, "id": record_id}
        if model is not ProvenanceObservation:
            stored["created_at"] = time.time()
        conn.execute(insert(model).values(**stored))
        events.append_event(
            conn, f"{record_type}.recorded", record_type=record_type,
            record_id=record_id, writer="provenance",
            payload={"contract_version": CONTRACT_VERSION},
        )
        return dict(conn.execute(stmt).mappings().one())


def get_run(engine: Engine, run_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(select(ProvenanceRun).where(ProvenanceRun.id == run_id)).mappings().first()
    return dict(row) if row is not None else None


def list_runs(engine: Engine, task_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(select(ProvenanceRun).where(ProvenanceRun.task_id == task_id)
                            .order_by(ProvenanceRun.created_at, ProvenanceRun.id)).mappings().all()
    return [dict(row) for row in rows]


def register_run(
    engine: Engine, task_id: str, *, source_namespace: str, session_id: str,
    attempt_id: str, agent: str, adapter_version: str, consent: bool = False,
    agent_version: str | None = None, parent_run_id: str | None = None,
    relationship: str | None = None, started_at: float | None = None,
) -> dict[str, Any]:
    """Register a task attempt, replaying the same source tuple idempotently."""
    _consent(consent)
    for name, value in dict(source_namespace=source_namespace, session_id=session_id,
                            attempt_id=attempt_id, agent=agent, adapter_version=adapter_version).items():
        _text(value, name)
    _timestamp(started_at, "started_at")
    if (parent_run_id is None) != (relationship is None) or relationship not in (None, "continuation", "subagent"):
        raise ValueError("parent_run_id and continuation/subagent relationship must be provided together")
    if parent_run_id is not None and get_run(engine, parent_run_id) is None:
        raise KeyError("parent run not found")
    from . import tasks
    if tasks.get_task(engine, task_id) is None:
        raise KeyError("task not found")
    values = dict(task_id=task_id, source_namespace=source_namespace, session_id=session_id,
                  attempt_id=attempt_id, agent=agent, agent_version=agent_version,
                  adapter_version=adapter_version, contract_version=CONTRACT_VERSION,
                  parent_run_id=parent_run_id, relationship=relationship, started_at=started_at)
    key = {name: values[name] for name in ("source_namespace", "session_id", "attempt_id")}
    return _store(engine, ProvenanceRun, key, values, "provenance_run")


def _require_run(engine: Engine, run_id: str) -> None:
    if get_run(engine, run_id) is None:
        raise KeyError("run not found")


def _artifact_result(row: dict[str, Any], include_content: bool = False) -> dict[str, Any]:
    if not include_content:
        row.pop("content", None)
    return row


def add_artifact(
    engine: Engine, run_id: str, source_artifact_id: str, *, capture_status: str,
    consent: bool = False, source_uri: str | None = None, media_type: str = "text/plain",
    content: str | None = None, allow_content: bool = False,
) -> dict[str, Any]:
    """Store an opaque reference or authorized UTF-8 snapshot; never read URI."""
    _consent(consent)
    _require_run(engine, run_id)
    _text(source_artifact_id, "source_artifact_id")
    _text(media_type, "media_type")
    _status(capture_status)
    if source_uri is not None:
        _text(source_uri, "source_uri")
    if capture_status == "exact" and content is None:
        raise ValueError("exact capture requires a retained snapshot, not only a reference")
    if capture_status == "unavailable" and content is not None:
        raise ValueError("unavailable evidence cannot contain a snapshot")
    if content is not None:
        if not isinstance(content, str):
            raise ValueError("content must be UTF-8 text")
        if allow_content is not True:
            raise PermissionError("Raw snapshots require explicit allow_content=True")
        _private_database(engine)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest() if content is not None else None
    values = dict(run_id=run_id, source_artifact_id=source_artifact_id, capture_status=capture_status,
                  source_uri=source_uri, media_type=media_type, content=content, sha256=digest)
    return _artifact_result(_store(engine, ProvenanceArtifact,
                                  dict(run_id=run_id, source_artifact_id=source_artifact_id),
                                  values, "provenance_artifact"))


def get_artifact(engine: Engine, artifact_id: str, *, include_content: bool = False) -> dict[str, Any] | None:
    if include_content:
        _private_database(engine)
    with engine.connect() as conn:
        row = conn.execute(select(ProvenanceArtifact).where(ProvenanceArtifact.id == artifact_id)).mappings().first()
    return _artifact_result(dict(row), include_content) if row is not None else None


def record_model(
    engine: Engine, run_id: str, *, model_name: str | None, model_capture_status: str,
    observed_at: float, consent: bool = False, source_event_id: str | None = None,
) -> dict[str, Any]:
    """Record explicit model identity; parse name details without inferring a quant."""
    _consent(consent)
    _require_run(engine, run_id)
    _status(model_capture_status)
    if model_capture_status == "unavailable":
        if model_name is not None:
            raise ValueError("unavailable model identity must not contain a name")
    else:
        _text(model_name or "", "model_name")
    _timestamp(observed_at, "observed_at")
    if source_event_id is not None:
        _text(source_event_id, "source_event_id")
    provider, revision = _split_model_name(model_name) if model_name is not None else (None, None)
    details = _parse_model_details(model_name) if model_name is not None else {}
    encoded = json.dumps(details, sort_keys=True, separators=(",", ":"))
    identity = source_event_id or hashlib.sha256((model_name or "").encode("utf-8")).hexdigest()
    values = dict(run_id=run_id, source_event_id=f"name:{identity}",
                  model_name=model_name, model_provider=provider, model_revision=revision,
                  model_details=encoded, capture_status=model_capture_status, observed_at=observed_at)
    row = _store(engine, ProvenanceModel, dict(run_id=run_id, source_event_id=values["source_event_id"]),
                 values, "provenance_model")
    row["model_details"] = json.loads(row["model_details"])
    return row


def _split_model_name(model_name: str) -> tuple[str | None, str | None]:
    if model_name.startswith(("hf.co/", "huggingface.co/")):
        parts = model_name.split("/", 2)
        if len(parts) == 3:
            return parts[0], parts[2].split(":", 1)[1] if ":" in parts[2] else None
        return None, None
    if ":" in model_name:
        prefix, revision = model_name.split(":", 1)
        namespace = prefix.split("/", 1)[0] if "/" in prefix else prefix
        return namespace, revision or None
    return None, None


def _parse_model_details(model_name: str) -> dict[str, Any]:
    # Only explicit identifiers in the supplied name are retained. No model
    # download, quality rating, or guessing of absent quantization metadata.
    parts = model_name.split("/")[-1].split(":", 1)[0]
    details: dict[str, Any] = {}
    tokens = parts.split("-")
    for index, token in enumerate(tokens):
        if re.fullmatch(r"(?i)q\d+(?:[-_]?k[-_]?(?:m|s|l))?|ud", token):
            match = re.fullmatch(r"(?i)q(\d+)(?:[-_]?k[-_]?(m|s|l))?", token)
            if token.lower() == "ud":
                details["quantization"] = "UD"
                continue
            assert match is not None
            value = f"Q{match[1]}" + (f"_K_{match[2].upper()}" if match[2] else "")
            details["quantization"] = value
        elif re.fullmatch(r"\d+(?:\.\d+)?[Bb]", token) and index:
            details["parameter_count"] = token[:-1] + "B"
        elif re.fullmatch(r"(?i)a\d+b", token) and index:
            details["active_parameters"] = token[1:-1] + "B"
    return details


_CREDENTIAL_KEY = re.compile(
    r"(api[_-]?key|authorization|token|password|secret|credential|cookie|auth)", re.IGNORECASE)


def _clean_options(options: Any) -> dict[str, Any] | None:
    """Keep only scalar, non-credential option values; reject everything else."""
    if options is None:
        return None
    if not isinstance(options, dict):
        raise ValueError("options must be a JSON object or None")
    cleaned: dict[str, Any] = {}
    for key, value in options.items():
        if not isinstance(key, str) or _CREDENTIAL_KEY.search(key):
            raise ValueError("options must not contain credentials or authorization values")
        if value is not None and not isinstance(value, (str, int, float, bool)):
            raise ValueError("option values must be scalars")
        cleaned[key] = value
    return cleaned


def record_model_observation(
    engine: Engine, run_id: str, *, role: str, model_capture_status: str,
    observed_at: float, consent: bool = False, model_name: str | None = None,
    source_event_id: str | None = None, invocation_id: str | None = None,
    effective_at: float | None = None, model_provider: str | None = None,
    model_revision: str | None = None, runtime_version: str | None = None,
    options: dict[str, Any] | None = None, source: str = "manual",
) -> dict[str, Any]:
    """Record one observed model identity/configuration fact against a run.

    ``role`` separates configured (requested/alias) from reported
    (runtime/provider-exposed) identity; providers stay as exposed and
    aliases stay aliases. ``invocation_id`` scopes an observation to one
    invocation; None means session-level. Switching models or falling back
    appends new observations — earlier history is immutable. Adapters pass
    their own ``source``; manual observations require attribution such as
    ``manual:<who>``. Options carry only actually-exposed inference values;
    credential-like keys are rejected.
    """
    _consent(consent)
    _require_run(engine, run_id)
    if role not in ("configured", "reported"):
        raise ValueError("role must be 'configured' or 'reported'")
    _status(model_capture_status)
    if model_capture_status == "unavailable":
        if model_name is not None:
            raise ValueError("unavailable observation must not contain a model name")
    else:
        _text(model_name or "", "model_name")
    _timestamp(observed_at, "observed_at")
    _timestamp(effective_at, "effective_at")
    if source_event_id is not None:
        _text(source_event_id, "source_event_id")
    if invocation_id is not None:
        _text(invocation_id, "invocation_id")
    _text(source, "source")
    if source == "manual":
        raise ValueError("manual observations require attribution, e.g. manual:<who>")
    for name, value in (("model_provider", model_provider), ("model_revision", model_revision),
                        ("runtime_version", runtime_version)):
        if value is not None:
            _text(value, name)
    cleaned = _clean_options(options)
    provider, revision = model_provider, model_revision
    if model_name is not None and (provider is None or revision is None):
        parsed_provider, parsed_revision = _split_model_name(model_name)
        provider = provider or parsed_provider
        revision = revision or parsed_revision
    encoded = (json.dumps(cleaned, sort_keys=True, separators=(",", ":"), allow_nan=False)
               if cleaned is not None else None)
    identity = source_event_id or hashlib.sha256(json.dumps(
        [role, model_name, provider, revision, invocation_id, observed_at, effective_at,
         runtime_version, source, encoded], sort_keys=True, default=str).encode("utf-8")).hexdigest()
    values = dict(run_id=run_id, source_event_id=f"obs:{identity}", role=role,
                  model_name=model_name, model_provider=provider, model_revision=revision,
                  capture_status=model_capture_status, invocation_id=invocation_id,
                  effective_at=effective_at, observed_at=observed_at,
                  runtime_version=runtime_version, options=encoded, source=source)
    row = _store(engine, ProvenanceModelObservation,
                 dict(run_id=run_id, source_event_id=values["source_event_id"]),
                 values, "provenance_model_observation")
    row["options"] = json.loads(row["options"]) if row["options"] is not None else None
    return row


def list_model_observations(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    """Read surface for a run's model observations, oldest observation first."""
    with engine.connect() as conn:
        rows = conn.execute(select(ProvenanceModelObservation)
                            .where(ProvenanceModelObservation.run_id == run_id)
                            .order_by(ProvenanceModelObservation.observed_at,
                                      ProvenanceModelObservation.id)).mappings().all()
    result = [dict(row) for row in rows]
    for row in result:
        row["options"] = json.loads(row["options"]) if row["options"] is not None else None
    return result


def add_observation(
    engine: Engine, run_id: str, source_event_id: str, kind: str, *, capture_status: str,
    observed_at: float, consent: bool = False, effective_at: float | None = None,
    invocation_id: str | None = None, artifact_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a namespaced source event; unknown effective time remains None."""
    _consent(consent)
    _require_run(engine, run_id)
    _text(source_event_id, "source_event_id")
    _status(capture_status)
    if kind not in OBSERVATION_KINDS:
        raise ValueError(f"kind must be one of {OBSERVATION_KINDS}")
    if observed_at is None:
        raise ValueError("observed_at is required")
    _timestamp(observed_at, "observed_at")
    _timestamp(effective_at, "effective_at")
    if invocation_id is not None:
        _text(invocation_id, "invocation_id")
    if artifact_id is not None:
        artifact = get_artifact(engine, artifact_id)
        if artifact is None or artifact["run_id"] != run_id:
            raise ValueError("artifact must belong to the same run")
    if payload is not None and not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object or None")
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False) if payload is not None else None
    values = dict(run_id=run_id, source_event_id=source_event_id, kind=kind, capture_status=capture_status,
                  observed_at=observed_at, effective_at=effective_at, invocation_id=invocation_id,
                  artifact_id=artifact_id, payload=encoded)
    row = _store(engine, ProvenanceObservation, dict(run_id=run_id, source_event_id=source_event_id),
                 values, "provenance_observation")
    row["payload"] = json.loads(row["payload"]) if row["payload"] is not None else None
    return row


def list_observations(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(select(ProvenanceObservation).where(ProvenanceObservation.run_id == run_id)
                            .order_by(ProvenanceObservation.observed_at, ProvenanceObservation.id)).mappings().all()
    result = [dict(row) for row in rows]
    for row in result:
        row["payload"] = json.loads(row["payload"]) if row["payload"] is not None else None
    return result
