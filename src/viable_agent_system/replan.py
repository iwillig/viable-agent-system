"""Mid-task replanning policy (Phase 3.4, issue #44).

This module deliberately separates *proposal* from *acceptance*. A failed
harness check creates an auditable replan proposal containing the previous
plan and a deterministic revised plan; it does not silently mutate the task.
An agent or human accepts the proposal explicitly, which applies the new
body/check and records ``task.replanned``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.engine import Engine

from . import events, tasks, traces


@dataclass(frozen=True)
class ReplanProposal:
    """A proposed revision, safe to inspect before it changes task state."""

    task_id: str
    reason: str
    previous_body: str | None
    revised_body: str
    suggested_check_cmd: str | None
    observed_exit: int | None
    expected_exit: int


class ReplanNotNeededError(ValueError):
    """The task has no recorded failing check requiring a replan."""


def _revision_body(body: str | None, reason: str) -> str:
    prior = body or "(no prior plan)"
    return (
        f"{prior}\n\n"
        "## Replan\n"
        f"The previous verification failed: {reason}\n"
        "Revise the implementation, then rerun the harness check before completion."
    )


def propose_replan(engine: Engine, task_id: str, *, writer: str = "policy") -> ReplanProposal:
    """Create and audit a revised plan proposal from a failed check.

    The task must already have ``check_result='fail'`` from the harness;
    agents cannot manufacture a replan from an unrecorded claim.
    """
    task = tasks.get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    if task["check_result"] != "fail":
        raise ReplanNotNeededError(
            f"task {task_id!r} has no recorded failing check; run the harness check first"
        )

    check_events = [
        event
        for event in events.read_events(engine, record_type="task", record_id=task_id)
        if event["type"] == "check.run"
    ]
    latest = check_events[-1] if check_events else None
    observed_exit: int | None = None
    expected_exit = task["check_exit"]
    reason = f"exit did not match expected {expected_exit}"
    if latest is not None and latest["payload"]:
        import json

        payload: dict[str, Any] = json.loads(latest["payload"])
        observed_exit = payload.get("exit")
        reason = f"exit {observed_exit} did not match expected {expected_exit}"

    proposal = ReplanProposal(
        task_id=task_id,
        reason=reason,
        previous_body=task["body"],
        revised_body=_revision_body(task["body"], reason),
        suggested_check_cmd=task["check_cmd"],
        observed_exit=observed_exit,
        expected_exit=expected_exit,
    )
    events.append_event(
        engine,
        "replan.requested",
        record_type="task",
        record_id=task_id,
        payload={"reason": reason, "observed_exit": observed_exit},
        writer=writer,
    )
    traces.add_trace(
        engine,
        task_id,
        "observation",
        f"replan requested: {reason}",
        writer=writer,
    )
    return proposal


def accept_replan(
    engine: Engine,
    proposal: ReplanProposal,
    *,
    body: str | None = None,
    check_cmd: str | None = None,
    writer: str = "cli",
) -> dict[str, Any]:
    """Apply a proposal (or explicit replacement) and audit the revision."""
    current = tasks.get_task(engine, proposal.task_id)
    if current is None:
        raise KeyError(f"task {proposal.task_id!r} not found")
    if current["body"] != proposal.previous_body:
        raise RuntimeError("task changed since replan proposal; regenerate before accepting")
    revised_body = body if body is not None else proposal.revised_body
    revised_check = check_cmd if check_cmd is not None else proposal.suggested_check_cmd
    updated = tasks.update_task(
        engine,
        proposal.task_id,
        body=revised_body,
        check_cmd=revised_check,
        status="in_progress",
        writer=writer,
    )
    events.append_event(
        engine,
        "task.replanned",
        record_type="task",
        record_id=proposal.task_id,
        payload={"reason": proposal.reason, "previous_body": proposal.previous_body},
        writer=writer,
    )
    return updated
