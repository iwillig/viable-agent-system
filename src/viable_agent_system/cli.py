"""Command-line interface for viable-agent-system."""

import getpass
import os
import sys

import click

from . import __version__


def _default_writer() -> str:
    return os.environ.get("VAS_WRITER") or getpass.getuser()


def _task_engine(db_flag: str | None):
    """Resolve the DB (flag > env > config > platform default) and ensure schema."""
    from . import db, paths

    resolved = paths.resolve(db_flag)
    resolved.db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = db.make_engine(resolved.db_path)
    db.ensure_migrated(engine)
    return engine


def _format_task(row: dict) -> str:
    check = row["check_cmd"] or "-"
    return (
        f"{row['id']}  [{row['status']}]  p{row['priority']}  v{row['version']}  "
        f"{row['title']}  (check: {check})"
    )


@click.group()
@click.version_option(__version__, prog_name="viable-agent-system")
def main():
    """Coordinate your coding agents with the Viable System Model."""


@main.command()
def mcp():
    """Expose the MCP server over stdio."""
    from .mcp_server import main as serve

    serve()


@main.group()
def contract():
    """Export versioned data for external consumers."""


@contract.command("snapshot")
@click.option("--db", "db_flag", default=None)
def contract_snapshot(db_flag: str | None):
    """Write a versioned JSON task-graph snapshot to stdout."""
    import json

    from . import contract as contract_mod

    engine = _task_engine(db_flag)
    try:
        click.echo(json.dumps(contract_mod.graph_snapshot(engine), ensure_ascii=False))
    finally:
        engine.dispose()


@main.command("tui")
@click.option("--db", "db_flag", default=None)
def tui_cmd(db_flag: str | None):
    """Open the Textual dashboard over the local graph."""
    # A TUI over a pipe or cron has no driver to feed it keypresses: the
    # Textual app would block on stdin forever. Refuse fast instead (issue
    # #98); the CLI fuzz property exercises this path with arbitrary args.
    if not sys.stdout.isatty():
        raise click.UsageError("tui requires an interactive terminal")
    from . import tui

    tui.run(_task_engine(db_flag))


@main.command("demo")
@click.option("--db", "db_flag", default=None)
def demo_cmd(db_flag: str | None):
    """Run the scripted Gate 1 scenario end-to-end on the local graph."""
    from . import events, tasks, traces

    engine = _task_engine(db_flag)
    writer = _default_writer()

    def say(message: str) -> None:
        click.echo(message)

    task = tasks.add_task(
        engine,
        "Demo: ship the feature",
        body="scripted Gate 1 scenario",
        check_cmd="exit 1",  # deliberately broken at first
        writer=writer,
    )
    say(f"1. added task {task['id']} with a failing check (exit 1)")
    traces.add_trace(engine, task["id"], "thought", "plan: implement, then prove with the check", writer=writer)

    try:
        tasks.complete_task(engine, task["id"], writer=writer)
    except tasks.CheckFailedError as exc:
        say(f"2. complete refused: {exc}")
    else:  # pragma: no cover - demo integrity
        raise SystemExit("demo broken: completion was not blocked")

    traces.add_trace(engine, task["id"], "action", "fix the bug so the check passes", writer=writer)
    tasks.update_task(engine, task["id"], check_cmd="exit 0", writer=writer)
    say("3. fixed the check (now exit 0)")
    traces.add_trace(engine, task["id"], "observation", "check runs green", writer=writer)

    done = tasks.complete_task(engine, task["id"], writer=writer)
    say(f"4. completed {done['id']} (status {done['status']}, check {done['check_result']})")
    traces.add_trace(
        engine, task["id"], "reflection", "worked: harness gate; failed: none", writer=writer
    )

    shown = tasks.get_task(engine, task["id"])
    assert shown is not None
    say("")
    say(
        f"task: {shown['title']} [{shown['status']}] "
        f"check_result={shown['check_result']} version={shown['version']}"
    )
    say("trace:")
    for entry in traces.list_traces(engine, task["id"]):
        say(f"  [{entry['type']}] {entry['content']}")

    problems = events.verify_chain(engine)
    if problems:
        for problem in problems:
            say(problem)
        raise SystemExit(1)
    say("event log chain intact")


