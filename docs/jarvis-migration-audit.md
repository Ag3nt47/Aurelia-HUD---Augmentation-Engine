# JARVIS migration audit and parity ledger

Status: audit baseline; no archive approval requested

Audit date: 16 December 2026

JARVIS baseline: [`8ea657a4e88e4572d55cd534980a688a30856c2e`](https://github.com/Ag3nt47/JARVIS-Local/tree/8ea657a4e88e4572d55cd534980a688a30856c2e)

Aurelia baseline: [`a550a63`](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/tree/a550a634f03e8af5f878e5b887a7e73f0b70f7d8)

## Decision

JARVIS must remain an independently runnable product until every accepted capability below has a
tested Aurelia replacement, its settings and durable data have been migrated or deliberately
excluded, and rollback has been exercised. The repository and Git history are preserved even after
retirement. This audit does not authorize uninstalling JARVIS, deleting its data, or archiving its
repository.

No JARVIS source has been copied into Aurelia in this change. Aurelia now has one canonical Wire Bus
v1 contract. The next implementation slice still requires an Aurelia-owned runtime and data layout;
the contract alone is not migration or parity evidence.

## Evidence collected

The JARVIS checkout was fast-forwarded to the remote default branch and verified with
`git fsck --no-dangling`. The baseline commit is on `origin/main`, is not tagged, and has no published
release at that revision. A recovery tag and restorable artifact therefore remain open gates.

At this baseline JARVIS contains:

| Measure | Result | Evidence |
| --- | ---: | --- |
| License | MIT | [`LICENSE`](https://github.com/Ag3nt47/JARVIS-Local/blob/8ea657a4e88e4572d55cd534980a688a30856c2e/LICENSE) |
| Python source modules | 50 | `src/jarvis/**/*.py` |
| HTTP API routes | 78 | [`src/jarvis/api.py`](https://github.com/Ag3nt47/JARVIS-Local/blob/8ea657a4e88e4572d55cd534980a688a30856c2e/src/jarvis/api.py) |
| SQLite tables | 20 | [`src/jarvis/database.py`](https://github.com/Ag3nt47/JARVIS-Local/blob/8ea657a4e88e4572d55cd534980a688a30856c2e/src/jarvis/database.py) |
| Test files | 47 | `tests/test_*.py` |
| Test functions | 384 | `def test_*` and `async def test_*` under `tests/` |
| Runtime dependency families | 6 | cryptography, FastAPI, HTTPX, psutil, Pydantic and Uvicorn |
| Optional desktop families | 4 | PyInstaller, pywebview, pywinauto and PySide6 |

`NOTICE.md` records the external concepts and vendored MediaPipe assets that need attribution in any
derived Aurelia distribution. Dependency ranges are not a reproducible lock file; a dependency
snapshot and license report are required before code reuse.

Aurelia `main` contains the blueprint, concept material and the merged
[Wire Bus v1 contract](../wire/v1/README.md), not a runnable assistant. Wire Bus v1 binds approval to
one provider, context revision, digest, capability list and expiry; rejects stale or replayed
context; accepts only declarative results; and preserves standalone behavior during provider or
transport outages. It grants no direct screen, database or operating-system access. The Windows
appointment HUD is an implementation candidate in [PR #6](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/pull/6),
not part of the audited Aurelia baseline. It reads a Notepad appointment and displays Calendar, Map
and Contact previews; it is not a replacement for any JARVIS subsystem yet.

## Capability disposition

Status values are deliberately strict:

- **Not started**: no Aurelia implementation or parity evidence.
- **Candidate**: code exists outside `main` or has only narrow acceptance evidence.
- **Bridge first**: keep JARVIS authoritative behind a scoped adapter before replacement.
- **Retain standalone**: the capability belongs to another product or requires its own lifecycle.
- **Deferred**: hardware, account or policy prerequisites are absent.

| JARVIS capability | Source evidence | Migration decision | Aurelia status | Minimum parity evidence |
| --- | --- | --- | --- | --- |
| Local chat and streaming | `chat.py`, `api.py`, Ollama and llama.cpp providers | Reuse provider interface and bounded streaming lifecycle; do not copy the JARVIS UI | Not started | Same offline, cancel, timeout, malformed-stream and tool-bearing-turn tests |
| Inference routing | `os_shell/inference_router.py`, federated provider | Adapt after Wire Bus; preserve whole-model default and live authorization | Not started | Local fallback, revocation, incompatible model and provider-crash tests |
| Skills and tool catalog | `skills.py`, `tools.py`, `builtin_memory.py` | Reuse schemas and safety rules in Aurelia's Tool Center | Not started | Catalog parity plus path, size, approval and unknown-tool negative tests |
| Approval queue | `services.py`, `orchestration.py`, `guardrails.py` | Reuse the one-action approval model; make Aurelia the approval owner | Not started | Pending/approve/deny/expire/replay tests and no bypass from voice or remote peers |
| Tamper-evident audit | `audit.py`, `audit_log` table | Reuse behavior, not the existing database as a live shared store | Not started | Imported chain is immutable; new Aurelia chain verifies and detects mutation |
| Tasks and reminders | `tasks` table, scheduler and notifications | Migrate | Not started | Counts, due times, states, dedupe markers and quiet-hours behavior match |
| Projects | `projects` table and project service | Migrate metadata; keep executable paths out | Not started | Row-by-row field parity and lifecycle-transition tests |
| Semantic and pinned memory | memory tables, embedding provider, privacy filter | Migrate through an explicit export/import format | Not started | Text/metadata counts and digests match; embeddings are validated or rebuilt |
| Private-session behavior | desktop preference, chat retrieval suppression, masking | Reuse policy | Not started | Zero stored-memory retrieval and secret-masking regression tests |
| Notifications | `notifications` table | Migrate local history; do not replay delivery | Not started | History parity, no duplicate external notification and dedupe preservation |
| Communications | Signal, Telegram, Discord and Web App routes | Bridge first; re-enrol secrets rather than copying them | Bridge first | Disabled defaults, fixed destinations, read-only tests and no arbitrary-send API |
| System health | health settings/state/alerts and psutil monitor | Reuse local monitor and typed alert events | Not started | Threshold, hysteresis, cooldown, unavailable-sensor and recovery parity |
| Voice | local STT/TTS, wake, barge-in and sensor controls | Adapt into Aurelia voice module | Not started | Permission, stop, barge-in, temp-file cleanup and sensor-release tests |
| Phone gateway | Twilio webhook service and phone tables | Bridge first; optional module only | Bridge first | Signature, caller allowlist, PIN lockout, replay and ten-minute session tests |
| File search and guarded edits | tools and code-backup service | Reuse exact-edit and rollback semantics | Not started | Root confinement, stale precondition, backup restore and output-bound tests |
| Workstation/UI actions | structured runner and exact UI Automation controls | Reuse schemas; Aurelia owns focus and presentation | Not started | No free-form shell/coordinates, focus safety and one-action approval |
| Live world/finance briefing | fixed RSS adapters | Reuse as an optional read-only provider | Not started | Fixed-host redirects, response bounds, cache and partial-source tests |
| Federation and peer control | signed envelopes, enrollment store, peer queue | Bridge first through Wire Bus; never share databases | Bridge first | Freshness, replay, revocation, idempotency, scope and target-approval tests |
| Spatial shell and wallpaper belt | opt-in PySide6 shell and mpv belt | Do not migrate wholesale; compare only reusable monitor/fail-closed logic | Not started | Fullscreen, monitor-loss and guaranteed-cleanup tests in Aurelia's HUD |
| Maintenance and protocol macros | preview, quarantine, rollback and fixed macros | Reuse as Tool Center actions after policy review | Not started | Preview/apply/rollback, cancellation and partial-failure evidence |
| Tiered memory archives | SQLite hot tier and integrity-checked JSONL gzip cold tier | Evaluate after core memory import; do not enable by default | Deferred | Archive digest, traversal, missing/tampered archive and backpressure tests |
| Angerona visibility/control boundary | authenticated adapter and tactics | Retain Angerona as an independent provider | Retain standalone | Aurelia adapter works while Angerona is unavailable and cannot bypass Angerona policy |
| Hand gestures | vendored MediaPipe runtime and opt-in camera flow | Reimplement only if focus research requires it | Deferred | Consent, no frame persistence/upload, confidence and emergency-stop tests |
| Backup, mDNS, WOL, UPS and DDC/CI | guarded/deferred adapters | Keep modular and independently deployable | Deferred | Per-adapter hardware acceptance and disabled-default verification |
| JARVIS dashboard/pywebview shell | desktop shell and web assets | Retire only after Aurelia covers accepted workflows | Not started | Side-by-side workflow suite; no settings or action becomes unreachable |

The appointment HUD candidate is **Candidate**, not feature-parity evidence for the JARVIS rows. Its
next acceptance item is automatic, focus-preserving side-window presentation without a hotkey.

## Settings ledger

JARVIS has four distinct settings surfaces. Treating only `settings.json` as "the settings" would
lose runtime and security policy.

| Current owner | Durable source | Content | Migration rule |
| --- | --- | --- | --- |
| Runtime configuration | `config/default.toml` plus explicit environment overrides | Local bind, models, inference backend, workspace roots, scheduler, limits and security defaults | Export resolved non-secret values and their provenance. Revalidate paths and ports on the target; never silently broaden a root. |
| Operator preferences | `%LOCALAPPDATA%\JARVIS\settings.json` | Instance identity, federation choices, desktop/privacy options and integration toggles | Version the Aurelia preference schema. Preserve unknown source fields in the migration report, not in active settings. |
| Service settings | `jarvis.sqlite3` | Communications policy/routes, health settings and other typed service state | Transform transactionally by schema version. Do not let Aurelia and JARVIS write the same database. |
| OS-shell settings | `config/os_shell.json` | Disabled-by-default shell, supervisor, monitor and worker configuration | Import only reviewed non-secret policy. Keep the shell disabled unless the user separately enables an Aurelia equivalent. |

Settings that require special handling:

- `instance_id` is a JARVIS identity. Aurelia needs its own identity plus a recorded source identity;
  it must not impersonate JARVIS.
- Workspace roots must be resolved, existence-checked and approved again. Missing roots are reported,
  not created automatically.
- Federation peer URLs are routing hints, not trust. Enrolled keys, fingerprints, signer handles and
  TLS handles require authenticated re-enrollment.
- Telegram, Discord and Web credentials are DPAPI-protected or environment supplied. Migration
  copies no plaintext or protected blob; the user re-enters credentials into Aurelia's secret store.
- Private keys, audit secrets, phone PIN material and tokens never appear in an export or report.
- Retired globe compatibility fields may be recorded as deliberately dropped; they do not block
  parity if no supported workflow depends on them.

## Durable data ledger

The main database is `%LOCALAPPDATA%\JARVIS\jarvis.sqlite3` in the packaged Windows build. It has
20 tables in the audited schema:

| Domain | Tables | Migration treatment |
| --- | --- | --- |
| Audit and approvals | `audit_log`, `approvals` | Preserve as immutable source history. Do not reactivate pending approvals. |
| Assistant execution | `assistant_sessions`, `assistant_turns`, `assistant_turn_events` | Import as read-only history unless a later contract defines resumable state. Cancel incomplete turns during cutover. |
| Work | `tasks`, `projects`, `notifications` | Transform into Aurelia-owned records with stable source IDs and field-level checks. Do not redeliver notifications. |
| Memory | `memory_items`, `pinned_memory_items` | Preserve content and metadata; validate embedding model identity or rebuild embeddings. |
| Communications | `communication_routes`, `communication_secrets`, `communication_policy` | Import non-secret route policy only. Re-enrol secrets. |
| Health | `system_health_settings`, `system_health_metric_state`, `system_health_alerts` | Import policy and history; reset transient breach timers only with an explicit migration note. |
| Nodes and defense | `nodes`, `angerona_tactics` | Treat as observations/configuration, not proof of current trust or availability. |
| Phone | `phone_calls`, `phone_webhook_receipts` | Preserve bounded history and replay receipts; never import an active phone session. |

Additional durable or semi-durable paths:

- `federation-replay.sqlite3`: replay/idempotency state. Keep JARVIS running through the bridge period;
  establish a new Aurelia replay namespace instead of copying active nonces.
- `settings.json`: operator preferences described above.
- `code_backups/`: retain through the rollback window; do not treat backups as source files.
- `Workspace/`: user-owned content, referenced in place only after a renewed root grant. Never move or
  delete it as part of application migration.
- OS-shell cold archives (`*.jsonl.gz`) and maintenance quarantine: import only through their
  integrity and rollback services; never enumerate them as ordinary trusted files.
- `webview/`, `desktop-status.json`, logs and caches: non-authoritative. Exclude them from parity and
  rebuild or expire them safely.

## Import and verification contract

The migration tool must be a separate, versioned command with these modes:

1. **Inspect**: open JARVIS state read-only, identify schema/version, list counts and unsupported
   fields, and redact all secrets.
2. **Backup**: create a restorable snapshot while JARVIS is stopped or its SQLite snapshot API is
   used. Record file sizes and SHA-256 digests outside the backup.
3. **Dry run**: transform into a temporary Aurelia store and emit a deterministic report. No live
   setting changes, credential prompts or external delivery.
4. **Apply**: take an Aurelia backup, import in one transaction per domain, preserve source IDs in a
   mapping table and leave the JARVIS source untouched.
5. **Verify**: compare row counts, field-level digests and domain invariants. Run feature and
   security parity suites against both applications where applicable.
6. **Rollback**: restore the pre-import Aurelia snapshot and prove JARVIS still starts from its
   untouched state.

The report must distinguish `migrated`, `rebuilt`, `deliberately excluded`, `requires re-enrollment`
and `failed`. A partial or unknown result blocks retirement.

## Archive approval gates

Do not request archive approval until all of these are true:

- A signed recovery tag and restorable JARVIS installer/source artifact exist for the audited
  baseline, with checksums and dependency/license inventory.
- The canonical Wire Bus v1 contract remains merged and Aurelia has a versioned data directory and
  schema.
- Every capability row is `passed`, `deliberately excluded with approval`, `retained standalone` or
  `deferred with an owner`; no row remains `Not started`, `Candidate` or `Bridge first`.
- Settings verification accounts for runtime TOML/environment values, operator preferences,
  service settings and OS-shell policy.
- Durable-data dry run, apply, verification and rollback pass on a representative copy of the real
  Windows JARVIS data.
- Security tests prove denied approval, malicious screen text, stale/replayed requests, provider
  outage, sensor failure and restart cannot bypass policy.
- The accepted workflow suite passes with JARVIS unavailable, including chat, memory, tasks,
  projects, voice, guarded actions, communications setup and the appointment workflow.
- JARVIS remains installed but inactive through an agreed rollback window, then the human gives
  explicit archive approval. Archiving preserves the repository and history; it is not deletion.

## First migration implementation

The repository now contains a candidate
[JARVIS migration v1](../migration/jarvis-v1/README.md) commands and schemas. They implement this
ledger's first settings/tasks/projects slice:

- deterministic `inspect` and `dry-run` reports for non-secret `settings.json` values plus tasks
  and projects;
- a minimal Aurelia-owned identity, local-approval and audit-receipt settings contract;
- redaction/exclusion of potential secrets, peer re-enrollment, root re-approval and no path
  creation;
- blocking evidence for a newer source schema, malformed rows, duplicate source IDs and an active
  SQLite WAL;
- source hashes before and after the run and repeated-run tests proving no JARVIS mutation.
- an offline Aurelia-owned SQLite staging store, stable source-ID mappings and immutable import
  receipts;
- staged settings that no runtime can silently activate;
- pre-import target backups, per-domain transactions, post-import verification and guarded rollback;
- exact restoration after a simulated partial-domain failure and preservation of unrelated target
  metadata.

This is migration tooling, not feature parity. It does not activate imported settings, replace live
workflows, migrate the other 18 JARVIS tables or grant JARVIS archive authority.

## Next implementation slice

1. Keep Wire Bus v1 at the merged `a550a63` baseline and require its approval binding, deadlines,
   idempotency, declarative-result and standalone-outage tests in every adapter.
2. Rebase, merge and finish the appointment HUD candidate so Aurelia has a real runtime owner and
   data path. Connect approved context and structured results through the Wire Bus in #880 without
   giving the provider direct screen, database, network or execution access.
3. Exercise inspect, dry-run, apply, verify and rollback against a representative copy of the real
   Windows data, including a
   failed partial import, restore of the pre-import Aurelia snapshot and a fresh JARVIS launch.
4. Add feature-parity adapters and acceptance suites for tasks, projects and settings before any
   staged preference becomes live.
5. Extend the versioned export/import contract to the remaining accepted durable domains one at a
   time, preserving the same backup and rollback boundary.

This is the narrowest slice that creates migration evidence without coupling Aurelia to JARVIS's
database or prematurely retiring a working standalone application.
