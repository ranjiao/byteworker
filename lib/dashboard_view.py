"""Read-only dashboard projection shared by the CLI and Viewer."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from context_view import load_context_timezone
from dashboard_settings import DashboardError, LEGACY_PATH, load_dashboard_settings, safe_path
from frontmatter import extract_tldr, parse_file
from kb_query import evidence_rows
from provenance import list_value, source_title_from_frontmatter, source_url_from_frontmatter


PROGRESS_LIMIT = 30
EVIDENCE_MARKER = re.compile(r"\[(E[1-9][0-9]*)\]")


def dashboard_inputs(kb: Path) -> dict:
    settings, source, baseline = load_dashboard_settings(kb.resolve())
    return {
        "schema_version": "byteworker-dashboard-inputs/v1",
        "source": source,
        "base_sha256": baseline,
        "watches": [
            {"title": item.title, "node_id": item.node_id, "note": item.note}
            for item in settings.watches
        ],
        "reminders": list(settings.reminders),
    }


def _text(value: object) -> str:
    return re.sub(r"([\\`*_\[\]<>|])", r"\\\1", " ".join(str(value).split()))


def _http_url(value: str) -> str:
    if not value.startswith(("https://", "http://")) or re.search(r'[\s<>|]', value):
        return ""
    try:
        return value if urlsplit(value).netloc else ""
    except ValueError:
        return ""


def _citation_record(kb: Path, source: str, target: str = "", source_time: str = "") -> dict:
    raw = {}
    if re.fullmatch(r"raw-[\w.-]+", source):
        path = safe_path(kb, f"raw_data/{source}.md")
        if path.is_file():
            raw, _ = parse_file(str(path))
    url = _http_url(target) or _http_url(source_url_from_frontmatter(raw)) or _http_url(source)
    title = source_title_from_frontmatter(raw) if raw else "原始来源"
    original = f"[{_text(title)}](<{url}>)" if url else f"{_text(title)}，原始链接未记录"
    resolved_time = source_time or next(
        (raw[key] for key in ("source_window", "digest_period", "event_time", "source_created_at") if raw.get(key)), ""
    )
    ingested = str(raw.get("ingested") or "")
    revision = str(raw.get("source_revision") or raw.get("revision_id") or "未记录")
    confidence = "高" if url and ingested and target and _http_url(target) else "中"
    details = [
        f"原文时间/覆盖 {_text(resolved_time)}" if resolved_time else "原文时间未记录",
        f"收录 {_text(ingested)}" if ingested else "收录时间未记录",
        f"版本 {_text(revision)}",
        f"置信度 {confidence}",
    ]
    if source and not _http_url(source):
        details.append(_text(source))
    return {
        "markdown": original + " · " + " · ".join(details),
        "title": str(title),
        "url": url,
        "raw_id": source if re.fullmatch(r"raw-[\w.-]+", source) else "",
        "source": source,
        "source_time": str(resolved_time),
        "ingested": ingested,
        "revision": revision,
        "confidence": confidence,
    }


def _citation(kb: Path, source: str, target: str = "", source_time: str = "") -> str:
    return _citation_record(kb, source, target, source_time)["markdown"]


def _watch_summary_data(
    kb: Path,
    meta: dict,
    body: str,
    citations: list[str],
    citation_records: list[dict],
) -> tuple[str, str, list[int]]:
    summary = extract_tldr(body)
    if not summary:
        plain = " ".join(str(meta.get("status") or "节点未记录摘要").split())
        return _text(plain), plain, []
    rows = evidence_rows(body) if EVIDENCE_MARKER.search(summary) else {}
    references: list[dict] = []
    for marker in dict.fromkeys(EVIDENCE_MARKER.findall(summary)):
        row = rows.get(marker)
        if row:
            references.append(_citation_record(kb, row["raw_id"], row["target"], row["source_time"]))
    sources = list_value(meta.get("sources"))
    if not rows and len(sources) == 1:
        references.append(_citation_record(kb, sources[0]))
    clean_text = " ".join(EVIDENCE_MARKER.sub("", summary).split())
    escaped_text = _text(clean_text)
    if not references:
        suffix = "（原始出处未定位，置信度中）"
        return escaped_text + suffix, clean_text + suffix, []
    labels: list[str] = []
    indices: list[int] = []
    seen_md: set[str] = set()
    for item in references:
        md_text = item["markdown"]
        if md_text in seen_md:
            continue
        seen_md.add(md_text)
        if md_text not in citations:
            citations.append(md_text)
            citation_records.append(item)
        idx = citations.index(md_text) + 1
        indices.append(idx)
        labels.append(f" [S{idx}]")
    return escaped_text + "".join(labels), clean_text, indices


def dashboard_view(kb: Path, *, at: str | None = None) -> dict:
    kb = kb.resolve()
    settings, source, _ = load_dashboard_settings(kb)
    timezone = load_context_timezone(safe_path(kb, "context.md"))
    if at:
        parsed = datetime.fromisoformat(at.replace(" ", "T"))
        now = parsed.astimezone(timezone) if parsed.tzinfo else parsed.replace(tzinfo=timezone)
    else:
        now = datetime.now(timezone)
    today = now.date()
    nodes = {}
    watched = {item.node_id for item in settings.watches if item.node_id}
    paths = sorted(safe_path(kb, "knowledge").rglob("*.md")) if watched else ()
    for path in paths:
        if path.is_symlink():
            continue
        meta, body = parse_file(str(safe_path(kb, path.relative_to(kb).as_posix())))
        node_id = str(meta.get("id") or "")
        if node_id not in watched:
            continue
        if node_id in nodes:
            raise DashboardError("DASHBOARD_NODE_DUPLICATE", f"节点 ID 重复: {node_id}")
        nodes[node_id] = (meta, body)

    citations: list[str] = []
    citation_records: list[dict] = []
    watch_items: list[dict] = []
    lines = [
        "# 工作看板", "",
        f"> 生成于 {now:%Y-%m-%d %H:%M}（{timezone.key}）", "",
        "## 📌 长期关注", "",
    ]
    if settings.watches:
        lines += ["| 关注项 | 绑定节点 | 关注什么 | 当前状态 |", "| --- | --- | --- | --- |"]
    else:
        lines.append("暂无长期关注。")
    for watch in settings.watches:
        node = nodes.get(watch.node_id)
        if node:
            summary_md, summary_plain, cite_indices = _watch_summary_data(
                kb, *node, citations, citation_records
            )
            node_meta = node[0]
        else:
            summary_md = "未找到绑定节点" if watch.node_id else "—"
            summary_plain = summary_md
            cite_indices = []
            node_meta = {}
        lines.append(f"| {watch.title} | {watch.node} | {watch.note} | {summary_md} |")
        watch_items.append(
            {
                "title": re.sub(r"\\\|", "|", watch.title),
                "node": watch.node,
                "node_id": watch.node_id,
                "note": re.sub(r"\\\|", "|", watch.note),
                "node_exists": bool(node),
                "node_title": str(node_meta.get("title") or watch.node_id) if node else "",
                "node_type": str(node_meta.get("type") or "") if node else "",
                "node_status": str(node_meta.get("status") or "current") if node else "",
                "summary": summary_plain,
                "citations": cite_indices,
            }
        )
    if source == LEGACY_PATH:
        lines += ["", "> 手动项来自旧看板，等待迁移到 settings.md。"]
    lines += ["", "## ⚠️ 需要关注", "", "### 看板提醒", ""]
    lines += list(settings.reminders) or ["暂无手动提醒。"]
    clean_reminders = []
    for item in settings.reminders:
        item_lines = item.splitlines()
        head = re.sub(r"^[-*+]\s+", "", item_lines[0]).strip()
        tail = [re.sub(r"^(?:  |\t)", "", cont) for cont in item_lines[1:]]
        clean_reminders.append("\n".join([head, *tail]).strip())

    journal = safe_path(kb, f"journal/{today:%Y-%m}/{today.isoformat()}.md")
    operations: list[str] = []
    if journal.is_file():
        for line in journal.read_text(encoding="utf-8").splitlines():
            if re.match(r"^- \d{2}:\d{2}\b", line):
                operations.append(line[2:])
            elif operations and line.startswith(("  ", "\t")):
                operations[-1] += " " + line.strip()
    lines += ["", f"## 📅 今日进展（{today}）", "", "以下为知识库操作记录。", ""]
    lines += [f"- {_text(item)}" for item in operations[-PROGRESS_LIMIT:]] or ["今天暂无操作记录。"]
    if len(operations) > PROGRESS_LIMIT:
        lines.append(f"- 共 {len(operations)} 条操作，显示最近 {PROGRESS_LIMIT} 条。")
    if citations:
        lines += ["", "## 引用", ""]
        lines += [f"- [S{i}] {item}" for i, item in enumerate(citations, 1)]

    recent_ops = []
    for raw_op in operations[-PROGRESS_LIMIT:]:
        m = re.match(r"^(\d{2}:\d{2})\s+(.*)$", raw_op)
        recent_ops.append(
            {"time": m.group(1), "text": m.group(2).strip()}
            if m
            else {"time": "", "text": raw_op.strip()}
        )

    return {
        "schema_version": "byteworker-dashboard-view/v1",
        "generated_at": now.isoformat(timespec="seconds"),
        "timezone": timezone.key,
        "today_date": today.isoformat(),
        "source": source,
        "editable": source != LEGACY_PATH,
        "watches": watch_items,
        "reminders": clean_reminders,
        "operations": recent_ops,
        "total_operations": len(operations),
        "citations": [
            {"index": idx, "label": f"S{idx}", **{k: v for k, v in rec.items() if k != "markdown"}}
            for idx, rec in enumerate(citation_records, 1)
        ],
        "markdown": "\n".join(lines) + "\n",
    }
