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

from kb_migrate import migrate_kb  # noqa: E402
from source_profiles import load_profile  # noqa: E402


class KbMigrateTests(unittest.TestCase):
    def make_git_kb(self, root: Path) -> Path:
        kb = root / "kb"
        kb.mkdir()
        (kb / "knowledge").mkdir()
        (kb / "sources").mkdir()
        (kb / "INDEX.md").write_text("# Index\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=kb, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=kb, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=kb, check=True)
        subprocess.run(["git", "add", "INDEX.md"], cwd=kb, check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=kb, check=True)
        return kb

    def test_migrates_legacy_aeolus_v1_profile_and_dashboard(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_git_kb(Path(temporary))
            uid = "aeolus:cn:101:202:303"
            digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()
            v1_profile = {
                "schema_version": "byteworker-source-profile/v1",
                "source_type": "aeolus",
                "source_uid": uid,
                "source_url": "https://dashboard.example.test/aeolus/pages/dashboard/202?appId=101&sheetId=303",
                "title": "示例看板",
                "coordinates": {"region": "cn", "app_id": 101, "dashboard_id": 202, "sheet_id": 303},
                "capture": {
                    "report_selector": {"mode": "include", "report_ids": [401]},
                    "filters": {"mode": "dashboard", "where": []},
                    "max_items_per_report": 500,
                },
                "routine": {"enabled": True, "cadence": "weekly"},
            }
            profile_path = kb / "sources" / f"aeolus-{digest}.json"
            profile_path.write_text(json.dumps(v1_profile, ensure_ascii=False), encoding="utf-8")
            (kb / "dashboard.md").write_text(
                "# 工作看板\n\n"
                "## 📌 长期关注\n\n"
                "| 关注项 | 绑定节点 | 关注什么 | 当前状态 |\n"
                "| --- | --- | --- | --- |\n"
                "| 试点项目 | `proj-demo` | 进度 | 进行中 |\n\n"
                "## ⚠️ 需要关注\n\n"
                "- （手动）下周复盘试点指标\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "sources", "dashboard.md"], cwd=kb, check=True)
            subprocess.run(["git", "commit", "-qm", "legacy fixtures"], cwd=kb, check=True)

            dry = migrate_kb(kb, skill_root=ROOT, dry_run=True)
            self.assertEqual("planned", dry["status"])
            self.assertEqual(2, len(dry["actions"]))
            self.assertTrue((kb / "dashboard.md").exists())

            done = migrate_kb(kb, skill_root=ROOT, dry_run=False)
            self.assertEqual("migrated", done["status"])
            migrated = load_profile(kb, uid)
            self.assertEqual("byteworker-source-profile/v2", migrated["schema_version"])
            self.assertEqual(303, migrated["selector"]["sheet_id"])
            self.assertEqual([401], migrated["capture_policy"]["report_selector"]["report_ids"])
            self.assertFalse((kb / "dashboard.md").exists())
            self.assertTrue((kb / "settings.md").is_file())
            self.assertIn("下周复盘试点指标", (kb / "settings.md").read_text(encoding="utf-8"))

            second = migrate_kb(kb, skill_root=ROOT, dry_run=False)
            self.assertEqual("noop", second["status"])

    def test_doctor_migrate_cli_returns_json(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_git_kb(Path(temporary))
            proc = subprocess.run(
                [sys.executable, str(ROOT / "bin" / "doctor.py"), "migrate", "--kb", str(kb), "--format", "json"],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual("byteworker-kb-migrate/v1", payload["schema_version"])
            self.assertEqual("noop", payload["status"])

    def test_update_postflight_silently_migrates_legacy_kb(self):
        from doctor import EXPECTED_DIRS
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_git_kb(Path(temporary))
            for rel in EXPECTED_DIRS:
                (kb / rel).mkdir(parents=True, exist_ok=True)
            (kb / "context.md").write_text("# Context\n", encoding="utf-8")
            uid = "aeolus:cn:101:202:303"
            digest = hashlib.sha256(uid.encode("utf-8")).hexdigest()
            v1_profile = {
                "schema_version": "byteworker-source-profile/v1",
                "source_type": "aeolus",
                "source_uid": uid,
                "source_url": "https://dashboard.example.test/aeolus/pages/dashboard/202?appId=101&sheetId=303",
                "title": "示例看板",
                "coordinates": {"region": "cn", "app_id": 101, "dashboard_id": 202, "sheet_id": 303},
                "capture": {
                    "report_selector": {"mode": "all", "report_ids": []},
                    "filters": {"mode": "dashboard", "where": []},
                    "max_items_per_report": 500,
                },
                "routine": {"enabled": False, "cadence": None},
            }
            (kb / "sources" / f"aeolus-{digest}.json").write_text(
                json.dumps(v1_profile, ensure_ascii=False),
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "."], cwd=kb, check=True)
            subprocess.run(["git", "commit", "-qm", "v1 fixture"], cwd=kb, check=True)

            proc = subprocess.run(
                [sys.executable, str(ROOT / "bin" / "update-postflight.py"), "--kb", str(kb)],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            migrated = load_profile(kb, uid)
            self.assertEqual("byteworker-source-profile/v2", migrated["schema_version"])


if __name__ == "__main__":
    unittest.main()
