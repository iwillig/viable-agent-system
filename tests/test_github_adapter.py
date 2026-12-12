"""GitHub adapter tests (issue #68) — duck-typed fakes, no network.

The mapping helpers are pure; the adapter methods are exercised against
fake pygithub objects (issues/comments/repos) so the whole RemoteClient
implementation is tested offline.
"""

import pytest
from click.testing import CliRunner

from viable_agent_system import db, github_adapter, sync, tasks
from viable_agent_system.cli import main
from viable_agent_system.github_adapter import (
    GitHubClient,
    labels_to_priority,
    priority_to_labels,
    state_to_status,
    status_to_state,
)


class FakeLabel:
    def __init__(self, name):
        self.name = name


class FakeComment:
    def __init__(self, id, body, updated_at):
        self.id = id
        self.body = body
        self.updated_at = updated_at


class FakeIssue:
    def __init__(self, number, title, state="open", labels=(), updated_at="t0", comments=()):
        self.number = number
        self.title = title
        self.state = state
        self.labels = [FakeLabel(name) for name in labels]
        self.updated_at = updated_at
        self.comments = list(comments)
        self.edits: list[dict] = []

    def get_comments(self):
        return self.comments

    def edit(self, **kwargs):
        self.edits.append(kwargs)
        if "state" in kwargs:
            self.state = kwargs["state"]
        if "title" in kwargs:
            self.title = kwargs["title"]
        if "labels" in kwargs:
            self.labels = [FakeLabel(name) for name in kwargs["labels"]]
        self.updated_at = f"after-edit-{len(self.edits)}"


class FakeRepo:
    def __init__(self, issues=()):
        self.issues = {issue.number: issue for issue in issues}
        self.next_number = max(self.issues, default=0) + 1
        self.created: list[dict] = []

    def get_issue(self, number):
        return self.issues[number]

    def create_issue(self, **kwargs):
        issue = FakeIssue(self.next_number, kwargs.get("title", ""), state=kwargs.get("state", "open"))
        issue.labels = [FakeLabel(name) for name in kwargs.get("labels", [])]
        self.next_number += 1
        self.issues[issue.number] = issue
        self.created.append(kwargs)
        return issue

    def get_issues(self, state="all"):
        if state == "all":
            return list(self.issues.values())
        return [issue for issue in self.issues.values() if issue.state == state]


def _client(repo) -> GitHubClient:
    """Bypass __init__ (which would build a real Github connection)."""
    client = GitHubClient.__new__(GitHubClient)
    client._repo = repo
    return client


# --- pure mapping helpers ------------------------------------------------------------------


def test_status_state_round_trip():
    assert status_to_state("done") == "closed"
    assert status_to_state("todo") == "open"
    assert status_to_state("in_progress") == "open"
    assert state_to_status("closed") == "done"
    assert state_to_status("open") == "todo"


def test_priority_label_replacement():
    labels = priority_to_labels(3, ["bug", "priority:p1", "priority:p2"])
    assert labels == ["bug", "priority:p3"]


def test_priority_label_parse():
    assert labels_to_priority(["bug", "priority:p1"]) == 1
    assert labels_to_priority(["bug"]) == 2  # default
    assert labels_to_priority(["priority:px"]) == 2  # unparsable → default


# --- adapter methods -------------------------------------------------------------------------


def test_fetch_builds_snapshot_and_filters_changes():
    issue = FakeIssue(
        7,
        "remote title",
        labels=["bug", "priority:p1"],
        updated_at="t5",
        comments=[
            FakeComment(1, "old", "t1"),
            FakeComment(2, "new", "t9"),
        ],
    )
    client = _client(FakeRepo([issue]))
    snapshot = client.fetch(7, since="t5")
    assert snapshot.remote_id == 7
    assert snapshot.updated_at == "t5"
    assert snapshot.fields == {"title": "remote title", "priority": 1, "status": "todo"}
    assert [change.id for change in snapshot.changes] == ["2"]  # only newer than since

    everything = client.fetch(7, since=None)
    assert [change.id for change in everything.changes] == ["1", "2"]


def test_push_maps_fields_and_returns_new_etag():
    issue = FakeIssue(9, "old", labels=["priority:p2", "bug"])
    client = _client(FakeRepo([issue]))
    etag = client.push(9, {"title": "new", "status": "done", "priority": 1}, version=4)
    assert issue.edits[-1]["state"] == "closed"
    assert issue.edits[-1]["title"] == "new"
    assert issue.edits[-1]["labels"] == ["bug", "priority:p1"]
    assert etag == issue.updated_at  # re-fetched after the edit


def test_create_returns_snapshot_with_number():
    client = _client(FakeRepo())
    snapshot = client.create({"title": "brand new", "priority": 3, "status": "todo"})
    assert snapshot.remote_id == 1
    assert snapshot.fields["title"] == "brand new"
    assert snapshot.updated_at


def test_close_closes_remote():
    issue = FakeIssue(3, "doomed")
    client = _client(FakeRepo([issue]))
    client.close(3)
    assert issue.state == "closed"


def test_list_remote_snapshots():
    repo = FakeRepo([FakeIssue(1, "a", labels=["priority:p1"]), FakeIssue(2, "b", state="closed")])
    client = _client(repo)
    snapshots = {snapshot.remote_id: snapshot for snapshot in client.list_remote()}
    assert snapshots[1].fields["priority"] == 1
    assert snapshots[2].fields["status"] == "done"


def test_adapter_satisfies_remote_client_surface():
    for name in ("fetch", "push", "create", "close", "list_remote"):
        assert callable(getattr(GitHubClient, name))


# --- CLI ---------------------------------------------------------------------------------------


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "adapter.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db_path


def test_sync_status_empty(runner, engine):
    result = runner.invoke(main, ["sync", "status", "--db", str(engine)])
    assert result.exit_code == 0, result.output
    assert "(nothing projected)" in result.output


def test_sync_status_lists_mappings(runner, engine):
    db_engine = db.make_engine(engine)
    task = tasks.add_task(db_engine, "projected")
    sync.upsert_sync_state(db_engine, task["id"], remote_id=42, last_synced_version=3, last_remote_etag="t9")
    result = runner.invoke(main, ["sync", "status", "--db", str(engine)])
    assert result.exit_code == 0, result.output
    assert "remote=#42" in result.output
    assert "synced_v=3" in result.output
    assert "etag=t9" in result.output


def test_sync_run_without_remote_is_a_usage_error(runner, engine, tmp_path, monkeypatch):
    monkeypatch.delenv("VAS_GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    # Point config at an empty dir so no [github] repo exists.
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "empty-config"))
    result = runner.invoke(main, ["sync", "run", "--db", str(engine)])
    assert result.exit_code == 2
    assert "no remote configured" in result.output
