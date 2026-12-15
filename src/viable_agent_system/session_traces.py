"""Native session trace references for the provenance contract (issue #141).

Reads locally exposed Pi and Claude Code JSONL session logs and registers
them through the provenance contract: one artifact per session (a reference
by default, an authorized snapshot on request) plus trace observations with
stable source event identifiers and a change-detecting summary record.

Source files are opened read-only and never modified. No network access,
no hidden-reasoning extraction, and no remote projection happens here.
Unknown or unreadable formats are reported as unavailable rather than
guessed; callers decide how to handle the report.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from . import provenance, skills
from .models import ProvenanceArtifact, ProvenanceObservation

PI = "pi"
CLAUDE = "claude"
SUPPORTED_RUNTIMES = (PI, CLAUDE)
_MEDIA_TYPE = "application/jsonl"


def detect_runtime(path: Path) -> str | None:
    """Classify a session log by its first JSON record; None when unknown."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    first = json.loads(line)
                    break
            else:
                return None
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(first, dict):
        return None
    if first.get("type") == "session" and first.get("id"):
        return PI
    if first.get("sessionId"):
        return CLAUDE
    return None


def _epoch(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _parse_session(path: Path, runtime: str) -> dict[str, Any]:
    session_id: str | None = None
    events: list[tuple[str, float | None]] = []
    models: list[dict[str, Any]] = []
    skills: list[dict[str, Any]] = []
    malformed = 0
    entries = 0
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            entries += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(record, dict):
                malformed += 1
                continue
            if runtime == PI:
                if session_id is None and record.get("type") == "session":
                    session_id = record.get("id")
                elif record.get("type") == "model_change" and record.get("id"):
                    models.append({
                        "source_event_id": f"model-change:{record['id']}",
                        "model_name": str(record["modelId"]) if record.get("modelId") else None,
                        "provider": record.get("provider") if isinstance(record.get("provider"), str) else None,
                        "invocation_id": None,
                        "observed_at": _epoch(record.get("timestamp")),
                        "options": None,
                    })
                elif record.get("type") == "message" and record.get("id"):
                    events.append((str(record["id"]), _epoch(record.get("timestamp"))))
                    message = record.get("message")
                    if isinstance(message, dict) and message.get("model"):
                        provider = message.get("provider")
                        models.append({
                            "source_event_id": f"message-model:{record['id']}",
                            "model_name": str(message["model"]),
                            "provider": provider if isinstance(provider, str) else None,
                            "invocation_id": str(record["id"]),
                            "observed_at": _epoch(record.get("timestamp")),
                            "options": None,
                        })
            else:
                if session_id is None and record.get("sessionId"):
                    session_id = str(record["sessionId"])
                if record.get("type") == "assistant":
                    # Skill tool calls are observed loads; skill listings in
                    # prompts or attachments are advertisements, not loads.
                    message = record.get("message")
                    content = message.get("content") if isinstance(message, dict) else None
                    if isinstance(content, list):
                        for block in content:
                            if (isinstance(block, dict) and block.get("type") == "tool_use"
                                    and block.get("name") == "Skill"):
                                skill = (block.get("input") or {}).get("skill")
                                block_id = block.get("id")
                                if isinstance(skill, str) and skill and isinstance(block_id, str) and block_id:
                                    skills.append({
                                        "source_event_id": f"skill-load:{block_id}",
                                        "skill_name": skill,
                                        "invocation_id": str(record["uuid"]) if record.get("uuid") else None,
                                        "observed_at": _epoch(record.get("timestamp")),
                                    })
                if record.get("uuid"):
                    events.append((str(record["uuid"]), _epoch(record.get("timestamp"))))
                    if record.get("type") == "assistant":
                        message = record.get("message")
                        if isinstance(message, dict) and message.get("model"):
                            options: dict[str, Any] = {}
                            if isinstance(record.get("effort"), str):
                                options["reasoning_effort"] = record["effort"]
                            models.append({
                                "source_event_id": f"message-model:{record['uuid']}",
                                "model_name": str(message["model"]),
                                "provider": None,
                                "invocation_id": str(record["uuid"]),
                                "observed_at": _epoch(record.get("timestamp")),
                                "options": options or None,
                            })
    return {"session_id": session_id, "events": events, "models": models,
            "skills": skills, "malformed": malformed, "entries": entries}


def import_session_trace(
    engine: Engine, run_id: str, path: str | Path, *, consent: bool = False,
    allow_content: bool = False, capture_events: bool = True,
) -> dict[str, Any]:
    """Import one native session log as provenance evidence.

    Returns a report dict. Re-importing the same unchanged file is
    idempotent; a changed file raises ProvenanceConflictError from the
    summary record instead of silently replacing evidence. Missing files
    raise FileNotFoundError; unsupported formats register an unavailable
    artifact and report status ``"unsupported"``.
    """
    session_path = Path(path).resolve()
    if not session_path.is_file():
        raise FileNotFoundError(f"session log not found: {session_path}")
    runtime = detect_runtime(session_path)
    digest = hashlib.sha256(session_path.read_bytes()).hexdigest()
    uri = session_path.as_uri()
    if runtime is None:
        artifact = provenance.add_artifact(
            engine, run_id, f"session:{digest[:16]}", capture_status="unavailable",
            source_uri=uri, media_type=_MEDIA_TYPE, consent=consent,
        )
        return {"status": "unsupported", "runtime": None, "session_id": None,
                "artifact": artifact, "observations": 0, "model_observations": 0,
                "skill_observations": 0,
                "entries": 0, "malformed_lines": 0, "events_without_timestamp": 0,
                "model_events_without_timestamp": 0, "skill_events_without_timestamp": 0,
                "snapshot": False}
    parsed = _parse_session(session_path, runtime)
    session_id = parsed["session_id"]
    if session_id is None:
        artifact = provenance.add_artifact(
            engine, run_id, f"session:{digest[:16]}", capture_status="unavailable",
            source_uri=uri, media_type=_MEDIA_TYPE, consent=consent,
        )
        return {"status": "no-session-id", "runtime": runtime, "session_id": None,
                "artifact": artifact, "observations": 0, "model_observations": 0,
                "skill_observations": 0,
                "entries": parsed["entries"],
                "malformed_lines": parsed["malformed"], "events_without_timestamp": 0,
                "model_events_without_timestamp": 0, "skill_events_without_timestamp": 0,
                "snapshot": False}
    content = session_path.read_text(encoding="utf-8") if allow_content else None
    artifact = provenance.add_artifact(
        engine, run_id, f"session:{session_id}", capture_status="exact" if content is not None else "partial",
        source_uri=uri, media_type=_MEDIA_TYPE, content=content, allow_content=allow_content, consent=consent,
    )
    captured = 0
    without_timestamp = 0
    if capture_events:
        for event_id, observed_at in parsed["events"]:
            if observed_at is None:
                without_timestamp += 1
                continue
            provenance.add_observation(
                engine, run_id, f"event:{event_id}", "trace", capture_status="exact",
                observed_at=observed_at, artifact_id=artifact["id"],
                payload={"runtime": runtime, "source": "native-session-log"}, consent=consent,
            )
            captured += 1
    adapter = f"{runtime}-adapter"
    model_captured = 0
    models_without_timestamp = 0
    for item in parsed["models"]:
        if item["observed_at"] is None:
            models_without_timestamp += 1
            continue
        if item["model_name"] is None:
            # The runtime exposed a switch/fallback without an identity:
            # record the gap, never guess a name.
            provenance.record_model_observation(
                engine, run_id, role="reported", model_capture_status="unavailable",
                observed_at=item["observed_at"], consent=consent,
                source_event_id=item["source_event_id"], source=adapter,
            )
        else:
            provenance.record_model_observation(
                engine, run_id, role="reported", model_capture_status="exact",
                model_name=item["model_name"], model_provider=item["provider"],
                observed_at=item["observed_at"], consent=consent,
                source_event_id=item["source_event_id"],
                invocation_id=item["invocation_id"], options=item["options"],
                source=adapter,
            )
        model_captured += 1
    skill_captured = 0
    skills_without_timestamp = 0
    for item in parsed["skills"]:
        if item["observed_at"] is None:
            skills_without_timestamp += 1
            continue
        skills.record_skill_activation(
            engine, run_id, source_event_id=item["source_event_id"],
            skill_name=item["skill_name"], state="loaded",
            observed_at=item["observed_at"], consent=consent,
            invocation_id=item["invocation_id"], source=adapter,
        )
        skill_captured += 1
    summary = provenance.add_observation(
        engine, run_id, f"summary:{session_id}", "trace", capture_status="exact",
        observed_at=session_path.stat().st_mtime, artifact_id=artifact["id"],
        payload={"runtime": runtime, "sha256": digest, "entries": parsed["entries"],
                 "malformed_lines": parsed["malformed"], "events_captured": captured},
        consent=consent,
    )
    return {"status": "imported", "runtime": runtime, "session_id": session_id,
            "artifact": artifact, "summary_observation": summary, "observations": captured,
            "model_observations": model_captured, "skill_observations": skill_captured,
            "entries": parsed["entries"], "malformed_lines": parsed["malformed"],
            "events_without_timestamp": without_timestamp,
            "model_events_without_timestamp": models_without_timestamp,
            "skill_events_without_timestamp": skills_without_timestamp,
            "snapshot": content is not None}


def register_manual_reference(
    engine: Engine, run_id: str, *, source_uri: str, source_event_id: str,
    observed_at: float, consent: bool = False, note: str | None = None,
) -> dict[str, Any]:
    """Generic seam for runtimes without a supported log format.

    Registers an explicit reference artifact and one trace observation.
    The caller sanitizes ``source_uri``/``note``; nothing here reads the URI.
    """
    artifact = provenance.add_artifact(
        engine, run_id, source_event_id, capture_status="partial",
        source_uri=source_uri, media_type="application/jsonl", consent=consent,
    )
    payload: dict[str, Any] = {"runtime": "manual-reference"}
    if note is not None:
        payload["note"] = note
    observation = provenance.add_observation(
        engine, run_id, source_event_id, "trace", capture_status="partial",
        observed_at=observed_at, artifact_id=artifact["id"], payload=payload, consent=consent,
    )
    return {"artifact": artifact, "observation": observation}


def list_session_traces(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    """Navigation surface: session artifacts for a run with observation counts."""
    with engine.connect() as conn:
        artifacts = conn.execute(
            select(ProvenanceArtifact).where(
                ProvenanceArtifact.run_id == run_id,
                ProvenanceArtifact.source_artifact_id.like("session:%"),
            ).order_by(ProvenanceArtifact.created_at, ProvenanceArtifact.id)
        ).mappings().all()
        rows = []
        for artifact in artifacts:
            count = conn.execute(
                select(func.count()).select_from(ProvenanceObservation).where(
                    ProvenanceObservation.run_id == run_id,
                    ProvenanceObservation.artifact_id == artifact["id"],
                )
            ).scalar_one()
            rows.append({
                "artifact_id": artifact["id"],
                "source_artifact_id": artifact["source_artifact_id"],
                "source_uri": artifact["source_uri"],
                "capture_status": artifact["capture_status"],
                "observations": count or 0,
            })
    return rows
