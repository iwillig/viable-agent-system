"""S3* acceptance-criteria audit gate (Phase 4.3, issue #47).

The gate is harness-enforced: acceptance criteria are executable shell
commands embedded in the task body under a checkbox list, for example:

    ## Acceptance criteria
    - [ ] `pytest tests/test_feature.py`
    - [ ] check: python -m package.verify

Every criterion must pass with exit code 0 before a task can close. The
agent cannot satisfy the gate by merely claiming a checkbox is complete;
the harness executes each command and records the evidence in the event
log. Tasks without an acceptance-criteria block remain governed by their
existing task ``check_cmd`` gate.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.engine import Engine

from . import events, tasks

_CRITERION = re.compile(r"^\s*-\s+\[([ xX])\]\s+(.*)$")
_BACKTICK = re.compile(r"^`(?P<command>.+)`$")
_CHECK_PREFIX = re.compile(r"^check:\s*(?P<command>.+)$", re.IGNORECASE)


@dataclass(frozen=True)
class CriterionResult:
    text: str
    command: str | None
    exit_code: int | None
    passed: bool
    output: str = ""


@dataclass(frozen=True)
class AuditResult:
    task_id: str
    criteria: tuple[CriterionResult, ...]
    passed: bool
    skipped: bool


class AuditFailedError(RuntimeError):
    """Acceptance criteria did not pass the harness audit."""


def extract_criteria(body: str | None) -> list[tuple[str, str | None]]:
    """Extract checkbox criteria and their executable commands."""
    if not body:
        return []
    criteria: list[tuple[str, str | None]] = []
    for line in body.splitlines():
        match = _CRITERION.match(line)
        if not match:
            continue
        text_value = match.group(2).strip()
        command_match = _BACKTICK.match(text_value) or _CHECK_PREFIX.match(text_value)
        command = command_match.group("command") if command_match else None
        criteria.append((text_value, command))
    return criteria


def audit_task(
    engine: Engine,
    task_id: str,
    *,
    writer: str = "audit",
    timeout: float = 60.0,
) -> AuditResult:
    """Execute all criteria for a task and record auditable evidence.

    An empty criteria block is skipped; the task's normal ``check_cmd``
    remains the completion gate. A non-executable criterion fails closed.
    """
    task = tasks.get_task(engine, task_id)
    if task is None:
        raise KeyError(f"task {task_id!r} not found")
    criteria = extract_criteria(task["body"])
    if not criteria:
        return AuditResult(task_id, (), passed=True, skipped=True)

    results: list[CriterionResult] = []
    for text_value, command in criteria:
        if command is None:
            results.append(CriterionResult(text_value, None, None, False, "not executable"))
            continue
        try:
            process = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            exit_code = process.returncode
            output = (process.stdout + process.stderr)[-2000:]
        except subprocess.TimeoutExpired:
            exit_code = -1
            output = f"audit command timed out after {timeout}s"
        results.append(CriterionResult(text_value, command, exit_code, exit_code == 0, output))

    passed = all(result.passed for result in results)
    events.append_event(
        engine,
        "audit.passed" if passed else "audit.failed",
        record_type="task",
        record_id=task_id,
        payload={
            "criteria": [
                {
                    "text": result.text,
                    "command": result.command,
                    "exit": result.exit_code,
                    "passed": result.passed,
                    "output": result.output,
                }
                for result in results
            ],
        },
        writer=writer,
        created_at=time.time(),
    )
    return AuditResult(task_id, tuple(results), passed=passed, skipped=False)


def complete_with_audit(
    engine: Engine,
    task_id: str,
    *,
    writer: str = "cli",
) -> dict[str, Any]:
    """Audit acceptance criteria, then invoke the ordinary completion gate."""
    result = audit_task(engine, task_id, writer=writer)
    if not result.passed:
        raise AuditFailedError(f"acceptance-criteria audit failed for task {task_id!r}")
    return tasks.complete_task(engine, task_id, writer=writer, run_audit=False)
