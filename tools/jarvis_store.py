#!/usr/bin/env python3
"""Apply, verify, and roll back a reviewed JARVIS dry-run into an Aurelia store.

The JARVIS source remains read-only.  This command writes only the explicitly
named Aurelia target store and its adjacent backup manifest/backup file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from jarvis_migrate import (
    INTEGRATION_IDS,
    PROJECT_COLUMNS,
    TASK_COLUMNS,
    validate_project,
    validate_task,
)


REPORT_FORMAT = "aurelia.jarvis-migration-report"
OPERATION_FORMAT = "aurelia.jarvis-migration-operation"
MANIFEST_FORMAT = "aurelia.jarvis-backup-manifest"
FORMAT_VERSION = 1
STORE_APPLICATION_ID = 0x41555245  # ASCII "AURE"
STORE_USER_VERSION = 1
MIGRATION_NAMESPACE = uuid.UUID("6633bdac-b696-4cb6-ac55-b2285043bdf5")
DOMAINS = ("tasks", "projects")


class StoreError(Exception):
    """An operation could not complete without weakening migration safety."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def fsync_parent(path: Path) -> None:
    """Persist a directory entry after an atomic replace or unlink where supported."""
    if os.name == "nt":
        return
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def fsync_file(path: Path) -> None:
    # Windows requires write access to flush an existing file. r+b keeps its bytes intact.
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())


