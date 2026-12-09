"""Shared locking and rollback primitives for KB content/Git writers."""

from __future__ import annotations

import errno
import fcntl
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Iterator, Mapping


LOCK_FILENAME = "byteworker-write.lock"
DEFAULT_LOCK_TIMEOUT_SECONDS = 30.0


def _lock_timeout(timeout_seconds: float | None) -> float:
    if timeout_seconds is not None:
        return max(0.0, float(timeout_seconds))
    raw = os.environ.get("BYTEWORKER_LOCK_TIMEOUT_SECONDS", "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    return DEFAULT_LOCK_TIMEOUT_SECONDS


def acquire_flock(
    fd: int,
    *,
    timeout_seconds: float | None = None,
    lock_name: str = "file",
) -> None:
    """Acquire an exclusive flock with a bounded timeout to avoid silent deadlocks."""
    limit = _lock_timeout(timeout_seconds)
    deadline = time.monotonic() + limit
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                raise
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"获取 {lock_name} 锁超时（>{limit:.1f}s），可能存在并发写任务或死锁。"
                ) from exc
            time.sleep(0.02)


@contextmanager
def kb_write_lock(
    kb: Path,
    *,
    timeout_seconds: float | None = None,
) -> Iterator[BinaryIO]:
    """Serialize every writer that mutates durable KB content or its Git index."""

    lock_path = kb.resolve() / ".git" / LOCK_FILENAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as handle:
        acquire_flock(
            handle.fileno(),
            timeout_seconds=timeout_seconds,
            lock_name="kb_write_lock",
        )
        try:
            yield handle
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        prefix=path.name + ".",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def snapshot_files(paths: list[Path]) -> dict[Path, bytes | None]:
    return {
        path: path.read_bytes() if path.exists() else None
        for path in dict.fromkeys(paths)
    }


def restore_files(snapshots: Mapping[Path, bytes | None]) -> None:
    for path, content in snapshots.items():
        if content is None:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        else:
            atomic_write(path, content)


def snapshot_git_index(kb: Path) -> bytes | None:
    path = kb.resolve() / ".git" / "index"
    return path.read_bytes() if path.exists() else None


def restore_git_index(kb: Path, content: bytes | None) -> None:
    path = kb.resolve() / ".git" / "index"
    if content is None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    else:
        atomic_write(path, content)
