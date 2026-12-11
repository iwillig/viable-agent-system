---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# ty Research

Research into ty, the type checker from Astral (the uv and Ruff team),
and the plan for adopting it. Based on the ty documentation
(docs.astral.sh/ty, December 2026) plus empirical runs against this
repository.

## What ty is

ty is a Python type checker and language server written in Rust,
backed by Astral, the creators of uv and Ruff. Highlights from the
docs:

- 10x-100x faster than mypy and Pyright.
- Configurable rule levels (`ignore` / `warn` / `error`, per rule or
  `all`), per-file overrides, and suppression comments.
- Designed for adoption into partially typed code: redeclarations and
  partial annotations are first-class, so a checker can land before
  the code is fully annotated.
- A language server with incremental analysis, plus editor
  integrations (VS Code, PyCharm, Neovim).
- `ty check` checks all Python files in the working directory or
  project by default.

## Empirical spike on this repository

Two runs, same code, different environments:

| Environment | Result |
| --- | --- |
| System Python 3.15 (no pytest/hypothesis installed) | 4 diagnostics: `import-not-found` for `pytest` and `hypothesis` in `tests/` |
| The pipenv virtualenv (`VIRTUAL_ENV` set) | **All checks passed** — whole repo and `src` alone |

The difference is environment discovery. ty resolves third-party
imports from a Python environment it finds in this order: an activated
environment (`VIRTUAL_ENV`), a Conda or Pixi environment, a `.venv`
directory in the project root, then `python3`/`python` on `PATH`. This
repo's environment is a pipenv virtualenv, which is none of those, so
a bare `ty check` cannot see pytest or hypothesis and reports them as
missing.

Verified fix: `pipenv run` sets `VIRTUAL_ENV` to the project
virtualenv, so `pipenv run ty check` resolves every import and passes
cleanly. The adoption plan therefore runs ty through pipenv rather
than pointing `[tool.ty.environment] python` at a machine-specific
path.

## Configuration surface (pyproject.toml `[tool.ty]`)

- `rules`: severity per rule name or `all`; `ignore` / `warn` /
  `error`. By default ty exits 1 on any warning or error;
  `terminal.error-on-warning = false` downgrades that.
- `analysis`: `allowed-unresolved-imports` (glob patterns to suppress
  import diagnostics), `replace-imports-with-any`,
  `return-type-inference` (`"never"` by default),
  `respect-type-ignore-comments` (default true; `ty: ignore` comments
  work either way).
- `environment`: `python` (environment path), `python-version`
  (defaults to the minimum of `project.requires-python`, so this repo
  gets 3.12 automatically), `root`, `extra-paths`.
- `overrides`: per-glob rule configuration, e.g. relaxing rules under
  `tests/**`.
- `src`: `include` / `exclude` with gitignore-like patterns.
- `terminal`: `output-format` including `github` (CI annotations) and
  `concise`; `error-on-warning`.
- `baseline`: a JSON file recording existing diagnostics so new code
  is checked against a clean slate (`ty check --update-baseline`).
  In preview; not needed here because the repo is already clean.

## Adoption posture for this repo

The spike says the code is already type-clean under ty's default
rules, so adoption can be blocking from day one with no baseline and
no warn-phase: add the tool, the recipe, and the CI step, and ratchet
individual rules later if a future change makes a default rule noisy
(`rules.<name> = "warn"` plus `terminal.error-on-warning = false` is
the gradual path, but it is not needed yet).

ty is under active development and its docs are dated; pin nothing to
unreleased behaviour and revisit the config surface at the next
release. Official type-checking support starts at Python 3.10; this
repo's `requires-python = ">=3.12"` is inside the supported range.

## Sources

- ty documentation: <https://docs.astral.sh/ty/> and the configuration
  reference <https://docs.astral.sh/ty/reference/configuration/>
  (retrieved December 2026).
- Empirical: `ty check` against this repository in two environments,
  and `pipenv run` VIRTUAL_ENV verification.
