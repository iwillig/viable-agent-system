"""Sync engine tests (issue #67) against a fake remote — no network.

Covers the acceptance criteria: push never overwrites a post-last-read
remote change; remote-only edits fold; conflicts mark needs_review and
list via task conflicts; inbound dedup; tombstone projection.
"""

import json

import pytest
from click.testing import CliRunner

from viable_agent_system import db, events, sync, tasks
from viable_agent_system.cli import main
from viable_agent_system.sync import RemoteChange, RemoteSnapshot


class FakeRemote:
    """In-memory RemoteClient. Test helpers mutate remote state directly."""

    def __init__(self):
        self.records: dict[int, dict] = {}
        self.next_id = 100
        self.pushes: list[tuple[int, dict]] = []

    # RemoteClient protocol
    def fetch(self, remote_id: int, *, since: str | None) -> RemoteSnapshot:
        record = self.records[remote_id]
        return RemoteSnapshot(
            remote_id=remote_id,
            updated_at=record["updated_at"],
            fields=dict(record["fields"]),
            changes=tuple(record["changes"]),
        )

    def push(self, remote_id: int, fields: dict, *, version: int) -> str:
        record = self.records[remote_id]
        record["fields"].update(fields)
        record["updated_at"] = f"after-push-v{version}"
        self.pushes.append((remote_id, dict(fields)))
        return record["updated_at"]

    def create(self, fields: dict) -> RemoteSnapshot:
        self.next_id += 1
        remote_id = self.next_id
        self.records[remote_id] = {
            "updated_at": "t0",
            "fields": dict(fields),
            "changes": [],
            "closed": False,
        }
        return RemoteSnapshot(remote_id=remote_id, updated_at="t0", fields=dict(fields))

    def close(self, remote_id: int) -> None:
        record = self.records[remote_id]
        record["closed"] = True
        record["updated_at"] = "closed"

    def list_remote(self) -> list[RemoteSnapshot]:
        return [
            RemoteSnapshot(rid, rec["updated_at"], dict(rec["fields"]), tuple(rec["changes"]))
            for rid, rec in self.records.items()
        ]

    # Test helpers
    def remote_edit(self, remote_id: int, fields: dict, change_id: str) -> None:
        record = self.records[remote_id]
        record["fields"].update(fields)
        record["updated_at"] = f"after-remote-edit-{change_id}"
        record["changes"] = tuple(record["changes"]) + (
            RemoteChange(id=change_id, kind="edited", at="now", payload={"fields": fields}),
        )

    def remote_new(self, fields: dict) -> int:
        snapshot = self.create(fields)
        return snapshot.remote_id


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def engine(runner, tmp_path):
    db_path = tmp_path / "sync.db"
    result = runner.invoke(main, ["init", "--db", str(db_path)])
    assert result.exit_code == 0, result.output
    return db.make_engine(db_path)


@pytest.fixture()
def remote():
    return FakeRemote()


def _remote_id(engine, task_id):
    state = sync.get_sync_state(engine, task_id)
    assert state is not None
    assert state["remote_id"] is not None
    return state["remote_id"]


def _event_types(engine, task_id):
    return [event["type"] for event in events.read_events(engine, record_id=task_id)]


# --- create + push gating ----------------------------------------------------------------


def test_first_sync_projects_to_remote(engine, remote):
    task = tasks.add_task(engine, "project me", priority=1)
    assert sync.sync_record(engine, remote, task["id"]) == "created"
    state = sync.get_sync_state(engine, task["id"])
    assert state is not None and state["remote_id"] is not None
    assert state["last_remote_etag"] == "t0"
    assert "sync.created" in _event_types(engine, task["id"])


def test_local_change_pushes_when_remote_has_not_moved(engine, remote):
    task = tasks.add_task(engine, "pushable")
    sync.sync_record(engine, remote, task["id"])
    tasks.update_task(engine, task["id"], title="renamed", priority=3)
    assert sync.sync_record(engine, remote, task["id"]) == "pushed"
    remote_id = _remote_id(engine, task["id"])
    assert remote.records[remote_id]["fields"]["title"] == "renamed"
    assert remote.records[remote_id]["fields"]["priority"] == 3
    assert "sync.pushed" in _event_types(engine, task["id"])


