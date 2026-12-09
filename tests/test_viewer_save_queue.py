import json
from pathlib import Path
import shutil
import subprocess
import unittest
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
SAVE_MODULE_URL = "file://" + quote(str(ROOT / "viewer/settings-save.js"))


@unittest.skipUnless(shutil.which("node"), "node required")
class ViewerSaveQueueTests(unittest.TestCase):
    def test_explicit_dirty_tracking_save_discard_and_navigation_guard(self):
        script = f"""
import assert from 'node:assert/strict';
import {{ createSettingsController }} from {json.dumps(SAVE_MODULE_URL)};

const state = {{
  settingsOpen: true,
  settingsTab: 'dreaming',
  appSettings: {{
    viewer: {{ access_token_required: true }},
    dreaming: {{
      enabled: false,
      timezone: 'Asia/Shanghai',
      jobs: {{
        process: {{ enabled: false, schedule: {{ kind: 'interval', minutes: 120 }} }},
        morning: {{ enabled: false, schedule: {{ time: '08:30' }} }},
        maintenance: {{ enabled: false, schedule: {{ time: '03:30' }} }},
        recovery: {{ enabled: false, schedule: {{ minutes: 240 }} }},
      }},
      im: {{ mode: 'off', persist_finding: false }},
      logging: {{ retention_days: 30 }},
      delivery: {{ lark_summary_enabled: false, lark_recipient: '' }},
      harness_preferences: {{ wake_interval_minutes: 120, model: '' }},
    }},
  }},
  appSettingsDirty: false,
  appSettingsSaving: false,
  appSettingsError: '',
  appSettingsSavedTab: '',
  appSettingsPending: null,
  appSettingsBaseline: null,
  appSettingsSavePromise: null,
}};

const fields = {{
  'settings-dreaming-enabled': {{ checked: false }},
  'settings-dreaming-ack-runtime': {{ checked: false }},
  'settings-dreaming-ack-tour': {{ checked: false }},
  'settings-dreaming-ack-plan': {{ checked: false }},
  'settings-process-enabled': {{ checked: false }},
  'settings-process-kind': {{ value: 'interval' }},
  'settings-process-minutes': {{ value: '120' }},
  'settings-morning-enabled': {{ checked: false }},
  'settings-morning-time': {{ value: '08:30' }},
  'settings-maintenance-enabled': {{ checked: false }},
  'settings-maintenance-time': {{ value: '03:30' }},
  'settings-recovery-enabled': {{ checked: false }},
  'settings-recovery-minutes': {{ value: '240' }},
  'settings-im-mode': {{ value: 'off' }},
  'settings-im-persist': {{ checked: false }},
  'settings-im-all-visible-ack': {{ checked: false }},
  'settings-log-retention': {{ value: '30' }},
  'settings-lark-enabled': {{ checked: false }},
  'settings-lark-recipient': {{ value: '' }},
  'settings-harness-wake-minutes': {{ value: '120' }},
  'settings-harness-model': {{ value: '' }},
  'settings-viewer-token-required': {{ checked: true }},
  'settings-dreaming-timezone': {{ value: 'Asia/Shanghai' }},
}};

globalThis.document = {{
  getElementById: (id) => fields[id] || null,
}};

const requests = [];
let shouldFail = false;
globalThis.fetch = async (url, options) => {{
  const body = options.body ? JSON.parse(options.body) : null;
  requests.push({{ url, method: options.method, headers: options.headers, body }});
  if (shouldFail) {{
    return {{
      ok: false,
      status: 400,
      json: async () => ({{ error: {{ message: '找不到飞书接收人', trace_id: 'BW-1' }} }}),
    }};
  }}
  return {{
    ok: true,
    status: 200,
    json: async () => state.appSettings,
  }};
}};

let renders = 0;
let statusUpdates = 0;
let confirmAnswer = false;
const prompts = [];
const D = {{
  settingsPortal: {{ innerHTML: 'open', querySelectorAll: () => [] }},
  app: {{ inert: true }},
  palettePortal: {{ inert: false }},
  btnSettings: {{ focused: false, focus() {{ this.focused = true; }} }},
}};

const ctrl = createSettingsController({{
  state,
  D,
  getApiToken: () => 'secret-token',
  renderSettings: () => {{
    renders++;
    state.appSettingsBaseline = ctrl.collectSettingsValues();
  }},
  updateSettingsStatus: () => {{ statusUpdates++; }},
  confirmDialog: (msg) => {{ prompts.push(msg); return confirmAnswer; }},
}});

state.appSettingsBaseline = ctrl.collectSettingsValues();

// 1. Typing intermediate recipient characters marks dirty WITHOUT firing premature network PATCH!
fields['settings-lark-recipient'].value = 'zh';
ctrl.markSettingsDirty();
assert.equal(state.appSettingsDirty, true);
assert.equal(requests.length, 0);

// 2. Attempting to switch tab while dirty blocks navigation if user cancels confirmation
confirmAnswer = false;
await ctrl.setSettingsTab('global');
assert.equal(state.settingsTab, 'dreaming');
assert.equal(prompts.length, 1);

// 3. Explicit save sends minimal PATCH with X-Byteworker-Token and conditional acknowledgements
fields['settings-lark-recipient'].value = 'zhangsan';
fields['settings-im-mode'].value = 'all_visible';
fields['settings-im-all-visible-ack'].checked = true;
fields['settings-dreaming-enabled'].checked = true;
fields['settings-dreaming-ack-runtime'].checked = true;
fields['settings-dreaming-ack-tour'].checked = true;
fields['settings-dreaming-ack-plan'].checked = true;
ctrl.markSettingsDirty();

shouldFail = true;
const okFail = await ctrl.saveSystemSettings();
assert.equal(okFail, false);
assert.equal(state.appSettingsDirty, true);
assert.match(state.appSettingsError, /找不到飞书接收人.*BW-1/);

shouldFail = false;
const okSuccess = await ctrl.saveSystemSettings();
assert.equal(okSuccess, true);
assert.equal(state.appSettingsDirty, false);
assert.equal(state.appSettingsSavedTab, 'dreaming');
assert.equal(requests.at(-1).headers['X-Byteworker-Token'], 'secret-token');
assert.deepEqual(requests.at(-1).body, {{
  dreaming: {{
    enabled: true,
    acknowledge_runtime: true,
    acknowledge_tour: true,
    acknowledge_plan: true,
    im: {{ mode: 'all_visible', acknowledge_all_visible: true }},
    delivery: {{ lark_recipient: 'zhangsan' }},
  }},
}});

// 4. Discard clears dirty state cleanly
fields['settings-log-retention'].value = '45';
ctrl.markSettingsDirty();
assert.equal(state.appSettingsDirty, true);
ctrl.discardSystemSettings();
assert.equal(state.appSettingsDirty, false);

// 5. Close modal restores focus
await ctrl.closeSettings();
assert.equal(state.settingsOpen, false);
assert.equal(D.btnSettings.focused, true);
"""
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, result.returncode, result.stderr)


if __name__ == "__main__":
    unittest.main()
