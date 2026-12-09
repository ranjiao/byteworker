"""Run a bounded KB compatibility migration after a skill update."""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Set

from doctor import DoctorReport, Finding, apply_repairs, scan
from frontmatter import frontmatter_state
from kb_write_txn import (
    atomic_write,
    kb_write_lock,
    restore_files,
    restore_git_index,
    snapshot_files,
    snapshot_git_index,
)


AUTO_FIX_ACTIONS = {"hygiene", "index", "links", "autolink"}
GLOBAL_REPAIR_BLOCKERS = {
    "KB_NOT_FOUND",
    "KB_INSIDE_SKILL_REPO",
    "KB_GIT_MISSING",
    "KB_GIT_HAS_REMOTE",
    "LAYOUT_MISSING_DIRECTORY",
    "SOURCE_PROFILE_DUPLICATE_UID",
    "SOURCE_PROFILE_INVALID",
    "SOURCE_PROFILE_PATH_MISMATCH",
    "SOURCE_PROFILE_UNREADABLE",
    "TRUTH_FILE_MISSING",
}
NODE_GRAPH_BLOCKERS = {
    "NODE_UNREADABLE",
    "NODE_NO_FRONTMATTER",
    "NODE_UNCLOSED_FRONTMATTER",
    "NODE_DUPLICATE_FRONTMATTER_KEY",
    "NODE_MISSING_ID",
    "NODE_DUPLICATE_ID",
    "NODE_UNKNOWN_DIRECTORY",
    "NODE_TYPE_PATH_MISMATCH",
    "NODE_INVALID_TYPE",
    "NODE_ID_TYPE_MISMATCH",
}
INDEX_BLOCKERS = NODE_GRAPH_BLOCKERS | {
    "RAW_PROFILE_IDENTITY_MISMATCH",
    "RAW_PROFILE_PATH_INVALID",
    "RAW_UNREADABLE",
    "RAW_NO_FRONTMATTER",
    "RAW_UNCLOSED_FRONTMATTER",
    "RAW_DUPLICATE_FRONTMATTER_KEY",
    "RAW_DUPLICATE_ID",
    "INDEX_REBUILD_FAILED",
}
RAW_CAPTURE_FIELDS_UNUSED_BY_INDEX = {"comment_count", "comments_status", "whiteboards_status"}


def _one_line(value: str, limit: int = 180) -> str:
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 1] + "…"


@dataclass
class PostflightResult:
    status: str
    execution_failed: bool = False
    repaired_findings: int = 0
    changed_files: int = 0
    commit: str = ""
    summary: Dict[str, int] = field(
        default_factory=lambda: {
            "error": 0,
            "warning": 0,
            "info": 0,
            "auto_fixable": 0,
            "autolink_opt_in": 0,
        }
    )
    reasons: List[str] = field(default_factory=list)
    repairs: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _git(kb: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(kb), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _git_paths(kb: Path, *args: str) -> Set[str]:
    result = _git(kb, "--no-optional-locks", *args, "-z")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "无法读取知识库 Git 状态")
    return {value for value in result.stdout.split("\0") if value}


def _dirty_paths(kb: Path) -> Set[str]:
    paths = _git_paths(kb, "diff", "--name-only")
    paths.update(_git_paths(kb, "diff", "--cached", "--name-only"))
    paths.update(
        _git_paths(kb, "ls-files", "--others", "--exclude-standard")
    )
    return paths


def _staged_paths(kb: Path) -> Set[str]:
    return _git_paths(kb, "diff", "--cached", "--name-only")


