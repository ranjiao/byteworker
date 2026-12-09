// Byteworker Knowledge Workbench — Main Application & Standard Hash Router
// Zero-build ES Module entrypoint.

import {
  esc,
  icon,
  typeIcon,
  relTime,
  updatedChip,
  updatedSortKey,
  TYPE_ORDER,
  TYPE_LABEL,
  STATUS_LABEL,
  THEME_OPTIONS,
  FONT_OPTIONS,
} from './constants.js';
import {
  initSessionToken,
  getApiToken,
  fetchIndex,
  fetchHealth,
  fetchDashboard,
  patchDashboard,
  fetchKbText,
  parseFM,
} from './api.js';
import {
  getMarkdownRenderer,
  parseDocumentEvidence,
  parseStructuredSections,
  renderEntityDossierHeader,
  renderStructuredBody,
  enhanceProseDOM,
} from './structured-doc.js';
import { renderInspector } from './inspector.js';
import {
  renderWorkbenchView,
  renderCatalogView,
  renderReportsView,
  renderHealthView,
  renderDreamingConsoleView,
} from './views.js';
import {
  createPaletteController,
  renderSettingsModal,
  updateSettingsFooterUI,
  renderShortcutsModal,
} from './modals.js';
import { createSettingsController } from '../settings-save.js';

const SIDEBAR_TYPE_DEFAULT_CAP = 18;
const isMac = /^Mac/i.test(globalThis.navigator?.userAgentData?.platform || globalThis.navigator?.platform || '');
const primaryKeyHint = isMac ? '⌘' : 'Ctrl+';
const systemTheme = globalThis.window?.matchMedia?.('(prefers-color-scheme: dark)');

export const state = {
  nodes: [],
  byId: {},
  byType: {},
  raws: {},
  reports: { daily: [], weekly: [], dreaming: [] },
  health: null,

  nodeCache: {}, // id -> { fm, body }
  showEmptySlots: false,
  currentOutline: [],
  inspectorRawId: '',

  route: { view: 'dashboard' },
  dashboardData: null,
  dashboardLoading: false,
  dashboardError: '',

  catalogFilter: { type: '', status: '', q: '', sortBy: 'updated', sortDir: 'desc' },
  selectedDreamingRunId: '',

  openGroups: Object.fromEntries(TYPE_ORDER.map((t) => [t, true])),
  expandedGroups: Object.fromEntries(TYPE_ORDER.map((t) => [t, false])),
  sideFilterQ: '',
  sideSort: 'updated',
  rail: 'relations',

  leftCollapsed: false,
  rightCollapsed: false,
  sidebarWidth: 256,
  sidebarResizing: false,

  settings: { theme: 'light', font: 'system', density: 'normal', width: 'normal' },
  settingsOpen: false,
  settingsTab: 'display',
  appSettings: null,
  appSettingsLoading: false,
  appSettingsSaving: false,
  appSettingsError: '',
  appSettingsSavedTab: '',
  appSettingsDirty: false,
  appSettingsPending: null,
  appSettingsBaseline: null,
  appSettingsSavePromise: null,

  paletteOpen: false,
  paletteQ: '',
  paletteSel: 0,
  paletteRemoteResults: null,
  paletteLoading: false,
  paletteComposing: false,

  shortcutsOpen: false,
  reloadToken: '',
  reloading: false,
};

// Load local UI preferences
try {
  const stored = JSON.parse(globalThis.localStorage?.getItem('bw.viewer.settings') || '{}');
  Object.assign(state.settings, stored);
} catch { /* defaults */ }
if (!THEME_OPTIONS.some((o) => o.v === state.settings.theme)) state.settings.theme = 'light';
if (!FONT_OPTIONS.some((o) => o.v === state.settings.font)) state.settings.font = 'system';
try {
  const sort = globalThis.localStorage?.getItem('bw.viewer.sideSort');
  if (sort === 'name' || sort === 'updated') state.sideSort = sort;
  const w = Number(globalThis.localStorage?.getItem('bw.viewer.sidebarWidth'));
  if (Number.isFinite(w) && w >= 220 && w <= 480) state.sidebarWidth = w;
  state.rightCollapsed = globalThis.localStorage?.getItem('bw.viewer.rightCollapsed') === 'true';
} catch { /* defaults */ }

const $ = (id) => document.getElementById(id);
const D = {
  app: $('app'),
  brandBtn: $('brand-btn'),
  brandSub: $('brand-sub'),
  healthPill: $('health-pill'),
  healthText: $('health-text'),
  btnBack: $('btn-back'),
  btnFwd: $('btn-fwd'),
  btnReload: $('btn-reload'),
  btnTheme: $('btn-theme'),
  btnToggleLeft: $('btn-toggle-left'),
  btnToggleRight: $('btn-toggle-right'),
  btnShortcuts: $('btn-shortcuts'),
  btnSearch: $('btn-search'),
  btnSettings: $('btn-settings'),
  navHub: $('nav-hub'),
  sideFilter: $('side-filter'),
  sideFilterWrap: $('side-filter-wrap'),
  sideFilterClear: $('side-filter-clear'),
  btnSortToggle: $('btn-sort-toggle'),
  sideScroll: $('side-scroll'),
  sidebarResizer: $('sidebar-resizer'),
  scanStatus: $('scan-status'),
  crumbBar: $('crumb-bar'),
  toolbarActions: $('toolbar-actions'),
  readerBody: $('reader-body'),
  railScroll: $('rail-scroll'),
  railGraphCount: $('rail-graph-count'),
  palettePortal: $('palette-portal'),
  settingsPortal: $('settings-portal'),
};

