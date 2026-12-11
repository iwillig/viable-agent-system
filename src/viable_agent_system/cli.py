"""Command-line interface for viable-agent-system."""

import click

from . import __version__


@click.group()
@click.version_option(__version__, prog_name="viable-agent-system")
def main():
    """Coordinate your coding agents with the Viable System Model."""


@main.command()
def mcp():
    """Expose the MCP server over stdio (planned, not implemented)."""
    click.echo("The MCP server is planned but not implemented yet.")


if __name__ == "__main__":
    main()