@main.command("verify")
@click.option("--db", "db_flag", default=None)
def verify_cmd(db_flag: str | None):
    """Verify the event log hash chain (tamper-evidence)."""
    from . import events

    engine = _task_engine(db_flag)
    problems = events.verify_chain(engine)
    if problems:
        for problem in problems:
            click.echo(problem, err=True)
        raise SystemExit(1)
    click.echo("event log chain intact")


@main.command("init")
@click.option(
    "--db",
    "db_flag",
    default=None,
    help="Database path (overrides VAS_DB and the config file).",
)
def init_cmd(db_flag: str | None):
    """Create platform dirs, migrate the database, write a default config."""
    from . import db, paths

    resolved = paths.resolve(db_flag)
    resolved.config_dir.mkdir(parents=True, exist_ok=True)
    resolved.db_path.parent.mkdir(parents=True, exist_ok=True)

    config_file = resolved.config_dir / paths.CONFIG_FILENAME
    if not config_file.exists():
        config_file.write_text(f'[vas]\ndb = "{resolved.db_path}"\n')

    engine = db.make_engine(resolved.db_path)
    version = db.ensure_migrated(engine)
    click.echo(f"Initialized {resolved.db_path} at schema {version} (source: {resolved.source})")


@main.group()
def task():
    """Manage the local task graph."""


@task.command("add")
@click.option("--title", required=True)
@click.option("--body", default=None)
@click.option("--priority", default=2, type=int, show_default=True)
@click.option("--parent", default=None, help="Parent task id (sub-issue).")
@click.option("--check", "check_cmd", default=None, help="Harness check: shell command.")
@click.option("--check-exit", default=0, type=int, show_default=True, help="Expected exit code.")
@click.option("--db", "db_flag", default=None)
def task_add(title, body, priority, parent, check_cmd, check_exit, db_flag):
    """Add a task (status todo)."""
    from . import tasks

    engine = _task_engine(db_flag)
    row = tasks.add_task(
        engine,
        title,
        body=body,
        priority=priority,
        parent_id=parent,
        check_cmd=check_cmd,
        check_exit=check_exit,
        writer=_default_writer(),
    )
    click.echo(f"added {row['id']}")


@task.command("show")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def task_show(task_id, db_flag):
    """Show one task with its trace."""
    from . import tasks, traces

    engine = _task_engine(db_flag)
    row = tasks.get_task(engine, task_id)
    if row is None:
        raise click.UsageError(f"no such task: {task_id}")
    for key, value in row.items():
        click.echo(f"{key}: {value}")
    trace_rows = traces.list_traces(engine, task_id)
    if trace_rows:
        click.echo("trace:")
        for entry in trace_rows:
            click.echo(
                f"  [{entry['type']}] {entry['content']} ({entry['writer']})"
            )


@main.group()
def trace():
    """Record and read task traces (ReAct/Reflexion)."""


# Choices mirror traces.TRACE_TYPES (kept in sync by test_cli_trace_choices).
_TRACE_TYPE_CHOICES = ["thought", "action", "observation", "reflection", "decision"]


@trace.command("add")
@click.argument("task_id")
@click.option("--type", "trace_type", required=True, type=click.Choice(_TRACE_TYPE_CHOICES))
@click.option("--content", required=True)
@click.option("--writer", default=None)
@click.option("--db", "db_flag", default=None)
def trace_add(task_id, trace_type, content, writer, db_flag):
    """Add a trace entry to a task."""
    from . import traces

    engine = _task_engine(db_flag)
    try:
        row = traces.add_trace(
            engine, task_id, trace_type, content, writer=writer or _default_writer()
        )
    except (KeyError, traces.UnknownTraceTypeError) as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo(f"added trace {row['id']} [{row['type']}]")


