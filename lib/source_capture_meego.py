"""Read-only Meego source inspection and canonical snapshot capture."""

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


def meego_auth_status(
    *,
    runner: CommandRunner,
    host: str = "",
) -> dict[str, Any]:
    response = _run_auth_status(
        runner,
        ["auth", "status", "--format", "json"],
        provider="Meego",
    )
    authenticated = _first_value(response, ("authenticated",), False)
    resolved_host = str(
        _first_value(response, ("host",), host)
    ).strip() or host.strip()
    login_command = (
        f"meegle auth login --host {resolved_host}"
        if resolved_host
        else "meegle auth login --host <project.feishu.cn|meegle.com|自定义域名>"
    )
    return {
        "schema_version": AUTH_SCHEMA,
        "source_type": "meego",
        "authenticated": authenticated is True,
        "authorized": authenticated is True,
        "ready": authenticated is True,
        "host": resolved_host or None,
        "required_scopes": [],
        "missing_scopes": [],
        "action": None
        if authenticated is True
        else {
            "kind": "login",
            "command": login_command,
            "interactive": True,
            "message": "Meego 使用独立 OAuth；先选择与资源 URL 一致的站点再登录。",
        },
    }


def _meego_auth(
    runner: CommandRunner,
    *,
    host: str = "",
) -> Mapping[str, Any]:
    status = meego_auth_status(runner=runner, host=host)
    if status["ready"] is not True:
        action = status["action"]
        raise SourceCaptureError(
            "SOURCE_AUTH_REQUIRED",
            "Meego CLI 尚未登录",
            hint=f"运行 {action['command']} 完成 OAuth 登录。",
            details={
                "source_type": "meego",
                "auth_action": action,
            },
        )
    return status


def _resolve_meego(
    *,
    runner: CommandRunner,
    url: str,
    project_key: str,
    view_id: str,
    decoded: Mapping[str, Any] | None = None,
) -> tuple[dict[str, str], Mapping[str, Any]]:
    decoded = decoded or {}
    simple_name = ""
    if url and not decoded:
        value = runner.run(
            ["url", "decode", "--url", url, "--format", "json"],
            provider="Meego",
        ).data
        if not isinstance(value, Mapping):
            raise SourceCaptureError(
                "SOURCE_INVALID_RESPONSE",
                "Meego URL 解析结果不是对象",
            )
        decoded = value
    if decoded:
        url_kind = str(decoded.get("url_kind", ""))
        if url_kind in SUPPORTED_MEEGO_PROJECT_KINDS:
            raise SourceCaptureError(
                "SOURCE_SELECTION_REQUIRED",
                "Meego 空间主页不能用于 digest",
                hint=(
                    "请提供具体的 Story View 页面 URL，"
                    "例如包含 /storyView/<view_id> 的链接。"
                ),
            )
        if url_kind not in SUPPORTED_MEEGO_VIEW_KINDS:
            raise SourceCaptureError(
                "SOURCE_UNSUPPORTED_URL",
                "第一版只支持项目内需求 / 缺陷 / 通用工作项保存视图，"
                f"当前 url_kind={url_kind or 'unknown'}",
            )
        view_id = view_id or str(decoded.get("view_id", "")).strip()
        simple_name = str(decoded.get("simple_name", "")).strip()
    if not view_id:
        raise SourceCaptureError("SOURCE_COORDINATES_MISSING", "缺少 Meego view_id")

    _meego_auth(
        runner,
        host=str(decoded.get("host", "")).strip() if decoded else "",
    )
    if not project_key:
        if not simple_name:
            raise SourceCaptureError(
                "SOURCE_COORDINATES_MISSING",
                "缺少 Meego project_key；URL 也没有可解析的 simple_name",
            )
        result = runner.run(
            [
                "--envelope",
                "project",
                "search",
                "--params",
                json.dumps({"project_key": simple_name}, ensure_ascii=False),
                "--format",
                "json",
            ],
            provider="Meego",
        ).data
        project_key = _unique_string(
            result,
            ("project_key", "projectKey"),
            field="project_key",
        )
    return {
        "project_key": project_key,
        "view_id": view_id,
    }, decoded


