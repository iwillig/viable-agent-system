---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# MCP server

```console
$ vas mcp
```

Runs the [Model Context Protocol](https://modelcontextprotocol.io/) server
over **stdio**: newline-delimited JSON-RPC 2.0 on stdin/stdout.

## Current state: transport only

The server completes the MCP lifecycle (`initialize`, capability
negotiation) but **registers no tools yet**. It exists so agents can speak
MCP to VAS today, with tool surfaces (task queue, traces, sync) landing in
follow-up work. Do not be surprised when `tools/list` comes back empty.

## Talking to it

Send one JSON-RPC message per line. A minimal session — note that the
server answers nothing until the client confirms initialization with
`notifications/initialized`:

```console
$ printf '%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"demo","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | vas mcp
```

The server identifies itself as `viable-agent-system` with the package
version.

## Wire it into an agent

Any MCP client that supports the stdio transport can spawn VAS directly,
e.g. (illustrative — adapt to your client's config format):

```json
{
  "mcpServers": {
    "vas": {
      "command": "pipenv",
      "args": ["run", "vas", "mcp"],
      "cwd": "/path/to/viable-agent-system"
    }
  }
}
```

The example above is illustrative and unverified against a specific client;
the contract itself is plain MCP over stdio.