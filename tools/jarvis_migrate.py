#!/usr/bin/env python3
"""Read-only JARVIS inspection and migration dry-run for Aurelia.

This first migration slice deliberately has no apply mode. It reads the source
preferences and SQLite database without mutating them, emits a deterministic
report, and blocks on inputs that cannot be migrated safely.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping


REPORT_FORMAT = "aurelia.jarvis-migration-report"
REPORT_VERSION = 1
SUPPORTED_DATABASE_USER_VERSION = 0
MAX_DOMAIN_RECORDS = 25_000
MAX_SQLITE_VALUE_BYTES = 16 * 1024 * 1024

TASK_COLUMNS = (
    "id",
    "title",
    "details",
    "state",
    "priority",
    "created_at",
    "updated_at",
    "due_at",
    "due_notified_at",
    "last_activity_at",
    "dedupe_key",
)
PROJECT_COLUMNS = (
    "id",
    "title",
    "summary",
    "status",
    "priority",
    "progress",
    "next_action",
    "tags_json",
    "accent",
    "pinned",
    "created_at",
    "updated_at",
    "last_activity_at",
)

TASK_STATES = frozenset({"open", "in_progress", "blocked", "done", "cancelled"})
PROJECT_STATES = frozenset({"planned", "active", "paused", "completed", "archived"})
PROJECT_ACCENTS = frozenset(
    {"slate", "blue", "cyan", "green", "amber", "orange", "red", "violet", "pink"}
)
ROOT_PERMISSIONS = frozenset({"list", "read", "compute"})
INTEGRATION_IDS = frozenset(
    {
        "angerona",
        "ollama",
        "tailscale",
        "signal",
        "mdns",
        "wake_on_lan",
        "ups",
        "ddc_ci",
        "vision",
        "backup",
        "openai",
    }
)
SENSITIVE_KEY = re.compile(
    r"(?:secret|token|password|credential|private[_-]?key|api[_-]?key|pin)", re.IGNORECASE
)

KNOWN_SETTINGS: dict[str, Any] = {
    "instance_name": None,
    "instance_id": None,
    "federation": {
        "enabled": None,
        "transport": None,
        "peer_urls": None,
        "compute_enabled": None,
        "data_enabled": None,
        "admin_capable": None,
        "require_target_approval": None,
        "shared_roots": [{"path": None, "permissions": None}],
    },
    "desktop": {
        "adaptive_dashboard_enabled": None,
        "gesture_control_enabled": None,
        "gesture_low_power_mode": None,
        "privacy_mode_enabled": None,
        "transparent_globe_enabled": None,
        "transparent_globe_size": None,
        "transparent_globe_position": None,
        "companion_layout_version": None,
    },
    "integrations": None,
}


class MigrationInputError(Exception):
    """The source could not be inspected safely."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
    except OSError as exc:
        raise MigrationInputError("Could not read a required JARVIS source file safely") from exc
    return digest.hexdigest()


def file_has_content(path: Path) -> bool:
    """Check a transient sidecar without an exists/stat race."""
    try:
        return path.stat().st_size > 0
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise MigrationInputError("Could not inspect the SQLite WAL safely") from exc