let toastTimer = null;
export function showToast(message) {
  document.querySelector('.toast')?.remove();
  clearTimeout(toastTimer);
  const el = document.createElement('div');
  el.className = 'toast';
  el.setAttribute('role', 'status');
  el.textContent = message;
  document.body.appendChild(el);
  toastTimer = setTimeout(() => el.remove(), 2400);
}

async function copyText(text, successMsg = '已复制到剪贴板 ✓') {
  try {
    await globalThis.navigator?.clipboard?.writeText(text);
    showToast(successMsg);
  } catch {
    showToast('复制失败，请手动复制');
  }
}

// ---- Theme & Layout State ---------------------------------------
function applyDisplaySettings() {
  const h = document.documentElement;
  const t = state.settings.theme;
  h.dataset.theme = t === 'auto' ? (systemTheme?.matches ? 'dark' : 'light') : t;
  h.dataset.font = state.settings.font;
  h.dataset.density = state.settings.density;
  h.dataset.width = state.settings.width;
  h.dataset.leftCollapsed = String(state.leftCollapsed);
  h.dataset.rightCollapsed = String(state.rightCollapsed);
  h.style.setProperty('--sidebar-w', `${state.sidebarWidth}px`);

  const opt = THEME_OPTIONS.find((o) => o.v === t) || THEME_OPTIONS[0];
  if (D.btnTheme) {
    D.btnTheme.innerHTML = icon(opt.icon, 14);
    D.btnTheme.title = `当前主题：${opt.l}（点击切换）`;
  }
  D.btnToggleLeft?.classList.toggle('active', !state.leftCollapsed);
  D.btnToggleRight?.classList.toggle('active', !state.rightCollapsed);
}

function setDisplaySetting(key, value) {
  state.settings[key] = value;
  applyDisplaySettings();
  try { globalThis.localStorage?.setItem('bw.viewer.settings', JSON.stringify(state.settings)); } catch {}
  if (state.settingsOpen) renderSettings(true);
}

function cycleTheme() {
  const idx = THEME_OPTIONS.findIndex((o) => o.v === state.settings.theme);
  const next = THEME_OPTIONS[(idx + 1) % THEME_OPTIONS.length];
  setDisplaySetting('theme', next.v);
}

function toggleLeftSidebar() {
  state.leftCollapsed = !state.leftCollapsed;
  applyDisplaySettings();
}

function toggleRightInspector(force) {
  state.rightCollapsed = typeof force === 'boolean' ? !force : !state.rightCollapsed;
  try { globalThis.localStorage?.setItem('bw.viewer.rightCollapsed', String(state.rightCollapsed)); } catch {}
  applyDisplaySettings();
}

// ---- Citation Popover Card --------------------------------------
let activePopover = null;
function closeCitationPopover() {
  if (activePopover) {
    activePopover.remove();
    activePopover = null;
  }
}

function openCitationPopover(anchorEl, label, info, targetRowEl) {
  closeCitationPopover();
  const pop = document.createElement('div');
  pop.className = 'cite-popover';
  pop.setAttribute('role', 'dialog');
  pop.setAttribute('aria-label', `证据溯源 ${label}`);

  const title = info?.sourceLabel || `证据 ${label}`;
  const conf = info?.confidence ? `置信度：${info.confidence}` : '';
  const locator = info?.locator || (targetRowEl?.textContent || '').trim().slice(0, 180);
  const metaLines = [
    info?.rawId ? `归档 ID: ${info.rawId}` : '',
    info?.sourceTime ? `原文时间: ${info.sourceTime}` : '',
    info?.ingested ? `收录时间: ${info.ingested}` : '',
  ].filter(Boolean).join(' · ');

  pop.innerHTML = `
    <div class="cite-pop-head">
      <span class="cite-pop-badge">[${esc(label)}]</span>
      <span class="cite-pop-conf">${esc(conf)}</span>
    </div>
    <div class="cite-pop-title">${esc(title)}</div>
    ${locator ? `<div class="cite-pop-locator">${esc(locator)}</div>` : ''}
    ${metaLines ? `<div class="cite-pop-meta">${esc(metaLines)}</div>` : ''}
    <div class="cite-pop-actions">
      ${info?.rawId ? `<button type="button" class="action-btn primary" data-pop-preview="${esc(info.rawId)}">在右侧对照归档快照</button>` : ''}
      ${info?.url ? `<a class="action-btn" href="${esc(info.url)}" target="_blank" rel="noopener noreferrer">${icon('external', 11)} 打开原文</a>` : ''}
      ${targetRowEl ? `<button type="button" class="action-btn" data-pop-jump="true">定位证据表</button>` : ''}
    </div>
  `;

  document.body.appendChild(pop);
  activePopover = pop;

  // Position near anchor within viewport bounds
  const rect = anchorEl.getBoundingClientRect();
  const pw = pop.offsetWidth;
  const ph = pop.offsetHeight;
  let left = Math.min(Math.max(12, rect.left - 20), window.innerWidth - pw - 12);
  let top = rect.bottom + 8;
  if (top + ph > window.innerHeight - 12 && rect.top - ph - 8 > 12) {
    top = rect.top - ph - 8;
  }
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;

  pop.querySelector('[data-pop-preview]')?.addEventListener('click', () => {
    const rawId = info.rawId;
    closeCitationPopover();
    state.rail = 'provenance';
    state.inspectorRawId = rawId;
    if (state.rightCollapsed) toggleRightInspector(true);
    renderInspector(state, D, inspectorCallbacks);
  });

  pop.querySelector('[data-pop-jump]')?.addEventListener('click', () => {
    closeCitationPopover();
    const drawer = targetRowEl.closest('details');
    if (drawer) drawer.open = true;
    targetRowEl.classList.remove('reference-jump-active');
    void targetRowEl.offsetWidth;
    targetRowEl.classList.add('reference-jump-active');
    targetRowEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => targetRowEl.classList.remove('reference-jump-active'), 1400);
  });
}

