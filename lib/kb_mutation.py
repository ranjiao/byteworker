"""Deterministic non-digest KB mutation plans and transactions."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from dashboard_settings import (
    DashboardError,
    DashboardSettings,
    LEGACY_PATH,
    REMINDER_HEADING,
    SETTINGS_PATH,
    WATCH_HEADING,
    Watch,
    load_dashboard_settings,
    parse_legacy,
    parse_settings,
    safe_path,
    settings_markdown,
)
from frontmatter import markdown_structure_issues, parse_frontmatter
from index_rebuild import rebuild_index as rebuild_index_in_process
from kb_write_txn import (
    atomic_write,
    kb_write_lock,
    restore_files,
    restore_git_index,
    snapshot_files,
    snapshot_git_index,
)
from node_patch import NodePatchError, apply_node_patch, sync_frontmatter_links
from provenance import report_citation_issues


MUTATION_SCHEMA = "byteworker-kb-mutation/v1"
SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
WRITE_MODES = {"replace", "replace_section", "replace_preserving_sections", "patch"}
WRITE_FIELDS = {
    "path",
    "mode",
    "content_path",
    "base_sha256",
    "section",
    "preserve_sections",
    "patch",
}
CONFLICT_DISPOSITIONS = {
    "no_conflict",
    "user_confirmed",
    "revision",
    "supersede",
}
CONTEXT_SECTIONS = {
    "我的身份",
    "我的职责范围",
    "我的当前重点",
    "主管方向",
    "当前约束",
    "交互与提醒偏好",
    "背景信息",
}
PRESERVABLE_SECTIONS = {
    "手动补充 / 备注",
    "长期关注",
    "需要关注",
}
DASHBOARD_SECTIONS = {WATCH_HEADING, REMINDER_HEADING}


class MutationError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PreparedWrite:
    path: Path
    relative_path: str
    content: bytes
    base_sha256: str
    mode: str


@dataclass(frozen=True)
class MutationValidation:
    plan: Mapping[str, Any]
    writes: tuple[PreparedWrite, ...]
    rebuild_index: bool
    retire_dashboard: Path | None = None


def sha256_bytes(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _git(
    kb: Path,
    args: Sequence[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        ["git", *args],
        cwd=kb,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and completed.returncode != 0:
        raise MutationError(
            "KB_MUTATION_GIT_ERROR",
            completed.stderr.strip() or completed.stdout.strip() or "git 命令失败",
        )
    return completed


def _dirty_paths(kb: Path) -> set[str]:
    output = _git(kb, ["status", "--porcelain=v1", "-z"]).stdout
    chunks = output.split("\0")
    paths: set[str] = set()
    index = 0
    while index < len(chunks):
        entry = chunks[index]
        if not entry:
            index += 1
            continue
        status = entry[:2]
        value = entry[3:]
        if status.startswith(("R", "C")):
            index += 1
            if index < len(chunks):
                value = chunks[index]
        paths.add(value)
        index += 1
    return paths


def _load_plan(path: Path, skill_root: Path) -> Mapping[str, Any]:
    resolved = path.expanduser().resolve()
    if resolved.is_relative_to(skill_root.resolve()):
        raise MutationError(
            "KB_MUTATION_PLAN_IN_SKILL_REPO",
            "mutation plan 含业务内容，不得放入 skill 仓库",
        )
    try:
        value = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            f"无法读取 mutation plan: {exc}",
        ) from exc
    if not isinstance(value, Mapping):
        raise MutationError("KB_MUTATION_PLAN_INVALID", "mutation plan 顶层必须是对象")
    return value


def _target(kb: Path, value: Any) -> tuple[Path, str]:
    relative = str(value or "").strip()
    candidate = Path(relative)
    if not relative or candidate.is_absolute() or ".." in candidate.parts:
        raise MutationError("KB_MUTATION_PATH_INVALID", f"非法目标路径: {relative}")
    unresolved = kb / candidate
    current = kb
    for part in candidate.parts:
        current /= part
        if current.is_symlink():
            raise MutationError(
                "KB_MUTATION_PATH_INVALID",
                f"目标路径不得经过符号链接: {relative}",
            )
    resolved = unresolved.resolve()
    if not resolved.is_relative_to(kb):
        raise MutationError("KB_MUTATION_PATH_INVALID", f"目标越出 KB: {relative}")
    if relative.startswith("reports/im/"):
        raise MutationError(
            "KB_MUTATION_PATH_FORBIDDEN",
            f"reports/im 是已移除 Inbox 的只读历史目录: {relative}",
        )
    allowed = (
        relative in {"context.md", SETTINGS_PATH}
        or (relative.startswith("knowledge/") and relative.endswith(".md"))
        or (relative.startswith("reports/") and relative.endswith(".md"))
    )
    if not allowed:
        raise MutationError(
            "KB_MUTATION_PATH_FORBIDDEN",
            f"mutation 只允许 context/settings/knowledge/reports: {relative}",
        )
    return resolved, relative


def _candidate_content(
    value: Any,
    *,
    skill_root: Path,
) -> bytes:
    path = Path(str(value or "")).expanduser().resolve()
    if path.is_relative_to(skill_root.resolve()):
        raise MutationError(
            "KB_MUTATION_CONTENT_IN_SKILL_REPO",
            "候选内容含业务数据，不得放入 skill 仓库",
        )
    try:
        content = path.read_bytes()
        content.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MutationError(
            "KB_MUTATION_CONTENT_INVALID",
            f"候选内容必须是可读 UTF-8 文件: {exc}",
        ) from exc
    if len(content) > 2 * 1024 * 1024:
        raise MutationError(
            "KB_MUTATION_CONTENT_TOO_LARGE",
            "单个候选内容不得超过 2 MiB",
        )
    return content


def _section_span(text: str, heading: str) -> tuple[int, int]:
    match = re.search(rf"(?m)^##[ \t]+{re.escape(heading)}[ \t]*\r?$", text)
    if match is None:
        raise MutationError(
            "KB_MUTATION_SECTION_MISSING",
            f"目标缺少固定章节: {heading}",
        )
    following = re.search(r"(?m)^##[ \t]+.+$", text[match.end() :])
    end = match.end() + following.start() if following else len(text)
    return match.start(), end


def _replace_section(target: str, heading: str, body: str) -> str:
    if heading not in CONTEXT_SECTIONS | PRESERVABLE_SECTIONS | DASHBOARD_SECTIONS:
        raise MutationError(
            "KB_MUTATION_SECTION_FORBIDDEN",
            f"不允许修改未登记章节: {heading}",
        )
    if re.search(r"(?m)^##[ \t]+", body):
        raise MutationError(
            "KB_MUTATION_SECTION_INVALID",
            "章节 body 不得包含二级标题",
        )
    start, end = _section_span(target, heading)
    heading_line = target[start : target.find("\n", start) + 1]
    if not heading_line:
        heading_line = f"## {heading}\n"
    replacement = heading_line
    if body.strip():
        replacement += body.strip() + "\n"
    tail = target[end:]
    return target[:start] + replacement + ("\n" + tail if tail else "")


def _preserve_sections(
    target: str,
    candidate: str,
    headings: Sequence[str],
) -> str:
    rendered = candidate
    for heading in headings:
        if heading not in PRESERVABLE_SECTIONS:
            raise MutationError(
                "KB_MUTATION_SECTION_FORBIDDEN",
                f"不允许声明保留章节: {heading}",
            )
        old_start, old_end = _section_span(target, heading)
        new_start, new_end = _section_span(rendered, heading)
        rendered = (
            rendered[:new_start]
            + target[old_start:old_end]
            + rendered[new_end:]
        )
    return rendered


def _prepare_write(
    kb: Path,
    raw: Mapping[str, Any],
    *,
    skill_root: Path,
) -> PreparedWrite:
    unknown = sorted(set(raw) - WRITE_FIELDS)
    if unknown:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "write 含未知字段: " + ", ".join(unknown),
        )
    target, relative = _target(kb, raw.get("path"))
    mode = str(raw.get("mode", "replace")).strip()
    if mode not in WRITE_MODES:
        raise MutationError("KB_MUTATION_PLAN_INVALID", f"未知 write mode: {mode}")
    if mode == "replace" and (
        "section" in raw or "preserve_sections" in raw
    ):
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "replace 不接受 section/preserve_sections",
        )
    if mode == "replace_section" and "preserve_sections" in raw:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "replace_section 不接受 preserve_sections",
        )
    if mode == "replace_preserving_sections" and "section" in raw:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "replace_preserving_sections 不接受 section",
        )
    base = str(raw.get("base_sha256", "")).strip()
    current = target.read_bytes() if target.is_file() else None
    if current is None:
        if base:
            raise MutationError(
                "KB_MUTATION_BASE_MISMATCH",
                f"新建目标的 base_sha256 必须为空: {relative}",
            )
    elif not SHA_RE.fullmatch(base) or sha256_bytes(current) != base:
        raise MutationError(
            "KB_MUTATION_BASE_MISMATCH",
            f"目标在分析后已变化: {relative}",
        )
    if mode == "patch":
        if "section" in raw or "preserve_sections" in raw:
            raise MutationError(
                "KB_MUTATION_PLAN_INVALID",
                "patch 不接受 section/preserve_sections",
            )
        if current is None:
            raise MutationError(
                "KB_MUTATION_TARGET_MISSING",
                f"patch 要求目标已存在: {relative}",
            )
        if not relative.startswith("knowledge/"):
            raise MutationError(
                "KB_MUTATION_PLAN_INVALID",
                "patch mode 仅支持 knowledge/ 节点",
            )
        patch_obj = raw.get("patch")
        if patch_obj is None and raw.get("content_path"):
            raw_bytes = _candidate_content(raw.get("content_path"), skill_root=skill_root)
            try:
                patch_obj = json.loads(raw_bytes.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise MutationError("KB_MUTATION_PLAN_INVALID", f"patch JSON 无效: {exc}") from exc
        try:
            content = apply_node_patch(current.decode("utf-8"), patch_obj).encode("utf-8")
        except NodePatchError as exc:
            raise MutationError("KB_MUTATION_PLAN_INVALID", str(exc)) from exc
    else:
        candidate = _candidate_content(raw.get("content_path"), skill_root=skill_root)
        if mode == "replace":
            content = candidate
        elif current is None:
            raise MutationError(
                "KB_MUTATION_TARGET_MISSING",
                f"{mode} 要求目标已存在: {relative}",
            )
        elif mode == "replace_section":
            heading = str(raw.get("section", "")).strip()
            content = _replace_section(
                current.decode("utf-8"),
                heading,
                candidate.decode("utf-8"),
            ).encode("utf-8")
        else:
            headings = raw.get("preserve_sections")
            if not isinstance(headings, list) or not headings:
                raise MutationError(
                    "KB_MUTATION_PLAN_INVALID",
                    "replace_preserving_sections 要求非空 preserve_sections",
                )
            content = _preserve_sections(
                current.decode("utf-8"),
                candidate.decode("utf-8"),
                [str(item).strip() for item in headings],
            ).encode("utf-8")
    if relative == "context.md" and len(content) > 32 * 1024:
        raise MutationError(
            "KB_MUTATION_CONTEXT_TOO_LARGE",
            "context.md 不得超过 32 KiB；请先归档过期条目",
        )
    if relative == SETTINGS_PATH:
        if mode == "replace_preserving_sections" or (
            mode == "replace_section" and str(raw.get("section", "")).strip() not in DASHBOARD_SECTIONS
        ):
            raise MutationError("KB_MUTATION_SECTION_FORBIDDEN", "看板设置仅支持修改长期关注或看板提醒章节")
        try:
            parse_settings(content.decode("utf-8"))
        except DashboardError as exc:
            raise MutationError(exc.code, str(exc)) from exc
    if relative.startswith("knowledge/"):
        text = content.decode("utf-8")
        previous = current.decode("utf-8") if current is not None else ""
        issues = markdown_structure_issues(text)
        if current is not None:
            issues -= markdown_structure_issues(previous)
        if not parse_frontmatter(text)[1].strip() and (
            current is None or parse_frontmatter(previous)[1].strip()
        ):
            issues.add("节点正文为空")
        if issues:
            raise MutationError(
                "KB_MUTATION_CONTENT_INVALID", f"{relative}: " + "；".join(sorted(issues))
            )
    if relative.startswith("reports/"):
        missing, _ = report_citation_issues(content.decode("utf-8"))
        if missing and current is not None:
            missing -= report_citation_issues(current.decode("utf-8"))[0]
        if missing:
            raise MutationError(
                "KB_MUTATION_CONTENT_INVALID",
                f"{relative}: 正文引用没有对应条目: " + ", ".join(sorted(missing)),
            )
    return PreparedWrite(target, relative, content, base, mode)


def _list_ids(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item).strip().strip("'\"") for item in value if str(item).strip()}
    if value:
        return {str(value).strip()}
    return set()


def _expand_mutation_backlinks(
    kb: Path,
    prepared: list[PreparedWrite],
) -> list[PreparedWrite]:
    touched_paths = {item.relative_path for item in prepared}
    # Map existing node_id -> path for quick backlink lookup.
    existing_paths: dict[str, Path] = {}
    root = kb / "knowledge"
    if root.is_dir():
        for path in sorted(root.glob("**/*.md")):
            if not path.is_file():
                continue
            fm, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
            nid = str(fm.get("id", "")).strip()
            if nid:
                existing_paths[nid] = path

    add_map: dict[str, set[str]] = {}
    remove_map: dict[str, set[str]] = {}
    for item in prepared:
        if not item.relative_path.startswith("knowledge/"):
            continue
        new_fm, _ = parse_frontmatter(item.content.decode("utf-8"))
        node_id = str(new_fm.get("id", "")).strip()
        if not node_id:
            continue
        new_links = _list_ids(new_fm.get("links"))
        old_links: set[str] = set()
        if item.path.is_file():
            old_fm, _ = parse_frontmatter(item.path.read_text(encoding="utf-8"))
            old_links = _list_ids(old_fm.get("links"))
        for target_id in new_links - old_links:
            if target_id != node_id:
                add_map.setdefault(target_id, set()).add(node_id)
        for target_id in old_links - new_links:
            if target_id != node_id:
                remove_map.setdefault(target_id, set()).add(node_id)

    expanded = list(prepared)
    for target_id in sorted(set(add_map) | set(remove_map)):
        target_path = existing_paths.get(target_id)
        if target_path is None:
            continue
        rel = str(target_path.relative_to(kb))
        if rel in touched_paths:
            continue
        current_bytes = target_path.read_bytes()
        updated_text = sync_frontmatter_links(
            current_bytes.decode("utf-8"),
            add=sorted(add_map.get(target_id, set())),
            remove=sorted(remove_map.get(target_id, set())),
        )
        updated_bytes = updated_text.encode("utf-8")
        if updated_bytes != current_bytes:
            expanded.append(
                PreparedWrite(
                    path=target_path,
                    relative_path=rel,
                    content=updated_bytes,
                    base_sha256=sha256_bytes(current_bytes),
                    mode="patch",
                )
            )
            touched_paths.add(rel)
    return expanded


def validate_mutation(
    kb: Path,
    plan_path: Path,
    skill_root: Path,
) -> MutationValidation:
    kb = kb.expanduser().resolve()
    skill_root = skill_root.resolve()
    plan = _load_plan(plan_path, skill_root)
    allowed_top = {
        "schema_version",
        "operation",
        "conflict_disposition",
        "conflict_evidence",
        "writes",
        "journal",
        "commit",
        "retire_dashboard_sha256",
        "auto_sync_backlinks",
    }
    unknown = sorted(set(plan) - allowed_top)
    if unknown:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "mutation plan 含未知字段: " + ", ".join(unknown),
        )
    if plan.get("schema_version") != MUTATION_SCHEMA:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            f"schema_version 必须是 {MUTATION_SCHEMA}",
        )
    operation = str(plan.get("operation", "")).strip()
    if operation not in {"update", "context", "dashboard", "report"}:
        raise MutationError("KB_MUTATION_PLAN_INVALID", "operation 非法")
    raw_writes = plan.get("writes")
    if not isinstance(raw_writes, list) or not raw_writes:
        raise MutationError("KB_MUTATION_PLAN_INVALID", "writes 必须是非空数组")
    prepared: list[PreparedWrite] = []
    for item in raw_writes:
        if not isinstance(item, Mapping):
            raise MutationError("KB_MUTATION_PLAN_INVALID", "write 必须是对象")
        prepared.append(_prepare_write(kb, item, skill_root=skill_root))
    if operation == "update" and plan.get("auto_sync_backlinks") is True:
        prepared = _expand_mutation_backlinks(kb, prepared)
    writes = tuple(prepared)
    relatives = [item.relative_path for item in writes]
    if len(set(relatives)) != len(relatives):
        raise MutationError("KB_MUTATION_PLAN_INVALID", "writes 目标路径不得重复")
    target_matches_operation = {
        "context": lambda path: path == "context.md",
        "dashboard": lambda path: path == SETTINGS_PATH,
        "report": lambda path: path.startswith("reports/"),
        "update": lambda path: path.startswith("knowledge/"),
    }[operation]
    mismatched = [path for path in relatives if not target_matches_operation(path)]
    if mismatched:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            f"{operation} operation 不允许目标: " + ", ".join(mismatched),
        )
    retire_dashboard = None
    retire_hash = plan.get("retire_dashboard_sha256")
    if retire_hash is not None and operation != "dashboard":
        raise MutationError("KB_MUTATION_PLAN_INVALID", "只有 dashboard operation 可以迁移旧看板")
    if operation == "dashboard":
        try:
            legacy = safe_path(kb, LEGACY_PATH)
            if retire_hash is not None:
                original_bytes = legacy.read_bytes() if legacy.is_file() else b""
                if not original_bytes or retire_hash != sha256_bytes(original_bytes):
                    raise MutationError("KB_MUTATION_BASE_MISMATCH", "旧看板在迁移分析后已变化")
                original = parse_legacy(original_bytes.decode("utf-8"))
                candidate = parse_settings(writes[0].content.decode("utf-8"))
                current = writes[0].path
                if original != candidate or (
                    current.exists() and candidate != parse_settings(current.read_text(encoding="utf-8"))
                ):
                    raise MutationError("DASHBOARD_MIGRATION_MISMATCH", "迁移前后的长期关注或看板提醒不一致")
                retire_dashboard = legacy
            elif legacy.exists():
                raise MutationError("DASHBOARD_MIGRATION_REQUIRED", "请先迁移旧看板，再修改看板设置")
            elif writes[0].base_sha256 and writes[0].mode != "replace_section":
                raise MutationError("KB_MUTATION_SECTION_FORBIDDEN", "已有看板设置必须按章节修改")
        except DashboardError as exc:
            raise MutationError(exc.code, str(exc)) from exc
    if any(path.startswith("knowledge/") for path in relatives):
        disposition = str(plan.get("conflict_disposition", "")).strip()
        if disposition not in CONFLICT_DISPOSITIONS:
            raise MutationError(
                "KB_MUTATION_CONFLICT_UNDECLARED",
                "knowledge mutation 必须声明 conflict_disposition",
            )
        if disposition != "no_conflict":
            evidence = plan.get("conflict_evidence")
            if not isinstance(evidence, list) or not any(
                str(item).strip() for item in evidence
            ):
                raise MutationError(
                    "KB_MUTATION_CONFLICT_EVIDENCE_MISSING",
                    "非 no_conflict 的 knowledge mutation 必须提供 conflict_evidence",
                )
    journal = plan.get("journal")
    if not isinstance(journal, Mapping):
        raise MutationError("KB_MUTATION_PLAN_INVALID", "journal 必须是对象")
    for field in ("action", "summary"):
        value = str(journal.get(field, "")).strip()
        if not value or "\n" in value or len(value) > 500:
            raise MutationError(
                "KB_MUTATION_PLAN_INVALID",
                f"journal.{field} 必须是有限单行文本",
            )
    commit = plan.get("commit")
    message = (
        str(commit.get("message", "")).strip()
        if isinstance(commit, Mapping)
        else ""
    )
    if not message or "\n" in message or len(message) > 200:
        raise MutationError(
            "KB_MUTATION_PLAN_INVALID",
            "commit.message 必须是有限单行文本",
        )
    return MutationValidation(
        plan=plan,
        writes=writes,
        rebuild_index=any(path.startswith("knowledge/") for path in relatives),
        retire_dashboard=retire_dashboard,
    )


def validation_report(result: MutationValidation) -> dict[str, Any]:
    return {
        "status": "valid",
        "operation": result.plan["operation"],
        "writes": [
            {
                "path": item.relative_path,
                "mode": item.mode,
                "content_sha256": sha256_bytes(item.content),
            }
            for item in result.writes
        ],
        "index_rebuild": result.rebuild_index,
        **({"retire": LEGACY_PATH} if result.retire_dashboard else {}),
    }


def _journal_content(
    existing: bytes | None,
    *,
    now: datetime,
    action: str,
    summary: str,
    targets: Sequence[str],
) -> bytes:
    text = (
        existing.decode("utf-8")
        if existing is not None
        else f"# {now:%Y-%m-%d}\n\n"
    )
    if text and not text.endswith("\n"):
        text += "\n"
    line = (
        f"- {now:%H:%M} {action} | targets={','.join(targets)} | "
        f"{summary}\n"
    )
    return (text + line).encode("utf-8")


def _head(kb: Path) -> str:
    return _git(kb, ["rev-parse", "HEAD"]).stdout.strip()


def _restore_head(kb: Path, head: str) -> None:
    current = _head(kb)
    if current == head:
        return
    moved = _git(
        kb,
        ["update-ref", "HEAD", head, current],
        check=False,
    )
    if moved.returncode != 0:
        raise MutationError(
            "KB_MUTATION_ROLLBACK_ERROR",
            moved.stderr.strip() or "无法回滚 mutation commit 引用",
        )


def execute_mutation(
    kb: Path,
    plan_path: Path,
    skill_root: Path,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    kb = kb.expanduser().resolve()
    skill_root = skill_root.resolve()
    if not (kb / ".git").is_dir():
        raise MutationError("KB_MUTATION_KB_INVALID", "知识库不是本地 Git 仓库")
    now = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    with kb_write_lock(kb):
        result = validate_mutation(kb, plan_path, skill_root)
        remotes = _git(kb, ["remote"]).stdout.splitlines()
        if remotes:
            raise MutationError(
                "KB_MUTATION_REMOTE_FORBIDDEN",
                "知识库 Git 配置了 remote，拒绝写入",
            )
        staged = _git(kb, ["diff", "--cached", "--name-only"]).stdout.splitlines()
        if staged:
            raise MutationError(
                "KB_MUTATION_GIT_DIRTY",
                "知识库已有 staged 变更，拒绝混入 mutation commit",
            )
        journal_path = (
            kb
            / "journal"
            / now.strftime("%Y-%m")
            / f"{now:%Y-%m-%d}.md"
        )
        target_paths = [item.path for item in result.writes]
        if result.retire_dashboard:
            target_paths.append(result.retire_dashboard)
        if result.rebuild_index:
            target_paths.append(kb / "INDEX.md")
        target_paths.append(journal_path)
        relative_paths = [str(path.relative_to(kb)) for path in target_paths]
        overlap = sorted(_dirty_paths(kb) & set(relative_paths))
        if overlap:
            raise MutationError(
                "KB_MUTATION_GIT_DIRTY",
                "mutation 目标已有未提交修改: " + ", ".join(overlap),
            )
        snapshots = snapshot_files(target_paths)
        if result.retire_dashboard:
            baseline = snapshots[result.retire_dashboard]
            if baseline is None or sha256_bytes(baseline) != result.plan["retire_dashboard_sha256"]:
                raise MutationError("KB_MUTATION_BASE_MISMATCH", "旧看板在迁移分析后已变化")
        git_index = snapshot_git_index(kb)
        head = _head(kb)
        staged_by_txn = False
        try:
            for item in result.writes:
                atomic_write(item.path, item.content)
            if result.retire_dashboard:
                saved = result.writes[0].path.read_bytes()
                if saved != result.writes[0].content:
                    raise MutationError("DASHBOARD_MIGRATION_MISMATCH", "迁移后读取的设置与已校验候选不符")
                result.retire_dashboard.unlink()
            if result.rebuild_index:
                try:
                    rebuild_index_in_process(kb, skill_root=skill_root)
                except Exception as exc:
                    raise MutationError("KB_MUTATION_INDEX_ERROR", str(exc)) from exc
            journal = result.plan["journal"]
            atomic_write(
                journal_path,
                _journal_content(
                    snapshots[journal_path],
                    now=now,
                    action=str(journal["action"]).strip(),
                    summary=str(journal["summary"]).strip(),
                    targets=[item.relative_path for item in result.writes],
                ),
            )
            diff_check = _git(
                kb,
                ["diff", "--check", "--", *relative_paths],
                check=False,
            )
            if diff_check.returncode != 0:
                raise MutationError(
                    "KB_MUTATION_DIFF_ERROR",
                    diff_check.stdout.strip() or diff_check.stderr.strip(),
                )
            staged_by_txn = True
            _git(kb, ["add", "--", *relative_paths])
            staged_after = set(
                _git(kb, ["diff", "--cached", "--name-only", "--no-renames"]).stdout.splitlines()
            )
            unexpected = staged_after - set(relative_paths)
            if unexpected or not staged_after or (result.retire_dashboard and LEGACY_PATH not in staged_after):
                raise MutationError(
                    "KB_MUTATION_STAGE_MISMATCH",
                    "mutation 暂存路径越界或没有产生变更",
                )
            _git(
                kb,
                ["commit", "-m", str(result.plan["commit"]["message"]).strip()],
            )
            commit = _git(kb, ["rev-parse", "HEAD"]).stdout.strip()
        except Exception as exc:
            rollback_error: Exception | None = None
            try:
                _restore_head(kb, head)
            except Exception as restore_exc:
                rollback_error = restore_exc
            finally:
                if staged_by_txn:
                    restore_git_index(kb, git_index)
                restore_files(snapshots)
            if rollback_error is not None:
                raise MutationError(
                    "KB_MUTATION_ROLLBACK_ERROR",
                    f"{exc}; 回滚 Git HEAD 失败: {rollback_error}",
                ) from exc
            raise
    return {
        "status": "committed",
        "operation": result.plan["operation"],
        "paths": [item.relative_path for item in result.writes],
        "journal": str(journal_path.relative_to(kb)),
        "index_rebuilt": result.rebuild_index,
        "commit": commit,
        **({"retired": LEGACY_PATH} if result.retire_dashboard else {}),
    }


def migrate_dashboard(kb: Path, skill_root: Path, *, apply: bool = False) -> dict[str, Any]:
    """Validate or commit the lossless migration of manual items from the old view."""
    kb = kb.expanduser().resolve()
    try:
        legacy = safe_path(kb, LEGACY_PATH)
        settings = safe_path(kb, SETTINGS_PATH)
        current = settings.read_bytes() if settings.is_file() else None
        if not legacy.exists():
            if current is not None:
                parse_settings(current.decode("utf-8"))
            return {"status": "noop", "reason": "旧看板不存在"}
        original = legacy.read_bytes()
        value = parse_legacy(original.decode("utf-8"))
        candidate = current if current is not None else settings_markdown(value).encode("utf-8")
    except (OSError, ValueError) as exc:
        code = exc.code if isinstance(exc, DashboardError) else "DASHBOARD_MIGRATION_READ_FAILED"
        raise MutationError(code, str(exc)) from exc

    with tempfile.TemporaryDirectory(prefix="byteworker-dashboard-") as directory:
        workspace = Path(directory)
        candidate_path = workspace / SETTINGS_PATH
        candidate_path.write_bytes(candidate)
        plan_path = workspace / "plan.json"
        plan_path.write_text(json.dumps({
            "schema_version": MUTATION_SCHEMA,
            "operation": "dashboard",
            "retire_dashboard_sha256": sha256_bytes(original),
            "writes": [{
                "path": SETTINGS_PATH,
                "mode": "replace",
                "content_path": str(candidate_path),
                "base_sha256": sha256_bytes(current) if current is not None else "",
            }],
            "journal": {"action": "dashboard settings migration", "summary": "迁移长期关注和看板提醒"},
            "commit": {"message": "dashboard: migrate manual settings and retire snapshot"},
        }), encoding="utf-8")
        result = execute_mutation(kb, plan_path, skill_root) if apply else validation_report(
            validate_mutation(kb, plan_path, skill_root)
        )
    return {**result, "watches": len(value.watches), "reminders": len(value.reminders)}


def _escape_watch_cell(value: Any) -> str:
    collapsed = " ".join(str(value or "").split())
    return re.sub(r"(?<!\\)\|", r"\|", collapsed)


def _format_reminder_item(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    lines = [line.rstrip() for line in raw.splitlines()]
    first = re.sub(r"^[-*+]\s+", "", lines[0]).strip()
    if not first:
        return ""
    formatted = [f"- {first}"]
    for cont in lines[1:]:
        stripped = cont.strip()
        formatted.append(f"  {stripped}" if stripped else "")
    return "\n".join(formatted).rstrip()


def update_dashboard_settings(
    kb: Path,
    skill_root: Path,
    *,
    watches: Sequence[Mapping[str, Any]] | None = None,
    reminders: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Deterministically mutate settings.md watches and reminders via KB mutation transaction."""
    kb = kb.expanduser().resolve()
    try:
        existing_settings, source, baseline = load_dashboard_settings(kb)
    except (OSError, ValueError) as exc:
        code = exc.code if isinstance(exc, DashboardError) else "DASHBOARD_READ_FAILED"
        raise MutationError(code, str(exc)) from exc

    if source == LEGACY_PATH:
        raise MutationError(
            "DASHBOARD_LEGACY_MIGRATION_REQUIRED",
            "检测到旧版 dashboard.md，请先运行 doctor migrate 迁移后再从网页修改看板。",
        )

    if watches is None:
        next_watches = existing_settings.watches
    else:
        if not isinstance(watches, Sequence) or isinstance(watches, (str, bytes)):
            raise MutationError("DASHBOARD_SETTINGS_INVALID", "watches 必须是数组。")
        built_watches: list[Watch] = []
        for idx, item in enumerate(watches):
            if not isinstance(item, Mapping):
                raise MutationError("DASHBOARD_SETTINGS_INVALID", f"watches[{idx}] 必须是对象。")
            title = _escape_watch_cell(item.get("title", ""))
            if not title:
                raise MutationError("DASHBOARD_SETTINGS_INVALID", "长期关注的关注项标题不能为空。")
            raw_node = str(item.get("node_id") or item.get("node") or "").strip().strip("`")
            if raw_node in {"", "—", "-", "无"}:
                node_cell = "—"
            else:
                if not re.fullmatch(r"[a-z]+-[a-z0-9][a-z0-9._-]*", raw_node):
                    raise MutationError("DASHBOARD_SETTINGS_INVALID", f"绑定节点 ID 格式无效: {raw_node}")
                node_cell = f"`{raw_node}`"
            note = _escape_watch_cell(item.get("note", "")) or "—"
            built_watches.append(Watch(title=title, node=node_cell, note=note))
        next_watches = tuple(built_watches)

    if reminders is None:
        next_reminders = existing_settings.reminders
    else:
        if not isinstance(reminders, Sequence) or isinstance(reminders, (str, bytes)):
            raise MutationError("DASHBOARD_SETTINGS_INVALID", "reminders 必须是字符串数组。")
        built_reminders: list[str] = []
        for item in reminders:
            if not isinstance(item, str):
                raise MutationError("DASHBOARD_SETTINGS_INVALID", "提醒条目必须是文本。")
            formatted = _format_reminder_item(item)
            if formatted:
                built_reminders.append(formatted)
        next_reminders = tuple(built_reminders)

    candidate_text = settings_markdown(DashboardSettings(watches=next_watches, reminders=next_reminders))
    try:
        parse_settings(candidate_text)
    except DashboardError as exc:
        raise MutationError(exc.code, str(exc)) from exc

    candidate_bytes = candidate_text.encode("utf-8")
    settings_file = safe_path(kb, SETTINGS_PATH)
    current_bytes = settings_file.read_bytes() if settings_file.is_file() else None
    if current_bytes == candidate_bytes:
        return {
            "status": "noop",
            "watches": len(next_watches),
            "reminders": len(next_reminders),
        }

    with tempfile.TemporaryDirectory(prefix="byteworker-viewer-dash-") as directory:
        workspace = Path(directory)
        candidate_path = workspace / SETTINGS_PATH
        candidate_path.write_bytes(candidate_bytes)
        plan_path = workspace / "plan.json"
        plan_path.write_text(
            json.dumps(
                {
                    "schema_version": MUTATION_SCHEMA,
                    "operation": "dashboard",
                    "writes": [
                        {
                            "path": SETTINGS_PATH,
                            "mode": "replace",
                            "content_path": str(candidate_path),
                            "base_sha256": baseline if current_bytes is not None else "",
                        }
                    ],
                    "journal": {
                        "action": "viewer dashboard update",
                        "summary": f"更新看板设置（关注 {len(next_watches)} 项，提醒 {len(next_reminders)} 条）",
                    },
                    "commit": {
                        "message": "dashboard: update watches and reminders via viewer",
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        result = execute_mutation(kb, plan_path, skill_root)
    return {**result, "watches": len(next_watches), "reminders": len(next_reminders)}
