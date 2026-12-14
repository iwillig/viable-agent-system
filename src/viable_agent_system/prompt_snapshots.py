"""Opt-in immutable prompt activations backed by local provenance records."""

import hashlib
import json
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.engine import Connection, Engine

from . import events, provenance
from .session_traces import _epoch
from .models import ProvenanceArtifact, ProvenanceObservation
from .ulid import new_ulid


def record_snapshot(engine: Engine, run_id: str, *, source_event_id: str,
                    observed_at: float, kind: str, capture_status: str,
                    layers: list[dict[str, Any]], consent: bool = False,
                    allow_content: bool = False, invocation_id: str | None = None,
                    effective_at: float | None = None,
                    _connection: Connection | None = None) -> dict[str, Any]:
    """Record ordered UTF-8 text layers and their activation as one transaction."""
    provenance._consent(consent)
    provenance._require_run(engine, run_id)
    provenance._text(source_event_id, "source_event_id")
    provenance._status(capture_status)
    provenance._timestamp(observed_at, "observed_at")
    provenance._timestamp(effective_at, "effective_at")
    if observed_at is None:
        raise ValueError("observed_at is required")
    if invocation_id is not None:
        provenance._text(invocation_id, "invocation_id")
    if kind not in ("observed", "configured"):
        raise ValueError("kind must be observed or configured")
    if kind == "configured" and capture_status == "exact":
        raise ValueError("configured layers cannot claim exact effective capture")
    if not isinstance(layers, list):
        raise ValueError("layers must be a list")
    if capture_status == "unavailable" and layers:
        raise ValueError("unavailable capture cannot contain layers")
    if capture_status == "exact" and not layers:
        raise ValueError("exact capture requires layers")
    if layers:
        if allow_content is not True:
            raise PermissionError("Prompt content requires allow_content=True")
        provenance._private_database(engine)
    prepared = []
    for layer in layers:
        if not isinstance(layer, dict) or set(layer) != {"source", "role", "content"}:
            raise ValueError("each layer requires source, role and content")
        provenance._text(layer["source"], "source")
        provenance._text(layer["role"], "role")
        content = layer["content"]
        if not isinstance(content, str):
            raise ValueError("content must be text")
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        prepared.append((layer["source"], layer["role"], content, digest))
    event_id = "prompt-snapshot:" + source_event_id
    with (nullcontext(_connection) if _connection is not None else engine.begin()) as conn:
        if _connection is None:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
        entries = []
        for source, role, content, digest in prepared:
            key = "prompt-content:" + digest + ":" + capture_status
            row = conn.execute(select(ProvenanceArtifact).filter_by(run_id=run_id, source_artifact_id=key)).mappings().first()
            if row is None:
                artifact_id = new_ulid()
                conn.execute(insert(ProvenanceArtifact).values(id=artifact_id, run_id=run_id,
                    source_artifact_id=key, capture_status=capture_status, source_uri=None,
                    media_type="text/plain", content=content, sha256=digest, created_at=time.time()))
                events.append_event(conn, "provenance_artifact.recorded", record_type="provenance_artifact",
                                    record_id=artifact_id, writer="provenance", payload={"contract_version": 1})
            else:
                artifact_id = row["id"]
                if row["content"] != content:
                    raise provenance.ProvenanceConflictError("Prompt digest collision")
            entries.append({"source": source, "role": role, "sha256": digest, "artifact_id": artifact_id})
        payload = json.dumps({"kind": kind, "layers": entries}, sort_keys=True, separators=(",", ":"))
        values = dict(run_id=run_id, source_event_id=event_id, kind="prompt", capture_status=capture_status,
                      observed_at=observed_at, effective_at=effective_at, invocation_id=invocation_id,
                      artifact_id=None, payload=payload)
        old = conn.execute(select(ProvenanceObservation).filter_by(run_id=run_id, source_event_id=event_id)).mappings().first()
        if old is not None:
            if any(old[k] != v for k, v in values.items()):
                raise provenance.ProvenanceConflictError("Prompt activation already has different evidence")
            result = dict(old)
        else:
            record_id = new_ulid()
            conn.execute(insert(ProvenanceObservation).values(id=record_id, **values))
            events.append_event(conn, "provenance_observation.recorded", record_type="provenance_observation",
                                record_id=record_id, writer="provenance", payload={"contract_version": 1})
            result = {"id": record_id, **values}
    result["payload"] = json.loads(payload)
    result["layers"] = entries
    return result


