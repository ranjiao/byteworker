"""Minimal derived SQLite (+ FTS5) read index for a byteworker KB.

Markdown files under ``knowledge/``, ``raw_data/``, and ``provenance/`` remain
the sole source of truth.  ``state/index.db`` is Git-ignored, incrementally
synced by ``(mtime_ns, size)`` on open, and rebuilt from scratch on schema
change or corruption—never migrated in place.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from frontmatter import parse_file, parse_frontmatter


INDEX_DB_SCHEMA = "byteworker-index-db/v1"

_SCHEMA_SQL = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE nodes (
    id TEXT PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL,
    title TEXT NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    links_json TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    primary_source TEXT NOT NULL,
    tldr TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE VIRTUAL TABLE nodes_fts USING fts5(
    id UNINDEXED,
    title,
    tags,
    tldr,
    body,
    cjk_bigrams
);

CREATE TABLE raws (
    raw_id TEXT PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL,
    source_uid TEXT NOT NULL,
    source_url TEXT NOT NULL
);
CREATE INDEX idx_raws_source_uid ON raws(source_uid);

CREATE TABLE provenance_files (
    raw_id TEXT PRIMARY KEY,
    path TEXT UNIQUE NOT NULL,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL
);
"""


def index_db_path(kb: Path) -> Path:
    return kb.resolve() / "state" / "index.db"


def cjk_bigrams_text(text: str) -> str:
    """Emit space-separated 2-grams for CJK runs so FTS5 can match Chinese phrases."""
    pairs: list[str] = []
    seen: set[str] = set()
    for part in re.findall(r"[\u3400-\u9fff]+", text):
        for idx in range(len(part) - 1):
            gram = part[idx : idx + 2]
            if gram not in seen:
                seen.add(gram)
                pairs.append(gram)
    return " ".join(pairs)


def _list_value(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip().strip("'\"") for item in value if str(item).strip()]
    if value:
        return [str(value).strip()]
    return []


def _frontmatter_only(path: Path) -> dict[str, Any]:
    lines: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        first = handle.readline()
        if first.strip() != "---":
            return {}
        lines.append(first)
        for line in handle:
            lines.append(line)
            if line.strip() == "---":
                break
    return parse_frontmatter("".join(lines))[0]


def _init_connection(db_path: Path | None) -> sqlite3.Connection:
    target = ":memory:" if db_path is None else str(db_path)
    conn = sqlite3.connect(target, timeout=5.0)
    conn.row_factory = sqlite3.Row
    if db_path is not None:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _schema_valid(conn: sqlite3.Connection) -> bool:
    try:
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        return row is not None and row["value"] == INDEX_DB_SCHEMA
    except sqlite3.DatabaseError:
        return False


def _create_fresh(db_path: Path | None) -> sqlite3.Connection:
    if db_path is not None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(str(db_path) + suffix)
            try:
                candidate.unlink()
            except FileNotFoundError:
                pass
    conn = _init_connection(db_path)
    conn.executescript(_SCHEMA_SQL)
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?)",
        (INDEX_DB_SCHEMA,),
    )
    conn.commit()
    return conn


def open_index(kb: Path, *, rebuild: bool = False) -> sqlite3.Connection:
    """Open and incrementally sync the derived SQLite index for a KB."""
    kb = kb.resolve()
    db_path = index_db_path(kb)
    conn: sqlite3.Connection | None = None
    try:
        if not rebuild and db_path.is_file():
            conn = _init_connection(db_path)
            if not _schema_valid(conn):
                conn.close()
                conn = _create_fresh(db_path)
        else:
            conn = _create_fresh(db_path)
    except (OSError, sqlite3.DatabaseError):
        if conn is not None:
            conn.close()
        # Fall back to an in-memory index when state/ is read-only.
        conn = _create_fresh(None)
    try:
        sync_index(conn, kb)
    except Exception:
        conn.close()
        raise
    return conn


