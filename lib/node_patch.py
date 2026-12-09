"""Deterministic structured patch and frontmatter link-sync helpers for KB nodes."""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from frontmatter import parse_frontmatter
from provenance import set_frontmatter_scalars


class NodePatchError(ValueError):
    pass


ALLOWED_PATCH_FIELDS = {
    "frontmatter_set",
    "frontmatter_add",
    "frontmatter_remove",
    "append_sections",
    "replace_sections",
}


def _split_frontmatter_block(text: str) -> tuple[str, str, str]:
    """Return (prefix_with_open_delim, yaml_body, rest_including_close_delim)."""
    match = re.match(r"^(---\r?\n)(.*?)(\r?\n---\r?\n?)", text, flags=re.DOTALL)
    if match is None:
        raise NodePatchError("节点缺少合法 YAML frontmatter")
    return match.group(1), match.group(2), text[match.start(3) :]


def _format_yaml_list_field(field: str, values: list[str]) -> str:
    if not values:
        return f"{field}: []"
    items = ", ".join(values)
    return f"{field}: [{items}]"


def _update_frontmatter_list(
    text: str,
    field: str,
    *,
    add: Iterable[str] = (),
    remove: Iterable[str] = (),
) -> str:
    add_list = [str(item).strip() for item in add if str(item).strip()]
    remove_set = {str(item).strip() for item in remove if str(item).strip()}
    if not add_list and not remove_set:
        return text

    fm, _ = parse_frontmatter(text)
    raw_current = fm.get(field)
    if isinstance(raw_current, list):
        current = [str(item).strip().strip("'\"") for item in raw_current if str(item).strip()]
    elif raw_current:
        current = [str(raw_current).strip()]
    else:
        current = []

    updated: list[str] = []
    for item in current:
        if item not in remove_set and item not in updated:
            updated.append(item)
    for item in add_list:
        if item not in remove_set and item not in updated:
            updated.append(item)

    if updated == current and field in fm:
        return text

    open_delim, yaml_body, rest = _split_frontmatter_block(text)
    lines = yaml_body.splitlines()
    rendered = _format_yaml_list_field(field, updated)

    new_lines: list[str] = []
    i = 0
    replaced = False
    field_re = re.compile(rf"^{re.escape(field)}:\s*(.*)$")
    while i < len(lines):
        line = lines[i]
        if not replaced and field_re.match(line):
            new_lines.append(rendered)
            replaced = True
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t") or lines[i].lstrip().startswith("- ")):
                if not lines[i].startswith((" ", "\t")) and not lines[i].startswith("- "):
                    break
                i += 1
            continue
        new_lines.append(line)
        i += 1
    if not replaced:
        new_lines.append(rendered)
    return open_delim + "\n".join(new_lines) + rest


def sync_frontmatter_links(
    text: str,
    *,
    add: Iterable[str] = (),
    remove: Iterable[str] = (),
) -> str:
    """Add/remove IDs in a node's frontmatter.links without touching the body."""
    return _update_frontmatter_list(text, "links", add=add, remove=remove)


def _section_bounds(text: str, heading: str) -> tuple[int, int] | None:
    match = re.search(rf"(?m)^##[ \t]+{re.escape(heading)}[ \t]*\r?$", text)
    if match is None:
        return None
    following = re.search(r"(?m)^##[ \t]+.+$", text[match.end() :])
    end = match.end() + following.start() if following else len(text)
    return match.start(), end


def _validate_section_fragment(heading: str, fragment: str) -> str:
    heading = str(heading or "").strip()
    if not heading:
        raise NodePatchError("patch 章节名不能为空")
    if re.search(r"(?m)^##[ \t]+", fragment):
        raise NodePatchError(f"patch 章节内容不得包含二级标题: {heading}")
    return heading


def _append_section(text: str, heading: str, fragment: str) -> str:
    heading = _validate_section_fragment(heading, fragment)
    addition = fragment.strip()
    if not addition:
        return text
    bounds = _section_bounds(text, heading)
    if bounds is not None:
        start, end = bounds
        section_text = text[start:end].rstrip()
        tail = text[end:]
        updated = section_text + "\n" + addition + "\n"
        return text[:start] + updated + ("\n" + tail if tail else "")

    # Insert new section before "## 证据" if present, otherwise at end of file.
    evidence_bounds = _section_bounds(text, "证据")
    new_block = f"## {heading}\n\n{addition}\n"
    if evidence_bounds is not None:
        ev_start, _ = evidence_bounds
        head = text[:ev_start].rstrip()
        return head + "\n\n" + new_block + "\n" + text[ev_start:]
    return text.rstrip() + "\n\n" + new_block


def _replace_section(text: str, heading: str, fragment: str) -> str:
    heading = _validate_section_fragment(heading, fragment)
    bounds = _section_bounds(text, heading)
    if bounds is None:
        raise NodePatchError(f"目标节点缺少章节: {heading}")
    start, end = bounds
    newline = text.find("\n", start)
    heading_line = text[start : newline + 1] if newline >= 0 else f"## {heading}\n"
    body = fragment.strip()
    replacement = heading_line + ("\n" + body + "\n" if body else "")
    tail = text[end:]
    return text[:start] + replacement + ("\n" + tail if tail else "")


def apply_node_patch(current_text: str, patch: Mapping[str, Any]) -> str:
    """Apply a structured frontmatter + section patch to an existing KB node."""
    if not isinstance(patch, Mapping) or not patch:
        raise NodePatchError("node patch 必须是非空 JSON 对象")
    unknown = sorted(set(patch) - ALLOWED_PATCH_FIELDS)
    if unknown:
        raise NodePatchError("node patch 含未知字段: " + ", ".join(unknown))

    text = current_text
    fm_set = patch.get("frontmatter_set")
    if fm_set is not None:
        if not isinstance(fm_set, Mapping):
            raise NodePatchError("frontmatter_set 必须是对象")
        scalars = {str(k).strip(): str(v) for k, v in fm_set.items() if str(k).strip()}
        if scalars:
            text = set_frontmatter_scalars(text, scalars)

    fm_add = patch.get("frontmatter_add")
    if fm_add is not None:
        if not isinstance(fm_add, Mapping):
            raise NodePatchError("frontmatter_add 必须是对象")
        for field, values in fm_add.items():
            if not isinstance(values, list):
                raise NodePatchError(f"frontmatter_add.{field} 必须是数组")
            text = _update_frontmatter_list(text, str(field).strip(), add=values)

    fm_remove = patch.get("frontmatter_remove")
    if fm_remove is not None:
        if not isinstance(fm_remove, Mapping):
            raise NodePatchError("frontmatter_remove 必须是对象")
        for field, values in fm_remove.items():
            if not isinstance(values, list):
                raise NodePatchError(f"frontmatter_remove.{field} 必须是数组")
            text = _update_frontmatter_list(text, str(field).strip(), remove=values)

    replace_sections = patch.get("replace_sections")
    if replace_sections is not None:
        if not isinstance(replace_sections, Mapping):
            raise NodePatchError("replace_sections 必须是对象")
        for heading, fragment in replace_sections.items():
            text = _replace_section(text, str(heading), str(fragment))

    append_sections = patch.get("append_sections")
    if append_sections is not None:
        if not isinstance(append_sections, Mapping):
            raise NodePatchError("append_sections 必须是对象")
        for heading, fragment in append_sections.items():
            text = _append_section(text, str(heading), str(fragment))

    return text
