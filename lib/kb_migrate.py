"""Deterministic one-shot migrations for legacy Byteworker KB formats."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from dreaming_control import configure as configure_dreaming
from dreaming_scheduler import status as dreaming_status
from kb_mutation import MutationError, migrate_dashboard
from source_profiles import (
    PROFILE_SCHEMA_V1,
    PROFILE_SCHEMA_V2,
    save_profiles,
    validate_profile,
)


MIGRATE_SCHEMA = "byteworker-kb-migrate/v1"


def migrate_aeolus_v1_to_v2(profile: Mapping[str, Any]) -> dict[str, Any]:
    """Convert an Aeolus v1 source profile dict into a validated v2 profile."""
    if not isinstance(profile, Mapping):
        raise ValueError("source profile 必须是 JSON 对象")
    if profile.get("schema_version") != PROFILE_SCHEMA_V1:
        raise ValueError("仅支持迁移 byteworker-source-profile/v1")
    if str(profile.get("source_type", "")).strip() != "aeolus":
        raise ValueError(f"不支持迁移 v1 source_type={profile.get('source_type')}")
    converted = {
        "schema_version": PROFILE_SCHEMA_V2,
        "source_type": "aeolus",
        "source_uid": profile.get("source_uid"),
        "source_url": profile.get("source_url"),
        "title": profile.get("title"),
        "selector": profile.get("coordinates"),
        "capture_policy": profile.get("capture"),
        "routine": profile.get("routine"),
    }
    return validate_profile(converted)


def _scan_legacy_profiles(kb: Path) -> list[tuple[Path, dict[str, Any]]]:
    root = kb / "sources"
    if not root.is_dir():
        return []
    legacy: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(root.glob("*.json")):
        if path.is_symlink() or not path.is_file():
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, Mapping) and raw.get("schema_version") == PROFILE_SCHEMA_V1:
            legacy.append((path, migrate_aeolus_v1_to_v2(raw)))
    return legacy


def migrate_kb(
    kb: Path,
    *,
    skill_root: Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Migrate legacy Aeolus v1 profiles and legacy dashboard.md in one KB."""
    kb = kb.expanduser().resolve()
    skill_root = skill_root.expanduser().resolve()

    legacy_profiles = _scan_legacy_profiles(kb)
    actions: list[dict[str, Any]] = []

    if legacy_profiles:
        profile_paths = [str(path.relative_to(kb)) for path, _ in legacy_profiles]
        if dry_run:
            actions.append(
                {
                    "kind": "source_profile_v1_to_v2",
                    "status": "planned",
                    "paths": profile_paths,
                    "count": len(legacy_profiles),
                }
            )
        else:
            receipts = save_profiles(
                kb,
                [item for _, item in legacy_profiles],
                skill_root=skill_root,
            )
            actions.append(
                {
                    "kind": "source_profile_v1_to_v2",
                    "status": "migrated",
                    "paths": profile_paths,
                    "count": len(receipts),
                    "commit": receipts[0].get("commit", "") if receipts else "",
                }
            )

    dashboard_path = kb / "dashboard.md"
    if dashboard_path.exists():
        try:
            dashboard_result = migrate_dashboard(kb, skill_root, apply=not dry_run)
        except MutationError as exc:
            actions.append(
                {
                    "kind": "dashboard_legacy_to_settings",
                    "status": "failed",
                    "error": {"code": exc.code, "message": str(exc)},
                }
            )
            return {
                "schema_version": MIGRATE_SCHEMA,
                "kb": str(kb),
                "dry_run": dry_run,
                "status": "failed",
                "actions": actions,
            }
        actions.append(
            {
                "kind": "dashboard_legacy_to_settings",
                "status": "planned" if dry_run else dashboard_result.get("status", "migrated"),
                "result": dashboard_result,
            }
        )

    legacy_report = kb / "state" / "report_automation.json"
    if legacy_report.is_file():
        try:
            raw_report = json.loads(legacy_report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw_report = {}
        if isinstance(raw_report, Mapping) and raw_report.get("decision") == "enabled":
            current_dreaming = dreaming_status(kb)
            owner = (
                current_dreaming.get("report_owner", {}).get("owner", "")
                if isinstance(current_dreaming.get("report_owner"), Mapping)
                else ""
            )
            tz = str(raw_report.get("timezone", "")).strip() or "Asia/Shanghai"
            if owner != "dreaming":
                if dry_run:
                    actions.append(
                        {
                            "kind": "report_automation_timezone_sync",
                            "status": "planned",
                            "timezone": tz,
                        }
                    )
                else:
                    configure_dreaming(kb, timezone_name=tz)
                    actions.append(
                        {
                            "kind": "report_automation_timezone_sync",
                            "status": "migrated",
                            "timezone": tz,
                        }
                    )

    status = "noop" if not actions else ("planned" if dry_run else "migrated")
    return {
        "schema_version": MIGRATE_SCHEMA,
        "kb": str(kb),
        "dry_run": dry_run,
        "status": status,
        "actions": actions,
    }
