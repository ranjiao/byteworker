"""Dreaming report windows, coverage dependencies, packets, and outbox."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dreaming_consolidation import accepted_findings_unlocked
from dreaming_state import (
    DreamingError,
    atomic_write_json,
    load_state_unlocked,
    parse_time,
    save_state_unlocked,
    secure_path,
    state_lock,
    utc_iso,
)
from dreaming_digest import routine_inventory, source_covers_window, source_missing_windows


MORNING_CUTOFF = time(12)
REPORT_KINDS = {"morning", "daily", "weekly"}
WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")
RECIPIENT_APP_MISMATCH = "DREAMING_DELIVERY_RECIPIENT_APP_MISMATCH"
RECIPIENT_APP_HINT = "请在发送机器人的飞书应用下重新解析收件人"


def delivery_needs_recipient_repair(item: Mapping[str, Any]) -> bool:
    return (
        item.get("last_error_code") == RECIPIENT_APP_MISMATCH
        or str(item.get("last_provider_error_code", "")) == "99992361"
    )


def check_delivery_recovery(kb: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Separate retryable summaries from entries requiring identity repair."""
    with state_lock(kb):
        state = load_state_unlocked(kb, now or _now())
        retryable, blocked = [], []
        for outbox_id, item in state.get("outbox", {}).items():
            if not isinstance(item, Mapping) or (
                item.get("status"), item.get("channel"), item.get("artifact")
            ) != ("pending", "lark_bot", "summary"):
                continue
            if delivery_needs_recipient_repair(item):
                blocked.append({
                    "outbox_id": outbox_id, "code": RECIPIENT_APP_MISMATCH,
                    "provider_code": 99992361, "hint": RECIPIENT_APP_HINT,
                })
            else:
                retryable.append(outbox_id)
    return {"retryable_outbox_ids": retryable, "blocked": blocked}


