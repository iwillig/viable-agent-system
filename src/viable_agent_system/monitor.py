"""Repository monitoring → event log (Phase 5.2, issue #49).

Watched repositories live in the ``monitored_repos`` table. ``poll_repo``
fetches pull-request snapshots from a :class:`PullSource`, diffs them
against the event log itself (the established dedup index — no second
state store), and appends ``repo.change`` events for new or updated PRs.

The monitor never mutates tasks; it feeds the append-only log so other
systems (pathology views, TUI, algedonic) can react.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from . import events
from .models import MonitoredRepo

#: Event type emitted for every observed repo change.
REPO_CHANGE_EVENT = "repo.change"


@dataclass(frozen=True)
class PullSnapshot:
    """One observed pull request."""

    number: int
    title: str
    state: str  # "open" | "closed" | "merged"
    updated_at: str
    head_sha: str | None = None


class PullSource(Protocol):
    """Everything the monitor needs from a remote: pull-request snapshots."""

    #: Event provenance for observed changes. The events table constrains
    #: ``source`` to ``local|github|system``; monitoring observes remotes,
    #: so sources default to ``github``. The ``writer`` (``monitor``)
    #: records who appended the event.
    event_source: str

    def list_pulls(self, repo: str) -> list[PullSnapshot]: ...


# --- watch list ------------------------------------------------------------------------


def add_watch(engine: Engine, repo: str, *, writer: str = "cli") -> dict[str, Any]:
    """Start watching ``repo`` (idempotent)."""
    now = time.time()
    with engine.begin() as conn:
        conn.execute(
            sqlite_insert(MonitoredRepo)
            .values(repo=repo, added_at=now)
            .on_conflict_do_nothing(index_elements=["repo"])
        )
    return {"repo": repo, "added_at": now}


def remove_watch(engine: Engine, repo: str) -> bool:
    """Stop watching ``repo``. Returns True when a row was removed."""
    with engine.begin() as conn:
        result = conn.execute(
            delete(MonitoredRepo).where(MonitoredRepo.repo == repo)
        )
    return result.rowcount > 0


def list_watches(engine: Engine) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(
            select(MonitoredRepo.repo, MonitoredRepo.added_at).order_by(
                MonitoredRepo.repo.asc()
            )
        ).mappings().all()
    return [dict(row) for row in rows]


# --- polling ---------------------------------------------------------------------------


def _seen_keys(engine: Engine, repo: str) -> set[tuple[int, str]]:
    """(pr_number, updated_at) pairs already logged for ``repo``."""
    seen: set[tuple[int, str]] = set()
    for event in events.read_events(engine, record_type="repo", record_id=repo):
        if event["type"] != REPO_CHANGE_EVENT or not event["payload"]:
            continue
        payload = json.loads(event["payload"])
        number = payload.get("pr_number")
        updated_at = payload.get("updated_at")
        if number is not None and updated_at is not None:
            seen.add((int(number), str(updated_at)))
    return seen


def poll_repo(
    engine: Engine,
    source: PullSource,
    repo: str,
    *,
    writer: str = "monitor",
) -> list[dict[str, Any]]:
    """Poll one repo; append ``repo.change`` events for new/updated PRs.

    Returns the events appended by this poll. Dedup key is
    ``(pr_number, updated_at)`` read from the event log itself, so a
    re-poll of unchanged state is a no-op and a re-poll after a PR update
    emits exactly one new event.
    """
    seen = _seen_keys(engine, repo)
    appended: list[dict[str, Any]] = []
    seen_numbers = {number for number, _ in seen}
    for pull in source.list_pulls(repo):
        if (pull.number, pull.updated_at) in seen:
            continue
        # First observation of the PR is "opened"; a later distinct
        # updated_at for the same PR is an "updated".
        kind = "opened" if pull.number not in seen_numbers else "updated"
        appended.append(
            events.append_event(
                engine,
                REPO_CHANGE_EVENT,
                record_type="repo",
                record_id=repo,
                payload={
                    "pr_number": pull.number,
                    "kind": kind,
                    "title": pull.title,
                    "state": pull.state,
                    "updated_at": pull.updated_at,
                    "head_sha": pull.head_sha,
                },
                source=getattr(source, "event_source", "github"),
                writer=writer,
            )
        )
    return appended


def poll_all(
    engine: Engine,
    source: PullSource,
    *,
    writer: str = "monitor",
) -> dict[str, int]:
    """Poll every watched repo. Returns per-repo appended-event counts."""
    counts: dict[str, int] = {}
    for watch in list_watches(engine):
        counts[watch["repo"]] = len(poll_repo(engine, source, watch["repo"], writer=writer))
    return counts