document.addEventListener('mousedown', (e) => {
  if (activePopover && !activePopover.contains(e.target) && !e.target.closest?.('[data-cite-label], [data-dash-cite]')) {
    closeCitationPopover();
  }
});

// ---- Standard Hash Router ---------------------------------------
export function parseHashRoute(hashStr) {
  const raw = decodeURIComponent(String(hashStr || '').replace(/^#/, '')).trim();
  if (!raw || raw === 'dashboard' || raw === 'home') return { view: 'dashboard' };
  if (raw === 'catalog') return { view: 'catalog' };
  if (raw === 'health') return { view: 'health' };
  if (raw === 'dreaming') return { view: 'dreaming' };
  if (raw === 'reports' || raw.startsWith('reports/')) {
    const [, kind = '', key = ''] = raw.split('/');
    return { view: 'reports', kind, key };
  }
  if (raw.startsWith('node/')) {
    return { view: 'node', id: raw.slice(5) };
  }
  if (raw.startsWith('raw/')) {
    return { view: 'raw', path: raw.slice(4) };
  }
  if (raw.startsWith('doc/')) {
    return { view: 'doc', file: raw.slice(4) };
  }
  // Backwards-compatibility: direct #<node-id> deep links
  if (state.byId[raw] || /^(?:person|project|area|org|event|decision|reading|thinking)-/.test(raw)) {
    return { view: 'node', id: raw };
  }
  return { view: 'dashboard' };
}

function navigateTo(hash) {
  const normalized = hash.startsWith('#') ? hash : `#${hash}`;
  if (globalThis.location.hash === normalized) {
    handleRouteChange();
  } else {
    globalThis.location.hash = normalized;
  }
}

// ---- Sidebar Rendering ------------------------------------------
function compareByName(a, b) {
  return (a.title || a.id || '').localeCompare(b.title || b.id || '', 'zh-Hans-CN', {
    numeric: true,
    sensitivity: 'base',
  });
}

function sortRows(rows) {
  return rows.slice().sort((a, b) => {
    if (state.sideSort === 'name') return compareByName(a, b);
    return (updatedSortKey(b) - updatedSortKey(a)) || compareByName(a, b);
  });
}

function renderSidebar() {
  // Highlight workspace nav hub
  const curView = state.route?.view;
  D.navHub?.querySelectorAll('[data-hub-view]').forEach((btn) => {
    btn.classList.toggle('on', btn.dataset.hubView === curView);
  });

  if (D.btnSortToggle) {
    D.btnSortToggle.textContent = state.sideSort === 'updated' ? '按更新 ↓' : '按名称 A-Z';
  }

  const q = state.sideFilterQ.trim().toLowerCase();
  D.sideFilterWrap?.classList.toggle('has-q', q.length > 0);

  const curNodeId = curView === 'node' ? state.route.id : '';
  const groupsHTML = TYPE_ORDER.map((t) => {
    const all = state.byType[t] || [];
    if (!all.length) return '';
    const filtered = q
      ? all.filter((n) => `${n.id} ${n.title} ${n.tldr || ''} ${(n.tags || []).join(' ')}`.toLowerCase().includes(q))
      : all;
    if (q && !filtered.length) return '';

    const open = q ? true : state.openGroups[t];
    const expanded = state.expandedGroups[t];
    const sorted = sortRows(filtered);
    const cap = q || expanded ? sorted.length : SIDEBAR_TYPE_DEFAULT_CAP;
    const shown = sorted.slice(0, cap);
    const hidden = sorted.length - shown.length;

    const itemsHTML = shown.map((n) => {
      const flag = n.status === 'stale'
        ? '<span class="state-flag stale">陈旧</span>'
        : n.status === 'superseded'
          ? '<span class="state-flag superseded">取代</span>'
          : '';
      return `<button type="button" class="entity-row ${n.id === curNodeId ? 'on' : ''}" data-side-id="${esc(n.id)}" title="${esc(n.tldr ? `${n.title}\n${n.tldr}` : n.title)}">
        <span class="title">${esc(n.title)}</span>
        ${flag}
        ${updatedChip(n)}
      </button>`;
    }).join('');

    const moreHTML = hidden > 0
      ? `<button type="button" class="type-group-more" data-expand="${t}">+ 展开其余 ${hidden} 项…</button>`
      : (expanded && sorted.length > SIDEBAR_TYPE_DEFAULT_CAP
        ? `<button type="button" class="type-group-more" data-expand="${t}">收起</button>`
        : '');

    return `<div class="type-group ${open ? 'open' : ''}" data-type="${t}">
      <button type="button" class="type-group-h" data-toggle="${t}">
        <span class="chev">▸</span>
        <span class="ent-ico">${typeIcon(t, 12)}</span>
        <span class="label">${TYPE_LABEL[t]}</span>
        <span class="count">${q ? `${filtered.length}/${all.length}` : all.length}</span>
      </button>
      <div class="type-group-body">${itemsHTML}${moreHTML}</div>
    </div>`;
  }).join('');

  D.sideScroll.innerHTML = groupsHTML || (q
    ? `<div class="empty-state" style="padding:22px 12px;font-size:12px">侧栏未匹配 "${esc(q)}"<br><button type="button" class="action-btn" id="side-fallback-fts" style="margin-top:8px">使用 ${esc(primaryKeyHint)}K 搜全库正文</button></div>`
    : '<div class="empty-state" style="padding:22px 12px;font-size:12px">暂无知识节点</div>');

  document.getElementById('side-fallback-fts')?.addEventListener('click', () => paletteCtrl.openPalette());
  D.sideScroll.querySelectorAll('[data-toggle]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const t = btn.dataset.toggle;
      state.openGroups[t] = !state.openGroups[t];
      btn.parentElement.classList.toggle('open', state.openGroups[t]);
    });
  });
  D.sideScroll.querySelectorAll('[data-expand]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const t = btn.dataset.expand;
      state.expandedGroups[t] = !state.expandedGroups[t];
      renderSidebar();
    });
  });
  D.sideScroll.querySelectorAll('[data-side-id]').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(`#node/${encodeURIComponent(btn.dataset.sideId)}`));
  });
}

