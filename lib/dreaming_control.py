"""Configuration, enable/disable, harness registration, and report ownership for Dreaming."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dreaming_reports import MORNING_CUTOFF
from dreaming_run_log import DEFAULT_MAX_FILE_BYTES, DEFAULT_RETENTION_DAYS, logging_config
from dreaming_schedule import next_due_for_job, schedule_time
from dreaming_state import (
    STATE_SCHEMA,
    DreamingError,
    atomic_write_json,
    build_job,
    empty_state,
    load_state_unlocked,
    parse_time,
    state_lock,
    state_path,
    utc_iso,
)
from report_owner import report_owner_lock


JOBS = ("process", "morning", "daily", "weekly", "maintenance", "recovery")
CAPABILITY_TOUR_VERSION = "byteworker-dreaming-tour/v1"
PROCESS_SCHEDULE_KINDS = {"interval", "daily_time", "every_n_days"}
RUNTIME_NOTICE = (
    "Dreaming 会产生额外网络、模型和本地存储开销。若要按时运行，"
    "本地机器必须保持开机、唤醒、联网，并允许宿主执行本地任务；"
    "休眠或关机期间只能在恢复后补跑。"
)
_state_lock = state_lock


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return utc_iso(value)


def _parse_time(value: object) -> datetime | None:
    return parse_time(value)


_job = build_job


def _log_settings(value: Any) -> dict[str, int]:
    return logging_config(value)


def _lease_active(lease: Any, now: datetime) -> bool:
    if not isinstance(lease, Mapping):
        return False
    expires = _parse_time(lease.get("expires_at"))
    return expires is not None and expires > now


def _empty_state(now: datetime) -> dict[str, Any]:
    return empty_state(now)


def _load_unlocked(kb: Path, now: datetime) -> dict[str, Any]:
    return load_state_unlocked(kb, now)


def _atomic_write(path: Path, value: Mapping[str, Any]) -> None:
    payload = dict(value)
    if path.name == "state.json" and payload.get("schema_version") == STATE_SCHEMA:
        payload["state_revision"] = int(payload.get("state_revision", 0)) + 1
    atomic_write_json(path, payload)


def _status_value(state: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    from dreaming_scheduler import _status_value as scheduler_status_value
    return scheduler_status_value(state, now)


def status(kb: Path, *, now: datetime | None = None) -> dict[str, Any]:
    from dreaming_scheduler import status as scheduler_status
    return scheduler_status(kb, now=now)


def _timezone(value: str) -> ZoneInfo:
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            f"无效 timezone: {value}",
        ) from exc


def _positive(value: int, field: str) -> int:
    if value <= 0:
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            f"{field} 必须大于 0。",
        )
    return value


def _harness_preferences(
    previous: Mapping[str, Any],
    *,
    wake_interval_minutes: int | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    old = previous.get("harness_preferences")
    old = old if isinstance(old, Mapping) else {}
    resolved_interval = (
        wake_interval_minutes
        if wake_interval_minutes is not None
        else int(old.get("wake_interval_minutes", 120))
    )
    if resolved_interval < 5:
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            "本地任务唤醒间隔不能短于 5 分钟。",
        )
    resolved_model = (
        str(model).strip() if model is not None else str(old.get("model", "")).strip()
    )
    lowered = resolved_model.lower()
    if (
        len(resolved_model) > 80
        or "\n" in resolved_model
        or "\r" in resolved_model
        or any(token in lowered for token in ("token", "secret", "cookie"))
    ):
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            "任务模型名称不能包含换行、凭据词或超过 80 字符。",
        )
    return {
        "wake_interval_minutes": resolved_interval,
        "model": resolved_model,
    }


def _process_schedule(
    *,
    kind: str,
    interval_minutes: int | None,
    at_time: str | None,
    every_days: int | None,
    anchor_date: str | None,
    local_now: datetime,
) -> dict[str, Any]:
    if kind not in PROCESS_SCHEDULE_KINDS:
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            "process schedule kind 必须是 interval、daily_time 或 every_n_days。",
        )
    if kind == "interval":
        minutes = _positive(
            interval_minutes if interval_minutes is not None else 120,
            "process_interval_minutes",
        )
        return {"kind": kind, "minutes": minutes}
    clock = at_time or "22:00"
    schedule_time(clock)
    if kind == "daily_time":
        return {"kind": kind, "time": clock}
    days = _positive(every_days if every_days is not None else 2, "process_every_days")
    anchor = anchor_date or local_now.date().isoformat()
    try:
        datetime.strptime(anchor, "%Y-%m-%d")
    except ValueError as exc:
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            f"process anchor_date 必须是 YYYY-MM-DD: {anchor}",
        ) from exc
    return {
        "kind": kind,
        "days": days,
        "time": clock,
        "anchor_date": anchor,
    }


def _validated_process_schedule(
    value: Mapping[str, Any],
    *,
    local_now: datetime,
) -> dict[str, Any]:
    return _process_schedule(
        kind=str(value.get("kind", "")),
        interval_minutes=(
            int(value["minutes"]) if isinstance(value.get("minutes"), int) else None
        ),
        at_time=str(value.get("time", "")) or None,
        every_days=(
            int(value["days"]) if isinstance(value.get("days"), int) else None
        ),
        anchor_date=str(value.get("anchor_date", "")) or None,
        local_now=local_now,
    )


def _report_owner_conflict(kb: Path) -> bool:
    path = kb.resolve() / "state" / "report_automation.json"
    if not path.is_file():
        return False
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    if not isinstance(value, Mapping) or value.get("decision") != "configured":
        return False
    return any(
        isinstance(value.get(kind), Mapping) and value[kind].get("enabled")
        for kind in ("daily", "weekly")
    )


def _legacy_report_state(kb: Path) -> dict[str, Any] | None:
    path = kb.resolve() / "state" / "report_automation.json"
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DreamingError(
            "DREAMING_REPORT_OWNER_CONFLICT",
            "旧 report automation 状态损坏，拒绝迁移。",
        ) from exc
    return value if isinstance(value, dict) else None


def enable(
    kb: Path,
    *,
    harness: str,
    timezone_name: str,
    acknowledge_machine_runtime: bool,
    acknowledge_capability_tour: bool = False,
    acknowledge_schedule: bool = False,
    environment: str = "local",
    process_kind: str | None = None,
    process_interval_minutes: int | None = None,
    process_time: str | None = None,
    process_every_days: int | None = None,
    morning_time: str | None = None,
    daily_time: str | None = None,
    weekly_weekday: int | None = None,
    weekly_time: str | None = None,
    maintenance_time: str | None = None,
    recovery_interval_minutes: int | None = None,
    log_retention_days: int | None = None,
    harness_wake_interval_minutes: int | None = None,
    harness_model: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    if not acknowledge_capability_tour:
        raise DreamingError(
            "DREAMING_CAPABILITY_TOUR_REQUIRED",
            "启用 Dreaming 前必须先向用户完整介绍能力、授权、成本和边界。",
            hint="读取 references/dreaming-onboarding.md，完成导览并取得用户明确确认。",
        )
    if not acknowledge_machine_runtime:
        raise DreamingError(
            "DREAMING_RUNTIME_ACK_REQUIRED",
            "启用 Dreaming 前必须确认机器运行要求和额外开销。",
            hint=RUNTIME_NOTICE,
        )
    if not acknowledge_schedule:
        raise DreamingError(
            "DREAMING_SCHEDULE_ACK_REQUIRED",
            "启用 Dreaming 前必须先向用户展示并确认完整运行计划。",
            hint="先运行 dreaming configure/status 核对 process、morning、maintenance、recovery。",
        )
    if not harness.strip() or environment != "local":
        raise DreamingError(
            "DREAMING_CONFIG_INVALID",
            "harness 不能为空，environment 必须为 local。",
        )
    _timezone(timezone_name)
    current = now or _now()
    zone = _timezone(timezone_name)
    with _state_lock(kb):
        previous = _load_unlocked(kb, current)
        if _lease_active(previous.get("active_lease"), current):
            raise DreamingError(
                "DREAMING_BUSY",
                "Dreaming job 正在运行，不能修改启用配置。",
                hint="等待当前 job 完成或租约过期后重试。",
            )
        previous_jobs = previous.get("jobs")
        previous_jobs = previous_jobs if isinstance(previous_jobs, Mapping) else {}
        previous_process = previous_jobs.get("process")
        previous_process_schedule = (
            previous_process.get("schedule")
            if isinstance(previous_process, Mapping)
            and isinstance(previous_process.get("schedule"), Mapping)
            else {"kind": "interval", "minutes": 120}
        )
        def previous_schedule(name: str, fallback: Mapping[str, Any]) -> Mapping[str, Any]:
            raw = previous_jobs.get(name)
            schedule = raw.get("schedule") if isinstance(raw, Mapping) else None
            return schedule if isinstance(schedule, Mapping) else fallback

        morning_schedule = previous_schedule(
            "morning", {"kind": "weekday_time", "time": "08:30"}
        )
        daily_schedule = previous_schedule(
            "daily", {"kind": "weekday_time", "time": "20:30"}
        )
        weekly_schedule = previous_schedule(
            "weekly",
            {"kind": "weekly_time", "weekday": 0, "time": "09:30"},
        )
        maintenance_schedule = previous_schedule(
            "maintenance", {"kind": "weekday_time", "time": "03:30"}
        )
        recovery_schedule = previous_schedule(
            "recovery", {"kind": "interval", "minutes": 240}
        )
        resolved_morning_time = morning_time or str(morning_schedule.get("time", "08:30"))
        resolved_daily_time = daily_time or str(daily_schedule.get("time", "20:30"))
        resolved_weekly_time = weekly_time or str(weekly_schedule.get("time", "09:30"))
        resolved_weekly_weekday = (
            weekly_weekday
            if weekly_weekday is not None
            else int(weekly_schedule.get("weekday", 0))
        )
        resolved_maintenance_time = maintenance_time or str(
            maintenance_schedule.get("time", "03:30")
        )
        resolved_recovery_minutes = (
            recovery_interval_minutes
            if recovery_interval_minutes is not None
            else int(recovery_schedule.get("minutes", 240))
        )
        if morning_time is not None and schedule_time(morning_time) >= MORNING_CUTOFF:
            raise DreamingError("DREAMING_CONFIG_INVALID", "晨报的计划时间必须早于本地 12:00。")
        for clock_value in (
            resolved_morning_time,
            resolved_daily_time,
            resolved_weekly_time,
            resolved_maintenance_time,
        ):
            schedule_time(clock_value)
        if resolved_weekly_weekday not in range(7):
            raise DreamingError(
                "DREAMING_CONFIG_INVALID",
                "weekly_weekday 必须是 0..6，0 表示周一。",
            )
        _positive(resolved_recovery_minutes, "recovery_interval_minutes")
        if (
            process_kind is None
            and process_interval_minutes is None
            and process_time is None
            and process_every_days is None
        ):
            process_schedule = _validated_process_schedule(
                previous_process_schedule,
                local_now=current.astimezone(zone),
            )
        else:
            inferred_kind = process_kind or (
                "interval" if process_interval_minutes is not None else "daily_time"
            )
            process_schedule = _process_schedule(
                kind=inferred_kind,
                interval_minutes=process_interval_minutes,
                at_time=process_time,
                every_days=process_every_days,
                anchor_date=None,
                local_now=current.astimezone(zone),
            )
        previous_logging = previous.get("logging")
        previous_logging = (
            previous_logging if isinstance(previous_logging, Mapping) else {}
        )
        log_config = logging_config(
            retention_days=(
                log_retention_days
                if log_retention_days is not None
                else int(
                    previous_logging.get(
                        "retention_days",
                        DEFAULT_RETENTION_DAYS,
                    )
                )
            ),
            max_file_bytes=int(
                previous_logging.get("max_file_bytes", DEFAULT_MAX_FILE_BYTES)
            ),
        )
        value = _empty_state(current)
        if "maintenance_issues" in previous:
            value["maintenance_issues"] = previous["maintenance_issues"]
        for field in (
            "grants",
            "runs",
            "cursors",
            "gaps",
            "receipt_index",
            "source_checkpoints",
            "actions",
            "report_owner",
            "outbox",
            "report_dependencies",
            "foreground_sessions",
        ):
            previous_value = previous.get(field)
            if isinstance(previous_value, Mapping):
                value[field] = dict(previous_value)
        previous_harness = previous.get("harness")
        if (
            isinstance(previous_harness, Mapping)
            and previous.get("owner_harness") == harness.strip()
        ):
            harness_state = dict(previous_harness)
        else:
            harness_state = {
                "status": "pending",
                "task_id": "",
                "registered_at": None,
                "last_tick_at": None,
            }
        value.update(
            {
                "enabled": True,
                "enabled_at": _iso(current),
                "disabled_at": None,
                "owner_harness": harness.strip(),
                "harness": harness_state,
                "environment": environment,
                "timezone": timezone_name,
                "runtime_notice_acknowledged_at": _iso(current),
                "capability_tour_version": CAPABILITY_TOUR_VERSION,
                "capability_tour_acknowledged_at": _iso(current),
                "schedule_acknowledged_at": _iso(current),
                "manage_reports": False,
                "scheduler_owner": "dreaming",
                "migration_epoch": int(previous.get("migration_epoch", 0)) + 1,
                "state_revision": int(previous.get("state_revision", 0)),
                "logging": log_config,
                "harness_preferences": _harness_preferences(
                    previous,
                    wake_interval_minutes=harness_wake_interval_minutes,
                    model=harness_model,
                ),
                "updated_at": _iso(current),
            }
        )
        default_specs = {
            "process": (
                True,
                process_schedule,
            ),
            "morning": (
                True,
                {"kind": "weekday_time", "time": resolved_morning_time},
            ),
            "daily": (
                False,
                {"kind": "weekday_time", "time": resolved_daily_time},
            ),
            "weekly": (
                False,
                {
                    "kind": "weekly_time",
                    "weekday": resolved_weekly_weekday,
                    "time": resolved_weekly_time,
                },
            ),
            "maintenance": (
                True,
                {"kind": "weekday_time", "time": resolved_maintenance_time},
            ),
            "recovery": (
                True,
                {"kind": "interval", "minutes": resolved_recovery_minutes},
            ),
        }
        specs = {}
        for name, (default_enabled, schedule) in default_specs.items():
            old = previous_jobs.get(name)
            configured_enabled = (
                bool(old.get("configured_enabled"))
                if isinstance(old, Mapping)
                and "configured_enabled" in old
                else default_enabled
            )
            specs[name] = (configured_enabled, schedule)
        value["jobs"] = {
            name: _job(
                enabled=enabled_value,
                schedule=schedule,
                previous=(
                    previous_jobs.get(name)
                    if isinstance(previous_jobs.get(name), Mapping)
                    else None
                ),
                configured_enabled=enabled_value,
            )
            for name, (enabled_value, schedule) in specs.items()
        }
        active = previous.get("active_lease")
        value["active_lease"] = active if _lease_active(active, current) else None
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)


def configure(
    kb: Path,
    *,
    timezone_name: str | None = None,
    process_kind: str | None = None,
    process_interval_minutes: int | None = None,
    process_time: str | None = None,
    process_every_days: int | None = None,
    process_enabled: bool | None = None,
    morning_time: str | None = None,
    morning_enabled: bool | None = None,
    maintenance_time: str | None = None,
    maintenance_enabled: bool | None = None,
    recovery_interval_minutes: int | None = None,
    recovery_enabled: bool | None = None,
    log_retention_days: int | None = None,
    lark_delivery_enabled: bool | None = None,
    lark_recipient_id: str | None = None,
    lark_recipient_key: str | None = None,
    harness_wake_interval_minutes: int | None = None,
    harness_model: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    with _state_lock(kb):
        value = _load_unlocked(kb, current)
        if _lease_active(value.get("active_lease"), current):
            raise DreamingError(
                "DREAMING_BUSY",
                "Dreaming job 正在运行，不能修改配置。",
            )
        resolved_timezone = timezone_name or str(value.get("timezone", ""))
        if not resolved_timezone:
            raise DreamingError(
                "DREAMING_CONFIG_INVALID",
                "首次配置必须提供 timezone。",
            )
        zone = _timezone(resolved_timezone)
        jobs = value.get("jobs")
        if not isinstance(jobs, dict):
            raise DreamingError("DREAMING_STATE_INVALID", "Dreaming jobs 状态缺失。")
        process = jobs.get("process")
        if not isinstance(process, dict):
            raise DreamingError("DREAMING_STATE_INVALID", "Dreaming process job 缺失。")
        if any(
            item is not None
            for item in (
                process_kind,
                process_interval_minutes,
                process_time,
                process_every_days,
            )
        ):
            inferred_kind = process_kind or (
                "interval"
                if process_interval_minutes is not None
                else "every_n_days"
                if process_every_days is not None
                else "daily_time"
            )
            process["schedule"] = _process_schedule(
                kind=inferred_kind,
                interval_minutes=process_interval_minutes,
                at_time=process_time,
                every_days=process_every_days,
                anchor_date=None,
                local_now=current.astimezone(zone),
            )
            process["ready_since"] = None
            process["deadline_at"] = None
        requested_enabled = {
            "process": process_enabled,
            "morning": morning_enabled,
            "maintenance": maintenance_enabled,
            "recovery": recovery_enabled,
        }
        for name, requested in requested_enabled.items():
            job = jobs.get(name)
            if not isinstance(job, dict):
                raise DreamingError(
                    "DREAMING_STATE_INVALID",
                    f"Dreaming job 缺失: {name}",
                )
            if requested is not None:
                job["configured_enabled"] = requested
                job["enabled"] = bool(value.get("enabled")) and requested
        if morning_time is not None:
            if schedule_time(morning_time) >= MORNING_CUTOFF:
                raise DreamingError("DREAMING_CONFIG_INVALID", "晨报的计划时间必须早于本地 12:00。")
            jobs["morning"]["schedule"] = {
                "kind": "weekday_time",
                "time": morning_time,
            }
        if maintenance_time is not None:
            schedule_time(maintenance_time)
            jobs["maintenance"]["schedule"] = {
                "kind": "weekday_time",
                "time": maintenance_time,
            }
        if recovery_interval_minutes is not None:
            jobs["recovery"]["schedule"] = {
                "kind": "interval",
                "minutes": _positive(
                    recovery_interval_minutes,
                    "recovery_interval_minutes",
                ),
            }
        current_logging = value.get("logging")
        current_logging = (
            dict(current_logging) if isinstance(current_logging, Mapping) else {}
        )
        value["logging"] = logging_config(
            retention_days=(
                log_retention_days
                if log_retention_days is not None
                else int(
                    current_logging.get(
                        "retention_days",
                        DEFAULT_RETENTION_DAYS,
                    )
                )
            ),
            max_file_bytes=int(
                current_logging.get("max_file_bytes", DEFAULT_MAX_FILE_BYTES)
            ),
        )
        delivery = value.get("report_delivery")
        delivery = dict(delivery) if isinstance(delivery, Mapping) else {}
        lark_delivery = delivery.get("lark_bot")
        lark_delivery = (
            dict(lark_delivery) if isinstance(lark_delivery, Mapping) else {}
        )
        if lark_recipient_id is not None:
            recipient = lark_recipient_id.strip()
            if recipient and not recipient.startswith("ou_"):
                raise DreamingError(
                    "DREAMING_CONFIG_INVALID",
                    "飞书摘要收件人必须是 open_id。",
                )
            lark_delivery["recipient_id"] = recipient
            if lark_recipient_key is None:
                lark_delivery["recipient_key"] = recipient
        if lark_recipient_key is not None:
            lark_delivery["recipient_key"] = lark_recipient_key.strip()
        if lark_delivery_enabled is not None:
            lark_delivery["enabled"] = lark_delivery_enabled
        lark_delivery.setdefault("enabled", False)
        lark_delivery.setdefault("recipient_id", "")
        lark_delivery.setdefault(
            "recipient_key",
            lark_delivery["recipient_id"],
        )
        if lark_delivery["enabled"] and not lark_delivery["recipient_id"].startswith(
            "ou_"
        ):
            raise DreamingError(
                "DREAMING_CONFIG_INVALID",
                "启用飞书摘要前必须配置收件人。",
            )
        delivery["host"] = {"enabled": True}
        delivery["lark_bot"] = lark_delivery
        value["report_delivery"] = delivery
        value["harness_preferences"] = _harness_preferences(
            value,
            wake_interval_minutes=harness_wake_interval_minutes,
            model=harness_model,
        )
        value["timezone"] = resolved_timezone
        value["updated_at"] = _iso(current)
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)


def register_harness(
    kb: Path,
    *,
    task_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    if not task_id.strip():
        raise DreamingError("DREAMING_CONFIG_INVALID", "task_id 不能为空。")
    current = now or _now()
    with _state_lock(kb):
        value = _load_unlocked(kb, current)
        if not value.get("enabled"):
            raise DreamingError("DREAMING_DISABLED", "Dreaming 尚未启用。")
        value["harness"] = {
            "status": "installed",
            "task_id": task_id.strip(),
            "registered_at": _iso(current),
            "last_tick_at": None,
        }
        value["updated_at"] = _iso(current)
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)


def unregister_harness(
    kb: Path,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    with _state_lock(kb):
        value = _load_unlocked(kb, current)
        if _lease_active(value.get("active_lease"), current):
            raise DreamingError(
                "DREAMING_BUSY",
                "Dreaming job 正在运行，不能注销 harness。",
            )
        value["harness"] = {
            "status": "pending",
            "task_id": "",
            "registered_at": None,
            "last_tick_at": None,
        }
        value["updated_at"] = _iso(current)
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)


def set_report_management(
    kb: Path,
    *,
    enabled: bool,
    acknowledge_owner_released: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    with report_owner_lock(kb), _state_lock(kb):
        value = _load_unlocked(kb, current)
        if not value.get("enabled"):
            raise DreamingError(
                "DREAMING_DISABLED",
                "Dreaming 尚未启用。",
            )
        if _lease_active(value.get("active_lease"), current):
            raise DreamingError(
                "DREAMING_BUSY",
                "Dreaming job 正在运行，不能迁移报告 owner。",
                hint="等待当前 job 完成或租约过期后重试。",
            )
        if enabled:
            if not acknowledge_owner_released:
                raise DreamingError(
                    "DREAMING_REPORT_MIGRATION_ACK_REQUIRED",
                    "接管日报/周报前必须确认旧 scheduler owner 已释放。",
                )
            if _report_owner_conflict(kb):
                raise DreamingError(
                    "DREAMING_REPORT_OWNER_CONFLICT",
                    "现有 report automation 仍启用，Dreaming 拒绝重复接管。",
                    hint="先停用宿主中的旧日报/周报任务并完成 owner migration。",
                )
            legacy = _legacy_report_state(kb)
            if (
                legacy is not None
                and legacy.get("decision") == "configured"
                and legacy.get("scheduler_owner") != "released-to-dreaming"
            ):
                raise DreamingError(
                    "DREAMING_REPORT_OWNER_CONFLICT",
                    "旧 report automation 尚未记录 owner release。",
                    hint="先停止旧宿主任务并运行 report-automation release-owner。",
                )
        else:
            legacy = _legacy_report_state(kb)
        jobs = value.get("jobs")
        if not isinstance(jobs, dict):
            raise DreamingError("DREAMING_STATE_INVALID", "Dreaming jobs 状态缺失。")
        for name in ("daily", "weekly"):
            if not isinstance(jobs.get(name), dict):
                raise DreamingError(
                    "DREAMING_STATE_INVALID",
                    f"Dreaming job 状态缺失: {name}",
                )
            jobs[name]["enabled"] = enabled
            jobs[name]["configured_enabled"] = enabled
            if enabled and isinstance(legacy, Mapping):
                legacy_job = legacy.get(name)
                legacy_success = (
                    legacy_job.get("last_success")
                    if isinstance(legacy_job, Mapping)
                    else None
                )
                if (
                    isinstance(legacy_success, Mapping)
                    and legacy_success.get("status") == "success"
                ):
                    jobs[name]["last_success"] = {
                        "status": "success",
                        "period": legacy_success.get("period", ""),
                        "owner": "legacy-report-automation",
                        "epoch": 0,
                        "started_at": legacy_success.get("started_at", ""),
                        "finished_at": legacy_success.get("finished_at", ""),
                        "artifact_path": legacy_success.get("report_path", ""),
                        "coverage_checkpoint": "",
                        "error_code": "",
                    }
            if not enabled:
                jobs[name].pop("scheduled_through", None)
                jobs[name].pop("pending_periods", None)
                jobs[name]["blocked_by"] = []
                for dependency_key in list(value.get("report_dependencies", {})):
                    if dependency_key.startswith(f"{name}:"):
                        value["report_dependencies"].pop(dependency_key, None)
        value["manage_reports"] = enabled
        value["migration_epoch"] = int(value.get("migration_epoch", 0)) + 1
        report_owner = value.get("report_owner")
        report_owner = report_owner if isinstance(report_owner, dict) else {}
        report_owner.update(
            {
                "owner": "dreaming" if enabled else "released",
                "migration_epoch": int(report_owner.get("migration_epoch", 0)) + 1,
                "migrated_at": _iso(current) if enabled else report_owner.get("migrated_at"),
                "legacy_snapshot": legacy,
            }
        )
        value["report_owner"] = report_owner
        value["updated_at"] = _iso(current)
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)


def disable(kb: Path, *, now: datetime | None = None) -> dict[str, Any]:
    current = now or _now()
    with _state_lock(kb):
        value = _load_unlocked(kb, current)
        if _lease_active(value.get("active_lease"), current):
            raise DreamingError(
                "DREAMING_BUSY",
                "Dreaming job 正在运行，不能禁用。",
                hint="等待当前 job 完成或租约过期后重试。",
            )
        value["enabled"] = False
        value["disabled_at"] = _iso(current)
        value.pop("interrupted_process", None)
        value["active_lease"] = None
        jobs = value.get("jobs")
        if isinstance(jobs, dict):
            for job in jobs.values():
                if isinstance(job, dict):
                    job["configured_enabled"] = bool(
                        job.get("configured_enabled", job.get("enabled"))
                    )
                    job["enabled"] = False
        value["updated_at"] = _iso(current)
        _atomic_write(state_path(kb), value)
    return status(kb, now=current)
