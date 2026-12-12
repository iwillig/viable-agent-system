"""Phase 1.0 foundations tests (issue #39).

Covers: path resolution (no hardcoded paths), engine PRAGMAs, `vas init`,
the release-bound migration runner (fresh install, no-op second startup,
upgrade-from-fixture, fail-closed downgrade guard, app_version recording),
and concurrent starters.
"""

import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from click.testing import CliRunner
from sqlalchemy import create_engine, text

from viable_agent_system import __version__, db, paths
from viable_agent_system.cli import main

PACKAGE_MIGRATIONS = Path(db.MIGRATIONS_DIR)


def _bundled_head() -> str:
    """The head revision of the bundled migration set (never hardcode it)."""
    cfg = Config()
    cfg.set_main_option("script_location", str(PACKAGE_MIGRATIONS))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


@pytest.fixture()
def runner():
    return CliRunner(catch_exceptions=False)


@pytest.fixture()
def xdg(tmp_path, monkeypatch):
    """Point platformdirs at a clean tmp tree (Linux honours XDG vars)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("VAS_DB", raising=False)
    return tmp_path


def _tables(engine):
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        ).all()
    return {row[0] for row in rows}


# --- 1.0.2 paths + config -------------------------------------------------


def test_default_resolution_uses_platform_dirs(xdg):
    resolved = paths.resolve()
    assert resolved.source == "default"
    assert resolved.db_path == xdg / "data" / "vas" / "vas.db"
    assert resolved.config_dir == xdg / "config" / "vas"


def test_env_beats_config_and_default(xdg):
    cfg = xdg / "config" / "vas" / paths.CONFIG_FILENAME
    cfg.parent.mkdir(parents=True)
    cfg.write_text('[vas]\ndb = "/from/config.db"\n')
    resolved = paths.resolve(environ={"VAS_DB": "/from/env.db"})
    assert resolved.source == "env"
    assert resolved.db_path == Path("/from/env.db")


def test_config_file_beats_default(xdg):
    cfg = xdg / "config" / "vas" / paths.CONFIG_FILENAME
    cfg.parent.mkdir(parents=True)
    cfg.write_text('[vas]\ndb = "/from/config.db"\n')
    resolved = paths.resolve(environ={})
    assert resolved.source == "config"
    assert resolved.db_path == Path("/from/config.db")


def test_flag_beats_everything(xdg):
    resolved = paths.resolve("/from/flag.db", environ={"VAS_DB": "/from/env.db"})
    assert resolved.source == "flag"
    assert resolved.db_path == Path("/from/flag.db")


def test_config_paths_command_prints_resolution(runner, xdg):
    result = runner.invoke(main, ["config", "paths"])
    assert result.exit_code == 0
    assert "database:" in result.output
    assert "source: default" in result.output


# --- 1.0.3 engine + init ---------------------------------------------------


def test_engine_sets_pragmas(xdg):
    engine = db.make_engine(xdg / "probe.db")
    with engine.connect() as conn:
        journal = conn.execute(text("PRAGMA journal_mode")).scalar()
        busy = conn.execute(text("PRAGMA busy_timeout")).scalar()
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
    assert journal == "wal"
    assert busy == 5000
    assert fk == 1


def test_engine_retries_wal_setup_after_busy(xdg):
    """A concurrent writer can briefly block the first WAL-mode switch."""
    db_path = xdg / "wal-busy.db"
    blocker = sqlite3.connect(db_path, check_same_thread=False)
    blocker.execute("BEGIN IMMEDIATE")

    def release_lock():
        blocker.rollback()
        blocker.close()

    release = threading.Timer(0.25, release_lock)
    release.start()
    engine = db.make_engine(db_path)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    finally:
        release.join()
        engine.dispose()


def test_init_creates_schema_and_is_idempotent(runner, xdg):
    db_path = xdg / "init.db"
    head = _bundled_head()
    first = runner.invoke(main, ["init", "--db", str(db_path)])
    assert first.exit_code == 0, first.output
    assert f"schema {head}" in first.output

    engine = db.make_engine(db_path)
    assert "vas_meta" in _tables(engine)
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        app_version = conn.execute(
            text("SELECT value FROM vas_meta WHERE key='app_version'")
        ).scalar()
    assert version == head
    assert app_version == __version__

    second = runner.invoke(main, ["init", "--db", str(db_path)])
    assert second.exit_code == 0, second.output
    assert not db_path.with_name(db_path.name + ".bak").exists(), "no-op must not back up"


# --- 1.0.4 migration runner ------------------------------------------------


def _fixture_script_dir(tmp_path: Path) -> Path:
    """A script dir with 0001 only; 0002 is added later to simulate a release."""
    script_dir = tmp_path / "migrations"
    (script_dir / "versions").mkdir(parents=True)
    shutil.copy(PACKAGE_MIGRATIONS / "env.py", script_dir / "env.py")
    shutil.copy(
        PACKAGE_MIGRATIONS / "versions" / "0001_baseline.py",
        script_dir / "versions" / "0001_baseline.py",
    )
    return script_dir


def test_upgrade_from_fixture_path(xdg, tmp_path):
    """Old release DB (0001) upgrades cleanly when the new release arrives."""
    script_dir = _fixture_script_dir(tmp_path)
    db_path = xdg / "upgrade.db"
    engine = db.make_engine(db_path)

    assert db.ensure_migrated(engine, script_dir) == "0001"
    assert "vas_meta" in _tables(engine)

    # Simulate the next release shipping another migration.
    (script_dir / "versions" / "0002_probe.py").write_text(
        "import sqlalchemy as sa\n"
        "from alembic import op\n\n"
        'revision = "0002"\n'
        "down_revision = '0001'\n"
        "branch_labels = None\n"
        "depends_on = None\n\n\n"
        "def upgrade() -> None:\n"
        '    op.create_table("probe", sa.Column("id", sa.Integer, primary_key=True))\n\n\n'
        "def downgrade() -> None:\n"
        '    op.drop_table("probe")\n'
    )

    assert db.ensure_migrated(engine, script_dir) == "0002"
    assert "probe" in _tables(engine)
    assert db_path.with_name(db_path.name + ".bak").exists(), "upgrade must back up first"


def test_downgrade_guard_refuses_unknown_version(xdg, tmp_path):
    """A DB stamped by a newer release fails closed instead of corrupting."""
    script_dir = _fixture_script_dir(tmp_path)
    db_path = xdg / "downgrade.db"
    engine = db.make_engine(db_path)
    db.ensure_migrated(engine, script_dir)

    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num='9999future'"))

    with pytest.raises(db.NewerSchemaError, match="newer release"):
        db.ensure_migrated(engine, script_dir)


# --- 1.0.5 concurrency -----------------------------------------------------


def test_concurrent_startups_both_succeed(xdg):
    """Two processes hitting a fresh DB at once: one migrates, one waits."""
    db_path = xdg / "race.db"
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from viable_agent_system import db\n"
        "engine = db.make_engine(Path(sys.argv[1]))\n"
        "print(db.ensure_migrated(engine))\n"
    )
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(db_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    results = [p.communicate(timeout=60) for p in procs]
    head = _bundled_head()
    for proc, (out, err) in zip(procs, results):
        assert proc.returncode == 0, err
        assert out.strip() == head