def _meego_work_item_type(decoded: Mapping[str, Any]) -> str:
    explicit = str(
        decoded.get("work_item_type")
        or decoded.get("workItemType")
        or ""
    ).strip()
    if explicit:
        return explicit
    url_kind = str(decoded.get("url_kind", "")).strip()
    return MEEGO_WORK_ITEM_TYPES.get(url_kind, "")


def _meego_view_args(
    *,
    project_key: str,
    view_id: str,
    fields: Sequence[str],
    auto_paginate: bool,
) -> list[str]:
    result: list[str] = []
    if auto_paginate:
        result.append("--auto-paginate")
    result.extend(
        [
            "--envelope",
            "view",
            "get",
            "--project-key",
            project_key,
            "--view-id",
            view_id,
            "--page-num",
            "1",
        ]
    )
    for field in fields:
        result.extend(["--fields", field])
    result.extend(["--format", "json"])
    return result


def _canonical_meego_field_schema(field: Any) -> dict[str, Any]:
    if not isinstance(field, Mapping):
        return {}
    aliases = (
        ("field_key", ("field_key", "fieldKey", "key", "id")),
        ("field_name", ("field_name", "fieldName", "name")),
        ("field_type", ("field_type", "fieldType", "type")),
        ("field_desc", ("field_desc", "fieldDesc", "description")),
    )
    result: dict[str, Any] = {}
    for target, keys in aliases:
        for key in keys:
            if key in field and field[key] not in (None, ""):
                result[target] = field[key]
                break
    return result


def _meego_fields(
    *,
    runner: CommandRunner,
    project_key: str,
    work_item_type: str,
) -> list[dict[str, Any]]:
    if not work_item_type:
        return []
    response = runner.run(
        [
            "--auto-paginate",
            "--envelope",
            "workitem",
            "meta-fields",
            "--project-key",
            project_key,
            "--work-item-type",
            work_item_type,
            "--page-num",
            "1",
            "--format",
            "json",
        ],
        provider="Meego",
    )
    fields = _extract_items(response.data, ("list", "fields", "items"))
    canonical = [
        value
        for value in (_canonical_meego_field_schema(item) for item in fields)
        if value.get("field_key")
    ]
    canonical.sort(key=lambda item: str(item["field_key"]))
    return canonical


def inspect_meego(
    *,
    runner: CommandRunner,
    url: str = "",
    project_key: str = "",
    view_id: str = "",
    fields: Sequence[str] = (),
) -> dict[str, Any]:
    fields = _normalized_fields(fields)
    decoded: Mapping[str, Any] = {}
    if url:
        value = runner.run(
            ["url", "decode", "--url", url, "--format", "json"],
            provider="Meego",
        ).data
        if not isinstance(value, Mapping):
            raise SourceCaptureError(
                "SOURCE_INVALID_RESPONSE",
                "Meego URL 解析结果不是对象",
            )
        decoded = value
    coordinates, decoded = _resolve_meego(
        runner=runner,
        url=url,
        project_key=project_key,
        view_id=view_id,
        decoded=decoded,
    )
    work_item_type = _meego_work_item_type(decoded)
    field_schema = _meego_fields(
        runner=runner,
        project_key=coordinates["project_key"],
        work_item_type=work_item_type,
    )
    response = runner.run(
        _meego_view_args(
            project_key=coordinates["project_key"],
            view_id=coordinates["view_id"],
            fields=fields or ["name"],
            auto_paginate=False,
        ),
        provider="Meego",
    )
    items = _extract_record_items(
        response.data,
        keys=(
            "work_item_list",
            "workItemList",
            "work_items",
            "workItems",
            "items",
            "records",
            "list",
        ),
        id_keys=("work_item_id", "workItemId", "id"),
    )
    page = _pagination(response.data)
    title = str(
        _shallow_value(
            response.data,
            ("view_name", "viewName", "title", "name"),
            "",
        )
    ).strip()
    source_uid = (
        f"meego:{coordinates['project_key']}:{coordinates['view_id']}"
    )
    return {
        "schema_version": INSPECT_SCHEMA,
        "source_type": "meego",
        "source_uid": source_uid,
        "source_url": url,
        "title": title or f"Meego view {coordinates['view_id']}",
        "coordinates": coordinates,
        "selector": {"kind": "saved_view"},
        "requested_fields": fields,
        "work_item_type": work_item_type or None,
        "fields": field_schema,
        "field_count": len(field_schema),
        "sample_item_count": len(items),
        "estimated_total": page.get("total"),
        "has_more": _as_bool(page.get("has_more")),
        "url_kind": decoded.get("url_kind") if decoded else None,
        "read_only": True,
    }


