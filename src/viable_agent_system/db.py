"""Engine bootstrap and the release-bound migration runner (issue #39).

Design (see Phase 1.0 in docs/implementation-plan.md):

- One SQLAlchemy engine factory; connections get ``journal_mode=WAL``,
  ``busy_timeout=5000``, ``foreign_keys=ON`` so the CLI, TUI, and agent
  processes can share the database.
- The alembic migration set ships inside the installed package. On first DB
  access the runner compares the database's alembic version against the
  bundled head and upgrades when behind (lazy migrate-on-first-access, the
  atuin-desktop pattern). A no-drift startup is a no-op.
- **Fail-closed downgrade guard:** a database whose version is unknown to
  the bundled script directory (i.e. written by a *newer* release) is
  refused rather than risked.
- Before any real migration the database file is backed up; afterwards
  ``PRAGMA integrity_check`` and ``foreign_key_check`` must pass.
- Every migrating release records its ``app_version`` in ``vas_meta`` —
  the release<->schema link.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing, nullcontext
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from filelock import FileLock, Timeout
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from . import __version__

#: Bundled migration directory (ships inside the wheel as package data).
MIGRATIONS_DIR = Path(__file__).parent / "migrations"

#: Table recording the release that last migrated the database.
META_TABLE = "vas_meta"

# Alembic's context/op proxies are process-global, even for different DBs.
_migration_thread_lock = threading.Lock()
_MIGRATION_LOCK_TIMEOUT = 60


class InconsistentSchemaError(RuntimeError):
    """The schema is ahead of its revision stamp; automatic repair is unsafe."""


class NewerSchemaError(RuntimeError):
    """The database schema is newer than this release understands.

    Raised fail-closed: the user downgraded the package, so opening the
    database could corrupt it. The fix is to upgrade VAS.
    """


def make_engine(db_path: Path | str) -> Engine:
    """Create the VAS engine with the platform PRAGMAs set on connect."""
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_conn, _record):  # pragma: no cover - exercised via DB
        cur = dbapi_conn.cursor()
        try:
            # WAL mode can race when processes open a fresh database together.
            # Retry only SQLite lock errors, with a five-second total bound.
            cur.execute("PRAGMA busy_timeout=0")
            deadline = time.monotonic() + 5.0
            while True:
                try:
                    cur.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError as exc:
                    error_code = getattr(exc, "sqlite_errorcode", None)
                    is_lock = error_code is not None and (error_code & 0xFF) in (
                        sqlite3.SQLITE_BUSY,
                        sqlite3.SQLITE_LOCKED,
                    )
                    remaining = deadline - time.monotonic()
                    if not is_lock or remaining <= 0:
                        raise
                    time.sleep(min(0.01, remaining))

            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA foreign_keys=ON")
        finally:
            cur.close()

    return engine


def _alembic_config(db_url: str, script_dir: Path) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(script_dir))
    cfg.attributes["db_url"] = db_url
    return cfg


def _db_version(conn) -> str | None:
    """Current alembic version stamped in the database, if any."""
    has_table = conn.execute(
        text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'")
    ).first()
    if has_table is None:
        return None
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _known_revisions(script: ScriptDirectory) -> set[str]:
    return {rev.revision for rev in script.walk_revisions()}


def _record_app_version(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"CREATE TABLE IF NOT EXISTS {META_TABLE} (key TEXT PRIMARY KEY, value TEXT NOT NULL)"))
        conn.execute(
            text(
                f"INSERT INTO {META_TABLE}(key, value) VALUES('app_version', :v) "
                f"ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            ),
            {"v": __version__},
        )


def _integrity_checks(engine: Engine) -> None:
    with engine.connect() as conn:
        result = conn.execute(text("PRAGMA integrity_check")).scalar()
        if result != "ok":
            raise RuntimeError(f"post-migration integrity_check failed: {result}")
        violations = conn.execute(text("PRAGMA foreign_key_check")).all()
        if violations:
            raise RuntimeError(f"post-migration foreign_key_check found: {violations}")


def ensure_migrated(engine: Engine, script_dir: Path | None = None) -> str:
    """Bring the database to the bundled schema head. Idempotent.

    Returns the resulting schema version. Raises :class:`NewerSchemaError`
    if the database was written by a newer release (fail-closed downgrade
    guard).
    """
    db_file = (
        Path(engine.url.database).resolve()
        if engine.url.database and engine.url.database != ":memory:"
        else None
    )
    # Resolve aliases to one persistent sidecar. Never unlink it: deleting a
    # lock file while waiters hold it can create two independent lock owners.
    file_lock = (
        FileLock(str(db_file) + ".migrate.lock", timeout=_MIGRATION_LOCK_TIMEOUT)
        if db_file is not None else nullcontext()
    )
    if not _migration_thread_lock.acquire(timeout=_MIGRATION_LOCK_TIMEOUT):
        raise RuntimeError("Timed out waiting for another migration in this process; retry later.")
    try:
        try:
            with file_lock:
                return _ensure_migrated_locked(engine, script_dir or MIGRATIONS_DIR, db_file)
        except Timeout as exc:
            raise RuntimeError(
                f"Timed out waiting for migration lock for {db_file}; "
                "another VAS process may be migrating. Retry later; do not delete the lock file."
            ) from exc
    finally:
        _migration_thread_lock.release()


def _inconsistent_schema(db_file: Path | None, current: str | None) -> InconsistentSchemaError:
    return InconsistentSchemaError(
        f"Inconsistent schema in {db_file}: recorded revision {current!r} does not match "
        "existing schema objects. Stop VAS writers and preserve the database and its "
        "-wal/-shm files; restore a known-good pre-migration backup to a separate path "
        "and run vas init --db PATH on that copy, or request manual schema recovery "
        "if no valid backup exists. Do not blindly stamp head or delete tables."
    )


def _backup_database(db_file: Path) -> None:
    backup = db_file.with_name(db_file.name + ".bak")
    if backup.exists():
        backup = db_file.with_name(db_file.name + f".{time.time_ns()}.bak")
    # Backups may contain authorized provenance snapshots: reserve a private
    # file without overwriting an earlier recovery snapshot.
    backup.touch(mode=0o600, exist_ok=False)
    # Copy a consistent SQLite snapshot, including committed WAL pages.
    with closing(sqlite3.connect(db_file.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(backup)) as target:
            source.backup(target)


def _ensure_migrated_locked(engine: Engine, script_dir: Path, db_file: Path | None) -> str:
    cfg = _alembic_config(str(engine.url), script_dir)
    script = ScriptDirectory.from_config(cfg)
    head = script.get_current_head()
    if head is None:  # pragma: no cover - bundled scripts always have a head
        raise RuntimeError("bundled migration script directory has no head revision")
    known = _known_revisions(script)

    with engine.connect() as conn:
        current = _db_version(conn)
        has_schema = conn.execute(text(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name != 'alembic_version' AND name NOT GLOB 'sqlite_*' LIMIT 1"
        )).first() is not None

    if current is not None and current not in known:
        raise NewerSchemaError(
            f"database schema version {current!r} is unknown to vas {__version__}; "
            f"it was written by a newer release. Upgrade vas instead of downgrading."
        )

    if current == head:
        return head  # no drift: no-op

    if current is None and has_schema:
        raise _inconsistent_schema(db_file, current)

    if has_schema and db_file is not None:
        _backup_database(db_file)

    # All cooperating migrators hold the same lock, so retrying DDL errors
    # cannot resolve a race. Refuse conflicting partial schemas explicitly.
    try:
        command.upgrade(cfg, "head")
    except OperationalError as exc:
        if isinstance(exc.orig, sqlite3.OperationalError) and (
            "already exists" in str(exc.orig) or "duplicate column name" in str(exc.orig)
        ):
            raise _inconsistent_schema(db_file, current) from exc
        raise

    _record_app_version(engine)
    _integrity_checks(engine)
    return head
