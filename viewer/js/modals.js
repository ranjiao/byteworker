// Interactive Modals:
// 1. FTS5 Full-Text Command Palette (⌘K): instant actions + SQLite FTS5 body/tag/title search with highlighted snippets
// 2. Explicit-Save System Settings Modal (⌘,): Display preferences + Global + Digest + Dreaming (with master switch & conditional all_visible ack)
// 3. Clean Keyboard Shortcut Cheatsheet (?)

import {
  esc,
  icon,
  typeIcon,
  TYPE_LABEL,
  THEME_OPTIONS,
  FONT_OPTIONS,
  DENSITY_OPTIONS,
  WIDTH_OPTIONS,
  TIMEZONE_OPTIONS,
} from './constants.js';
import { searchKb, withTokenHref } from './api.js';

const FIELD_LABELS = {
  id: 'ID',
  title: '标题',
  tags: '#标签',
  tldr: '摘要',
  body: '正文全文',
};

function highlightSnippet(text, query) {
  const safe = esc(text || '');
  const q = String(query || '').trim();
  if (!q) return safe;
  const parts = q.split(/\s+/).filter((p) => p.length >= 2).slice(0, 4);
  if (!parts.length) return safe;
  const pattern = parts.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  try {
    return safe.replace(new RegExp(`(${pattern})`, 'gi'), '<mark>$1</mark>');
  } catch {
    return safe;
  }
}