def _sync_nodes(conn: sqlite3.Connection, kb: Path) -> None:
    root = kb / "knowledge"
    existing = {
        row["path"]: (row["id"], row["mtime_ns"], row["size"])
        for row in conn.execute("SELECT id, path, mtime_ns, size FROM nodes")
    }
    disk_paths: dict[str, tuple[Path, int, int]] = {}
    if root.is_dir():
        for path in sorted(root.glob("**/*.md")):
            if not path.is_file():
                continue
            st = path.stat()
            rel = str(path.relative_to(kb))
            disk_paths[rel] = (path, st.st_mtime_ns, st.st_size)

    removed = set(existing) - set(disk_paths)
    for rel in removed:
        old_id = existing[rel][0]
        conn.execute("DELETE FROM nodes WHERE path = ?", (rel,))
        conn.execute("DELETE FROM nodes_fts WHERE id = ?", (old_id,))

    seen_ids = {
        existing[rel][0]: rel
        for rel in existing
        if rel not in removed and existing[rel][1:] == disk_paths[rel][1:]
    }
    for rel, (path, mtime_ns, size) in disk_paths.items():
        prev = existing.get(rel)
        if prev is not None and prev[1] == mtime_ns and prev[2] == size:
            continue
        if prev is not None:
            conn.execute("DELETE FROM nodes WHERE path = ?", (rel,))
            conn.execute("DELETE FROM nodes_fts WHERE id = ?", (prev[0],))
        frontmatter, body = parse_file(str(path))
        node_id = str(frontmatter.get("id", "")).strip()
        if not node_id:
            continue
        if node_id in seen_ids and seen_ids[node_id] != rel:
            raise ValueError(f"知识库存在重复节点 id: {node_id}")
        seen_ids[node_id] = rel
        tldr_match = re.search(r"(?m)^>\s*\*\*TL;DR:\*\*\s*(.+)$", body)
        title = str(frontmatter.get("title", "")).strip()
        node_type = str(frontmatter.get("type", "")).strip()
        status = str(frontmatter.get("status", "")).strip()
        tags = _list_value(frontmatter.get("tags"))
        links = _list_value(frontmatter.get("links"))
        sources = _list_value(frontmatter.get("sources"))
        primary_source = str(frontmatter.get("primary_source", "")).strip()
        tldr = tldr_match.group(1).strip() if tldr_match else ""
        tags_text = " ".join(tags)
        bigrams = cjk_bigrams_text(f"{title} {tags_text} {tldr} {body}")
        conn.execute(
            """
            INSERT INTO nodes(
                id, path, mtime_ns, size, title, type, status,
                tags_json, links_json, sources_json, primary_source, tldr, body
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                node_id,
                rel,
                mtime_ns,
                size,
                title,
                node_type,
                status,
                json.dumps(tags, ensure_ascii=False),
                json.dumps(links, ensure_ascii=False),
                json.dumps(sources, ensure_ascii=False),
                primary_source,
                tldr,
                body,
            ),
        )
        conn.execute(
            """
            INSERT INTO nodes_fts(id, title, tags, tldr, body, cjk_bigrams)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (node_id, title, tags_text, tldr, body, bigrams),
        )


