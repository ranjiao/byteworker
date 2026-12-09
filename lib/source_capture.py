"""Read-only source inspection, canonical snapshot capture, diffing, and IO facade.

Provider implementations live in dedicated modules:
- ``source_capture_common``: shared errors, CLI runner, sanitization, canonicalization
- ``source_capture_meego``: Meego auth, inspect, and capture
- ``source_capture_base``: Feishu Base auth, inspect, and capture
- ``source_capture_aeolus``: Aeolus auth, inspect, profile, and capture
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from aeolus_client import AeolusClient, AeolusClientError  # noqa: F401
from source_capture_common import *  # noqa: F401,F403
from source_capture_common import (  # noqa: F401
    _as_bool,
    _bounded,
    _canonical_bytes,
    _captured_at,
    _classify_cli_error,
    _extract_items,
    _extract_record_items,
    _find_values,
    _first_value,
    _label,
    _normalized_fields,
    _pagination,
    _process_failure,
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
from source_capture_meego import (  # noqa: F401
    _canonical_meego_field_schema,
    _meego_auth,
    _meego_fields,
    _meego_view_args,
    _meego_work_item_type,
    _resolve_meego,
    capture_meego,
    inspect_meego,
    meego_auth_status,
)
from source_capture_base import (  # noqa: F401
    _base_args,
    _base_auth,
    _base_metadata,
    _base_page,
    _canonical_field_schema,
    _field_matches,
    _resolve_base,
    _scope_set,
    base_auth_status,
    capture_base,
    inspect_base,
)
from source_capture_aeolus import (  # noqa: F401
    _aeolus_auth,
    _aeolus_client_error,
    _aeolus_dashboard,
    _aeolus_dataset_fields,
    _aeolus_filters_for_report,
    _aeolus_inspection,
    _aeolus_int,
    _aeolus_leaf_maps,
    _aeolus_normalize_rows,
    _aeolus_public_filters,
    _aeolus_reports,
    _parse_aeolus_where,
    _source_profile_capture_error,
    aeolus_auth_status,
    aeolus_client_from_environment,
    build_aeolus_profile,
    capture_aeolus,
    capture_aeolus_from_profile,
    inspect_aeolus,
)
from source_profiles import (  # noqa: F401
    ROUTINE_CADENCES,
    SourceProfileError,
    profile_revision,
    validate_profile,
)


def _snapshot_from_capture(value: Mapping[str, Any], *, label: str) -> Mapping[str, Any]:
    snapshot = value.get("snapshot")
    if not isinstance(snapshot, Mapping):
        raise SourceCaptureError(
            "SOURCE_DIFF_INVALID",
            f"{label} 文件缺少 snapshot 对象",
        )
    records = snapshot.get("records")
    if not isinstance(records, list):
        raise SourceCaptureError(
            "SOURCE_DIFF_INVALID",
            f"{label} snapshot 缺少 records 数组",
        )
    return snapshot


def _diff_id_keys(source_type: str) -> tuple[str, ...]:
    if source_type == "meego":
        return MEEGO_RECORD_ID_KEYS
    if source_type == "feishu_base":
        return ("record_id", "recordId", "id")
    if source_type == "aeolus":
        return ("record_id",)
    raise SourceCaptureError(
        "SOURCE_DIFF_UNSUPPORTED",
        f"source diff 暂不支持 source_type={source_type or 'unknown'}",
    )


def _changed_paths(before: Any, after: Any, prefix: str = "") -> list[str]:
    if before == after:
        return []
    if isinstance(before, Mapping) and isinstance(after, Mapping):
        result: list[str] = []
        for key in sorted(set(before) | set(after), key=str):
            child = f"{prefix}.{key}" if prefix else str(key)
            if key not in before or key not in after:
                result.append(child)
            else:
                result.extend(_changed_paths(before[key], after[key], child))
        return result
    if isinstance(before, list) and isinstance(after, list):
        return [prefix or "$"]
    return [prefix or "$"]


def _meego_role_order_independent(record: Mapping[str, Any]) -> dict[str, Any]:
    def normalize_roles(fields: Mapping[str, Any]) -> dict[str, Any]:
        result = dict(fields)
        for key in ("role_members", "roleMembers"):
            roles = fields.get(key)
            if isinstance(roles, list):
                result[key] = sorted((
                    {**role, "members": sorted(role["members"], key=_canonical_bytes)}
                    if isinstance(role, Mapping) and isinstance(role.get("members"), list)
                    else role
                    for role in roles
                ), key=_canonical_bytes)
        return result

    comparable = normalize_roles(record)
    for key in ("work_item_attribute", "workItemAttribute"):
        if isinstance(record.get(key), Mapping):
            comparable[key] = normalize_roles(record[key])
    return comparable


def diff_captures(
    *,
    current: Mapping[str, Any],
    previous: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    current_snapshot = _snapshot_from_capture(current, label="current")
    source_type = str(current_snapshot.get("source_type", "")).strip()
    source_uid = str(current_snapshot.get("source_uid", "")).strip()
    if not source_uid:
        raise SourceCaptureError(
            "SOURCE_DIFF_INVALID",
            "current snapshot 缺少 source_uid",
        )
    previous_snapshot: Mapping[str, Any] | None = None
    if previous is not None:
        previous_snapshot = _snapshot_from_capture(previous, label="previous")
        if (
            previous_snapshot.get("source_type") != source_type
            or previous_snapshot.get("source_uid") != source_uid
        ):
            raise SourceCaptureError(
                "SOURCE_DIFF_SOURCE_MISMATCH",
                "previous / current 不是同一个结构化来源",
                hint="只比较 source_type 与 source_uid 都一致的相邻完整快照。",
            )

    id_keys = _diff_id_keys(source_type)
    current_records = _sort_and_validate_records(
        current_snapshot["records"],
        id_keys=id_keys,
        provider="current snapshot",
    )
    previous_records = (
        _sort_and_validate_records(
            previous_snapshot["records"],
            id_keys=id_keys,
            provider="previous snapshot",
        )
        if previous_snapshot is not None
        else []
    )
    current_by_id = {
        _stable_id(item, id_keys): item for item in current_records
    }
    previous_by_id = {
        _stable_id(item, id_keys): item for item in previous_records
    }

    changes: list[dict[str, Any]] = []
    unchanged = 0
    if previous_snapshot is None:
        for record_id, record in current_by_id.items():
            changes.append(
                {
                    "change_type": "baseline",
                    "record_id": record_id,
                    "after": record,
                }
            )
    else:
        for record_id in sorted(set(current_by_id) | set(previous_by_id)):
            before = previous_by_id.get(record_id)
            after = current_by_id.get(record_id)
            if before is None:
                changes.append(
                    {
                        "change_type": "added",
                        "record_id": record_id,
                        "after": after,
                    }
                )
            elif after is None:
                changes.append(
                    {
                        "change_type": "left_view",
                        "record_id": record_id,
                        "before": before,
                    }
                )
            else:
                before_compare, after_compare = before, after
                if source_type == "meego" and before != after:
                    before_compare = _meego_role_order_independent(before)
                    after_compare = _meego_role_order_independent(after)
                changed_paths = _changed_paths(before_compare, after_compare)
                if not changed_paths:
                    unchanged += 1
                    continue
                changes.append(
                    {
                        "change_type": "changed",
                        "record_id": record_id,
                        "changed_paths": changed_paths,
                        "before": before,
                        "after": after,
                    }
                )

    counts = {
        key: sum(1 for item in changes if item["change_type"] == key)
        for key in ("baseline", "added", "changed", "left_view")
    }
    deterministic = {
        "schema_version": DIFF_SCHEMA,
        "source_type": source_type,
        "source_uid": source_uid,
        "previous_content_hash": (
            previous.get("content_hash") if previous is not None else None
        ),
        "current_content_hash": current.get("content_hash"),
        "summary": {
            **counts,
            "unchanged": unchanged,
            "current_total": len(current_records),
        },
        "left_view_semantics": (
            "记录只表示不再出现在当前保存视图中，不等于来源工作项已删除。"
        ),
        "changes": changes,
    }
    return {
        **deterministic,
        "generated_at": _captured_at(),
        "diff_hash": _sha256(deterministic),
    }


def read_capture(path: Path) -> Mapping[str, Any]:
    try:
        value = json.loads(path.expanduser().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceCaptureError(
            "SOURCE_DIFF_INVALID",
            f"无法读取 capture 文件: {path}",
        ) from exc
    if not isinstance(value, Mapping):
        raise SourceCaptureError(
            "SOURCE_DIFF_INVALID",
            f"capture 文件顶层不是对象: {path}",
        )
    return value


def validate_capture_output_path(path: Path, *, skill_root: Path) -> Path:
    resolved = path.expanduser().resolve()
    root = skill_root.resolve()
    if resolved == root or root in resolved.parents:
        raise SourceCaptureError(
            "SOURCE_OUTPUT_IN_SKILL_REPO",
            "业务快照不得写入 byteworker skill 仓库",
            hint="使用系统临时目录或知识库数据目录。",
        )
    return resolved


def _stage_capture(path: Path, capture: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, raw_temporary = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary = Path(raw_temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(capture, ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        return temporary
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise


def write_capture(path: Path, capture: Mapping[str, Any], *, skill_root: Path) -> None:
    resolved = validate_capture_output_path(path, skill_root=skill_root)
    temporary = _stage_capture(resolved, capture)
    try:
        os.replace(temporary, resolved)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_capture_pair(
    first_path: Path,
    first_capture: Mapping[str, Any],
    second_path: Path,
    second_capture: Mapping[str, Any],
    *,
    skill_root: Path,
) -> None:
    """Stage both outputs before replacing either; roll back the first on error."""

    first = validate_capture_output_path(first_path, skill_root=skill_root)
    second = validate_capture_output_path(second_path, skill_root=skill_root)
    if first == second:
        raise SourceCaptureError(
            "SOURCE_OUTPUT_PATH_CONFLICT",
            "--out 与 --bundle-out 必须指向不同文件",
        )

    first_temporary = _stage_capture(first, first_capture)
    second_temporary: Path | None = None
    first_backup: Path | None = None
    first_existed = first.exists()
    try:
        second_temporary = _stage_capture(second, second_capture)
        if first_existed:
            fd, raw_backup = tempfile.mkstemp(
                dir=first.parent,
                prefix=f".{first.name}.",
                suffix=".backup",
            )
            os.close(fd)
            first_backup = Path(raw_backup)
            shutil.copyfile(first, first_backup)

        os.replace(first_temporary, first)
        try:
            os.replace(second_temporary, second)
        except Exception:
            if first_backup is not None:
                os.replace(first_backup, first)
            elif first.exists():
                first.unlink()
            raise
    finally:
        for temporary in (
            first_temporary,
            second_temporary,
            first_backup,
        ):
            if temporary is not None and temporary.exists():
                temporary.unlink()