export function createPaletteController({ state, D, primaryKeyHint, onNavigate, onAction }) {
  let searchTimer = null;
  let searchSeq = 0;

  const QUICK_COMMANDS = [
    { id: 'cmd-dash', title: '打开工作台与长期看板', sub: '查看长期关注、看板提醒与今日进展', icon: 'dashboard', run: () => onNavigate('#dashboard') },
    { id: 'cmd-cat', title: '浏览全库多维实体目录', sub: '按类型、状态、标签与双链度筛选全部节点', icon: 'catalog', run: () => onNavigate('#catalog') },
    { id: 'cmd-rep', title: '打开报告与智能简报中心', sub: '查阅日报、周报与 Dreaming HTML 报告', icon: 'reports', run: () => onNavigate('#reports') },
    { id: 'cmd-health', title: '打开知识库健康与治理中心', sub: '执行 doctor 只读体检与陈旧节点核查', icon: 'health', run: () => onNavigate('#health') },
    { id: 'cmd-drm', title: '查看 Dreaming 运行与调度观测', sub: '排查宿主唤醒记录、运行阶段耗时与产出', icon: 'dreaming', run: () => onNavigate('#dreaming') },
    { id: 'cmd-theme', title: '切换界面深浅色主题', sub: '在纸感浅色 / 深石板色 / 跟随系统之间切换', icon: 'sun', run: () => onAction('cycleTheme') },
    { id: 'cmd-settings', title: '打开系统与显示设置', sub: '配置阅读排版、定期 Digest 来源与 Dreaming', icon: 'gear', run: () => onAction('openSettings') },
  ];

  function localCandidates(q) {
    if (!q) {
      return {
        commands: QUICK_COMMANDS.slice(0, 5),
        nodes: state.nodes.slice(0, 10).map((n) => ({
          id: n.id,
          title: n.title,
          type: n.type,
          tldr: n.tldr,
          matched_fields: [],
          snippet: '',
        })),
      };
    }
    const low = q.toLowerCase();
    const commands = QUICK_COMMANDS.filter((c) => (c.title + ' ' + c.sub).toLowerCase().includes(low));
    const nodes = state.nodes
      .filter((n) => `${n.id} ${n.title} ${n.tldr || ''} ${(n.tags || []).join(' ')}`.toLowerCase().includes(low))
      .slice(0, 15)
      .map((n) => ({
        id: n.id,
        title: n.title,
        type: n.type,
        tldr: n.tldr,
        matched_fields: (n.tags || []).some((t) => t.toLowerCase().includes(low)) ? ['tags'] : ['title'],
        snippet: '',
      }));
    return { commands, nodes };
  }

  function combinedItems() {
    const q = state.paletteQ.trim();
    const local = localCandidates(q);
    const nodes = q && state.paletteRemoteResults !== null ? state.paletteRemoteResults : local.nodes;
    const items = [
      ...local.commands.map((c) => ({ kind: 'cmd', ...c })),
      ...nodes.map((n) => ({ kind: 'node', ...n })),
    ];
    return { items, cmdCount: local.commands.length, nodeCount: nodes.length };
  }

  function triggerRemoteSearch(q) {
    clearTimeout(searchTimer);
    if (!q) {
      state.paletteRemoteResults = null;
      state.paletteLoading = false;
      return;
    }
    const seq = ++searchSeq;
    state.paletteLoading = true;
    searchTimer = setTimeout(async () => {
      try {
        const res = await searchKb(q, 25);
        if (seq !== searchSeq || !state.paletteOpen) return;
        state.paletteRemoteResults = res.results || [];
      } catch {
        if (seq !== searchSeq) return;
        state.paletteRemoteResults = null;
      } finally {
        if (seq === searchSeq) {
          state.paletteLoading = false;
          if (state.paletteOpen) updateResultsDOM();
        }
      }
    }, 110);
  }

  function executeItem(item) {
    if (!item) return;
    closePalette();
    if (item.kind === 'cmd') item.run();
    else onNavigate(`#node/${encodeURIComponent(item.id)}`);
  }

  function updateResultsDOM() {
    const container = document.getElementById('palette-results');
    if (!container) return;
    const { items, cmdCount, nodeCount } = combinedItems();
    state.paletteSel = Math.min(state.paletteSel, Math.max(0, items.length - 1));

    if (!items.length) {
      container.innerHTML = `<div class="empty-state">${state.paletteLoading ? '正在全文检索…' : '未找到匹配的节点、标签或正文内容'}</div>`;
      return;
    }

    let html = '';
    let idx = 0;
    if (cmdCount > 0) {
      html += `<div class="palette-sec-label">快捷动作</div>`;
      for (let i = 0; i < cmdCount; i++, idx++) {
        const item = items[idx];
        html += `<button type="button" class="palette-row ${idx === state.paletteSel ? 'on' : ''}" data-pidx="${idx}">
          <span class="palette-ico">${icon(item.icon, 14)}</span>
          <div class="palette-text">
            <div class="palette-title">${esc(item.title)}</div>
            <div class="palette-sub">${esc(item.sub)}</div>
          </div>
        </button>`;
      }
    }
    if (nodeCount > 0) {
      html += `<div class="palette-sec-label">${state.paletteQ.trim() ? `全文检索命中 (${nodeCount})` : '近期知识节点'}</div>`;
      for (let i = 0; i < nodeCount; i++, idx++) {
        const item = items[idx];
        const badges = (item.matched_fields || [])
          .slice(0, 3)
          .map((f) => `<span class="palette-match-tag">${esc(FIELD_LABELS[f] || f)}</span>`)
          .join('');
        const subText = item.snippet || item.tldr || item.id;
        html += `<button type="button" class="palette-row ${idx === state.paletteSel ? 'on' : ''}" data-pidx="${idx}">
          <span class="palette-ico">${typeIcon(item.type, 14)}</span>
          <div class="palette-text">
            <div class="palette-title-line">
              <span class="palette-title">${highlightSnippet(item.title, state.paletteQ)}</span>
              <span class="palette-match-tag">${esc(TYPE_LABEL[item.type] || item.type)}</span>
              ${badges}
            </div>
            <div class="palette-sub">${highlightSnippet(subText, state.paletteQ)}</div>
          </div>
        </button>`;
      }
    }

    container.innerHTML = html;
    container.querySelectorAll('[data-pidx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const { items: current } = combinedItems();
        executeItem(current[Number(btn.dataset.pidx)]);
      });
    });
    container.querySelector('.palette-row.on')?.scrollIntoView({ block: 'nearest' });
  }

  function openPalette() {
    state.paletteOpen = true;
    state.paletteQ = '';
    state.paletteSel = 0;
    state.paletteRemoteResults = null;
    state.paletteComposing = false;

    D.palettePortal.innerHTML = `<div class="palette-bg" id="palette-bg">
      <div class="palette" role="dialog" aria-modal="true" aria-label="全文检索与命令面板">
        <div class="palette-input">
          ${icon('search', 16)}
          <input id="palette-input" placeholder="全文搜索节点标题 / 正文 / #标签 / ID，或输入快捷命令…" autocomplete="off">
          <span class="kbd">ESC</span>
        </div>
        <div class="palette-results" id="palette-results"></div>
        <div class="palette-foot">
          <span><span class="kbd">↑</span> <span class="kbd">↓</span> 选择</span>
          <span><span class="kbd">↵</span> 执行 / 跳转</span>
          <span>支持中文正文 FTS5 分词检索</span>
          <span style="margin-left:auto"><span class="kbd">${esc(primaryKeyHint)}K</span></span>
        </div>
      </div>
    </div>`;

    updateResultsDOM();
    const bg = document.getElementById('palette-bg');
    const input = document.getElementById('palette-input');
    bg.addEventListener('mousedown', (e) => { if (e.target === bg) closePalette(); });
    input.addEventListener('compositionstart', () => { state.paletteComposing = true; });
    input.addEventListener('compositionend', (e) => {
      state.paletteComposing = false;
      state.paletteQ = e.target.value;
      state.paletteSel = 0;
      updateResultsDOM();
      triggerRemoteSearch(state.paletteQ.trim());
    });
    input.addEventListener('input', (e) => {
      if (state.paletteComposing || e.isComposing) return;
      state.paletteQ = e.target.value;
      state.paletteSel = 0;
      updateResultsDOM();
      triggerRemoteSearch(state.paletteQ.trim());
    });
    input.addEventListener('keydown', (e) => {
      if (state.paletteComposing || e.isComposing) return;
      const { items } = combinedItems();
      if (e.key === 'Escape') { e.preventDefault(); closePalette(); }
      else if (e.key === 'ArrowDown') {
        e.preventDefault();
        state.paletteSel = Math.min(state.paletteSel + 1, Math.max(0, items.length - 1));
        updateResultsDOM();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        state.paletteSel = Math.max(state.paletteSel - 1, 0);
        updateResultsDOM();
      } else if (e.key === 'Enter' && items[state.paletteSel]) {
        e.preventDefault();
        executeItem(items[state.paletteSel]);
      }
    });
    setTimeout(() => input?.focus(), 20);
  }

  function closePalette() {
    clearTimeout(searchTimer);
    state.paletteOpen = false;
    state.paletteComposing = false;
    D.palettePortal.innerHTML = '';
  }

  return { openPalette, closePalette };
}

