---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-10
human_reviewed: false
---

# AGENT.md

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

## Documentation workflow

```sh
just install   # pipenv install (pandoc filters)
just lint      # plantuml --check-syntax on docs/diagrams/*.plantuml
just html      # build docs/build/index.html
just pdf       # build docs/build/index.pdf (requires XeLaTeX)
just serve     # serve docs/build at http://localhost:4000/
just clean     # remove generated output
```

After adding or reordering documentation, update `sections` in
`docs/metadata.yml`; the Justfile derives the build inputs from it.
Verify changes with a real render (`just html`), not just `just lint`.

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