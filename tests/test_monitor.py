"""Repository monitoring → event log tests (issue #49)."""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, monitor
from viable_agent_system.cli import main


class FakePullSource:
    """Duck-typed monitor.PullSource; no network."""

    name = "fake"
    event_source = "github"

    def __init__(self, pulls):
        self.pulls = pulls
        self.calls = []

    def list_pulls(self, repo):
        self.calls.append(repo)
        return list(self.pulls)


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    path = tmp_path / "monitor.db"
    result = runner.invoke(main, ["init", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(path)


def pull(number, updated_at, state="open", title=None):
    return monitor.PullSnapshot(
        number=number,
        title=title or f"PR {number}",
        state=state,
        updated_at=updated_at,
        head_sha=f"sha-{number}-{updated_at}",
    )


def test_watch_list_is_crud(engine):
    monitor.add_watch(engine, "iwillig/viable-agent-system")
    monitor.add_watch(engine, "iwillig/viable-agent-system")  # idempotent
    assert [w["repo"] for w in monitor.list_watches(engine)] == ["iwillig/viable-agent-system"]
    assert monitor.remove_watch(engine, "iwillig/viable-agent-system") is True
    assert monitor.remove_watch(engine, "iwillig/viable-agent-system") is False
    assert monitor.list_watches(engine) == []


def test_poll_emits_event_for_watched_repo_change(engine):
    monitor.add_watch(engine, "acme/widgets")
    source = FakePullSource([pull(1, "2026-12-12T10:00:00Z")])

    counts = monitor.poll_all(engine, source)

    assert counts == {"acme/widgets": 1}
    rows = events.read_events(engine, record_type="repo", record_id="acme/widgets")
    assert len(rows) == 1
    assert rows[0]["type"] == "repo.change"
    assert rows[0]["source"] == "github"
    payload = json.loads(rows[0]["payload"])
    assert payload == {
        "pr_number": 1,
        "kind": "opened",
        "title": "PR 1",
        "state": "open",
        "updated_at": "2026-12-12T10:00:00Z",
        "head_sha": "sha-1-2026-12-12T10:00:00Z",
    }


def test_repoll_unchanged_is_noop_and_update_emits_once(engine):
    monitor.add_watch(engine, "acme/widgets")
    source = FakePullSource([pull(1, "t1")])
    assert monitor.poll_all(engine, source) == {"acme/widgets": 1}
    # Same state: nothing new.
    assert monitor.poll_all(engine, source) == {"acme/widgets": 0}
    # PR updated: exactly one new event, kind "updated".
    source.pulls = [pull(1, "t2")]
    assert monitor.poll_all(engine, source) == {"acme/widgets": 1}
    rows = events.read_events(engine, record_type="repo", record_id="acme/widgets")
    assert [json.loads(r["payload"])["kind"] for r in rows] == ["opened", "updated"]
    assert [json.loads(r["payload"])["updated_at"] for r in rows] == ["t1", "t2"]


def test_merged_state_is_preserved(engine):
    monitor.add_watch(engine, "acme/widgets")
    source = FakePullSource([pull(7, "t1", state="merged")])
    monitor.poll_all(engine, source)
    payload = json.loads(events.read_events(engine, record_type="repo")[0]["payload"])
    assert payload["state"] == "merged"


def test_unwatched_repo_is_not_polled(engine):
    source = FakePullSource([pull(1, "t1")])
    assert monitor.poll_all(engine, source) == {}
    assert source.calls == []


def test_cli_monitor_add_list_run_remove(runner, tmp_path, monkeypatch):
    db_flag = ["--db", str(tmp_path / "cli-monitor.db")]
    assert runner.invoke(main, ["init", *db_flag]).exit_code == 0

    added = runner.invoke(main, ["monitor", "add", "acme/cli", *db_flag])
    assert added.exit_code == 0, added.output
    assert "watching acme/cli" in added.output

    listed = runner.invoke(main, ["monitor", "list", *db_flag])
    assert "acme/cli" in listed.output

    # Run needs a network source; swap in a fake via the CLI module import.
    import viable_agent_system.github_adapter as adapter
    import viable_agent_system.monitor as monitor_mod

    class _FakeSource:
        name = "fake"
        event_source = "github"

        def list_pulls(self, repo):
            return [pull(42, "t1")]

    monkeypatch.setattr(adapter, "GitHubPullSource", lambda repo: _FakeSource())
    ran = runner.invoke(main, ["monitor", "run", *db_flag])
    assert ran.exit_code == 0, ran.output
    assert "acme/cli: 1 new events" in ran.output

    again = runner.invoke(main, ["monitor", "run", *db_flag])
    assert "no new changes" in again.output

    removed = runner.invoke(main, ["monitor", "remove", "acme/cli", *db_flag])
    assert removed.exit_code == 0
    assert "stopped watching" in removed.output

    missing = runner.invoke(main, ["monitor", "remove", "acme/cli", *db_flag])
    assert missing.exit_code == 1