// ---- Settings Modal Renderer ------------------------------------
export function renderSettingsModal({ state, D, settingsCtrl, setDisplaySetting, primaryKeyHint }) {
  if (!state.settingsOpen) {
    D.settingsPortal.innerHTML = '';
    return;
  }

  const timezoneOptions = (selected) => {
    const current = selected || 'Asia/Shanghai';
    const values = TIMEZONE_OPTIONS.includes(current) ? TIMEZONE_OPTIONS : [current, ...TIMEZONE_OPTIONS];
    return values.map((v) => `<option value="${esc(v)}" ${v === current ? 'selected' : ''}>${esc(v)}</option>`).join('');
  };

  const renderPending = () => {
    if (state.appSettingsLoading && !state.appSettings) {
      return `<div class="empty-state">正在读取系统配置…</div>`;
    }
    if (!state.appSettings) {
      return `<div class="err">${esc(state.appSettingsError || '尚未读取配置。')}</div>`;
    }
    return '';
  };

  const renderDisplayTab = () => {
    const s = state.settings;
    const seg = (key, opts) => `<div class="settings-seg" role="radiogroup">${opts.map((o) =>
      `<button type="button" role="radio" aria-checked="${s[key] === o.v}" class="${s[key] === o.v ? 'on' : ''}" data-set="${key}" data-val="${o.v}">${o.icon ? icon(o.icon, 12) : ''}<span>${esc(o.l)}</span></button>`
    ).join('')}</div>`;
    return `
      <div class="settings-group"><div class="settings-label">界面主题</div>${seg('theme', THEME_OPTIONS)}</div>
      <div class="settings-group"><div class="settings-label">正文字体</div>${seg('font', FONT_OPTIONS)}</div>
      <div class="settings-group"><div class="settings-label">排版密度</div>${seg('density', DENSITY_OPTIONS)}</div>
      <div class="settings-group"><div class="settings-label">阅读行宽</div>${seg('width', WIDTH_OPTIONS)}</div>
      <section class="settings-section">
        <h3 class="settings-section-h">${icon('book', 13)}<span>阅读正文排版预览（字体仅作用于正文，不影响界面控件）</span></h3>
        <div class="settings-preview">
          <div class="reader-inner prose-scope">
            <div class="reader-title" style="font-size:19px;margin-bottom:8px">预约试点方案评审结论</div>
            <div class="sx-doc">
              <p>评审批准首期在东店上线小范围试用 <span class="evidence-ref">[E1]</span>，重点追踪操作中断率与高峰期核销耗时。西店是否纳入留待两周后复盘再议。</p>
            </div>
          </div>
        </div>
      </section>`;
  };

  const renderGlobalTab = () => {
    const pending = renderPending();
    if (pending) return pending;
    const viewer = state.appSettings.viewer || {};
    const tz = settingsCtrl.settingsTimezone();
    return `<div class="settings-section">
      <div class="settings-section-h">${icon('gear', 13)}<span>本机访问保护与时区</span><span class="hint">127.0.0.1</span></div>
      <div class="settings-section-note">服务始终仅绑定本机回环地址。开启口令保护可防止同机其他未授权网页脚本调用本地接口。</div>
      <div class="settings-form">
        <div class="settings-row">
          <label for="settings-viewer-token-required">会话口令保护</label>
          <div>
            <label class="settings-check"><input id="settings-viewer-token-required" type="checkbox" ${viewer.access_token_required !== false ? 'checked' : ''}>启动 Viewer 时要求本次会话访问口令</label>
            <div class="settings-muted">当前会话：${viewer.session_access_token_required ? '已受口令保护（地址栏口令已自动安全收纳至 SessionStorage）' : '未启用口令'}；更改后下次启动生效</div>
          </div>
        </div>
        <div class="settings-row">
          <label for="settings-dreaming-timezone">基准时区</label>
          <select id="settings-dreaming-timezone" class="settings-select">${timezoneOptions(tz)}</select>
        </div>
      </div>
    </div>`;
  };

  const renderDigestTab = () => {
    const pending = renderPending();
    if (pending) return pending;
    const sources = state.appSettings.sources || [];
    const scheduled = sources.filter((s) => s.routine.enabled);
    const available = sources.filter((s) => !s.routine.enabled);
    const rowHTML = (s) => {
      const en = s.routine.enabled;
      return `<div class="settings-source" data-source-uid="${esc(s.source_uid)}" data-source-enabled="${en}">
        <div>
          <div class="settings-source-title">${esc(s.title)}</div>
          <div class="settings-source-meta">${esc(s.source_label)} · ${esc(s.profile_path)}</div>
        </div>
        <div class="settings-control-row">
          ${en ? `<select class="settings-select" data-source-cadence aria-label="读取频率">
            ${[['daily', '每天'], ['weekly', '每周'], ['monthly', '每月']].map(([v, l]) =>
              `<option value="${v}" ${s.routine.cadence === v ? 'selected' : ''}>${l}</option>`
            ).join('')}
          </select>` : ''}
          <button type="button" class="action-btn" data-toggle-source="${!en}">${en ? '暂停定期读取' : '加入定期读取'}</button>
        </div>
      </div>`;
    };
    return `<div class="settings-section">
      <div class="settings-section-h">${icon('clock', 13)}<span>已启用定期 Digest 来源</span><span class="hint">${scheduled.length} 个来源</span></div>
      <div class="settings-section-note">修改频率或启停后点击右下角「保存更改」写入知识库配置并自动同步 INDEX。</div>
      <div class="settings-form"><div class="settings-source-list">${scheduled.map(rowHTML).join('') || '<div class="settings-muted">暂无已启用的定期来源。</div>'}</div></div>
    </div>
    ${available.length ? `<details class="settings-section" id="settings-available-sources" open>
      <summary class="settings-section-h">可重新启用的历史已登记来源（${available.length}）</summary>
      <div class="settings-form"><div class="settings-source-list">${available.map(rowHTML).join('')}</div></div>
    </details>` : ''}`;
  };

  const renderDreamingTab = () => {
    const pending = renderPending();
    if (pending) return pending;
    const d = state.appSettings.dreaming || {};
    const jobs = d.jobs || {};
    const process = jobs.process || {};
    const morning = jobs.morning || {};
    const maintenance = jobs.maintenance || {};
    const recovery = jobs.recovery || {};
    const processKind = process.schedule?.kind || 'interval';
    const im = d.im || {};
    const delivery = d.delivery || {};
    const logging = d.logging || {};
    const harnessPrefs = d.harness_preferences || {};
    const debugHref = withTokenHref('/app/dreaming-debug.html');

    const [statusLabel, statusNote] = d.operational
      ? ['已自动运行', '本地宿主定时任务已接通，后台按计划巡检。']
      : d.enabled
        ? ['等待宿主定时唤醒', 'Dreaming 开关已开启，接通桌面客户端定时任务后即自动运行。']
        : ['已关闭', '后台巡检已停用。下方可预先配置偏好或开启总开关。'];

    return `
      <section class="settings-section">
        <h3 class="settings-section-h">${icon('dreaming', 13)}<span>Dreaming 总开关与运行状态</span><span class="hint settings-running-state" data-running="${!!d.operational}">${statusLabel}</span></h3>
        <div class="settings-section-note">${statusNote} <a class="nodelink" href="${esc(debugHref)}" target="_blank" rel="noopener">查看运行日志 ↗</a></div>
        <div class="settings-form">
          <div class="settings-row">
            <label for="settings-dreaming-enabled">后台总开关</label>
            <label class="settings-check"><input id="settings-dreaming-enabled" type="checkbox" ${d.enabled ? 'checked' : ''}>启用 Dreaming 后台变更监测与晨报调度</label>
          </div>
          <div class="settings-row settings-warn-box" id="row-dreaming-enable-acks" ${!d.enabled ? 'hidden' : (d.enabled ? 'hidden' : '')}>
            <span class="settings-row-label">启用安全确认</span>
            <div style="display:flex;flex-direction:column;gap:6px">
              <label class="settings-check"><input id="settings-dreaming-ack-runtime" type="checkbox">我了解任务仅在本机开机、唤醒、联网且宿主运行期间执行</label>
              <label class="settings-check"><input id="settings-dreaming-ack-tour" type="checkbox">我了解后台仅在本人已有只读权限内采集，不会静默外传或提权</label>
              <label class="settings-check"><input id="settings-dreaming-ack-plan" type="checkbox">我已确认下方的检查范围与调度计划</label>
            </div>
          </div>
        </div>
      </section>

      <section class="settings-section">
        <h3 class="settings-section-h">${icon('clock', 13)}<span>检查范围与频率</span></h3>
        <div class="settings-form">
          <div class="settings-row">
            <label for="settings-im-mode">飞书会话范围</label>
            <div class="settings-control-row">
              <select id="settings-im-mode" class="settings-select">
                ${[['off', '关闭会话采集'], ['monitored', '仅已关注会话'], ['all_visible', '所有可见会话（含私聊）']].map(([v, l]) =>
                  `<option value="${v}" ${(im.mode || 'off') === v ? 'selected' : ''}>${l}</option>`
                ).join('')}
              </select>
              <label class="settings-check"><input id="settings-im-persist" type="checkbox" ${im.persist_finding ? 'checked' : ''}>沉淀待关注 Finding</label>
            </div>
          </div>
          <div class="settings-row settings-warn-box" id="row-im-all-visible-ack" ${(im.mode || 'off') === 'all_visible' ? '' : 'hidden'}>
            <span class="settings-row-label">敏感范围确认</span>
            <label class="settings-check"><input id="settings-im-all-visible-ack" type="checkbox">我确认允许读取所有可见会话（包括私聊与免打扰群聊）</label>
          </div>
          <div class="settings-row">
            <label for="settings-process-kind">自动巡检频率</label>
            <div class="settings-control-row">
              <label class="settings-check"><input id="settings-process-enabled" type="checkbox" ${process.enabled ? 'checked' : ''}>启用</label>
              <select id="settings-process-kind" class="settings-select">
                ${[['interval', '按固定间隔'], ['daily_time', '每天固定时刻'], ['every_n_days', '每 N 天']].map(([v, l]) =>
                  `<option value="${v}" ${processKind === v ? 'selected' : ''}>${l}</option>`
                ).join('')}
              </select>
              <span class="settings-control-row settings-schedule-fields" data-process-kind="interval" ${processKind === 'interval' ? '' : 'hidden'}>
                <span class="settings-muted">每</span>
                <input id="settings-process-minutes" class="settings-input small" type="number" min="5" value="${esc(process.schedule?.minutes ?? 120)}">
                <span class="settings-muted">分钟</span>
              </span>
              <span class="settings-control-row settings-schedule-fields" data-process-kind="daily_time" ${processKind === 'daily_time' ? '' : 'hidden'}>
                <input id="settings-process-time-daily" class="settings-input small" type="time" value="${esc(process.schedule?.time ?? '22:00')}">
              </span>
              <span class="settings-control-row settings-schedule-fields" data-process-kind="every_n_days" ${processKind === 'every_n_days' ? '' : 'hidden'}>
                <span class="settings-muted">每</span>
                <input id="settings-process-days" class="settings-input small" type="number" min="1" value="${esc(process.schedule?.days ?? 2)}">
                <span class="settings-muted">天于</span>
                <input id="settings-process-time-days" class="settings-input small" type="time" value="${esc(process.schedule?.time ?? '22:00')}">
              </span>
            </div>
          </div>
        </div>
      </section>

      <section class="settings-section">
        <h3 class="settings-section-h">${icon('sun', 13)}<span>晨报与飞书投递</span></h3>
        <div class="settings-form">
          <div class="settings-row">
            <label>每日晨报</label>
            <div class="settings-control-row">
              <label class="settings-check"><input id="settings-morning-enabled" type="checkbox" ${morning.enabled ? 'checked' : ''}>启用</label>
              <input id="settings-morning-time" class="settings-input small" type="time" value="${esc(morning.schedule?.time ?? '08:30')}">
            </div>
          </div>
          <div class="settings-row">
            <span class="settings-row-label">飞书消息推送</span>
            <label class="settings-check"><input id="settings-lark-enabled" type="checkbox" ${delivery.lark_summary_enabled ? 'checked' : ''}>生成晨报后通过飞书发送摘要</label>
          </div>
          <div class="settings-row">
            <label for="settings-lark-recipient">摘要接收人</label>
            <div>
              <input id="settings-lark-recipient" class="settings-input medium" value="${esc(delivery.lark_recipient || delivery.lark_recipient_id || '')}" placeholder="飞书账号前缀或 ou_ open_id">
              <div class="settings-muted">点击右下角「保存更改」时统一校验通讯录账号，输入过程中不会打断拼写。</div>
            </div>
          </div>
        </div>
      </section>

      <details class="settings-section" id="settings-dreaming-advanced">
        <summary class="settings-section-h">高级任务与日志保留选项</summary>
        <div class="settings-form">
          <div class="settings-row">
            <span class="settings-row-label">宿主唤醒偏好</span>
            <div class="settings-control-row">
              <input id="settings-harness-wake-minutes" class="settings-input small" type="number" min="5" value="${esc(harnessPrefs.wake_interval_minutes ?? 120)}">
              <span class="settings-muted">分钟唤醒 · 模型</span>
              <input id="settings-harness-model" class="settings-input medium" value="${esc(harnessPrefs.model || '')}" placeholder="可选模型名">
            </div>
          </div>
          <div class="settings-row">
            <label>自检维护任务</label>
            <div class="settings-control-row">
              <label class="settings-check"><input id="settings-maintenance-enabled" type="checkbox" ${maintenance.enabled ? 'checked' : ''}>启用</label>
              <input id="settings-maintenance-time" class="settings-input small" type="time" value="${esc(maintenance.schedule?.time ?? '03:30')}">
            </div>
          </div>
          <div class="settings-row">
            <label>异常恢复补跑</label>
            <div class="settings-control-row">
              <label class="settings-check"><input id="settings-recovery-enabled" type="checkbox" ${recovery.enabled ? 'checked' : ''}>启用</label>
              <input id="settings-recovery-minutes" class="settings-input small" type="number" min="5" value="${esc(recovery.schedule?.minutes ?? 240)}">
              <span class="settings-muted">分钟检查一次</span>
            </div>
          </div>
          <div class="settings-row">
            <label for="settings-log-retention">日志保留天数</label>
            <div class="settings-control-row">
              <input id="settings-log-retention" class="settings-input small" type="number" min="1" max="365" value="${esc(logging.retention_days ?? 30)}">
              <span class="settings-muted">天</span>
            </div>
          </div>
        </div>
      </details>`;
  };

  const renderTabContent = () => {
    if (state.settingsTab === 'display') return renderDisplayTab();
    if (state.settingsTab === 'global') return renderGlobalTab();
    if (state.settingsTab === 'digest') return renderDigestTab();
    if (state.settingsTab === 'dreaming') return renderDreamingTab();
    return '';
  };

  if (!document.getElementById('settings-bg')) {
    D.settingsPortal.innerHTML = `<div class="settings-bg" id="settings-bg">
      <div class="settings" role="dialog" aria-modal="true" aria-label="系统与显示设置">
        <header class="settings-h">
          ${icon('gear', 15)}
          <div class="settings-h-title">设置中心</div>
          <button type="button" class="settings-close" id="settings-close" aria-label="关闭">${icon('x', 13)}</button>
        </header>
        <div class="settings-tabs">
          <button type="button" class="settings-tab" data-settings-tab="display">${icon('sun', 12)}<span>显示</span></button>
          <button type="button" class="settings-tab" data-settings-tab="global">${icon('gear', 12)}<span>全局</span></button>
          <button type="button" class="settings-tab" data-settings-tab="digest">${icon('clock', 12)}<span>Digest</span></button>
          <button type="button" class="settings-tab" data-settings-tab="dreaming">${icon('dreaming', 12)}<span>Dreaming</span></button>
        </div>
        <div class="settings-body" id="settings-body"></div>
        <footer class="settings-foot">
          <span class="settings-foot-text" id="settings-foot-text" role="status"></span>
          <div class="settings-foot-actions" id="settings-foot-actions"></div>
        </footer>
      </div>
    </div>`;

    const bg = document.getElementById('settings-bg');
    bg.addEventListener('mousedown', (e) => { if (e.target === bg) settingsCtrl.closeSettings(); });
    document.getElementById('settings-close').addEventListener('click', settingsCtrl.closeSettings);
    D.settingsPortal.querySelectorAll('[data-settings-tab]').forEach((btn) => {
      btn.addEventListener('click', () => settingsCtrl.setSettingsTab(btn.dataset.settingsTab));
    });
  }

  D.settingsPortal.querySelectorAll('[data-settings-tab]').forEach((btn) => {
    const active = btn.dataset.settingsTab === state.settingsTab;
    btn.classList.toggle('on', active);
    btn.setAttribute('aria-selected', String(active));
  });

  const body = document.getElementById('settings-body');
  const openDetails = [...body.querySelectorAll('details[open][id]')].map((el) => el.id);
  const scrollTop = body.scrollTop;
  body.innerHTML = renderTabContent();
  for (const id of openDetails) {
    const el = document.getElementById(id);
    if (el) el.open = true;
  }
  body.scrollTop = scrollTop;

  if (state.appSettings && !state.appSettingsDirty && state.settingsTab !== 'display') {
    state.appSettingsBaseline = settingsCtrl.collectSettingsValues();
  }

  // Bind controls inside body
  body.querySelectorAll('[data-set]').forEach((btn) => {
    btn.addEventListener('click', () => setDisplaySetting(btn.dataset.set, btn.dataset.val));
  });
  body.querySelectorAll('[data-toggle-source]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const row = btn.closest('[data-source-uid]');
      const nextEnabled = btn.dataset.toggleSource === 'true';
      row.dataset.sourceEnabled = String(nextEnabled);
      btn.dataset.toggleSource = String(!nextEnabled);
      btn.textContent = nextEnabled ? '暂停定期读取' : '加入定期读取';
      settingsCtrl.markSettingsDirty();
    });
  });

  const syncDynamicRows = () => {
    const kind = document.getElementById('settings-process-kind')?.value || 'interval';
    body.querySelectorAll('[data-process-kind]').forEach((el) => {
      el.hidden = el.dataset.processKind !== kind;
    });
    const imMode = document.getElementById('settings-im-mode')?.value || 'off';
    const ackRow = document.getElementById('row-im-all-visible-ack');
    if (ackRow) ackRow.hidden = imMode !== 'all_visible';

    const wantEnabled = document.getElementById('settings-dreaming-enabled')?.checked;
    const wasEnabled = !!state.appSettings?.dreaming?.enabled;
    const enableAcksRow = document.getElementById('row-dreaming-enable-acks');
    if (enableAcksRow) enableAcksRow.hidden = !(wantEnabled && !wasEnabled);
  };

  body.querySelectorAll('input, select, textarea').forEach((el) => {
    const evt = el.tagName === 'SELECT' || el.type === 'checkbox' || el.type === 'radio' ? 'change' : 'input';
    el.addEventListener(evt, () => {
      syncDynamicRows();
      settingsCtrl.markSettingsDirty();
    });
  });

  updateSettingsFooterUI(state, settingsCtrl, primaryKeyHint);
}

