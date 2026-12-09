"""In-process wrapper for rebuilding INDEX.md without spawning a Python subprocess."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType


REPO_ROOT = Path(__file__).resolve().parents[1]
_CACHED_MODULE: ModuleType | None = None


def _load_rebuild_module() -> ModuleType:
    global _CACHED_MODULE
    if _CACHED_MODULE is None:
        script = REPO_ROOT / "bin" / "rebuild_index.py"
        spec = importlib.util.spec_from_file_location("_byteworker_rebuild_index", script)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"无法加载 {script}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _CACHED_MODULE = module
    return _CACHED_MODULE


def rebuild_index(kb: Path, *, skill_root: Path) -> None:
    """Rebuild INDEX.md in-process when using the local skill root, or via script otherwise."""
    resolved_root = skill_root.resolve()
    script = resolved_root / "bin" / "rebuild_index.py"
    if not script.is_file():
        raise RuntimeError(f"INDEX 重建脚本不存在: {script}")
    if resolved_root == REPO_ROOT:
        module = _load_rebuild_module()
        module.rebuild_index_file(str(kb), dry_run=False)
        return
    completed = subprocess.run(
        [sys.executable, str(script), str(kb)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            completed.stderr.strip() or completed.stdout.strip() or "INDEX 重建失败"
        )
