"""GitHub adapter for the sync engine (issue #68).

Implements :class:`viable_agent_system.sync.RemoteClient` over pygithub.
The projection mapping (docs/sync-design.md §GitHub as projection):

- **status ↔ issue state:** ``done`` ↔ ``closed``; every other local
  status ↔ ``open``. Inbound, ``open`` folds back to ``todo`` — a remote
  reopen therefore returns the record to the pool; the cosmetic cost is
  that a remote-only fold can move a local ``in_progress`` record back to
  ``todo`` (the next claim moves it forward again). Documented trade.
- **priority ↔ label:** one ``priority:p{n}`` label; pushing replaces any
  other ``priority:*`` labels and keeps unrelated ones. Inbound priority
  is parsed from the label (default 2 when absent).
- **changes:** remote mutations surface as issue *comments* newer than the
  ``since`` etag (GitHub's ``updated_at``), each keyed by its stable
  comment id for the engine's dedup. Edits and closes are captured by the
  etag difference itself (the engine folds the field view).

pygithub is imported lazily so the rest of the CLI never pays for it, and
the mapping helpers are pure so they are unit-tested with duck-typed
fakes — no network anywhere in the test suite.
"""

from __future__ import annotations

import os
from typing import Any

from .sync import RemoteChange, RemoteSnapshot

#: Label prefix carrying the projected priority.
PRIORITY_LABEL_PREFIX = "priority:p"

#: Default priority when the remote carries no priority label.
DEFAULT_PRIORITY = 2


# --- pure mapping helpers (unit-tested, no pygithub) --------------------------------


def status_to_state(status: str) -> str:
    """Local task status → GitHub issue state."""
    return "closed" if status == "done" else "open"


def state_to_status(state: str) -> str:
    """GitHub issue state → local task status."""
    return "done" if state == "closed" else "todo"


def priority_to_labels(priority: int, existing: list[str]) -> list[str]:
    """Replace ``priority:*`` labels with the single projected one."""
    kept = [label for label in existing if not label.startswith(PRIORITY_LABEL_PREFIX)]
    return kept + [f"{PRIORITY_LABEL_PREFIX}{priority}"]


def labels_to_priority(labels: list[str]) -> int:
    """Parse the projected priority label; default when absent/unparsable."""
    for label in labels:
        if label.startswith(PRIORITY_LABEL_PREFIX):
            try:
                return int(label[len(PRIORITY_LABEL_PREFIX) :])
            except ValueError:
                continue
    return DEFAULT_PRIORITY


def _label_names(labels: Any) -> list[str]:
    names = []
    for label in labels or []:
        names.append(label.name if hasattr(label, "name") else str(label))
    return names


# --- the adapter ------------------------------------------------------------------------


class GitHubClient:
    """RemoteClient over pygithub. ``repo`` is ``owner/name``."""

    def __init__(self, repo: str, token: str | None = None):
        from github import Github  # lazy: keeps CLI startup cheap

        if token is None:
            token = os.environ.get("VAS_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
        # pygithub 2.x: no `unauthenticated` kwarg — bare Github() is unauthenticated.
        self._gh = Github(token) if token else Github()
        self._repo = self._gh.get_repo(repo)

    # RemoteClient protocol -----------------------------------------------------

    def fetch(self, remote_id: int, *, since: str | None) -> RemoteSnapshot:
        issue = self._repo.get_issue(remote_id)
        etag = str(issue.updated_at)
        labels = _label_names(issue.labels)
        fields = {
            "title": issue.title,
            "priority": labels_to_priority(labels),
            "status": state_to_status(issue.state),
        }
        changes = tuple(
            RemoteChange(
                id=str(comment.id),
                kind="commented",
                at=str(comment.updated_at),
                payload={"body": comment.body},
            )
            for comment in issue.get_comments()
            if since is None or str(comment.updated_at) > since
        )
        return RemoteSnapshot(remote_id=remote_id, updated_at=etag, fields=fields, changes=changes)

    def push(self, remote_id: int, fields: dict[str, Any], *, version: int) -> str:
        issue = self._repo.get_issue(remote_id)
        issue.edit(
            title=fields.get("title", issue.title),
            state=status_to_state(fields.get("status", "todo")),
            labels=priority_to_labels(
                fields.get("priority", DEFAULT_PRIORITY), _label_names(issue.labels)
            ),
        )
        return str(self._repo.get_issue(remote_id).updated_at)

    def create(self, fields: dict[str, Any]) -> RemoteSnapshot:
        labels = priority_to_labels(fields.get("priority", DEFAULT_PRIORITY), [])
        # pygithub 2.x create_issue takes no `state`; close afterwards if needed.
        issue = self._repo.create_issue(
            title=fields.get("title", ""),
            body=fields.get("body") or "",
            labels=labels,
        )
        state = status_to_state(fields.get("status", "todo"))
        if state != "open":
            issue.edit(state=state)
        return RemoteSnapshot(
            remote_id=issue.number,
            updated_at=str(issue.updated_at),
            fields=dict(fields),
        )

    def close(self, remote_id: int) -> None:
        self._repo.get_issue(remote_id).edit(state="closed")

    def list_remote(self) -> list[RemoteSnapshot]:
        snapshots = []
        for issue in self._repo.get_issues(state="all"):
            # GitHub's issues listing includes PRs; monitor those separately.
            if issue.pull_request is not None:
                continue
            labels = _label_names(issue.labels)
            snapshots.append(
                RemoteSnapshot(
                    remote_id=issue.number,
                    updated_at=str(issue.updated_at),
                    fields={
                        "title": issue.title,
                        "priority": labels_to_priority(labels),
                        "status": state_to_status(issue.state),
                    },
                )
            )
        return snapshots


class GitHubPullSource:
    """monitor.PullSource over pygithub: one repo's pull requests (#49).

    ``repo`` is ``owner/name``. Merged PRs report state ``merged``; GitHub
    only distinguishes open/closed, and ``merged_at`` is set on merged PRs.
    """

    name = "github"
    event_source = "github"

    def __init__(self, repo: str, token: str | None = None):
        from github import Github  # lazy: keeps CLI startup cheap

        if token is None:
            token = os.environ.get("VAS_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
        self._gh = Github(token) if token else Github()
        self._repo = self._gh.get_repo(repo)

    def list_pulls(self, repo: str) -> list[Any]:
        from .monitor import PullSnapshot

        pulls = []
        for pull in self._repo.get_pulls(state="all", sort="updated", direction="desc"):
            if pull.merged:
                state = "merged"
            else:
                state = pull.state  # "open" | "closed"
            pulls.append(
                PullSnapshot(
                    number=int(pull.number),
                    title=str(pull.title),
                    state=str(state),
                    updated_at=str(pull.updated_at),
                    head_sha=str(pull.head.sha) if pull.head is not None else None,
                )
            )
        return pulls
