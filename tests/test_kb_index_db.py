import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

from kb_index_db import fts_search_ids, index_db_path, load_all_nodes, open_index  # noqa: E402
from kb_query import search  # noqa: E402
from kb_write_txn import kb_write_lock  # noqa: E402


class KbIndexDbTests(unittest.TestCase):
    def make_kb(self, root: Path) -> Path:
        kb = root / "kb"
        (kb / "knowledge" / "projects").mkdir(parents=True)
        (kb / "raw_data").mkdir()
        (kb / "provenance").mkdir()
        (kb / ".git").mkdir()
        return kb

    def test_incremental_sync_and_cjk_body_recall(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_kb(Path(temporary))
            node_path = kb / "knowledge" / "projects" / "proj-plan.md"
            node_path.write_text(
                "---\n"
                "id: proj-plan\n"
                "title: 业务推进项目\n"
                "type: project\n"
                "status: active\n"
                "tags: [试点]\n"
                "links: []\n"
                "sources: []\n"
                "---\n\n"
                "> **TL;DR:** 推进季度核心事项。\n\n"
                "Q3 季度规划的评审与风险已经在例会上充分讨论。\n",
                encoding="utf-8",
            )

            # Query with non-contiguous Chinese phrase hits body via CJK bigrams.
            result = search(kb, "季度规划评审风险", graph_depth=0)
            self.assertEqual(["proj-plan"], [item["id"] for item in result["candidates"]])
            self.assertTrue(index_db_path(kb).is_file())

            conn = open_index(kb)
            try:
                self.assertIn("proj-plan", fts_search_ids(conn, "季度规划评审风险"))
            finally:
                conn.close()

            # Deleting markdown removes row on next incremental sync.
            node_path.unlink()
            conn = open_index(kb)
            try:
                self.assertEqual({}, load_all_nodes(conn))
            finally:
                conn.close()

    def test_corrupt_index_db_is_automatically_rebuilt(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_kb(Path(temporary))
            (kb / "knowledge" / "projects" / "proj-a.md").write_text(
                "---\nid: proj-a\ntitle: 示例甲\ntype: project\nstatus: active\n---\n正文\n",
                encoding="utf-8",
            )
            db_path = index_db_path(kb)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            db_path.write_bytes(b"not a valid sqlite database")

            conn = open_index(kb)
            try:
                self.assertIn("proj-a", load_all_nodes(conn))
            finally:
                conn.close()

    def test_kb_write_lock_times_out_instead_of_deadlocking(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
            kb = self.make_kb(Path(temporary))
            with kb_write_lock(kb, timeout_seconds=1.0):
                with self.assertRaises(TimeoutError):
                    with kb_write_lock(kb, timeout_seconds=0.05):
                        pass


if __name__ == "__main__":
    unittest.main()
