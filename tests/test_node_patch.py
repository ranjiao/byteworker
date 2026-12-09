import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

from frontmatter import parse_frontmatter  # noqa: E402
from kb_mutation import execute_mutation  # noqa: E402
from node_patch import apply_node_patch, sync_frontmatter_links  # noqa: E402


class NodePatchTests(unittest.TestCase):
    def make_git_kb(self, root: Path) -> Path:
        kb = root / "kb"
        (kb / "knowledge" / "projects").mkdir(parents=True)
        (kb / "knowledge" / "people").mkdir(parents=True)
        (kb / "INDEX.md").write_text("# Index\n", encoding="utf-8")
        (kb / "knowledge" / "projects" / "proj-alpha.md").write_text(
            "---\n"
            "id: proj-alpha\n"
            "title: 项目甲\n"
            "type: project\n"
            "status: active\n"
            "tags: [试点]\n"
            "links: []\n"
            "sources: []\n"
            "created: 2026-07-01\n"
            "updated: 2026-07-01\n"
            "last_verified: 2026-07-01\n"
            "---\n\n"
            "> **TL;DR:** 试点推进中。\n\n"
            "## 进展\n\n"
            "- 7 月 1 日启动。\n\n"
            "## 证据\n\n"
            "| 标记 | 来源 | 定位 | 原文时间 | 收录时间 | 精度 |\n"
            "|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
        (kb / "knowledge" / "people" / "person-li.md").write_text(
            "---\n"
            "id: person-li\n"
            "title: 李明\n"
            "type: person\n"
            "status: active\n"
            "feishu_id: ou_li\n"
            "directory_verified_at: 2026-07-01T10:00:00+08:00\n"
            "tags: []\n"
            "links: []\n"
            "sources: []\n"
            "created: 2026-07-01\n"
            "updated: 2026-07-01\n"
            "last_verified: 2026-07-01\n"
            "---\n\n"
            "> **TL;DR:** 业务负责人。\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "init", "-q"], cwd=kb, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=kb, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=kb, check=True)
        subprocess.run(["git", "add", "."], cwd=kb, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=kb, check=True)
        return kb

    def test_apply_node_patch_preserves_existing_sections_and_inserts_before_evidence(self):
        original = (
            "---\n"
            "id: proj-alpha\n"
            "title: 项目甲\n"
            "links: [person-a]\n"
            "updated: 2026-07-01\n"
            "---\n\n"
            "## 进展\n\n"
            "- 初始记录\n\n"
            "## 证据\n\n"
            "ev-table\n"
        )
        patched = apply_node_patch(
            original,
            {
                "frontmatter_set": {"updated": "2026-07-08"},
                "frontmatter_add": {"links": ["person-b"]},
                "append_sections": {
                    "进展": "- 7 月 8 日评审通过。",
                    "待确认": "- 下周扩店方案待定。",
                },
            },
        )
        fm, _ = parse_frontmatter(patched)
        self.assertEqual("2026-07-08", fm["updated"])
        self.assertEqual(["person-a", "person-b"], fm["links"])
        self.assertIn("- 初始记录\n- 7 月 8 日评审通过。", patched)
        self.assertLess(patched.index("## 待确认"), patched.index("## 证据"))

    def test_sync_frontmatter_links_handles_multiline_yaml(self):
        text = "---\nid: p1\nlinks:\n  - a\n  - b\n---\nbody\n"
        updated = sync_frontmatter_links(text, add=["c"], remove=["a"])
        fm, body = parse_frontmatter(updated)
        self.assertEqual(["b", "c"], fm["links"])
        self.assertEqual("body", body.strip())

    def test_kb_mutation_patch_and_auto_sync_backlinks(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            root = Path(temporary)
            kb = self.make_git_kb(root)
            proj_path = kb / "knowledge" / "projects" / "proj-alpha.md"
            base_hash = "sha256:" + hashlib.sha256(proj_path.read_bytes()).hexdigest()
            plan_path = root / "plan.json"
            plan_path.write_text(
                json.dumps(
                    {
                        "schema_version": "byteworker-kb-mutation/v1",
                        "operation": "update",
                        "conflict_disposition": "no_conflict",
                        "auto_sync_backlinks": True,
                        "writes": [
                            {
                                "path": "knowledge/projects/proj-alpha.md",
                                "mode": "patch",
                                "base_sha256": base_hash,
                                "patch": {
                                    "frontmatter_set": {"updated": "2026-07-09"},
                                    "frontmatter_add": {"links": ["person-li"]},
                                    "append_sections": {"进展": "- 7 月 9 日李明加入跟进。"},
                                },
                            }
                        ],
                        "journal": {"action": "update", "summary": "补录李明跟进"},
                        "commit": {"message": "patch proj-alpha and sync backlinks"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            receipt = execute_mutation(kb, plan_path, ROOT)
            self.assertEqual("committed", receipt["status"])
            self.assertIn("knowledge/people/person-li.md", receipt["paths"])

            person_fm, _ = parse_frontmatter(
                (kb / "knowledge" / "people" / "person-li.md").read_text(encoding="utf-8")
            )
            self.assertEqual(["proj-alpha"], person_fm["links"])


if __name__ == "__main__":
    unittest.main()
