# JARVIS migration v1: inspect, apply, verify and rollback

This is Aurelia's first executable JARVIS migration slice. It has two commands with separate trust
boundaries:

- `tools/jarvis_migrate.py inspect` validates source compatibility and reports settings, table
  counts and record digests.
- `tools/jarvis_migrate.py dry-run` performs the same checks and emits transformed task and project
  records in a reviewable report.
- `tools/jarvis_store.py apply` imports one reviewed, `ready` report into an offline Aurelia-owned
  SQLite store, with a pre-import backup when the target already exists.
- `tools/jarvis_store.py verify` checks the source hashes, import receipt, stable source-ID mappings,
  staged settings, record counts and canonical record digests.
- `tools/jarvis_store.py rollback` restores the exact pre-import target or removes a target that did
  not exist before apply.

The tools cannot activate imported settings, copy credentials, update JARVIS, uninstall JARVIS or
authorize repository archival. Imported settings remain `staged`; a future Aurelia runtime must
use a separate local approval before activating any of them.

## Security boundary

- SQLite is opened with `mode=ro&immutable=1`. A non-empty WAL blocks the run because an immutable
  view could omit committed WAL records; stop JARVIS or inspect a consistent snapshot instead.
- Unknown settings are named but never activated. Keys that look like secrets, tokens, passwords,
  credentials, private/API keys or PINs are named and excluded without copying their values.
- Peer URLs are counted but not copied. Trust, keys and destinations require re-enrollment.
- Shared-root paths are represented by SHA-256 only. Missing roots are reported and never created;
  all roots require a new approval before Aurelia may use them.
- JARVIS remains the owner of its database. Aurelia never shares or writes it.
- Apply refuses to use the report, manifest or either JARVIS source file as its writable target.
- Apply re-hashes both JARVIS files before opening the target and accepts only a version 1 `ready`
  dry-run whose counts and canonical record digests still match its records.
- The Aurelia target must be offline. Non-empty target WAL, shared-memory or journal sidecars block
  apply, verify and rollback.
- Each settings, tasks and projects domain imports in its own transaction. Any failed apply restores
  the exact pre-import target before returning; stable UUIDv5 mappings preserve source identity.
- Apply builds and hashes a sibling staging store, durably records both the pre-import and applied
  hashes, and only then atomically replaces the target.
- Rollback records its transition before restoring. An interrupted apply or rollback can be resumed
  only while the target still matches the recorded applied or restored state.
- Verify and rollback refuse a target changed after apply, so rollback cannot overwrite later work.

## Command line

```text
python3 tools/jarvis_migrate.py inspect --settings /path/settings.json --database /path/jarvis.sqlite3
python3 tools/jarvis_migrate.py dry-run --settings /path/settings.json --database /path/jarvis.sqlite3 --pretty
python3 tools/jarvis_store.py apply --report /path/dry-run.json --settings /path/settings.json --database /path/jarvis.sqlite3 --target /path/aurelia.sqlite3 --manifest /path/backup-manifest.json
python3 tools/jarvis_store.py verify --settings /path/settings.json --database /path/jarvis.sqlite3 --target /path/aurelia.sqlite3 --manifest /path/backup-manifest.json
python3 tools/jarvis_store.py rollback --settings /path/settings.json --database /path/jarvis.sqlite3 --target /path/aurelia.sqlite3 --manifest /path/backup-manifest.json
```

The command writes one deterministic JSON report to standard output. Exit code `0` means `ready`;
exit code `2` means the report is `review_required` or `blocked`. Unreadable input also returns a
redacted blocked report rather than a traceback.

The store command writes one `aurelia.jarvis-migration-operation` JSON object. Exit code `0` means
the operation succeeded and exit code `2` means it failed safely. Apply creates an adjacent
`aurelia.jarvis-backup-manifest`. Keep the manifest and its named backup together until the rollback
window closes.

## Versioned target contracts

The report format is `aurelia.jarvis-migration-report` version 1 and is validated by
[`schemas/report.schema.json`](schemas/report.schema.json). Dry-run records use
`aurelia.task.v1` and `aurelia.project.v1`.

[`schemas/aurelia-core-settings.schema.json`](schemas/aurelia-core-settings.schema.json) defines the
minimum future Aurelia-owned settings boundary:

- Aurelia has its own identity and records JARVIS only as a source identity.
- approvals remain local, expire, and cannot be disabled by imported settings;
- the audit chain names its digest algorithm and records immutable import receipts.

[`schemas/backup-manifest.schema.json`](schemas/backup-manifest.schema.json) and
[`schemas/operation.schema.json`](schemas/operation.schema.json) cover recovery evidence and command
results. The SQLite store is migration staging, not a live Aurelia preferences database.

## Acceptance gates covered

- deterministic repeated inspection and dry run;
- unknown and sensitive settings are excluded;
- newer source schema, malformed rows and duplicate source IDs block migration;
- missing roots require review;
- source file hashes do not change;
- task and project counts plus canonical record digests are stable.
- apply creates stable source-ID mappings and leaves settings staged;
- verify detects source or target changes;
- failed partial imports restore the exact target;
- interrupted apply and rollback transitions resume from their durable recovery states without
  overwriting newer target data;
- rollback restores an existing store, including unrelated metadata, or removes a newly created
  store.

These checks pass on synthetic fixtures. Representative Windows-data acceptance, a fresh JARVIS
launch after rollback, feature parity and every other gate in `docs/jarvis-migration-audit.md` remain
required before retirement.
