// Controlled settings state machine with explicit Save / Discard action bar.
// Eliminates premature 250ms mid-keystroke PATCH requests during IME input or recipient resolution.

export function createSettingsController({
  state,
  D,
  getApiToken,
  renderSettings,
  updateSettingsStatus,
  confirmDialog = (msg) => globalThis.confirm(msg),
}) {
  async function settingsApi(method, body) {
    const token = typeof getApiToken === 'function' ? getApiToken() : (getApiToken || '');
    const options = {
      method,
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    };
    if (token) options.headers['X-Byteworker-Token'] = token;
    if (body !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch('/api/settings', options);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload.error) {
      const err = payload.error || {};
      throw new Error(
        (err.message || err.code || '设置接口请求失败。') +
        (err.trace_id ? ` 诊断编号 ${err.trace_id}` : '')
      );
    }
    return payload;
  }

  function inputValue(id) {
    return document.getElementById(id)?.value ?? '';
  }

  function inputChecked(id) {
    return !!document.getElementById(id)?.checked;
  }

  function numberValue(id, fallback) {
    const raw = inputValue(id).trim();
    if (!raw) return fallback;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function settingsTimezone() {
    const configured = state.appSettings?.dreaming?.timezone;
    if (configured) return configured;
    const hint = state.appSettings?.kb?.context?.timezone_hint;
    if (hint) {
      try {
        return new Intl.DateTimeFormat('zh-CN', { timeZone: hint }).resolvedOptions().timeZone;
      } catch { /* fallback to default */ }
    }
    return 'Asia/Shanghai';
  }

  function collectSettingsValues() {
    if (state.settingsTab === 'global') {
      return {
        viewer: {
          access_token_required: inputChecked('settings-viewer-token-required'),
        },
        dreaming: {
          timezone: inputValue('settings-dreaming-timezone'),
        },
      };
    }
    if (state.settingsTab === 'digest') {
      return {
        sources: Array.from(D.settingsPortal.querySelectorAll('[data-source-uid]')).map((row) => {
          const enabled = row.dataset.sourceEnabled === 'true';
          const cadence = row.querySelector('[data-source-cadence]')?.value || '';
          return {
            source_uid: row.dataset.sourceUid,
            routine: {
              enabled,
              cadence: enabled ? (cadence || 'daily') : '',
            },
          };
        }),
      };
    }
    if (state.settingsTab === 'dreaming') {
      const processKind = inputValue('settings-process-kind') || 'interval';
      const processSchedule = { kind: processKind };
      if (processKind === 'interval') {
        processSchedule.minutes = numberValue('settings-process-minutes', 120);
      } else if (processKind === 'daily_time') {
        processSchedule.time = inputValue('settings-process-time-daily') || '22:00';
      } else {
        processSchedule.days = numberValue('settings-process-days', 2);
        processSchedule.time = inputValue('settings-process-time-days') || '22:00';
      }
      return {
        dreaming: {
          enabled: inputChecked('settings-dreaming-enabled'),
          acknowledge_runtime: inputChecked('settings-dreaming-ack-runtime'),
          acknowledge_tour: inputChecked('settings-dreaming-ack-tour'),
          acknowledge_plan: inputChecked('settings-dreaming-ack-plan'),
          jobs: {
            process: {
              enabled: inputChecked('settings-process-enabled'),
              schedule: processSchedule,
            },
            morning: {
              enabled: inputChecked('settings-morning-enabled'),
              schedule: { time: inputValue('settings-morning-time') || '08:30' },
            },
            maintenance: {
              enabled: inputChecked('settings-maintenance-enabled'),
              schedule: { time: inputValue('settings-maintenance-time') || '03:30' },
            },
            recovery: {
              enabled: inputChecked('settings-recovery-enabled'),
              schedule: { minutes: numberValue('settings-recovery-minutes', 240) },
            },
          },
          im: {
            mode: inputValue('settings-im-mode') || 'off',
            persist_finding: inputChecked('settings-im-persist'),
            acknowledge_all_visible: inputChecked('settings-im-all-visible-ack'),
          },
          logging: {
            retention_days: numberValue('settings-log-retention', 30),
          },
          delivery: {
            lark_summary_enabled: inputChecked('settings-lark-enabled'),
            lark_recipient: inputValue('settings-lark-recipient').trim(),
          },
          harness_preferences: {
            wake_interval_minutes: numberValue('settings-harness-wake-minutes', 120),
            model: inputValue('settings-harness-model').trim(),
          },
        },
      };
    }
    return null;
  }

  const TRANSIENT_ACK_KEYS = new Set([
    'acknowledge_all_visible',
    'acknowledge_runtime',
    'acknowledge_tour',
    'acknowledge_plan',
  ]);

  function changedSettingsFields(before, after) {
    if (!after || typeof after !== 'object') return {};
    const changes = {};
    for (const [key, value] of Object.entries(after)) {
      if (TRANSIENT_ACK_KEYS.has(key)) continue;
      const previous = before ? before[key] : undefined;
      if (key === 'sources') {
        const routines = new Map((previous || []).map((row) => [row.source_uid, row.routine]));
        const rows = value.filter(
          (row) => JSON.stringify(row.routine) !== JSON.stringify(routines.get(row.source_uid))
        );
        if (rows.length) changes[key] = rows;
      } else if (key === 'schedule') {
        if (JSON.stringify(value) !== JSON.stringify(previous)) changes[key] = value;
      } else if (value && typeof value === 'object' && !Array.isArray(value)) {
        const fields = changedSettingsFields(previous || {}, value);
        if (Object.keys(fields).length) changes[key] = fields;
      } else if (value !== previous) {
        changes[key] = value;
      }
    }
    return changes;
  }

  function collectSettingsPatch(values) {
    const patch = changedSettingsFields(state.appSettingsBaseline || {}, values);
    if (
      patch.dreaming?.im &&
      values?.dreaming?.im?.mode === 'all_visible' &&
      values.dreaming.im.acknowledge_all_visible
    ) {
      patch.dreaming.im.acknowledge_all_visible = true;
    }
    if (patch.dreaming?.enabled === true && values?.dreaming) {
      if (values.dreaming.acknowledge_runtime) patch.dreaming.acknowledge_runtime = true;
      if (values.dreaming.acknowledge_tour) patch.dreaming.acknowledge_tour = true;
      if (values.dreaming.acknowledge_plan) patch.dreaming.acknowledge_plan = true;
    }
    if (patch.dreaming && state.settingsTab === 'dreaming' && !state.appSettings?.dreaming?.timezone) {
      patch.dreaming.timezone = settingsTimezone();
    }
    return patch;
  }

  function markSettingsDirty() {
    if (!state.settingsOpen || state.settingsTab === 'display' || !state.appSettings) return;
    const current = collectSettingsValues();
    if (!current) return;
    const patch = collectSettingsPatch(current);
    state.appSettingsDirty = Object.keys(patch).length > 0;
    state.appSettingsPending = state.appSettingsDirty ? current : null;
    if (state.appSettingsDirty) {
      state.appSettingsSavedTab = '';
      state.appSettingsError = '';
    }
    updateSettingsStatus();
  }

  async function saveSystemSettings() {
    if (state.appSettingsSavePromise) return state.appSettingsSavePromise;
    if (!state.settingsOpen || state.settingsTab === 'display') return true;
    const values = state.appSettingsPending || collectSettingsValues();
    if (!values) return true;
    const patch = collectSettingsPatch(values);
    if (!Object.keys(patch).length) {
      state.appSettingsDirty = false;
      state.appSettingsPending = null;
      updateSettingsStatus();
      return true;
    }
    state.appSettingsSavePromise = (async () => {
      state.appSettingsSaving = true;
      state.appSettingsError = '';
      updateSettingsStatus();
      try {
        state.appSettings = await settingsApi('PATCH', patch);
        state.appSettingsDirty = false;
        state.appSettingsPending = null;
        state.appSettingsSavedTab = state.settingsTab;
        renderSettings(true);
        return true;
      } catch (e) {
        state.appSettingsError = e.message || String(e);
        updateSettingsStatus();
        return false;
      } finally {
        state.appSettingsSaving = false;
        updateSettingsStatus();
      }
    })().finally(() => {
      state.appSettingsSavePromise = null;
    });
    return state.appSettingsSavePromise;
  }

  function discardSystemSettings() {
    state.appSettingsPending = null;
    state.appSettingsDirty = false;
    state.appSettingsError = '';
    renderSettings(true);
  }

  async function guardLeaveTab() {
    if (state.appSettingsSavePromise) {
      await state.appSettingsSavePromise;
    }
    if (!state.appSettingsDirty) return true;
    const reason = state.appSettingsError
      ? `上次保存失败：${state.appSettingsError}\n是否放弃尚未保存的设置修改并继续？`
      : '当前标签页有尚未保存的系统设置修改，是否放弃修改并离开？';
    if (!confirmDialog(reason)) return false;
    state.appSettingsPending = null;
    state.appSettingsDirty = false;
    state.appSettingsError = '';
    return true;
  }

  async function loadSystemSettings() {
    if (!state.settingsOpen || state.settingsTab === 'display') return;
    if (!(await guardLeaveTab())) return;
    state.appSettingsLoading = true;
    state.appSettingsError = '';
    state.appSettingsSavedTab = '';
    renderSettings(true);
    try {
      state.appSettings = await settingsApi('GET');
      state.appSettingsDirty = false;
      state.appSettingsPending = null;
    } catch (e) {
      state.appSettingsError = e.message || String(e);
    } finally {
      state.appSettingsLoading = false;
      renderSettings(true);
    }
  }

  async function setSettingsTab(tab) {
    if (tab === state.settingsTab) return;
    if (!(await guardLeaveTab())) return;
    state.settingsTab = tab;
    state.appSettingsSavedTab = '';
    renderSettings();
    if (tab !== 'display' && !state.appSettings && !state.appSettingsLoading) {
      loadSystemSettings();
    }
  }

  async function closeSettings() {
    if (!(await guardLeaveTab())) return;
    state.settingsOpen = false;
    D.settingsPortal.innerHTML = '';
    if (D.app) D.app.inert = false;
    if (D.palettePortal) D.palettePortal.inert = false;
    D.btnSettings?.focus?.();
  }

  return {
    closeSettings,
    loadSystemSettings,
    setSettingsTab,
    markSettingsDirty,
    saveSystemSettings,
    discardSystemSettings,
    collectSettingsValues,
    settingsTimezone,
    guardLeaveTab,
  };
}