def repair_delivery_recipient(
    kb: Path, *, outbox_id: str, recipient_id: str, now: datetime | None = None,
) -> dict[str, Any]:
    """Repair one pending summary, retaining its receipt and idempotency key."""
    current = now or _now()
    recipient_id = recipient_id.strip()
    if not recipient_id.startswith("ou_"):
        raise DreamingError("DREAMING_DELIVERY_INVALID", "收件人必须是有效 open_id。")
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
        item = state.get("outbox", {}).get(outbox_id)
        if not isinstance(item, dict):
            raise DreamingError("DREAMING_DELIVERY_NOT_FOUND", "outbox 不存在。")
        if (item.get("status"), item.get("channel"), item.get("artifact")) != (
            "pending", "lark_bot", "summary",
        ):
            raise DreamingError("DREAMING_DELIVERY_INVALID", "只能修正 pending 飞书摘要。")
        changed = item.get("recipient_id") != recipient_id
        if changed:
            item["recipient_id"] = recipient_id
            item.pop("last_error_code", None)
            item.pop("last_provider_error_code", None)
            state["updated_at"] = utc_iso(current)
            save_state_unlocked(kb, state)
        return {
            "outbox_id": outbox_id, "status": "pending", "changed": changed,
            "recipient_repair_required": delivery_needs_recipient_repair(item),
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Shanghai")
    except ZoneInfoNotFoundError as exc:
        raise DreamingError("DREAMING_REPORT_INVALID", f"无效 timezone: {name}") from exc


def morning_cutoff(period: str, timezone_name: str) -> datetime:
    try:
        day = date.fromisoformat(period)
    except ValueError as exc:
        raise DreamingError("DREAMING_REPORT_INVALID", "晨报日期必须是 YYYY-MM-DD。") from exc
    return datetime.combine(day, MORNING_CUTOFF, _zone(timezone_name))


def report_window(
    kind: str,
    period: str,
    timezone_name: str,
    *,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    if kind not in REPORT_KINDS:
        raise DreamingError("DREAMING_REPORT_INVALID", f"未知报告类型: {kind}")
    zone = _zone(timezone_name)
    try:
        if kind in {"morning", "daily"}:
            day = date.fromisoformat(period)
            if kind == "daily":
                start_local = datetime.combine(day, time.min, zone)
                end_local = start_local + timedelta(days=1)
                if as_of is not None:
                    local_as_of = as_of.astimezone(zone)
                    if local_as_of.date() == day:
                        end_local = min(end_local, local_as_of)
            else:
                end_local = datetime.combine(day, time(10), zone)
                start_local = datetime.combine(day - timedelta(days=1), time(20, 30), zone)
        else:
            matched = WEEK_RE.fullmatch(period)
            if not matched:
                raise ValueError(period)
            monday = date.fromisocalendar(int(matched.group(1)), int(matched.group(2)), 1)
            start_local = datetime.combine(monday, time.min, zone)
            end_local = start_local + timedelta(days=7)
    except ValueError as exc:
        raise DreamingError(
            "DREAMING_REPORT_INVALID",
            "报告 period 必须是 YYYY-MM-DD 或 YYYY-Www。",
        ) from exc
    return {
        "kind": kind,
        "period": period,
        "timezone": zone.key,
        "start": utc_iso(start_local.astimezone(timezone.utc)),
        "end": utc_iso(end_local.astimezone(timezone.utc)),
    }


def _overlaps(start: datetime, end: datetime, value: Mapping[str, Any]) -> bool:
    gap_start = parse_time(value.get("start"))
    gap_end = parse_time(value.get("end"))
    return gap_start is not None and gap_end is not None and gap_start < end and gap_end > start


def _window_rows(intervals):
    return [{"start": utc_iso(left), "end": utc_iso(right)} for left, right in intervals]


def _missing_im_windows(state, lane, start, end):
    cursor = state["cursors"].get(f"im:{lane}")
    through = parse_time(cursor.get("through")) if isinstance(cursor, Mapping) else None
    missing = []
    if through is None or through < end:
        missing.append((max(start, through or start), end))
    for gap in state["gaps"].values():
        if not isinstance(gap, Mapping) or gap.get("lane") != lane:
            continue
        for item in gap.get("windows", []):
            if isinstance(item, Mapping):
                left, right = parse_time(item.get("start")), parse_time(item.get("end"))
                if left is not None and right is not None and max(start, left) < min(end, right):
                    missing.append((max(start, left), min(end, right)))
    merged = []
    for left, right in sorted(missing):
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(right, merged[-1][1]))
        else:
            merged.append((left, right))
    return merged


def report_dependency_from_state(
    kb: Path,
    *,
    state: Mapping[str, Any],
    kind: str,
    period: str,
    now: datetime | None = None,
    scheduled_at: datetime | None = None,
) -> dict[str, Any]:
    timezone_name = str(state.get("timezone", ""))
    as_of = now
    if kind == "daily" and scheduled_at is not None and now is not None:
        if now.astimezone(_zone(timezone_name)).date().isoformat() == period:
            as_of = scheduled_at
    window = report_window(
        kind,
        period,
        timezone_name,
        as_of=as_of,
    )
    start = parse_time(window["start"])
    end = parse_time(window["end"])
    assert start is not None and end is not None
    blockers = []
    partial_reasons = []
    im_mode = state["grants"]["im"]["mode"]
    if im_mode != "off":
        lane = "discovery" if im_mode == "all_visible" else "monitored"
        if lane == "discovery":
            partial_reasons.append({"kind": "im_discovery_best_effort"})
        missing = _missing_im_windows(state, lane, start, end)
        if missing:
            blockers.append({
                "kind": "process", "source": "im", "lane": lane,
                "start": window["start"], "end": window["end"],
                "key": f"process:im:{lane}:{window['start']}..{window['end']}",
                **({"missing_windows": _window_rows(missing)} if kind == "weekly" else {}),
            })
    if kind in {"daily", "weekly"}:
        process_error = state["jobs"]["process"].get("waiting_for_user")
        if process_error in {"DIGEST_TXN_ROLLBACK_FAILED", "KB_MUTATION_ROLLBACK_ERROR"}:
            blockers.append({
                "kind": "process", "source": "kb", "key": f"process:kb:{process_error}",
                "start": window["start"], "end": window["end"], "error_code": process_error,
            })
    try:
        routine_sources = routine_inventory(kb)
    except DreamingError as exc:
        routine_sources = []
        partial_reasons.append(
            {"kind": "source_profile_invalid", "error_code": exc.code}
        )
        blockers.append(
            {
                "kind": "process",
                "source": "routine_digest",
                "start": window["start"],
                "end": window["end"],
                "key": (
                    f"process:routine:inventory:"
                    f"{window['start']}..{window['end']}"
                ),
                "error_code": exc.code,
            }
        )
    checkpoints = state.get("source_checkpoints")
    checkpoints = checkpoints if isinstance(checkpoints, Mapping) else {}
    for source in routine_sources:
        source_type = str(source["source_type"])
        source_key = str(source["source_key"])
        checkpoint = checkpoints.get(source_key)
        if not source_covers_window(checkpoint, source, start, end):
            blockers.append(
                {
                    "kind": "process",
                    "source": "routine_digest",
                    "source_key": source_key,
                    "source_type": source_type,
                    **({
                        "label": source.get("label") or source.get("source_uid") or source_key,
                        "missing_windows": _window_rows(source_missing_windows(checkpoint, source, start, end)),
                    } if kind == "weekly" else {}),
                    "profile_revision": source["profile_revision"],
                    "start": window["start"],
                    "end": window["end"],
                    "key": (
                        f"process:routine:{source_key}:"
                        f"{window['start']}..{window['end']}"
                    ),
                }
            )
    unique = {blocker["key"]: blocker for blocker in blockers}
    return {
        "status": "blocked" if unique else ("partial" if partial_reasons else "covered"),
        "window": window,
        "blockers": list(unique.values()),
        "partial_reasons": partial_reasons,
    }


def report_dependency(
    kb: Path, *, kind: str, period: str, now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
    lease = state.get("active_lease")
    if (
        isinstance(lease, Mapping) and lease.get("job") == kind and lease.get("period") == period
        and (parse_time(lease.get("expires_at")) or current) > current
    ):
        return report_dependency_for_lease(kb, state, lease, current)
    return report_dependency_from_state(kb, state=state, kind=kind, period=period, now=current)


def report_dependency_for_lease(kb: Path, state: Mapping[str, Any], lease: Mapping[str, Any],
                                now: datetime) -> dict[str, Any]:
    kind = lease["job"]
    target = lease.get("report_target") or {}
    dependency = report_dependency_from_state(
        kb, state=state, kind=kind, period=lease["period"],
        now=parse_time(target.get("through")) or parse_time(lease.get("acquired_at")) or now,
        scheduled_at=parse_time(target.get("scheduled_at") or state["jobs"][kind].get("deadline_at")),
    )
    if lease.get("manual_report"):
        return apply_manual_source_gaps(dependency, lease)
    if kind in {"daily", "weekly"}:
        return allow_automatic_coverage_gaps(dependency)
    return dependency


def allow_automatic_coverage_gaps(dependency: Mapping[str, Any]) -> dict[str, Any]:
    """Disclose ordinary gaps in scheduled daily and weekly reports."""
    blockers, gaps = [], []
    for blocker in dependency["blockers"]:
        if blocker.get("error_code") or blocker["source"] not in {"im", "routine_digest"}:
            blockers.append(blocker)
        else:
            gaps.append({**blocker, "kind": dependency["window"]["kind"] + "_coverage_gap"})
    reasons = [*dependency["partial_reasons"], *gaps]
    return {
        **dependency, "blockers": blockers, "partial_reasons": reasons,
        "status": "blocked" if blockers else ("partial" if reasons else "covered"),
    }


def apply_manual_source_gaps(
    dependency: Mapping[str, Any], lease: Mapping[str, Any],
) -> dict[str, Any]:
    """Disclose explicitly accepted source gaps without changing checkpoints."""
    result = dict(dependency)
    manual = lease.get("manual_report") or {}
    accepted = set(manual.get("accepted_source_gaps", []))
    note = str(manual.get("gap_note", "")).strip()
    if not accepted or not note:
        return result
    blockers, gaps = [], []
    for blocker in dependency["blockers"]:
        if (blocker.get("source") == "routine_digest"
                and blocker.get("source_key") in accepted
                and not blocker.get("error_code")):
            gaps.append({**blocker, "kind": "manual_source_gap", "note": note})
        else:
            blockers.append(blocker)
    result["blockers"] = blockers
    result["partial_reasons"] = list(dependency["partial_reasons"]) + gaps
    result["status"] = "blocked" if blockers else (
        "partial" if result["partial_reasons"] else "covered"
    )
    return result


def report_migration_readiness(kb: Path) -> dict[str, Any]:
    try:
        sources = routine_inventory(kb)
    except DreamingError as exc:
        return {
            "ready": False,
            "unsupported": [
                {"kind": "source_profile_invalid", "error_code": exc.code}
            ],
        }
    unsupported = []
    return {
        "ready": True,
        "unsupported": unsupported,
        "routine_source_count": len(sources),
    }


def prepare_report_packet(
    kb: Path,
    *,
    kind: str,
    period: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    dependency = report_dependency(kb, kind=kind, period=period, now=current)
    if dependency["status"] == "blocked":
        raise DreamingError(
            "DREAMING_REPORT_BLOCKED",
            "报告窗口 coverage 尚未完成。",
            details={"blockers": dependency["blockers"]},
        )
    window = dependency["window"]
    start = parse_time(window["start"])
    end = parse_time(window["end"])
    assert start is not None and end is not None
    findings = []
    with state_lock(kb):
        accepted = accepted_findings_unlocked(kb, load_state_unlocked(kb, current))
    for finding in accepted.values():
        occurred = parse_time(finding.get("occurred_at")) or parse_time(finding.get("updated_at"))
        if occurred is not None and start <= occurred < end:
            findings.append(finding)
    findings.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
    packet = {
        "schema_version": "byteworker-report-packet/v1",
        "kind": kind,
        "period": period,
        "window": window,
        "coverage": {
            "status": dependency["status"],
            "partial_reasons": dependency["partial_reasons"],
        },
        "findings": findings,
        "kb_inputs": {
            "context_intent": "report",
            "query_required": True,
        },
        "template": f"templates/report-{kind}.md",
        "citation_policy": "references/citations.md",
        "created_at": utc_iso(current),
    }
    packet_dir = secure_path(kb, "reports", f"{kind}-{period}")
    packet_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    packet_path = packet_dir / "packet.json"
    atomic_write_json(packet_path, packet)
    return {
        "status": "prepared",
        "kind": kind,
        "period": period,
        "packet_path": str(packet_path.relative_to(kb.resolve())),
        "finding_count": len(findings),
        "coverage": packet["coverage"],
    }


def expire_report_dependencies(state: dict[str, Any], now: datetime) -> None:
    from dreaming_collection import IM_BACKFILL_LOOKBACK

    cutoff = now - IM_BACKFILL_LOOKBACK
    dependencies = state["report_dependencies"]
    for key, dependency in list(dependencies.items()):
        window = dependency.get("window") if isinstance(dependency, Mapping) else None
        if not isinstance(window, Mapping):
            continue
        end = parse_time(window.get("end"))
        if end is None:
            continue
        if window.get("kind") == "morning":
            local_end = end.astimezone(_zone(state["timezone"]))
            if now < datetime.combine(local_end.date(), MORNING_CUTOFF, local_end.tzinfo):
                continue
        elif end > cutoff:
            continue
        dependencies.pop(key)
        kind = window.get("kind")
        job = state["jobs"].get(kind) if isinstance(kind, str) else None
        records = dependency.get("blockers")
        blockers = [item.get("key") for item in records if isinstance(item, Mapping)] if isinstance(records, list) else []
        if isinstance(job, dict) and blockers and job.get("blocked_by") == blockers:
            job.update(blocked_by=[], ready_since=None, deadline_at=None)


def refresh_report_dependencies(
    kb: Path,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    current = now or _now()
    cleared = 0
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
        for key, previous in list(state["report_dependencies"].items()):
            if not isinstance(previous, Mapping):
                continue
            window = previous.get("window")
            blockers = previous.get("blockers")
            if not isinstance(window, Mapping) or not isinstance(blockers, list):
                continue
            end = parse_time(window.get("end"))
            start = parse_time(window.get("start"))
            unresolved = []
            for blocker in blockers:
                if not isinstance(blocker, Mapping):
                    unresolved.append(blocker)
                    continue
                if blocker.get("source") == "routine_digest":
                    checkpoint = state.get("source_checkpoints", {}).get(
                        blocker.get("source_key")
                    )
                    if start is None or end is None or not source_covers_window(checkpoint, blocker, start, end):
                        unresolved.append(blocker)
                    continue
                if blocker.get("source") != "im":
                    unresolved.append(blocker)
                    continue
                cursor = state["cursors"].get(f"im:{blocker.get('lane')}")
                through = (
                    parse_time(cursor.get("through"))
                    if isinstance(cursor, Mapping)
                    else None
                )
                if end is None or through is None or through < end:
                    unresolved.append(blocker)
                    continue
                if start is not None and any(
                    isinstance(gap, Mapping)
                    and gap.get("lane") == blocker.get("lane")
                    and any(
                        isinstance(item, Mapping)
                        and _overlaps(start, end, item)
                        for item in gap.get("windows", [])
                    )
                    for gap in state["gaps"].values()
                ):
                    unresolved.append(blocker)
            if not unresolved:
                state["report_dependencies"].pop(key, None)
                kind = str(previous.get("window", {}).get("kind", ""))
                job = state["jobs"].get(kind)
                if isinstance(job, dict):
                    job["blocked_by"] = []
                cleared += 1
            else:
                previous["blockers"] = unresolved
        if cleared:
            state["updated_at"] = utc_iso(current)
            save_state_unlocked(kb, state)
    return {"cleared": cleared}


def enqueue_delivery(
    kb: Path,
    *,
    kind: str,
    period: str,
    report_path: str,
    commit: str,
    channel: str = "host",
    artifact: str = "markdown",
    recipient_id: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
        item = enqueue_delivery_unlocked(
            state, kind=kind, period=period, report_path=report_path, commit=commit,
            channel=channel, artifact=artifact, recipient_id=recipient_id, now=current,
        )
        state["updated_at"] = utc_iso(current)
        save_state_unlocked(kb, state)
    return item


def enqueue_delivery_unlocked(
    state: dict[str, Any],
    *,
    kind: str,
    period: str,
    report_path: str,
    commit: str,
    channel: str,
    artifact: str,
    recipient_id: str,
    now: datetime,
) -> dict[str, Any]:
    """Stage an outbox entry in the caller's state transaction."""
    if kind not in REPORT_KINDS or not report_path.startswith(f"reports/{kind}/"):
        raise DreamingError("DREAMING_REPORT_INVALID", "报告路径与 kind 不一致。")
    if channel not in {"host", "lark_bot"}:
        raise DreamingError("DREAMING_REPORT_INVALID", "不支持的投递渠道。")
    if artifact not in {"summary", "html", "markdown"}:
        raise DreamingError("DREAMING_REPORT_INVALID", "不支持的报告产物。")
    if channel == "lark_bot" and (
        artifact != "summary" or not recipient_id.startswith("ou_")
    ):
        raise DreamingError(
            "DREAMING_REPORT_INVALID",
            "飞书机器人投递只接受 summary，且收件人必须是 open_id。",
        )
    outbox_id = "OUT-" + uuid.uuid4().hex
    state.setdefault("outbox", {})[outbox_id] = {
        "kind": kind,
        "period": period,
        "report_path": report_path,
        "commit": commit,
        "channel": channel,
        "artifact": artifact,
        "recipient_id": recipient_id,
        "status": "pending",
        "created_at": utc_iso(now),
    }
    return {"outbox_id": outbox_id, "status": "pending"}


def complete_delivery(
    kb: Path,
    *,
    outbox_id: str,
    delivery_id: str,
    channel: str = "host",
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    if not delivery_id.strip():
        raise DreamingError("DREAMING_DELIVERY_INVALID", "delivery_id 不能为空。")
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
        item = state.get("outbox", {}).get(outbox_id)
        already_delivered = isinstance(item, dict) and item.get("status") == "delivered"
        result = complete_delivery_unlocked(
            state, outbox_id=outbox_id, delivery_id=delivery_id, channel=channel, now=current,
        )
        if not already_delivered:
            save_state_unlocked(kb, state)
    return result


def complete_delivery_unlocked(
    state: dict[str, Any], *, outbox_id: str, delivery_id: str, channel: str, now: datetime,
) -> dict[str, Any]:
    """Record the receipt within the caller's existing state transaction."""
    if not delivery_id.strip():
        raise DreamingError("DREAMING_DELIVERY_INVALID", "delivery_id 不能为空。")
    item = state.setdefault("outbox", {}).get(outbox_id)
    if not isinstance(item, dict):
        raise DreamingError("DREAMING_DELIVERY_NOT_FOUND", "outbox 不存在。")
    if item.get("channel") != channel:
        raise DreamingError("DREAMING_DELIVERY_INVALID", "投递回执与 outbox 渠道不一致。")
    if item.get("status") == "delivered":
        if item.get("delivery_id") != delivery_id.strip():
            raise DreamingError("DREAMING_DELIVERY_INVALID", "该投递已有不同的回执。")
        return {"outbox_id": outbox_id, "status": "delivered"}
    item["status"] = "delivered"
    item["delivery_id"] = delivery_id.strip()
    item["delivered_at"] = utc_iso(now)
    state["updated_at"] = utc_iso(now)
    return {"outbox_id": outbox_id, "status": "delivered"}
