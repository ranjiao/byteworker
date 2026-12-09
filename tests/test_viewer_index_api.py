import importlib.util
import json
import subprocess
import tempfile
import unittest
import urllib.request
from functools import partial
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("viewer_server", ROOT / "bin/viewer-server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class ViewerIndexAndDashboardApiTests(unittest.TestCase):
    def make_git_kb(self, root: Path) -> Path:
        kb = root / "kb"
        (kb / "knowledge" / "projects").mkdir(parents=True)
        (kb / "knowledge" / "decisions").mkdir(parents=True)
        (kb / "knowledge" / "people").mkdir(parents=True)
        (kb / "raw_data").mkdir()
        (kb / "reports" / "daily").mkdir(parents=True)
        (kb / "state" / "dreaming" / "reports" / "morning-2026-08-06" / "artifacts").mkdir(parents=True)
        (kb / "context.md").write_text("| 时区 | Asia/Shanghai |\n", encoding="utf-8")
        (kb / "INDEX.md").write_text("# Index\n", encoding="utf-8")

        def git(*args: str) -> None:
            subprocess.run(["git", *args], cwd=kb, check=True, capture_output=True, text=True)

        git("init")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Test")

        (kb / "raw_data" / "2026-08-05-kickoff.md").write_text(
            "---\n"
            "raw_id: raw-2026-08-05-kickoff\n"
            "source_type: feishu_doc\n"
            "source_title: 试点启动纪要\n"
            "source_url: https://example.invalid/docs/kickoff\n"
            "ingested: 2026-08-05T10:00:00+08:00\n"
            "source_revision: rev-2\n"
            "event_time: 2026-08-05\n"
            "---\n\n正文快照\n",
            encoding="utf-8",
        )
        (kb / "knowledge" / "decisions" / "decision-v1.md").write_text(
            "---\n"
            "id: decision-v1\n"
            "title: 首期范围决策\n"
            "type: decision\n"
            "status: superseded\n"
            "superseded_by: decision-v2\n"
            "updated: 2026-08-01\n"
            "sources: [raw-2026-08-05-kickoff]\n"
            "---\n\n> **TL;DR:** 旧版试点范围\n",
            encoding="utf-8",
        )
        (kb / "knowledge" / "decisions" / "decision-v2.md").write_text(
            "---\n"
            "id: decision-v2\n"
            "title: 二期扩展决策\n"
            "type: decision\n"
            "status: current\n"
            "updated: 2026-08-05\n"
            "links: [project-pilot]\n"
            "sources: [raw-2026-08-05-kickoff]\n"
            "---\n\n> **TL;DR:** 扩展至双门店灰度验证\n\n核销峰值吞吐需控制在 200ms 以内。\n",
            encoding="utf-8",
        )
        (kb / "knowledge" / "people" / "person-alice.md").write_text(
            "---\n"
            "id: person-alice\n"
            "title: 示例负责人\n"
            "type: person\n"
            "status: current\n"
            "feishu_id: alice\n"
            "department_path: 基础研发部/架构组\n"
            "links: [project-pilot]\n"
            "---\n\n> **TL;DR:** 负责试点技术架构\n",
            encoding="utf-8",
        )
        (kb / "knowledge" / "projects" / "project-pilot.md").write_text(
            "---\n"
            "id: project-pilot\n"
            "title: 预约系统试点\n"
            "type: project\n"
            "status: current\n"
            "tags: [灰度, 核心专项]\n"
            "created: 2026-08-01\n"
            "updated: 2026-08-05\n"
            "last_verified: 2026-08-05\n"
            "primary_source: raw-2026-08-05-kickoff\n"
            "sources: [raw-2026-08-05-kickoff]\n"
            "---\n\n> **TL;DR:** 正在推进双门店灰度\n",
            encoding="utf-8",
        )
        (kb / "reports" / "daily" / "2026-08-05.md").write_text("# 日报\n", encoding="utf-8")
        (
            kb / "state" / "dreaming" / "reports" / "morning-2026-08-06" / "artifacts" / "report.html"
        ).write_text("<!doctype html><title>Morning</title>", encoding="utf-8")

        git("add", "context.md", "INDEX.md", "knowledge", "raw_data", "reports")
        git("commit", "-qm", "seed synthetic kb")
        return kb

    def test_index_search_and_dashboard_mutation_endpoints(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "app").symlink_to(ROOT / "viewer", target_is_directory=True)
            kb = self.make_git_kb(root)

            class Handler(server.ViewerHandler):
                auth_required = True
                api_token = "secret-tok"

            Handler.kb = kb
            factory = partial(Handler, directory=str(root))
            with server.ThreadingHTTPServer(("127.0.0.1", 0), factory) as httpd:
                worker = Thread(target=httpd.serve_forever)
                worker.start()
                try:
                    base = f"http://127.0.0.1:{httpd.server_port}"
                    headers = {"X-Byteworker-Token": "secret-tok"}

                    def req(path: str, *, method: str = "GET", body=None, extra_headers=None):
                        data = None if body is None else json.dumps(body).encode("utf-8")
                        hdrs = {**headers, **(extra_headers or {})}
                        if data is not None:
                            hdrs["Content-Type"] = "application/json"
                        request = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
                        with urllib.request.urlopen(request, timeout=5) as resp:
                            return json.loads(resp.read().decode("utf-8"))

                    # 1. /api/index returns backlinks, supersedes, person directory meta, raws, and reports
                    idx = req("/api/index")
                    self.assertEqual(4, idx["count"])
                    by_id = {n["id"]: n for n in idx["nodes"]}
                    self.assertEqual(
                        ["decision-v2", "person-alice"],
                        by_id["project-pilot"]["backlinks"],
                    )
                    self.assertEqual(["decision-v1"], by_id["decision-v2"]["supersedes"])
                    self.assertEqual(
                        "基础研发部/架构组",
                        by_id["person-alice"]["meta"]["department_path"],
                    )
                    self.assertEqual(
                        "试点启动纪要",
                        idx["raws"]["raw-2026-08-05-kickoff"]["title"],
                    )
                    self.assertEqual(["2026-08-05"], idx["reports"]["daily"])
                    self.assertEqual(1, len(idx["reports"]["dreaming"]))

                    # 2. /api/search recalls full-text body phrases & tags with snippets
                    body_hits = req("/api/search?q=" + urllib.parse.quote("核销峰值吞吐"))
                    self.assertGreaterEqual(body_hits["count"], 1)
                    self.assertEqual("decision-v2", body_hits["results"][0]["id"])
                    self.assertIn("body", body_hits["results"][0]["matched_fields"])
                    self.assertIn("200ms", body_hits["results"][0]["snippet"])

                    tag_hits = req("/api/search?q=" + urllib.parse.quote("核心专项"))
                    self.assertEqual("project-pilot", tag_hits["results"][0]["id"])
                    self.assertIn("tags", tag_hits["results"][0]["matched_fields"])

                    # 3. PATCH /api/dashboard rejects cross-origin CSRF and commits valid watches/reminders
                    with self.assertRaises(HTTPError) as csrf_err:
                        req(
                            "/api/dashboard",
                            method="PATCH",
                            body={"reminders": ["check"]},
                            extra_headers={"Origin": "https://evil.invalid"},
                        )
                    self.assertEqual(403, csrf_err.exception.code)

                    updated_dash = req(
                        "/api/dashboard",
                        method="PATCH",
                        body={
                            "watches": [
                                {"title": "预约试点", "node_id": "project-pilot", "note": "关注峰值指标 | 稳定性"}
                            ],
                            "reminders": ["周五复盘试点数据"],
                        },
                    )
                    self.assertEqual("committed", updated_dash["mutation"]["status"])
                    self.assertEqual(1, len(updated_dash["watches"]))
                    self.assertEqual("关注峰值指标 | 稳定性", updated_dash["watches"][0]["note"])
                    self.assertEqual(["周五复盘试点数据"], updated_dash["reminders"])
                    self.assertTrue((kb / "settings.md").is_file())
                finally:
                    httpd.shutdown()
                    worker.join()


if __name__ == "__main__":
    unittest.main()
