"""Schema drift gate for the declarative models (issue #93).

``models.py`` is the single source of truth alembic compares against; the
migration scripts are how the schema gets built. This test proves the two
agree: it migrates a fresh database to the bundled head, then diffs the
reflected database against ``Base.metadata`` with alembic's own comparison
engine (the programmatic equivalent of ``alembic check``). Any model or
migration change that is not mirrored in the other fails here.
"""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from viable_agent_system import db
from viable_agent_system.models import Base

EXPECTED_TABLES = {
    "vas_meta",
    "tasks",
    "task_deps",
    "traces",
    "lessons",
    "facts",
    "events",
    "locks",
    "sync_state",
    "annotations",
    "review_runs",
    "appendix",
    "template_plans",
    "template_steps",
    "monitored_repos",
    "provenance_runs",
    "provenance_models",
    "provenance_model_observations",
    "provenance_artifacts",
    "provenance_observations",
}


def test_models_cover_every_migrated_table():
    """The model set matches the migration set table-for-table."""
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_models_match_migrated_schema(tmp_path):
    """No drift: migrated database and Base.metadata compare clean."""
    engine = db.make_engine(tmp_path / "drift.db")
    db.ensure_migrated(engine)

    with engine.connect() as conn:
        # compare_type mirrors `alembic check`'s default (on since alembic
        # 1.12); compare_metadata reads its options from the context opts.
        context = MigrationContext.configure(
            conn,
            opts={"target_metadata": Base.metadata, "compare_type": True},
        )
        diffs = compare_metadata(context, Base.metadata)

    assert diffs == [], f"model/migration drift detected:\n{diffs!r}"