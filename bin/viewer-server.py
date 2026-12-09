#!/usr/bin/env python3
"""Local Byteworker viewer server with a bounded settings API.

The server binds to 127.0.0.1 only. KB content, logs and settings share
optional session authentication; internal paths are always denied. Writes
route through the settings façade.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import traceback
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

from settings import (  # noqa: E402
    normalize_settings_error,
    settings_view,
    update_settings,
)
from dreaming_debug import inspect_run  # noqa: E402
from dreaming_diagnostics import diagnose  # noqa: E402
from dreaming_run_log import list_runs  # noqa: E402
from dreaming_state import DreamingError, parse_time  # noqa: E402
from dashboard_settings import DashboardError  # noqa: E402
from dashboard_view import dashboard_view  # noqa: E402
from doctor import scan as doctor_scan  # noqa: E402
from kb_index_db import load_all_nodes, load_all_raws, open_index, viewer_search  # noqa: E402
from kb_mutation import MutationError, update_dashboard_settings  # noqa: E402
import operation_trace as trace  # noqa: E402
from support_feedback import generate  # noqa: E402


MAX_BODY_BYTES = 128 * 1024
LOG = logging.getLogger("byteworker.viewer")


def log_path(kb: Path, port: int) -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state").expanduser()
    directory = (state / "byteworker" / "viewer").resolve()
    if directory.is_relative_to(kb) or directory.is_relative_to(ROOT):
        raise ValueError("Viewer 日志目录必须位于仓库和知识库之外。")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory / f"viewer-{port}.log"


class ViewerServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address) -> None:
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError)):
            LOG.info("客户端连接中断 (%s)", type(error).__name__)
            return
        # Exception text can contain private paths or a raw request URL.
        frame = traceback.extract_tb(error.__traceback__)[-1]
        LOG.error("请求处理失败 (%s, %s:%d)", type(error).__name__, Path(frame.filename).name, frame.lineno)


class ViewerHandler(SimpleHTTPRequestHandler):
    kb: Path
    api_token: str
    auth_required: bool

    def log_request(self, code="-", size="-") -> None:
        # Only persist known route labels, never query strings, KB names or raw request lines.
        path = getattr(self, "path", "").partition("?")[0]
        if path in {
            "/api/dashboard",
            "/api/health",
            "/api/index",
            "/api/search",
            "/api/settings",
            "/api/dreaming/diagnose",
            "/api/dreaming/feedback",
            "/favicon.ico",
        }:
            route = path
        elif path == "/api/dreaming/runs" or path.startswith("/api/dreaming/runs/"):
            route = "/api/dreaming/runs"
        elif path.startswith("/app/"):
            route = "/app/"
        elif path.startswith("/kb/"):
            route = "/kb/"
        else:
            route = "unknown"
        method = self.command if self.command in {"GET", "HEAD", "PATCH", "POST"} else "other"
        # The base handler also uses 501 and 505 for unsupported client requests.
        level = logging.ERROR if isinstance(code, int) and code >= 500 and code not in {501, 505} else logging.INFO
        LOG.log(level, "%s %s HTTP %s", method, route, code)

    def log_message(self, format: str, *args: Any) -> None:
        # send_error already records the status through log_request.
        if format != "code %d, message %s":
            LOG.info("HTTP 连接事件")

    def end_headers(self) -> None:
        # Keep the boot page, stylesheets, and ES modules on the same revision.
        clean_path = getattr(self, "path", "").partition("?")[0]
        if (
            clean_path.startswith("/app/")
            and not clean_path.startswith("/app/vendor/")
            and clean_path.endswith((".html", ".css", ".js"))
        ):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _send_json(self, value: Any, *, status: HTTPStatus = HTTPStatus.OK) -> None:
        trace_id = None
        if status >= 400 and self._authorized() and urlsplit(self.path).path in {
            "/api/dashboard", "/api/settings",
        }:
            try:
                trace_id = trace.start("viewer", self.kb)
                trace.record(
                    trace_id, "viewer", "failed",
                    code="VIEWER_ACCESS_DENIED" if status == HTTPStatus.FORBIDDEN else "VIEWER_REQUEST_FAILED",
                )
            except (OSError, ValueError):
                trace_id = None
            if trace_id and isinstance(value, dict) and isinstance(value.get("error"), dict):
                value = {**value, "error": {**value["error"], "trace_id": trace_id}}
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _authorized(self) -> bool:
        if not self.auth_required:
            return True
        return (self.headers.get("X-Byteworker-Token", "") or
                parse_qs(urlsplit(self.path).query).get("api_token", [""])[0]) == self.api_token

    def _reject_unauthorized(self) -> None:
        self._send_json(
            {
                "error": {
                    "code": "VIEWER_API_UNAUTHORIZED",
                    "message": "请使用带有本次会话口令的 Viewer 地址重新打开。",
                }
            },
            status=HTTPStatus.FORBIDDEN,
        )

    def _read_json_body(self) -> Any:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Content-Length 无效。") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("请求体过大。")
        if length == 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _settings_view(self) -> dict[str, Any]:
        view = settings_view(self.kb)
        viewer = view.get("viewer") if isinstance(view.get("viewer"), dict) else {}
        view["viewer"] = {
            **viewer,
            "session_access_token_required": self.auth_required,
        }
        return view

    def _handle_api_get(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        try:
            self._send_json(self._settings_view())
        except Exception as exc:  # pragma: no cover - defensive boundary
            normalized = normalize_settings_error(exc)
            self._send_json(
                {"error": normalized.as_dict()},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_api_patch(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        try:
            patch = self._read_json_body()
            persisted = update_settings(self.kb, patch)
            persisted["viewer"]["session_access_token_required"] = self.auth_required
            self._send_json(persisted)
        except json.JSONDecodeError as exc:
            self._send_json(
                {
                    "error": {
                        "code": "VIEWER_API_JSON_INVALID",
                        "message": f"请求 JSON 无效: {exc}",
                    }
                },
                status=HTTPStatus.BAD_REQUEST,
            )
        except ValueError as exc:
            self._send_json(
                {
                    "error": {
                        "code": "VIEWER_API_REQUEST_INVALID",
                        "message": str(exc),
                    }
                },
                status=HTTPStatus.BAD_REQUEST,
            )
        except Exception as exc:
            normalized = normalize_settings_error(exc)
            self._send_json(
                {"error": normalized.as_dict()},
                status=HTTPStatus.BAD_REQUEST,
            )

    def _handle_dreaming_runs_get(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        request = urlsplit(self.path)
        prefix = "/api/dreaming/runs/"
        try:
            if request.path.startswith(prefix):
                run_id = unquote(request.path[len(prefix) :]).strip()
                if not run_id or "/" in run_id or len(run_id) > 96:
                    raise DreamingError(
                        "VIEWER_DREAMING_RUN_INVALID",
                        "run_id 无效。",
                    )
                self._send_json(inspect_run(self.kb, run_id=run_id))
                return
            raw_limit = parse_qs(request.query).get("limit", ["100"])[0]
            try:
                limit = int(raw_limit)
            except ValueError as exc:
                raise DreamingError(
                    "VIEWER_DREAMING_QUERY_INVALID",
                    "limit 必须是整数。",
                ) from exc
            query = parse_qs(request.query)
            since = parse_time(query.get("since", [""])[0])
            until = parse_time(query.get("until", [""])[0])
            if query.get("since", [""])[0] and since is None:
                raise DreamingError(
                    "VIEWER_DREAMING_QUERY_INVALID",
                    "since 必须是 ISO 时间。",
                )
            if query.get("until", [""])[0] and until is None:
                raise DreamingError(
                    "VIEWER_DREAMING_QUERY_INVALID",
                    "until 必须是 ISO 时间。",
                )
            self._send_json(list_runs(self.kb, limit=limit, since=since, until=until))
        except DreamingError as exc:
            status = (
                HTTPStatus.NOT_FOUND
                if exc.code == "DREAMING_RUN_NOT_FOUND"
                else HTTPStatus.BAD_REQUEST
            )
            self._send_json({"error": exc.as_dict()}, status=status)
        except Exception as exc:  # pragma: no cover - defensive boundary
            self._send_json(
                {"error": {"code": "VIEWER_DREAMING_LOG_FAILED", "message": f"读取 Dreaming 运行日志失败: {exc}"}},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_dreaming_diagnosis(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        query = parse_qs(urlsplit(self.path).query)
        try:
            self._send_json(diagnose(
                self.kb, job=query.get("job", [""])[0], tick_id=query.get("tick_id", [""])[0],
                run_id=query.get("run_id", [""])[0],
            ))
        except (OSError, ValueError):
            self._send_json({"error": {"message": "无法读取运行诊断。"}}, status=HTTPStatus.BAD_REQUEST)

    def _localhost_origin_ok(self) -> bool:
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if host and not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", host, re.IGNORECASE):
            return False
        if origin is not None and (not host or origin != f"http://{host}"):
            return False
        return True

    def _list_reports_catalog(self) -> dict[str, Any]:
        kb_root = self.kb.resolve()
        daily: list[str] = []
        weekly: list[str] = []
        dreaming_reports: list[dict[str, str]] = []

        daily_dir = kb_root / "reports" / "daily"
        if daily_dir.is_dir() and not daily_dir.is_symlink():
            for p in daily_dir.glob("*.md"):
                if p.is_file() and not p.is_symlink() and re.fullmatch(r"\d{4}-\d{2}-\d{2}\.md", p.name):
                    daily.append(p.stem)
        daily.sort(reverse=True)

        weekly_dir = kb_root / "reports" / "weekly"
        if weekly_dir.is_dir() and not weekly_dir.is_symlink():
            for p in weekly_dir.glob("*.md"):
                if p.is_file() and not p.is_symlink() and re.fullmatch(r"\d{4}-W\d{2}\.md", p.name):
                    weekly.append(p.stem)
        weekly.sort(reverse=True)

        dreaming_dir = kb_root / "state" / "dreaming" / "reports"
        if dreaming_dir.is_dir() and not dreaming_dir.is_symlink():
            for sub in dreaming_dir.iterdir():
                if not sub.is_dir() or sub.is_symlink() or not re.fullmatch(r"[A-Za-z0-9_-]+", sub.name):
                    continue
                html_file = sub / "artifacts" / "report.html"
                if html_file.is_file() and not html_file.is_symlink() and html_file.resolve().is_relative_to(kb_root):
                    job, _, period = sub.name.partition("-")
                    dreaming_reports.append(
                        {
                            "id": sub.name,
                            "job": job,
                            "period": period or sub.name,
                            "html_url": f"/kb/state/dreaming/reports/{sub.name}/artifacts/report.html",
                        }
                    )
        dreaming_reports.sort(key=lambda item: (item["period"], item["id"]), reverse=True)
        return {"daily": daily, "weekly": weekly, "dreaming": dreaming_reports}

    def _build_index_payload(self) -> dict[str, Any]:
        conn = open_index(self.kb)
        try:
            all_nodes = load_all_nodes(conn)
            raws = load_all_raws(conn)
        finally:
            conn.close()

        backlinks: dict[str, set[str]] = {nid: set() for nid in all_nodes}
        supersedes: dict[str, set[str]] = {nid: set() for nid in all_nodes}
        for nid, item in all_nodes.items():
            for target in item["links"]:
                if target in backlinks and target != nid:
                    backlinks[target].add(nid)
            sup_target = item.get("superseded_by") or ""
            if sup_target in supersedes and sup_target != nid:
                supersedes[sup_target].add(nid)

        keys = (
            "id", "title", "type", "status", "path", "tldr", "tags",
            "links", "sources", "primary_source", "primary_source_url",
            "created", "updated", "last_verified", "superseded_by", "meta",
        )
        nodes = [
            {
                **{key: item[key] for key in keys},
                "backlinks": sorted(backlinks.get(item["id"], ())),
                "supersedes": sorted(supersedes.get(item["id"], ())),
            }
            for item in all_nodes.values()
        ]
        return {
            "schema_version": "byteworker-viewer-index/v1",
            "count": len(nodes),
            "nodes": nodes,
            "raws": raws,
            "reports": self._list_reports_catalog(),
        }

    def _build_health_payload(self) -> dict[str, Any]:
        report = doctor_scan(self.kb, ROOT)
        errors = [
            {
                "code": item.code,
                "path": item.path,
                "message": item.message,
                "repair": item.repair,
            }
            for item in report.findings
            if item.severity == "error"
        ]
        warnings = [
            {
                "code": item.code,
                "path": item.path,
                "message": item.message,
                "repair": item.repair,
            }
            for item in report.findings
            if item.severity == "warning"
        ]
        pending_findings = 0
        findings_path = self.kb.resolve() / "state" / "dreaming" / "findings.json"
        if findings_path.is_file() and not findings_path.is_symlink():
            try:
                raw_findings = json.loads(findings_path.read_text(encoding="utf-8"))
                if isinstance(raw_findings, dict) and isinstance(raw_findings.get("findings"), dict):
                    pending_findings = len(raw_findings["findings"])
            except (OSError, json.JSONDecodeError):
                pending_findings = 0
        return {
            "schema_version": "byteworker-health/v1",
            "summary": report.summary(),
            "error_count": len(errors),
            "errors": errors[:30],
            "warning_count": len(warnings),
            "warnings": warnings[:30],
            "pending_findings": pending_findings,
        }

    def _handle_dashboard_patch(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        if not self._localhost_origin_ok():
            self._send_json(
                {"error": {"code": "VIEWER_ORIGIN_FORBIDDEN", "message": "请从本机 Viewer 修改工作看板。"}},
                status=HTTPStatus.FORBIDDEN,
            )
            return
        try:
            payload = self._read_json_body()
            if not isinstance(payload, dict):
                raise ValueError("看板更新请求必须是 JSON 对象。")
            unknown = sorted(set(payload) - {"watches", "reminders"})
            if unknown:
                raise ValueError("看板更新包含不支持的字段: " + ", ".join(unknown))
            receipt = update_dashboard_settings(
                self.kb,
                ROOT,
                watches=payload.get("watches"),
                reminders=payload.get("reminders"),
            )
            view = dashboard_view(self.kb)
            self._send_json({**view, "mutation": receipt})
        except json.JSONDecodeError as exc:
            self._send_json(
                {"error": {"code": "VIEWER_API_JSON_INVALID", "message": f"请求 JSON 无效: {exc}"}},
                status=HTTPStatus.BAD_REQUEST,
            )
        except MutationError as exc:
            status = (
                HTTPStatus.CONFLICT
                if exc.code in {"DASHBOARD_LEGACY_MIGRATION_REQUIRED", "KB_MUTATION_BASE_MISMATCH", "KB_MUTATION_DIRTY_WORKTREE"}
                else HTTPStatus.BAD_REQUEST
            )
            self._send_json({"error": {"code": exc.code, "message": str(exc)}}, status=status)
        except ValueError as exc:
            self._send_json(
                {"error": {"code": "VIEWER_API_REQUEST_INVALID", "message": str(exc)}},
                status=HTTPStatus.BAD_REQUEST,
            )
        except Exception as exc:
            self._send_json(
                {"error": {"code": "DASHBOARD_WRITE_FAILED", "message": str(exc)}},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_search_get(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        query_params = parse_qs(urlsplit(self.path).query)
        q = query_params.get("q", [""])[0].strip()
        raw_limit = query_params.get("limit", ["30"])[0]
        try:
            limit = max(1, min(int(raw_limit), 100))
        except ValueError:
            self._send_json(
                {"error": {"code": "SEARCH_QUERY_INVALID", "message": "limit 必须是整数。"}},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        if len(q) > 240:
            self._send_json(
                {"error": {"code": "SEARCH_QUERY_INVALID", "message": "搜索词过长。"}},
                status=HTTPStatus.BAD_REQUEST,
            )
            return
        if not q:
            self._send_json(
                {"schema_version": "byteworker-viewer-search/v1", "query": "", "count": 0, "results": []}
            )
            return
        try:
            conn = open_index(self.kb)
            try:
                results = viewer_search(conn, q, limit=limit)
            finally:
                conn.close()
            self._send_json(
                {
                    "schema_version": "byteworker-viewer-search/v1",
                    "query": q,
                    "count": len(results),
                    "results": results,
                }
            )
        except (OSError, ValueError) as exc:
            self._send_json(
                {"error": {"code": "SEARCH_FAILED", "message": str(exc)}},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def _handle_dreaming_feedback(self) -> None:
        if not self._authorized():
            self._reject_unauthorized()
            return
        host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
        if not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", host, re.IGNORECASE) or (
            origin is not None and origin != f"http://{host}"
        ):
            self._send_json({"error": {"message": "请从本机 Viewer 生成反馈。"}}, status=HTTPStatus.FORBIDDEN)
            return
        try:
            payload = self._read_json_body()
            if not isinstance(payload, dict) or set(payload) != {"run_id", "action"}:
                raise ValueError("Invalid feedback request")
            run_id, action = payload["run_id"], payload["action"]
            if not isinstance(run_id, str) or not run_id.startswith(("DR-", "DT-")) or action not in ("draft", "bundle"):
                raise ValueError("Invalid feedback selection")
            result = generate(self.kb, run_id=run_id, root=ROOT, bundle=action == "bundle")
            if action == "bundle":
                path = Path(result["path"])
                try:
                    data = path.read_bytes()
                finally:
                    path.unlink(missing_ok=True)
            else:
                self._send_json(result)
                return
        except (OSError, ValueError):
            self._send_json({"error": {"message": "无法生成反馈。"}}, status=HTTPStatus.BAD_REQUEST)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="byteworker-{run_id}.zip"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/api/dashboard":
            if not self._authorized():
                self._reject_unauthorized()
                return
            try:
                self._send_json(dashboard_view(self.kb))
            except DashboardError as exc:
                self._send_json(
                    {"error": {"code": exc.code, "message": str(exc)}},
                    status=HTTPStatus.CONFLICT,
                )
            except (OSError, ValueError):
                self._send_json(
                    {"error": {"code": "DASHBOARD_READ_FAILED", "message": "无法读取看板输入。"}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if path == "/api/health":
            if not self._authorized():
                self._reject_unauthorized()
                return
            try:
                self._send_json(self._build_health_payload())
            except Exception as exc:
                self._send_json(
                    {"error": {"code": "HEALTH_SCAN_FAILED", "message": str(exc)}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if path == "/api/index":
            if not self._authorized():
                self._reject_unauthorized()
                return
            try:
                self._send_json(self._build_index_payload())
            except (OSError, ValueError) as exc:
                self._send_json(
                    {"error": {"code": "INDEX_READ_FAILED", "message": str(exc)}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if path == "/api/search":
            self._handle_search_get()
            return
        if path == "/api/settings":
            self._handle_api_get()
            return
        if path == "/api/dreaming/runs" or path.startswith("/api/dreaming/runs/"):
            self._handle_dreaming_runs_get()
            return
        if path == "/api/dreaming/diagnose":
            self._handle_dreaming_diagnosis()
            return
        super().do_GET()

    def _static_allowed(self) -> bool:
        decoded = unquote(urlsplit(self.path).path)
        parts = decoded.split("/")
        report_artifact = bool(re.fullmatch(
            r"/kb/state/dreaming/reports/[A-Za-z0-9_-]+/artifacts/report\.html", decoded
        ))
        private = {"state", "sources", "provenance", "journal", "bin", "lib"}
        if any(part.startswith(".") or (part in private and not (report_artifact and part == "state")) or "\\" in part for part in parts if part):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        namespace = parts[1] if len(parts) > 1 else ""
        root = self.kb.resolve() if namespace == "kb" else (Path(self.directory) / "app").resolve()
        target = Path(self.translate_path(self.path)).resolve()
        if namespace not in {"app", "kb"} or not target.is_relative_to(root):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        if report_artifact and target != self.kb.resolve() / decoded.removeprefix("/kb/"):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        if any(part.startswith(".") or (part in private and not (report_artifact and part == "state"))
               for part in target.relative_to(root).parts):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        if namespace == "kb" and not report_artifact:
            relative = target.relative_to(root)
            content_dirs = {"knowledge", "raw_data", "reports"}
            content_files = {"INDEX.md", "context.md"}
            if not relative.parts or not (
                relative.parts[0] in content_dirs
                or (len(relative.parts) == 1 and relative.name in content_files)
            ):
                self.send_error(HTTPStatus.FORBIDDEN)
                return False
        if namespace == "kb" and not self._authorized():
            self._reject_unauthorized()
            return False
        return True

    def send_head(self) -> BinaryIO | None:
        # Browsers may request this origin-level path without reading the page.
        if urlsplit(self.path).path == "/favicon.ico":
            self.path = "/app/favicon.ico"
        if not self._static_allowed():
            return None
        return super().send_head()

    def do_PATCH(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/api/settings":
            self._handle_api_patch()
            return
        if path == "/api/dashboard":
            self._handle_dashboard_patch()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if path == "/api/health":
            if not self._authorized():
                self._reject_unauthorized()
                return
            try:
                self._send_json(self._build_health_payload())
            except Exception as exc:
                self._send_json(
                    {"error": {"code": "HEALTH_SCAN_FAILED", "message": str(exc)}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if path == "/api/index":
            if not self._authorized():
                self._reject_unauthorized()
                return
            try:
                self._send_json(self._build_index_payload())
            except (OSError, ValueError) as exc:
                self._send_json(
                    {"error": {"code": "INDEX_READ_FAILED", "message": str(exc)}},
                    status=HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            return
        if path == "/api/settings":
            self._handle_api_patch()
            return
        if path == "/api/dashboard":
            self._handle_dashboard_patch()
            return
        if path == "/api/dreaming/feedback":
            self._handle_dreaming_feedback()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--root", required=True, type=Path)
    result.add_argument("--kb", required=True, type=Path)
    result.add_argument("--port", required=True, type=int)
    result.add_argument("--token", default="")
    result.add_argument("--auth-mode", choices=("token", "none"), default="token")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.port < 1 or args.port > 65535:
        raise SystemExit("port must be 1..65535")
    root = args.root.expanduser().resolve()
    kb = args.kb.expanduser().resolve()
    if not root.is_dir() or not kb.is_dir():
        raise SystemExit("viewer root and KB must exist")
    if args.auth_mode == "token" and not args.token.strip():
        raise SystemExit("token must not be empty")
    class BoundViewerHandler(ViewerHandler):
        pass

    BoundViewerHandler.kb = kb
    BoundViewerHandler.api_token = args.token
    BoundViewerHandler.auth_required = args.auth_mode == "token"

    def factory(*handler_args: Any, **handler_kwargs: Any) -> BoundViewerHandler:
        return BoundViewerHandler(
            *handler_args,
            directory=str(root),
            **handler_kwargs,
        )

    try:
        path = log_path(kb, args.port)
        file_log = RotatingFileHandler(path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise SystemExit(f"无法打开 Viewer 日志：{exc}") from exc
    file_log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    console = logging.StreamHandler()
    console.setLevel(logging.ERROR)
    console.setFormatter(logging.Formatter("Viewer 错误：%(message)s"))
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    LOG.addHandler(file_log)
    LOG.addHandler(console)
    try:
        with ViewerServer(("127.0.0.1", args.port), factory) as server:
            LOG.info("Viewer 启动，端口 %d", args.port)
            print(f"服务日志 → {path}（Ctrl-C 停止）", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Viewer 已停止")
    except OSError as exc:
        LOG.error("端口 %d 的服务无法运行：%s", args.port, exc)
        return 1
    finally:
        LOG.removeHandler(console)
        LOG.removeHandler(file_log)
        file_log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