def _actions(
    report: DoctorReport, allowed: Set[str] | None, autolink: bool
) -> List[str]:
    fixes = {item.auto_fix for item in report.findings if item.auto_fix}
    unknown = sorted(fixes - AUTO_FIX_ACTIONS)
    if unknown:
        raise RuntimeError("doctor 返回未知 auto_fix: " + ", ".join(unknown))
    allowed = {"hygiene", "index", "links"} if allowed is None else allowed
    if unknown := allowed - {"hygiene", "index", "links"}:
        raise ValueError("未知 repair action: " + ", ".join(sorted(unknown)))
    if autolink and "autolink" in fixes:
        fixes.add("links")
    return [action for action in ("hygiene", "links", "index") if action in fixes & allowed]


def _blocks_index(kb: Path, finding: Finding) -> bool:
    if finding.code != "RAW_DUPLICATE_FRONTMATTER_KEY":
        return finding.code in INDEX_BLOCKERS
    try:
        opened, closed, duplicates = frontmatter_state(
            (kb / finding.path).read_text(encoding="utf-8")
        )
    except (OSError, UnicodeDecodeError):
        return True
    # Doctor still reports these errors. INDEX never reads these capture fields.
    return not (
        opened and closed and duplicates
        and set(duplicates) <= RAW_CAPTURE_FIELDS_UNUSED_BY_INDEX
    )


def _repair_blockers(
    kb: Path,
    action: str,
    *,
    journal_path: str,
    report: DoctorReport,
) -> List[str]:
    reasons: List[str] = []
    codes = {item.code for item in report.findings}
    if codes & GLOBAL_REPAIR_BLOCKERS:
        reasons.append("知识库布局、Git 隔离或 source Profile 存在严重错误")
    if action == "links" and codes & NODE_GRAPH_BLOCKERS:
        reasons.append("节点图存在影响确定性修复的结构错误")
    if action == "index" and any(_blocks_index(kb, item) for item in report.findings):
        reasons.append("节点或 raw 存在影响 INDEX 重建的结构错误")
    staged = _staged_paths(kb)
    if staged:
        reasons.append("知识库已有 staged 变更")
    dirty = _dirty_paths(kb)
    if action == "index" and "INDEX.md" in dirty:
        reasons.append("INDEX.md 正在被编辑")
    if action in {"links", "hygiene"} and any(
        path.startswith("knowledge/") and path.endswith(".md") for path in dirty
    ):
        reasons.append("knowledge 节点存在未提交编辑")
    if action == "hygiene" and any(
        path.startswith("raw_data/") and path.endswith(".md") for path in dirty
    ):
        reasons.append("raw_data 存在未提交编辑")
    if journal_path in dirty:
        reasons.append("当天 journal 存在未提交编辑")
    return reasons


def _append_journal(
    kb: Path,
    *,
    repaired_findings: int,
    changed_files: int,
    actions: List[str],
    summary: Dict[str, int],
    now: datetime,
) -> str:
    relative = f"journal/{now:%Y-%m}/{now:%Y-%m-%d}.md"
    path = kb / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
    else:
        text = f"# {now:%Y-%m-%d}\n\n"
    line = (
        f"- {now:%H:%M} doctor 确定性修复："
        f"actions={','.join(actions)}；修复 findings={repaired_findings}；"
        f"修改文件={changed_files}；复扫 error={summary['error']}、"
        f"warning={summary['warning']}、info={summary['info']}；"
        "仅处理确定性 auto_fix，无业务语义改写。\n"
    )
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text + line, encoding="utf-8")
    temporary.replace(path)
    return relative


def _commit_repairs(kb: Path, paths: List[str]) -> str:
    add = _git(kb, "add", "--", *paths)
    if add.returncode != 0:
        raise RuntimeError(add.stderr.strip() or "doctor 修复暂存失败")
    check = _git(kb, "diff", "--cached", "--check")
    if check.returncode != 0:
        raise RuntimeError(check.stdout.strip() or check.stderr.strip())
    commit = _git(kb, "commit", "-m", "doctor: deterministic KB repair")
    if commit.returncode != 0:
        raise RuntimeError(commit.stderr.strip() or commit.stdout.strip())
    head = _git(kb, "rev-parse", "--short", "HEAD")
    if head.returncode != 0:
        raise RuntimeError(head.stderr.strip() or "无法读取 doctor 修复提交")
    return head.stdout.strip()


