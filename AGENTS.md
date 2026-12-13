---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# AGENTS.md

Guidance for coding agents working in this repository.

## Documentation authorship

Every Markdown document written or substantially rewritten by an agent
must open with YAML front matter declaring authorship:

```yaml
---
agent: pi (<model name>)
created: YYYY-MM-DD
human_reviewed: false
---
```

Set `human_reviewed: true` once a human has reviewed the document.

## Repository layout

- `readme.md` — entry point: overview, install, and usage only.
- `CHANGELOG.md` — notable changes, newest first (see "Change log and
  development notes" below).
- `DEVELOPMENT_NOTES.md` — the high-level record of how we're approaching the
  project: a project summary plus a dated idea/decision log (see below).
- `docs/` — long-form documentation, managed like
  [symbolic-systems](../symbolic-systems/docs/):
  - `docs/metadata.yml` — pandoc metadata; the `sections` list defines
    the document order and which files are built.
  - `docs/*.md` — one topic per file (design, technical architecture,
    configuration).
  - `docs/diagrams/*.plantuml` — PlantUML sources embedded with
    `!include` fenced blocks.
  - `docs/templates/template.html` — pandoc HTML template (shared with
    symbolic-systems).
  - `docs/build/` — generated output; never edit, removed by `just clean`.
- `manual/` — the user-facing manual, a standalone Sphinx project authored
  in MyST Markdown (`manual/conf.py`, one page per topic). Built with
  `just manual` into `manual/build/html/` (gitignored). `docs/` stays
  authoritative for design; the manual links into it.

## Work tracking: GitHub issues

All implementation work on this repo is tracked as GitHub issues on
`iwillig/viable-agent-system` (use `gh`). The issue graph is the
authoritative state — do not keep a parallel local task list. Note
that the SQLite planning feature described in
[docs/planning.md](docs/planning.md) is the *product design*, not this
repo's tracker; this section is how the repo's own work is coordinated.

### An issue is a task with its plan in the body

Every implementation issue carries a detailed implementation plan:
context, approach, ordered steps, acceptance criteria (see the
`Implementation plan` issue template). An agent must be able to pick
the issue up cold and execute the plan without re-deriving it. Break
sizable or independently verifiable steps into sub-issues; express
dependencies with the `blocked` label and a comment naming the
blocking issue.

### The VSM mapping (from docs/vsm-research.md and docs/planning.md)

The issue workflow instantiates the Viable System Model:

| VSM system | In the issue workflow |
| --- | --- |
| S5 — policy and identity | Issue templates define acceptable kinds of work; acceptance criteria are the policy |
| S1 — doing the work | The agent implements one issue at a time (branch → PR → close) |
| S2 — coordination | Sub-issues decompose tasks; sub-issue state is the coordination state |
| S3 — control and optimization | Priority labels (`priority:p0/p1/p2`); "next" = highest-priority open issue with no unresolved blockers |
| S3\* — audit | Before closing, check the diff against the acceptance criteria |
| S4 — intelligence and adaptation | ReAct traces and Reflexion lessons as issue comments (below) |

Recursion is homomorphic, not decorative: the same five functions must
be visible *inside one issue* (plan → execute → track sub-steps →
audit → reflect) as *across the issue graph*.

### Traces and lessons (ReAct / Reflexion)

- While working, post typed comments: `[thought]`, `[action]`,
  `[observation]`.
- On completion, post a `[reflection]` comment: what worked, what
  failed, and why.
- Extract durable lessons as separate issues labeled `lesson`, with a
  confidence score in the body (start 0.5; `validate` +0.1,
  `invalidate` −0.1). Search `label:lesson` before starting similar
  work, and update the score when a lesson is applied or fails.
- Plan-scoped knowledge (facts) stays in the issue's Context section;
  promote a fact to a `lesson` issue only when it proves reusable.
- Never close an issue without a `[reflection]` comment.

### Variety limits and pathologies (check before starting new work)

- **S2 overload**: more than three issues in progress — finish or park
  one before starting another.
- **S4 starvation**: a recently closed issue with no `[reflection]`
  comment — write it before new work.
- Keep the plan in the issue, not in the agent's head: requisite
  variety says absorbing capacity is bounded, so the issue body must
  carry the detail.

## Work workflow

Every change lands on `main` through **branch → PR → close**, with no
direct pushes to `main` — this includes docs-only changes and small
fixes. `main` has no branch protection, so this process is the only
guard; a change that skips it is a process violation even when the
content is fine.
- **Branch**: one branch per issue, named `issue-<number>-<slug>`
  (e.g. `issue-16-sync-leases`).
- **PR**: opens against the issue it implements and says `Closes #<n>`;
  the PR body summarises the diff and how each acceptance criterion is
  met. A docs change that only records a decision may reference the
  decision issue without closing it.
- **Before merging**: run the checks the change touches (`just test`
  and `just typecheck` for code, `just html` for docs), then audit the
  diff against the issue's acceptance criteria (S3*).
- **Close**: merge, then post the `[reflection]` comment (see Traces
  and lessons above) and close the issue.

## Change log and development notes

Two root-level artifacts track the project's direction over time. Maintain
both in the same branch → PR as the change they describe.

- `CHANGELOG.md` tracks notable changes by the date they landed, newest date
  first, using ISO 8601 `YYYY-MM-DD` headings under `## [Unreleased]` until a
  version cuts. Preserve those dates when moving entries under a version
  heading; record the release date on that heading. Group each date's entries
  Added / Changed / Deprecated / Removed / Fixed / Security. Add an entry
  whenever a change lands that a user or a future agent would want to know about.
- `DEVELOPMENT_NOTES.md` is the high-level record of how we're approaching the
  project: a project summary plus a dated **idea log**. When the maintainer
  explicitly asks for a summary of an idea or decision to be captured, add it
  here; also add an entry on your own when a significant idea, decision, or
  pivot lands, so the reasoning survives across sessions. Keep entries dated,
  concise, and about the *why*, not the diff (the diff lives in the changelog
  and the issues).

These are the repo's own S4 / S5 memory: the changelog is the audit trail, the
development notes are the institutional memory that keeps a fresh agent from
re-deriving settled direction. Refresh the DEVELOPMENT_NOTES.md project
summary when the project's state changes materially.

## Documentation workflow

```sh
just install   # pipenv install (pandoc filters)
just lint      # plantuml --check-syntax on docs/diagrams/*.plantuml
just html      # build docs/build/index.html
just pdf       # build docs/build/index.pdf (requires XeLaTeX)
just serve     # serve docs/build at http://localhost:4000/
just manual    # build the Sphinx user manual (manual/build/html/)
just clean     # remove generated output
```

After adding or reordering documentation, update `sections` in
`docs/metadata.yml`; the Justfile derives the build inputs from it.
Verify changes with a real render (`just html`), not just `just lint`.

## Tests

`just test` runs pytest through the pipenv environment (the Pipfile
installs this package editable, so tests import the real console code).
`just typecheck` runs ty through the same environment — ty cannot
discover a pipenv venv on its own, so it must go through `pipenv run`.
CI (`.github/workflows/test.yml`) runs both recipes on push and pull
requests. Click-testing conventions are documented in
[docs/click-testing-research.md](docs/click-testing-research.md) and
ty's in [docs/ty-research.md](docs/ty-research.md).

## PlantUML salt (`@startsalt`) quirks

The TUI wireframe in `docs/diagrams/tui-layout.plantuml` uses salt
syntax. The local PlantUML parser has sharp edges — verified against
`/usr/bin/plantuml` (JPackage):

1. **Tabs must be multi-line.** This crashes with
   `StringIndexOutOfBoundsException` in `ElementFactoryDroplist`:

   ```
   {-
    [<b>Dashboard</b>|Repos|Issues]
   -}
   ```

   not `{- [<b>Dashboard</b>|Repos] -}` on one line.

2. **Never place a lone `^` spacer after two `^ button ^` lines.** It
   crashes the parser. Use `.` as the spacer instead.

3. **Nested tables inside `{|` grid cells only work as the first
   element of their parent.** A `{|/N` table (or a plain `{|` grid) in
   any other cell position crashes rendering. The wireframe works
   around this by ordering columns so each nested table leads its cell
   (e.g. `sidebar | table | detail` is written as a grid whose middle
   cell begins with the table).

4. **`--check-syntax` can pass while rendering still crashes.** Always
   confirm with a real render (`plantuml -tsvg` or `just html`) before
   considering a diagram done.

Note: the local `plantuml` wrapper may ignore `-o` and write output
next to the source file; delete stray `.svg` files from `docs/` after
manual render checks.

## Project identity

- The project, repo, and pip package are all named
  `viable-agent-system`. Do not reintroduce the old name
  `dev-dashboard` anywhere.
- The Viable System Model design is defined in this project first;
  symbolic-systems consumes it. Keep `docs/design.md` authoritative.