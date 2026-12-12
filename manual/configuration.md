---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Configuration

VAS resolves its database path from four sources, highest precedence
first. `vas config paths` prints the resolution and *which source won*.

## Database resolution order

1. **`--db` flag** on any command that accepts it.
2. **`VAS_DB` environment variable.**
3. **`db` in the config file** (`[vas]` section, below).
4. **Platform default** — `~/.local/share/vas/vas.db` on Linux (XDG data
   dir), `~/Library/Application Support/vas/vas.db` on macOS,
   `%LOCALAPPDATA%\vas\vas.db` on Windows (via
   [platformdirs](https://platformdirs.readthedocs.io/)).

## Config file

TOML, at the platform *config* directory (`~/.config/vas/config.toml` on
Linux):

```toml
[vas]
db = "/home/you/.local/share/vas/vas.db"   # optional; overrides the platform default

[github]
repo = "owner/name"                        # default repo for `vas sync run`
```

Both sections are optional. An absent or unreadable config file is treated
as empty — VAS never fails on config.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `VAS_DB` | Database file path (see resolution order above). |
| `VAS_WRITER` | Default lease owner for `task claim` / `task next`. |
| `GITHUB_TOKEN` | Token for the GitHub adapter. |
| `VAS_GITHUB_TOKEN` | Same, but takes precedence over `GITHUB_TOKEN`. |

When no token is set, the adapter falls back to an unauthenticated GitHub
client (60 requests/hour rate limit, and private repos are unreachable).

## The `.env` file

pipenv loads `.env` from the project root automatically on `pipenv run` and
`pipenv shell` (message: `Loading .env environment variables...`). Details
worth knowing:

- Loading uses `override=True` — `.env` values win over already-exported
  variables of the same name.
- Disable with `PIPENV_DONT_LOAD_ENV=1`; point elsewhere with
  `PIPENV_DOTENV_LOCATION=/path/to/.env`.
- Loading happens in *pipenv*, not in VAS: if you run the `vas` script
  outside pipenv, export the variables yourself
  (`set -a; source .env; set +a`).

`.env` is gitignored. Never commit it; `.env.local.example` in the repo is a
tracked, secret-free sample.

## A note on `XDG_DATA_HOME`

Do **not** set `XDG_DATA_HOME` globally to relocate the VAS database —
pipenv stores its virtualenvs under it too, and a stray value can make
`vas` disappear from the environment. Use `--db`, `VAS_DB`, or the config
file instead.