"""Deterministic KB hygiene repairs (zero semantic guessing).

Handles three safe, mechanical repairs:
1. Deduplicate repeated top-level YAML frontmatter keys in raw_data/*.md
   (keeping the last occurrence to match standard YAML semantics).
2. Backfill missing raw_id entries into knowledge node frontmatter.sources
   when a raw's digest_targets already references that node.
3. Remove stale *.tmp temporary files outside .git/.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from frontmatter import frontmatter_state, parse_file
from kb_write_txn import atomic_write
from node_patch import _update_frontmatter_list


TOP_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):\s*(.*)$")


def deduplicate_frontmatter_text(text: str) -> tuple[str, list[str]]:
    """Keep the last occurrence of any duplicated top-level YAML key; preserve body verbatim."""
    opened, closed, duplicates = frontmatter_state(text)
    if not opened or not closed or not duplicates:
        return text, []

    match = re.match(r"^(---\r?\n)(.*?)(\r?\n---\r?\n?)", text, flags=re.DOTALL)
    if match is None:
        return text, []
    open_delim, yaml_body, rest = match.group(1), match.group(2), text[match.start(3) :]

    # Split yaml_body into top-level key blocks (preserving comments/blanks attached to next key).
    blocks: list[tuple[str | None, list[str]]] = []
    current_key: str | None = None
    current_lines: list[str] = []
    for line in yaml_body.splitlines():
        key_match = TOP_KEY_RE.match(line)
        if key_match and not line.startswith((" ", "\t")):
            if current_lines:
                blocks.append((current_key, current_lines))
            current_key = key_match.group(1)
            current_lines = [line]
        else:
            current_lines.append(line)
    if current_lines:
        blocks.append((current_key, current_lines))

    # Find last index for every key.
    last_index: dict[str, int] = {}
    for idx, (key, _) in enumerate(blocks):
        if key is not None:
            last_index[key] = idx

    kept_lines: list[str] = []
    removed_keys: list[str] = []
    for idx, (key, lines) in enumerate(blocks):
        if key is not None and last_index.get(key) != idx:
            if key not in removed_keys:
                removed_keys.append(key)
            continue
        kept_lines.extend(lines)

    return open_delim + "\n".join(kept_lines) + rest, removed_keys


def _list_value(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip().strip("'\"") for item in value if str(item).strip()]
    if value:
        return [str(value).strip()]
    return []


def run_hygiene(kb: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Run all deterministic hygiene repairs on a KB."""
    kb = kb.expanduser().resolve()
    deduped_raws: list[str] = []
    backfilled_nodes: list[str] = []
    removed_temps: list[str] = []

    # 1. Deduplicate repeated frontmatter keys in raw_data/*.md
    raw_dir = kb / "raw_data"
    if raw_dir.is_dir():
        for path in sorted(raw_dir.glob("*.md")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            fixed, removed = deduplicate_frontmatter_text(text)
            if removed and fixed != text:
                if not dry_run:
                    atomic_write(path, fixed.encode("utf-8"))
                deduped_raws.append(str(path.relative_to(kb)))

    # 2. Backfill missing raw_id in node frontmatter.sources from raw digest_targets
    node_paths: dict[str, Path] = {}
    node_sources: dict[str, set[str]] = {}
    knowledge_dir = kb / "knowledge"
    if knowledge_dir.is_dir():
        for path in sorted(knowledge_dir.glob("**/*.md")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                fm, _ = parse_file(str(path))
            except (OSError, UnicodeDecodeError):
                continue
            node_id = str(fm.get("id", "")).strip()
            if node_id:
                node_paths[node_id] = path
                node_sources[node_id] = set(_list_value(fm.get("sources")))

    missing_by_node: dict[str, list[str]] = {}
    if raw_dir.is_dir():
        for path in sorted(raw_dir.glob("*.md")):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                fm, _ = parse_file(str(path))
            except (OSError, UnicodeDecodeError):
                continue
            raw_id = str(fm.get("raw_id", "")).strip()
            if not raw_id:
                continue
            for target in _list_value(fm.get("digest_targets")):
                if target in node_paths and raw_id not in node_sources[target]:
                    missing_by_node.setdefault(target, [])
                    if raw_id not in missing_by_node[target]:
                        missing_by_node[target].append(raw_id)

    for node_id, raw_ids in sorted(missing_by_node.items()):
        target_path = node_paths[node_id]
        text = target_path.read_text(encoding="utf-8")
        updated = _update_frontmatter_list(text, "sources", add=sorted(raw_ids))
        if updated != text:
            if not dry_run:
                atomic_write(target_path, updated.encode("utf-8"))
            backfilled_nodes.append(str(target_path.relative_to(kb)))

    # 3. Remove stale *.tmp files outside .git/
    for path in sorted(kb.rglob("*.tmp")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(kb)
        if rel.parts and rel.parts[0] == ".git":
            continue
        if not dry_run:
            path.unlink(missing_ok=True)
        removed_temps.append(str(rel))

    return {
        "dry_run": dry_run,
        "deduped_raws": deduped_raws,
        "backfilled_nodes": backfilled_nodes,
        "removed_temps": removed_temps,
    }
