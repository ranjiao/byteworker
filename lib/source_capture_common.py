"""Shared primitives, CLI runner, sanitization, and canonicalization for source capture."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import unquote_plus


INSPECT_SCHEMA = "byteworker-source-inspect/v1"
CAPTURE_SCHEMA = "byteworker-source-capture/v1"
SNAPSHOT_SCHEMA = "byteworker-source-snapshot/v1"
DIFF_SCHEMA = "byteworker-source-diff/v1"
MEEGO_RECORD_ID_KEYS = ("work_item_id", "workItemId", "id")
AUTH_SCHEMA = "byteworker-source-auth/v1"
DEFAULT_MAX_ITEMS = 1000
MAX_PAGES = 200
LOCATOR_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
BASE_READ_SCOPES = (
    "base:app:read",
    "base:table:read",
    "base:field:read",
    "base:view:read",
    "base:record:read",
)
SUPPORTED_MEEGO_VIEW_KINDS = {
    "view_story",
    "view_issue",
    "view_workitem",
}
SUPPORTED_MEEGO_PROJECT_KINDS = {
    "project_home",
    "project_overview",
}
SENSITIVE_QUERY_KEYS = {
    "access_token",
    "auth_token",
    "authorization",
    "bytecloud_jwt",
    "client_secret",
    "credential",
    "disposable_login_token",
    "secret",
    "sign",
    "signature",
    "titan_passport",
    "token",
}
URL_RE = re.compile(r"https?://[^\s<>\"']+")
MEEGO_WORK_ITEM_TYPES = {
    "view_story": "story",
    "view_issue": "issue",
}


class SourceCaptureError(RuntimeError):
    """A stable, user-actionable source adapter failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        hint: str = "",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.hint = hint
        self.details = dict(details or {})

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"code": self.code, "message": str(self)}
        if self.hint:
            result["hint"] = self.hint
        if self.details:
            result["details"] = self.details
        return result


@dataclass(frozen=True)
class CliResponse:
    data: Any
    meta: Mapping[str, Any]
    raw: Any


