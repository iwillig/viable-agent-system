---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Troubleshooting

## `vas tui` seems to hang (or exits immediately)

- **Hangs forever**: you are running an older version, or something is
  feeding stdin without a TTY. Current versions refuse to start without an
  interactive terminal (`Error: tui requires an interactive terminal`,
  exit code 2). Run `vas tui` in a real terminal.
- **Exits immediately in a script/agent**: that is the same guard doing
  its job — drive the graph through the CLI or MCP instead.

## `database schema version N is unknown to vas` (NewerSchemaError)

Your database was written by a **newer** VAS release. VAS fails closed on
downgrades rather than risking corruption: upgrade VAS (`pipenv install
--dev` / `git pull && pipenv install`) instead of pointing an old version
at a new database.

## `database is locked` at startup

Startup retries a busy database for up to ~5 seconds (WAL mode). If it
persists, another process holds the database — find it
(`fuser ~/.local/share/vas/vas.db` or `lsof`) and let it finish. Do not
delete the database to "fix" this; the event log is append-only and
valuable.

## `vas sync run` says "no remote configured"

Pass `--repo owner/name`, or set the default once in the config file:

```toml
[github]
repo = "owner/name"
```

(See {doc}`configuration`.)

## GitHub calls fail or are rate-limited

- No token set → the adapter is unauthenticated (60 requests/hour, private
  repos unreachable). Set `GITHUB_TOKEN` (or `VAS_GITHUB_TOKEN`, which
  wins) in `.env` and run through `pipenv run`, or export it manually.
- pipenv only auto-loads `.env` for `pipenv run`/`pipenv shell`. Outside
  pipenv: `set -a; source .env; set +a`.
- Verify the token directly:
  `curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $GITHUB_TOKEN" https://api.github.com/user`
  — expect `200`.

## `vas` command not found after messing with `XDG_DATA_HOME`

pipenv keeps its virtualenvs under `XDG_DATA_HOME`. If you set it globally
to relocate the VAS database, pipenv's venv moved with it and `vas`
disappears from the environment. Unset it, reinstall
(`pipenv sync --dev`), and relocate the database with `--db`/`VAS_DB`/config
instead.

## You cannot UPDATE/DELETE rows in `events`

By design. The event table is append-only at the trigger level so the hash
chain stays tamper-evident. Corrections are new events, never edits — that
is the S4 memory working as intended.

## Where is my data?

```console
$ vas config paths
```

prints the config dir, data dir, database path, and which source decided
the database path.