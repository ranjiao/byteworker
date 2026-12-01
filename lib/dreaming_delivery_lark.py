"""Lark bot delivery adapter for Dreaming report summaries."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from dreaming_reports import (
    RECIPIENT_APP_HINT, RECIPIENT_APP_MISMATCH, complete_delivery_unlocked,
    delivery_needs_recipient_repair, morning_cutoff,
)
from dreaming_state import DreamingError, load_state_unlocked, save_state_unlocked, state_lock, utc_iso


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _artifact_path(kb: Path, item: Mapping[str, Any]) -> Path:
    kind = str(item.get("kind", ""))
    period = str(item.get("period", ""))
    path = (
        kb.resolve()
        / "state"
        / "dreaming"
        / "reports"
        / f"{kind}-{period}"
        / "artifacts"
        / "summary.txt"
    ).resolve()
    root = (kb.resolve() / "state" / "dreaming").resolve()
    if root not in path.parents or not path.is_file() or path.is_symlink():
        raise DreamingError(
            "DREAMING_DELIVERY_ARTIFACT_MISSING",
            "晨报摘要产物不存在，无法投递。",
        )
    return path


def _delivery_title(item: Mapping[str, Any]) -> str:
    labels = {"morning": "晨报", "daily": "日报", "weekly": "周报"}
    kind = str(item.get("kind", ""))
    period = str(item.get("period", ""))
    label = labels.get(kind, kind or "报告")
    return f"Byteworker Dreaming {label} · {period}".strip()


def _summary_bullets(summary: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", summary).strip()
    if not normalized:
        return []
    parts = [
        item.strip(" \t\r\n。；")
        for item in re.split(r"[。；]\s*", normalized)
        if item.strip(" \t\r\n。；")
    ]
    return parts or [normalized]


def format_lark_summary_message(summary: str, item: Mapping[str, Any]) -> str:
    """Format the host-neutral summary as a readable Lark text message."""

    title = _delivery_title(item)
    report_path = str(item.get("report_path", "")).strip()
    bullets = _summary_bullets(summary)
    lines = [title, "", "重点摘要"]
    lines.extend(f"- {bullet}" for bullet in bullets)
    if report_path:
        lines.extend(["", f"完整报告：{report_path}"])
    return "\n".join(lines).strip()


def deliver_lark_bot_summary(
    kb: Path,
    *,
    outbox_id: str,
    binary: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    # Serialize recipient repair, send, and receipt persistence with the existing lock.
    with state_lock(kb):
        state = load_state_unlocked(kb, current)
        item = state.get("outbox", {}).get(outbox_id)
        already_blocked = isinstance(item, Mapping) and delivery_needs_recipient_repair(item)
        try:
            return _deliver_lark_bot_summary(
                kb, state=state, outbox_id=outbox_id, binary=binary, now=current,
            )
        except DreamingError as exc:
            if isinstance(item, dict) and item.get("status") == "pending" and not already_blocked:
                # Provider details may contain private data; persist only its numeric code.
                provider_code = exc.details.get("provider_code")
                try:
                    item["last_error_code"] = exc.code
                    item["last_attempt_at"] = utc_iso(current)
                    if provider_code is not None:
                        item["last_provider_error_code"] = provider_code
                    else:
                        item.pop("last_provider_error_code", None)
                    state["updated_at"] = utc_iso(current)
                    save_state_unlocked(kb, state)
                except (DreamingError, OSError):
                    pass
            raise


def _deliver_lark_bot_summary(
    kb: Path,
    *,
    state: dict[str, Any],
    outbox_id: str,
    binary: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or _now()
    item = state.setdefault("outbox", {}).get(outbox_id)
    if not isinstance(item, Mapping):
        raise DreamingError("DREAMING_DELIVERY_NOT_FOUND", "outbox 不存在。")
    if item.get("status") == "delivered":
        return {
            "outbox_id": outbox_id,
            "status": "delivered",
            "delivery_id": str(item.get("delivery_id", "")),
        }
    if item.get("status") == "skipped":
        return {"outbox_id": outbox_id, "status": "skipped", "reason": item["reason"]}
    if (
        item.get("status") != "pending"
        or item.get("channel") != "lark_bot"
        or item.get("artifact") != "summary"
    ):
        raise DreamingError("DREAMING_DELIVERY_INVALID", "outbox 不是待发送的飞书摘要。")
    if item["kind"] == "morning" and current >= morning_cutoff(item["period"], state["timezone"]):
        item.update(status="skipped", reason="morning_cutoff")
        state["updated_at"] = utc_iso(current)
        save_state_unlocked(kb, state)
        return {"outbox_id": outbox_id, "status": "skipped", "reason": "morning_cutoff"}
    if delivery_needs_recipient_repair(item):
        raise DreamingError(
            RECIPIENT_APP_MISMATCH, "飞书摘要收件人需要重新解析。",
            hint=RECIPIENT_APP_HINT, details={"provider_code": 99992361},
        )
    recipient_id = str(item.get("recipient_id", ""))
    if not recipient_id.startswith("ou_"):
        raise DreamingError("DREAMING_DELIVERY_INVALID", "飞书摘要缺少有效收件人。")
    summary_path = _artifact_path(kb, item)
    summary = summary_path.read_text(encoding="utf-8").strip()
    message_text = format_lark_summary_message(summary, item)
    executable = binary or os.environ.get("BYTEWORKER_LARK_CLI_BIN", "lark-cli")
    environment = dict(os.environ)
    environment["LARKSUITE_CLI_NO_UPDATE_NOTIFIER"] = "1"
    environment["LARKSUITE_CLI_NO_SKILLS_NOTIFIER"] = "1"
    try:
        completed = subprocess.run(
            [
                executable,
                "im",
                "+messages-send",
                "--as",
                "bot",
                "--user-id",
                recipient_id,
                "--text",
                message_text,
                "--idempotency-key",
                outbox_id,
            ],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=60,
            env=environment,
        )
    except FileNotFoundError as exc:
        raise DreamingError(
            "DREAMING_DELIVERY_RUNTIME_MISSING",
            "找不到飞书消息运行时。",
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise DreamingError(
            "DREAMING_DELIVERY_TIMEOUT",
            "飞书摘要发送超时。",
        ) from exc
    raw = completed.stdout if completed.returncode == 0 else completed.stderr
    try:
        response = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DreamingError(
            "DREAMING_DELIVERY_FAILED",
            "飞书消息运行时未返回合法 JSON。",
        ) from exc
    if completed.returncode != 0 or not isinstance(response, Mapping) or not response.get("ok"):
        error = response.get("error") if isinstance(response, Mapping) else {}
        code = error.get("code") if isinstance(error, Mapping) else None
        if str(code) == "99992361":
            raise DreamingError(
                RECIPIENT_APP_MISMATCH, "飞书摘要收件人不属于发送应用。",
                hint=RECIPIENT_APP_HINT, details={"provider_code": 99992361},
            )
        if not isinstance(code, int) and not (isinstance(code, str) and code.isdecimal()):
            code = None
        raise DreamingError(
            "DREAMING_DELIVERY_FAILED",
            "飞书摘要发送失败。",
            details={"provider_code": code} if code is not None else {},
        )
    data = response.get("data")
    delivery_id = str(data.get("message_id", "")) if isinstance(data, Mapping) else ""
    if not delivery_id:
        raise DreamingError(
            "DREAMING_DELIVERY_FAILED",
            "飞书消息响应缺少 message_id。",
        )
    complete_delivery_unlocked(
        state,
        outbox_id=outbox_id,
        delivery_id=delivery_id,
        channel="lark_bot",
        now=current,
    )
    save_state_unlocked(kb, state)
    return {
        "outbox_id": outbox_id,
        "status": "delivered",
        "channel": "lark_bot",
        "delivery_id": delivery_id,
    }
