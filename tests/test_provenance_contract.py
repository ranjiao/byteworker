from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ProvenanceContractTests(unittest.TestCase):
    def test_skill_routes_digest_to_provenance_rules(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/provenance.md", skill)
        self.assertIn("primary_source", skill)
        self.assertIn("[E1]", skill)

    def test_viewer_exposes_primary_and_fact_sources(self):
        viewer_sources = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (
                ROOT / "viewer/index.html",
                *sorted((ROOT / "viewer/js").glob("*.js")),
            )
        )
        self.assertIn("resolveNodePrimarySource", viewer_sources)
        self.assertIn("打开主要来源", viewer_sources)
        self.assertIn("parseDocumentEvidence", viewer_sources)
        self.assertIn("openCitationPopover", viewer_sources)
        self.assertIn("查看库内归档", viewer_sources)

    def test_chat_pull_preserves_message_locators(self):
        script = (ROOT / "bin/pull-chat.sh").read_text(encoding="utf-8")
        self.assertIn("--locators-out", script)
        self.assertIn("chat:message:", script)
        self.assertIn("message_id", script)


if __name__ == "__main__":
    unittest.main()
