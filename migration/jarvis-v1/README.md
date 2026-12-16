# JARVIS migration v1: inspect and dry run

This is Aurelia's first executable JARVIS migration slice. It is intentionally read-only and has
only two modes:

- `inspect` validates source compatibility and reports settings, table counts and record digests.
- `dry-run` performs the same checks and emits transformed task and project records in the report.

There is no `apply` mode. This tool cannot activate settings, copy credentials, write an Aurelia
database, update JARVIS, uninstall JARVIS or authorize repository archival. Its rollback is to
discard the generated report; both source files are hashed before and after every run.

## Security boundary

- SQLite is opened with `mode=ro&immutable=1`. A non-empty WAL blocks the run because an immutable
  view could omit committed WAL records; stop JARVIS or inspect a consistent snapshot instead.
- Unknown settings are named but never activated. Keys that look like secrets, tokens, passwords,
  credentials, private/API keys or PINs are named and excluded without copying their values.
- Peer URLs are counted but not copied. Trust, keys and destinations require re-enrollment.
- Shared-root paths are represented by SHA-256 only. Missing roots are reported and never created;
  all roots require a new approval before Aurelia may use them.
- JARVIS remains the owner of its database. Aurelia never shares or writes it.

## Command line

```text
python3 tools/jarvis_migrate.py inspect --settings /path/settings.json --database /path/jarvis.sqlite3
python3 tools/jarvis_migrate.py dry-run --settings /path/settings.json --database /path/jarvis.sqlite3 --pretty
```

The command writes one deterministic JSON report to standard output. Exit code `0` means `ready`;
exit code `2` means the report is `review_required` or `blocked`. Unreadable input also returns a
redacted blocked report rather than a traceback.

## Versioned target contracts

The report format is `aurelia.jarvis-migration-report` version 1 and is validated by
[`schemas/report.schema.json`](schemas/report.schema.json). Dry-run records use
`aurelia.task.v1` and `aurelia.project.v1`.

[`schemas/aurelia-core-settings.schema.json`](schemas/aurelia-core-settings.schema.json) defines the
minimum future Aurelia-owned settings boundary:

- Aurelia has its own identity and records JARVIS only as a source identity.
- approvals remain local, expire, and cannot be disabled by imported settings;
- the audit chain names its digest algorithm and records immutable import receipts.

This schema is a contract, not a claim that live settings or apply/rollback storage exists yet.
The next slice must add an Aurelia-owned transactional store, backup, apply, verify and restore
operations before any representative user data is changed.

## Acceptance gates covered

- deterministic repeated inspection and dry run;
- unknown and sensitive settings are excluded;
- newer source schema, malformed rows and duplicate source IDs block migration;
- missing roots require review;
- source file hashes do not change;
- task and project counts plus canonical record digests are stable.

JARVIS retirement remains blocked by every unmet gate in `docs/jarvis-migration-audit.md`.
