from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ViewerLayoutContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index_html = (ROOT / "viewer/index.html").read_text(encoding="utf-8")
        cls.modals_js = (ROOT / "viewer/js/modals.js").read_text(encoding="utf-8")
        cls.debug_html = (ROOT / "viewer/dreaming-debug.html").read_text(encoding="utf-8")
        cls.tokens_css = (ROOT / "viewer/tokens.css").read_text(encoding="utf-8")

    def test_app_shell_is_modular_and_shares_design_tokens(self):
        self.assertIn('/app/tokens.css', self.index_html)
        self.assertIn('/app/viewer.css', self.index_html)
        self.assertIn('type="module" src="/app/js/app.js', self.index_html)
        self.assertIn('/app/tokens.css', self.debug_html)
        self.assertIn('href="/app/index.html#dreaming"', self.debug_html)
        self.assertIn('--font-prose-custom', self.tokens_css)

    def test_settings_expose_four_domain_tabs_and_explicit_save_controls(self):
        for tab in ("display", "global", "digest", "dreaming"):
            with self.subTest(tab=tab):
                self.assertIn(f'data-settings-tab="{tab}"', self.modals_js)
        self.assertNotIn('data-settings-tab="system"', self.modals_js)
        self.assertNotIn('data-settings-tab="legacy-report"', self.modals_js)
        self.assertIn('id="settings-dreaming-enabled"', self.modals_js)
        self.assertIn('id="row-im-all-visible-ack"', self.modals_js)
        self.assertIn('id="settings-system-save"', self.modals_js)
        self.assertIn('id="settings-system-discard"', self.modals_js)
        self.assertIn("/app/dreaming-debug.html", self.modals_js)
        self.assertIn("查看运行日志", self.modals_js)


if __name__ == "__main__":
    unittest.main()
