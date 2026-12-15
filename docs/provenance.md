---
agent: pi (qwen4-35b-a3b-ud-q4)
created: 2026-12-13
human_reviewed: false
---

# Run provenance contract

Contract version **1**, introduced by issue #140 under #139, captures
technical evidence, not model ratings. Humans and downstream processes decide
whether outcomes are desirable. This foundation does not collect runtime
sessions, inspect files, call models, or export an evidence report. Native
collectors, model capture, prompt capture, outcome manifests, and skills are
separate follow-ups (#141–#145).

## Identity and lifecycle

A **task** describes work. A **run** is one attempt at that work. A native
**session** can contain several attempts. `register_run` assigns a VAS ULID
and uniquely keys registration by `(source_namespace, session_id, attempt_id)`.

The caller must choose a stable namespace including runtime/source identity
and workspace/host scope where necessary; the bare session ID is insufficient.
Attempt IDs must survive replay; do not generate a new attempt on each import.
A different task or changed registration data under the same tuple raises
`ProvenanceConflictError`. Multiple tasks in one native session need distinct
attempt IDs. If an adapter cannot establish stable identity, it must report
that limitation rather than guess a mapping.

Run registrations retain agent name, optional observed agent version,
adapter version, contract version, nullable source start time, and the local
registration time. The agent name does **not** identify the model. Optional
`parent_run_id` plus `relationship` (`continuation` or `subagent`) relates a
new attempt to an existing run; this may cross tasks. Neither field is inferred.
Parents must already exist, preventing cycles through normal registration.

A run registration is immutable, not a mutable status row. Append `lifecycle`
observations for source-reported start, completion, failure, or cancellation;
a missing terminal observation means unknown, not success. Model switches,
prompt revisions, and future skill activations are new observations, never
updates to an earlier run.

## Evidence and coverage

`add_artifact` records a per-run `source_artifact_id`, opaque source URI,
media type, capture status, optional UTF-8 snapshot, its SHA-256, and local
registration time. IDs identify immutable artifact versions: changed content
requires a new source artifact ID. URIs are never dereferenced by this API.
A reference alone can break or change and is not a retained exact snapshot.

| Capture status | Meaning |
| --- | --- |
| `exact` | Complete for the declared evidence item; an artifact requires retained text. Not proof of full provider/runtime visibility. |
| `partial` | Some evidence or only a reference is available; disclose missing coverage. |
| `redacted` | The representation has been deliberately altered; not the original exact content. |
| `unavailable` | Capture was attempted/declared but evidence is unavailable; artifacts contain no snapshot. |

`sha256` is the lowercase hexadecimal SHA-256 of the **stored text encoded as
UTF-8**, with no newline or Unicode normalization. For redacted snapshots it
hashes the redacted representation, not the original. References have no
service-verified content digest. Empty text is a valid retained snapshot.
Do not call an incomplete effective system prompt exact merely because one
visible layer was captured completely.

### Prompt snapshots

`prompt_snapshots.record_snapshot` records ordered UTF-8 text layers and an
activation against a run. Supply a stable source event ID, observation time,
`kind` (`configured` or `observed`), capture status, and ordered dictionaries
containing `source`, `role`, and `content`. Invocation and effective time are
optional; neither is inferred. Observed means the caller witnessed the supplied
layers, not that hidden provider instructions are known. Configured layers
cannot claim an exact effective prompt. `unavailable` has no layers;
`redacted` means the caller already redacted the content, not that the API
sanitizes it. Exact coverage claims require independent source evidence.

Each layer digest is SHA-256 of the stored text encoded as UTF-8, without
normalizing bytes or line endings; redacted content hashes the redacted text.
Identical content and status within a run reuse an artifact while each
activation retains its own ordered source and role metadata. Deduplication
is deliberately run-scoped: artifacts belong to their run, so separate runs
each retain their own copy and no cross-run record can be re-pointed at a
shared blob. A global content-addressed store is a separate design decision,
not part of this contract. Artifact and
activation writes and their audit events commit together. Replaying the same
source event with different data raises a conflict. `list_snapshots` returns
metadata, not content; authorized `get_artifact(..., include_content=True)`
reads the retained layer. Audit events never include layer content or source.

Every write requires `consent=True`; nonempty layers also require
`allow_content=True` and an owner-only POSIX database and sidecars. The
caller must sanitize sensitive source identifiers and redact content before
capture. `capture_configured_files` accepts ordered local UTF-8 file paths,
reads their bytes strictly and records a **partial configured** snapshot. It
requires explicit authorization before opening files. It does not establish
which file was actually used by a runtime or capture provider-hidden layers.
`import_pi_system_messages` optionally reads Pi version 3 JSONL system
messages after explicit consent and checks that the session ID matches the run.
It records text messages as partial observed layers at their source timestamps;
it does not claim they include all provider instructions, and it rejects
unsupported formats or system messages without text, ID, or timestamp. No
Claude prompt importer is provided. No prompt content is projected to GitHub
by this feature.

### Explicit model identity

`record_model` captures the actual model identifier rather than relying on
an agent name or an optional observation payload. It retains `model_name`
verbatim, plus an explicit `observed_at` and capture status. Recognized name
structure is separated into `model_provider`, `model_revision`, and
`model_details` without replacing the original string.

The current parser handles common `namespace/model:revision`,
`namespace/model`, and `model:revision` identifiers. Detail parsing recognizes
explicit size/active-count tokens (`35B`, `A3B`) and quantization tokens such
as `Q4`, `Q4_K_S`, `Q4_K_M`, `Q4_K_L`, and `UD`. It does not claim to recognize every
naming convention; unrecognized tokens remain in the retained model name and
omitted parsed details. A name containing no quant token does **not** mean
the model is unquantized: capture remains partial until explicit metadata
establishes that. Capture gaps remain visible.

Records are immutable and replay by `(run_id, source_event_id)`. Without an
explicit source event, the VAS record ID is derived from the exact supplied
name. A replay with a changed name requires a different source event.
Explicit model captures are technical facts, never automatic
quality ratings. Raw model identifiers are not included in audit payloads.

### Observed model identity and runtime configuration

`record_model_observation` records one technical model fact against a run
(issue #142). `role` separates **configured** (requested identifier/alias)
from **reported** (what the runtime or provider actually exposed); the two
are never merged, and an alias is preserved as an alias. `invocation_id`
scopes an observation to a single invocation; `None` means session-level.
`effective_at` (when the source says it applied) stays distinct from
`observed_at` (when it was recorded) and is never substituted. Model
switches and fallbacks **append** observations — run history is immutable.

Optional fields (`model_provider`, `model_revision`, `runtime_version`,
`options`, `effective_at`) stay `None` when not actually exposed; an
unavailable identity is recorded as `capture_status="unavailable"` with no
name, never guessed. `options` carries only actually-exposed inference
values (for example reasoning effort); credential-like keys
(`api_key`, `authorization`, `token`, `password`, `secret`, `credential`,
`cookie`, `auth`) and non-scalar values are rejected. `source` attributes
every observation: adapters pass their own name (for example `pi-adapter`),
and manual observations require explicit attribution such as `manual:<who>`.
The Pi and Claude Code adapters populate reported observations during
`import_session_trace` (Pi `model_change`/message model entries; Claude
assistant model and effort fields); `list_model_observations` is the read
surface. No quality scores or inferred strengths/weaknesses are stored.

### Native session traces

`session_traces.import_session_trace` reads a local Pi or Claude Code JSONL
session log (read-only; the source file is never modified) and records it
through the contract: one artifact per session — a reference by default, or
an authorized snapshot when `allow_content=True` on a private database —
plus one `trace` observation per runtime-exposed message with its stable
source event ID, and a summary observation carrying the file SHA-256 and
entry counts. Re-importing an unchanged file is idempotent; a changed file
raises `ProvenanceConflictError` from the summary record instead of
silently replacing evidence. Missing files raise `FileNotFoundError`;
unknown formats register an `unavailable` artifact and report
`status="unsupported"`. Malformed/truncated lines are counted, and events
without a parseable timestamp are skipped and counted — never invented.
`register_manual_reference` is the generic seam for runtimes without a
supported log format; `list_session_traces` provides the read/navigation
surface for a run. Supported formats were verified against local Pi
(session entries `session`/`message`/…) and Claude Code (`sessionId` +
`uuid`/`timestamp` entries) layouts; other runtimes and format changes
must be re-verified before use. Tests use sanitized synthetic fixtures,
never private transcripts.

### Observations

`add_observation` records a unique `(run_id, source_event_id)` with kind
`trace`, `model`, `prompt`, `skill`, `outcome`, or `lifecycle`. It includes:

- caller-supplied finite `observed_at` (Unix seconds: when the observation was
  made; retain the original value on replay),
- nullable `effective_at` (when the source says it applied; never substitute
  observation time),
- optional native `invocation_id` and same-run artifact link,
- explicit capture status and a nullable JSON object of technical metadata.

Payloads are JSON objects serialized with sorted keys; NaN/Infinity are
rejected. Missing values remain null/absent, not invented defaults. Adapters
must document their payload schemas and include source/coverage details,
including why evidence is unavailable. Configured model aliases and observed
provider IDs must be separate fields. Ordered prompt layers must include
source, role/order, and activation scope. An advertised skill is not an
observed load. The runtime-specific collectors define these payloads in their
follow-up issues; v1 storage does not certify arbitrary caller claims.

## Storage, audit, and replay

Three local tables hold registrations, artifacts, and observations; see
[Schema](schema.md). They share the existing Appendix **privacy boundary**,
not its unconstrained storage interface: dedicated tables provide stable
identities, constraints, content digests, and same-transaction audit writes.
They are not added to task projection or remote sync fields.

Every API write acquires a SQLite writer transaction before its replay check.
The inserted row and a `provenance_*.recorded` audit event commit together;
replay returns the existing row without another event. A changed immutable
value raises a conflict rather than silently replacing evidence. Source IDs
must be stable across retries, including original observation timestamps.
Audit payloads contain only the contract version and opaque VAS record IDs,
not source identifiers, URIs, prompt text, or observation payloads. SQL triggers
reject UPDATE and DELETE; direct database administration is outside this
interface and the database is not an adversarial tamper-proof vault.

## Consent, access, and retention

- **Each write is opt-in:** every write call defaults to `consent=False` and
  raises `PermissionError` unless the caller explicitly supplies `True`.
  Adapters must obtain authorization before doing so. This is an explicit
  library gate, not a multi-user authorization service or a persisted consent
  ledger. Withdrawal stops future writes; it does not erase old evidence.
- References and JSON metadata can be sensitive too. Callers must sanitize
  identifiers/URIs and place raw prompts/transcripts in artifacts, not inside
  metadata payloads. This API cannot reliably detect arbitrary embedded
  secrets and does not silently claim to redact them.
- Retained text additionally requires `allow_content=True`. Raw reads require
  `include_content=True`; ordinary artifact results omit `content`. On POSIX,
  raw writes/reads require current-user-owned database/WAL/SHM files with no
  group/other permissions. Provision a private database before opening it;
  changing only the main file after WAL creation is insufficient. Migration
  backups are created owner-only. On platforms without this permission check,
  raw snapshots fail closed; reference-only registration remains available.
- SQLite is **not encrypted**. Protect the database, its directory, backups,
  and filesystem access. These checks do not replace ACL/retention policy or
  defend against privileged users or concurrent permission changes.
- No automatic upload, remote projection, retention expiry, or deletion API
  exists. Capture only evidence whose retention is authorized. Lifecycle
  completion does not erase it. Provenance foreign keys prevent deleting a
  referenced task through ordinary task deletion. A future authorized purge
  must address immutable rows, audit links, WAL, backups, and exported copies;
  do not bypass triggers as routine cleanup.
- Native source ownership is unchanged. This layer never reads/modifies a
  source URI or claims access to hidden provider reasoning/instructions.

## Python interface

The caller supplies a migrated engine. This reference-only example is
exercised in `tests/test_provenance.py` and needs no raw-content permission:

```python
from viable_agent_system import provenance

run = provenance.register_run(
    engine, task_id,
    source_namespace="pi:host:project", session_id="session-1",
    attempt_id="attempt-1", agent="pi", adapter_version="fixture-1",
    consent=True,
)
artifact = provenance.add_artifact(
    engine, run["id"], "native-trace-v1", capture_status="partial",
    source_uri="file:///local/session.jsonl", consent=True,
)
```

`get_run` returns a row or `None`; `list_runs` lists a task's attempts in
registration order. `get_artifact` defaults to metadata-only reads.
`list_observations` orders by `(observed_at, id)` and decodes JSON payloads.
Registration, artifact, and observation calls return the stored row (artifact
results omit content). Invalid inputs raise `ValueError`, missing task/run
references raise `KeyError`, and conflicting source replays raise
`ProvenanceConflictError`. A missing/cross-run artifact link is `ValueError`.
There is no new CLI/MCP surface in this foundational slice; the outcome
and manifest surfaces below (#144) add it.

## Outcomes and the evidence manifest (#144)

`evidence.record_outcome` links a run to an observed completion, failure,
or cancellation: a state plus caller-supplied check results (command, exit
code, optional expected exit code and evidence pointer). States outside
`completed/failed/cancelled` are rejected rather than guessed, and an
agent's statement never substitutes for an observed check result. Outcomes
are immutable observations (`kind="outcome"`); multiple attempts and
failed/cancelled runs are retained, and replays with different data raise
`ProvenanceConflictError`.

`evidence.export_manifest(engine, run_id)` returns a schema-versioned
(`manifest_schema_version: 1`) JSON manifest joining the run identity,
outcomes, native session-trace references, model observations, prompt
snapshot metadata, and artifact metadata. It is default-safe: references,
digests, timestamps, and capture statuses only — never raw artifact or
prompt content, which stays behind `provenance.get_artifact` with its
explicit permission gates. Missing evidence is visible in the `gaps`
summary, and skills are reported as explicitly **not captured** (until
#145), never as absent. The manifest is never projected to remote
trackers. `evidence.render_index` produces a concise human-readable index
reporting facts and coverage without assessing model strengths,
weaknesses, or output quality.

Read surfaces: `vas provenance runs <task-id>` lists a task's attempts;
`vas provenance manifest <run-id>` prints the index (or `--json` for the
manifest); the MCP server exposes `vas_provenance_manifest`.

## Skill activations (#145)

`skills.record_skill_activation` records append-only `skill` observations
with an explicit state vocabulary: `available`, `requested`, `loaded`,
`unloaded`. `loaded` is reserved for activations the caller actually
observed — a runtime tool call or an explicit load event — never for
advertised or installed skills, and a prompt mentioning a skill name is
not a load. Captures carry source attribution (adapters pass their own
name; manual entries require `manual:<who>`), an optional SHA-256 content
digest supplied by the caller (the API never reads skill files), and
invocation/effective references. Repeated loads, version changes, and
unloads append; replays with different data conflict.

Adapter support: the Claude Code importer records `Skill` tool calls in
assistant messages as observed loads, keyed by the tool-call ID and
scoped to the message UUID as invocation. Pi v3 session logs expose no
structured skill-load event, so Pi imports record zero skill
activations — explicitly, not as proof that no skills were used. Runtimes
without a supported hook use the attributed manual path. The manifest
carries `skill_activations` and reports `skills.captured` honestly;
`skill_activations` joins the `gaps` summary when empty.
