---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Installation

## Requirements

- **Python 3.15+** (the Pipfile pins `python_version = "3.15"`).
- **[pipenv](https://pipenv.pypa.io/)** — the project's dependency manager.
- **[just](https://github.com/casey/just)** (optional) — runs the project's
  recipes (`just install`, `just test`, …). Every recipe is a plain shell
  command you can run directly instead.

## Install

From a checkout of the repository:

```console
$ pipenv install --dev        # runtime + dev dependencies, editable package
```

or, with just:

```console
$ just install
```

This installs the `viable-agent-system` package editable, so the console
scripts below are on the pipenv environment's path.

## Verify

```console
$ pipenv run vas --version
viable-agent-system, version 0.1.0
$ pipenv run vas --help
```

Two entry points are installed: `vas` and `viable-agent-system` (identical).

## Running without pipenv activation

Prefer `pipenv run <command>` for one-off commands, or start a shell with
`pipenv shell`. If you run the `vas` script directly (outside pipenv), make
sure the pipenv environment is on your `PATH`.

## Environment file (`.env`)

pipenv loads a `.env` file from the project root automatically on `pipenv
run`/`pipenv shell` (you will see `Loading .env environment variables...`).
Put secrets there — never commit it (`.gitignore` already excludes `/.env`):

```ini
GITHUB_TOKEN=***
```

See {doc}`configuration` for the full list of variables VAS reads.

## Next step

Continue with the {doc}`quickstart`.