def _sync_raws(conn: sqlite3.Connection, kb: Path) -> None:
    root = kb / "raw_data"
    existing = {
        row["path"]: (row["mtime_ns"], row["size"])
        for row in conn.execute("SELECT path, mtime_ns, size FROM raws")
    }
    disk_paths: dict[str, tuple[Path, int, int]] = {}
    if root.is_dir():
        for path in sorted(root.glob("*.md")):
            if not path.is_file():
                continue
            st = path.stat()
            disk_paths[str(path.relative_to(kb))] = (path, st.st_mtime_ns, st.st_size)

    for rel in set(existing) - set(disk_paths):
        conn.execute("DELETE FROM raws WHERE path = ?", (rel,))

    for rel, (path, mtime_ns, size) in disk_paths.items():
        if existing.get(rel) == (mtime_ns, size):
            continue
        conn.execute("DELETE FROM raws WHERE path = ?", (rel,))
        fm = _frontmatter_only(path)
        raw_id = str(fm.get("raw_id", "")).strip()
        if not raw_id:
            continue
        source_uid = str(fm.get("source_uid", "")).strip()
        source_url = str(fm.get("source_url") or fm.get("recording_url") or "").strip()
        conn.execute(
            """
            INSERT OR REPLACE INTO raws(raw_id, path, mtime_ns, size, source_uid, source_url)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (raw_id, rel, mtime_ns, size, source_uid, source_url),
        )


def _sync_provenance(conn: sqlite3.Connection, kb: Path) -> None:
    root = kb / "provenance"
    existing = {
        row["path"]: (row["mtime_ns"], row["size"])
        for row in conn.execute("SELECT path, mtime_ns, size FROM provenance_files")
    }
    disk_paths: dict[str, tuple[Path, int, int]] = {}
    if root.is_dir():
        for path in sorted(root.glob("*.json")):
            if not path.is_file():
                continue
            st = path.stat()
            disk_paths[str(path.relative_to(kb))] = (path, st.st_mtime_ns, st.st_size)

    for rel in set(existing) - set(disk_paths):
        conn.execute("DELETE FROM provenance_files WHERE path = ?", (rel,))

    for rel, (path, mtime_ns, size) in disk_paths.items():
        if existing.get(rel) == (mtime_ns, size):
            continue
        conn.execute("DELETE FROM provenance_files WHERE path = ?", (rel,))
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        raw_id = str(payload.get("raw_id", "")).strip()
        if not raw_id:
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO provenance_files(raw_id, path, mtime_ns, size)
            VALUES (?, ?, ?, ?)
            """,
            (raw_id, rel, mtime_ns, size),
        )


def sync_index(conn: sqlite3.Connection, kb: Path) -> None:
    """Incrementally sync nodes, raws, and provenance metadata into SQLite."""
    with conn:
        _sync_nodes(conn, kb)
        _sync_raws(conn, kb)
        _sync_provenance(conn, kb)


def _row_to_node(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "type": row["type"],
        "status": row["status"],
        "tags": json.loads(row["tags_json"]),
        "links": json.loads(row["links_json"]),
        "sources": json.loads(row["sources_json"]),
        "primary_source": row["primary_source"],
        "tldr": row["tldr"],
        "body": row["body"],
        "path": row["path"],
    }


def load_all_nodes(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {
        row["id"]: _row_to_node(row)
        for row in conn.execute("SELECT * FROM nodes ORDER BY id")
    }


def get_node(conn: sqlite3.Connection, node_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
    return _row_to_node(row) if row is not None else None


def raw_ids_for_source(conn: sqlite3.Connection, source_uid: str) -> set[str]:
    if not source_uid:
        return set()
    return {
        row["raw_id"]
        for row in conn.execute(
            "SELECT raw_id FROM raws WHERE source_uid = ?",
            (source_uid,),
        )
    }


def get_raw_entry(conn: sqlite3.Connection, raw_id: str) -> dict[str, str] | None:
    row = conn.execute(
        "SELECT raw_id, path, source_uid, source_url FROM raws WHERE raw_id = ?",
        (raw_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def get_provenance_path(conn: sqlite3.Connection, raw_id: str) -> str:
    row = conn.execute(
        "SELECT path FROM provenance_files WHERE raw_id = ?",
        (raw_id,),
    ).fetchone()
    return str(row["path"]) if row is not None else ""


def fts_search_ids(conn: sqlite3.Connection, query: str, *, limit: int = 200) -> list[str]:
    """Return candidate node IDs matched by FTS5 across Latin tokens and CJK bigrams."""
    terms: list[str] = []
    for part in re.findall(r"[a-z0-9_.:+-]+", query.lower()):
        if len(part) >= 2:
            escaped = part.replace('"', '""')
            terms.append(f'"{escaped}"')
    for gram in cjk_bigrams_text(query).split():
        terms.append(f'cjk_bigrams:"{gram}"')
    if not terms:
        return []
    fts_expr = " OR ".join(dict.fromkeys(terms))
    try:
        rows = conn.execute(
            "SELECT id FROM nodes_fts WHERE nodes_fts MATCH ? ORDER BY bm25(nodes_fts) LIMIT ?",
            (fts_expr, limit),
        ).fetchall()
    except sqlite3.DatabaseError:
        return []
    return [row["id"] for row in rows]