@trace.command("list")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def trace_list(task_id, db_flag):
    """List a task's trace in chronological order."""
    from . import traces

    engine = _task_engine(db_flag)
    rows = traces.list_traces(engine, task_id)
    if not rows:
        click.echo("(no traces)")
        return
    for entry in rows:
        click.echo(f"[{entry['type']}] {entry['content']} ({entry['writer']})")


@task.command("list")
@click.option("--status", default=None)
@click.option("--db", "db_flag", default=None)
def task_list(status, db_flag):
    """List tasks in queue order (priority, then age)."""
    from . import tasks

    engine = _task_engine(db_flag)
    rows = tasks.list_tasks(engine, status=status)
    if not rows:
        click.echo("(no tasks)")
        return
    for row in rows:
        click.echo(_format_task(row))


@task.command("update")
@click.argument("task_id")
@click.option("--title", default=None)
@click.option("--body", default=None)
@click.option("--status", default=None)
@click.option("--priority", default=None, type=int)
@click.option("--check", "check_cmd", default=None)
@click.option("--check-exit", default=None, type=int)
@click.option("--db", "db_flag", default=None)
def task_update(task_id, title, body, status, priority, check_cmd, check_exit, db_flag):
    """Update task fields (bumps the OCC version)."""
    from . import tasks

    engine = _task_engine(db_flag)
    fields = {
        name: value
        for name, value in (
            ("title", title),
            ("body", body),
            ("status", status),
            ("priority", priority),
            ("check_cmd", check_cmd),
            ("check_exit", check_exit),
        )
        if value is not None
    }
    if not fields:
        raise click.UsageError("nothing to update")
    try:
        row = tasks.update_task(engine, task_id, writer=_default_writer(), **fields)
    except (KeyError, ValueError) as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo(f"updated {row['id']} -> v{row['version']}")


@task.command("check")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def task_check(task_id, db_flag):
    """Run the task's harness check now and record the outcome."""
    from . import tasks

    engine = _task_engine(db_flag)
    try:
        result = tasks.run_check(engine, task_id, writer=_default_writer())
    except KeyError as exc:
        raise click.UsageError(str(exc)) from exc
    if result["passed"] is None:
        click.echo("no check defined")
        return
    status = "pass" if result["passed"] else "fail"
    click.echo(f"check {status}: exit {result['exit']} (expected {result['expected']})")
    if not result["passed"]:
        raise SystemExit(1)


@task.command("next")
@click.option("--owner", default=None, help="Claim the lease for this owner (atomically).")
@click.option("--no-claim", is_flag=True, default=False, help="Peek without claiming.")
@click.option("--db", "db_flag", default=None)
def task_next(owner, no_claim, db_flag):
    """Print the next ready task (highest priority, no blockers, unleased)."""
    from . import tasks

    engine = _task_engine(db_flag)
    row = tasks.task_next(engine, owner=owner, claim=not no_claim)
    if row is None:
        click.echo("(nothing ready)")
        return
    click.echo(row["id"])


@task.command("claim")
@click.argument("task_id")
@click.option("--owner", default=None, help="Lease owner (default: VAS_WRITER or user).")
@click.option("--lease", "lease_seconds", default=None, type=float, help="Lease TTL in seconds.")
@click.option(
    "--steal",
    "steal_reason",
    default=None,
    help="Reason for stealing a LIVE lease (recorded as a lease.stolen event).",
)
@click.option("--db", "db_flag", default=None)
def task_claim(task_id, owner, lease_seconds, steal_reason, db_flag):
    """Acquire the lease on a task (moves it to in_progress)."""
    from . import tasks

    engine = _task_engine(db_flag)
    try:
        row = tasks.claim_task(
            engine,
            task_id,
            owner=owner or _default_writer(),
            lease_seconds=lease_seconds if lease_seconds is not None else tasks.DEFAULT_LEASE_SECONDS,
            steal_reason=steal_reason,
        )
    except (KeyError, RuntimeError) as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo(f"claimed {row['id']} (status {row['status']})")


