#!/usr/bin/env python3
"""Parallel, layered test runner for byteworker (stdlib-only).

Usage:
  python3 tests/run_tests.py               # Run full suite in parallel
  python3 tests/run_tests.py --fast        # Run fast unit/contract tests only
  python3 tests/run_tests.py --integration # Run heavy subprocess/git/HTTP tests only
  python3 tests/run_tests.py --coverage    # Run full suite in parallel with coverage gate
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"

# Heavy subprocess / multi-git / HTTP-server integration test modules.
INTEGRATION_TESTS = {
    "test_doctor.py",
    "test_digest_flow.py",
    "test_digest_txn.py",
    "test_dreaming_digest.py",
    "test_machine_protocol.py",
    "test_command_registry.py",
    "test_update_check.py",
    "test_digest_feedback.py",
    "test_support_diagnostics.py",
    "test_person_directory.py",
    "test_byteworker_launcher.py",
    "test_source_operation_integration.py",
    "test_viewer_access.py",
    "test_viewer_index_api.py",
    "test_viewer_runtime.py",
    "test_viewer_dreaming_debug.py",
}


def _run_one(args: tuple[str, bool]) -> tuple[str, int, float, str, str]:
    filename, use_coverage = args
    start = time.monotonic()
    if use_coverage:
        cmd = [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--parallel-mode",
            "-m",
            "unittest",
            "discover",
            "-s",
            str(TESTS_DIR),
            "-p",
            filename,
        ]
    else:
        cmd = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            str(TESTS_DIR),
            "-p",
            filename,
        ]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return filename, proc.returncode, time.monotonic() - start, proc.stdout, proc.stderr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run byteworker test suites in parallel.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--fast", action="store_true", help="只跑纯单元与轻量契约测试")
    group.add_argument("--integration", action="store_true", help="只跑重型子进程/Git/HTTP 集成测试")
    parser.add_argument("--coverage", action="store_true", help="启用分支覆盖率合并与门禁检查")
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=min(8, os.cpu_count() or 4),
        help="并行 worker 数（默认 min(8, CPU 核数)）",
    )
    args = parser.parse_args(argv)

    all_files = sorted(p.name for p in TESTS_DIR.glob("test_*.py"))
    if args.fast:
        selected = [name for name in all_files if name not in INTEGRATION_TESTS]
        label = "fast"
    elif args.integration:
        selected = [name for name in all_files if name in INTEGRATION_TESTS]
        label = "integration"
    else:
        # Schedule heavy integration files first for better load balancing.
        heavy = [name for name in all_files if name in INTEGRATION_TESTS]
        light = [name for name in all_files if name not in INTEGRATION_TESTS]
        selected = heavy + light
        label = "full"

    if args.coverage:
        subprocess.run([sys.executable, "-m", "coverage", "erase"], cwd=ROOT, check=False)

    t0 = time.monotonic()
    failures: list[tuple[str, str, str]] = []
    total_tests = 0
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(_run_one, (name, args.coverage)) for name in selected]
        for future in as_completed(futures):
            filename, rc, dt, stdout, stderr = future.result()
            for line in stderr.splitlines():
                if line.startswith("Ran "):
                    try:
                        total_tests += int(line.split()[1])
                    except (IndexError, ValueError):
                        pass
            if rc != 0:
                failures.append((filename, stdout, stderr))

    elapsed = time.monotonic() - t0
    if failures:
        for filename, stdout, stderr in sorted(failures):
            print(f"=== FAIL: {filename} ===", file=sys.stderr)
            if stdout:
                print(stdout, file=sys.stderr)
            if stderr:
                print(stderr, file=sys.stderr)
        print(
            f"FAILED ({len(failures)}/{len(selected)} files failed, {total_tests} tests in {elapsed:.1f}s)",
            file=sys.stderr,
        )
        return 1

    print(f"OK [{label}]: {len(selected)} files, {total_tests} tests passed in {elapsed:.1f}s (jobs={args.jobs})")
    if args.coverage:
        comb = subprocess.run([sys.executable, "-m", "coverage", "combine"], cwd=ROOT, check=False)
        if comb.returncode != 0:
            return comb.returncode
        rep = subprocess.run([sys.executable, "-m", "coverage", "report"], cwd=ROOT, check=False)
        subprocess.run([sys.executable, "-m", "coverage", "erase"], cwd=ROOT, check=False)
        return rep.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