def _head(kb: Path) -> str:
    result = _git(kb, "rev-parse", "HEAD")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "无法读取知识库 Git HEAD")
    return result.stdout.strip()


def _restore_unexpected_path(kb: Path, relative: str) -> None:
    target = kb / relative
    tracked = subprocess.run(
        ["git", "-C", str(kb), "show", f"HEAD:{relative}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if tracked.returncode == 0:
        atomic_write(target, tracked.stdout)
    elif target.is_file() or target.is_symlink():
        target.unlink()


def _rollback(
    kb: Path,
    *,
    head: str,
    files: Dict[Path, bytes | None],
    git_index: bytes | None,
    unexpected: Set[str] | None = None,
) -> None:
    current = _head(kb)
    if current != head:
        moved = _git(kb, "update-ref", "HEAD", head, current)
        if moved.returncode != 0:
            raise RuntimeError(
                moved.stderr.strip() or "无法回滚 doctor 修复提交引用"
            )
    restore_git_index(kb, git_index)
    restore_files(files)
    for relative in sorted(unexpected or set()):
        _restore_unexpected_path(kb, relative)


def _run_postflight_locked(
    skill_root: Path,
    kb: Path,
    *,
    now: datetime | None = None,
    allowed_actions: Set[str] | None = None,
    force_autolink: bool = False,
    dry_run: bool = False,
) -> PostflightResult:
    skill_root = skill_root.resolve()
    kb = kb.resolve()
    now = now or datetime.now().astimezone()
    initial = scan(kb, skill_root)
    actions = _actions(initial, allowed_actions, force_autolink)
    selected_fixes = set(actions)
    if force_autolink and "links" in actions:
        selected_fixes.add("autolink")
    repairable = {
        (item.code, item.path, item.auto_fix)
        for item in initial.findings
        if item.auto_fix in selected_fixes
    }
    reasons: List[str] = []
    repairs: List[Dict[str, Any]] = []
    commit = ""
    changed_files = 0
    execution_failed = False
    final = initial

    ready = []
    if actions:
        git_check = _git(kb, "rev-parse", "--is-inside-work-tree")
        if git_check.returncode != 0:
            reasons.append("知识库没有可用的本地 Git 回滚点")
        else:
            journal_path = f"journal/{now:%Y-%m}/{now:%Y-%m-%d}.md"
            for action in actions:
                blockers = _repair_blockers(
                    kb, action, journal_path=journal_path, report=initial
                )
                reasons.extend(blockers)
                if not blockers:
                    ready.append(action)
        if ready and dry_run:
            repairs = apply_repairs(
                kb, skill_root, ready, autolink=force_autolink, dry_run=True
            )
            execution_failed = any(not item["ok"] for item in repairs)
        elif ready:
            before = _dirty_paths(kb)
            journal_path = f"journal/{now:%Y-%m}/{now:%Y-%m-%d}.md"
            possible_paths = [kb / "INDEX.md", kb / journal_path]
            possible_paths.extend(sorted((kb / "knowledge").glob("**/*.md")))
            if "hygiene" in ready:
                possible_paths.extend(sorted((kb / "raw_data").glob("*.md")))
            snapshots = snapshot_files(possible_paths)
            git_index_snapshot = snapshot_git_index(kb)
            head_snapshot = _head(kb)
            unexpected_paths: Set[str] = set()
            try:
                repairs = apply_repairs(
                    kb,
                    skill_root,
                    ready,
                    autolink=force_autolink,
                )
                failed = [item["action"] for item in repairs if not item["ok"]]
                if failed:
                    raise RuntimeError(
                        "自动修复执行失败: " + ", ".join(failed)
                    )
                final = scan(kb, skill_root)
                after = _dirty_paths(kb)
                repair_paths = sorted(after - before)
                allowed = [
                    path
                    for path in repair_paths
                    if path == "INDEX.md"
                    or (path.startswith("knowledge/") and path.endswith(".md"))
                    or ("hygiene" in ready and path.startswith("raw_data/") and path.endswith(".md"))
                ]
                unexpected_paths = set(repair_paths) - set(allowed)
                if unexpected_paths:
                    raise RuntimeError("自动修复触达未知路径")
                repaired = repairable - {
                    (item.code, item.path, item.auto_fix)
                    for item in final.findings
                    if item.auto_fix
                }
                if allowed:
                    journal = _append_journal(
                        kb,
                        repaired_findings=len(repaired),
                        changed_files=len(allowed),
                        actions=ready,
                        summary=final.summary(),
                        now=now,
                    )
                    commit = _commit_repairs(kb, [*allowed, journal])
                    changed_files = len(allowed)
            except (OSError, RuntimeError) as exc:
                execution_failed = True
                try:
                    _rollback(
                        kb,
                        head=head_snapshot,
                        files=snapshots,
                        git_index=git_index_snapshot,
                        unexpected=unexpected_paths,
                    )
                except (OSError, RuntimeError) as rollback_exc:
                    reasons.append(
                        f"{exc}; 严重: 自动修复回滚失败: {rollback_exc}"
                    )
                else:
                    reasons.append(str(exc))
                commit = ""
                changed_files = 0
                final = scan(kb, skill_root)

    summary = final.summary()
    if summary["error"]:
        reasons.append(f"复扫仍有 {summary['error']} 项 error")
    remaining = {
        (item.code, item.path, item.auto_fix)
        for item in final.findings
        if item.auto_fix in selected_fixes
    }
    if remaining and not dry_run:
        reasons.append(f"复扫仍有 {len(remaining)} 项已选自动修复")
    repaired_findings = len(repairable - remaining)
    if reasons:
        status = "decision"
    elif summary["warning"] or summary["info"]:
        status = "notice"
    else:
        status = "healthy"
    return PostflightResult(
        status=status,
        execution_failed=execution_failed,
        repaired_findings=max(repaired_findings, 0),
        changed_files=changed_files,
        commit=commit,
        summary=summary,
        reasons=list(dict.fromkeys(reasons)),
        repairs=repairs,
    )


def run_postflight(
    skill_root: Path,
    kb: Path,
    *,
    now: datetime | None = None,
    allowed_actions: Set[str] | None = None,
    force_autolink: bool = False,
    dry_run: bool = False,
) -> PostflightResult:
    resolved_kb = kb.resolve()
    if dry_run:
        return _run_postflight_locked(
            skill_root, resolved_kb, now=now, allowed_actions=allowed_actions,
            force_autolink=force_autolink, dry_run=True,
        )
    with kb_write_lock(resolved_kb):
        return _run_postflight_locked(
            skill_root,
            resolved_kb,
            now=now,
            allowed_actions=allowed_actions,
            force_autolink=force_autolink,
        )


def render_message(result: PostflightResult) -> str:
    summary = result.summary
    repaired = (
        f"已自动修复 {result.repaired_findings} 项"
        + (f"并创建本地回滚提交 {result.commit}" if result.commit else "")
        + "；"
        if result.repaired_findings
        else ""
    )
    if result.status == "decision":
        reason = "；".join(_one_line(value) for value in result.reasons[:3])
        return (
            f"doctor:{repaired}仍有无法自动处理的严重问题"
            f"(error={summary['error']},warning={summary['warning']},"
            f"info={summary['info']})，{reason}。请决定是否立即检查。"
        )
    if result.status == "notice":
        return (
            f"doctor:{repaired}检查后仍有 warning={summary['warning']}/"
            f"info={summary['info']}；可忽略，或回复“立即处理 doctor 问题”。"
        )
    return f"doctor:{repaired}兼容检查通过。"