@task.command("audit")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def task_audit(task_id, db_flag):
    """Run the S3* acceptance-criteria audit without closing the task."""
    from . import audit

    engine = _task_engine(db_flag)
    try:
        result = audit.audit_task(engine, task_id, writer=_default_writer())
    except KeyError as exc:
        raise click.UsageError(str(exc)) from exc
    if result.skipped:
        click.echo("audit skipped: no executable acceptance criteria")
        return
    for criterion in result.criteria:
        status = "pass" if criterion.passed else "fail"
        click.echo(f"{status}: {criterion.text}")
    if not result.passed:
        raise SystemExit(1)
    click.echo("acceptance-criteria audit passed")


@task.command("complete")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def task_complete(task_id, db_flag):
    """Complete a task — gated on acceptance audit and a passing check."""
    from . import audit, tasks

    engine = _task_engine(db_flag)
    try:
        row = tasks.complete_task(engine, task_id, writer=_default_writer())
    except (KeyError, tasks.CheckFailedError, audit.AuditFailedError) as exc:
        click.echo(f"blocked: {exc}", err=True)
        raise SystemExit(1) from exc
    click.echo(f"completed {row['id']} (status {row['status']})")


@task.command("release")
@click.argument("task_id")
@click.option("--owner", default=None)
@click.option("--db", "db_flag", default=None)
def task_release(task_id, owner, db_flag):
    """Release the lease on a task (owner only)."""
    from . import tasks

    engine = _task_engine(db_flag)
    try:
        released = tasks.release_task(engine, task_id, owner=owner or _default_writer())
    except RuntimeError as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo("released" if released else "no live lease")


@task.command("conflicts")
@click.option("--owner", default=None)
@click.option("--db", "db_flag", default=None)
def task_conflicts(owner, db_flag):
    """List lease conflicts and records awaiting human review."""
    from . import sync, tasks

    engine = _task_engine(db_flag)
    leased = tasks.conflicting_tasks(engine, owner=owner or _default_writer())
    review = sync.review_tasks(engine)
    if not leased and not review:
        click.echo("(no conflicts)")
        return
    if leased:
        click.echo("leased by others:")
        for row in leased:
            click.echo(f"  {_format_task(row)}")
    if review:
        click.echo("needs review (sync conflicts):")
        for row in review:
            click.echo(f"  {_format_task(row)}")


@task.command("dep")
@click.argument("task_id")
@click.option("--depends-on", required=True)
@click.option("--db", "db_flag", default=None)
def task_dep(task_id, depends_on, db_flag):
    """Record that TASK_ID is blocked by DEPENDS-ON."""
    from . import tasks

    engine = _task_engine(db_flag)
    try:
        tasks.add_dependency(engine, task_id, depends_on, writer=_default_writer())
    except KeyError as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo(f"{task_id} now blocked by {depends_on}")


@main.group()
def pathology():
    """Inspect VSM pathology views."""


@pathology.command("scan")
@click.option("--db", "db_flag", default=None)
def pathology_scan(db_flag):
    """Show current overload/starvation findings without emitting an alert."""
    from . import pathology as pathology_mod

    engine = _task_engine(db_flag)
    findings = pathology_mod.scan(engine)
    if not findings:
        click.echo("(no pathologies)")
        return
    for finding in findings:
        click.echo(f"[{finding.severity}] {finding.kind}: {finding.message}")


@main.group()
def recursion():
    """Inspect VSM-inspired views across the task graph."""


