- Follow `AGENTS.md`, which is included in this prompt. It holds the full repository rules; the points below are the ones that matter most.
- Python package: `src/viable_agent_system/` (`cli.py`, `mcp_server.py`). Tests: `tests/`.
- Long-form docs live in `docs/`. `docs/design.md` is the authoritative design.
- Dependencies run through pipenv. Use the Justfile recipes, not bare tools:
  - `just test` runs pytest. Pass arguments through: `just test tests/test_cli.py -k version`.
  - `just typecheck` runs ty. ty needs pipenv, so never run bare `ty`.
  - `just html` builds the docs. `just lint` checks PlantUML syntax only.
- Work is tracked as GitHub issues on `iwillig/viable-agent-system`. Use `gh`. Do not keep a separate task list.
- A Markdown document you write or substantially rewrite must start with this front matter:

  ```yaml
  ---
  agent: tau ({{{model_name}}})
  created: YYYY-MM-DD
  human_reviewed: false
  ---
  ```

- The project is named `viable-agent-system`. Never use the old name `dev-dashboard`.
