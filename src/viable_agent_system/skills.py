"""Skill activation capture (issue #145).

Skill activations are append-only ``skill`` observations on provenance
runs. The state vocabulary separates what was available or requested
from what was actually loaded: an installed-skill list or a prompt that
mentions a skill name is never recorded as a load. Captures carry source
attribution; runtimes without a supported hook stay explicitly
not-captured — an empty list does not prove no skills were used.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.engine import Engine

from . import provenance

SKILL_STATES = ("available", "requested", "loaded", "unloaded")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def record_skill_activation(
    engine: Engine, run_id: str, *, source_event_id: str, skill_name: str,
    state: str, observed_at: float, consent: bool = False, source: str = "manual",
    invocation_id: str | None = None, effective_at: float | None = None,
    digest: str | None = None, capture_status: str = "exact",
) -> dict[str, Any]:
    """Record one observed skill activation against a run.

    ``state`` must be one of :data:`SKILL_STATES`; ``loaded`` is reserved
    for activations the caller actually observed (a runtime tool call,
    an explicit load event), never for advertised or installed skills.
    ``source`` attributes the capture: adapters pass their own name and
    manual entries require attribution such as ``manual:<who>``. The
    optional ``digest`` is a SHA-256 of skill content the caller chose
    to reference; this function never reads skill files itself.
    """
    provenance._consent(consent)
    provenance._require_run(engine, run_id)
    provenance._text(source_event_id, "source_event_id")
    provenance._text(skill_name, "skill_name")
    if state not in SKILL_STATES:
        raise ValueError(f"state must be one of {SKILL_STATES}")
    provenance._timestamp(observed_at, "observed_at")
    if observed_at is None:
        raise ValueError("observed_at is required")
    provenance._timestamp(effective_at, "effective_at")
    if invocation_id is not None:
        provenance._text(invocation_id, "invocation_id")
    provenance._text(source, "source")
    if source == "manual":
        raise ValueError("manual activations require attribution, e.g. manual:<who>")
    provenance._status(capture_status)
    if capture_status == "unavailable" and digest is not None:
        raise ValueError("unavailable capture cannot contain a digest")
    if digest is not None and not _DIGEST.match(digest):
        raise ValueError("digest must be a lowercase SHA-256 hex string")
    payload: dict[str, Any] = {"skill": skill_name, "state": state, "source": source}
    if digest is not None:
        payload["digest"] = digest
    return provenance.add_observation(
        engine, run_id, "skill:" + source_event_id, "skill",
        capture_status=capture_status, observed_at=observed_at,
        effective_at=effective_at, invocation_id=invocation_id,
        payload=payload, consent=consent,
    )


def list_skill_activations(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    """All skill observations for a run, oldest first."""
    rows = provenance.list_observations(engine, run_id)
    return [row for row in rows if row["kind"] == "skill"]