@recursion.command("view")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def recursion_view(task_id, db_flag):
    """Show the five VSM functions at the level rooted at TASK_ID."""
    from . import recursion as recursion_mod

    engine = _task_engine(db_flag)
    try:
        view = recursion_mod.vsm_view(engine, task_id)
    except recursion_mod.LevelNotFoundError as exc:
        raise click.UsageError(str(exc)) from exc
    click.echo(f"level: {view['root']['title']} ({task_id})")
    click.echo(f"S1 units:        {len(view['s1']['unit_ids'])}")
    click.echo(
        f"S2 coordination: {len(view['s2']['dependencies'])} deps, "
        f"{len(view['s2']['leases'])} active leases"
    )
    click.echo(f"S3 ready:        {len(view['s3']['ready'])}")
    click.echo(
        f"S3* audit:       {len(view['s3_audit']['checks'])} checks, "
        f"{len(view['s3_audit']['audit_events'])} audit events"
    )
    click.echo(
        f"S4 intelligence: {len(view['s4']['traces'])} traces, "
        f"{len(view['s4']['lessons'])} lessons"
    )
    click.echo(
        f"S5 policy:       {len(view['s5']['templates'])} templates, "
        f"{len(view['s5']['check_gates'])} check gates"
    )


@recursion.command("run")
@click.argument("level_id")
@click.option("--owner", required=True)
@click.option("--no-claim", is_flag=True)
@click.option("--db", "db_flag", default=None)
def recursion_run(level_id, owner, no_claim, db_flag):
    """Select and optionally claim the next unit under a level root."""
    from . import recursion as recursion_mod

    engine = _task_engine(db_flag)
    try:
        task = recursion_mod.run_level(engine, level_id, owner=owner, claim=not no_claim)
    except (recursion_mod.LevelNotFoundError, recursion_mod.LevelScopeChangedError,
            ValueError) as exc:
        raise click.UsageError(str(exc)) from exc
    if task is None:
        click.echo("no eligible work")
    else:
        click.echo(_format_task(task))


@recursion.command("verify")
@click.option("--db", "db_flag", default=None)
def recursion_verify(db_flag):
    """Check task parent links for cycles and missing parents (not VSM viability)."""
    from . import recursion as recursion_mod

    engine = _task_engine(db_flag)
    report = recursion_mod.verify_hierarchy(engine)
    if not report["valid"]:
        for task_id in report["orphans"]:
            click.echo(f"missing parent: {task_id}", err=True)
        for cycle in report["cycles"]:
            click.echo(f"parent cycle: {', '.join(cycle)}", err=True)
        raise SystemExit(1)
    click.echo("task hierarchy valid (VSM viability not assessed)")


@main.group()
def monitor():
    """Watch repositories and feed their changes into the event log."""


@monitor.command("add")
@click.argument("repo")
@click.option("--db", "db_flag", default=None)
def monitor_add(repo, db_flag):
    """Start watching a repository (owner/name)."""
    from . import monitor as monitor_mod

    engine = _task_engine(db_flag)
    monitor_mod.add_watch(engine, repo, writer=_default_writer())
    click.echo(f"watching {repo}")


@monitor.command("remove")
@click.argument("repo")
@click.option("--db", "db_flag", default=None)
def monitor_remove(repo, db_flag):
    """Stop watching a repository."""
    from . import monitor as monitor_mod

    engine = _task_engine(db_flag)
    if monitor_mod.remove_watch(engine, repo):
        click.echo(f"stopped watching {repo}")
    else:
        click.echo(f"not watching {repo}", err=True)
        raise SystemExit(1)


@monitor.command("list")
@click.option("--db", "db_flag", default=None)
def monitor_list(db_flag):
    """List watched repositories."""
    from . import monitor as monitor_mod

    engine = _task_engine(db_flag)
    watches = monitor_mod.list_watches(engine)
    if not watches:
        click.echo("(no watched repos)")
        return
    for watch in watches:
        click.echo(watch["repo"])