def test_push_never_overwrites_post_last_read_remote_change(engine, remote):
    """The load-bearing acceptance criterion."""
    task = tasks.add_task(engine, "contended")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])

    # Remote moves AFTER our last read (etag now differs), and we edit too.
    remote.remote_edit(remote_id, {"title": "human edit on github"}, "change-1")
    tasks.update_task(engine, task["id"], title="agent edit locally")

    assert sync.sync_record(engine, remote, task["id"]) == "conflict"
    # The remote's edit survived; our title was NOT pushed over it.
    assert remote.records[remote_id]["fields"]["title"] == "human edit on github"
    assert all(title != "agent edit locally" for _, title in ((rid, f["title"]) for rid, f in remote.pushes))
    # Local record is frozen for review, inbound edit recorded as github event.
    current = tasks.get_task(engine, task["id"])
    assert current is not None and current["status"] == "needs_review"
    types = _event_types(engine, task["id"])
    assert "sync.rejected" in types
    remote_changes = [
        event
        for event in events.read_events(engine, record_id=task["id"])
        if event["type"] == "remote.change"
    ]
    assert len(remote_changes) == 1
    assert remote_changes[0]["source"] == "github"
    assert json.loads(remote_changes[0]["payload"])["remote_change_id"] == "change-1"


def test_needs_review_freezes_sync(engine, remote):
    task = tasks.add_task(engine, "frozen")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])
    remote.remote_edit(remote_id, {"title": "remote"}, "c1")
    tasks.update_task(engine, task["id"], title="local")
    sync.sync_record(engine, remote, task["id"])  # conflict
    # Next pass must not push needs_review outward.
    assert sync.sync_record(engine, remote, task["id"]) == "noop"
    assert remote.records[remote_id]["fields"].get("status") != "needs_review"


# --- remote-only fold ---------------------------------------------------------------------


def test_remote_only_edit_folds_in(engine, remote):
    task = tasks.add_task(engine, "foldable")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])
    remote.remote_edit(remote_id, {"title": "remote title", "priority": 1}, "c1")

    before = tasks.get_task(engine, task["id"])
    assert before is not None
    assert sync.sync_record(engine, remote, task["id"]) == "imported"
    after = tasks.get_task(engine, task["id"])
    assert after is not None
    assert after["title"] == "remote title"
    assert after["priority"] == 1
    assert after["version"] == before["version"] + 1
    assert "sync.imported" in _event_types(engine, task["id"])


def test_inbound_dedup_by_change_id(engine, remote):
    task = tasks.add_task(engine, "deduped")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])
    remote.remote_edit(remote_id, {"title": "once"}, "c1")
    sync.sync_record(engine, remote, task["id"])  # imports c1

    def remote_change_count():
        return sum(
            1
            for event in events.read_events(engine, record_id=task["id"])
            if event["type"] == "remote.change"
        )

    assert remote_change_count() == 1
    # Remote re-sends the same change (cumulative change list) with a new etag.
    record = remote.records[remote_id]
    record["updated_at"] = "etag-bump"
    sync.sync_record(engine, remote, task["id"])
    assert remote_change_count() == 1  # c1 not logged twice
    assert sync.sync_record(engine, remote, task["id"]) == "noop"


# --- legacy imports (#136) -----------------------------------------------------------------


@pytest.fixture()
def legacy_closed_import(engine, remote):
    """Reproduce pre-#123 ingest: correct remote baseline, incorrect todo."""
    task = tasks.add_task(engine, "legacy import", writer="sync")
    remote_id = remote.remote_new({"title": task["title"], "priority": 2, "status": "done"})
    sync.upsert_sync_state(
        engine, task["id"], remote_id=remote_id,
        last_synced_version=0, last_remote_etag="t0",
    )
    return task, remote_id


