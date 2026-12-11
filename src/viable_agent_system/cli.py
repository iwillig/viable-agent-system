"""Command-line interface for viable-agent-system."""

import click

from . import __version__


@click.group()
@click.version_option(__version__, prog_name="viable-agent-system")
def main():
    """Coordinate your coding agents with the Viable System Model."""


@main.command()
def mcp():
    """Expose the MCP server over stdio."""
    from .mcp_server import main as serve

    serve()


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
