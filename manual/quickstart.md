---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-12
human_reviewed: false
---

# Quickstart

This tour takes about five minutes. All commands assume you are in the
repository root and use `pipenv run` (see {doc}`installation`).

## 1. Initialize the database

```console
$ pipenv run vas init
```

This resolves the platform directories (`vas config paths` shows them),
creates the SQLite database, and runs migrations up to the latest schema
version. The database lives at your platform's data directory
(`~/.local/share/vas/vas.db` on Linux, `~/Library/Application
Support/vas/vas.db` on macOS).

## 2. Explore with demo data (optional)

```console
$ pipenv run vas demo
```

`vas demo` populates a throwaway scenario — an S1 task with a passing
harness check, an S2\* lease-conflict record, and an S4 reflection — so you
can see the VSM machinery without touching your real graph. It prints the
task id; inspect it with `vas task show <id>`.

## 3. Add your first real task

A task carries a *harness check*: a shell command plus an expected exit
code. VAS runs the check and refuses to complete the task until it passes.

```console
$ pipenv run vas task add \
    --title "Write the onboarding doc" \
    --priority 1 \
    --check "test -f docs/onboarding.md"
01M9NHCB...
```

The printed id is a ULID. List the queue:

```console
$ pipenv run vas task list
```

## 4. Work the task

Record what you are doing — the trace is the task's ReAct log:

```console
$ pipenv run vas trace add <task-id> \
    --type thought \
    --content "Draft the onboarding doc first, then wire the check."
```

Claim the task (leases prevent two agents doing the same work):

```console
$ pipenv run vas task claim <task-id> --owner alice
```

…do the work, then run the check and complete:

```console
$ pipenv run vas task check <task-id>     # run the harness check now
$ pipenv run vas task complete <task-id>  # gated on a passing check
```

If the check fails, `complete` refuses and explains why. That is the point:
**claims are free; verification is enforced.**

## 5. Ask for the next unit of work

```console
$ pipenv run vas task next --owner alice
```

`vas task next` returns the highest-priority ready task — no unresolved
blockers, not claimed by a live lease — and claims it atomically for you.
`--no-claim` peeks without claiming.

## 6. Audit and verify

```console
$ pipenv run vas task audit <task-id>   # S3*: acceptance-criteria audit
$ pipenv run vas verify                 # hash-chain integrity of the event log
$ pipenv run vas pathology scan         # S2 overload / S4 starvation findings
```

## Where to go next

- Every command in one place: {doc}`cli`.
- How the pieces fit (events, leases, VSM): {doc}`concepts`.
- Point VAS at your GitHub repo: {doc}`configuration`.