def capture_meego(
    *,
    runner: CommandRunner,
    url: str = "",
    project_key: str = "",
    view_id: str = "",
    fields: Sequence[str],
    max_items: int = DEFAULT_MAX_ITEMS,
) -> dict[str, Any]:
    fields = _normalized_fields(fields)
    if not fields:
        raise SourceCaptureError(
            "SOURCE_FIELDS_REQUIRED",
            "Meego capture 至少需要一个 --field",
            hint="先运行 source inspect，再选择稳定字段 key。",
        )
    coordinates, _ = _resolve_meego(
        runner=runner,
        url=url,
        project_key=project_key,
        view_id=view_id,
    )
    response = runner.run(
        _meego_view_args(
            project_key=coordinates["project_key"],
            view_id=coordinates["view_id"],
            fields=fields,
            auto_paginate=True,
        ),
        provider="Meego",
    )
    page = _pagination(response.data)
    meta_page = _pagination(response.meta)
    truncated = (
        _as_bool(page.get("truncated")) is True
        or _as_bool(meta_page.get("truncated")) is True
    )
    has_more = _as_bool(page.get("has_more"))
    if truncated or has_more is True:
        raise SourceCaptureError(
            "SOURCE_INCOMPLETE",
            "Meego 自动分页仍返回未完成结果",
            hint="缩小保存视图范围后重试；不完整结果不会生成快照。",
        )
    records = _extract_record_items(
        response.data,
        keys=(
            "work_item_list",
            "workItemList",
            "work_items",
            "workItems",
            "items",
            "records",
            "list",
        ),
        id_keys=("work_item_id", "workItemId", "id"),
    )
    if len(records) > max_items:
        raise SourceCaptureError(
            "SOURCE_LIMIT_EXCEEDED",
            f"Meego 视图包含 {len(records)} 条，超过上限 {max_items}",
            hint="缩小保存视图或显式提高 --max-items。",
        )
    sanitized_records, removed_sensitive_parameters = _sanitize_source_value(records)
    ordered = _sort_and_validate_records(
        sanitized_records,
        id_keys=MEEGO_RECORD_ID_KEYS,
        provider="Meego",
    )
    source_uid = (
        f"meego:{coordinates['project_key']}:{coordinates['view_id']}"
    )
    snapshot = {
        "schema_version": SNAPSHOT_SCHEMA,
        "source_type": "meego",
        "source_uid": source_uid,
        "coordinates": coordinates,
        "fields": fields,
        "records": ordered,
    }
    anchors = [
        {
            "anchor_id": f"workitem:{meego_record_id(item)}",
            "kind": "meego_workitem",
            "precision": "exact",
            "locator": {
                "project_key": coordinates["project_key"],
                "work_item_id": meego_record_id(item),
                "view_id": coordinates["view_id"],
            },
            "open_url": url,
            "label": _label(item, meego_record_id(item)),
            **({"source_time": _source_time(item)} if _source_time(item) else {}),
        }
        for item in ordered
    ]
    return {
        "schema_version": CAPTURE_SCHEMA,
        "capture_mode": "snapshot",
        "captured_at": _captured_at(),
        "source_type": "meego",
        "source_uid": source_uid,
        "source_url": url,
        "title": str(
            _shallow_value(
                response.data,
                ("view_name", "viewName", "title", "name"),
                f"Meego view {coordinates['view_id']}",
            )
        ),
        "coordinates": coordinates,
        "requested_fields": fields,
        "pagination": {
            "complete": True,
            "item_count": len(ordered),
            "auto_paginated": True,
        },
        "sanitization": {
            "removed_sensitive_query_parameters": removed_sensitive_parameters,
        },
        "snapshot": snapshot,
        "content_hash": _sha256(snapshot),
        "anchors": anchors,
    }
