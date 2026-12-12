"""Agent prompt assembly from the local graph (Phase 3.1, issue #41).

The harness is the seam between VAS state and an agent runtime. It does not
call a model; it deterministically assembles a bounded prompt containing:

1. the task brief (always retained),
2. active lessons and applicable facts, and
3. recent ReAct/Reflexion trace context.

Lessons and facts are deliberately read from the schema here so #42 can add
richer storage/injection policy without changing the agent-facing seam.
Token accounting uses a conservative four-characters-per-token estimate;
the hard character budget prevents prompt assembly from exceeding the
requested cap without adding a tokenizer dependency to the CLI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from . import tasks

CHARS_PER_TOKEN = 4
DEFAULT_MAX_TOKENS = 2_000
DEFAULT_TRACE_LIMIT = 12


class TaskNotFoundError(KeyError):
    """The requested task does not exist."""


@dataclass(frozen=True)
class PromptAssembly:
    """The assembled prompt and bounded accounting metadata."""

    text: str
    estimated_tokens: int
    max_tokens: int
    lesson_ids: tuple[str, ...]
    fact_ids: tuple[str, ...]
    trace_ids: tuple[str, ...]
    truncated: bool


def estimate_tokens(value: str) -> int:
    """Conservative token estimate used by the no-dependency budget guard."""
    return math.ceil(len(value) / CHARS_PER_TOKEN)


def _fetch_lessons(engine: Engine, task_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, content, confidence, tags FROM lessons "
                "WHERE status = 'active' AND (source_task_id IS NULL OR source_task_id = :task_id) "
                "ORDER BY confidence DESC, created_at ASC, id ASC"
            ),
            {"task_id": task_id},
        ).mappings().all()
    return [dict(row) for row in rows]


def _fetch_facts(engine: Engine, task_id: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, scope, content FROM facts "
                "WHERE scope = 'global' OR (scope = 'plan' AND task_id = :task_id) "
                "ORDER BY CASE WHEN scope = 'plan' THEN 0 ELSE 1 END, created_at ASC, id ASC"
            ),
            {"task_id": task_id},
        ).mappings().all()
    return [dict(row) for row in rows]


def _fetch_traces(engine: Engine, task_id: str, limit: int) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, type, content, writer, created_at FROM traces "
                "WHERE task_id = :task_id ORDER BY created_at DESC, id DESC LIMIT :limit"
            ),
            {"task_id": task_id, "limit": limit},
        ).mappings().all()
    return [dict(row) for row in reversed(rows)]


def _append_bounded(
    output: list[str], value: str, budget: int, *, marker: str = "\n[truncated]"
) -> tuple[int, bool]:
    """Append a section within ``budget`` characters, returning usage/truncation."""
    if budget <= 0:
        return 0, bool(value)
    if len(value) <= budget:
        output.append(value)
        return len(value), False
    if budget <= len(marker):
        output.append(marker[:budget])
        return budget, True
    output.append(value[: budget - len(marker)].rstrip() + marker)
    return budget, True


def assemble_prompt(
    engine: Engine,
    task_id: str,
    *,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    trace_limit: int = DEFAULT_TRACE_LIMIT,
) -> PromptAssembly:
    """Build a bounded agent prompt from one task and its local context.

    The task title/status/priority are always preserved. Optional body,
    lessons, facts, and traces are added in that order until the character
    budget is exhausted. Higher-confidence lessons and task-scoped facts
    are therefore preferred deterministically.
    """
    if max_tokens < 1:
        raise ValueError("max_tokens must be positive")
    if trace_limit < 0:
        raise ValueError("trace_limit must not be negative")

    task = tasks.get_task(engine, task_id)
    if task is None:
        raise TaskNotFoundError(task_id)

    lessons = _fetch_lessons(engine, task_id)
    facts = _fetch_facts(engine, task_id)
    traces = _fetch_traces(engine, task_id, trace_limit)
    budget = max_tokens * CHARS_PER_TOKEN
    sections: list[str] = []
    used = 0
    truncated = False

    task_header = (
        "## Current task\n"
        f"id: {task['id']}\n"
        f"title: {task['title']}\n"
        f"status: {task['status']}\n"
        f"priority: {task['priority']}\n"
    )
    task_body = task["body"] or "(no task body)"
    task_section = task_header + f"brief:\n{task_body}\n"
    consumed, was_truncated = _append_bounded(sections, task_section, budget)
    used += consumed
    truncated |= was_truncated

    def add_optional(section: str) -> None:
        nonlocal used, truncated
        if used >= budget:
            truncated = True
            return
        if sections:
            section = "\n" + section
        consumed, was_truncated = _append_bounded(sections, section, budget - used)
        used += consumed
        truncated |= was_truncated

    def add_collection(
        heading: str,
        items: list[dict[str, Any]],
        render: Any,
    ) -> list[str]:
        """Add a collection item-by-item so high-priority context survives caps."""
        included: list[str] = []
        if not items:
            return included
        add_optional(heading + "\n")
        for item in items:
            before = used
            add_optional(render(item) + "\n")
            if used == before:
                break
            included.append(item["id"])
            if truncated and used >= budget:
                break
        return included

    included_lesson_ids = add_collection(
        "## Active lessons",
        lessons,
        lambda lesson: f"- [{lesson['confidence']:.2f}] {lesson['content']} (id: {lesson['id']})",
    )
    included_fact_ids = add_collection(
        "## Applicable facts",
        facts,
        lambda fact: f"- [{fact['scope']}] {fact['content']} (id: {fact['id']})",
    )
    included_trace_ids = add_collection(
        "## Recent trace",
        traces,
        lambda trace: f"- [{trace['type']}] {trace['content']} (id: {trace['id']})",
    )

    prompt = "".join(sections)
    return PromptAssembly(
        text=prompt,
        estimated_tokens=estimate_tokens(prompt),
        max_tokens=max_tokens,
        lesson_ids=tuple(included_lesson_ids),
        fact_ids=tuple(included_fact_ids),
        trace_ids=tuple(included_trace_ids),
        truncated=truncated,
    )