export function updateSettingsFooterUI(state, settingsCtrl, primaryKeyHint) {
  const textEl = document.getElementById('settings-foot-text');
  const actionsEl = document.getElementById('settings-foot-actions');
  if (!textEl || !actionsEl) return;

  textEl.className = 'settings-foot-text';
  if (state.settingsTab === 'display') {
    textEl.textContent = '显示排版偏好已实时生效并保存在本地浏览器';
    actionsEl.innerHTML = `<span class="kbd">${esc(primaryKeyHint)},</span>`;
    return;
  }

  if (state.appSettingsError) {
    textEl.classList.add('error');
    textEl.textContent = `保存失败：${state.appSettingsError}`;
  } else if (state.appSettingsSaving) {
    textEl.textContent = '正在写入知识库配置…';
  } else if (state.appSettingsDirty) {
    textEl.classList.add('dirty');
    textEl.textContent = '有尚未保存的配置更改';
  } else if (state.appSettingsSavedTab === state.settingsTab) {
    textEl.classList.add('saved');
    textEl.textContent = '配置已保存生效 ✓';
  } else {
    textEl.textContent = '修改后点击「保存更改」统一校验并写入';
  }

  actionsEl.innerHTML = `
    <button type="button" class="action-btn" id="settings-system-reload" ${state.appSettingsSaving ? 'disabled' : ''}>重新读取</button>
    ${state.appSettingsDirty ? `<button type="button" class="action-btn" id="settings-system-discard" ${state.appSettingsSaving ? 'disabled' : ''}>放弃修改</button>` : ''}
    <button type="button" class="action-btn primary" id="settings-system-save" ${(!state.appSettingsDirty || state.appSettingsSaving) ? 'disabled' : ''}>保存更改</button>
  `;

  document.getElementById('settings-system-reload')?.addEventListener('click', () => settingsCtrl.loadSystemSettings());
  document.getElementById('settings-system-discard')?.addEventListener('click', () => settingsCtrl.discardSystemSettings());
  document.getElementById('settings-system-save')?.addEventListener('click', () => settingsCtrl.saveSystemSettings());
}