def digest_value(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def add_finding(
    findings: list[dict[str, str]], severity: str, code: str, location: str, message: str
) -> None:
    findings.append(
        {"severity": severity, "code": code, "location": location, "message": message}
    )


def report_status(findings: Iterable[Mapping[str, str]]) -> str:
    severities = {finding["severity"] for finding in findings}
    if "block" in severities:
        return "blocked"
    if "review" in severities:
        return "review_required"
    return "ready"


def valid_uuid(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError):
        return False


def valid_timestamp(value: Any, *, optional: bool = False) -> bool:
    if value is None:
        return optional
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def collect_sensitive_paths(value: Any, prefix: str = "settings") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}"
            if SENSITIVE_KEY.search(str(key)):
                found.append(path)
            else:
                found.extend(collect_sensitive_paths(child, path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(collect_sensitive_paths(child, f"{prefix}[{index}]"))
    return found


def collect_unknown_paths(value: Any, known: Any, prefix: str = "settings") -> list[str]:
    if not isinstance(value, dict) or not isinstance(known, dict):
        return []
    found: list[str] = []
    for key, child in value.items():
        path = f"{prefix}.{key}"
        if key not in known:
            found.append(path)
            continue
        child_known = known[key]
        if isinstance(child_known, dict):
            found.extend(collect_unknown_paths(child, child_known, path))
        elif (
            isinstance(child_known, list)
            and child_known
            and isinstance(child, list)
            and isinstance(child_known[0], dict)
        ):
            for index, item in enumerate(child):
                found.extend(collect_unknown_paths(item, child_known[0], f"{path}[{index}]"))
    return found


def expect_type(
    value: Any,
    expected: type | tuple[type, ...],
    location: str,
    findings: list[dict[str, str]],
    *,
    optional: bool = False,
) -> bool:
    if value is None and optional:
        return True
    if isinstance(value, bool) and expected is int:
        valid = False
    else:
        valid = isinstance(value, expected)
    if not valid:
        add_finding(findings, "block", "invalid_setting", location, "Unexpected value type")
    return valid


def inspect_settings(path: Path, findings: list[dict[str, str]]) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MigrationInputError("Could not read JARVIS settings safely") from exc
    if not isinstance(payload, dict):
        raise MigrationInputError("JARVIS settings must contain one JSON object")

    unknown = sorted(set(collect_unknown_paths(payload, KNOWN_SETTINGS)))
    sensitive = sorted(set(collect_sensitive_paths(payload)))
    for location in unknown:
        add_finding(
            findings,
            "review",
            "unknown_setting",
            location,
            "Unknown source setting was excluded from active Aurelia preferences",
        )
    for location in sensitive:
        add_finding(
            findings,
            "review",
            "sensitive_setting_excluded",
            location,
            "Potential secret was excluded and requires re-enrollment",
        )

    instance_name = payload.get("instance_name")
    if not (
        expect_type(instance_name, str, "settings.instance_name", findings)
        and 1 <= len(instance_name.strip()) <= 100
    ):
        add_finding(
            findings,
            "block",
            "invalid_instance_name",
            "settings.instance_name",
            "Instance name must contain 1-100 characters",
        )

    instance_id = payload.get("instance_id")
    if not valid_uuid(instance_id):
        add_finding(
            findings,
            "block",
            "invalid_instance_id",
            "settings.instance_id",
            "Source identity must be a canonical UUID",
        )

    federation = payload.get("federation", {})
    if not expect_type(federation, dict, "settings.federation", findings):
        federation = {}
    federation_policy: dict[str, Any] = {}
    bool_fields = (
        "enabled",
        "compute_enabled",
        "data_enabled",
        "admin_capable",
        "require_target_approval",
    )
    for field in bool_fields:
        value = federation.get(field)
        if expect_type(value, bool, f"settings.federation.{field}", findings):
            federation_policy[field] = value
    transport = federation.get("transport")
    if expect_type(transport, str, "settings.federation.transport", findings):
        federation_policy["transport"] = transport
    peer_urls = federation.get("peer_urls", [])
    if expect_type(peer_urls, list, "settings.federation.peer_urls", findings):
        if not all(isinstance(url, str) for url in peer_urls):
            add_finding(
                findings,
                "block",
                "invalid_peer_urls",
                "settings.federation.peer_urls",
                "Peer routes must be strings",
            )
        federation_policy["peer_route_count"] = len(peer_urls)
        if peer_urls:
            add_finding(
                findings,
                "review",
                "peer_reenrollment_required",
                "settings.federation.peer_urls",
                "Peer routes are hints only; trust must be re-enrolled",
            )

    shared_roots = federation.get("shared_roots", [])
    root_report: list[dict[str, Any]] = []
    if expect_type(shared_roots, list, "settings.federation.shared_roots", findings):
        for index, root in enumerate(shared_roots):
            location = f"settings.federation.shared_roots[{index}]"
            if not isinstance(root, dict):
                add_finding(findings, "block", "invalid_shared_root", location, "Root must be an object")
                continue
            raw_path = root.get("path")
            permissions = root.get("permissions")
            if not isinstance(raw_path, str) or not raw_path:
                add_finding(findings, "block", "invalid_shared_root", location, "Root path is invalid")
                continue
            if not (
                isinstance(permissions, list)
                and permissions
                and all(isinstance(item, str) and item in ROOT_PERMISSIONS for item in permissions)
            ):
                add_finding(
                    findings,
                    "block",
                    "invalid_root_permissions",
                    f"{location}.permissions",
                    "Root permissions must be a non-empty list of list/read/compute",
                )
                continue
            resolved = Path(raw_path).expanduser()
            try:
                available = resolved.resolve().is_dir()
            except OSError:
                available = False
            root_report.append(
                {
                    "source_index": index,
                    "path_sha256": sha256_bytes(raw_path.encode("utf-8")),
                    "available": available,
                    "permissions": sorted(set(permissions)),
                    "requires_approval": True,
                }
            )
            add_finding(
                findings,
                "review",
                "root_approval_required" if available else "missing_root",
                location,
                "Workspace root must be approved again"
                if available
                else "Workspace root is unavailable and was not created",
            )

    desktop = payload.get("desktop", {})
    if not expect_type(desktop, dict, "settings.desktop", findings):
        desktop = {}
    desktop_report: dict[str, Any] = {}
    for field in (
        "adaptive_dashboard_enabled",
        "gesture_control_enabled",
        "gesture_low_power_mode",
        "privacy_mode_enabled",
        "transparent_globe_enabled",
    ):
        # Older JARVIS preference files predate privacy mode. JARVIS loads them with it disabled.
        value = desktop.get(field, False) if field == "privacy_mode_enabled" else desktop.get(field)
        if expect_type(value, bool, f"settings.desktop.{field}", findings):
            desktop_report[field] = value
    for field in ("transparent_globe_size", "companion_layout_version"):
        value = desktop.get(field)
        if expect_type(value, int, f"settings.desktop.{field}", findings):
            desktop_report[field] = value
    position = desktop.get("transparent_globe_position")
    if expect_type(position, str, "settings.desktop.transparent_globe_position", findings):
        desktop_report["transparent_globe_position"] = position

    integrations = payload.get("integrations", {})
    integration_report: dict[str, bool] = {}
    if expect_type(integrations, dict, "settings.integrations", findings):
        for key, value in sorted(integrations.items()):
            if key not in INTEGRATION_IDS:
                add_finding(
                    findings,
                    "review",
                    "unknown_setting",
                    f"settings.integrations.{key}",
                    "Unknown integration was excluded from active Aurelia preferences",
                )
                continue
            if not isinstance(value, bool):
                add_finding(
                    findings,
                    "block",
                    "invalid_integration_toggle",
                    f"settings.integrations.{key}",
                    "Integration toggle must be boolean",
                )
                continue
            integration_report[str(key)] = value

    return {
        "source_identity": {
            "application": "jarvis",
            "instance_id": instance_id if isinstance(instance_id, str) else None,
            "instance_name": instance_name if isinstance(instance_name, str) else None,
            "activate_as_aurelia_identity": False,
        },
        "federation_policy": federation_policy,
        "shared_roots": root_report,
        "desktop": desktop_report,
        "integrations": integration_report,
        "unknown_fields": unknown,
        "excluded_sensitive_fields": sensitive,
    }


def row_error(location: str, code: str, message: str) -> dict[str, str]:
    return {"location": location, "code": code, "message": message}


def validate_task(row: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    errors: list[dict[str, str]] = []
    task_id = row["id"]
    if not valid_uuid(task_id):
        errors.append(row_error("id", "invalid_uuid", "Task ID must be a canonical UUID"))
    title = row["title"]
    if not isinstance(title, str) or not 1 <= len(title) <= 300:
        errors.append(row_error("title", "invalid_text", "Task title must contain 1-300 characters"))
    details = row["details"]
    if not isinstance(details, str) or len(details) > 10_000:
        errors.append(row_error("details", "invalid_text", "Task details exceed the target limit"))
    if row["state"] not in TASK_STATES:
        errors.append(row_error("state", "invalid_state", "Unsupported task state"))
    priority = row["priority"]
    if isinstance(priority, bool) or not isinstance(priority, int) or not 1 <= priority <= 5:
        errors.append(row_error("priority", "invalid_number", "Task priority must be 1-5"))
    for field in ("created_at", "updated_at", "last_activity_at"):
        if not valid_timestamp(row[field]):
            errors.append(row_error(field, "invalid_timestamp", "Timestamp must include a timezone"))
    for field in ("due_at", "due_notified_at"):
        if not valid_timestamp(row[field], optional=True):
            errors.append(row_error(field, "invalid_timestamp", "Optional timestamp is invalid"))
    dedupe_key = row["dedupe_key"]
    if dedupe_key is not None and (not isinstance(dedupe_key, str) or len(dedupe_key) > 200):
        errors.append(row_error("dedupe_key", "invalid_text", "Task dedupe key exceeds the limit"))
    if errors:
        return None, errors
    return (
        {
            "schema": "aurelia.task.v1",
            "source": {"application": "jarvis", "id": task_id},
            "title": title,
            "details": details,
            "state": row["state"],
            "priority": priority,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "due_at": row["due_at"],
            "due_notified_at": row["due_notified_at"],
            "last_activity_at": row["last_activity_at"],
            "dedupe_key": dedupe_key,
        },
        [],
    )


def validate_project(
    row: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    errors: list[dict[str, str]] = []
    project_id = row["id"]
    if not valid_uuid(project_id):
        errors.append(row_error("id", "invalid_uuid", "Project ID must be a canonical UUID"))
    for field, maximum, allow_empty in (
        ("title", 200, False),
        ("summary", 10_000, True),
        ("next_action", 500, True),
    ):
        value = row[field]
        if not isinstance(value, str) or len(value) > maximum or (not allow_empty and not value):
            errors.append(row_error(field, "invalid_text", f"Project {field} is invalid"))
    if row["status"] not in PROJECT_STATES:
        errors.append(row_error("status", "invalid_state", "Unsupported project status"))
    for field, minimum, maximum in (("priority", 1, 5), ("progress", 0, 100)):
        value = row[field]
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            errors.append(row_error(field, "invalid_number", f"Project {field} is out of range"))
    if row["accent"] not in PROJECT_ACCENTS:
        errors.append(row_error("accent", "invalid_accent", "Unsupported project accent"))
    if row["pinned"] not in (0, 1):
        errors.append(row_error("pinned", "invalid_boolean", "Project pinned must be 0 or 1"))
    for field in ("created_at", "updated_at", "last_activity_at"):
        if not valid_timestamp(row[field]):
            errors.append(row_error(field, "invalid_timestamp", "Timestamp must include a timezone"))
    tags: Any = None
    try:
        tags = json.loads(row["tags_json"])
    except (TypeError, json.JSONDecodeError):
        errors.append(row_error("tags_json", "invalid_json", "Project tags are not valid JSON"))
    if tags is not None and (
        not isinstance(tags, list)
        or len(tags) > 20
        or not all(isinstance(tag, str) and 1 <= len(tag) <= 40 for tag in tags)
    ):
        errors.append(row_error("tags_json", "invalid_tags", "Project tags are invalid"))
    if row["status"] == "completed" and row["progress"] != 100:
        errors.append(
            row_error("progress", "invalid_completed_progress", "Completed project must be at 100")
        )
    if errors:
        return None, errors
    return (
        {
            "schema": "aurelia.project.v1",
            "source": {"application": "jarvis", "id": project_id},
            "title": row["title"],
            "summary": row["summary"],
            "status": row["status"],
            "priority": row["priority"],
            "progress": row["progress"],
            "next_action": row["next_action"],
            "tags": tags,
            "accent": row["accent"],
            "pinned": bool(row["pinned"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_activity_at": row["last_activity_at"],
        },
        [],
    )


def inspect_domain(
    connection: sqlite3.Connection,
    table: str,
    columns: tuple[str, ...],
    validator: Any,
    findings: list[dict[str, str]],
    *,
    include_records: bool,
) -> dict[str, Any]:
    table_info = list(connection.execute(f"PRAGMA table_info({table})"))
    actual_columns = [row[1] for row in table_info]
    missing = sorted(set(columns) - set(actual_columns))
    extra = sorted(set(actual_columns) - set(columns))
    if missing:
        add_finding(
            findings,
            "block",
            "missing_database_columns",
            f"database.{table}",
            f"Missing required columns: {', '.join(missing)}",
        )
    if extra:
        add_finding(
            findings,
            "review",
            "unknown_database_columns",
            f"database.{table}",
            f"Unknown columns were excluded: {', '.join(extra)}",
        )
    if missing:
        return {"seen": 0, "accepted": 0, "rejected": 0, "records_sha256": digest_value([])}

    row_count = int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    if row_count > MAX_DOMAIN_RECORDS:
        add_finding(
            findings,
            "block",
            "domain_record_limit",
            f"database.{table}",
            f"Source has {row_count} rows; this migration slice supports at most {MAX_DOMAIN_RECORDS}",
        )
        return {
            "seen": row_count,
            "accepted": 0,
            "rejected": row_count,
            "records_sha256": digest_value([]),
        }

    query = f"SELECT {', '.join(columns)} FROM {table} ORDER BY id ASC"
    records: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    rows = list(connection.execute(query))
    for index, row in enumerate(rows):
        data = dict(row)
        source_id = data.get("id")
        source_ref = source_id if isinstance(source_id, str) else f"row-{index}"
        if isinstance(source_id, str) and source_id in seen_ids:
            errors = [row_error("id", "duplicate_source_id", "Source ID occurs more than once")]
        else:
            if isinstance(source_id, str):
                seen_ids.add(source_id)
            record, errors = validator(data)
            if record is not None:
                records.append(record)
                continue
        rejected.append(
            {
                "source_ref_sha256": sha256_bytes(str(source_ref).encode("utf-8")),
                "errors": errors,
            }
        )
        add_finding(
            findings,
            "block",
            "rejected_source_record",
            f"database.{table}[{index}]",
            "Source record failed target validation",
        )

    result: dict[str, Any] = {
        "seen": len(rows),
        "accepted": len(records),
        "rejected": len(rejected),
        "records_sha256": digest_value(records),
    }
    if rejected:
        result["rejections"] = rejected
    if include_records:
        result["records"] = records
    return result


def inspect_database(
    path: Path, findings: list[dict[str, str]], *, include_records: bool
) -> tuple[int | None, dict[str, Any]]:
    wal_path = Path(f"{path}-wal")
    if file_has_content(wal_path):
        add_finding(
            findings,
            "block",
            "active_wal",
            "database",
            "A non-empty SQLite WAL is present; stop JARVIS or use a consistent snapshot",
        )
        return None, {
            "tasks": {"seen": 0, "accepted": 0, "rejected": 0, "records_sha256": digest_value([])},
            "projects": {"seen": 0, "accepted": 0, "rejected": 0, "records_sha256": digest_value([])},
        }

    try:
        uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise MigrationInputError("Could not open the JARVIS database read-only") from exc
    connection.row_factory = sqlite3.Row
    if hasattr(connection, "setlimit"):
        connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_SQLITE_VALUE_BYTES)
    try:
        user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if user_version > SUPPORTED_DATABASE_USER_VERSION:
            add_finding(
                findings,
                "block",
                "newer_database_schema",
                "database.user_version",
                f"Source schema {user_version} is newer than supported schema 0",
            )
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('tasks','projects')"
            )
        }
        for table in ("tasks", "projects"):
            if table not in tables:
                add_finding(
                    findings,
                    "block",
                    "missing_database_table",
                    f"database.{table}",
                    "Required source table is missing",
                )
        tasks = (
            inspect_domain(
                connection,
                "tasks",
                TASK_COLUMNS,
                validate_task,
                findings,
                include_records=include_records,
            )
            if "tasks" in tables
            else {"seen": 0, "accepted": 0, "rejected": 0, "records_sha256": digest_value([])}
        )
        projects = (
            inspect_domain(
                connection,
                "projects",
                PROJECT_COLUMNS,
                validate_project,
                findings,
                include_records=include_records,
            )
            if "projects" in tables
            else {"seen": 0, "accepted": 0, "rejected": 0, "records_sha256": digest_value([])}
        )
        return user_version, {"tasks": tasks, "projects": projects}
    except sqlite3.Error as exc:
        raise MigrationInputError("Could not inspect the JARVIS database safely") from exc
    finally:
        connection.close()


def build_report(mode: str, settings_path: Path, database_path: Path) -> dict[str, Any]:
    for label, path in (("settings", settings_path), ("database", database_path)):
        if not path.is_file():
            raise MigrationInputError(f"Required JARVIS {label} file is unavailable")

    settings_before = sha256_file(settings_path)
    database_before = sha256_file(database_path)
    findings: list[dict[str, str]] = []
    settings = inspect_settings(settings_path, findings)
    user_version, domains = inspect_database(
        database_path, findings, include_records=mode == "dry-run"
    )

    if sha256_file(settings_path) != settings_before:
        add_finding(
            findings,
            "block",
            "source_changed_during_read",
            "settings",
            "Settings changed during inspection; retry from a stable snapshot",
        )
    if sha256_file(database_path) != database_before:
        add_finding(
            findings,
            "block",
            "source_changed_during_read",
            "database",
            "Database changed during inspection; retry from a stable snapshot",
        )
    wal_path = Path(f"{database_path}-wal")
    if file_has_content(wal_path):
        add_finding(
            findings,
            "block",
            "source_changed_during_read",
            "database",
            "A SQLite WAL appeared during inspection; retry from a stable snapshot",
        )

    findings.sort(key=lambda item: (item["severity"], item["code"], item["location"], item["message"]))
    return {
        "format": REPORT_FORMAT,
        "version": REPORT_VERSION,
        "mode": mode,
        "status": report_status(findings),
        "source": {
            "application": "jarvis",
            "settings_sha256": settings_before,
            "database_sha256": database_before,
            "database_user_version": user_version,
            "read_only": True,
        },
        "settings": settings,
        "domains": domains,
        "findings": findings,
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect JARVIS state for a read-only Aurelia migration dry run."
    )
    parser.add_argument("mode", choices=("inspect", "dry-run"))
    parser.add_argument("--settings", required=True, type=Path, help="Path to JARVIS settings.json")
    parser.add_argument("--database", required=True, type=Path, help="Path to jarvis.sqlite3")
    parser.add_argument("--pretty", action="store_true", help="Indent the JSON report")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        report = build_report(args.mode, args.settings.resolve(), args.database.resolve())
    except MigrationInputError as exc:
        report = {
            "format": REPORT_FORMAT,
            "version": REPORT_VERSION,
            "mode": args.mode,
            "status": "blocked",
            "source": {"application": "jarvis", "read_only": True},
            "settings": {},
            "domains": {},
            "findings": [
                {
                    "severity": "block",
                    "code": "source_unreadable",
                    "location": "source",
                    "message": str(exc),
                }
            ],
        }
    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None, sort_keys=True))
    return 0 if report["status"] == "ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