// ---- Toolbar & Pin-to-Dashboard ---------------------------------
function isNodeWatched(nodeId) {
  return (state.dashboardData?.watches || []).some((w) => w.node_id === nodeId);
}

async function togglePinNode(node) {
  try {
    if (!state.dashboardData) {
      state.dashboardData = await fetchDashboard();
    }
    if (!state.dashboardData.editable) {
      showToast('旧版 dashboard.md 需先运行 doctor migrate 后再修改');
      return;
    }
    const existing = state.dashboardData.watches || [];
    const watched = existing.some((w) => w.node_id === node.id);
    const nextWatches = watched
      ? existing.filter((w) => w.node_id !== node.id).map((w) => ({ title: w.title, node_id: w.node_id, note: w.note }))
      : [...existing.map((w) => ({ title: w.title, node_id: w.node_id, note: w.note })),
         { title: node.title, node_id: node.id, note: '持续跟进最新结论与变化' }];
    state.dashboardData = await patchDashboard({ watches: nextWatches });
    showToast(watched ? '已从工作看板取消关注' : '已固定到工作台长期关注 ✓');
    renderToolbar();
  } catch (e) {
    showToast(`操作失败：${e.message}`);
  }
}

function renderToolbar() {
  const r = state.route;
  let crumbs = `<a class="crumb-link" href="#dashboard">${icon('dashboard', 12)}<span>工作台</span></a>`;
  let actions = '';

  if (r.view === 'node') {
    const n = state.byId[r.id];
    const typeName = n ? TYPE_LABEL[n.type] : '节点';
    crumbs += `<span class="crumb-sep">/</span>
      <a class="crumb-link" href="#catalog" data-cat-jump="${esc(n?.type || '')}">${esc(typeName)}</a>
      <span class="crumb-sep">/</span>
      <span class="crumb-current">${esc(n ? n.title : r.id)}</span>`;
    if (n) {
      const pinned = isNodeWatched(n.id);
      actions = `
        <button type="button" class="action-btn ${pinned ? 'pinned' : ''}" id="tb-pin-node">
          ${icon('pin', 12)}<span>${pinned ? '已关注' : '关注到看板'}</span>
        </button>
        <button type="button" class="action-btn" id="tb-copy-link" title="复制当前节点链接">${icon('link', 12)}<span>复制链接</span></button>
        <button type="button" class="action-btn" id="tb-copy-id" title="复制节点 ID">${icon('copy', 12)}<span class="mono">${esc(n.id)}</span></button>
      `;
    }
  } else if (r.view === 'catalog') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">全库多维实体目录</span>`;
  } else if (r.view === 'reports') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">报告与智能简报中心</span>`;
  } else if (r.view === 'health') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">知识库健康与治理</span>`;
  } else if (r.view === 'dreaming') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">Dreaming 运行观测</span>`;
  } else if (r.view === 'raw') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">原始归档 · ${esc(r.path)}</span>`;
  } else if (r.view === 'doc') {
    crumbs += `<span class="crumb-sep">/</span><span class="crumb-current">系统文档 · ${esc(r.file)}</span>`;
  }

  D.crumbBar.innerHTML = crumbs;
  D.toolbarActions.innerHTML = actions;

  D.crumbBar.querySelector('[data-cat-jump]')?.addEventListener('click', (e) => {
    const t = e.currentTarget.dataset.catJump;
    if (t) state.catalogFilter.type = t;
  });
  document.getElementById('tb-pin-node')?.addEventListener('click', () => {
    const n = state.byId[r.id];
    if (n) togglePinNode(n);
  });
  document.getElementById('tb-copy-id')?.addEventListener('click', () => copyText(r.id, `已复制节点 ID: ${r.id}`));
  document.getElementById('tb-copy-link')?.addEventListener('click', () => copyText(globalThis.location.href, '已复制节点链接 ✓'));
}

