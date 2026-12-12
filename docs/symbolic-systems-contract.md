---
agent: pi (gpt-6.1-terra)
created: 2026-12-12
human_reviewed: false
---

# symbolic-systems consumption contract

VAS owns its task graph and its database schema. This contract gives an
external consumer, including symbolic-systems, a read-only JSON projection;
it does **not** claim symbolic-systems already consumes it. No shared SQLite
schema, MCP tools, write operations, incremental feed or remote sync are part
of this contract.

## Invocation

Run `vas contract snapshot --db PATH`. The database path follows VAS's usual
resolution order if `--db` is omitted. On success stdout contains one UTF-8
JSON object followed by a newline and the process exits 0. Errors result in a
nonzero exit; consumers must not treat partial stdout as a snapshot. Startup
may create the database and run bundled migrations, so snapshot extraction is
read-only with respect to task data but not necessarily the database file.

## Version 1

The object contains `contract_version`, the integer `1`, and `tasks`, an array
ordered by ascending task ID. Each task is an object with exactly these fields:

| Field | JSON type | Meaning |
| --- | --- | --- |
| `id` | string | VAS task ID, stable within the database |
| `parent_id` | string or null | Parent task ID; null for a root |
| `title` | string | Task title |
| `status` | string | `todo`, `in_progress`, `blocked`, `needs_review`, or `done` |
| `priority` | integer | Lower values have higher priority |
| `version` | integer | Task's local optimistic-concurrency version |

The snapshot includes every task currently in the database. One SQL query
provides a consistent view of these fields; it does not freeze other VAS data.
An empty graph returns an empty `tasks` array. The projection excludes task
bodies, traces, lessons, facts, commands, leases and event payloads. Titles
may still contain sensitive information; do not share the snapshot with an
untrusted consumer. No redaction is performed.

Consumers must check `contract_version` and reject unsupported versions.
Version 1 fields and their meanings will not be removed or changed without a
version increment; consumers should ignore unknown additional fields. IDs are
local to a VAS database, not globally guaranteed identifiers across restored
or copied databases. Consumers must not use `version` as an event cursor.

## Verification and scope

`tests/test_contract.py` exercises the CLI in a separate process against a
temporary database, checking version, field types, hierarchy, ordering and
omission of private data. This validates the producer contract only; an
end-to-end symbolic-systems integration requires a consumer and its own tests.