def test_legacy_closed_import_repaired_without_remote_writes(
    engine, remote, legacy_closed_import, monkeypatch,
):
    task, remote_id = legacy_closed_import

    def forbidden(*args, **kwargs):
        pytest.fail("legacy repair must not mutate the remote")

    for name in ("push", "create", "close"):
        monkeypatch.setattr(remote, name, forbidden)

    assert sync.sync_record(engine, remote, task["id"]) == "imported"
    repaired = tasks.get_task(engine, task["id"])
    assert repaired is not None
    assert repaired["status"] == "done"
    assert repaired["version"] == 1
    state = sync.get_sync_state(engine, task["id"])
    assert state is not None
    assert state["last_synced_version"] == 1
    assert state["last_remote_etag"] == "t0"
    assert remote.records[remote_id]["updated_at"] == "t0"
    rows = events.read_events(engine, record_id=task["id"])
    imported = [row for row in rows if row["type"] == "sync.imported"]
    assert len(imported) == 1
    assert imported[0]["writer"] == "sync"
    assert json.loads(imported[0]["payload"]) == {"folded": ["status"], "changes": []}
    assert any(row["type"] == "task.status_changed" and row["writer"] == "sync" for row in rows)
    assert events.verify_chain(engine) == []

    assert sync.sync_record(engine, remote, task["id"]) == "noop"
    assert tasks.get_task(engine, task["id"]) == repaired
    assert sync.get_sync_state(engine, task["id"]) == state
    assert events.read_events(engine, record_id=task["id"]) == rows


def test_legacy_repair_only_folds_status(engine, remote, legacy_closed_import):
    task, remote_id = legacy_closed_import
    remote.records[remote_id]["fields"].update(title="different title", priority=1)
    assert sync.sync_record(engine, remote, task["id"]) == "imported"
    repaired = tasks.get_task(engine, task["id"])
    assert repaired is not None
    assert repaired["title"] == task["title"]
    assert repaired["priority"] == task["priority"]
    assert repaired["status"] == "done"


@pytest.mark.parametrize("status", ["todo", "in_progress", "blocked", "needs_review", "done"])
def test_legacy_repair_preserves_synced_local_edits(engine, remote, legacy_closed_import, status):
    task, _remote_id = legacy_closed_import
    edited = tasks.update_task(engine, task["id"], status=status)
    sync.upsert_sync_state(engine, task["id"], last_synced_version=edited["version"])
    assert sync.sync_record(engine, remote, task["id"]) == "noop"
    assert tasks.get_task(engine, task["id"]) == edited
    assert remote.pushes == []


def test_legacy_repair_preserves_unsynced_local_change(engine, remote, legacy_closed_import):
    task, remote_id = legacy_closed_import
    edited = tasks.update_task(engine, task["id"], title="local change")
    # Preserve the ordinary unchanged-etag push rule, not an inbound repair.
    assert sync.sync_record(engine, remote, task["id"]) == "pushed"
    assert tasks.get_task(engine, task["id"]) == edited
    assert remote.pushes[0][1]["title"] == "local change"
    assert remote.records[remote_id]["fields"]["status"] == "todo"


@pytest.mark.parametrize("remote_status", ["todo", "in_progress", None])
def test_legacy_repair_requires_closed_remote(engine, remote, legacy_closed_import, remote_status):
    task, remote_id = legacy_closed_import
    remote.records[remote_id]["fields"]["status"] = remote_status
    assert sync.sync_record(engine, remote, task["id"]) == "noop"
    assert tasks.get_task(engine, task["id"]) == task
    assert remote.pushes == []


def test_legacy_repair_requires_known_zero_baseline(engine, remote):
    task = tasks.add_task(engine, "missing baseline")
    remote_id = remote.remote_new({"title": task["title"], "status": "done"})
    sync.upsert_sync_state(engine, task["id"], remote_id=remote_id, last_remote_etag="t0")
    assert sync.sync_record(engine, remote, task["id"]) == "noop"
    assert tasks.get_task(engine, task["id"]) == task
    assert remote.pushes == []


# --- new remote records --------------------------------------------------------------------


def test_remote_only_issue_becomes_local_record(engine, remote):
    remote_id = remote.remote_new({"title": "filed on github", "priority": 1})
    created = sync.ingest_new_remote(engine, remote)
    assert len(created) == 1
    task = tasks.get_task(engine, created[0])
    assert task is not None and task["title"] == "filed on github"
    state = sync.get_sync_state(engine, created[0])
    assert state is not None and state["remote_id"] == remote_id
    assert "sync.ingested_new" in _event_types(engine, created[0])
    # Second ingest is a no-op (mapping already exists).
    assert sync.ingest_new_remote(engine, remote) == []