@monitor.command("run")
@click.option("--db", "db_flag", default=None)
def monitor_run(db_flag):
    """Poll every watched repo once and append repo.change events."""
    from . import github_adapter, monitor as monitor_mod

    engine = _task_engine(db_flag)
    total = 0
    for watch in monitor_mod.list_watches(engine):
        source = github_adapter.GitHubPullSource(watch["repo"])
        appended = monitor_mod.poll_repo(engine, source, watch["repo"])
        total += len(appended)
        click.echo(f"{watch['repo']}: {len(appended)} new events")
    if total == 0:
        click.echo("no new changes")


@main.group()
def sync():
    """Sync the local graph with the remote tracker."""


@sync.command("run")
@click.option("--repo", default=None, help="owner/name (default: [github] repo in config).")
@click.option("--db", "db_flag", default=None)
def sync_run(repo, db_flag):
    """Run one full sync pass (ingest new remote records, then per-record sync)."""
    from . import github_adapter, paths, sync as sync_mod

    repo = repo or paths.load_config().get("github", {}).get("repo")
    if not repo:
        raise click.UsageError(
            "no remote configured: set [github] repo in the config file or pass --repo"
        )
    engine = _task_engine(db_flag)
    client = github_adapter.GitHubClient(repo)
    outcomes = sync_mod.sync_all(engine, client)
    for outcome, count in sorted(outcomes.items()):
        click.echo(f"{outcome}: {count}")


@sync.command("status")
@click.option("--db", "db_flag", default=None)
def sync_status(db_flag):
    """Summarize sync_state (offline; no remote calls)."""
    from . import sync as sync_mod

    engine = _task_engine(db_flag)
    rows = sync_mod.all_sync_state(engine)
    if not rows:
        click.echo("(nothing projected)")
        return
    for row in rows:
        click.echo(
            f"{row['record_id']}  remote=#{row['remote_id']}  "
            f"synced_v={row['last_synced_version']}  etag={row['last_remote_etag']}"
        )


@main.group()
def provenance():
    """Inspect captured run provenance (facts only; no quality judgments)."""


@provenance.command("runs")
@click.argument("task_id")
@click.option("--db", "db_flag", default=None)
def provenance_runs(task_id, db_flag):
    """List provenance runs registered for a task."""
    from . import provenance as prov

    engine = _task_engine(db_flag)
    rows = prov.list_runs(engine, task_id)
    if not rows:
        click.echo("(no provenance runs)")
        return
    for row in rows:
        click.echo(f"{row['id']}  agent={row['agent']}  session={row['session_id']}  "
                   f"attempt={row['attempt_id']}  started_at={row['started_at']}")


@provenance.command("manifest")
@click.argument("run_id")
@click.option("--json", "as_json", is_flag=True, help="Emit the schema-versioned JSON manifest.")
@click.option("--db", "db_flag", default=None)
def provenance_manifest(run_id, as_json, db_flag):
    """Show a run's evidence manifest (default-safe: references, no raw content)."""
    import json as _json

    from . import evidence

    engine = _task_engine(db_flag)
    try:
        manifest = evidence.export_manifest(engine, run_id)
    except KeyError as exc:
        raise click.UsageError(str(exc)) from exc
    if as_json:
        click.echo(_json.dumps(manifest, indent=2, sort_keys=True))
    else:
        click.echo(evidence.render_index(manifest))


@main.group()
def config():
    """Inspect VAS configuration."""


@config.command("paths")
@click.option(
    "--db",
    "db_flag",
    default=None,
    help="Database path (overrides VAS_DB and the config file).",
)
def config_paths(db_flag: str | None):
    """Print the resolved platform paths and where the DB path came from."""
    from . import paths

    resolved = paths.resolve(db_flag)
    click.echo(f"config dir: {resolved.config_dir}")
    click.echo(f"data dir:   {resolved.data_dir}")
    click.echo(f"database:   {resolved.db_path} (source: {resolved.source})")


if __name__ == "__main__":
    main()
