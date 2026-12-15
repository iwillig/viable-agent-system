---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# CLI reference

Every command below was verified against the shipped `--help` output of
version 0.1.0. Global options: `--version`, `--help`. Most commands accept
`--db` to target a specific database file instead of the resolved default
(see {doc}`configuration`).

Task ids are ULIDs (26 characters, e.g. `01M9NHCBTRVKBGEV5082PH01J8`).

## `vas init`

Create the database and run migrations to the latest schema version.

## `vas demo`

Populate a throwaway VSM demo scenario (S1 task with a passing check, an
S2\* lease-conflict record, an S4 reflection) and print the created task id.

## `vas task` — the work queue (S1)

| Subcommand | What it does |
| --- | --- |
| `add` | Add a task (status `todo`). |
| `show TASK_ID` | Show one task with its trace. |
| `list` | List tasks in queue order (priority, then age). |
| `update TASK_ID` | Update task fields (bumps the OCC version). |
| `next` | Print the next ready task; claims it atomically. |
| `claim TASK_ID` | Acquire the lease on a task (moves it to `in_progress`). |
| `release TASK_ID` | Release the lease (owner only). |
| `check TASK_ID` | Run the task's harness check now and record the outcome. |
| `audit TASK_ID` | Run the S3\* acceptance-criteria audit without closing. |
| `complete TASK_ID` | Complete a task — gated on audit + a passing check. |
| `conflicts` | List lease conflicts and records awaiting human review. |
| `dep TASK_ID` | Record that TASK_ID is blocked by a dependency. |

### `vas task add`

```console
$ vas task add --title TEXT [--body TEXT] [--priority N] [--parent TASK_ID]
               [--check CMD] [--check-exit N]
```

- `--priority` defaults to `2` (lower numbers are more urgent; `0` is P0).
- `--parent` makes the new task a sub-issue (recursion: the parent is a
  level root).
- `--check` is a shell command; `--check-exit` the expected exit code
  (default `0`). `vas task complete` runs this check and refuses on failure.

### `vas task list` / `show` / `update`

```console
$ vas task list [--status todo|in_progress|done|...]
$ vas task show TASK_ID
$ vas task update TASK_ID [--title T] [--body B] [--status S]
                          [--priority N] [--check CMD] [--check-exit N]
```

`update` bumps the task's optimistic-concurrency `version`.

### `vas task next` / `claim` / `release`

```console
$ vas task next [--owner NAME] [--no-claim]
$ vas task claim TASK_ID [--owner NAME] [--lease SECONDS] [--steal REASON]
$ vas task release TASK_ID
```

- `next` returns the highest-priority task with no unresolved blockers and
  no live lease; with `--owner` it claims atomically in the same step.
- `claim --lease` sets the TTL (seconds); an expired lease can be stolen.
- `--steal REASON` takes over a *live* lease and records a `lease.stolen`
  event — theft is visible, never silent.
- Default owner: `$VAS_WRITER` or the current user.

### `vas task check` / `audit` / `complete`

```console
$ vas task check TASK_ID     # run the harness check, record the outcome
$ vas task audit TASK_ID     # S3* audit against acceptance criteria
$ vas task complete TASK_ID  # gated: audit + passing check required
```

`complete` fails closed: no recorded passing check run means the task stays
open.

### `vas task dep` / `conflicts`

```console
$ vas task dep TASK_ID --depends-on OTHER_TASK_ID
$ vas task conflicts
```

`dep` records a blocking dependency (S2 coordination). `conflicts` shows
lease collisions and records frozen for human review.

## `vas trace` — the ReAct log (S4)

```console
$ vas trace add TASK_ID --type TYPE --content TEXT [--writer NAME]
$ vas trace list TASK_ID
```

`--type` is one of `thought`, `action`, `observation`, `reflection`,
`decision`. Traces are the task's audit trail; `task show` renders them.

## `vas sync` — remote projection

```console
$ vas sync run [--repo owner/name]   # one full pass: ingest, then per-record
$ vas sync status                    # offline summary of sync_state
```

`sync run` needs a repo: `--repo`, or `[github] repo` in the config file
(see {doc}`configuration`). Ingest is etag-gated and pushes are
version-checked; conflicting records are frozen as `needs_review` rather
than overwritten.

## `vas monitor` — repository watches

```console
$ vas monitor add owner/name    # start watching
$ vas monitor list              # list watched repositories
$ vas monitor remove owner/name # stop watching
$ vas monitor run               # poll every watch once, append repo.change events
```

## `vas pathology` — S2/S4 health

```console
$ vas pathology scan
```

Reports current findings without emitting alerts: **S2 overload** (more
than three units in progress) and **S4 starvation** (recently closed work
with no reflection).

## `vas recursion` — levels of the graph

```console
$ vas recursion view TASK_ID   # the five VSM functions at the level rooted at TASK_ID
$ vas recursion run            # select (optionally claim) the next unit under a level root
$ vas recursion verify         # check parent links for cycles / missing parents
```

## `vas contract`

```console
$ vas contract snapshot
```

Writes a versioned JSON snapshot of the task graph to stdout — the
machine-readable contract other tools (or agents) can consume.

## `vas provenance` — captured run evidence

```console
$ vas provenance runs <task-id>
$ vas provenance manifest <run-id>          # human-readable index
$ vas provenance manifest <run-id> --json   # schema-versioned manifest
```

The manifest joins a run's observed outcome and check results with its
native trace references, model observations, prompt snapshots, observed
skill activations, and artifact metadata. It reports facts and coverage gaps only — no model quality
judgments — and never includes raw session or prompt content (see the
provenance design doc in `docs/`).

## `vas verify`

Verify the event log's hash chain: every event's `prev_hash` links to its
predecessor, proving the log is append-only and untampered.

## `vas config`

```console
$ vas config paths
```

Prints the resolved config dir, data dir, database path, and *which source*
decided the DB path (flag / env / config / platform default).

## `vas tui`

Open the terminal dashboard. Requires a real interactive terminal — see
{doc}`tui`.

## `vas mcp`

Run the MCP server over stdio for agent integration — see {doc}`mcp`.