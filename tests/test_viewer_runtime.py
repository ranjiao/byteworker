import json
from pathlib import Path
import shutil
import subprocess
import unittest
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]


class ViewerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("node") is None:
            raise RuntimeError("node is required for viewer runtime tests")

    def run_esm(self, script: str):
        return subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def test_all_es_modules_pass_syntax_check(self):
        modules = [
            ROOT / "viewer/settings-save.js",
            *sorted((ROOT / "viewer/js").glob("*.js")),
        ]
        self.assertGreaterEqual(len(modules), 7)
        for mod in modules:
            with self.subTest(module=mod.name):
                completed = subprocess.run(
                    ["node", "--check", str(mod)],
                    cwd=ROOT,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(0, completed.returncode, completed.stderr)

    def test_archive_links_use_the_current_session_only_for_local_kb_files(self):
        constants_url = "file://" + quote(str(ROOT / "viewer/js/constants.js"))
        completed = self.run_esm(
            f"""
            import assert from 'node:assert/strict';
            import {{ kbArchiveHref }} from {json.dumps(constants_url)};
            const origin = 'http://localhost:8765/app/index.html?launch=example';
            const token = 'example session';
            for (const prefix of ['../raw_data/', 'raw_data/', 'kb/raw_data/', '../kb/raw_data/',
                                  '/kb/raw_data/', 'http://localhost:8765/kb/raw_data/']) {{
              const target = new URL(kbArchiveHref(prefix + 'sample.md?lang=zh&api_token=old#section', origin, token));
              assert.equal(target.pathname, '/kb/raw_data/sample.md');
              assert.equal(target.origin, 'http://localhost:8765');
              assert.deepEqual(target.searchParams.getAll('api_token'), [token]);
              assert.equal(target.searchParams.get('lang'), 'zh');
              assert.equal(target.hash, '#section');
            }}
            for (const href of ['https://example.org/kb/raw_data/a.md', '//example.org/kb/a.md',
                                'http://localhost:8766/kb/a.md', '/app/index.html', '#section']) {{
              assert.equal(kbArchiveHref(href, origin, token), '');
            }}
            assert.equal(kbArchiveHref('../raw_data/sample.md', origin, ''), 'http://localhost:8765/kb/raw_data/sample.md');
            """
        )
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_session_token_is_stored_and_scrubbed_from_address_bar(self):
        api_url = "file://" + quote(str(ROOT / "viewer/js/api.js"))
        completed = self.run_esm(
            f"""
            import assert from 'node:assert/strict';
            const storage = new Map();
            let replacedUrl = '';
            globalThis.location = {{
              host: 'localhost:8765',
              pathname: '/app/index.html',
              search: '?launch=abc&api_token=secret-123',
              hash: '#node/project-demo',
            }};
            globalThis.sessionStorage = {{
              getItem: (k) => storage.get(k) || null,
              setItem: (k, v) => storage.set(k, v),
            }};
            globalThis.history = {{
              replaceState: (_state, _title, url) => {{ replacedUrl = url; }},
            }};
            const {{ initSessionToken, getApiToken }} = await import({json.dumps(api_url)});
            const tok = initSessionToken();
            assert.equal(tok, 'secret-123');
            assert.equal(getApiToken(), 'secret-123');
            assert.equal(replacedUrl, '/app/index.html?launch=abc#node/project-demo');
            assert.ok(!replacedUrl.includes('secret-123'));
            """
        )
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_structured_doc_extracts_evidence_hides_empty_slots_and_renders_dossiers(self):
        vendor_path = str(ROOT / "viewer/vendor/markdown-it.min.js")
        doc_url = "file://" + quote(str(ROOT / "viewer/js/structured-doc.js"))
        constants_url = "file://" + quote(str(ROOT / "viewer/js/constants.js"))
        completed = self.run_esm(
            f"""
            import assert from 'node:assert/strict';
            import fs from 'node:fs';
            import vm from 'node:vm';
            vm.runInThisContext(fs.readFileSync({json.dumps(vendor_path)}, 'utf8'));

            const {{ nodeDir, TYPE_ORDER, TYPE_LABEL, TYPE_HELP, ID_RE }} = await import({json.dumps(constants_url)});
            const {{
              parseDocumentEvidence,
              parseStructuredSections,
              renderEntityDossierHeader,
              renderStructuredBody,
            }} = await import({json.dumps(doc_url)});

            assert.equal(nodeDir('thinking-example-shapes'), 'thinkings');
            assert.ok(TYPE_ORDER.includes('thinking'));
            assert.equal(TYPE_LABEL.thinking, '思考');
            assert.match(TYPE_HELP.thinking, /自然语言认知/);
            assert.deepEqual('关联 thinking-example-shapes'.match(ID_RE), ['thinking-example-shapes']);

            const sampleBody = [
              '# 试点决策',
              '',
              '> **TL;DR:** 批准东店首期试点 [E1]',
              '',
              '## 决定了什么',
              '- 批准东店上线预约功能 [E1]',
              '',
              '## 影响范围',
              '<!-- 空白章节应默认隐藏 -->',
              '',
              '## 证据',
              '| 编号 | raw_id | 定位 | 原文时间 | 收录时间 | 置信度 |',
              '|---|---|---|---|---|---|',
              '| **[E1]** | `raw-2026-04-08-review` | block_12 | 2026-04-08 | 2026-04-09 | 高 |',
              '',
              '[E1]: <https://example.invalid/doc#block_12>',
            ].join('\\n');

            const raws = {{
              'raw-2026-04-08-review': {{
                raw_id: 'raw-2026-04-08-review',
                title: '预约试点评审纪要',
                path: 'raw_data/2026-04-08-review.md',
              }},
            }};
            const evMap = parseDocumentEvidence(sampleBody, raws);
            assert.equal(evMap.get('E1').sourceLabel, '预约试点评审纪要');
            assert.equal(evMap.get('E1').locator, 'block_12');
            assert.equal(evMap.get('E1').url, 'https://example.invalid/doc#block_12');

            const rendered = renderStructuredBody(sampleBody, {{ byId: {{}}, showEmptySlots: false }});
            assert.equal(rendered.hiddenEmptyCount, 1);
            assert.ok(!rendered.html.includes('空白章节应默认隐藏'));
            assert.ok(rendered.html.includes('sx-evidence'));

            const decisionNode = {{
              id: 'decision-old',
              type: 'decision',
              superseded_by: 'decision-new',
              supersedes: [],
            }};
            const byId = {{
              'decision-new': {{ id: 'decision-new', title: '二期全量决策', type: 'decision' }},
            }};
            const dossier = renderEntityDossierHeader(
              decisionNode,
              {{ superseded_by: 'decision-new' }},
              parseStructuredSections(sampleBody).sections,
              {{ byId }}
            );
            assert.ok(dossier.includes('此决策已被取代'));
            assert.ok(dossier.includes('二期全量决策'));
            """
        )
        self.assertEqual(0, completed.returncode, completed.stderr)

    def test_viewer_boots_against_api_index_and_empty_workbench(self):
        vendor_path = str(ROOT / "viewer/vendor/markdown-it.min.js")
        app_url = "file://" + quote(str(ROOT / "viewer/js/app.js"))
        completed = self.run_esm(
            f"""
            import assert from 'node:assert/strict';
            import fs from 'node:fs';
            import vm from 'node:vm';
            vm.runInThisContext(fs.readFileSync({json.dumps(vendor_path)}, 'utf8'));

            globalThis.__BYTEWORKER_SKIP_AUTOBOOT = true;

            const elements = new Map();
            function element(id = '') {{
              const target = {{
                id,
                dataset: {{}},
                style: {{ setProperty() {{}} }},
                classList: {{ add() {{}}, remove() {{}}, toggle() {{}}, contains() {{ return false; }} }},
                addEventListener() {{}},
                removeEventListener() {{}},
                querySelectorAll() {{ return []; }},
                querySelector() {{ return null; }},
                appendChild() {{}},
                remove() {{}},
                setAttribute() {{}},
                getAttribute() {{ return null; }},
                focus() {{}},
                select() {{}},
                scrollIntoView() {{}},
                closest() {{ return null; }},
                getBoundingClientRect() {{ return {{ left: 0, top: 0, bottom: 20, width: 256, height: 20 }}; }},
                innerHTML: '',
                textContent: '',
                hidden: false,
                disabled: false,
                value: '',
              }};
              return new Proxy(target, {{
                get(obj, key) {{ return key in obj ? obj[key] : () => undefined; }},
                set(obj, key, val) {{ obj[key] = val; return true; }},
              }});
            }}
            const getElement = (id) => {{
              if (!elements.has(id)) elements.set(id, element(id));
              return elements.get(id);
            }};

            globalThis.document = {{
              documentElement: element('html'),
              body: element('body'),
              getElementById: getElement,
              querySelectorAll: () => [],
              querySelector: () => null,
              addEventListener: () => {{}},
              createElement: element,
            }};
            globalThis.window = {{
              addEventListener: () => {{}},
              matchMedia: () => ({{ matches: false, addEventListener() {{}} }}),
              innerWidth: 1280,
              innerHeight: 800,
            }};
            globalThis.location = {{
              host: 'localhost:8765',
              pathname: '/app/index.html',
              search: '?launch=test',
              hash: '',
              href: 'http://localhost:8765/app/index.html?launch=test',
            }};
            globalThis.localStorage = {{ getItem: () => null, setItem: () => {{}} }};
            globalThis.sessionStorage = {{ getItem: () => null, setItem: () => {{}} }};
            globalThis.history = {{ replaceState: () => {{}}, back: () => {{}}, forward: () => {{}} }};
            globalThis.fetch = async (url) => {{
              if (url.startsWith('/api/index')) {{
                return {{
                  ok: true,
                  status: 200,
                  json: async () => ({{
                    schema_version: 'byteworker-viewer-index/v1',
                    count: 0,
                    nodes: [],
                    raws: {{}},
                    reports: {{ daily: [], weekly: [], dreaming: [] }},
                  }}),
                }};
              }}
              if (url.startsWith('/api/dashboard')) {{
                return {{
                  ok: true,
                  status: 200,
                  json: async () => ({{
                    schema_version: 'byteworker-dashboard-view/v1',
                    editable: true,
                    watches: [],
                    reminders: [],
                    operations: [],
                    citations: [],
                    markdown: '# 工作看板\\n',
                  }}),
                }};
              }}
              return {{
                ok: true,
                status: 200,
                json: async () => ({{
                  schema_version: 'byteworker-health/v1',
                  error_count: 0,
                  errors: [],
                  warning_count: 0,
                  warnings: [],
                  pending_findings: 0,
                }}),
              }};
            }};

            const {{ boot, parseHashRoute }} = await import({json.dumps(app_url)});
            await boot();
            await new Promise((r) => setTimeout(r, 10));

            assert.deepEqual(parseHashRoute('#node/project-alpha'), {{ view: 'node', id: 'project-alpha' }});
            assert.deepEqual(parseHashRoute('#project-alpha'), {{ view: 'node', id: 'project-alpha' }});
            assert.deepEqual(parseHashRoute('#catalog'), {{ view: 'catalog' }});

            const homeHTML = getElement('reader-body').innerHTML;
            assert.ok(homeHTML.includes('开始使用知识库'));
            assert.ok(homeHTML.includes('本地 Markdown'));
            assert.equal(getElement('scan-status').textContent, '0 个节点 · 索引就绪');
            assert.equal(globalThis.document.documentElement.dataset.theme, 'light');
            """
        )
        self.assertEqual(0, completed.returncode, completed.stderr)


if __name__ == "__main__":
    unittest.main()