class CommandRunner:
    """Small injectable subprocess boundary used by the CLI-backed adapters."""

    def __init__(self, binary: str, *, timeout_seconds: int = 180) -> None:
        self.binary = binary
        self.timeout_seconds = timeout_seconds

    def run(self, args: Sequence[str], *, provider: str) -> CliResponse:
        completed = self._invoke(args, provider=provider)
        if completed.returncode != 0:
            raise _process_failure(
                stdout=completed.stdout,
                stderr=completed.stderr,
                returncode=completed.returncode,
                provider=provider,
            )
        try:
            raw = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise SourceCaptureError(
                "SOURCE_INVALID_RESPONSE",
                f"{provider} CLI 未返回合法 JSON",
                details={"stdout": _bounded(completed.stdout)},
            ) from exc
        return _unwrap_response(raw)

    def run_status(
        self,
        args: Sequence[str],
        *,
        provider: str,
    ) -> CliResponse:
        """Run an auth status command, preserving a structured logged-out result."""
        completed = self._invoke(args, provider=provider)
        structured_text = completed.stdout.strip() or completed.stderr.strip()
        try:
            raw = json.loads(structured_text)
        except json.JSONDecodeError as exc:
            if completed.returncode != 0:
                raise _process_failure(
                    stdout=completed.stdout,
                    stderr=completed.stderr,
                    returncode=completed.returncode,
                    provider=provider,
                ) from exc
            raise SourceCaptureError(
                "SOURCE_INVALID_RESPONSE",
                f"{provider} CLI 未返回合法 JSON",
                details={"stdout": _bounded(completed.stdout)},
            ) from exc
        if completed.returncode != 0 and not (
            isinstance(raw, Mapping) and raw.get("authenticated") is False
        ):
            raise _process_failure(
                stdout=completed.stdout,
                stderr=completed.stderr,
                returncode=completed.returncode,
                provider=provider,
            )
        return CliResponse(data=raw, meta={}, raw=raw)

    def _invoke(
        self,
        args: Sequence[str],
        *,
        provider: str,
    ) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                [self.binary, *args],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout_seconds,
                check=False,
                env={
                    **os.environ,
                    "LARKSUITE_CLI_NO_UPDATE_NOTIFIER": "1",
                    "LARKSUITE_CLI_NO_SKILLS_NOTIFIER": "1",
                },
            )
        except FileNotFoundError as exc:
            raise SourceCaptureError(
                "SOURCE_CLI_MISSING",
                f"找不到 {self.binary}",
                hint=f"先安装并确认 {self.binary} 在 PATH 中。",
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise SourceCaptureError(
                "SOURCE_TIMEOUT",
                f"{provider} 读取超时",
                hint="缩小视图范围后重试；超时结果不会生成快照。",
            ) from exc


def _bounded(value: str, limit: int = 2048) -> str:
    normalized = " ".join(value.split())
    return normalized if len(normalized) <= limit else normalized[: limit - 1] + "…"


def is_rate_limit_error(message: str) -> bool:
    lower = message.lower()
    return (
        any(marker in lower for marker in ("rate limit", "rate_limit", "too many requests", "throttl"))
        or re.search(r'(?:http(?: error)?|status(?:_code)?"?|code"?)\s*[:=]?\s*"?429\b', lower) is not None
    )


def _classify_cli_error(message: str) -> tuple[str, str]:
    lower = message.lower()
    if is_rate_limit_error(message):
        return ("SOURCE_RATE_LIMITED", "来源触发限流，降低并发后重试。")
    if "91403" in lower or "permission denied" in lower or "forbidden" in lower:
        return (
            "SOURCE_PERMISSION_DENIED",
            "当前用户缺少目标资源的读取权限；请让 Base / 表 / 视图或 Meego 空间的所有者"
            "授予访问权限。重复登录或自动切换 bot 通常不能解决。",
        )
    if any(
        token in lower
        for token in (
            "not logged in",
            "not authenticated",
            '"authenticated": false',
            '"authenticated":false',
            "no local token",
            "no credential",
            "missing_scopes",
            "missing_scope",
            "missing required scope",
            "auth login",
            "login required",
            "unauthorized",
        )
    ):
        return (
            "SOURCE_AUTH_REQUIRED",
            "先完成对应 CLI 的用户身份登录，再重试只读检查。",
        )
    if "not found" in lower or "不存在" in lower:
        return ("SOURCE_NOT_FOUND", "重新检查 URL 和视图是否仍然存在。")
    return ("SOURCE_CLI_ERROR", "查看底层 CLI 错误并修正后重试。")


def _process_failure(
    *,
    stdout: str,
    stderr: str,
    returncode: int,
    provider: str,
) -> SourceCaptureError:
    raw: Any = None
    structured_text = stdout.strip() or stderr.strip()
    if structured_text:
        try:
            raw = json.loads(structured_text)
        except json.JSONDecodeError:
            raw = None
    if isinstance(raw, Mapping):
        authenticated = raw.get("authenticated")
        if authenticated is False:
            reason = str(raw.get("reason", "")).strip()
            if reason.lower().startswith("server unreachable"):
                return SourceCaptureError(
                    "SOURCE_NETWORK_ERROR",
                    f"{provider} 认证服务暂时不可达",
                    hint="稍后重试；网络失败不会生成快照。",
                    details={"exit_code": returncode},
                )
            host_value = raw.get("host")
            host = str(host_value).strip() if host_value not in (None, "") else ""
            hint = "运行 meegle auth login 完成 OAuth 登录。"
            if host:
                hint = f"运行 meegle auth login --host {host} 完成 OAuth 登录。"
            return SourceCaptureError(
                "SOURCE_AUTH_REQUIRED",
                f"{provider} CLI 尚未登录",
                hint=hint,
                details={"exit_code": returncode},
            )
        error = raw.get("error")
        if isinstance(error, Mapping):
            message = str(
                error.get("message")
                or error.get("error")
                or f"{provider} CLI 命令执行失败"
            )
            classifier_input = json.dumps(raw, ensure_ascii=False)
            code, default_hint = _classify_cli_error(classifier_input)
            details: dict[str, Any] = {"exit_code": returncode}
            for key in ("type", "subtype", "missing_scopes"):
                if error.get(key) not in (None, "", []):
                    details[key] = error[key]
            return SourceCaptureError(
                code,
                _bounded(message),
                hint=_bounded(str(error.get("hint") or default_hint)),
                details=details,
            )
    message = _bounded(stderr or stdout or f"{provider} CLI 命令执行失败")
    code, hint = _classify_cli_error(message)
    return SourceCaptureError(
        code,
        message,
        hint=hint,
        details={"exit_code": returncode},
    )


def _unwrap_response(raw: Any) -> CliResponse:
    if not isinstance(raw, Mapping):
        return CliResponse(data=raw, meta={}, raw=raw)
    error = raw.get("error")
    if error not in (None, "", {}, []):
        if isinstance(error, Mapping):
            message = str(error.get("message") or error.get("error") or error)
        else:
            message = str(error)
        code, hint = _classify_cli_error(message)
        raise SourceCaptureError(code, _bounded(message), hint=hint)

    meta = raw.get("meta") if isinstance(raw.get("meta"), Mapping) else {}
    if "data" in raw and (
        "meta" in raw
        or "error" in raw
        or str(raw.get("status", "")).lower() in {"success", "error"}
        or set(raw).issubset(
            {
                "code",
                "msg",
                "message",
                "status",
                "data",
                "meta",
                "error",
                "context",
                "_notice",
            }
        )
    ):
        return CliResponse(data=raw.get("data"), meta=meta, raw=raw)
    return CliResponse(data=raw, meta=meta, raw=raw)


def _walk_mappings(value: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _walk_mappings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_mappings(child)


def _find_values(value: Any, keys: Sequence[str]) -> list[Any]:
    result: list[Any] = []
    for item in _walk_mappings(value):
        for key in keys:
            if key in item and item[key] not in (None, ""):
                result.append(item[key])
    return result


def _first_value(value: Any, keys: Sequence[str], default: Any = "") -> Any:
    values = _find_values(value, keys)
    return values[0] if values else default


def _shallow_value(value: Any, keys: Sequence[str], default: Any = "") -> Any:
    if not isinstance(value, Mapping):
        return default
    for key in keys:
        candidate = value.get(key)
        if candidate not in (None, ""):
            return candidate
    for wrapper in ("view", "base", "table", "info", "metadata"):
        nested = value.get(wrapper)
        if not isinstance(nested, Mapping):
            continue
        for key in keys:
            candidate = nested.get(key)
            if candidate not in (None, ""):
                return candidate
    return default


def _extract_items(value: Any, keys: Sequence[str]) -> list[Any]:
    if isinstance(value, list):
        return value
    if not isinstance(value, Mapping):
        return []
    for key in keys:
        candidate = value.get(key)
        if isinstance(candidate, list):
            return candidate
    for key in ("data", "result", "page"):
        candidate = value.get(key)
        if isinstance(candidate, Mapping):
            found = _extract_items(candidate, keys)
            if found:
                return found
    return []


def _extract_record_items(
    value: Any,
    *,
    keys: Sequence[str],
    id_keys: Sequence[str],
) -> list[Any]:
    candidates: list[list[Any]] = []

    def visit(current: Any) -> None:
        if isinstance(current, Mapping):
            for key in keys:
                candidate = current.get(key)
                if isinstance(candidate, list):
                    candidates.append(candidate)
            for child in current.values():
                visit(child)
        elif isinstance(current, list):
            for child in current:
                visit(child)

    if isinstance(value, list):
        candidates.append(value)
    visit(value)
    if not candidates:
        return []
    candidates.sort(
        key=lambda items: (
            sum(1 for item in items if _stable_id(item, id_keys)),
            len(items),
        ),
        reverse=True,
    )
    return candidates[0]


def _pagination(value: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not isinstance(value, Mapping):
        return result
    sources = [value]
    for key in ("pagination", "page_info", "pageInfo"):
        if isinstance(value.get(key), Mapping):
            sources.append(value[key])
    for source in sources:
        for source_key, target_key in (
            ("has_more", "has_more"),
            ("hasMore", "has_more"),
            ("total", "total"),
            ("total_count", "total"),
            ("totalCount", "total"),
            ("next_offset", "next_offset"),
            ("nextOffset", "next_offset"),
            ("next_page_token", "next_page_token"),
            ("nextPageToken", "next_page_token"),
            ("truncated", "truncated"),
        ):
            if source_key in source and target_key not in result:
                result[target_key] = source[source_key]
    return result


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in {"true", "false"}:
        return value.lower() == "true"
    return None


def _stable_id(item: Any, keys: Sequence[str]) -> str:
    if not isinstance(item, Mapping):
        return ""
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return str(value)
    for wrapper in (
        "work_item",
        "workItem",
        "work_item_info",
        "workItemInfo",
        "work_item_attribute",
        "workItemAttribute",
        "record",
    ):
        nested = item.get(wrapper)
        if not isinstance(nested, Mapping):
            continue
        for key in keys:
            value = nested.get(key)
            if value not in (None, ""):
                return str(value)
    return ""


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def meego_record_id(record: Any) -> str:
    return _stable_id(record, MEEGO_RECORD_ID_KEYS)


def _sanitize_url(url: str) -> tuple[str, int]:
    fragment_marker = ""
    base = url
    if "#" in base:
        base, fragment = base.split("#", 1)
        fragment_marker = "#" + fragment
    if "?" not in base:
        return url, 0
    prefix, query = base.split("?", 1)
    kept: list[str] = []
    removed = 0
    for part in query.split("&"):
        key = unquote_plus(part.split("=", 1)[0]).strip().lower()
        if key in SENSITIVE_QUERY_KEYS:
            removed += 1
        else:
            kept.append(part)
    sanitized = prefix
    if kept:
        sanitized += "?" + "&".join(kept)
    return sanitized + fragment_marker, removed


def _sanitize_source_value(value: Any) -> tuple[Any, int]:
    if isinstance(value, Mapping):
        result: dict[Any, Any] = {}
        removed = 0
        for key, child in value.items():
            sanitized, count = _sanitize_source_value(child)
            result[key] = sanitized
            removed += count
        return result, removed
    if isinstance(value, list):
        result_list: list[Any] = []
        removed = 0
        for child in value:
            sanitized, count = _sanitize_source_value(child)
            result_list.append(sanitized)
            removed += count
        return result_list, removed
    if isinstance(value, str):
        removed = 0

        def replace(match: re.Match[str]) -> str:
            nonlocal removed
            sanitized, count = _sanitize_url(match.group(0))
            removed += count
            return sanitized

        return URL_RE.sub(replace, value), removed
    return value, 0


def _sha256(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _captured_at() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _normalized_fields(fields: Sequence[str]) -> list[str]:
    return sorted(
        {
            str(field).strip()
            for field in fields
            if str(field).strip()
        }
    )


def _source_time(item: Any) -> str:
    value = _first_value(
        item,
        (
            "updated_at",
            "updated_time",
            "update_time",
            "modified_at",
            "modified_time",
        ),
        "",
    )
    return str(value) if value not in (None, "") else ""


def _label(item: Any, fallback: str) -> str:
    value = _first_value(
        item,
        (
            "name",
            "title",
            "work_item_name",
            "workItemName",
            "summary",
            "subject",
            "record_name",
        ),
        "",
    )
    return str(value).strip() or fallback


def _unique_string(value: Any, keys: Sequence[str], *, field: str) -> str:
    values = {str(item).strip() for item in _find_values(value, keys) if str(item).strip()}
    if len(values) == 1:
        return values.pop()
    if not values:
        raise SourceCaptureError(
            "SOURCE_COORDINATES_MISSING",
            f"响应中缺少 {field}",
        )
    raise SourceCaptureError(
        "SOURCE_AMBIGUOUS",
        f"响应中存在多个 {field}: {', '.join(sorted(values))}",
        hint="请提供更精确的 URL 或显式 ID。",
    )


def _run_auth_status(
    runner: CommandRunner,
    args: Sequence[str],
    *,
    provider: str,
) -> Any:
    status_method = getattr(runner, "run_status", None)
    if callable(status_method):
        return status_method(args, provider=provider).data
    return runner.run(args, provider=provider).data


def _sort_and_validate_records(
    records: Sequence[Any],
    *,
    id_keys: Sequence[str],
    provider: str,
) -> list[Any]:
    keyed: list[tuple[str, Any]] = []
    seen: set[str] = set()
    for item in records:
        item_id = _stable_id(item, id_keys)
        if not item_id:
            raise SourceCaptureError(
                "SOURCE_RECORD_ID_MISSING",
                f"{provider} 返回了没有稳定 ID 的记录",
                hint="无法建立精确 provenance，本次不生成快照。",
            )
        if not LOCATOR_ID_RE.fullmatch(item_id):
            raise SourceCaptureError(
                "SOURCE_RECORD_ID_INVALID",
                f"{provider} 返回了不能作为 provenance locator 的 ID",
                hint="本次不生成可能无法验证的快照。",
            )
        if item_id in seen:
            raise SourceCaptureError(
                "SOURCE_DUPLICATE_RECORD",
                f"{provider} 返回重复记录 ID {item_id}",
                hint="确认视图分页是否稳定后重试。",
            )
        seen.add(item_id)
        keyed.append((item_id, item))
    keyed.sort(key=lambda pair: pair[0])
    return [item for _, item in keyed]