def test_sync_all_runs_full_pass(engine, remote):
    task = tasks.add_task(engine, "pass me", priority=1)
    remote.remote_new({"title": "new remote"})
    outcomes = sync.sync_all(engine, remote)
    assert outcomes.get("created") == 1
    assert outcomes.get("ingested") == 1
    assert tasks.get_task(engine, task["id"]) is not None
    assert len(tasks.list_tasks(engine)) == 2


# --- deletes / tombstones ---------------------------------------------------------------------


def test_delete_closes_remote_and_records_tombstone(engine, remote):
    task = tasks.add_task(engine, "doomed")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])

    result = sync.delete_task(engine, remote, task["id"])
    assert result["tombstone"] is True and result["remote_closed"] is True
    assert tasks.get_task(engine, task["id"]) is None
    assert remote.records[remote_id]["closed"] is True
    types = _event_types(engine, task["id"])
    assert "sync.closed_remote" in types and "task.deleted" in types
    deleted = [
        event for event in events.read_events(engine, record_id=task["id"]) if event["type"] == "task.deleted"
    ]
    assert json.loads(deleted[0]["payload"])["tombstone"] is True


def test_delete_unprojected_task_has_no_remote_close(engine, remote):
    task = tasks.add_task(engine, "local only")
    result = sync.delete_task(engine, remote, task["id"])
    assert result["remote_closed"] is False
    types = _event_types(engine, task["id"])
    assert "task.deleted" in types and "sync.closed_remote" not in types


# --- conflict surface ----------------------------------------------------------------------------


def test_review_tasks_and_cli_conflicts(engine, remote, runner, tmp_path):
    task = tasks.add_task(engine, "surfaced")
    sync.sync_record(engine, remote, task["id"])
    remote_id = _remote_id(engine, task["id"])
    remote.remote_edit(remote_id, {"title": "remote"}, "c1")
    tasks.update_task(engine, task["id"], title="local")
    sync.sync_record(engine, remote, task["id"])

    review = sync.review_tasks(engine)
    assert [row["id"] for row in review] == [task["id"]]

    db_flag = ["--db", str(tmp_path / "sync.db")]
    result = runner.invoke(main, ["task", "conflicts", "--owner", "someone", *db_flag])
    assert result.exit_code == 0, result.output
    assert "needs review" in result.output
    assert "[needs_review]" in result.output
    assert task["id"] in result.output


class FlakyRemote(FakeRemote):
    """FakeRemote whose fetch raises for chosen record ids (#123)."""

    def __init__(self):
        super().__init__()
        self.fail_ids: set[int] = set()

    def fetch(self, remote_id: int, *, since: str | None) -> RemoteSnapshot:
        if remote_id in self.fail_ids:
            raise RuntimeError("remote exploded")
        return super().fetch(remote_id, since=since)


def test_ingest_new_remote_preserves_remote_status(engine, remote):
    """#123: a closed remote issue must not land as ``todo``."""
    remote.remote_new({"title": "Closed thing", "priority": 2, "status": "done"})
    created = sync.ingest_new_remote(engine, remote)
    assert len(created) == 1
    task = tasks.get_task(engine, created[0])
    assert task is not None
    assert task["status"] == "done"


def test_sync_all_contains_per_record_failure(engine, remote):
    """#123: one bad record cannot abort the whole pass."""
    first = tasks.add_task(engine, "First")
    second = tasks.add_task(engine, "Second")
    sync.sync_record(engine, remote, first["id"])
    sync.sync_record(engine, remote, second["id"])
    flaky = FlakyRemote()
    flaky.records = dict(remote.records)
    bad = _remote_id(engine, second["id"])
    flaky.fail_ids.add(bad)

    outcomes = sync.sync_all(engine, flaky)

    assert outcomes.get("error", 0) == 1
    assert "noop" in outcomes or "imported" in outcomes
    failed = [
        event
        for event in events.read_events(engine, record_id=second["id"])
        if event["type"] == "sync.record_failed"
    ]
    assert failed, "contained failure must be recorded in the event log"