def unlink_durable(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    fsync_parent(path)


def digest_value(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def valid_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        character in "0123456789abcdef" for character in value
    )


def resolved_path_hash(path: Path) -> str:
    return sha256_bytes(os.fsencode(str(path.resolve())))


def require_distinct_paths(**paths: Path) -> None:
    resolved = {label: path.resolve() for label, path in paths.items()}
    aliases = len(set(resolved.values())) != len(resolved)
    if not aliases:
        candidates = list(resolved.values())
        for index, left in enumerate(candidates):
            for right in candidates[index + 1 :]:
                try:
                    aliases = os.path.samefile(left, right)
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise StoreError(
                        "unsafe_path", "Could not verify distinct migration paths"
                    ) from exc
                if aliases:
                    break
            if aliases:
                break
    if aliases:
        raise StoreError(
            "unsafe_path",
            "Source, report, target, and recovery paths must all be distinct",
        )


def ensure_regular_file(path: Path, label: str) -> None:
    if not path.is_file():
        raise StoreError("missing_input", f"{label} is not a regular file")


def load_json_snapshot(path: Path, label: str) -> tuple[dict[str, Any], str]:
    ensure_regular_file(path, label)
    try:
        contents = path.read_bytes()
        value = json.loads(contents.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise StoreError("invalid_json", f"{label} is not valid JSON") from exc
    if not isinstance(value, dict):
        raise StoreError("invalid_json", f"{label} must contain one JSON object")
    return value, sha256_bytes(contents)


def load_json(path: Path, label: str) -> dict[str, Any]:
    return load_json_snapshot(path, label)[0]


def source_hashes(settings_path: Path, database_path: Path) -> dict[str, str]:
    ensure_regular_file(settings_path, "JARVIS settings")
    ensure_regular_file(database_path, "JARVIS database")
    wal_path = Path(f"{database_path}-wal")
    if wal_path.exists() and wal_path.stat().st_size:
        raise StoreError(
            "active_source_wal",
            "JARVIS has an active SQLite WAL; stop it or use a consistent snapshot",
        )
    return {
        "settings_sha256": sha256_file(settings_path),
        "database_sha256": sha256_file(database_path),
    }


def validate_source_hashes(
    expected: dict[str, Any], settings_path: Path, database_path: Path
) -> dict[str, str]:
    actual = source_hashes(settings_path, database_path)
    for field, digest in actual.items():
        if not valid_sha256(expected.get(field)) or expected[field] != digest:
            raise StoreError(
                "source_hash_mismatch",
                "JARVIS source no longer matches the reviewed migration input",
            )
    return actual


def target_id(domain: str, source_id: str) -> str:
    return str(uuid.uuid5(MIGRATION_NAMESPACE, f"jarvis:{domain}:{source_id}"))


def validate_record(domain: str, record: Any) -> None:
    if not isinstance(record, dict) or record.get("schema") != f"aurelia.{domain[:-1]}.v1":
        raise StoreError("invalid_report", f"{domain} contains an invalid target record")
    source = record.get("source")
    if not isinstance(source, dict) or source.get("application") != "jarvis":
        raise StoreError("invalid_report", f"{domain} contains an invalid source identity")
    try:
        source_uuid = uuid.UUID(source.get("id", ""))
    except (ValueError, AttributeError, TypeError) as exc:
        raise StoreError("invalid_report", f"{domain} contains an invalid source ID") from exc
    if str(source_uuid) != source["id"].lower():
        raise StoreError("invalid_report", f"{domain} contains a non-canonical source ID")

    if domain == "tasks":
        row = {column: record.get(column) for column in TASK_COLUMNS if column != "id"}
        row["id"] = source["id"]
        rebuilt, errors = validate_task(row)
    else:
        row = {column: record.get(column) for column in PROJECT_COLUMNS if column not in ("id", "tags_json", "pinned")}
        row["id"] = source["id"]
        row["tags_json"] = canonical_json(record.get("tags"))
        row["pinned"] = int(record["pinned"]) if isinstance(record.get("pinned"), bool) else None
        rebuilt, errors = validate_project(row)
    if errors or rebuilt != record:
        raise StoreError("invalid_report", f"{domain} contains an invalid target record")


def validate_settings(settings: Any) -> None:
    expected_keys = {
        "source_identity",
        "federation_policy",
        "shared_roots",
        "desktop",
        "integrations",
        "unknown_fields",
        "excluded_sensitive_fields",
    }
    if not isinstance(settings, dict) or set(settings) != expected_keys:
        raise StoreError("invalid_report", "Report settings do not match the v1 contract")
    identity = settings["source_identity"]
    if (
        not isinstance(identity, dict)
        or set(identity)
        != {"application", "instance_id", "instance_name", "activate_as_aurelia_identity"}
        or identity.get("application") != "jarvis"
        or identity.get("activate_as_aurelia_identity") is not False
        or not isinstance(identity.get("instance_name"), str)
    ):
        raise StoreError("invalid_report", "Report source settings identity is invalid")
    try:
        instance_id = uuid.UUID(identity.get("instance_id", ""))
    except (ValueError, AttributeError, TypeError) as exc:
        raise StoreError("invalid_report", "Report source settings identity is invalid") from exc
    if str(instance_id) != identity["instance_id"].lower():
        raise StoreError("invalid_report", "Report source settings identity is invalid")

    federation = settings["federation_policy"]
    federation_keys = {
        "enabled",
        "transport",
        "compute_enabled",
        "data_enabled",
        "admin_capable",
        "require_target_approval",
        "peer_route_count",
    }
    if (
        not isinstance(federation, dict)
        or set(federation) != federation_keys
        or not isinstance(federation["transport"], str)
        or not all(
            isinstance(federation[field], bool)
            for field in federation_keys - {"transport", "peer_route_count"}
        )
        or federation["peer_route_count"] != 0
    ):
        raise StoreError("invalid_report", "Report federation settings are invalid")
    if settings["shared_roots"] != []:
        raise StoreError("report_not_ready", "Shared roots still require local approval")

    desktop = settings["desktop"]
    desktop_bool_fields = {
        "adaptive_dashboard_enabled",
        "gesture_control_enabled",
        "gesture_low_power_mode",
        "privacy_mode_enabled",
        "transparent_globe_enabled",
    }
    desktop_int_fields = {"transparent_globe_size", "companion_layout_version"}
    if (
        not isinstance(desktop, dict)
        or set(desktop) != desktop_bool_fields | desktop_int_fields | {"transparent_globe_position"}
        or not all(isinstance(desktop[field], bool) for field in desktop_bool_fields)
        or not all(
            isinstance(desktop[field], int) and not isinstance(desktop[field], bool)
            for field in desktop_int_fields
        )
        or not isinstance(desktop["transparent_globe_position"], str)
    ):
        raise StoreError("invalid_report", "Report desktop settings are invalid")
    integrations = settings["integrations"]
    if (
        not isinstance(integrations, dict)
        or not set(integrations).issubset(INTEGRATION_IDS)
        or not all(isinstance(value, bool) for value in integrations.values())
        or settings["unknown_fields"] != []
        or settings["excluded_sensitive_fields"] != []
    ):
        raise StoreError("report_not_ready", "Report settings still require review")


def validate_report(report: dict[str, Any]) -> None:
    if (
        report.get("format") != REPORT_FORMAT
        or report.get("version") != FORMAT_VERSION
        or report.get("mode") != "dry-run"
        or report.get("status") != "ready"
    ):
        raise StoreError(
            "report_not_ready",
            "Apply requires a version 1 dry-run report with ready status",
        )
    source = report.get("source")
    if not isinstance(source, dict) or source.get("application") != "jarvis":
        raise StoreError("invalid_report", "Report source identity is invalid")
    if source.get("read_only") is not True:
        raise StoreError("invalid_report", "Report did not preserve a read-only source")
    if not all(valid_sha256(source.get(field)) for field in ("settings_sha256", "database_sha256")):
        raise StoreError("invalid_report", "Report source digests are invalid")
    validate_settings(report.get("settings"))
    if report.get("findings") != []:
        raise StoreError("report_not_ready", "A ready report cannot contain unresolved findings")

    domains = report.get("domains")
    if not isinstance(domains, dict) or set(domains) != set(DOMAINS):
        raise StoreError("invalid_report", "Report domains are incomplete")
    for domain in DOMAINS:
        summary = domains[domain]
        if not isinstance(summary, dict):
            raise StoreError("invalid_report", f"{domain} summary is invalid")
        records = summary.get("records")
        if not isinstance(records, list):
            raise StoreError("invalid_report", f"{domain} records are missing")
        if (
            summary.get("seen") != len(records)
            or summary.get("accepted") != len(records)
            or summary.get("rejected") != 0
            or summary.get("records_sha256") != digest_value(records)
        ):
            raise StoreError("invalid_report", f"{domain} counts or digest do not match")
        seen: set[str] = set()
        for record in records:
            validate_record(domain, record)
            source_id = record["source"]["id"]
            if source_id in seen:
                raise StoreError("invalid_report", f"{domain} contains duplicate source IDs")
            seen.add(source_id)


def operation(mode: str, status: str, **details: Any) -> dict[str, Any]:
    return {
        "format": OPERATION_FORMAT,
        "version": FORMAT_VERSION,
        "mode": mode,
        "status": status,
        **details,
    }


def failed_operation(mode: str, error: StoreError, *, restored: bool | None = None) -> dict[str, Any]:
    details: dict[str, Any] = {
        "error": {"code": error.code, "message": str(error)},
    }
    if restored is not None:
        details["restored"] = restored
    return operation(mode, "failed", **details)


def target_sidecars(target: Path) -> Iterable[Path]:
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{target}{suffix}")
        if sidecar.exists() and sidecar.stat().st_size:
            yield sidecar


def require_offline_target(target: Path) -> None:
    if list(target_sidecars(target)):
        raise StoreError(
            "active_target_store",
            "Aurelia target has active SQLite sidecars; stop its owner before migration",
        )


def configure_connection(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=5000")


def initialize_store(connection: sqlite3.Connection) -> None:
    with connection:
        connection.executescript(
            f"""
            PRAGMA application_id={STORE_APPLICATION_ID};
            PRAGMA user_version={STORE_USER_VERSION};
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS imported_settings (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                source_application TEXT NOT NULL CHECK (source_application = 'jarvis'),
                source_instance_id TEXT,
                source_instance_name TEXT,
                activation_state TEXT NOT NULL CHECK (activation_state = 'staged'),
                payload_json TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                source_application TEXT NOT NULL CHECK (source_application = 'jarvis'),
                source_id TEXT NOT NULL,
                record_json TEXT NOT NULL,
                record_sha256 TEXT NOT NULL,
                UNIQUE(source_application, source_id)
            );
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                source_application TEXT NOT NULL CHECK (source_application = 'jarvis'),
                source_id TEXT NOT NULL,
                record_json TEXT NOT NULL,
                record_sha256 TEXT NOT NULL,
                UNIQUE(source_application, source_id)
            );
            CREATE TABLE IF NOT EXISTS source_mappings (
                source_application TEXT NOT NULL,
                domain TEXT NOT NULL CHECK (domain IN ('tasks', 'projects')),
                source_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                record_sha256 TEXT NOT NULL,
                PRIMARY KEY(source_application, domain, source_id),
                UNIQUE(domain, target_id)
            );
            CREATE TABLE IF NOT EXISTS import_receipts (
                receipt_id TEXT PRIMARY KEY,
                report_sha256 TEXT NOT NULL UNIQUE,
                source_settings_sha256 TEXT NOT NULL,
                source_database_sha256 TEXT NOT NULL,
                applied_at TEXT NOT NULL,
                settings_sha256 TEXT NOT NULL,
                tasks_sha256 TEXT NOT NULL,
                projects_sha256 TEXT NOT NULL
            );
            """
        )


def validate_store(connection: sqlite3.Connection) -> None:
    application_id = int(connection.execute("PRAGMA application_id").fetchone()[0])
    user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if application_id != STORE_APPLICATION_ID or user_version != STORE_USER_VERSION:
        raise StoreError("incompatible_target_store", "Target is not an Aurelia migration store v1")
    expected = {
        "metadata",
        "imported_settings",
        "tasks",
        "projects",
        "source_mappings",
        "import_receipts",
    }
    actual = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if not expected.issubset(actual):
        raise StoreError("incompatible_target_store", "Target store schema is incomplete")


def import_settings(connection: sqlite3.Connection, settings: dict[str, Any]) -> str:
    payload = canonical_json(settings)
    digest = sha256_bytes(payload.encode("utf-8"))
    identity = settings.get("source_identity", {})
    with connection:
        connection.execute(
            """
            INSERT INTO imported_settings(
                singleton, source_application, source_instance_id, source_instance_name,
                activation_state, payload_json, payload_sha256
            ) VALUES(1, 'jarvis', ?, ?, 'staged', ?, ?)
            ON CONFLICT(singleton) DO UPDATE SET
                source_application=excluded.source_application,
                source_instance_id=excluded.source_instance_id,
                source_instance_name=excluded.source_instance_name,
                activation_state='staged',
                payload_json=excluded.payload_json,
                payload_sha256=excluded.payload_sha256
            """,
            (identity.get("instance_id"), identity.get("instance_name"), payload, digest),
        )
    return digest


def import_domain(connection: sqlite3.Connection, domain: str, records: list[dict[str, Any]]) -> str:
    with connection:
        for record in records:
            source_id = record["source"]["id"]
            destination_id = target_id(domain, source_id)
            payload = canonical_json(record)
            digest = sha256_bytes(payload.encode("utf-8"))
            connection.execute(
                f"INSERT INTO {domain}(id, source_application, source_id, record_json, record_sha256) "
                "VALUES(?, 'jarvis', ?, ?, ?)",
                (destination_id, source_id, payload, digest),
            )
            connection.execute(
                """
                INSERT INTO source_mappings(
                    source_application, domain, source_id, target_id, record_sha256
                ) VALUES('jarvis', ?, ?, ?, ?)
                """,
                (domain, source_id, destination_id, digest),
            )
    return digest_value(records)


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        fsync_parent(path)
    finally:
        temporary.unlink(missing_ok=True)


def backup_name(manifest_path: Path) -> str:
    return f"{manifest_path.stem}.target.sqlite3"


def restore_pre_import(
    target: Path, target_existed: bool, backup_path: Path | None, backup_sha256: str | None
) -> None:
    require_offline_target(target)
    if target_existed:
        if backup_path is None or not backup_path.is_file() or sha256_file(backup_path) != backup_sha256:
            raise StoreError("invalid_backup", "Pre-import target backup is unavailable or changed")
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.restore")
        try:
            shutil.copy2(backup_path, temporary)
            os.chmod(temporary, 0o600)
            fsync_file(temporary)
            os.replace(temporary, target)
            fsync_parent(target)
        finally:
            temporary.unlink(missing_ok=True)
    else:
        unlink_durable(target)


def target_matches(target: Path, expected_sha256: str | None) -> bool:
    if expected_sha256 is None:
        return not target.exists()
    if not target.is_file():
        return False
    require_offline_target(target)
    return sha256_file(target) == expected_sha256


def require_pre_import_target(
    target: Path, target_existed: bool, pre_target_sha256: str | None
) -> None:
    if target_matches(target, pre_target_sha256 if target_existed else None):
        return
    raise StoreError(
        "target_hash_mismatch",
        "Aurelia target changed while Apply was preparing the migration",
    )


def apply_report(args: argparse.Namespace) -> dict[str, Any]:
    report_path = args.report.resolve()
    target = args.target.resolve()
    manifest_path = args.manifest.resolve()
    settings_path = args.settings.resolve()
    database_path = args.database.resolve()
    report, report_sha256 = load_json_snapshot(report_path, "migration report")
    validate_report(report)
    source = validate_source_hashes(report["source"], settings_path, database_path)
    require_distinct_paths(
        report=report_path,
        target=target,
        manifest=manifest_path,
        settings=settings_path,
        database=database_path,
    )
    if manifest_path.exists():
        raise StoreError("manifest_exists", "Backup manifest already exists")

    target.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    require_offline_target(target)
    target_existed = target.exists()
    if target_existed and not target.is_file():
        raise StoreError("invalid_target", "Aurelia target is not a regular file")
    pre_target_sha256 = sha256_file(target) if target_existed else None
    backup_path = manifest_path.with_name(backup_name(manifest_path)) if target_existed else None
    if backup_path is not None:
        require_distinct_paths(
            report=report_path,
            target=target,
            manifest=manifest_path,
            backup=backup_path,
            settings=settings_path,
            database=database_path,
        )
        if backup_path.exists():
            raise StoreError("backup_exists", "Target backup already exists")
        shutil.copy2(target, backup_path)
        os.chmod(backup_path, 0o600)
    backup_sha256 = sha256_file(backup_path) if backup_path is not None else None
    if backup_path is not None:
        fsync_file(backup_path)
        fsync_parent(backup_path)

    restored = False
    connection: sqlite3.Connection | None = None
    staging_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.apply")
    try:
        if target_existed:
            shutil.copy2(target, staging_path)
            os.chmod(staging_path, 0o600)
        connection = sqlite3.connect(staging_path)
        configure_connection(connection)
        if target_existed:
            validate_store(connection)
        else:
            initialize_store(connection)
            os.chmod(staging_path, 0o600)

        settings_digest = import_settings(connection, report["settings"])
        domain_digests = {
            domain: import_domain(connection, domain, report["domains"][domain]["records"])
            for domain in DOMAINS
        }
        applied_at = utc_now()
        receipt_id = str(uuid.uuid5(MIGRATION_NAMESPACE, f"receipt:{report_sha256}"))
        with connection:
            connection.execute(
                """
                INSERT INTO import_receipts(
                    receipt_id, report_sha256, source_settings_sha256, source_database_sha256,
                    applied_at, settings_sha256, tasks_sha256, projects_sha256
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt_id,
                    report_sha256,
                    source["settings_sha256"],
                    source["database_sha256"],
                    applied_at,
                    settings_digest,
                    domain_digests["tasks"],
                    domain_digests["projects"],
                ),
            )
        connection.execute("PRAGMA optimize")
        connection.close()
        connection = None
        require_offline_target(staging_path)
        source = validate_source_hashes(report["source"], settings_path, database_path)
        applied_target_sha256 = sha256_file(staging_path)
        manifest = {
            "format": MANIFEST_FORMAT,
            "version": FORMAT_VERSION,
            "status": "prepared",
            "created_at": applied_at,
            "target_path_sha256": resolved_path_hash(target),
            "target_existed": target_existed,
            "pre_target_sha256": pre_target_sha256,
            "backup_file": backup_path.name if backup_path is not None else None,
            "backup_sha256": backup_sha256,
            "staging_file": staging_path.name,
            "applied_target_sha256": applied_target_sha256,
            "report_sha256": report_sha256,
            "source": source,
        }
        write_json_atomic(manifest_path, manifest)
        require_pre_import_target(target, target_existed, pre_target_sha256)
        os.replace(staging_path, target)
        fsync_parent(target)
        manifest["status"] = "applied"
        write_json_atomic(manifest_path, manifest)
        return operation(
            "apply",
            "succeeded",
            source=source,
            target={
                "sha256": applied_target_sha256,
                "tasks": report["domains"]["tasks"]["accepted"],
                "projects": report["domains"]["projects"]["accepted"],
                "settings_activation": "staged",
            },
            manifest_sha256=sha256_file(manifest_path),
        )
    except (StoreError, sqlite3.Error, OSError) as exc:
        if connection is not None:
            connection.close()
        staging_path.unlink(missing_ok=True)
        try:
            restore_pre_import(target, target_existed, backup_path, backup_sha256)
            restored = True
        except (StoreError, OSError):
            restored = False
        if backup_path is not None and restored:
            unlink_durable(backup_path)
        if restored:
            unlink_durable(manifest_path)
        if isinstance(exc, StoreError):
            raise StoreError(exc.code, str(exc)) from ApplyFailure(restored)
        raise StoreError("apply_failed", "Aurelia import failed") from ApplyFailure(restored)


class ApplyFailure(Exception):
    """Carries whether an interrupted apply restored the target."""

    def __init__(self, restored: bool) -> None:
        super().__init__()
        self.restored = restored


def load_manifest(manifest_path: Path, target: Path) -> dict[str, Any]:
    manifest = load_json(manifest_path, "backup manifest")
    if manifest.get("format") != MANIFEST_FORMAT or manifest.get("version") != FORMAT_VERSION:
        raise StoreError("invalid_manifest", "Backup manifest format is unsupported")
    if manifest.get("status") not in ("prepared", "applied", "rolling_back", "rolled_back"):
        raise StoreError("invalid_manifest", "Backup manifest status is invalid")
    if (
        not valid_sha256(manifest.get("target_path_sha256"))
        or manifest["target_path_sha256"] != resolved_path_hash(target)
    ):
        raise StoreError("target_path_mismatch", "Manifest belongs to another target path")
    source = manifest.get("source")
    if (
        not isinstance(source, dict)
        or not valid_sha256(source.get("settings_sha256"))
        or not valid_sha256(source.get("database_sha256"))
        or not valid_sha256(manifest.get("report_sha256"))
        or not valid_sha256(manifest.get("applied_target_sha256"))
        or not isinstance(manifest.get("target_existed"), bool)
        or not isinstance(manifest.get("staging_file"), str)
        or not manifest["staging_file"]
        or Path(manifest["staging_file"]).name != manifest["staging_file"]
    ):
        raise StoreError("invalid_manifest", "Manifest source evidence is invalid")
    if manifest["target_existed"]:
        backup_file = manifest.get("backup_file")
        if (
            not valid_sha256(manifest.get("pre_target_sha256"))
            or not valid_sha256(manifest.get("backup_sha256"))
            or not isinstance(backup_file, str)
            or not backup_file
            or Path(backup_file).name != backup_file
        ):
            raise StoreError("invalid_manifest", "Manifest backup evidence is invalid")
    elif any(
        manifest.get(field) is not None
        for field in ("pre_target_sha256", "backup_file", "backup_sha256")
    ):
        raise StoreError("invalid_manifest", "Manifest has a backup for a new target")
    return manifest


def store_domain(connection: sqlite3.Connection, domain: str) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    for payload, digest in connection.execute(
        f"SELECT record_json, record_sha256 FROM {domain} "
        "WHERE source_application='jarvis' ORDER BY source_id ASC"
    ):
        if sha256_bytes(payload.encode("utf-8")) != digest:
            raise StoreError("target_digest_mismatch", f"Stored {domain} record was modified")
        try:
            record = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise StoreError("target_digest_mismatch", f"Stored {domain} JSON is invalid") from exc
        records.append(record)
    mapping_count = int(
        connection.execute(
            "SELECT COUNT(*) FROM source_mappings WHERE source_application='jarvis' AND domain=?",
            (domain,),
        ).fetchone()[0]
    )
    return records, mapping_count


def verify_store(args: argparse.Namespace) -> dict[str, Any]:
    target = args.target.resolve()
    manifest_path = args.manifest.resolve()
    require_distinct_paths(
        target=target,
        manifest=manifest_path,
        settings=args.settings,
        database=args.database,
    )
    manifest = load_manifest(manifest_path, target)
    if manifest["status"] != "applied":
        raise StoreError("already_rolled_back", "Migration has already been rolled back")
    source = validate_source_hashes(
        manifest["source"], args.settings.resolve(), args.database.resolve()
    )
    ensure_regular_file(target, "Aurelia target")
    require_offline_target(target)
    if sha256_file(target) != manifest.get("applied_target_sha256"):
        raise StoreError("target_hash_mismatch", "Aurelia target changed after apply")
    connection = sqlite3.connect(f"{target.as_uri()}?mode=ro", uri=True)
    configure_connection(connection)
    try:
        validate_store(connection)
        row = connection.execute(
            """
            SELECT settings_sha256, tasks_sha256, projects_sha256
            FROM import_receipts WHERE report_sha256=?
            """,
            (manifest["report_sha256"],),
        ).fetchone()
        if row is None:
            raise StoreError("missing_receipt", "Target has no receipt for this migration")
        settings_row = connection.execute(
            "SELECT payload_json, payload_sha256, activation_state FROM imported_settings WHERE singleton=1"
        ).fetchone()
        if settings_row is None or settings_row[2] != "staged":
            raise StoreError("settings_not_staged", "Imported settings are missing or unexpectedly active")
        if sha256_bytes(settings_row[0].encode("utf-8")) != settings_row[1] or settings_row[1] != row[0]:
            raise StoreError("target_digest_mismatch", "Stored settings were modified")

        counts: dict[str, int] = {}
        for index, domain in enumerate(DOMAINS, start=1):
            records, mappings = store_domain(connection, domain)
            if mappings != len(records) or digest_value(records) != row[index]:
                raise StoreError("target_digest_mismatch", f"Stored {domain} do not match the receipt")
            counts[domain] = len(records)
    finally:
        connection.close()
    source = validate_source_hashes(
        manifest["source"], args.settings.resolve(), args.database.resolve()
    )
    if sha256_file(target) != manifest.get("applied_target_sha256"):
        raise StoreError("target_hash_mismatch", "Aurelia target changed during verification")
    return operation(
        "verify",
        "succeeded",
        source=source,
        target={
            "sha256": manifest["applied_target_sha256"],
            "tasks": counts["tasks"],
            "projects": counts["projects"],
            "settings_activation": "staged",
        },
        manifest_sha256=sha256_file(manifest_path),
    )


def rollback_store(args: argparse.Namespace) -> dict[str, Any]:
    target = args.target.resolve()
    manifest_path = args.manifest.resolve()
    require_distinct_paths(
        target=target,
        manifest=manifest_path,
        settings=args.settings,
        database=args.database,
    )
    manifest = load_manifest(manifest_path, target)
    if manifest["status"] == "rolled_back":
        raise StoreError("already_rolled_back", "Migration has already been rolled back")
    source = validate_source_hashes(
        manifest["source"], args.settings.resolve(), args.database.resolve()
    )
    applied = target_matches(target, manifest["applied_target_sha256"])
    restored = target_matches(
        target,
        manifest["pre_target_sha256"] if manifest["target_existed"] else None,
    )
    if manifest["status"] == "applied" and not applied:
        raise StoreError(
            "target_hash_mismatch",
            "Aurelia target changed after apply; refusing to overwrite newer state",
        )
    if manifest["status"] in ("prepared", "rolling_back") and not (applied or restored):
        raise StoreError(
            "target_hash_mismatch",
            "Interrupted migration target does not match its applied or restored state",
        )

    staging_path = target.parent / manifest["staging_file"]
    if staging_path.exists():
        if (
            not staging_path.is_file()
            or sha256_file(staging_path) != manifest["applied_target_sha256"]
        ):
            raise StoreError(
                "staging_hash_mismatch",
                "Interrupted Apply staging file changed; refusing to remove it",
            )
        unlink_durable(staging_path)

    backup_path: Path | None = None
    backup_sha256 = manifest.get("backup_sha256")
    if manifest.get("target_existed"):
        backup_file = manifest.get("backup_file")
        if (
            not isinstance(backup_file, str)
            or Path(backup_file).name != backup_file
            or not valid_sha256(backup_sha256)
        ):
            raise StoreError("invalid_manifest", "Backup reference is invalid")
        backup_path = manifest_path.parent / backup_file
    if manifest["status"] != "rolling_back":
        manifest["status"] = "rolling_back"
        manifest["rollback_started_at"] = utc_now()
        write_json_atomic(manifest_path, manifest)
    if applied:
        restore_pre_import(
            target,
            bool(manifest.get("target_existed")),
            backup_path,
            backup_sha256 if isinstance(backup_sha256, str) else None,
        )
    restored_sha256 = sha256_file(target) if target.exists() else None
    if not target_matches(
        target,
        manifest["pre_target_sha256"] if manifest["target_existed"] else None,
    ):
        raise StoreError("restore_failed", "Rollback did not restore the recorded target state")
    source_error: StoreError | None = None
    try:
        source = validate_source_hashes(
            manifest["source"], args.settings.resolve(), args.database.resolve()
        )
    except StoreError as exc:
        source_error = exc
    manifest["status"] = "rolled_back"
    manifest["rolled_back_at"] = utc_now()
    manifest["restored_target_sha256"] = restored_sha256
    manifest["source_unchanged"] = source_error is None
    write_json_atomic(manifest_path, manifest)
    if source_error is not None:
        raise source_error
    return operation(
        "rollback",
        "succeeded",
        source=source,
        target={"exists": target.exists(), "sha256": restored_sha256},
        manifest_sha256=sha256_file(manifest_path),
    )


def common_paths(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--target", required=True, type=Path, help="Offline Aurelia SQLite store")
    parser.add_argument("--manifest", required=True, type=Path, help="Adjacent backup manifest")
    parser.add_argument("--settings", required=True, type=Path, help="Reviewed JARVIS settings.json")
    parser.add_argument("--database", required=True, type=Path, help="Reviewed JARVIS jarvis.sqlite3")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply, verify, or roll back a reviewed JARVIS dry run."
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)
    apply_parser = subparsers.add_parser("apply", help="Import into an offline Aurelia store")
    common_paths(apply_parser)
    apply_parser.add_argument("--report", required=True, type=Path, help="Ready dry-run report")
    for mode in ("verify", "rollback"):
        common_paths(subparsers.add_parser(mode, help=f"{mode.title()} the imported target"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.mode == "apply":
            result = apply_report(args)
        elif args.mode == "verify":
            result = verify_store(args)
        else:
            result = rollback_store(args)
    except StoreError as exc:
        cause = exc.__cause__
        restored = cause.restored if isinstance(cause, ApplyFailure) else None
        result = failed_operation(args.mode, exc, restored=restored)
    except (OSError, sqlite3.Error):
        result = failed_operation(args.mode, StoreError(
            "store_io_failed", "Could not access the offline Aurelia migration store or its files",
        ))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "succeeded" else 2


if __name__ == "__main__":
    raise SystemExit(main())
