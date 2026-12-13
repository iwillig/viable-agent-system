"""Issue #131: serialize migration and refuse partial schemas safely."""

import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
import pytest
from filelock import FileLock
from sqlalchemy import text

from viable_agent_system import db


def _slow_migrations(tmp_path):
    """Log entry to upgrade(), not just success after the retry loop."""
    scripts = tmp_path / "migrations"
    (scripts / "versions").mkdir(parents=True)
    (scripts / "env.py").write_text(db.MIGRATIONS_DIR.joinpath("env.py").read_text())
    attempts = tmp_path / "attempts"
    (scripts / "versions" / "0001_probe.py").write_text(
        "import time\nfrom pathlib import Path\nfrom alembic import op\n"
        "import sqlalchemy as sa\n"
        "revision = '0001'\ndown_revision = None\n"
        "branch_labels = depends_on = None\n"
        "def upgrade():\n"
        f"    with Path({str(attempts)!r}).open('a') as f:\n"
        "        f.write('entered\\n')\n"
        "    time.sleep(0.5)\n"
        "    op.create_table('probe', sa.Column('id', sa.Integer, primary_key=True))\n"
        "def downgrade():\n    op.drop_table('probe')\n"
    )
    return scripts, attempts


@pytest.mark.parametrize("upgrade", [False, True])
def test_subprocesses_serialize_before_entering_upgrade(tmp_path, upgrade):
    scripts, attempts = _slow_migrations(tmp_path)
    path = tmp_path / "race.db"
    head = "0001"
    if upgrade:
        engine = db.make_engine(path)
        assert db.ensure_migrated(engine, scripts) == "0001"
        engine.dispose()
        baseline = scripts / "versions" / "0001_probe.py"
        (scripts / "versions" / "0002_next.py").write_text(
            baseline.read_text().replace("revision = '0001'", "revision = '0002'")
            .replace("down_revision = None", "down_revision = '0001'")
            .replace("'probe'", "'probe_next'")
        )
        attempts.write_text("")
        head = "0002"
    code = (
        "import sys\nfrom pathlib import Path\nfrom viable_agent_system import db\n"
        "print('ready', flush=True)\nsys.stdin.readline()\n"
        "engine = db.make_engine(sys.argv[1])\n"
        "print(db.ensure_migrated(engine, Path(sys.argv[2])))\n"
    )
    procs = [subprocess.Popen(
        [sys.executable, "-c", code, str(path), str(scripts)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    ) for _ in range(2)]
    try:
        for proc in procs:
            assert proc.stdout is not None
            assert proc.stdout.readline().strip() == "ready"
        for proc in procs:
            assert proc.stdin is not None
            proc.stdin.write("go\n")
            proc.stdin.flush()
        for proc in procs:
            out, err = proc.communicate(timeout=30)
            assert proc.returncode == 0, err
            assert out.strip() == head
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    assert attempts.read_text().splitlines() == ["entered"]
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == (head,)


@pytest.mark.parametrize("same_database", [False, True])
def test_threads_serialize_alembic_even_for_different_databases(tmp_path, same_database):
    scripts, attempts = _slow_migrations(tmp_path)

    def migrate(i):
        index = 0 if same_database else i
        engine = db.make_engine(tmp_path / f"thread-{index}.db")
        try:
            return db.ensure_migrated(engine, scripts)
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(migrate, range(2))) == ["0001", "0001"]
    count = 1 if same_database else 2
    assert attempts.read_text().splitlines() == ["entered"] * count
    for i in range(count):
        with sqlite3.connect(tmp_path / f"thread-{i}.db") as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
            assert conn.execute("SELECT count(*) FROM probe").fetchone() == (0,)


@pytest.mark.parametrize("stamp", [None, "0001", "0002"])
def test_partial_schema_refused_with_recovery_guidance(tmp_path, stamp):
    path = tmp_path / "partial.db"
    engine = db.make_engine(path)
    head = db.ensure_migrated(engine)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO vas_meta VALUES ('sentinel', 'preserve me')"))
        if stamp is None:
            conn.execute(text("DELETE FROM alembic_version"))
        else:
            conn.execute(text("UPDATE alembic_version SET version_num=:v"), {"v": stamp})
    for _ in range(2):
        with pytest.raises(db.InconsistentSchemaError, match="(?i)inconsistent schema.*restore"):
            db.ensure_migrated(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT value FROM vas_meta WHERE key='sentinel'")).scalar() == "preserve me"
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == stamp
    # A failed migration must release both locks so another database works.
    other = db.make_engine(tmp_path / "other.db")
    assert db.ensure_migrated(other) == head
    other.dispose()
    engine.dispose()


def test_upgrade_backup_contains_committed_wal_data(tmp_path):
    scripts, _attempts = _slow_migrations(tmp_path)
    path = tmp_path / "backup.db"
    engine = db.make_engine(path)
    assert db.ensure_migrated(engine, scripts) == "0001"
    with engine.begin() as conn:
        conn.execute(text("PRAGMA wal_autocheckpoint=0"))
        conn.execute(text("INSERT INTO probe VALUES (42)"))
    prior_backup = path.with_name(path.name + ".bak")
    prior_backup.write_bytes(b"existing recovery copy")
    # The open pooled connection keeps committed pages in the WAL.
    (scripts / "versions" / "0002_next.py").write_text(
        "from alembic import op\nimport sqlalchemy as sa\n"
        "revision = '0002'\ndown_revision = '0001'\n"
        "branch_labels = depends_on = None\n"
        "def upgrade():\n    op.add_column('probe', sa.Column('note', sa.Text))\n"
        "def downgrade():\n    op.drop_column('probe', 'note')\n"
    )
    assert db.ensure_migrated(engine, scripts) == "0002"
    assert prior_backup.read_bytes() == b"existing recovery copy"
    snapshots = list(tmp_path.glob("backup.db.*.bak"))
    assert len(snapshots) == 1
    with sqlite3.connect(snapshots[0]) as conn:
        assert conn.execute("SELECT id FROM probe").fetchall() == [(42,)]
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0001",)
    engine.dispose()


def test_lock_timeout_is_actionable_and_releases_thread_lock(tmp_path, monkeypatch):
    path = tmp_path / "blocked.db"
    engine = db.make_engine(path)
    monkeypatch.setattr(db, "_MIGRATION_LOCK_TIMEOUT", 0.05)
    with FileLock(str(path) + ".migrate.lock"):
        with pytest.raises(RuntimeError, match="Timed out.*do not delete"):
            db.ensure_migrated(engine)
    assert db.ensure_migrated(engine)
    engine.dispose()


def test_unexpected_migration_error_releases_locks(tmp_path, monkeypatch):
    engine = db.make_engine(tmp_path / "failed.db")

    def fail(*args, **kwargs):
        raise RuntimeError("migration implementation failure")

    with monkeypatch.context() as patch:
        patch.setattr(db.command, "upgrade", fail)
        with pytest.raises(RuntimeError, match="migration implementation failure"):
            db.ensure_migrated(engine)
    assert db.ensure_migrated(engine)
    engine.dispose()
