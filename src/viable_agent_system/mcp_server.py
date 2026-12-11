"""Minimal MCP server over stdio.

Speaks newline-delimited JSON-RPC on stdin/stdout, as the MCP stdio
transport requires (see docs/hypothesis-research.md). No tools are
registered yet; this module provides the transport and lifecycle.
"""

import anyio
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import __version__

server = Server("viable-agent-system", version=__version__)


async def serve():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main():
    anyio.run(serve)