def capture_configured_files(engine: Engine, run_id: str, *, source_event_id: str,
                             observed_at: float, files: list[tuple[str | Path, str]],
                             consent: bool = False, allow_content: bool = False,
                             invocation_id: str | None = None) -> dict[str, Any]:
    """Capture ordered configured UTF-8 files; this does not prove activation."""
    provenance._consent(consent)
    if allow_content is not True:
        raise PermissionError("Prompt content requires allow_content=True")
    provenance._private_database(engine)
    provenance._require_run(engine, run_id)
    provenance._text(source_event_id, "source_event_id")
    provenance._timestamp(observed_at, "observed_at")
    if observed_at is None:
        raise ValueError("observed_at is required")
    if invocation_id is not None:
        provenance._text(invocation_id, "invocation_id")
    if not files:
        raise ValueError("at least one configured file is required")
    layers = []
    for filename, role in files:
        path = Path(filename).resolve()
        # Read bytes to avoid universal newline conversion and preserve the digest.
        content = path.read_bytes().decode("utf-8", errors="strict")
        layers.append({"source": path.as_uri(), "role": role, "content": content})
    return record_snapshot(engine, run_id, source_event_id=source_event_id,
                           observed_at=observed_at, kind="configured", capture_status="partial",
                           layers=layers, consent=consent, allow_content=allow_content,
                           invocation_id=invocation_id)


def import_pi_system_messages(engine: Engine, run_id: str, path: str | Path, *,
                              consent: bool = False, allow_content: bool = False) -> list[dict[str, Any]]:
    """Capture Pi v3 system-message text as partial observed evidence.

    The caller authorizes reading the session before this function opens it.
    Session identity must match the registered run; unrecognized message
    content and missing timestamps are not guessed or silently captured.
    """
    provenance._consent(consent)
    if allow_content is not True:
        raise PermissionError("Prompt content requires allow_content=True")
    provenance._private_database(engine)
    run = provenance.get_run(engine, run_id)
    if run is None:
        raise KeyError("run not found")
    session_path = Path(path).resolve()
    records = []
    with session_path.open(encoding="utf-8", errors="strict") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("Pi session record must be an object")
                records.append(record)
    if not records or records[0].get("type") != "session" or records[0].get("version") != 3:
        raise ValueError("unsupported Pi session format; expected version 3")
    if records[0].get("id") != run["session_id"]:
        raise ValueError("session ID does not match run")
    captures = []
    for record in records[1:]:
        message = record.get("message")
        if record.get("type") != "message" or not isinstance(message, dict) or message.get("role") != "system":
            continue
        timestamp = _epoch(record.get("timestamp"))
        if not isinstance(record.get("id"), str) or not record["id"] or timestamp is None or not isinstance(message.get("content"), str):
            raise ValueError("Pi system message requires an ID, timestamp and text content")
        captures.append((record["id"], timestamp, message["content"]))
    with engine.begin() as conn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        return [record_snapshot(engine, run_id, source_event_id="pi-system:" + event_id,
                                observed_at=timestamp, kind="observed", capture_status="partial",
                                layers=[{"source": session_path.as_uri() + "#" + event_id,
                                         "role": "system", "content": content}],
                                consent=consent, allow_content=allow_content, _connection=conn)
                for event_id, timestamp, content in captures]


def list_snapshots(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    """List prompt activations without returning raw layer content."""
    rows = provenance.list_observations(engine, run_id)
    result = []
    for row in rows:
        if row["kind"] == "prompt" and row["source_event_id"].startswith("prompt-snapshot:"):
            row["layers"] = row["payload"]["layers"]
            result.append(row)
    return result