// ---- Clean Keyboard Shortcut Cheatsheet (?) ---------------------
export function renderShortcutsModal(open, D, primaryKeyHint) {
  let portal = document.getElementById('shortcuts-portal');
  if (!portal) {
    portal = document.createElement('div');
    portal.id = 'shortcuts-portal';
    document.body.appendChild(portal);
  }
  if (!open) {
    portal.innerHTML = '';
    return;
  }
  const rows = [
    [`${primaryKeyHint}K`, '全文检索与快捷命令面板'],
    ['/', '聚焦左侧栏节点快速筛选'],
    ['J / K', '在左侧栏上下切换相邻节点'],
    [`${primaryKeyHint}B`, '折叠 / 展开左侧导航栏'],
    [`${primaryKeyHint}.`, '折叠 / 展开右侧关联溯源栏'],
    [`${primaryKeyHint},`, '打开系统与显示设置中心'],
    [`${primaryKeyHint}\\`, '快速切换浅色 / 深色主题'],
    ['?', '打开 / 关闭快捷键速查表'],
  ];
  portal.innerHTML = `<div class="settings-bg" id="shortcuts-bg">
    <div class="settings compact-modal" role="dialog" aria-modal="true" aria-label="快捷键速查表">
      <header class="settings-h">
        ${icon('keyboard', 15)}
        <div class="settings-h-title">键盘快捷键速查</div>
        <button type="button" class="settings-close" id="shortcuts-close" aria-label="关闭">${icon('x', 13)}</button>
      </header>
      <div class="settings-body">
        <div class="shortcut-grid">
          ${rows.map(([k, desc]) => `<div class="shortcut-item"><span>${esc(desc)}</span><kbd class="kbd">${esc(k)}</kbd></div>`).join('')}
        </div>
      </div>
    </div>
  </div>`;
  const close = () => renderShortcutsModal(false, D, primaryKeyHint);
  document.getElementById('shortcuts-bg')?.addEventListener('mousedown', (e) => {
    if (e.target.id === 'shortcuts-bg') close();
  });
  document.getElementById('shortcuts-close')?.addEventListener('click', close);
}
