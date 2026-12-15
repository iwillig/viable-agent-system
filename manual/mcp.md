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

## Tools

The server exposes fourteen tools. Read tools mirror what the TUI and CLI
show; write tools stamp `writer = "mcp"` into the event log unless the
caller overrides it, so agent-authored changes stay attributable.

### Read tools

| Tool | Arguments | Returns |
| --- | --- | --- |
| `vas_task_list` | `status?`, `limit?` | the task queue, optionally filtered |
| `vas_task_get` | `task_id` | one task |
| `vas_events_tail` | `limit` (default 10) | newest events from the hash-chained log |
| `vas_alerts` | — | active pathology findings (S2 overload, S4 starvation) |
| `vas_health` | `level_id?` | VSM health gauges for a recursion level |
| `vas_schema` | — | every table reflected from the live database, with row counts |
| `vas_lessons` | `active_only` (default true) | recorded lessons with confidence scores |
| `vas_provenance_manifest` | `run_id` | schema-versioned evidence manifest for a provenance run (references and facts only; no raw content) |

### Write tools

| Tool | Arguments | Notes |
| --- | --- | --- |
| `vas_task_add` | `title`, `body?`, `priority?`, `parent_id?`, `writer?` | creates a task (`todo`) |
| `vas_task_update` | `task_id` plus any of `title`, `body`, `status`, `priority`, `writer?` | at least one field required |
| `vas_task_claim` | `task_id`, `owner` | takes the lease, moves to `in_progress` |
| `vas_task_release` | `task_id`, `owner` | releases a lease held by `owner` |
| `vas_task_complete` | `task_id`, `writer?` | gated on a recorded passing check |
| `vas_trace_add` | `task_id`, `trace_type`, `content` | ReAct/Reflexion trace entry |

Sync is deliberately not exposed: the GitHub token used by `vas sync` is
read-only, and pushing the local graph to a remote tracker is a human
decision (see the configuration page).

### Failure behaviour

Bad arguments, unknown tasks, lease conflicts with a live holder, and
failing check gates come back as MCP **tool errors** (`isError` results
with a message), not crashes. stdout carries only JSON-RPC; diagnostics
belong on stderr or in the event log.

## Talking to it

Send one JSON-RPC message per line. A minimal session — note that the
server answers nothing until the client confirms initialization with
`notifications/initialized`:

```console
$ printf '%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"demo","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"vas_task_list","arguments":{}}}' \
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
the contract itself is plain MCP over stdio. The child inherits `VAS_DB` from its environment, so point clients at
the database you want them to see.