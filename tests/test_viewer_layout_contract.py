from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ViewerLayoutContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.viewer = (ROOT / "viewer/index.html").read_text(encoding="utf-8")

    def test_settings_expose_four_domain_tabs(self):
        for tab in ("display", "global", "digest", "dreaming"):
            with self.subTest(tab=tab):
                self.assertIn(f'data-settings-tab="{tab}"', self.viewer)
        self.assertNotIn('data-settings-tab="system"', self.viewer)
        self.assertNotIn('data-settings-tab="legacy-report"', self.viewer)

    def test_dreaming_settings_link_to_debug_logs_and_auto_save(self):
        self.assertIn('href="/app/dreaming-debug.html?api_token=', self.viewer)
        self.assertIn("查看运行日志", self.viewer)
        self.assertNotIn('id="settings-system-save"', self.viewer)


if __name__ == "__main__":
    unittest.main()
