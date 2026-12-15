"""Observed outcome links and a factual evidence manifest (issue #144).

Outcomes are recorded as immutable ``outcome`` observations on provenance
runs: a completion/failure/cancellation state plus check results with
exit codes and evidence pointers. The manifest joins a run's outcome with
its native trace references, model observations, prompt snapshots, and
artifact metadata. Everything here is technical fact: no model quality
judgments, no inferred strengths or weaknesses, and agent claims are never
substituted for harness-observed check results.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine

from . import provenance, prompt_snapshots, session_traces, skills
from .models import ProvenanceArtifact

MANIFEST_SCHEMA_VERSION = 1
OUTCOME_STATES = ("completed", "failed", "cancelled")


def _validate_checks(checks: Any) -> list[dict[str, Any]]:
    if checks is None:
        return []
    if not isinstance(checks, list):
        raise ValueError("checks must be a list or None")
    result = []
    for check in checks:
        if not isinstance(check, dict) or not {"command", "exit_code"} <= set(check):
            raise ValueError("each check requires command and exit_code")
        provenance._text(check["command"], "command")
        exit_code = check["exit_code"]
        if isinstance(exit_code, bool) or not isinstance(exit_code, int):
            raise ValueError("exit_code must be an integer")
        expected = check.get("expected_exit_code")
        if expected is not None and (isinstance(expected, bool) or not isinstance(expected, int)):
            raise ValueError("expected_exit_code must be an integer or None")
        evidence = check.get("evidence")
        if evidence is not None:
            provenance._text(evidence, "evidence")
        result.append({"command": check["command"], "exit_code": exit_code,
                       "expected_exit_code": expected, "evidence": evidence})
    return result


def record_outcome(
    engine: Engine, run_id: str, *, source_event_id: str, state: str,
    observed_at: float, checks: list[dict[str, Any]] | None = None,
    consent: bool = False, effective_at: float | None = None,
    invocation_id: str | None = None, capture_status: str = "exact",
) -> dict[str, Any]:
    """Record one observed outcome (state plus check results) on a run.

    States are limited to completed/failed/cancelled; anything else must
    stay unrecorded rather than guessed. Check results carry the command,
    exit code, and optional evidence pointer supplied by the caller; an
    agent's statement about a check never replaces the observed result.
    """
    provenance._consent(consent)
    provenance._require_run(engine, run_id)
    provenance._text(source_event_id, "source_event_id")
    if state not in OUTCOME_STATES:
        raise ValueError(f"state must be one of {OUTCOME_STATES}")
    provenance._timestamp(observed_at, "observed_at")
    if observed_at is None:
        raise ValueError("observed_at is required")
    provenance._timestamp(effective_at, "effective_at")
    if invocation_id is not None:
        provenance._text(invocation_id, "invocation_id")
    provenance._status(capture_status)
    validated = _validate_checks(checks)
    payload: dict[str, Any] = {"state": state, "checks": validated}
    return provenance.add_observation(
        engine, run_id, "outcome:" + source_event_id, "outcome",
        capture_status=capture_status, observed_at=observed_at,
        effective_at=effective_at, invocation_id=invocation_id,
        payload=payload, consent=consent,
    )


def list_outcomes(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    """All outcome observations for a run, oldest first."""
    rows = provenance.list_observations(engine, run_id)
    return [row for row in rows if row["kind"] == "outcome"]


def _artifact_metadata(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(ProvenanceArtifact.id, ProvenanceArtifact.source_artifact_id,
                   ProvenanceArtifact.capture_status, ProvenanceArtifact.source_uri,
                   ProvenanceArtifact.media_type, ProvenanceArtifact.sha256,
                   ProvenanceArtifact.created_at)
            .where(ProvenanceArtifact.run_id == run_id)
            .order_by(ProvenanceArtifact.created_at, ProvenanceArtifact.id)
        ).mappings().all()
    return [dict(row) for row in rows]


def export_manifest(engine: Engine, run_id: str) -> dict[str, Any]:
    """Schema-versioned, default-safe JSON manifest for one run.

    The manifest carries references, digests, timestamps, and capture
    status only — never raw artifact or prompt content. Missing evidence
    stays visibly missing (empty lists plus the ``gaps`` summary); skills
    are reported as explicitly not-captured, never as absent.
    """
    run = provenance.get_run(engine, run_id)
    if run is None:
        raise KeyError("run not found")
    outcomes = list_outcomes(engine, run_id)
    traces = session_traces.list_session_traces(engine, run_id)
    models = provenance.list_model_observations(engine, run_id)
    prompts = prompt_snapshots.list_snapshots(engine, run_id)
    activations = skills.list_skill_activations(engine, run_id)
    artifacts = _artifact_metadata(engine, run_id)
    gaps = {
        "outcome": not outcomes,
        "session_traces": not traces,
        "model_observations": not models,
        "prompt_snapshots": not prompts,
        "skill_activations": not activations,
    }
    return {
        "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
        "contract_version": provenance.CONTRACT_VERSION,
        "run": {key: run[key] for key in (
            "id", "task_id", "source_namespace", "session_id", "attempt_id",
            "agent", "agent_version", "adapter_version", "parent_run_id",
            "relationship", "started_at", "created_at")},
        "outcomes": outcomes,
        "session_traces": traces,
        "model_observations": models,
        "prompt_snapshots": prompts,
        "skill_activations": activations,
        "artifacts": artifacts,
        "skills": {"captured": bool(activations),
                   "note": "Only observed activations are recorded; an empty list "
                           "does not prove no skills were used."},
        "gaps": gaps,
        "restrictions": {
            "raw_content": "Excluded by default; read authorized content via provenance.get_artifact.",
            "remote_projection": "This manifest is never projected to remote trackers by VAS.",
        },
    }


def render_index(manifest: dict[str, Any]) -> str:
    """Concise human-readable evidence index; facts only, no verdicts."""
    run = manifest["run"]
    lines = [
        f"Run {run['id']} (task {run['task_id']})",
        f"  agent: {run['agent']}  session: {run['session_id']}  attempt: {run['attempt_id']}",
    ]
    outcomes = manifest["outcomes"]
    if outcomes:
        latest = outcomes[-1]
        state = (latest["payload"] or {}).get("state", "unknown")
        lines.append(f"  outcome: {state} observed at {latest['observed_at']}")
        for check in (latest["payload"] or {}).get("checks", []):
            expected = check["expected_exit_code"]
            detail = "" if expected is None else (
                " (matches expected)" if check["exit_code"] == expected else " (differs from expected)")
            lines.append(f"    check: {check['command']} -> exit {check['exit_code']}{detail}")
    else:
        lines.append("  outcome: not recorded")
    lines.append(f"  session traces: {len(manifest['session_traces'])} artifact(s)")
    lines.append(f"  model observations: {len(manifest['model_observations'])}")
    lines.append(f"  prompt snapshots: {len(manifest['prompt_snapshots'])}")
    lines.append(f"  skill activations: {len(manifest['skill_activations'])}")
    lines.append(f"  artifacts: {len(manifest['artifacts'])} (metadata only)")
    if not manifest["skills"]["captured"]:
        lines.append("  skills: no observed activations (absence is not proof)")
    missing = [name for name, gap in manifest["gaps"].items() if gap]
    if missing:
        lines.append(f"  gaps: {', '.join(missing)}")
    return "\n".join(lines)