export function resolveNodePrimarySource(n, raws = {}) {
  const explicitUrl = /^https?:\/\//i.test(n.primary_source_url || '') ? n.primary_source_url : '';
  const explicitRawId = n.primary_source || '';
  if (explicitUrl || explicitRawId) {
    const meta = explicitRawId ? raws[explicitRawId] : null;
    return {
      rawId: explicitRawId,
      url: explicitUrl || meta?.source_url || '',
      explicit: true,
    };
  }
  const fallbackRawId = (n.sources || []).find((s) => /^raw-/.test(s)) || '';
  const fallbackMeta = fallbackRawId ? raws[fallbackRawId] : null;
  const fallbackUrl = fallbackMeta?.source_url || (n.sources || []).find((s) => /^https?:\/\//i.test(s)) || '';
  return {
    rawId: fallbackRawId,
    url: fallbackUrl,
    explicit: false,
  };
}
const inspectorCallbacks = {
  onNavigateNode: (id) => navigateTo(`#node/${encodeURIComponent(id)}`),
  onNavigateRaw: (rawPath) => navigateTo(`#raw/${encodeURIComponent(rawPath)}`),
  onCopyText: copyText,
};

async function renderNodeView(nodeId) {
  closeCitationPopover();
  const n = state.byId[nodeId];
  if (!n) {
    D.readerBody.innerHTML = `<div class="err"><strong>未找到知识节点</strong><br>标识符 <code>${esc(nodeId)}</code> 不在当前索引中。</div>`;
    renderInspector(state, D, inspectorCallbacks);
    return;
  }

  state.inspectorRawId = '';
  if (!state.nodeCache[nodeId]) {
    D.readerBody.innerHTML = `<div class="reader-inner"><div class="settings-muted">正在读取 ${esc(n.title)}…</div></div>`;
    try {
      const rawText = await fetchKbText(n.path, state.reloadToken);
      state.nodeCache[nodeId] = parseFM(rawText);
    } catch (e) {
      if (state.route?.id === nodeId) {
        D.readerBody.innerHTML = `<div class="err"><strong>读取节点文件失败</strong><br>${esc(e.message)}</div>`;
      }
      return;
    }
  }
  if (state.route?.view !== 'node' || state.route.id !== nodeId) return;

  const { fm, body } = state.nodeCache[nodeId];
  const { sections } = parseStructuredSections(body);
  const dossierHTML = renderEntityDossierHeader(n, fm, sections, state);
  const structured = renderStructuredBody(body, {
    byId: state.byId,
    showEmptySlots: state.showEmptySlots,
  });
  state.currentOutline = structured.outline;
  const evidenceMap = parseDocumentEvidence(body, state.raws);

  const primary = resolveNodePrimarySource(n, state.raws);
  const primaryRawId = primary.rawId;
  const primaryUrl = primary.url;

  const status = fm.status || n.status || 'current';
  const verified = fm.last_verified || n.last_verified || '';
  const tags = n.tags || [];

  D.readerBody.innerHTML = `<div class="reader-inner">
    <header class="node-header">
      <div class="reader-eyebrow">
        <span class="tchip ${n.type}">${typeIcon(n.type, 12)}<span>${TYPE_LABEL[n.type]}</span></span>
        <span class="status-badge ${esc(status)}">${esc(STATUS_LABEL[status] || status)}</span>
        <span class="id">${esc(n.id)}</span>
        ${verified ? `<span>· 核实于 <span class="mono">${esc(verified)}</span> (${esc(relTime(verified))})</span>` : ''}
      </div>
      <div class="reader-title-row">
        <h1 class="reader-title">${esc(n.title)}</h1>
        <div style="display:flex;gap:6px;flex-shrink:0">
          ${primaryRawId ? `<button type="button" class="action-btn" id="btn-node-raw">${icon('book', 12)}<span>查看库内归档</span></button>` : ''}
          ${primaryUrl ? `<a class="action-btn" href="${esc(primaryUrl)}" target="_blank" rel="noopener noreferrer">${icon('external', 12)}<span>${primary.explicit ? '打开主要来源' : '打开原始出处'}</span></a>` : ''}
        </div>
      </div>
      ${dossierHTML}
      ${n.tldr ? `<div class="reader-tldr"><span class="reader-tldr-kicker">核心摘要 · TL;DR</span><div id="node-tldr-body">${esc(n.tldr)}</div></div>` : ''}
      ${tags.length ? `<div class="tag-row">${tags.map((t) => `<a class="tag" href="#catalog" data-tag-jump="${esc(t)}">#${esc(t)}</a>`).join('')}</div>` : ''}
    </header>
    <div id="node-prose" class="prose-scope">${structured.html}</div>
    ${structured.hiddenEmptyCount > 0 || state.showEmptySlots ? `<div class="empty-slots-toggle">
      <span>${state.showEmptySlots ? '当前已显示空白模板章节与写入注释' : `已自动隐藏 ${structured.hiddenEmptyCount} 个空白模板章节以保持阅读专注`}</span>
      <button type="button" id="btn-toggle-empty-slots">${state.showEmptySlots ? '隐藏空白章节' : '显示完整模板结构'}</button>
    </div>` : ''}
  </div>`;

  const proseRoot = document.getElementById('node-prose');
  const tldrRoot = document.getElementById('node-tldr-body');
  for (const el of [tldrRoot, proseRoot]) {
    enhanceProseDOM(el, {
      byId: state.byId,
      evidenceMap,
      onNavigateNode: (id) => navigateTo(`#node/${encodeURIComponent(id)}`),
      onShowCitation: openCitationPopover,
    });
  }

  document.getElementById('btn-node-raw')?.addEventListener('click', () => {
    state.rail = 'provenance';
    state.inspectorRawId = primaryRawId;
    if (state.rightCollapsed) toggleRightInspector(true);
    renderInspector(state, D, inspectorCallbacks);
  });
  document.getElementById('btn-toggle-empty-slots')?.addEventListener('click', () => {
    state.showEmptySlots = !state.showEmptySlots;
    renderNodeView(nodeId);
  });
  D.readerBody.querySelectorAll('[data-tag-jump]').forEach((a) => {
    a.addEventListener('click', () => {
      state.catalogFilter.q = a.dataset.tagJump;
    });
  });

  D.readerBody.scrollTop = 0;
  renderInspector(state, D, inspectorCallbacks);
}

async function renderRawOrDocView(relPath, titleLabel) {
  closeCitationPopover();
  D.readerBody.innerHTML = `<div class="reader-inner"><div class="settings-muted">读取文档 ${esc(relPath)}…</div></div>`;
  renderInspector(state, D, inspectorCallbacks);
  try {
    const text = await fetchKbText(relPath, state.reloadToken);
    const { fm, body } = parseFM(text);
    const md = getMarkdownRenderer();
    const metaBadges = Object.entries(fm)
      .filter(([k]) => ['raw_id', 'source_type', 'ingested', 'source_revision'].includes(k))
      .map(([k, v]) => `<span class="tag">${esc(k)}: ${esc(v)}</span>`)
      .join(' ');
    const srcUrl = fm.source_url || fm.recording_url || '';
    D.readerBody.innerHTML = `<div class="reader-inner">
      <header class="node-header">
        <div class="reader-eyebrow">
          <span class="tchip">${icon('book', 12)}<span>${esc(titleLabel)}</span></span>
          <span class="id">${esc(relPath)}</span>
        </div>
        <div class="reader-title-row">
          <h1 class="reader-title">${esc(fm.source_title || fm.title || titleLabel)}</h1>
          ${/^https?:\/\//i.test(srcUrl) ? `<a class="action-btn" href="${esc(srcUrl)}" target="_blank" rel="noopener noreferrer">${icon('external', 12)}<span>打开原链接</span></a>` : ''}
        </div>
        ${metaBadges ? `<div class="tag-row">${metaBadges}</div>` : ''}
      </header>
      <div class="prose prose-scope" id="doc-prose">${md.render(body)}</div>
    </div>`;
    enhanceProseDOM(document.getElementById('doc-prose'), {
      byId: state.byId,
      evidenceMap: parseDocumentEvidence(body, state.raws),
      onNavigateNode: (id) => navigateTo(`#node/${encodeURIComponent(id)}`),
      onShowCitation: openCitationPopover,
    });
    D.readerBody.scrollTop = 0;
  } catch (e) {
    D.readerBody.innerHTML = `<div class="err"><strong>读取失败</strong><br>${esc(e.message)}</div>`;
  }
}

// ---- Health Indicator & Route Dispatcher ------------------------
function updateHealthIndicator() {
  const h = state.health;
  const staleCount = state.nodes.filter((n) => n.status === 'stale').length;
  const navHealthBadge = document.getElementById('nav-health-badge');
  if (!h) return;
  const errCount = h.error_count || 0;
  const warnCount = h.warning_count || 0;

  if (errCount > 0) {
    D.healthPill.dataset.level = 'error';
    D.healthText.textContent = `${errCount} 异常`;
    if (navHealthBadge) { navHealthBadge.textContent = String(errCount); navHealthBadge.className = 'nav-badge danger'; }
  } else if (warnCount > 0 || staleCount > 0) {
    D.healthPill.dataset.level = 'warn';
    D.healthText.textContent = warnCount ? `${warnCount} 提示` : `${staleCount} 陈旧`;
    if (navHealthBadge) { navHealthBadge.textContent = String(warnCount + staleCount); navHealthBadge.className = 'nav-badge warn'; }
  } else {
    D.healthPill.dataset.level = 'good';
    D.healthText.textContent = '健康';
    if (navHealthBadge) { navHealthBadge.textContent = 'OK'; navHealthBadge.className = 'nav-badge'; }
  }
}

function handleRouteChange() {
  closeCitationPopover();
  state.route = parseHashRoute(globalThis.location?.hash || '');
  renderSidebar();
  renderToolbar();

  const viewCallbacks = {
    onNavigate: navigateTo,
    onShowCitation: openCitationPopover,
    onCopyText: copyText,
    showToast,
    primaryKeyHint,
    openPalette: () => paletteCtrl.openPalette(),
    openSettings: (tab) => openSettings(tab),
    updateHealthIndicator,
  };

  if (state.route.view === 'node') {
    renderNodeView(state.route.id);
  } else {
    renderInspector(state, D, inspectorCallbacks);
    if (state.route.view === 'catalog') renderCatalogView(state, D, viewCallbacks);
    else if (state.route.view === 'reports') renderReportsView(state, D, viewCallbacks);
    else if (state.route.view === 'health') renderHealthView(state, D, viewCallbacks);
    else if (state.route.view === 'dreaming') renderDreamingConsoleView(state, D, viewCallbacks);
    else if (state.route.view === 'raw') renderRawOrDocView(state.route.path, '原始资料快照');
    else if (state.route.view === 'doc') renderRawOrDocView(state.route.file, state.route.file);
    else renderWorkbenchView(state, D, viewCallbacks);
  }
}

// ---- Controllers: Settings & Command Palette --------------------
function renderSettings() {
  renderSettingsModal({
    state,
    D,
    settingsCtrl,
    setDisplaySetting,
    primaryKeyHint,
  });
}

function updateSettingsStatus() {
  updateSettingsFooterUI(state, settingsCtrl, primaryKeyHint);
}

const settingsCtrl = createSettingsController({
  state,
  D,
  getApiToken,
  renderSettings,
  updateSettingsStatus,
});

function openSettings(tab) {
  if (tab && ['display', 'global', 'digest', 'dreaming'].includes(tab)) {
    state.settingsTab = tab;
  }
  state.settingsOpen = true;
  renderSettings();
  if (D.app) D.app.inert = true;
  if (state.settingsTab !== 'display' && !state.appSettings) {
    settingsCtrl.loadSystemSettings();
  }
}

const paletteCtrl = createPaletteController({
  state,
  D,
  primaryKeyHint,
  onNavigate: navigateTo,
  onAction: (act) => {
    if (act === 'cycleTheme') cycleTheme();
    else if (act === 'openSettings') openSettings();
  },
});

// ---- Load Index & Boot ------------------------------------------
function applyIndexPayload(payload) {
  state.nodes = payload.nodes || [];
  state.raws = payload.raws || {};
  state.reports = payload.reports || { daily: [], weekly: [], dreaming: [] };
  state.byId = {};
  state.byType = {};
  for (const n of state.nodes) state.byId[n.id] = n;
  for (const t of TYPE_ORDER) state.byType[t] = state.nodes.filter((n) => n.type === t);

  if (D.brandSub) D.brandSub.textContent = `${state.nodes.length} 实体 · SQLite 索引`;
  if (D.scanStatus) D.scanStatus.textContent = `${state.nodes.length} 个节点 · 索引就绪`;
  const catBadge = document.getElementById('nav-catalog-badge');
  if (catBadge) catBadge.textContent = String(state.nodes.length);
  const repCount =
    (state.reports.daily?.length || 0) +
    (state.reports.weekly?.length || 0) +
    (state.reports.dreaming?.length || 0);
  const repBadge = document.getElementById('nav-reports-badge');
  if (repBadge) repBadge.textContent = String(repCount);
}

function renderDisconnected(error) {
  const denied = error.status === 401 || error.status === 403;
  D.readerBody.innerHTML = `<div class="err">
    <strong>${denied ? '知识库访问未获授权' : '无法连接本地知识库服务'}</strong><br>
    ${denied
      ? '请使用终端 bin/browse.sh 打印的带会话口令地址重新打开 Viewer。'
      : '请确认本地 bin/viewer-server.py 仍在运行；如索引异常，可在对话中运行 /byteworker doctor 检查。'}<br>
    <span class="settings-muted">诊断信息：${esc(error.message)}</span>
  </div>`;
  if (D.scanStatus) D.scanStatus.textContent = '未连接';
}

async function reloadAll() {
  if (state.reloading) return;
  state.reloading = true;
  state.reloadToken = String(Date.now());
  state.nodeCache = {};
  state.dashboardData = null;
  D.btnReload?.classList.add('spinning');
  try {
    const [indexData, healthData] = await Promise.all([
      fetchIndex(),
      fetchHealth().catch(() => null),
    ]);
    applyIndexPayload(indexData);
    if (healthData) {
      state.health = healthData;
      updateHealthIndicator();
    }
    handleRouteChange();
    showToast('知识库索引已同步刷新');
  } catch (e) {
    renderDisconnected(e);
  } finally {
    state.reloading = false;
    D.btnReload?.classList.remove('spinning');
  }
}

function moveSidebarSelection(delta) {
  const rows = [...D.sideScroll.querySelectorAll('.type-group.open .entity-row')];
  if (!rows.length) return;
  const active = D.sideScroll.querySelector('.entity-row.on');
  const idx = rows.indexOf(active);
  const next = idx < 0 ? (delta > 0 ? rows[0] : rows.at(-1)) : rows[idx + delta];
  if (next) {
    next.click();
    next.scrollIntoView({ block: 'nearest' });
  }
}

function wireStaticEvents() {
  const keyHintEl = document.getElementById('search-key-hint');
  if (keyHintEl) keyHintEl.textContent = `${primaryKeyHint}K`;

  D.brandBtn?.addEventListener('click', () => navigateTo('#dashboard'));
  D.healthPill?.addEventListener('click', () => navigateTo('#health'));
  D.btnBack?.addEventListener('click', () => globalThis.history?.back());
  D.btnFwd?.addEventListener('click', () => globalThis.history?.forward());
  D.btnReload?.addEventListener('click', reloadAll);
  D.btnTheme?.addEventListener('click', cycleTheme);
  D.btnToggleLeft?.addEventListener('click', toggleLeftSidebar);
  D.btnToggleRight?.addEventListener('click', () => toggleRightInspector());
  D.btnSearch?.addEventListener('click', () => paletteCtrl.openPalette());
  D.btnSettings?.addEventListener('click', () => openSettings());
  D.btnShortcuts?.addEventListener('click', () => {
    state.shortcutsOpen = !state.shortcutsOpen;
    renderShortcutsModal(state.shortcutsOpen, D, primaryKeyHint);
  });

  D.navHub?.querySelectorAll('[data-hub-view]').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(`#${btn.dataset.hubView}`));
  });

  D.sideFilter?.addEventListener('input', (e) => {
    state.sideFilterQ = e.target.value;
    renderSidebar();
  });
  D.sideFilterClear?.addEventListener('click', () => {
    state.sideFilterQ = '';
    D.sideFilter.value = '';
    renderSidebar();
    D.sideFilter.focus();
  });
  D.sideFilter?.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (state.sideFilterQ) {
        state.sideFilterQ = '';
        D.sideFilter.value = '';
        renderSidebar();
      } else {
        D.sideFilter.blur();
      }
    }
  });
  D.btnSortToggle?.addEventListener('click', () => {
    state.sideSort = state.sideSort === 'updated' ? 'name' : 'updated';
    try { globalThis.localStorage?.setItem('bw.viewer.sideSort', state.sideSort); } catch {}
    renderSidebar();
  });

  document.querySelectorAll('.rail-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.rail = btn.dataset.rail;
      renderInspector(state, D, inspectorCallbacks);
    });
  });

  // Sidebar Resizer
  D.sidebarResizer?.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    state.sidebarResizing = true;
    document.body.classList.add('sidebar-resizing');
    D.sidebarResizer.setPointerCapture?.(e.pointerId);
  });
  globalThis.window?.addEventListener('pointermove', (e) => {
    if (!state.sidebarResizing) return;
    const left = D.app?.getBoundingClientRect().left || 0;
    state.sidebarWidth = Math.max(220, Math.min(480, Math.round(e.clientX - left)));
    document.documentElement.style.setProperty('--sidebar-w', `${state.sidebarWidth}px`);
  });
  globalThis.window?.addEventListener('pointerup', () => {
    if (!state.sidebarResizing) return;
    state.sidebarResizing = false;
    document.body.classList.remove('sidebar-resizing');
    try { globalThis.localStorage?.setItem('bw.viewer.sidebarWidth', String(state.sidebarWidth)); } catch {}
  });

  systemTheme?.addEventListener?.('change', () => {
    if (state.settings.theme === 'auto') applyDisplaySettings();
  });

  globalThis.window?.addEventListener('hashchange', handleRouteChange);

  // Clean Global Keyboard Shortcuts
  document.addEventListener('keydown', (e) => {
    if (e.defaultPrevented || e.isComposing || e.keyCode === 229) return;
    const primary = isMac ? e.metaKey && !e.ctrlKey && !e.altKey : e.ctrlKey && !e.metaKey && !e.altKey;
    const inField = e.target?.isContentEditable || e.target?.closest?.('input, textarea, select');
    const key = e.key.toLowerCase();

    if (primary && key === 'k') {
      e.preventDefault();
      if (state.paletteOpen) paletteCtrl.closePalette();
      else paletteCtrl.openPalette();
      return;
    }
    if (primary && e.key === ',') {
      e.preventDefault();
      if (state.settingsOpen) settingsCtrl.closeSettings();
      else openSettings();
      return;
    }
    if (primary && e.key === '\\') {
      e.preventDefault();
      cycleTheme();
      return;
    }
    if (primary && key === 'b' && !inField) {
      e.preventDefault();
      toggleLeftSidebar();
      return;
    }
    if (primary && e.key === '.' && !inField) {
      e.preventDefault();
      toggleRightInspector();
      return;
    }
    if (e.key === 'Escape') {
      if (activePopover) { closeCitationPopover(); return; }
      if (document.getElementById('shortcuts-bg')) {
        state.shortcutsOpen = false;
        renderShortcutsModal(false, D, primaryKeyHint);
        return;
      }
      if (state.settingsOpen) {
        e.preventDefault();
        settingsCtrl.closeSettings();
        return;
      }
    }
    if (inField || state.paletteOpen || state.settingsOpen) return;

    if (e.key === '/') {
      e.preventDefault();
      if (state.leftCollapsed) toggleLeftSidebar();
      D.sideFilter?.focus();
      D.sideFilter?.select();
    } else if (e.key === '?') {
      e.preventDefault();
      state.shortcutsOpen = !state.shortcutsOpen;
      renderShortcutsModal(state.shortcutsOpen, D, primaryKeyHint);
    } else if (key === 'j') {
      e.preventDefault();
      moveSidebarSelection(1);
    } else if (key === 'k') {
      e.preventDefault();
      moveSidebarSelection(-1);
    }
  });
}

export async function boot() {
  initSessionToken();
  applyDisplaySettings();
  wireStaticEvents();

  try {
    const indexPayload = await fetchIndex();
    applyIndexPayload(indexPayload);
  } catch (e) {
    renderDisconnected(e);
    return;
  }

  handleRouteChange();

  // Non-blocking health check refresh for topbar indicator
  fetchHealth()
    .then((h) => {
      state.health = h;
      updateHealthIndicator();
    })
    .catch(() => {});
}

if (!globalThis.__BYTEWORKER_SKIP_AUTOBOOT) {
  boot();
}
