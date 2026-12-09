"""Read-only Feishu Base source inspection and canonical snapshot capture."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from source_capture_common import *  # noqa: F401,F403
from source_capture_common import (
    _as_bool,
    _bounded,
    _canonical_bytes,
    _captured_at,
    _extract_items,
    _extract_record_items,
    _find_values,
    _first_value,
    _label,
    _normalized_fields,
    _pagination,
    _run_auth_status,
    _sanitize_source_value,
    _sanitize_url,
    _sha256,
    _shallow_value,
    _sort_and_validate_records,
    _source_time,
    _stable_id,
    _unique_string,
    _unwrap_response,
    _walk_mappings,
)


def _scope_set(value: Any) -> set[str]:
    if isinstance(value, str):
        return {
            item
            for item in re.split(r"[\s,]+", value.strip())
            if item
        }
    if isinstance(value, (list, tuple, set)):
        return {
            str(item).strip()
            for item in value
            if str(item).strip()
        }
    return set()


def base_auth_status(*, runner: CommandRunner) -> dict[str, Any]:
    response = _run_auth_status(
        runner,
        # auth status defaults to JSON across the supported CLI line; older
        # releases reject the otherwise redundant --json flag.
        ["auth", "status", "--verify"],
        provider="飞书",
    )
    if not isinstance(response, Mapping):
        raise SourceCaptureError(
            "SOURCE_INVALID_RESPONSE",
            "lark-cli auth status 返回的不是对象",
        )
    identities = response.get("identities")
    user = (
        identities.get("user")
        if isinstance(identities, Mapping)
        and isinstance(identities.get("user"), Mapping)
        else {}
    )
    authenticated = bool(
        user.get("available") is True
        and str(user.get("status", "")).lower() == "ready"
        and str(user.get("tokenStatus", "")).lower() == "valid"
    )
    verified = bool(
        user.get("verified") is True
        or (
            str(response.get("identity", "")).lower() == "user"
            and response.get("verified") is True
        )
    )
    granted_scopes = _scope_set(user.get("scope"))
    missing_scopes = sorted(set(BASE_READ_SCOPES) - granted_scopes)
    ready = authenticated and verified and not missing_scopes
    scope_argument = " ".join(BASE_READ_SCOPES)
    if not authenticated:
        action_kind = "login_and_authorize"
        action_message = (
            "先完成 lark-cli 用户登录并授予 Base 摄取所需的最小只读 scopes。"
        )
    else:
        action_kind = "authorize"
        action_message = "当前用户已登录，但还缺少 Base 摄取所需的只读 scopes。"
    return {
        "schema_version": AUTH_SCHEMA,
        "source_type": "feishu_base",
        "identity": "user",
        "authenticated": authenticated,
        "verified": verified,
        "authorized": not missing_scopes,
        "ready": ready,
        "required_scopes": list(BASE_READ_SCOPES),
        "missing_scopes": missing_scopes,
        "action": None
        if ready
        else {
            "kind": action_kind,
            "command": (
                f'lark-cli auth login --scope "{scope_argument}" '
                "--no-wait --json"
            ),
            "interactive": True,
            "requires_qr": True,
            "message": action_message,
        },
    }


def _base_auth(runner: CommandRunner) -> Mapping[str, Any]:
    status = base_auth_status(runner=runner)
    if status["ready"] is not True:
        action = status["action"]
        missing = ", ".join(status["missing_scopes"])
        message = (
            "lark-cli 用户身份尚未登录"
            if not status["authenticated"]
            else f"lark-cli 用户身份缺少 Base 只读 scopes: {missing}"
        )
        raise SourceCaptureError(
            "SOURCE_AUTH_REQUIRED",
            message,
            hint=(
                f"运行 {action['command']} 发起授权；把返回的 verification_url 原样"
                "展示给用户并生成二维码，用户确认完成后再用 device_code 收尾。"
            ),
            details={
                "source_type": "feishu_base",
                "missing_scopes": status["missing_scopes"],
                "auth_action": action,
            },
        )
    return status


def _base_args(command: str, **values: Any) -> list[str]:
    result = ["base", command]
    for key, value in values.items():
        if value in (None, "", []):
            continue
        flag = "--" + key.replace("_", "-")
        if isinstance(value, (list, tuple)):
            for item in value:
                result.extend([flag, str(item)])
        else:
            result.extend([flag, str(value)])
    result.extend(["--as", "user", "--format", "json"])
    return result


def _base_page(
    *,
    runner: CommandRunner,
    command: str,
    item_keys: Sequence[str],
    values: Mapping[str, Any],
    limit: int,
    max_items: int,
) -> tuple[list[Any], dict[str, Any]]:
    offset = 0
    pages = 0
    records: list[Any] = []
    seen_ids: set[str] = set()
    while pages < MAX_PAGES:
        response = runner.run(
            _base_args(command, **values, offset=offset, limit=limit),
            provider="飞书多维表格",
        )
        pages += 1
        batch = _extract_items(response.data, item_keys)
        page = _pagination(response.data)
        total = page.get("total")
        try:
            total_int = int(total) if total not in (None, "") else None
        except (TypeError, ValueError):
            total_int = None
        if total_int is not None and total_int > max_items:
            raise SourceCaptureError(
                "SOURCE_LIMIT_EXCEEDED",
                f"多维表格结果预计 {total_int} 条，超过上限 {max_items}",
                hint="缩小保存视图或显式提高 --max-items。",
            )
        if len(records) + len(batch) > max_items:
            raise SourceCaptureError(
                "SOURCE_LIMIT_EXCEEDED",
                f"多维表格结果超过上限 {max_items}",
                hint="缩小保存视图或显式提高 --max-items。",
            )
        for item in batch:
            item_id = _stable_id(item, ("record_id", "recordId", "field_id", "fieldId", "id"))
            if item_id and item_id in seen_ids:
                raise SourceCaptureError(
                    "SOURCE_PAGINATION_STALLED",
                    f"多维表格分页重复返回 ID {item_id}",
                    hint="分页未可靠推进，本次不生成快照。",
                )
            if item_id:
                seen_ids.add(item_id)
            records.append(item)

        has_more = _as_bool(page.get("has_more"))
        if has_more is False:
            break
        if has_more is None and total_int is not None:
            if len(records) >= total_int:
                break
        elif has_more is None and len(batch) < limit:
            break
        if not batch:
            raise SourceCaptureError(
                "SOURCE_PAGINATION_STALLED",
                "多维表格返回空页但仍指示存在下一页",
                hint="本次不生成不完整快照。",
            )
        next_offset = page.get("next_offset")
        try:
            candidate = int(next_offset)
        except (TypeError, ValueError):
            candidate = offset + len(batch)
        if candidate <= offset:
            raise SourceCaptureError(
                "SOURCE_PAGINATION_STALLED",
                "多维表格分页 offset 未推进",
                hint="本次不生成不完整快照。",
            )
        offset = candidate
    else:
        raise SourceCaptureError(
            "SOURCE_INCOMPLETE",
            f"多维表格分页超过安全上限 {MAX_PAGES} 页",
            hint="缩小保存视图后重试。",
        )
    return records, {
        "complete": True,
        "pages": pages,
        "item_count": len(records),
    }


def _resolve_base(
    *,
    runner: CommandRunner,
    url: str,
    base_token: str,
    table_id: str,
    view_id: str,
) -> dict[str, str]:
    if url:
        response = runner.run(
            _base_args("+url-resolve", url=url),
            provider="飞书多维表格",
        ).data
        base_token = base_token or str(
            _first_value(response, ("base_token", "baseToken", "app_token"), "")
        ).strip()
        table_id = table_id or str(
            _first_value(response, ("table_id", "tableId"), "")
        ).strip()
        view_id = view_id or str(
            _first_value(response, ("view_id", "viewId"), "")
        ).strip()
    missing = [
        name
        for name, value in (
            ("base_token", base_token),
            ("table_id", table_id),
            ("view_id", view_id),
        )
        if not value
    ]
    if missing:
        raise SourceCaptureError(
            "SOURCE_COORDINATES_MISSING",
            "第一版只支持明确 Base 视图，缺少 " + ", ".join(missing),
            hint="提供含 table/view 参数的 Base URL，或显式传入这些 ID。",
        )
    return {
        "base_token": base_token,
        "table_id": table_id,
        "view_id": view_id,
    }


def _base_metadata(
    *,
    runner: CommandRunner,
    coordinates: Mapping[str, str],
) -> tuple[dict[str, Any], list[Any]]:
    common = {
        "base_token": coordinates["base_token"],
    }
    base = runner.run(
        _base_args("+base-get", **common),
        provider="飞书多维表格",
    ).data
    table = runner.run(
        _base_args(
            "+table-get",
            **common,
            table_id=coordinates["table_id"],
        ),
        provider="飞书多维表格",
    ).data
    view = runner.run(
        _base_args(
            "+view-get",
            **common,
            table_id=coordinates["table_id"],
            view_id=coordinates["view_id"],
        ),
        provider="飞书多维表格",
    ).data
    fields, _ = _base_page(
        runner=runner,
        command="+field-list",
        item_keys=("fields", "items", "list"),
        values={
            **common,
            "table_id": coordinates["table_id"],
        },
        limit=200,
        max_items=2000,
    )
    title_parts = []
    for value in (base, table, view):
        title = str(_shallow_value(value, ("name", "title"), "")).strip()
        if title and title not in title_parts:
            title_parts.append(title)
    return {
        "title": " / ".join(title_parts),
        "base": base,
        "table": table,
        "view": view,
    }, fields


def inspect_base(
    *,
    runner: CommandRunner,
    url: str = "",
    base_token: str = "",
    table_id: str = "",
    view_id: str = "",
) -> dict[str, Any]:
    _base_auth(runner)
    coordinates = _resolve_base(
        runner=runner,
        url=url,
        base_token=base_token,
        table_id=table_id,
        view_id=view_id,
    )
    metadata, fields = _base_metadata(runner=runner, coordinates=coordinates)
    source_uid = (
        f"feishu_base:{coordinates['base_token']}:"
        f"{coordinates['table_id']}:{coordinates['view_id']}"
    )
    return {
        "schema_version": INSPECT_SCHEMA,
        "source_type": "feishu_base",
        "source_uid": source_uid,
        "source_url": url,
        "title": metadata["title"]
        or f"Base view {coordinates['view_id']}",
        "coordinates": coordinates,
        "selector": {"kind": "saved_view"},
        "fields": fields,
        "field_count": len(fields),
        "read_only": True,
    }


def _field_matches(field: Any, requested: set[str]) -> bool:
    if not isinstance(field, Mapping):
        return False
    identifiers = {
        str(field.get(key, "")).strip()
        for key in ("field_id", "fieldId", "id", "name", "field_name")
    }
    return bool((identifiers - {""}) & requested)


def _canonical_field_schema(field: Any) -> dict[str, Any]:
    if not isinstance(field, Mapping):
        return {}
    aliases = (
        ("field_id", ("field_id", "fieldId", "id")),
        ("name", ("name", "field_name", "fieldName")),
        ("type", ("type", "field_type", "fieldType", "ui_type", "uiType")),
        ("is_primary", ("is_primary", "isPrimary")),
    )
    result: dict[str, Any] = {}
    for target, keys in aliases:
        for key in keys:
            if key in field and field[key] not in (None, ""):
                result[target] = field[key]
                break
    return result


def capture_base(
    *,
    runner: CommandRunner,
    url: str = "",
    base_token: str = "",
    table_id: str = "",
    view_id: str = "",
    fields: Sequence[str],
    max_items: int = DEFAULT_MAX_ITEMS,
    page_size: int = 200,
) -> dict[str, Any]:
    fields = _normalized_fields(fields)
    if not fields:
        raise SourceCaptureError(
            "SOURCE_FIELDS_REQUIRED",
            "多维表格 capture 至少需要一个 --field",
            hint="先运行 source inspect，从真实 field_id 或字段名中选择。",
        )
    _base_auth(runner)
    coordinates = _resolve_base(
        runner=runner,
        url=url,
        base_token=base_token,
        table_id=table_id,
        view_id=view_id,
    )
    metadata, field_schema = _base_metadata(
        runner=runner,
        coordinates=coordinates,
    )
    requested = {str(item).strip() for item in fields if str(item).strip()}
    matched_schema = [
        item for item in field_schema if _field_matches(item, requested)
    ]
    matched_names = {
        str(value).strip()
        for item in matched_schema
        if isinstance(item, Mapping)
        for value in (
            item.get("field_id"),
            item.get("fieldId"),
            item.get("id"),
            item.get("name"),
            item.get("field_name"),
        )
        if value not in (None, "")
    }
    missing = sorted(
        field
        for field in requested
        if field not in matched_names
        and not any(_field_matches(item, {field}) for item in matched_schema)
    )
    if missing:
        raise SourceCaptureError(
            "SOURCE_FIELD_NOT_FOUND",
            "多维表格不存在字段: " + ", ".join(missing),
            hint="重新运行 source inspect，使用真实 field_id 或精确字段名。",
        )
    records, pagination = _base_page(
        runner=runner,
        command="+record-list",
        item_keys=("records", "items", "list"),
        values={
            "base_token": coordinates["base_token"],
            "table_id": coordinates["table_id"],
            "view_id": coordinates["view_id"],
            "field_id": fields,
        },
        limit=page_size,
        max_items=max_items,
    )
    sanitized_records, removed_sensitive_parameters = _sanitize_source_value(records)
    ordered = _sort_and_validate_records(
        sanitized_records,
        id_keys=("record_id", "recordId", "id"),
        provider="多维表格",
    )
    ordered_fields = sorted(
        (_canonical_field_schema(item) for item in matched_schema),
        key=lambda item: _stable_id(
            item, ("field_id", "name")
        ),
    )
    source_uid = (
        f"feishu_base:{coordinates['base_token']}:"
        f"{coordinates['table_id']}:{coordinates['view_id']}"
    )
    snapshot = {
        "schema_version": SNAPSHOT_SCHEMA,
        "source_type": "feishu_base",
        "source_uid": source_uid,
        "coordinates": coordinates,
        "fields": ordered_fields,
        "records": ordered,
    }
    anchors = [
        {
            "anchor_id": f"record:{_stable_id(item, ('record_id', 'recordId', 'id'))}",
            "kind": "base_record",
            "precision": "exact",
            "locator": {
                "base_token": coordinates["base_token"],
                "table_id": coordinates["table_id"],
                "view_id": coordinates["view_id"],
                "record_id": _stable_id(item, ("record_id", "recordId", "id")),
            },
            "open_url": url,
            "label": _label(
                item,
                _stable_id(item, ("record_id", "recordId", "id")),
            ),
            **({"source_time": _source_time(item)} if _source_time(item) else {}),
        }
        for item in ordered
    ]
    return {
        "schema_version": CAPTURE_SCHEMA,
        "capture_mode": "snapshot",
        "captured_at": _captured_at(),
        "source_type": "feishu_base",
        "source_uid": source_uid,
        "source_url": url,
        "title": metadata["title"]
        or f"Base view {coordinates['view_id']}",
        "coordinates": coordinates,
        "requested_fields": fields,
        "pagination": pagination,
        "sanitization": {
            "removed_sensitive_query_parameters": removed_sensitive_parameters,
        },
        "snapshot": snapshot,
        "content_hash": _sha256(snapshot),
        "anchors": anchors,
    }
